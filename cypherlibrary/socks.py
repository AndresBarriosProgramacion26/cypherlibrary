"""SOCKS5 proxy support for outgoing connections (anonymity transport).

A reader whose network watches or blocks direct connections to
shelves can route sync, fetch-list downloads, and address probes
through a local SOCKS5 proxy — the interface
an anonymity network's client typically offers on the same machine.
Two properties matter more than convenience here:

- **Fail closed.** When a proxy is configured, every connection goes
  through it or not at all. A dead or refusing proxy raises; nothing
  falls back to dialing the peer directly, because a silent fallback
  would reveal exactly the address the operator meant to hide.
- **Remote name resolution.** Hostnames are handed to the proxy as
  names (SOCKS5 address type 3), never resolved locally first. That
  keeps the peer's name out of local DNS lookups and is what makes
  ``.onion`` shelf addresses reachable at all: only the proxy's
  network can resolve them.

Only the no-authentication method is offered. A proxy that demands
username/password is refused with a clear error rather than sending
credentials this library has no safe place to keep. The proxy's own
address is resolved and dialed locally — it is expected to be on
this machine or the operator's trusted network.
"""

from __future__ import annotations

import http.client
import ipaddress
import math
import socket
import ssl
import time
import unicodedata
import urllib.request
from dataclasses import dataclass
from functools import partial
from urllib.parse import urlparse

from .peers import literal_ip_for_host


class SocksProxyError(OSError):
    """The proxy could not or would not carry the connection.

    Subclasses OSError so urllib wraps it like any other connection
    failure; the message says which step refused."""


# Characters that can never appear in a hostname this library
# hands to a resolver or a proxy: whitespace and controls (a NUL in
# a name the proxy logs or resolves is nobody's shelf), bidi
# overrides/isolates (the address would read as a different one),
# and every ASCII punctuation mark except the three a hostname may
# carry. Percent is refused with the rest: a percent-encoded host
# (``%31%32%37.0.0.1``) is decoded by some stacks before dialing,
# so it must never travel as a name.
_BIDI_CONTROLS = frozenset(
    "\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e"
    "\u2066\u2067\u2068\u2069")


def _clean_hostname(host: object, what: str) -> str:
    """A hostname safe to hand on, or ValueError. Literal IPs are
    the caller's business; this judges names."""
    if not isinstance(host, str) or not host:
        raise ValueError(f"{what} hostname is empty")
    for char in host:
        if char in "-._\u200c\u200d" or char.isalnum():
            continue
        if unicodedata.category(char) in ("Cc", "Cf", "Zl", "Zp", "Zs") \
                or char in _BIDI_CONTROLS or ord(char) < 0x80:
            raise ValueError(
                f"{what} hostname contains characters no hostname "
                f"carries: {host!r}")
        # A non-ASCII letter/mark the IDNA codec will judge.
    return host


def _clean_proxy_host(host: object) -> str:
    """The proxy's own host, validated however it was constructed:
    a name, a literal IP, or a scoped IPv6 literal (the zone names
    one of *this* machine's interfaces, which is exactly where a
    local proxy may live; the URL spelling ``%25`` is normalised
    to the ``%`` the resolver takes)."""
    if isinstance(host, str) and ":" in host:
        candidate = host.replace("%25", "%", 1)
        try:
            ip = ipaddress.ip_address(candidate)
        except ValueError:
            raise ValueError(
                f"proxy hostname is not a valid address: {host!r}"
            ) from None
        if "%" in candidate:
            scope = candidate.split("%", 1)[1]
            if not scope or any(
                    not (char.isalnum() or char in "._-")
                    for char in scope):
                raise ValueError(
                    f"proxy hostname has a malformed zone: {host!r}")
            return f"{str(ip).split('%', 1)[0]}%{scope}"
        return str(ip)
    host = _clean_hostname(host, "proxy")
    # An alternate IPv4 spelling (``127.1``, ``0x7f000001``) is
    # normalised to the address it names, so the config that is
    # printed is the proxy that is dialed.
    ip = literal_ip_for_host(host)
    return str(ip) if isinstance(ip, ipaddress.IPv4Address) else host


@dataclass(frozen=True)
class ProxyConfig:
    host: str
    port: int

    def __post_init__(self) -> None:
        # Validated here, not only in parse_proxy: a config built
        # directly is the same instruction to dial, and an empty
        # host or an out-of-range port must not reach the socket
        # layer just because it skipped the parser.
        object.__setattr__(self, "host", _clean_proxy_host(self.host))
        if isinstance(self.port, bool) or not isinstance(self.port, int) \
                or not 1 <= self.port <= 65535:
            raise ValueError("proxy port out of range")

    def __str__(self) -> str:
        host = self.host
        if ":" in host:
            # A zone travels in a URL percent-encoded.
            host = f"[{host.replace('%', '%25', 1)}]"
        return f"socks5://{host}:{self.port}"


def parse_proxy(spec: str | ProxyConfig) -> ProxyConfig:
    """Parse ``socks5://host:port`` (``socks5h://`` accepted, same
    behaviour: names are always resolved by the proxy). Credentials,
    paths, queries and fragments are refused — a proxy address is
    host and port, nothing that could leak or confuse. The port must
    be stated: guessing a well-known one would silently talk to
    whatever happens to listen there."""
    if isinstance(spec, ProxyConfig):
        return spec
    if not isinstance(spec, str) or not spec:
        raise ValueError("proxy must look like socks5://host:port")
    if any(ord(char) <= 0x20 or ord(char) == 0x7F
           or char in _BIDI_CONTROLS for char in spec):
        raise ValueError("proxy address contains whitespace or control characters")
    try:
        parsed = urlparse(spec)
        port = parsed.port  # raises ValueError on a malformed port
    except ValueError:
        raise ValueError(f"malformed proxy address: {spec!r}") from None
    if parsed.scheme not in ("socks5", "socks5h"):
        raise ValueError(
            f"unsupported proxy scheme {parsed.scheme!r}: "
            "only socks5://host:port is supported"
        )
    if parsed.username or parsed.password:
        raise ValueError(
            "proxy credentials are not supported; use a local proxy "
            "that needs no authentication"
        )
    if parsed.path or parsed.query or parsed.fragment:
        raise ValueError("proxy address is host and port only, no path or query")
    if not parsed.hostname:
        raise ValueError("proxy address has no host")
    if port is None:
        raise ValueError("proxy address must state its port, e.g. socks5://127.0.0.1:9050")
    if not 1 <= port <= 65535:
        raise ValueError("proxy port out of range")
    return ProxyConfig(host=parsed.hostname, port=port)


_REPLY_MEANINGS = {
    1: "general proxy failure",
    2: "connection not allowed by proxy rules",
    3: "network unreachable from the proxy",
    4: "host unreachable from the proxy",
    5: "connection refused by the peer",
    6: "proxy TTL expired",
    7: "proxy does not support CONNECT",
    8: "proxy does not support that address type",
}


def _remaining(deadline: float) -> float:
    left = deadline - time.monotonic()
    if left <= 0:
        raise SocksProxyError("proxy handshake timed out")
    return left


def _read_exactly(sock: socket.socket, count: int,
                  deadline: float) -> bytes:
    chunks = []
    remaining = count
    while remaining > 0:
        # One deadline for the whole handshake, not one timeout
        # per recv: a proxy dripping a byte just inside each
        # per-recv timeout otherwise holds the sync for as many
        # timeouts as the reply has bytes.
        sock.settimeout(_remaining(deadline))
        try:
            chunk = sock.recv(remaining)
        except (TimeoutError, socket.timeout):
            raise SocksProxyError(
                "proxy handshake timed out") from None
        if not chunk:
            raise SocksProxyError("proxy closed the connection mid-handshake")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def _send(sock: socket.socket, data: bytes, deadline: float) -> None:
    sock.settimeout(_remaining(deadline))
    try:
        sock.sendall(data)
    except (TimeoutError, socket.timeout):
        raise SocksProxyError("proxy handshake timed out") from None


def _destination(host: str, port: int) -> bytes:
    """SOCKS5 address block for the peer. Literal IPs travel as IPs
    — in every spelling the resolver accepts (``127.1``,
    ``0x7f000001``), judged by the same helper that judges whether
    an address is public, so an alternate spelling cannot travel
    as a *name* for the proxy to reinterpret — and every other
    name travels as a name for the proxy to resolve. A scoped
    IPv6 address is refused: its zone names one of this machine's
    interfaces, the packed form silently drops it, and the proxy
    would connect to that address on *its* link instead."""
    if isinstance(port, bool) or not isinstance(port, int) \
            or not 1 <= port <= 65535:
        raise SocksProxyError(f"peer port out of range: {port!r}")
    if not isinstance(host, str) or not host:
        raise SocksProxyError(f"peer hostname is empty: {host!r}")
    if "%" in host:
        raise SocksProxyError(
            f"peer address carries a zone or percent-encoding, "
            f"which names this machine's link, not the peer's: "
            f"{host!r}")
    ip = literal_ip_for_host(host)
    if isinstance(ip, ipaddress.IPv4Address):
        return b"\x01" + ip.packed + port.to_bytes(2, "big")
    if isinstance(ip, ipaddress.IPv6Address):
        return b"\x04" + ip.packed + port.to_bytes(2, "big")
    labels = host.rstrip(".").split(".")
    if all(label.isdigit()
           or (label.lower().startswith("0x") and len(label) > 2
               and all(char in "0123456789abcdef"
                       for char in label[2:].lower()))
           for label in labels):
        # Numeric-looking but naming no valid address: not a DNS
        # name, and handing it to the proxy's resolver to guess
        # at is how alternate spellings slip a judgement.
        raise SocksProxyError(
            f"peer hostname is numeric but names no address: {host!r}")
    try:
        _clean_hostname(host, "peer")
    except ValueError as error:
        raise SocksProxyError(str(error)) from None
    try:
        encoded = host.encode("idna")
    except (UnicodeError, ValueError):
        raise SocksProxyError(f"peer hostname cannot be encoded: {host!r}") from None
    if not encoded or len(encoded) > 255:
        raise SocksProxyError(f"peer hostname too long: {host!r}")
    return b"\x03" + bytes([len(encoded)]) + encoded + port.to_bytes(2, "big")


def socks5_connect(
    proxy: ProxyConfig, host: str, port: int, timeout: float = 10.0
) -> socket.socket:
    """Open a TCP connection to ``host:port`` through the proxy.

    Raises SocksProxyError (or the underlying OSError from dialing
    the proxy itself) on any refusal; never returns a direct socket.
    ``timeout`` bounds the whole handshake — dialing the proxy and
    every greeting/reply byte under one deadline — and then stays
    on the returned socket as its inactivity timeout.
    """
    if isinstance(timeout, bool) \
            or not isinstance(timeout, (int, float)) \
            or not math.isfinite(timeout) or timeout <= 0:
        raise SocksProxyError(
            f"proxy timeout must be a positive number: {timeout!r}")
    if not isinstance(proxy, ProxyConfig):
        proxy = parse_proxy(proxy)
    destination = _destination(host, port)
    deadline = time.monotonic() + timeout
    sock = socket.create_connection(
        (proxy.host, proxy.port), timeout=_remaining(deadline))
    try:
        # Greeting: SOCKS5, one method offered, no authentication.
        _send(sock, b"\x05\x01\x00", deadline)
        greeting = _read_exactly(sock, 2, deadline)
        if greeting[0] != 5:
            raise SocksProxyError(
                f"proxy answered with SOCKS version {greeting[0]}, expected 5"
            )
        if greeting[1] == 0x02:
            raise SocksProxyError(
                "proxy demands username/password authentication, "
                "which is not supported; use a local proxy that "
                "needs no authentication"
            )
        if greeting[1] != 0x00:
            raise SocksProxyError(
                "proxy refused the no-authentication method "
                f"(method {greeting[1]:#04x})"
            )
        # CONNECT request.
        _send(sock, b"\x05\x01\x00" + destination, deadline)
        header = _read_exactly(sock, 4, deadline)
        if header[0] != 5:
            raise SocksProxyError(
                f"proxy answered with SOCKS version {header[0]}, expected 5"
            )
        if header[2] != 0:
            raise SocksProxyError(
                "proxy reply carries a nonzero reserved byte")
        reply, address_type = header[1], header[3]
        # The bound address follows whatever the reply: consume it so
        # the stream is positioned at the peer's bytes.
        if address_type == 1:
            _read_exactly(sock, 4 + 2, deadline)
        elif address_type == 4:
            _read_exactly(sock, 16 + 2, deadline)
        elif address_type == 3:
            length = _read_exactly(sock, 1, deadline)[0]
            if length == 0:
                raise SocksProxyError(
                    "proxy replied with an empty bound address")
            _read_exactly(sock, length + 2, deadline)
        else:
            raise SocksProxyError(
                f"proxy replied with unknown address type {address_type}"
            )
        if reply != 0:
            meaning = _REPLY_MEANINGS.get(reply, f"proxy reply code {reply}")
            raise SocksProxyError(f"proxy could not reach {host}:{port}: {meaning}")
    except BaseException:
        sock.close()
        raise
    sock.settimeout(timeout)
    return sock


class _SocksHTTPConnection(http.client.HTTPConnection):
    def __init__(self, *args, proxy: ProxyConfig, **kwargs):
        super().__init__(*args, **kwargs)
        self._proxy = proxy

    def connect(self) -> None:
        self.sock = socks5_connect(
            self._proxy, self.host, self.port, timeout=self.timeout or 10.0
        )


class _SocksHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, *args, proxy: ProxyConfig, **kwargs):
        super().__init__(*args, **kwargs)
        self._proxy = proxy

    def connect(self) -> None:
        tunnel = socks5_connect(
            self._proxy, self.host, self.port, timeout=self.timeout or 10.0
        )
        context = self._context or ssl.create_default_context()
        # Certificate verification is against the peer's name, exactly
        # as on a direct connection; the proxy only carries bytes.
        try:
            self.sock = context.wrap_socket(
                tunnel, server_hostname=self.host)
        except BaseException:
            tunnel.close()
            raise


class _SocksHTTPHandler(urllib.request.HTTPHandler):
    def __init__(self, proxy: ProxyConfig):
        super().__init__()
        self._proxy = proxy

    def http_open(self, req):
        return self.do_open(
            partial(_SocksHTTPConnection, proxy=self._proxy), req
        )


class _SocksHTTPSHandler(urllib.request.HTTPSHandler):
    def __init__(self, proxy: ProxyConfig, context: ssl.SSLContext | None = None):
        super().__init__(context=context)
        self._proxy = proxy

    def https_open(self, req):
        return self.do_open(
            partial(_SocksHTTPSConnection, proxy=self._proxy),
            req,
            context=self._context,
        )


def make_proxy_opener(
    proxy: str | ProxyConfig,
    tls_context: ssl.SSLContext | None = None,
    extra_handlers=(),
) -> urllib.request.OpenerDirector:
    """A urllib opener whose http/https connections all go through
    the SOCKS5 proxy. Environment proxy variables are explicitly
    disabled: a stray ``http_proxy`` must not reroute (or unroute)
    traffic the operator asked to carry through this proxy.
    Redirects re-open through the same handlers, so a redirect
    cannot step outside the proxy either. ``tls_context`` pins TLS
    verification (see tls.py); without it the system trust store
    verifies HTTPS peers inside the tunnel. ``extra_handlers`` lets
    a caller keep its own redirect policy (checked redirects for
    fetch lists, no redirects for address probes) inside the proxy
    instead of falling back to urllib's default redirect handling."""
    config = parse_proxy(proxy)
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        _SocksHTTPHandler(config),
        _SocksHTTPSHandler(config, context=tls_context),
        *extra_handlers,
    )
