"""Reader Host guard: the whole host is judged, never a prefix.

Reproduced before the fix: the loopback reader answered 200 to
``Host: 127.evil.example`` and ``Host: 127.0.0.1.evil.example`` —
public DNS names anyone can register and rebind to 127.0.0.1 —
because the guard was ``host.startswith("127.")``. That is exactly
the DNS-rebinding attack the guard exists to stop: a website the
operator visits could read the whole shelf through their browser.
"""

import http.client

import pytest

from cypherlibrary import Identity, Node, serve_reader_in_thread
from cypherlibrary.reader import _host_header_is_loopback, _is_loopback_bind


@pytest.mark.parametrize("host", [
    "127.evil.example",
    "127.0.0.1.evil.example",
    "127.0.0.1.evil.example:8789",
    "evil.example",
    "evil.localhost.evil.example",
    "127.999.999.999",       # numeric-looking, names no address
    "192.168.1.1",           # LAN is not loopback
    "0.0.0.0",
    "[::1]evil",             # junk after the bracket
    "[::1]:abc",             # non-numeric port
    "127.0.0.1:abc",
    "::1",                   # bare IPv6 is not a valid Host header
    "",
    None,
])
def test_non_loopback_hosts_refused(host):
    assert not _host_header_is_loopback(host)


@pytest.mark.parametrize("host", [
    "127.0.0.1",
    "127.0.0.1:8789",
    "127.0.0.2",             # the whole 127/8 block is loopback
    "127.1",                 # inet_aton spelling of 127.0.0.1
    "2130706433",
    "0177.0.0.1",
    "0x7f000001",
    "[::1]",
    "[::1]:8789",
    "localhost",
    "localhost:8789",
    "localhost.",
    "shelf.localhost",       # special-use, nobody can register it
])
def test_loopback_hosts_allowed(host):
    assert _host_header_is_loopback(host)


def test_bind_judgement_is_whole_host_too():
    # Binding "127.evil.example" resolves wherever DNS says; it must
    # not count as a loopback bind (which would silence the warning
    # and enable the Host guard under a false premise).
    assert _is_loopback_bind("127.0.0.2")
    assert _is_loopback_bind("::1")
    assert _is_loopback_bind("localhost")
    assert not _is_loopback_bind("127.evil.example")
    assert not _is_loopback_bind("0.0.0.0")
    assert not _is_loopback_bind("192.168.1.1")


def test_rebound_127_prefixed_host_gets_403_over_http():
    node = Node(name="host-guard-shelf")
    curator = Identity.generate()
    node.add_work(
        b"Capitulo um.\n", curator, title="Biblioteca Livre",
        author="Autora Exemplo", year=1911, language="pt",
        license="Public domain", format="txt",
    )
    server, base = serve_reader_in_thread(node)
    try:
        authority = base.split("://", 1)[1]
        for host, expected in [
            ("127.evil.example", 403),
            ("127.0.0.1.evil.example", 403),
            ("127.0.0.1", 200),
            ("localhost", 200),
        ]:
            conn = http.client.HTTPConnection(authority, timeout=5)
            conn.request("GET", "/", headers={"Host": host})
            response = conn.getresponse()
            body = response.read()
            conn.close()
            assert response.status == expected, host
            if expected == 403:
                assert b"Biblioteca" not in body
    finally:
        server.shutdown()
