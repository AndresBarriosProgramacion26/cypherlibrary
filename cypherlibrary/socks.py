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
import socket
import ssl
import urllib.request
from dataclasses import dataclass
from functools import partial
from urllib.parse import urlparse


class SocksProxyError(OSError):
    """The proxy could not or would not carry the connection.

    Subclasses OSError so urllib wraps it like any other connection
    failure; the message says which step refused."""


@dataclass(frozen=True)
class ProxyConfig:
    host: str
    port: int

    def __str__(self) -> str:
        host = f"[{self.host}]" if ":" in self.host else self.host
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
    if any(ord(char) <= 0x20 or ord(char) == 0x7F for char in spec):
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


def _read_exactly(sock: socket.socket, count: int) -> bytes:
    chunks = []
    remaining = count
    while remaining > 0:
        chunk = sock.recv(remaining)
        if not chunk:
            raise SocksProxyError("proxy closed the connection mid-handshake")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def _destination(host: str, port: int) -> bytes:
    """SOCKS5 address block for the peer. Literal IPs travel as IPs;
    every name travels as a name for the proxy to resolve."""
    if not 1 <= port <= 65535:
        raise SocksProxyError(f"peer port out of range: {port}")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if isinstance(ip, ipaddress.IPv4Address):
        return b"\x01" + ip.packed + port.to_bytes(2, "big")
    if isinstance(ip, ipaddress.IPv6Address):
        return b"\x04" + ip.packed + port.to_bytes(2, "big")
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
    """
    destination = _destination(host, port)
    sock = socket.create_connection((proxy.host, proxy.port), timeout=timeout)
    try:
        sock.settimeout(timeout)
        # Greeting: SOCKS5, one method offered, no authentication.
        sock.sendall(b"\x05\x01\x00")
        greeting = _read_exactly(sock, 2)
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
        sock.sendall(b"\x05\x01\x00" + destination)
        header = _read_exactly(sock, 4)
        if header[0] != 5:
            raise SocksProxyError(
                f"proxy answered with SOCKS version {header[0]}, expected 5"
            )
        reply, address_type = header[1], header[3]
        # The bound address follows whatever the reply: consume it so
        # the stream is positioned at the peer's bytes.
        if address_type == 1:
            _read_exactly(sock, 4 + 2)
        elif address_type == 4:
            _read_exactly(sock, 16 + 2)
        elif address_type == 3:
            length = _read_exactly(sock, 1)[0]
            _read_exactly(sock, length + 2)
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
        self.sock = context.wrap_socket(tunnel, server_hostname=self.host)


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
