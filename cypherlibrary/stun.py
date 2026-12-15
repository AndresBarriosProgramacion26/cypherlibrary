"""Reflexive address discovery via STUN (RFC 5389 Binding).

Port mapping (``portmap.py``) asks the home router to forward a
port; diagnosis (``reachability.py``) classifies an address the
operator already has. Neither answers the prior question a
volunteer behind NAT actually asks: *what address does the outside
world see for this machine?* A STUN Binding request answers exactly
that: the server replies with the source address it observed (the
"reflexive" address), which is the NAT mapping the request created
or reused on its way out.

Posture, matching the rest of the traversal code:

- **Explicit operator action only.** Nothing here runs on ``serve``,
  ``announce``, or sync, and there is no built-in or default server:
  the operator names one (``reflexive-address <host:port>``),
  because asking a server tells that server this machine's address
  and that someone here is looking — a choice, not a default.
- **The reply is hostile input.** STUN over UDP is unauthenticated:
  anyone who can guess or observe the 96-bit random transaction ID
  can forge a reply, and a lying server can claim any address. So a
  reply is believed only from the resolved server address and port
  that was asked, with the magic cookie and transaction ID echoing
  the request, the declared length matching the datagram exactly,
  and every attribute parsing within bounds. Replies that fail any
  of that are ignored (a forged or stale datagram must not kill a
  query the real server is about to answer) and counted in the
  failure message if no valid reply arrives. An error response
  carrying the transaction ID is definitive and reported with its
  (sanitized) error code. This bounds spoofing to an attacker who
  sees the request or wins a 96-bit guess; it does not authenticate
  the server, and the result is a claim to cross-check (for example
  against ``map-port``'s external address), not proof.
- **Bounded.** One request shape (no attributes — nothing about
  this software is volunteered), a capped number of retransmits on
  a doubling schedule inside the caller's timeout, a response size
  cap, and at most a few resolved server addresses tried.
- **A private/loopback server is allowed, with a warning.** The
  operator typed the address explicitly — the same posture as
  ``check-address`` dialing the typed URL, unlike ``sync-known``
  refusing learned private announcements. But a server on this
  machine or LAN only ever sees the LAN side, so the reflexive
  address it reports proves nothing about the internet path; the
  result says so. (It is also how the tests run: a fake server on
  loopback.)

Honest limits: learning the reflexive address is not hole
punching. The mapping may be endpoint-dependent (symmetric NAT):
the address that worked toward this server may be useless toward
anyone else, and nothing here keeps a mapping alive or punches
through it. The mapping is also for UDP from the ephemeral port
this query used — it does not give the TCP shelf a reachable
address or port, and announcing the reflexive address as the
shelf's address would be a lie. What it does give is diagnosis:
whether the outside sees a public address at all, a
carrier-grade-NAT shared address (where ``map-port`` cannot help
and a relay is the honest path), or something else entirely.
"""

from __future__ import annotations

import ipaddress
import re
import secrets
import socket
import struct
import time
from dataclasses import dataclass, field

from .reachability import AddressAssessment, assess_address

MAGIC_COOKIE = 0x2112A442
_BINDING_REQUEST = 0x0001
_BINDING_SUCCESS = 0x0101
_BINDING_ERROR = 0x0111
_ATTR_MAPPED_ADDRESS = 0x0001
_ATTR_ERROR_CODE = 0x0009
_ATTR_XOR_MAPPED_ADDRESS = 0x0020
_HEADER_BYTES = 20
_TRANSACTION_ID_BYTES = 12
# A Binding success reply is a header plus a handful of small
# attributes. Anything larger is not an answer to this request.
MAX_RESPONSE_BYTES = 2048
MAX_ATTEMPTS = 7
_MAX_RESOLVED_ADDRESSES = 4
_MAX_ERROR_REASON_CHARS = 128

_HOSTNAME_RE = re.compile(
    r"^(?=.{1,253}$)[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)*\.?$")


class StunError(ValueError):
    """The reflexive address could not be learned, with the reason."""


@dataclass(frozen=True)
class ReflexiveAddress:
    """The address a STUN server observed for this machine."""

    server: str  # the host:port the operator typed
    server_address: str  # resolved ip:port actually asked
    ip: str
    port: int
    # "XOR-MAPPED-ADDRESS" or "MAPPED-ADDRESS" (fallback only)
    source_attribute: str
    assessment: AddressAssessment
    warnings: tuple[str, ...] = field(default_factory=tuple)

    @property
    def address(self) -> str:
        host = f"[{self.ip}]" if ":" in self.ip else self.ip
        return f"{host}:{self.port}"


def parse_server_spec(spec: str) -> tuple[str, int]:
    """Parse an operator-typed ``host:port`` STUN server spec.

    Refused before anything dials: a scheme, credentials, a path,
    a missing/non-numeric/out-of-range port, whitespace or control
    characters, a zone identifier (it names this machine's local
    interface, not the server), and a bare IPv6 address (ambiguous
    with the port; write ``[::1]:3478``).
    """
    if not isinstance(spec, str) or not spec:
        raise StunError("a STUN server host:port is required "
                        "(there is no default server)")
    if any(not char.isprintable() or char.isspace() for char in spec):
        raise StunError(f"not a valid STUN server host:port: {spec!r}")
    if "://" in spec or "@" in spec or "/" in spec or "?" in spec \
            or "#" in spec or "%" in spec:
        raise StunError(
            f"not a plain host:port: {spec!r} (no scheme, "
            "credentials, path, or zone identifier)")
    if spec.startswith("["):
        closing = spec.find("]")
        if closing < 0 or spec[closing + 1:closing + 2] != ":":
            raise StunError(
                f"not a valid [IPv6]:port STUN server: {spec!r}")
        host, port_text = spec[1:closing], spec[closing + 2:]
        try:
            ip = ipaddress.ip_address(host)
        except ValueError:
            raise StunError(
                f"bracketed host is not an IP address: {spec!r}"
            ) from None
        if ip.version != 6:
            raise StunError(
                f"brackets are for IPv6 addresses: {spec!r}")
        host = str(ip)
    else:
        if spec.count(":") != 1:
            raise StunError(
                f"a STUN server needs host:port: {spec!r} "
                "(write an IPv6 server as [address]:port)")
        host, port_text = spec.rsplit(":", 1)
        if not host:
            raise StunError(f"a STUN server needs a host: {spec!r}")
        try:
            host = str(ipaddress.ip_address(host))
        except ValueError:
            if not _HOSTNAME_RE.match(host):
                raise StunError(
                    f"not a valid STUN server host: {spec!r}"
                ) from None
    if not port_text.isdigit() or not 1 <= int(port_text) <= 65535:
        raise StunError(
            f"a STUN server needs a port 1-65535: {spec!r}")
    return host, int(port_text)


def build_binding_request(transaction_id: bytes) -> bytes:
    """One RFC 5389 Binding request: header only, no attributes."""
    if len(transaction_id) != _TRANSACTION_ID_BYTES:
        raise StunError("transaction ID must be 12 bytes")
    return struct.pack(">HHI", _BINDING_REQUEST, 0, MAGIC_COOKIE) \
        + transaction_id


def _sanitize_reason(raw: bytes) -> str:
    text = raw.decode("utf-8", errors="replace")
    cleaned = "".join(
        char if char.isprintable() else "?" for char in text)
    return " ".join(cleaned.split())[:_MAX_ERROR_REASON_CHARS]


def _parse_address_value(
    value: bytes, *, xored: bool, transaction_id: bytes
) -> tuple[str, int]:
    if len(value) < 4:
        raise StunError("truncated address attribute")
    family = value[1]
    port = struct.unpack(">H", value[2:4])[0]
    if xored:
        port ^= MAGIC_COOKIE >> 16
    if family == 0x01:
        if len(value) != 8:
            raise StunError("IPv4 address attribute is not 8 bytes")
        raw = value[4:8]
        if xored:
            raw = bytes(
                byte ^ key for byte, key in zip(
                    raw, struct.pack(">I", MAGIC_COOKIE)))
        ip = ipaddress.IPv4Address(raw)
    elif family == 0x02:
        if len(value) != 20:
            raise StunError("IPv6 address attribute is not 20 bytes")
        raw = value[4:20]
        if xored:
            mask = struct.pack(">I", MAGIC_COOKIE) + transaction_id
            raw = bytes(byte ^ key for byte, key in zip(raw, mask))
        ip = ipaddress.IPv6Address(raw)
    else:
        raise StunError(f"unknown address family {family}")
    if port == 0 or ip.is_unspecified or ip.is_multicast:
        raise StunError(
            f"server claimed an unusable reflexive address "
            f"{ip}:{port}")
    return str(ip), port


def parse_binding_response(
    data: bytes, transaction_id: bytes
) -> tuple[str, int, str]:
    """Validate one Binding response; return (ip, port, attribute).

    Raises StunError for anything malformed, truncated, carrying a
    different transaction ID, or an error response (whose code and
    sanitized reason are named). XOR-MAPPED-ADDRESS wins;
    MAPPED-ADDRESS is the fallback only when XOR is absent.
    """
    if len(data) > MAX_RESPONSE_BYTES:
        raise StunError(
            f"oversized response ({len(data)} bytes, cap "
            f"{MAX_RESPONSE_BYTES})")
    if len(data) < _HEADER_BYTES:
        raise StunError("truncated response (shorter than a header)")
    message_type, length, cookie = struct.unpack(">HHI", data[:8])
    if data[0] & 0xC0:
        raise StunError("not a STUN message (top bits set)")
    if cookie != MAGIC_COOKIE:
        raise StunError("not a STUN message (bad magic cookie)")
    if data[8:_HEADER_BYTES] != transaction_id:
        raise StunError("response to a different transaction")
    if length % 4 or _HEADER_BYTES + length != len(data):
        raise StunError(
            "declared length does not match the datagram "
            "(truncated or trailing junk)")
    if message_type not in (_BINDING_SUCCESS, _BINDING_ERROR):
        raise StunError(
            f"unexpected STUN message type 0x{message_type:04x}")
    xor_mapped: tuple[str, int] | None = None
    mapped: tuple[str, int] | None = None
    error: tuple[int, str] | None = None
    offset = _HEADER_BYTES
    end = _HEADER_BYTES + length
    while offset < end:
        if offset + 4 > end:
            raise StunError("truncated attribute header")
        attr_type, attr_length = struct.unpack(
            ">HH", data[offset:offset + 4])
        value_start = offset + 4
        value_end = value_start + attr_length
        padded_end = value_start + ((attr_length + 3) // 4) * 4
        if value_end > end or padded_end > end:
            raise StunError("attribute overruns the message")
        value = data[value_start:value_end]
        if attr_type == _ATTR_XOR_MAPPED_ADDRESS:
            if xor_mapped is not None:
                raise StunError("duplicate XOR-MAPPED-ADDRESS")
            xor_mapped = _parse_address_value(
                value, xored=True, transaction_id=transaction_id)
        elif attr_type == _ATTR_MAPPED_ADDRESS:
            if mapped is not None:
                raise StunError("duplicate MAPPED-ADDRESS")
            mapped = _parse_address_value(
                value, xored=False, transaction_id=transaction_id)
        elif attr_type == _ATTR_ERROR_CODE:
            if error is not None:
                raise StunError("duplicate ERROR-CODE")
            if len(value) < 4:
                raise StunError("truncated ERROR-CODE")
            error_class = value[2] & 0x07
            number = value[3]
            if not 3 <= error_class <= 6 or number > 99:
                raise StunError("malformed ERROR-CODE value")
            error = (error_class * 100 + number,
                     _sanitize_reason(value[4:]))
        # Unknown attributes are ignored, comprehension-required
        # or not: this client asked for one thing and reads only
        # the attributes that answer it.
        offset = padded_end
    if message_type == _BINDING_ERROR:
        if error is None:
            raise StunError(
                "the server returned a Binding error response "
                "with no error code")
        code, reason = error
        raise StunError(
            f"the server returned STUN error {code}"
            + (f" ({reason})" if reason else ""))
    if xor_mapped is not None:
        return (*xor_mapped, "XOR-MAPPED-ADDRESS")
    if mapped is not None:
        return (*mapped, "MAPPED-ADDRESS")
    raise StunError(
        "success response carries no XOR-MAPPED-ADDRESS or "
        "MAPPED-ADDRESS")


def _resolve(host: str, port: int, resolver) -> list[tuple[int, tuple]]:
    """Resolve to at most a few unique (family, sockaddr) pairs."""
    try:
        infos = resolver(host, port, socket.SOCK_DGRAM)
    except (socket.gaierror, UnicodeError) as error:
        raise StunError(
            f"cannot resolve STUN server {host}: {error}") from error
    candidates: list[tuple[int, tuple]] = []
    seen = set()
    for family, _type, _proto, _canon, sockaddr in infos:
        if family not in (socket.AF_INET, socket.AF_INET6):
            continue
        key = (family, sockaddr[0], sockaddr[1])
        if key in seen:
            continue
        seen.add(key)
        candidates.append((family, sockaddr))
        if len(candidates) >= _MAX_RESOLVED_ADDRESSES:
            break
    if not candidates:
        raise StunError(
            f"STUN server {host} resolves to no usable address")
    return candidates


def _default_resolver(host, port, socktype):
    return socket.getaddrinfo(host, port, 0, socktype)


_LAN_NETS = tuple(ipaddress.ip_network(net) for net in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7"))


def _server_warnings(sockaddr) -> tuple[str, ...]:
    ip = ipaddress.ip_address(sockaddr[0])
    # Explicit LAN space, not ip.is_private: that also covers
    # carrier-grade NAT shared space, which is beyond the router
    # and does see the outside of the home NAT.
    if ip.is_loopback or ip.is_link_local or ip.is_unspecified \
            or any(ip.version == net.version and ip in net
                   for net in _LAN_NETS):
        return (
            "the server asked is on this machine or the local "
            "network, so the reflexive address it reports is the "
            "LAN-side address it sees — it proves nothing about "
            "the address the internet sees; ask a server out on "
            "the internet for that",)
    return ()


def discover_reflexive_address(
    server: str,
    timeout: float = 5.0,
    attempts: int = 4,
    sock_factory=None,
    resolver=None,
) -> ReflexiveAddress:
    """Ask ``server`` (host:port) what address it sees for us.

    Explicit operator action only; dials only the named server.
    Retransmits on a doubling schedule (0.5s, 1s, 2s, ...) within
    ``timeout`` overall, trying at most a few resolved addresses.
    Replies from any other source, or failing validation, are
    ignored and counted; an error response naming this transaction
    is reported at once. ``sock_factory``/``resolver`` are test
    seams, as in ``portmap.py``.
    """
    host, port = parse_server_spec(server)
    if timeout <= 0:
        raise StunError("timeout must be positive")
    if not 1 <= attempts <= MAX_ATTEMPTS:
        raise StunError(f"attempts must be 1-{MAX_ATTEMPTS}")
    candidates = _resolve(host, port, resolver or _default_resolver)
    deadline = time.monotonic() + timeout
    ignored: list[str] = []
    last_failure = "no reply"
    for index, (family, sockaddr) in enumerate(candidates):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        # Each candidate gets an equal share of what is left, so a
        # dead first address cannot starve a working second one.
        slice_deadline = time.monotonic() + remaining / (
            len(candidates) - index)
        transaction_id = secrets.token_bytes(_TRANSACTION_ID_BYTES)
        request = build_binding_request(transaction_id)
        sock = (sock_factory(family) if sock_factory is not None
                else socket.socket(family, socket.SOCK_DGRAM))
        try:
            # A connected UDP socket: the kernel then delivers
            # only datagrams from the server asked (the source
            # check below stays as a second line), and an ICMP
            # port-unreachable surfaces as a refusal instead of
            # silence until the timeout.
            try:
                sock.connect(sockaddr)
            except OSError as error:
                last_failure = f"cannot send to {server}: {error}"
                continue
            wait = 0.5
            for _attempt in range(attempts):
                now = time.monotonic()
                if now >= slice_deadline:
                    break
                try:
                    sock.send(request)
                except OSError as error:
                    last_failure = f"cannot send to {server}: {error}"
                    break
                attempt_deadline = min(now + wait, slice_deadline)
                while True:
                    left = attempt_deadline - time.monotonic()
                    if left <= 0:
                        break
                    sock.settimeout(left)
                    try:
                        data, source = sock.recvfrom(
                            MAX_RESPONSE_BYTES + 1)
                    except (TimeoutError, socket.timeout):
                        break
                    except ConnectionRefusedError:
                        last_failure = (
                            f"{server} refused the request "
                            "(nothing listening there?)")
                        attempt_deadline = 0.0
                        break
                    except OSError as error:
                        last_failure = (
                            f"cannot receive from {server}: {error}")
                        attempt_deadline = 0.0
                        break
                    if (source[0], source[1]) != (sockaddr[0],
                                                  sockaddr[1]):
                        ignored.append(
                            "a reply from an address that was not "
                            "asked")
                        continue
                    try:
                        ip, reflexive_port, attribute = \
                            parse_binding_response(
                                data, transaction_id)
                    except StunError as error:
                        # An error response naming this transaction
                        # is the server's definitive answer; every
                        # other failure may be a forged, stale, or
                        # damaged datagram racing the real reply,
                        # so keep listening until the attempt ends.
                        if str(error).startswith(
                                ("the server returned STUN error",
                                 "the server returned a Binding "
                                 "error")):
                            raise
                        ignored.append(str(error))
                        continue
                    host_part = f"[{ip}]" if ":" in ip else ip
                    assessment = assess_address(
                        f"http://{host_part}:{reflexive_port}")
                    server_host = (f"[{sockaddr[0]}]"
                                   if ":" in sockaddr[0]
                                   else sockaddr[0])
                    return ReflexiveAddress(
                        server=server,
                        server_address=f"{server_host}:{sockaddr[1]}",
                        ip=ip,
                        port=reflexive_port,
                        source_attribute=attribute,
                        assessment=assessment,
                        warnings=_server_warnings(sockaddr),
                    )
                wait *= 2
            else:
                last_failure = f"no reply from {server}"
            if last_failure == "no reply":
                last_failure = f"no reply from {server}"
        finally:
            sock.close()
    detail = last_failure
    if ignored:
        detail += (f"; ignored {len(ignored)} invalid "
                   f"repl{'y' if len(ignored) == 1 else 'ies'} "
                   f"(last: {ignored[-1]})")
    raise StunError(detail)
