"""UDP hole-punch probe: can two NATted machines reach each other?

``reflexive-address`` (``stun.py``) learns the UDP mapping a NAT
created toward a STUN server; ``map-port`` (``portmap.py``) asks
the home router to forward a port. Neither tests the classic
hole-punching question: if two operators behind NAT each send UDP
datagrams toward the other's reflexive address at roughly the
same time, does a path open — each outbound probe creating the
mapping/filter opening the other's inbound probe needs?

This module is that test, and only that test. Both operators run
``punch-probe <peer-reflexive-host:port>`` toward each other; it
sends small probe datagrams from a fixed local UDP port and
listens on the same socket, then reports whether a valid probe
from the exact peer address and port asked arrived.

Posture, matching the rest of the traversal code:

- **Explicit operator action only.** Nothing here runs on
  ``serve``, ``announce``, or sync, and there is no default peer:
  the operator names one address, because probing tells that
  address this machine is here and opens a temporary inbound UDP
  path to the local port — a choice, not a default.
- **Bounded and one-way.** A capped window (at most 120 seconds),
  a capped probe rate, tiny fixed-shape datagrams, a receive cap,
  and no replies ever: a received probe is counted, never
  answered, so the probe cannot be turned into a reflector or
  amplifier. Sending continues briefly after the first valid
  probe arrives, because the peer's filter may only have opened
  when it sent that probe — stopping at once could leave the
  peer's side unproven and timed out.
- **Only the asked peer counts.** A datagram counts only from the
  exact resolved peer IP and port, with the exact probe shape.
  Anything else is ignored and counted: wrong source (a probe
  arriving from the peer's IP but a different port is the classic
  endpoint-dependent/symmetric-NAT tell, so the first unexpected
  source is named in the result), wrong shape, or — when the
  operators agreed a ``--token`` — a token mismatch. The token
  itself never travels or is logged; probes carry a truncated
  hash of it. That filters stray datagrams; it is not
  authentication (anyone who observes a probe can replay its
  hash inside the window), and without a token any datagram of
  the right shape from the right address counts — UDP source
  addresses can be spoofed where networks allow it.
- **A private/loopback peer is allowed, with a warning.** The
  operator typed the address explicitly — the same posture as
  ``check-address`` and ``reflexive-address``, unlike
  ``sync-known`` refusing learned private announcements. But a
  same-LAN success proves nothing about the internet path.
  Multicast, unspecified, and broadcast peers are refused: there
  is no single peer there to punch toward, only spraying.
- **The hostname is resolved once**, before probing, and only
  the first usable address is probed (the result names it). A
  name that later resolves elsewhere, or to several addresses,
  is not followed — the same DNS caveat as the other traversal
  commands. Prefer the literal reflexive address the peer read
  from ``reflexive-address``.

Honest limits: a successful probe proves a UDP path existed
between the two reflexive addresses during the window — nothing
more. It does **not** by itself make the shelf reachable
(``punch-serve``/``punch-sync`` in ``punchtransport.py`` are
what carry shelf traffic over such a path), it keeps
nothing alive past the window (NAT mappings expire, often in
tens of seconds), and it fails outright where either NAT is
endpoint-dependent (symmetric) or carrier-grade, where the
reflexive address toward a STUN server is not the address a
peer would see. Both sides must run it at roughly the same
time; there is no relay fallback here (``relay-serve`` is that
path) and no keepalive. The probe's peer-spec parsing, token
validation, resolution, and warnings are shared with the punch
transport via :func:`resolve_peer`. For the mapping to have its best chance
of matching the one ``reflexive-address`` reported, bind
``--local-port`` to the port that report named: many NATs
preserve the port number, so the peer's target and this
socket's mapping can then coincide.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import re
import socket
import struct
import time
from dataclasses import dataclass, field

from .reachability import assess_address

MAGIC = b"CLPUNCH1"
_TOKEN_HASH_BYTES = 16
_SEQUENCE_BYTES = 4
PROBE_BYTES = len(MAGIC) + _TOKEN_HASH_BYTES + _SEQUENCE_BYTES
# A valid probe is exactly PROBE_BYTES; anything arriving is read
# under a small cap and counted, never parsed beyond shape checks.
MAX_DATAGRAM_BYTES = 512
MAX_SECONDS = 120.0
MIN_INTERVAL = 0.1
MAX_INTERVAL = 10.0
# After the first valid probe, keep sending this many more
# intervals (within the window) so the peer's side can open too.
_GRACE_INTERVALS = 2
# Flood bound: past this many datagrams in one window, stop
# listening and say so rather than spinning on hostile traffic.
MAX_DATAGRAMS = 100_000

_HOSTNAME_RE = re.compile(
    r"^(?=.{1,253}$)[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)*\.?$")
_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


class PunchError(ValueError):
    """The probe could not run, with the reason."""


@dataclass(frozen=True)
class PunchResult:
    """What one punch-probe window observed."""

    peer: str  # the host:port the operator typed
    peer_address: str  # resolved ip:port actually probed
    local_port: int  # actual bound local UDP port
    seconds: float  # window that ran
    sent: int
    send_errors: int
    received: int  # valid probes from the exact peer asked
    ignored_wrong_source: int
    ignored_bad_shape: int
    ignored_token_mismatch: int
    # First unexpected ip:port a probe-shaped datagram came from
    # (the symmetric-NAT tell), or None.
    first_unexpected_source: str | None
    # Seconds from window start to the first valid probe.
    first_received_after: float | None
    truncated: bool  # stopped early at the datagram cap
    warnings: tuple[str, ...] = field(default_factory=tuple)

    @property
    def path_open(self) -> bool:
        return self.received > 0


def parse_peer_spec(spec: str) -> tuple[str, int]:
    """Parse an operator-typed ``host:port`` peer spec.

    Same refusals as the STUN server spec, before anything
    dials: a scheme, credentials, a path, a missing/non-numeric/
    out-of-range port, whitespace or control characters, a zone
    identifier, and a bare IPv6 address (write ``[::1]:40000``).
    """
    if not isinstance(spec, str) or not spec:
        raise PunchError("a peer host:port is required "
                         "(there is no default peer)")
    if any(not char.isprintable() or char.isspace() for char in spec):
        raise PunchError(f"not a valid peer host:port: {spec!r}")
    if "://" in spec or "@" in spec or "/" in spec or "?" in spec \
            or "#" in spec or "%" in spec:
        raise PunchError(
            f"not a plain host:port: {spec!r} (no scheme, "
            "credentials, path, or zone identifier)")
    if spec.startswith("["):
        closing = spec.find("]")
        if closing < 0 or spec[closing + 1:closing + 2] != ":":
            raise PunchError(
                f"not a valid [IPv6]:port peer: {spec!r}")
        host, port_text = spec[1:closing], spec[closing + 2:]
        try:
            ip = ipaddress.ip_address(host)
        except ValueError:
            raise PunchError(
                f"bracketed host is not an IP address: {spec!r}"
            ) from None
        if ip.version != 6:
            raise PunchError(
                f"brackets are for IPv6 addresses: {spec!r}")
        host = str(ip)
    else:
        if spec.count(":") != 1:
            raise PunchError(
                f"a peer needs host:port: {spec!r} "
                "(write an IPv6 peer as [address]:port)")
        host, port_text = spec.rsplit(":", 1)
        if not host:
            raise PunchError(f"a peer needs a host: {spec!r}")
        try:
            host = str(ipaddress.ip_address(host))
        except ValueError:
            if not _HOSTNAME_RE.match(host):
                raise PunchError(
                    f"not a valid peer host: {spec!r}") from None
    if not port_text.isdigit() or not 1 <= int(port_text) <= 65535:
        raise PunchError(f"a peer needs a port 1-65535: {spec!r}")
    return host, int(port_text)


def validate_token(token: str | None) -> str | None:
    """Validate an agreed probe token; never echo it in errors."""
    if token is None:
        return None
    if not isinstance(token, str) or not _TOKEN_RE.match(token):
        raise PunchError(
            "a token is 8-64 characters of letters, digits, "
            "'-' or '_' (agree one with the other operator and "
            "pass the same --token on both sides)")
    return token


def _token_hash(token: str | None) -> bytes:
    if token is None:
        return bytes(_TOKEN_HASH_BYTES)
    return hashlib.sha256(
        b"cypherlibrary-punch-probe\x00" + token.encode("ascii")
    ).digest()[:_TOKEN_HASH_BYTES]


def build_probe(token: str | None, sequence: int) -> bytes:
    """One probe datagram: magic, token hash, sequence number."""
    return MAGIC + _token_hash(token) + struct.pack(
        ">I", sequence & 0xFFFFFFFF)


def _classify_datagram(data: bytes, token: str | None) -> str:
    """Return "valid", "token", or "shape" for one datagram."""
    if len(data) != PROBE_BYTES or not data.startswith(MAGIC):
        return "shape"
    expected = _token_hash(token)
    if not hmac.compare_digest(
            data[len(MAGIC):len(MAGIC) + _TOKEN_HASH_BYTES],
            expected):
        return "token"
    return "valid"


def _default_resolver(host, port, socktype):
    return socket.getaddrinfo(host, port, 0, socktype)


def _resolve_one(host: str, port: int, resolver) -> tuple[int, tuple]:
    try:
        infos = resolver(host, port, socket.SOCK_DGRAM)
    except (socket.gaierror, UnicodeError) as error:
        raise PunchError(
            f"cannot resolve peer {host}: {error}") from error
    for family, _type, _proto, _canon, sockaddr in infos:
        if family in (socket.AF_INET, socket.AF_INET6):
            return family, sockaddr
    raise PunchError(f"peer {host} resolves to no usable address")


def _peer_warnings(sockaddr, token: str | None) -> tuple[str, ...]:
    ip = ipaddress.ip_address(sockaddr[0])
    warnings: list[str] = []
    host_part = f"[{ip}]" if ip.version == 6 else str(ip)
    assessment = assess_address(
        f"http://{host_part}:{sockaddr[1]}")
    if ip.is_loopback or assessment.kind in (
            "private", "link_local"):
        warnings.append(
            "the peer asked is on this machine or the local "
            "network, so a successful probe proves only the LAN "
            "path — nothing about punching through either NAT "
            "from the internet")
    elif assessment.kind == "shared":
        warnings.append(
            "the peer address is carrier-grade NAT shared space: "
            "inbound probes to it normally reach the provider's "
            "NAT, not the peer, so expect this to time out — a "
            "relay is the honest path there")
    if token is None:
        warnings.append(
            "no --token agreed, so any probe-shaped datagram "
            "from the peer address counts; UDP source addresses "
            "can be spoofed where networks allow it — agree a "
            "token with the other operator to filter strays")
    return tuple(warnings)


def resolve_peer(peer: str, token: str | None = None, resolver=None):
    """Resolve a typed peer once, with the probe's refusals.

    Returns ``(family, sockaddr, warnings)``. Shared by every
    punch command so they refuse and warn identically: a
    multicast/unspecified/broadcast peer names no single peer,
    a private/loopback peer warns it proves only the LAN path,
    and a carrier-grade peer warns to expect a timeout.
    """
    host, port = parse_peer_spec(peer)
    token = validate_token(token)
    family, sockaddr = _resolve_one(
        host, port, resolver or _default_resolver)
    ip = ipaddress.ip_address(sockaddr[0])
    if ip.is_multicast or ip.is_unspecified \
            or str(ip) == "255.255.255.255":
        raise PunchError(
            f"peer {peer} resolves to {ip}, which names no "
            "single peer to punch toward (multicast/unspecified/"
            "broadcast refused)")
    return family, sockaddr, _peer_warnings(sockaddr, token)


def run_punch_probe(
    peer: str,
    local_port: int = 0,
    seconds: float = 30.0,
    interval: float = 1.0,
    token: str | None = None,
    sock_factory=None,
    resolver=None,
) -> PunchResult:
    """Probe ``peer`` (host:port) for a UDP hole-punch window.

    Explicit operator action only; sends only to the named peer.
    ``local_port`` 0 lets the OS pick (the result names it);
    otherwise it must be unprivileged (1024-65535) — ideally the
    port ``reflexive-address`` reported, so the NAT mapping can
    coincide with the one the peer is targeting. A timeout is a
    result (``path_open`` false), not an error. ``sock_factory``/
    ``resolver`` are test seams, as in ``stun.py``/``portmap.py``.
    """
    token = validate_token(token)
    if not isinstance(local_port, int) \
            or isinstance(local_port, bool) \
            or not (local_port == 0 or 1024 <= local_port <= 65535):
        raise PunchError(
            "local port must be 0 (OS picks) or 1024-65535")
    if not 0 < seconds <= MAX_SECONDS:
        raise PunchError(
            f"seconds must be above 0 and at most {MAX_SECONDS:g}")
    if not MIN_INTERVAL <= interval <= MAX_INTERVAL:
        raise PunchError(
            f"interval must be {MIN_INTERVAL:g}-{MAX_INTERVAL:g} "
            "seconds")
    family, sockaddr, warnings = resolve_peer(peer, token, resolver)
    probe = build_probe(token, 0)
    sock = (sock_factory(family) if sock_factory is not None
            else socket.socket(family, socket.SOCK_DGRAM))
    sent = send_errors = received = 0
    wrong_source = bad_shape = token_mismatch = 0
    first_unexpected: str | None = None
    first_received_after: float | None = None
    truncated = False
    try:
        bind_host = "::" if family == socket.AF_INET6 else "0.0.0.0"
        try:
            sock.bind((bind_host, local_port))
        except OSError as error:
            raise PunchError(
                f"cannot bind local UDP port {local_port}: "
                f"{error} (another process may hold it)") from error
        actual_local_port = sock.getsockname()[1]
        started = time.monotonic()
        deadline = started + seconds
        grace_deadline: float | None = None
        next_send = started
        sequence = 0
        processed = 0
        while True:
            now = time.monotonic()
            end = deadline if grace_deadline is None else min(
                deadline, grace_deadline)
            if now >= end:
                break
            if now >= next_send:
                try:
                    sock.sendto(
                        build_probe(token, sequence), sockaddr)
                    sent += 1
                except OSError:
                    # Counted, not fatal: a transient route error
                    # must not kill a window the peer is about to
                    # answer; if every send fails the result says
                    # so in send_errors.
                    send_errors += 1
                sequence += 1
                next_send = now + interval
                continue
            sock.settimeout(min(next_send, end) - now)
            try:
                data, source = sock.recvfrom(MAX_DATAGRAM_BYTES)
            except (TimeoutError, socket.timeout):
                continue
            except OSError:
                # e.g. an ICMP port-unreachable surfaced by the
                # OS; the peer simply is not listening (yet).
                continue
            processed += 1
            if processed > MAX_DATAGRAMS:
                truncated = True
                break
            kind = _classify_datagram(data, token)
            if (source[0], source[1]) != (sockaddr[0], sockaddr[1]):
                wrong_source += 1
                if kind != "shape" and first_unexpected is None:
                    src_host = (f"[{source[0]}]"
                                if ":" in source[0] else source[0])
                    first_unexpected = f"{src_host}:{source[1]}"
                continue
            if kind == "shape":
                bad_shape += 1
            elif kind == "token":
                token_mismatch += 1
            else:
                received += 1
                if first_received_after is None:
                    first_received_after = time.monotonic() - started
                    grace_deadline = time.monotonic() + (
                        _GRACE_INTERVALS * interval)
        elapsed = time.monotonic() - started
    finally:
        sock.close()
    peer_host = f"[{sockaddr[0]}]" if ":" in sockaddr[0] \
        else sockaddr[0]
    return PunchResult(
        peer=peer,
        peer_address=f"{peer_host}:{sockaddr[1]}",
        local_port=actual_local_port,
        seconds=elapsed,
        sent=sent,
        send_errors=send_errors,
        received=received,
        ignored_wrong_source=wrong_source,
        ignored_bad_shape=bad_shape,
        ignored_token_mismatch=token_mismatch,
        first_unexpected_source=first_unexpected,
        first_received_after=first_received_after,
        truncated=truncated,
        warnings=warnings,
    )
