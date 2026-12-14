"""SOCKS5 handshake/address hardening.

The proxy client predated the address-encoding and slow-loris
rounds, and it showed, reproduced before fixing: the handshake
timeout was per-recv, so a proxy dripping one byte just inside
each timeout held a sync for as many timeouts as the reply had
bytes (4.4s against a 0.6s timeout); a scoped IPv6 destination
(``fe80::1%eth0``) was packed without its zone, so the proxy
would connect to that address on *its* link; alternate IPv4
spellings (``127.1``) travelled as names for the proxy's
resolver to reinterpret; hostnames carrying NUL/space/slash
travelled verbatim; a percent-encoded or bidi-carrying proxy
host parsed cleanly; and a ``ProxyConfig`` built directly
skipped every check ``parse_proxy`` makes. The handshake now
runs under one deadline, destinations are judged by the same
helper that judges public addresses, and both hosts are
validated however they were constructed.
"""

import socket
import threading
import time

import pytest

from cypherlibrary.socks import (
    ProxyConfig,
    SocksProxyError,
    _destination,
    parse_proxy,
    socks5_connect,
)


class DripProxy:
    """Answers the greeting one byte at a time, slower than the
    client's whole timeout but faster than any single recv."""

    def __init__(self, delay=0.35):
        self.delay = delay
        self._server = socket.socket()
        self._server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._server.bind(("127.0.0.1", 0))
        self._server.listen(4)
        self.port = self._server.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        try:
            client, _ = self._server.accept()
        except OSError:
            return
        with client:
            try:
                client.recv(3)
                for byte in b"\x05\x00\x05\x00\x00\x01" + b"\x00" * 6:
                    client.sendall(bytes([byte]))
                    time.sleep(self.delay)
            except OSError:
                pass

    def close(self):
        self._server.close()


def test_dripping_proxy_hits_one_handshake_deadline():
    proxy = DripProxy()
    try:
        started = time.monotonic()
        with pytest.raises(SocksProxyError, match="timed out"):
            socks5_connect(
                ProxyConfig("127.0.0.1", proxy.port),
                "example.com", 80, timeout=0.6)
        # The whole handshake, not one timeout per byte: the
        # pre-fix client succeeded after ~4s here.
        assert time.monotonic() - started < 2.0
    finally:
        proxy.close()


def test_scoped_or_percent_destination_refused():
    for host in ["fe80::1%eth0", "fe80::1%25eth0",
                 "%31%32%37.0.0.1", "example%2ecom"]:
        with pytest.raises(SocksProxyError):
            _destination(host, 80)


def test_alternate_ipv4_spellings_travel_as_the_address():
    for host in ["127.1", "0x7f000001", "0177.0.0.1", "2130706433"]:
        assert _destination(host, 80) == \
            b"\x01\x7f\x00\x00\x01\x00\x50", host
    # Numeric-looking but naming no address is not a DNS name.
    for host in ["999.1", "1.2.3.4.5", "0x100000000"]:
        with pytest.raises(SocksProxyError):
            _destination(host, 80)


def test_hostname_characters_no_name_carries_refused():
    for host in ["evil\x00.com", "a b.com", "a/b.com", "a@b.com",
                 "user:pass@host", "ho\u202est.com", "a\\b.com",
                 "", None, 42]:
        with pytest.raises(SocksProxyError):
            _destination(host, 80)
    # Ordinary names still travel as names, onion included.
    assert _destination("a" * 56 + ".onion", 80)[0] == 3
    assert _destination("shelf.example.com.", 80)[0] == 3
    assert _destination("::1", 80)[0] == 4


def test_destination_port_validated():
    for port in [0, 65536, -1, True, 80.0, "80"]:
        with pytest.raises(SocksProxyError):
            _destination("example.com", port)


def test_proxy_config_validated_however_built():
    for host, port in [("", 9050), ("127.0.0.1", 99999),
                       ("127.0.0.1", 0), ("127.0.0.1", True),
                       ("ho st", 9050), ("%31%32%37.0.0.1", 9050),
                       ("ho\u202est", 9050), (None, 9050)]:
        with pytest.raises(ValueError):
            ProxyConfig(host, port)
    # Alternate spellings normalise to the address dialed.
    assert ProxyConfig("127.1", 9050).host == "127.0.0.1"
    assert parse_proxy("socks5://0177.0.0.1:9050").host == "127.0.0.1"


def test_proxy_address_spellings_refused_or_normalised():
    for spec in ["socks5://%31%32%37.0.0.1:9050",
                 "socks5://ho\u202est:9050",
                 "socks5://[fe80::1%25bad zone]:9050"]:
        with pytest.raises(ValueError):
            parse_proxy(spec)
    # A scoped proxy on this machine's own link stays usable,
    # stored in resolver spelling and printed in URL spelling.
    config = parse_proxy("socks5://[fe80::1%25eth0]:9050")
    assert config.host == "fe80::1%eth0"
    assert str(config) == "socks5://[fe80::1%25eth0]:9050"


def test_timeout_validated_before_any_dial():
    for timeout in [0, -1, float("inf"), float("nan"), True, "5"]:
        with pytest.raises(SocksProxyError):
            socks5_connect(
                ProxyConfig("127.0.0.1", 1),
                "example.com", 80, timeout=timeout)


def test_reserved_byte_and_empty_bound_address_refused():
    for reply in [b"\x05\x00\x01\x01" + b"\x00" * 6,
                  b"\x05\x00\x00\x03\x00\x00\x50"]:
        server = socket.socket()
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        port = server.getsockname()[1]

        def serve(reply=reply, server=server):
            try:
                client, _ = server.accept()
            except OSError:
                return
            with client:
                client.recv(3)
                client.sendall(b"\x05\x00")
                client.recv(100)
                client.sendall(reply)
                time.sleep(0.2)

        threading.Thread(target=serve, daemon=True).start()
        try:
            with pytest.raises(SocksProxyError):
                socks5_connect(
                    ProxyConfig("127.0.0.1", port),
                    "example.com", 80, timeout=5)
        finally:
            server.close()
