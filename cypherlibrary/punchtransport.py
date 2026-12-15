"""Integrated hole-punch traversal: shelf traffic over punched UDP.

``punch-probe`` (``holepunch.py``) only tests whether a UDP path
opens between two NATted machines; sync is TCP/HTTP, so a punched
path carried nothing. This module is the first slice that carries
real shelf traffic over that path: two operators who punch toward
each other can actually sync.

* the shelf side runs ``punch-serve <peer-host:port>``: it binds a
  UDP port, sends punch probes toward the peer (opening/keeping
  its own NAT mapping), and answers read-only shelf GETs from
  that exact peer only, for a bounded window;
* the reader side runs ``punch-sync <peer-host:port>``: it punches
  toward the peer and syncs from it over UDP. The sync itself is
  the existing verified one — a loopback-only HTTP bridge that
  lives only for the sync forwards each GET over this transport,
  and ``Node.sync_from_url`` runs against the bridge, so
  signature/hash verification, ingest caps, and resumable
  fetching are identical to HTTP sync. No second verification
  path exists to drift.

Wire shape: one request/response per shelf GET. The response body
(the same JSON ``Node.handle_get`` produces for HTTP and relay)
is fragmented into ~1200-byte datagrams with sequence/total; the
client ACKs with a bitmap of the current window; the server
retransmits missing fragments on ACK gaps and on a timer, all
bounded (window, retransmit rounds, body/fragment caps, overall
deadlines). Only the relay's five read-only paths are served:
``/info``, ``/catalog``, ``/peers``, ``/holders``,
``/chunk/<64 hex>``. Malformed datagrams are ignored and counted,
never crashed on.

Anti-amplification / anti-spoofing is the design center, because
UDP source addresses can be spoofed where networks allow it and
a catalog answer is far larger than the request that asks for
it:

* **Return-routability first.** A request without a valid
  challenge cookie gets only a small challenge datagram (no
  larger than the request) carrying a stateless cookie: an HMAC,
  under a per-process secret, over the source address/port, a
  short time bucket, the request id, and the path. Only when the
  client echoes the cookie — proving it can receive at the
  address it claims — do fragments flow. A spoofed source never
  sees the challenge, so it cannot trigger a fragmented response
  at a victim.
* **Exact peer only.** ``punch-serve`` serves the one resolved
  peer address/port the operator named; anything else is ignored
  and counted. (A peer whose NAT mapping toward this machine
  differs from the reflexive address it reported — the symmetric
  tell — is therefore not served; that is an honest limit, and
  the relay remains the fallback.)
* **Agreed token, when set.** Requests carry an HMAC proof of
  the token bound to the request id and path; the token itself
  never travels. A wrong or absent proof gets silence — no
  challenge, no shelf data. The token filters who may ask; it is
  not encryption and not authentication of the answers (anyone
  on the path can read catalog and chunks, and signatures/hashes
  are what protect integrity, exactly as over plain HTTP).
* **Rate limits.** New validated requests pass the same token
  buckets as HTTP serving (catalog vs chunk budgets, per source
  and global); excess gets a small 429 body after the cookie
  proof. Challenge replies are separately paced per source.

Honest limits: both operators must run at roughly the same time
with each other's reflexive address (a rendezvous/signaling
server, ``rendezvous.py``, can exchange the invites in band),
and nothing keeps a mapping alive past the
window. Inside the window both sides keep their mapping warm:
the serving side probes toward the peer every second, and the
syncing side probes whenever it has sent nothing for
``KEEPALIVE_SECONDS`` — so a long local ingest between chunk
fetches does not let the reader's mapping lapse mid-sync.
Endpoint-dependent (symmetric) and carrier-grade NAT may
still fail. The UDP path is not anonymity: both addresses are
visible to each other and to the path. One response is served at
a time and fetching over the bridge is sequential, so this is
slower than a reachable shelf; it exists for the shelves no
inbound TCP can reach and no relay is available for. Relay
serving remains the fallback when punching fails.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import socket
import struct
import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler

from .holepunch import (
    PROBE_BYTES,
    build_probe,
    resolve_peer,
    validate_token,
)
from .httpserver import HANDLER_TIMEOUT_SECONDS, BoundedThreadingHTTPServer
from .ratelimit import CATALOG as RATE_CATALOG
from .ratelimit import CHUNK as RATE_CHUNK
from .ratelimit import RateLimiter

MAGIC = b"CLPT1"
# Same allowlist the relay enforces for peer requests (relay.py).
_PEER_PATH = re.compile(
    r"^/(?:info|catalog|peers|holders|chunk/[0-9a-f]{64})$")

FRAGMENT_PAYLOAD = 1200
WINDOW = 64  # fragments in flight; also the ACK bitmap width
MAX_BODY_BYTES = 64 * 1024**2  # the catalog response cap
MAX_FRAGMENTS = (MAX_BODY_BYTES + FRAGMENT_PAYLOAD - 1) // FRAGMENT_PAYLOAD
MAX_PATH_BYTES = 128
MAX_SECONDS = 3600.0
# Header sizes: magic + kind + request id, then per-kind fields.
_REQ_ID_BYTES = 8
_PROOF_BYTES = 16
_COOKIE_BYTES = 16
_REQUEST_HEADER = len(MAGIC) + 1 + _REQ_ID_BYTES + _PROOF_BYTES + _COOKIE_BYTES
_CHALLENGE_BYTES = len(MAGIC) + 1 + _REQ_ID_BYTES + _COOKIE_BYTES
_FRAGMENT_HEADER = len(MAGIC) + 1 + _REQ_ID_BYTES + 2 + 4 + 4 + 4
_ACK_BYTES = len(MAGIC) + 1 + _REQ_ID_BYTES + 4 + WINDOW // 8
MAX_DATAGRAM_BYTES = _FRAGMENT_HEADER + FRAGMENT_PAYLOAD
# Retransmit pacing: a missing fragment is resent on an ACK gap or
# after this much silence, at most this many timer rounds, and an
# answer nobody ACKs is dropped after the inactivity bound.
RETRANSMIT_SECONDS = 0.3
MAX_RETRANSMIT_ROUNDS = 100
ACTIVE_IDLE_SECONDS = 120.0
# Cookie time bucket: a challenge stays answerable for one to two
# buckets, then the client simply asks again.
_COOKIE_BUCKET_SECONDS = 30
# Challenge pacing per source (burst, refill/second): a challenge
# is small, but a spoofed-source flood must not turn this shelf
# into a reflector aimed at the peer it serves.
_CHALLENGE_BURST = 10.0
_CHALLENGE_PER_SECOND = 2.0
# Client keepalive: while a punch-sync runs, a probe leaves
# whenever nothing has been sent for this long, so the reader's
# NAT mapping does not lapse during local ingest between GETs.
# Well under the shortest UDP mapping timeouts in the wild
# (~30 s); the probe is the same tiny datagram punch-probe uses
# and is never answered.
KEEPALIVE_SECONDS = 15.0
MAX_KEEPALIVE_SECONDS = 60.0


class PunchTransportError(Exception):
    """A punch-transport operation was refused or failed."""


def is_allowlisted_path(path: str) -> bool:
    """The five read-only shelf paths, as the relay allowlists."""
    return isinstance(path, str) and bool(_PEER_PATH.match(path))


def _token_proof(token: str | None, request_id: bytes, path: str) -> bytes:
    if token is None:
        return bytes(_PROOF_BYTES)
    return hmac.new(
        token.encode("ascii"),
        b"cypherlibrary-punch-transport\x00" + request_id
        + path.encode("ascii"),
        hashlib.sha256,
    ).digest()[:_PROOF_BYTES]


def _build_request(token, request_id: bytes, cookie: bytes, path: str) -> bytes:
    return (MAGIC + b"Q" + request_id
            + _token_proof(token, request_id, path) + cookie
            + path.encode("ascii"))


def _build_fragment(request_id, status, sequence, total, body_len, payload):
    return (MAGIC + b"F" + request_id
            + struct.pack(">HIII", status, sequence, total, body_len)
            + payload)


def _build_ack(request_id: bytes, base: int, bitmap: int) -> bytes:
    return (MAGIC + b"A" + request_id
            + struct.pack(">I", base)
            + bitmap.to_bytes(WINDOW // 8, "big"))


def _source_key(source) -> tuple[str, int]:
    return (str(source[0]), int(source[1]))


@dataclass
class PunchServeStats:
    """What one punch-serve window observed and did."""

    peer_address: str = ""
    local_port: int = 0
    seconds: float = 0.0
    probes_sent: int = 0
    probes_received: int = 0
    challenges_sent: int = 0
    requests_served: int = 0
    responses_completed: int = 0
    fragments_sent: int = 0
    fragments_retransmitted: int = 0
    refused_path: int = 0
    rate_limited: int = 0
    ignored_wrong_source: int = 0
    ignored_token_mismatch: int = 0
    ignored_malformed: int = 0
    send_errors: int = 0
    warnings: tuple[str, ...] = field(default_factory=tuple)


class _ActiveResponse:
    __slots__ = ("request_id", "source", "path", "status", "body",
                 "total", "base", "acked", "sent", "highest_acked",
                 "last_activity", "rounds", "started")

    def __init__(self, request_id, source, path, status, body, now):
        self.request_id = request_id
        self.source = source
        self.path = path
        self.status = status
        self.body = body
        self.total = max(
            1, (len(body) + FRAGMENT_PAYLOAD - 1) // FRAGMENT_PAYLOAD)
        self.base = 0
        self.acked: set[int] = set()
        self.sent: set[int] = set()
        self.highest_acked = -1
        self.last_activity = now
        self.rounds = 0
        self.started = now


class PunchServer:
    """Answers allowlisted shelf GETs over punched UDP.

    The datagram core (``handle_datagram``/``tick``) is separate
    from the socket loop so tests can drive it deterministically;
    ``serve_socket`` is the operator-facing window. ``peer`` is
    the one ``(ip, port)`` served, or None to serve any source
    that proves return-routability (the CLI always names a peer).
    ``rate_limiter`` follows the relay convention: None builds the
    default buckets, False disables (trusted test/LAN only).
    """

    def __init__(self, node, peer=None, token: str | None = None,
                 rate_limiter=None, secret: bytes | None = None,
                 now_fn=time.time):
        self.node = node
        self.peer = _source_key(peer) if peer is not None else None
        self.token = validate_token(token)
        self.limiter = (RateLimiter(exempt_loopback=False)
                        if rate_limiter is None
                        else rate_limiter or None)
        self._secret = secret or secrets.token_bytes(32)
        self._now_fn = now_fn
        self.stats = PunchServeStats()
        self._active: _ActiveResponse | None = None
        self._challenge_buckets: dict[tuple[str, int], list[float]] = {}

    # -- challenge cookie -------------------------------------------

    def _cookie(self, source, request_id: bytes, path: str,
                bucket: int) -> bytes:
        message = (f"{source[0]}:{source[1]}|{bucket}|".encode()
                   + request_id + b"|" + path.encode("ascii"))
        return hmac.new(self._secret, message,
                        hashlib.sha256).digest()[:_COOKIE_BYTES]

    def _cookie_valid(self, source, request_id, path, cookie) -> bool:
        bucket = int(self._now_fn() // _COOKIE_BUCKET_SECONDS)
        return any(
            hmac.compare_digest(
                cookie, self._cookie(source, request_id, path, b))
            for b in (bucket, bucket - 1))

    def _challenge_allowed(self, source, now: float) -> bool:
        bucket = self._challenge_buckets.get(source)
        if bucket is None:
            if len(self._challenge_buckets) >= 1024:
                self._challenge_buckets.clear()
            bucket = [_CHALLENGE_BURST, now]
            self._challenge_buckets[source] = bucket
        tokens = min(_CHALLENGE_BURST,
                     bucket[0] + (now - bucket[1]) * _CHALLENGE_PER_SECOND)
        bucket[1] = now
        if tokens < 1.0:
            bucket[0] = tokens
            return False
        bucket[0] = tokens - 1.0
        return True

    # -- fragment sending --------------------------------------------

    def _fragments(self, active: _ActiveResponse, sequences) -> list[bytes]:
        out = []
        for sequence in sequences:
            start = sequence * FRAGMENT_PAYLOAD
            payload = active.body[start:start + FRAGMENT_PAYLOAD]
            out.append(_build_fragment(
                active.request_id, active.status, sequence,
                active.total, len(active.body), payload))
            if sequence in active.sent:
                self.stats.fragments_retransmitted += 1
            active.sent.add(sequence)
            self.stats.fragments_sent += 1
        return out

    def _window_sequences(self, active: _ActiveResponse) -> list[int]:
        end = min(active.total, active.base + WINDOW)
        return [s for s in range(active.base, end)
                if s not in active.acked]

    # -- datagram core ------------------------------------------------

    def handle_datagram(self, data: bytes, source,
                        now: float | None = None) -> list[bytes]:
        """Process one datagram; return datagrams to send back.

        Hostile input is counted and ignored, never raised on.
        Nothing larger than a challenge leaves before the cookie
        proof, and nothing at all leaves for a wrong token.
        """
        now = time.monotonic() if now is None else now
        source = _source_key(source)
        if not isinstance(data, (bytes, bytearray)) \
                or len(data) > MAX_DATAGRAM_BYTES:
            self.stats.ignored_malformed += 1
            return []
        data = bytes(data)
        # Punch probes: counted when they are the peer's, never
        # answered (the serve loop sends its own probes).
        if len(data) == PROBE_BYTES and not data.startswith(MAGIC):
            expected = build_probe(self.token, 0)
            if data[:-4] == expected[:-4]:
                if self.peer is None or source == self.peer:
                    self.stats.probes_received += 1
                else:
                    self.stats.ignored_wrong_source += 1
            else:
                self.stats.ignored_malformed += 1
            return []
        if not data.startswith(MAGIC) or len(data) <= len(MAGIC):
            self.stats.ignored_malformed += 1
            return []
        kind = data[len(MAGIC):len(MAGIC) + 1]
        if kind == b"Q":
            return self._handle_request(data, source, now)
        if kind == b"A":
            return self._handle_ack(data, source, now)
        self.stats.ignored_malformed += 1
        return []

    def _handle_request(self, data, source, now) -> list[bytes]:
        if len(data) <= _REQUEST_HEADER \
                or len(data) > _REQUEST_HEADER + MAX_PATH_BYTES:
            self.stats.ignored_malformed += 1
            return []
        offset = len(MAGIC) + 1
        request_id = data[offset:offset + _REQ_ID_BYTES]
        proof = data[offset + _REQ_ID_BYTES:
                     offset + _REQ_ID_BYTES + _PROOF_BYTES]
        cookie = data[offset + _REQ_ID_BYTES + _PROOF_BYTES:
                      _REQUEST_HEADER]
        try:
            path = data[_REQUEST_HEADER:].decode("ascii")
        except UnicodeDecodeError:
            self.stats.ignored_malformed += 1
            return []
        if not path.startswith("/") or any(
                not char.isprintable() or char.isspace()
                or char in "?#" for char in path):
            self.stats.ignored_malformed += 1
            return []
        if self.peer is not None and source != self.peer:
            self.stats.ignored_wrong_source += 1
            return []
        if not hmac.compare_digest(
                proof, _token_proof(self.token, request_id, path)):
            # Wrong/absent token proof: silence, no challenge —
            # a stranger learns nothing and reflects nothing.
            self.stats.ignored_token_mismatch += 1
            return []
        active = self._active
        if active is not None and active.request_id == request_id \
                and active.source == source and active.path == path:
            return []  # duplicate request; ACKs/timer drive resends
        if not self._cookie_valid(source, request_id, path, cookie):
            if not self._challenge_allowed(source, now):
                return []
            bucket = int(self._now_fn() // _COOKIE_BUCKET_SECONDS)
            self.stats.challenges_sent += 1
            return [MAGIC + b"C" + request_id
                    + self._cookie(source, request_id, path, bucket)]
        # Return-routability proven: now shelf data may flow.
        if not is_allowlisted_path(path):
            self.stats.refused_path += 1
            status, payload = 403, {"error": "path is not a shelf path"}
        else:
            wait = None
            if self.limiter is not None:
                kind = RATE_CHUNK if path.startswith("/chunk/") \
                    else RATE_CATALOG
                wait = self.limiter.check(source[0], kind)
            if wait is not None:
                self.stats.rate_limited += 1
                status, payload = 429, {
                    "error": "rate limited",
                    "retry_after_seconds": round(wait, 3)}
            else:
                status, payload = self.node.handle_get(path)
        body = json.dumps(payload).encode("utf-8")
        if len(body) > MAX_BODY_BYTES:
            status = 503
            body = json.dumps(
                {"error": "answer over the punch-transport cap"}
            ).encode("utf-8")
        self._active = _ActiveResponse(
            request_id, source, path, status, body, now)
        self.stats.requests_served += 1
        return self._fragments(self._active,
                                self._window_sequences(self._active))

    def _handle_ack(self, data, source, now) -> list[bytes]:
        if len(data) != _ACK_BYTES:
            self.stats.ignored_malformed += 1
            return []
        active = self._active
        offset = len(MAGIC) + 1
        request_id = data[offset:offset + _REQ_ID_BYTES]
        if active is None or request_id != active.request_id \
                or source != active.source:
            return []  # stale ACK for a finished/replaced answer
        base, = struct.unpack(
            ">I", data[offset + _REQ_ID_BYTES:
                       offset + _REQ_ID_BYTES + 4])
        bitmap = int.from_bytes(data[offset + _REQ_ID_BYTES + 4:], "big")
        if base > active.total:
            self.stats.ignored_malformed += 1
            return []
        progressed = False
        for sequence in range(min(base, active.total)):
            if sequence not in active.acked:
                active.acked.add(sequence)
                progressed = True
        for bit in range(WINDOW):
            sequence = base + bit
            if bitmap >> (WINDOW - 1 - bit) & 1 \
                    and sequence < active.total \
                    and sequence not in active.acked:
                active.acked.add(sequence)
                progressed = True
        if active.acked:
            active.highest_acked = max(active.highest_acked,
                                       max(active.acked))
        while active.base < active.total \
                and active.base in active.acked:
            active.base += 1
            progressed = True
        active.last_activity = now
        if active.base >= active.total:
            self._active = None
            self.stats.responses_completed += 1
            return []
        if not progressed:
            return []  # identical ACK; the timer handles resends
        # Send newly in-window fragments, plus gaps below the
        # highest ACKed fragment (known missing, not in flight
        # speculation past the window).
        sequences = [s for s in self._window_sequences(active)
                     if s not in active.sent
                     or s < active.highest_acked]
        return self._fragments(active, sequences)

    def tick(self, now: float | None = None) -> list[bytes]:
        """Timer work: retransmit an unACKed window, bounded."""
        now = time.monotonic() if now is None else now
        active = self._active
        if active is None:
            return []
        if now - active.last_activity > ACTIVE_IDLE_SECONDS \
                or active.rounds >= MAX_RETRANSMIT_ROUNDS:
            self._active = None
            return []
        if now - active.last_activity < RETRANSMIT_SECONDS:
            return []
        active.rounds += 1
        active.last_activity = now
        return self._fragments(active, self._window_sequences(active))

    # -- socket loop ---------------------------------------------------

    def serve_socket(self, sock, seconds: float,
                     probe_interval: float = 1.0,
                     stop_event: threading.Event | None = None
                     ) -> PunchServeStats:
        """Serve on a bound UDP socket for a bounded window.

        Sends punch probes toward the peer (when one is named) so
        this side's NAT mapping opens toward it, while answering
        its GETs. Returns when the window ends or ``stop_event``
        is set (tests, Ctrl+C handling in the CLI wrapper).
        """
        if not 0 < seconds <= MAX_SECONDS:
            raise PunchTransportError(
                f"seconds must be above 0 and at most {MAX_SECONDS:g}")
        started = time.monotonic()
        deadline = started + seconds
        next_probe = started
        sequence = 0
        try:
            self.stats.local_port = sock.getsockname()[1]
        except (OSError, IndexError, TypeError):
            pass
        while True:
            now = time.monotonic()
            if now >= deadline or (stop_event is not None
                                   and stop_event.is_set()):
                break
            if self.peer is not None and now >= next_probe:
                try:
                    sock.sendto(build_probe(self.token, sequence),
                                self.peer)
                    self.stats.probes_sent += 1
                except OSError:
                    self.stats.send_errors += 1
                sequence += 1
                next_probe = now + probe_interval
            for reply in self.tick(now):
                self._send(sock, reply)
            sock.settimeout(min(0.05, max(0.001, deadline - now)))
            try:
                data, source = sock.recvfrom(65536)
            except (TimeoutError, socket.timeout):
                continue
            except OSError:
                continue  # e.g. ICMP unreachable surfaced by the OS
            for reply in self.handle_datagram(data, source):
                self._send(sock, reply, source)
        self.stats.seconds = time.monotonic() - started
        return self.stats

    def _send(self, sock, data: bytes, source=None) -> None:
        target = source if source is not None else self.peer
        if target is None:
            return
        try:
            sock.sendto(data, target)
        except OSError:
            self.stats.send_errors += 1


class PunchClient:
    """Fetches allowlisted shelf GETs from one peer over UDP.

    One GET at a time (a lock serializes the bridge's handler
    threads): sequential fetching is slower than a reachable
    shelf and is the honest first-slice cost. ``deadline`` (a
    monotonic timestamp) bounds every fetch by the operator's
    window, whichever is sooner.
    """

    def __init__(self, sock, peer, token: str | None = None,
                 deadline: float | None = None):
        self.sock = sock
        self.peer = _source_key(peer)
        self.token = validate_token(token)
        self.deadline = deadline
        self._lock = threading.Lock()
        self._probe_lock = threading.Lock()
        self._probe_sequence = 0
        self._last_sent_at = time.monotonic()
        self._keepalive_stop: threading.Event | None = None
        self._keepalive_thread: threading.Thread | None = None
        self.ignored_malformed = 0
        self.ignored_wrong_source = 0
        self.probes_received = 0
        self.keepalives_sent = 0
        self.last_error: str | None = None

    def _send(self, data: bytes) -> None:
        self._last_sent_at = time.monotonic()
        try:
            self.sock.sendto(data, self.peer)
        except OSError:
            pass  # the retry loop / deadline reports the failure

    def punch_once(self) -> None:
        """One probe toward the peer (opens this side's mapping)."""
        with self._probe_lock:
            sequence = self._probe_sequence
            self._probe_sequence += 1
        self._send(build_probe(self.token, sequence))

    def start_keepalive(
            self, interval: float = KEEPALIVE_SECONDS) -> None:
        """Probe the peer whenever this side has been idle.

        Runs until ``stop_keepalive``; starting twice is a no-op.
        Only idle time counts — while GETs are flowing the
        traffic itself keeps the mapping warm and no extra probe
        leaves. The thread is a daemon and sends nothing after
        the stop event is set, so it never outlives the window
        ``run_punch_sync`` opened.
        """
        _validate_keepalive(interval)
        if self._keepalive_thread is not None \
                and self._keepalive_thread.is_alive():
            return
        stop = threading.Event()
        self._keepalive_stop = stop

        def run() -> None:
            while not stop.is_set():
                idle = time.monotonic() - self._last_sent_at
                if idle >= interval:
                    self.punch_once()
                    self.keepalives_sent += 1
                    continue
                # Wake at the idle deadline, but at least once a
                # second so fresh traffic postpones the probe.
                stop.wait(min(interval - idle, 1.0))

        self._keepalive_thread = threading.Thread(
            target=run, name="punch-keepalive", daemon=True)
        self._keepalive_thread.start()

    def stop_keepalive(self) -> None:
        """Stop the keepalive thread, if any; safe to repeat."""
        if self._keepalive_stop is not None:
            self._keepalive_stop.set()
        thread = self._keepalive_thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2.0)
        self._keepalive_stop = None
        self._keepalive_thread = None

    def get(self, path: str, timeout: float = 30.0):
        """One shelf GET: returns ``(status, body_bytes)``.

        Raises PunchTransportError when the window/deadline ends
        without a complete answer — a peer that never punches
        back, a wrong token (silence by design), or loss past
        the retransmit bounds. Integrity is not decided here:
        the sync above verifies signatures and hashes.
        """
        if not isinstance(path, str) or not path.startswith("/") \
                or len(path) > MAX_PATH_BYTES:
            raise PunchTransportError(f"not a shelf path: {path!r}")
        with self._lock:
            return self._get(path, timeout)

    def _get(self, path: str, timeout: float):
        end = time.monotonic() + timeout
        if self.deadline is not None:
            end = min(end, self.deadline)
        request_id = secrets.token_bytes(_REQ_ID_BYTES)
        cookie = bytes(_COOKIE_BYTES)
        fragments: dict[int, bytes] = {}
        status = None
        total = None
        body_len = None
        self.punch_once()
        self._send(_build_request(self.token, request_id, cookie, path))
        last_send = time.monotonic()
        last_ack = 0.0
        since_ack = 0
        while True:
            now = time.monotonic()
            if now >= end:
                self.last_error = (
                    f"no complete answer for {path} from "
                    f"{self.peer[0]}:{self.peer[1]} before the "
                    "window ended (the peer may not be punching "
                    "at the same time, the token may differ, or "
                    "either NAT may be endpoint-dependent or "
                    "carrier-grade; a relay is the fallback)")
                raise PunchTransportError(self.last_error)
            # Resend the request until fragments flow (the first
            # request or challenge may be lost, and each resend
            # also re-punches); after that, ACKs drive resends.
            if total is None and now - last_send >= RETRANSMIT_SECONDS:
                self.punch_once()
                self._send(_build_request(
                    self.token, request_id, cookie, path))
                last_send = now
            elif total is not None and (
                    since_ack >= 16 or now - last_ack >= 0.1):
                self._send_ack(request_id, fragments, total)
                last_ack = now
                since_ack = 0
            self.sock.settimeout(min(0.05, max(0.001, end - now)))
            try:
                data, source = self.sock.recvfrom(65536)
            except (TimeoutError, socket.timeout):
                continue
            except OSError:
                continue
            if _source_key(source) != self.peer:
                self.ignored_wrong_source += 1
                continue
            if len(data) == PROBE_BYTES and not data.startswith(MAGIC):
                expected = build_probe(self.token, 0)
                if data[:-4] == expected[:-4]:
                    self.probes_received += 1
                else:
                    self.ignored_malformed += 1
                continue
            if not data.startswith(MAGIC) or len(data) <= len(MAGIC) \
                    or len(data) > MAX_DATAGRAM_BYTES:
                self.ignored_malformed += 1
                continue
            kind = data[len(MAGIC):len(MAGIC) + 1]
            offset = len(MAGIC) + 1
            if kind == b"C":
                if len(data) != _CHALLENGE_BYTES \
                        or data[offset:offset + _REQ_ID_BYTES] != request_id:
                    self.ignored_malformed += 1
                    continue
                cookie = data[offset + _REQ_ID_BYTES:]
                self._send(_build_request(
                    self.token, request_id, cookie, path))
                last_send = time.monotonic()
                continue
            if kind != b"F" or len(data) < _FRAGMENT_HEADER:
                self.ignored_malformed += 1
                continue
            frag_id = data[offset:offset + _REQ_ID_BYTES]
            frag_status, sequence, frag_total, frag_body_len = \
                struct.unpack(
                    ">HIII",
                    data[offset + _REQ_ID_BYTES:_FRAGMENT_HEADER])
            payload = data[_FRAGMENT_HEADER:]
            if frag_id != request_id or frag_total < 1 \
                    or frag_total > MAX_FRAGMENTS \
                    or frag_body_len > MAX_BODY_BYTES \
                    or sequence >= frag_total \
                    or frag_total != max(
                        1, (frag_body_len + FRAGMENT_PAYLOAD - 1)
                        // FRAGMENT_PAYLOAD) \
                    or len(payload) != min(
                        FRAGMENT_PAYLOAD,
                        frag_body_len - sequence * FRAGMENT_PAYLOAD) \
                    or (status is not None and (
                        frag_status != status or frag_total != total
                        or frag_body_len != body_len)):
                self.ignored_malformed += 1
                continue
            status, total, body_len = frag_status, frag_total, frag_body_len
            if sequence not in fragments:
                fragments[sequence] = payload
                since_ack += 1
            if len(fragments) >= total:
                body = b"".join(fragments[s] for s in range(total))
                if len(body) != body_len:
                    raise PunchTransportError(
                        f"answer for {path} assembled to the wrong "
                        "length; refusing it")
                # Final ACK, twice: if both are lost the server's
                # bounded retransmits still end the answer.
                self._send_ack(request_id, fragments, total)
                self._send_ack(request_id, fragments, total)
                return status, body

    def _send_ack(self, request_id, fragments, total) -> None:
        base = 0
        while base < total and base in fragments:
            base += 1
        bitmap = 0
        for bit in range(WINDOW):
            if base + bit in fragments:
                bitmap |= 1 << (WINDOW - 1 - bit)
        self._send(_build_ack(request_id, base, bitmap))


def make_punch_bridge(client: PunchClient, timeout: float = 30.0):
    """Loopback-only HTTP bridge forwarding GETs over UDP.

    Exists only for one ``punch-sync``: ``sync_from_url`` against
    this bridge is the existing verified sync, unchanged. Binds
    127.0.0.1 on an OS-picked port; non-allowlisted paths are
    refused locally and never reach the UDP transport.
    """

    class Handler(BaseHTTPRequestHandler):
        timeout = HANDLER_TIMEOUT_SECONDS

        def log_message(self, *args):
            pass

        def _send(self, status, body, retry_after=None):
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            if retry_after is not None:
                self.send_header(
                    "Retry-After", str(max(1, int(retry_after))))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def do_GET(self):
            if not is_allowlisted_path(self.path):
                self._send(404, json.dumps(
                    {"error": "not found"}).encode())
                return
            try:
                status, body = client.get(self.path, timeout=timeout)
            except PunchTransportError as error:
                self._send(502, json.dumps(
                    {"error": str(error)}).encode())
                return
            retry_after = None
            if status == 429:
                try:
                    retry_after = json.loads(body).get(
                        "retry_after_seconds")
                except (ValueError, AttributeError):
                    retry_after = None
            self._send(status, body, retry_after=retry_after)

        def _method_not_allowed(self):
            self._send(405, json.dumps(
                {"error": "method not allowed"}).encode())

        do_POST = _method_not_allowed
        do_PUT = _method_not_allowed
        do_DELETE = _method_not_allowed
        do_PATCH = _method_not_allowed
        do_HEAD = _method_not_allowed
        do_OPTIONS = _method_not_allowed
        do_TRACE = _method_not_allowed

    return BoundedThreadingHTTPServer(
        ("127.0.0.1", 0), Handler, max_connections=8,
        busy_error="punch bridge busy")


# -- operator entry points ----------------------------------------------


def _validate_keepalive(interval: float) -> None:
    if not isinstance(interval, (int, float)) \
            or isinstance(interval, bool) \
            or not 0 < interval <= MAX_KEEPALIVE_SECONDS:
        raise PunchTransportError(
            "keepalive interval must be above 0 and at most "
            f"{MAX_KEEPALIVE_SECONDS:g} seconds")


def _validate_window(local_port: int, seconds: float) -> None:
    if not isinstance(local_port, int) \
            or isinstance(local_port, bool) \
            or not (local_port == 0 or 1024 <= local_port <= 65535):
        raise PunchTransportError(
            "local port must be 0 (OS picks) or 1024-65535")
    if not 0 < seconds <= MAX_SECONDS:
        raise PunchTransportError(
            f"seconds must be above 0 and at most {MAX_SECONDS:g}")


def _bind(family, local_port: int, sock_factory=None):
    sock = (sock_factory(family) if sock_factory is not None
            else socket.socket(family, socket.SOCK_DGRAM))
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 * 1024**2)
    except (OSError, AttributeError):
        pass  # a smaller receive buffer only costs retransmits
    bind_host = "::" if family == socket.AF_INET6 else "0.0.0.0"
    try:
        sock.bind((bind_host, local_port))
    except OSError as error:
        sock.close()
        raise PunchTransportError(
            f"cannot bind local UDP port {local_port}: {error} "
            "(another process may hold it)") from error
    return sock


def _peer_label(sockaddr) -> str:
    host = f"[{sockaddr[0]}]" if ":" in str(sockaddr[0]) else sockaddr[0]
    return f"{host}:{sockaddr[1]}"


def run_punch_serve(node, peer: str, local_port: int = 0,
                    token: str | None = None, seconds: float = 300.0,
                    sock_factory=None, resolver=None, on_ready=None,
                    stop_event: threading.Event | None = None,
                    rate_limiter=None) -> PunchServeStats:
    """Serve this shelf to one punching peer for a bounded window."""
    token = validate_token(token)
    _validate_window(local_port, seconds)
    family, sockaddr, warnings = resolve_peer(peer, token, resolver)
    sock = _bind(family, local_port, sock_factory)
    server = PunchServer(node, peer=_source_key(sockaddr), token=token,
                         rate_limiter=rate_limiter)
    server.stats.peer_address = _peer_label(sockaddr)
    server.stats.warnings = warnings
    try:
        if on_ready is not None:
            on_ready(sock.getsockname()[1], server.stats.peer_address,
                     warnings)
        return server.serve_socket(sock, seconds, stop_event=stop_event)
    finally:
        sock.close()


def run_punch_sync(node, peer: str, local_port: int = 0,
                   token: str | None = None, seconds: float = 120.0,
                   sock_factory=None, resolver=None, on_ready=None,
                   keepalive_seconds: float = KEEPALIVE_SECONDS):
    """Punch toward a peer and sync this shelf from it over UDP.

    Returns the existing sync report. The loopback bridge lives
    only for this call; verification is ``sync_from_url``'s.
    """
    token = validate_token(token)
    _validate_window(local_port, seconds)
    _validate_keepalive(keepalive_seconds)
    family, sockaddr, warnings = resolve_peer(peer, token, resolver)
    sock = _bind(family, local_port, sock_factory)
    deadline = time.monotonic() + seconds
    client = PunchClient(sock, _source_key(sockaddr), token=token,
                         deadline=deadline)
    bridge = make_punch_bridge(client, timeout=seconds)
    thread = threading.Thread(target=bridge.serve_forever, daemon=True)
    thread.start()
    # Keep this side's NAT mapping warm while the sync ingests
    # locally between GETs; stopped before the socket closes.
    client.start_keepalive(keepalive_seconds)
    try:
        if on_ready is not None:
            on_ready(sock.getsockname()[1], _peer_label(sockaddr),
                     warnings)
        # Punch before the catalog request so the peer's filter
        # sees this side first; the request retries keep punching.
        client.punch_once()
        url = f"http://127.0.0.1:{bridge.server_address[1]}"
        try:
            return node.sync_from_url(
                url, timeout=seconds + 30.0,
                source_label=f"punch-udp://{_peer_label(sockaddr)}")
        except Exception:
            # The bridge answered 502 with the transport's reason;
            # the sync client surfaces only the HTTP status, so
            # re-raise the reason the operator can act on.
            if client.last_error:
                raise PunchTransportError(client.last_error) from None
            raise
    finally:
        client.stop_keepalive()
        bridge.shutdown()
        bridge.server_close()
        sock.close()
