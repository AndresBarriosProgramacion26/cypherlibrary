"""Relay serving for shelves no inbound connection can reach.

Port mapping (UPnP / NAT-PMP / PCP) traverses one home router, but
carrier-grade NAT and double NAT still win: the shelf can dial out,
nobody can dial in, so it stays pull-only and its copies help no one
else. A relay closes that gap with the one direction that works —
the shelf dials *out* to a relay someone reachable runs, and peer
requests travel back down that outbound connection:

* the relay operator runs ``relay-serve`` and shares a registration
  token with the shelf owners they are willing to carry;
* a shelf runs ``serve --via-relay <relay-url>``, registers a stable
  shelf id (kept, with its secret, in ``relay.json`` in the data
  directory, per relay, owner-only), then long-polls the relay for
  peer requests and posts each answer back;
* peers sync from ``<relay-url>/s/<shelf-id>`` exactly as from a
  directly reachable shelf — same ``/catalog``, ``/chunk/<id>``,
  ``/peers``, ``/holders``, ``/info`` answers, produced by the same
  :meth:`Node.handle_get` code, so a relayed shelf serves nothing a
  direct shelf would not.

Trust, honestly: the relay is a carrier, not an authority. It can
withhold, delay, or drop answers, and it *sees* the catalog and
chunks it carries (run the relay over HTTPS and it still sees them;
only the path to it is encrypted). It cannot forge: records and
collections are signed, chunks are hash-checked, and a tampered
answer fails the syncing peer's verification exactly as a tampered
direct answer would. Registration is token-gated so a relay is not
an open proxy for strangers, peer requests are allowlisted to the
five read-only shelf paths and rate-limited per client address at
the relay, handler threads and socket inactivity are bounded so a
flood or slow-loris clients cannot pin the relay, hostile field
types are refused rather than crashed on, and the shelf applies
its own rate limiter before answering. A shelf id is derived from
its secret (the first 128 bits of a domain-separated SHA-256), and
registration refuses an id that does not match the secret presented,
so another shelf cannot steal a relayed address peers already know
— not while it is live, not after the relay prunes it for idleness,
and not after the relay restarts and forgets every shelf: claiming
the id means presenting a secret that hashes to it. Identities
minted before ids were derived move once, on first load, to the id
their existing secret derives; re-announce the printed address.
Nothing here is anonymity: the relay knows the shelf's address, and
peers know the relay's. Hole punching (no carrier at all) exists
as a first slice (``punch-serve``/``punch-sync``), but it needs
both operators present at once; a relay is the reachable friend
for every other hour, not magic.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .httpserver import HANDLER_TIMEOUT_SECONDS, BoundedThreadingHTTPServer
from .ratelimit import CATALOG as RATE_CATALOG
from .ratelimit import CHUNK as RATE_CHUNK
from .ratelimit import RateLimiter
from .statefile import loads_bounded_json, read_state_json

MAX_SHELVES = 64
MAX_QUEUED_PER_SHELF = 32
# Handler threads are bounded like a direct shelf's: peer requests
# wait up to PEER_WAIT_SECONDS and polls up to POLL_WAIT_SECONDS, so
# an uncapped relay lets a flood (or slow-loris clients that never
# finish a request) pin unbounded threads. The default leaves room
# for every carried shelf to long-poll at once plus peer traffic.
MAX_CONCURRENT_REQUESTS = 256
# Socket inactivity bound per handler lives in httpserver.py
# (HANDLER_TIMEOUT_SECONDS, imported above): a client that stops
# sending mid-headers or mid-body loses its thread instead of
# holding it forever. Long-polls and peer waits are not socket
# reads, so this does not cut them short.
MAX_RESPONSE_BYTES = 64 * 1024**2
# A response travels base64 inside JSON, so the POST cap is larger.
MAX_POST_BYTES = MAX_RESPONSE_BYTES * 4 // 3 + 65536
MAX_REGISTER_BYTES = 4096
# relay.json holds one small identity per relay this shelf uses;
# 64 KiB is room for hundreds of them (the same bound the PCP
# mapping state uses). A larger file is refused unread, never
# parsed whole and never overwritten.
MAX_IDENTITIES_BYTES = 64 * 1024
PEER_WAIT_SECONDS = 30.0
POLL_WAIT_SECONDS = 20.0
SHELF_IDLE_SECONDS = 180.0

_SHELF_ID = re.compile(r"^[0-9a-f]{32}$")
_PEER_PATH = re.compile(
    r"^/(?:info|catalog|peers|holders|chunk/[0-9a-f]{64})$")
_REQUEST_ID = re.compile(r"^[0-9a-f]{32}$")


class RelayError(Exception):
    """A relay operation was refused or failed."""


def _secret_hash(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def shelf_id_for_secret(secret: str) -> str:
    """The shelf id a secret claims: 128 bits of a domain-separated
    hash of the secret. The relay keeps no memory of pruned or
    pre-restart shelves, so the id itself must prove the claim —
    anyone who knows only the id (it is in the announced address)
    would need a preimage to register it with another secret."""
    return hashlib.sha256(
        b"cypherlibrary-relay-shelf\0" + secret.encode("utf-8")
    ).hexdigest()[:32]


class _Pending:
    __slots__ = ("request_id", "path", "event", "status", "body",
                 "retry_after")

    def __init__(self, request_id: str, path: str):
        self.request_id = request_id
        self.path = path
        self.event = threading.Event()
        self.status = 0
        self.body = b""
        self.retry_after = None


class _Shelf:
    __slots__ = ("secret_hash", "queue", "pending", "last_seen",
                 "condition")

    def __init__(self, secret_hash: str):
        self.secret_hash = secret_hash
        self.queue: list[_Pending] = []
        self.pending: dict[str, _Pending] = {}
        self.last_seen = time.monotonic()
        self.condition = threading.Condition()


class Relay:
    """In-memory relay state; the HTTP handler below is its face.

    Kept separate from the handler so tests can drive registration,
    queueing, and answering without sockets, and so the caps live in
    one place.
    """

    def __init__(self, registration_token: str,
                 peer_wait: float = PEER_WAIT_SECONDS,
                 poll_wait: float = POLL_WAIT_SECONDS):
        if not isinstance(registration_token, str) \
                or not registration_token:
            raise RelayError("a relay needs a registration token")
        self._token = registration_token
        self.peer_wait = peer_wait
        self.poll_wait = poll_wait
        self._shelves: dict[str, _Shelf] = {}
        self._lock = threading.Lock()

    def _prune(self) -> None:
        now = time.monotonic()
        stale = [sid for sid, shelf in self._shelves.items()
                 if now - shelf.last_seen > SHELF_IDLE_SECONDS
                 and not shelf.pending]
        for sid in stale:
            del self._shelves[sid]

    def register(self, token: str, shelf_id: str, secret: str) -> None:
        # Hostile JSON types are refused, never crashed on; the
        # token compare runs on bytes because compare_digest on
        # strings rejects non-ASCII (an operator token, or a
        # hostile bearer header, may contain it).
        if not isinstance(token, str) or not hmac.compare_digest(
                token.encode("utf-8"), self._token.encode("utf-8")):
            raise RelayError("bad registration token")
        if not isinstance(shelf_id, str) or not _SHELF_ID.match(shelf_id):
            raise RelayError("shelf id must be 32 hex characters")
        if not isinstance(secret, str) or len(secret) < 32:
            raise RelayError("shelf secret too short")
        if not hmac.compare_digest(
                shelf_id, shelf_id_for_secret(secret)):
            raise RelayError("shelf id does not match its secret")
        with self._lock:
            self._prune()
            shelf = self._shelves.get(shelf_id)
            if shelf is not None:
                if not hmac.compare_digest(
                        shelf.secret_hash, _secret_hash(secret)):
                    raise RelayError(
                        "that shelf id is registered with another secret")
                shelf.last_seen = time.monotonic()
                return
            if len(self._shelves) >= MAX_SHELVES:
                raise RelayError("relay is carrying its shelf limit")
            self._shelves[shelf_id] = _Shelf(_secret_hash(secret))

    def _shelf(self, shelf_id: str, secret: str) -> _Shelf:
        if not isinstance(shelf_id, str) or not isinstance(secret, str):
            raise RelayError("unknown shelf or bad secret")
        with self._lock:
            shelf = self._shelves.get(shelf_id)
        if shelf is None or not hmac.compare_digest(
                shelf.secret_hash, _secret_hash(secret)):
            raise RelayError("unknown shelf or bad secret")
        return shelf

    def peer_request(self, shelf_id: str, path: str):
        """Queue one peer GET and wait for the shelf's answer.

        Returns ``(status, body, retry_after)``. Raises RelayError
        for an unknown shelf, a path outside the allowlist, a full
        queue, or a shelf that does not answer in time — the peer
        sees a plain failure, never a fabricated answer.
        """
        if not isinstance(path, str) or not _PEER_PATH.match(path):
            raise RelayError("path is not a shelf path")
        if not isinstance(shelf_id, str):
            raise RelayError("no such shelf on this relay")
        with self._lock:
            shelf = self._shelves.get(shelf_id)
        if shelf is None:
            raise RelayError("no such shelf on this relay")
        pending = _Pending(secrets.token_hex(16), path)
        with shelf.condition:
            if len(shelf.pending) >= MAX_QUEUED_PER_SHELF:
                raise RelayError("shelf queue is full")
            shelf.pending[pending.request_id] = pending
            shelf.queue.append(pending)
            shelf.condition.notify_all()
        answered = pending.event.wait(self.peer_wait)
        with shelf.condition:
            shelf.pending.pop(pending.request_id, None)
            if pending in shelf.queue:
                shelf.queue.remove(pending)
        if not answered:
            raise RelayError("shelf did not answer in time")
        return pending.status, pending.body, pending.retry_after

    def poll(self, shelf_id: str, secret: str):
        """Long-poll for the next queued peer request, or None."""
        shelf = self._shelf(shelf_id, secret)
        deadline = time.monotonic() + self.poll_wait
        with shelf.condition:
            shelf.last_seen = time.monotonic()
            while not shelf.queue:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return None
                shelf.condition.wait(remaining)
            pending = shelf.queue.pop(0)
            shelf.last_seen = time.monotonic()
            return pending.request_id, pending.path

    def respond(self, shelf_id: str, secret: str, request_id: str,
                status: int, body: bytes, retry_after=None) -> None:
        shelf = self._shelf(shelf_id, secret)
        if not isinstance(request_id, str) \
                or not _REQUEST_ID.match(request_id):
            raise RelayError("bad request id")
        if isinstance(status, bool) or not isinstance(status, int) \
                or status not in (200, 404, 429, 503):
            raise RelayError("shelf may only answer 200/404/429/503")
        if not isinstance(body, (bytes, bytearray)) \
                or len(body) > MAX_RESPONSE_BYTES:
            raise RelayError("answer over the size cap")
        with shelf.condition:
            shelf.last_seen = time.monotonic()
            pending = shelf.pending.get(request_id)
            if pending is None:
                raise RelayError("no such pending request")
            pending.status = status
            pending.body = body
            pending.retry_after = retry_after
            pending.event.set()


def make_relay_server(relay: Relay, host: str = "127.0.0.1",
                      port: int = 0,
                      rate_limiter: RateLimiter | bool | None = None,
                      tls_context=None,
                      max_concurrent_requests: int =
                      MAX_CONCURRENT_REQUESTS) -> ThreadingHTTPServer:
    if isinstance(max_concurrent_requests, bool) \
            or not isinstance(max_concurrent_requests, int) \
            or max_concurrent_requests < 1:
        raise RelayError("max_concurrent_requests must be at least 1")
    limiter = RateLimiter() if rate_limiter is None else rate_limiter or None

    class Handler(BaseHTTPRequestHandler):
        timeout = HANDLER_TIMEOUT_SECONDS

        def log_message(self, *args):
            pass

        def _send(self, status, body, retry_after=None):
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            if retry_after is not None:
                self.send_header("Retry-After", str(max(1, int(retry_after))))
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status, payload, retry_after=None):
            self._send(status, json.dumps(payload).encode(), retry_after)

        def _read_json(self, cap):
            length = self.headers.get("Content-Length")
            try:
                length = int(length)
            except (TypeError, ValueError):
                raise RelayError("missing Content-Length")
            if length < 0 or length > cap:
                raise RelayError("body over the size cap")
            raw = self.rfile.read(length)
            try:
                payload = loads_bounded_json(raw)
            except ValueError:
                raise RelayError("body is not JSON")
            if not isinstance(payload, dict):
                raise RelayError("body is not an object")
            return payload

        def _bearer(self):
            header = self.headers.get("Authorization", "")
            return header[7:] if header.startswith("Bearer ") else ""

        # The connection cap (httpserver.py) is taken before a
        # thread exists, so peer waits, long-polls, partial
        # requests, and TLS handshakes all count against it;
        # excess connections get an honest 503 (plain HTTP) or a
        # closed socket (HTTPS), not a new thread.
        def do_GET(self):
            self._get()

        def do_POST(self):
            self._post()

        def _get(self):
            try:
                if self.path.startswith("/s/"):
                    self._peer()
                elif self.path.startswith("/relay/poll/"):
                    shelf_id = self.path.removeprefix("/relay/poll/")
                    got = relay.poll(shelf_id, self._bearer())
                    if got is None:
                        self._json(204, {})
                    else:
                        self._json(200, {"request_id": got[0],
                                         "path": got[1]})
                else:
                    self._json(404, {"error": "not found"})
            except RelayError as error:
                self._json(502, {"error": str(error)})
            except (BrokenPipeError, ConnectionResetError):
                pass

        def _peer(self):
            rest = self.path.removeprefix("/s/")
            shelf_id, _, tail = rest.partition("/")
            path = "/" + tail
            if limiter is not None:
                kind = RATE_CHUNK if path.startswith("/chunk/") \
                    else RATE_CATALOG
                wait = limiter.check(self.client_address[0], kind)
                if wait is not None:
                    self._json(429, {"error": "rate limited",
                                     "retry_after_seconds": round(wait, 3)},
                               retry_after=wait)
                    return
            try:
                status, body, retry_after = relay.peer_request(
                    shelf_id, path)
            except RelayError as error:
                self._json(502, {"error": str(error)})
                return
            self._send(status, body, retry_after)

        def _post(self):
            try:
                if self.path == "/relay/register":
                    payload = self._read_json(MAX_REGISTER_BYTES)
                    relay.register(
                        self._bearer(),
                        payload.get("shelf_id", ""),
                        payload.get("secret", ""))
                    self._json(200, {"registered": True})
                elif self.path.startswith("/relay/respond/"):
                    shelf_id = self.path.removeprefix("/relay/respond/")
                    payload = self._read_json(MAX_POST_BYTES)
                    try:
                        body = base64.b64decode(
                            payload.get("body_b64", ""), validate=True)
                    except (ValueError, TypeError):
                        raise RelayError("body_b64 is not base64")
                    retry = payload.get("retry_after")
                    relay.respond(
                        shelf_id, self._bearer(),
                        payload.get("request_id", ""),
                        payload.get("status", 0), body,
                        retry if isinstance(retry, (int, float))
                        and 0 < retry <= 3600 else None)
                    self._json(200, {"answered": True})
                else:
                    self._json(404, {"error": "not found"})
            except RelayError as error:
                self._json(400, {"error": str(error)})
            except (BrokenPipeError, ConnectionResetError):
                pass

    return BoundedThreadingHTTPServer(
        (host, port), Handler,
        max_connections=max_concurrent_requests,
        tls_context=tls_context,
        busy_error="relay busy",
    )


# -- shelf side ----------------------------------------------------------

def load_or_create_relay_identity(data_dir: Path, relay_url: str):
    """Stable (shelf_id, secret) for one relay, persisted owner-only.

    A corrupt identity file fails closed: silently minting a new id
    would move the shelf to a new relay address peers do not know.
    """
    path = Path(data_dir) / "relay.json"
    origin = relay_url.rstrip("/")
    identities = {}
    # lexists: a dangling symlink at relay.json is present-but-
    # unreadable identity state, not a fresh shelf — minting over
    # it would silently move the shelf to a new relay address.
    if os.path.lexists(path):
        try:
            identities = read_state_json(path, MAX_IDENTITIES_BYTES)
        except (OSError, ValueError) as error:
            raise RelayError(f"relay.json is unreadable: {error}")
        if not isinstance(identities, dict):
            raise RelayError("relay.json is not an object")
        entry = identities.get(origin)
        if entry is not None:
            if not isinstance(entry, dict) \
                    or not isinstance(entry.get("shelf_id"), str) \
                    or not _SHELF_ID.match(entry["shelf_id"]) \
                    or not isinstance(entry.get("secret"), str) \
                    or len(entry["secret"]) < 32:
                raise RelayError("relay.json entry is malformed")
            # The file holds shelf secrets: tighten a copy that
            # arrived with wider permissions instead of trusting it.
            try:
                os.chmod(path, 0o600)
            except OSError as error:
                raise RelayError(
                    f"relay.json permissions cannot be tightened: {error}")
            derived = shelf_id_for_secret(entry["secret"])
            if entry["shelf_id"] == derived:
                return entry["shelf_id"], entry["secret"]
            # A pre-derivation identity: its random id could be
            # claimed by anyone with the registration token once
            # the relay pruned or forgot it. Keep the secret, move
            # once to the id it derives, and persist that move;
            # the printed peer address changes and must be
            # re-announced. Other relays' entries are untouched.
            identities[origin] = {"shelf_id": derived,
                                  "secret": entry["secret"]}
            _write_relay_identities(Path(data_dir), path, identities)
            return derived, entry["secret"]
    secret = secrets.token_hex(32)
    shelf_id = shelf_id_for_secret(secret)
    identities[origin] = {"shelf_id": shelf_id, "secret": secret}
    _write_relay_identities(Path(data_dir), path, identities)
    return shelf_id, secret


def _write_relay_identities(data_dir: Path, path: Path,
                            identities: dict) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    # Write-then-replace, owner-only from the first byte: truncating
    # relay.json in place would lose every relay identity (and the
    # addresses peers know) to a crash mid-write.
    fd, temporary = tempfile.mkstemp(
        dir=data_dir, prefix=".relay-", suffix=".tmp")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(identities, handle)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise
    os.chmod(path, 0o600)


def _request(url, token, payload=None, timeout=35.0):
    data = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(
        url, data=data, method="POST" if data is not None else "GET",
        headers={"Authorization": f"Bearer {token}",
                 "Content-Type": "application/json"})
    # Environment proxies must not reroute relay traffic silently.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(request, timeout=timeout) as response:
        raw = response.read(MAX_REGISTER_BYTES + 1)
        if not raw:
            return response.status, {}
        payload = loads_bounded_json(raw)
        if not isinstance(payload, dict):
            raise ValueError("relay response is not a JSON object")
        return response.status, payload


class RelayClient:
    """Carries one shelf's answers to a relay, until stopped."""

    def __init__(self, node, relay_url: str, registration_token: str,
                 data_dir: Path, rate_limiter=None):
        self.node = node
        self.relay_url = relay_url.rstrip("/")
        if not self.relay_url.startswith(("http://", "https://")):
            raise RelayError("relay URL must start http:// or https://")
        self.token = registration_token
        self.shelf_id, self.secret = load_or_create_relay_identity(
            Path(data_dir), self.relay_url)
        self.limiter = RateLimiter(exempt_loopback=False) \
            if rate_limiter is None else rate_limiter or None
        self._stop = threading.Event()

    @property
    def peer_url(self) -> str:
        return f"{self.relay_url}/s/{self.shelf_id}"

    def register(self) -> None:
        try:
            _request(f"{self.relay_url}/relay/register", self.token,
                     {"shelf_id": self.shelf_id, "secret": self.secret},
                     timeout=15)
        except (OSError, ValueError) as error:
            raise RelayError(f"cannot register with the relay: {error}")

    def _answer(self, request_id: str, path: str) -> None:
        retry_after = None
        if self.limiter is not None:
            kind = RATE_CHUNK if path.startswith("/chunk/") \
                else RATE_CATALOG
            # Peer addresses are the relay's to know, not ours; one
            # shared bucket still bounds what this shelf serves.
            wait = self.limiter.check("relay", kind)
            if wait is not None:
                status = 429
                payload = {"error": "rate limited",
                           "retry_after_seconds": round(wait, 3)}
                retry_after = wait
            else:
                status, payload = self.node.handle_get(path)
        else:
            status, payload = self.node.handle_get(path)
        body = json.dumps(payload).encode()
        try:
            _request(
                f"{self.relay_url}/relay/respond/{self.shelf_id}",
                self.secret,
                {"request_id": request_id, "status": status,
                 "body_b64": base64.b64encode(body).decode(),
                 "retry_after": retry_after},
                timeout=60)
        except (OSError, ValueError):
            pass  # the peer times out honestly; next poll continues

    def run(self) -> None:
        self.register()
        print(f"{self.node.name} serving via relay at {self.peer_url} "
              "(announce that address; Ctrl+C to stop)", flush=True)
        failures = 0
        try:
            while not self._stop.is_set():
                try:
                    status, payload = _request(
                        f"{self.relay_url}/relay/poll/{self.shelf_id}",
                        self.secret, timeout=POLL_WAIT_SECONDS + 15)
                    failures = 0
                except urllib.error.HTTPError as error:
                    # The relay restarted and forgot us: register
                    # again under the same id/secret and continue.
                    if error.code in (400, 502):
                        try:
                            self.register()
                            continue
                        except RelayError:
                            pass
                    failures += 1
                except (OSError, ValueError):
                    failures += 1
                else:
                    if status == 200 and _PEER_PATH.match(
                            str(payload.get("path", ""))) \
                            and _REQUEST_ID.match(
                                str(payload.get("request_id", ""))):
                        threading.Thread(
                            target=self._answer,
                            args=(payload["request_id"], payload["path"]),
                            daemon=True).start()
                    continue
                if failures:
                    self._stop.wait(min(30.0, 2.0 ** min(failures, 5)))
        except KeyboardInterrupt:
            pass

    def stop(self) -> None:
        self._stop.set()
