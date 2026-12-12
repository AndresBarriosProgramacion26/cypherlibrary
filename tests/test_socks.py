"""SOCKS5 proxy sync (v0.3 anonymity transport, first slice).

A fake SOCKS5 proxy on loopback records exactly what destination it
was asked for and relays to a real shelf. The properties under test
are the ones that make this an anonymity feature rather than a
convenience: hostnames travel to the proxy as names (remote
resolution, so .onion shelves work and nothing leaks to local DNS),
and a failing proxy fails closed — the peer is never dialed
directly as a fallback.
"""

import socket
import threading

import pytest

from cypherlibrary import Identity, Node, announce, serve_in_thread
from cypherlibrary.cli import main as cli_main
from cypherlibrary.socks import ProxyConfig, parse_proxy

DATA = b"a work that travels through a proxy " * 20
ONION = "a" * 56 + ".onion"


class FakeSocksProxy:
    """Minimal SOCKS5 server: no-auth greeting, CONNECT, then relay.

    ``forward_to`` maps every requested destination to this
    (host, port) — the fake stands in for an anonymity network that
    can resolve names this machine cannot. ``refuse_reply`` answers
    CONNECT with that reply code instead of relaying;
    ``demand_auth`` selects username/password in the greeting.
    """

    def __init__(self, forward_to=None, refuse_reply=None, demand_auth=False):
        self.forward_to = forward_to
        self.refuse_reply = refuse_reply
        self.demand_auth = demand_auth
        self.requests = []  # (address_type, host, port) per CONNECT
        self._server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._server.bind(("127.0.0.1", 0))
        self._server.listen(16)
        self.port = self._server.getsockname()[1]
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    @property
    def spec(self):
        return f"socks5://127.0.0.1:{self.port}"

    def close(self):
        self._server.close()

    def _serve(self):
        while True:
            try:
                client, _ = self._server.accept()
            except OSError:
                return
            threading.Thread(
                target=self._handle, args=(client,), daemon=True
            ).start()

    @staticmethod
    def _exactly(sock, count):
        data = b""
        while len(data) < count:
            chunk = sock.recv(count - len(data))
            if not chunk:
                raise ConnectionError("closed mid-handshake")
            data += chunk
        return data

    def _handle(self, client):
        try:
            greeting = self._exactly(client, 2)
            self._exactly(client, greeting[1])  # offered methods
            if self.demand_auth:
                client.sendall(b"\x05\x02")
                return
            client.sendall(b"\x05\x00")
            header = self._exactly(client, 4)
            address_type = header[3]
            if address_type == 1:
                host = socket.inet_ntoa(self._exactly(client, 4))
            elif address_type == 3:
                length = self._exactly(client, 1)[0]
                host = self._exactly(client, length).decode("ascii")
            elif address_type == 4:
                host = socket.inet_ntop(
                    socket.AF_INET6, self._exactly(client, 16))
            else:
                return
            port = int.from_bytes(self._exactly(client, 2), "big")
            self.requests.append((address_type, host, port))
            if self.refuse_reply is not None:
                client.sendall(
                    bytes([5, self.refuse_reply, 0, 1]) + b"\x00" * 6)
                return
            target_host, target_port = self.forward_to or (host, port)
            upstream = socket.create_connection(
                (target_host, target_port), timeout=5)
            client.sendall(b"\x05\x00\x00\x01" + b"\x00" * 6)
            self._relay(client, upstream)
        except (OSError, ConnectionError):
            pass
        finally:
            client.close()

    @staticmethod
    def _relay(client, upstream):
        def pump(source, sink):
            try:
                while True:
                    data = source.recv(65536)
                    if not data:
                        break
                    sink.sendall(data)
            except OSError:
                pass
            finally:
                try:
                    sink.shutdown(socket.SHUT_WR)
                except OSError:
                    pass

        thread = threading.Thread(
            target=pump, args=(client, upstream), daemon=True)
        thread.start()
        pump(upstream, client)
        upstream.close()


def shelf_with_work():
    shelf = Node("shelf")
    record = shelf.add_work(DATA, Identity.generate(), title="Proxied")
    server, url = serve_in_thread(shelf)
    return shelf, record, server, url


def test_parse_proxy_accepts_and_refuses():
    assert parse_proxy("socks5://127.0.0.1:9050") == ProxyConfig("127.0.0.1", 9050)
    assert parse_proxy("socks5h://localhost:9150").port == 9150
    assert str(parse_proxy("socks5://[::1]:9050")) == "socks5://[::1]:9050"
    for bad in [
        "http://127.0.0.1:9050",          # not SOCKS5
        "socks5://127.0.0.1",             # port must be stated
        "socks5://user:pass@127.0.0.1:9050",  # no credentials
        "socks5://127.0.0.1:9050/path",   # host and port only
        "socks5://127.0.0.1:99999",       # port out of range
        "127.0.0.1:9050",                 # scheme required
        "",
    ]:
        with pytest.raises(ValueError):
            parse_proxy(bad)


def test_sync_to_onion_address_through_proxy():
    shelf, record, server, url = shelf_with_work()
    shelf_port = int(url.rsplit(":", 1)[1])
    proxy = FakeSocksProxy(forward_to=("127.0.0.1", shelf_port))
    try:
        reader = Node("reader")
        # The .onion name cannot resolve on this machine; only the
        # proxy is asked to reach it, by name.
        report = reader.sync_from_url(
            f"http://{ONION}:{shelf_port}", proxy=proxy.spec)
        assert report["works"] == 1
        assert reader.get_work(record.work_id) == DATA
        assert proxy.requests, "proxy was never asked to connect"
        assert all(
            atyp == 3 and host == ONION
            for atyp, host, _ in proxy.requests
        ), proxy.requests
    finally:
        proxy.close()
        server.shutdown()


def test_sync_to_ip_literal_through_proxy():
    shelf, record, server, url = shelf_with_work()
    proxy = FakeSocksProxy()  # forwards to the requested destination
    try:
        reader = Node("reader")
        report = reader.sync_from_url(url, proxy=proxy.spec)
        assert report["works"] == 1
        assert all(atyp == 1 and host == "127.0.0.1"
                   for atyp, host, _ in proxy.requests)
    finally:
        proxy.close()
        server.shutdown()


def test_dead_proxy_fails_closed_never_dials_peer():
    shelf, record, server, url = shelf_with_work()
    # A port where nothing listens any more.
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    dead_port = probe.getsockname()[1]
    probe.close()
    try:
        reader = Node("reader")
        with pytest.raises(Exception):
            reader.sync_from_url(
                url, timeout=3, proxy=f"socks5://127.0.0.1:{dead_port}")
        assert not reader.has_work(record.work_id)
        assert reader.records == {}
    finally:
        server.shutdown()


def test_refusing_proxy_fails_closed_with_reason():
    shelf, record, server, url = shelf_with_work()
    proxy = FakeSocksProxy(refuse_reply=5)  # connection refused
    try:
        reader = Node("reader")
        with pytest.raises(Exception) as caught:
            reader.sync_from_url(url, proxy=proxy.spec)
        assert "refused" in str(caught.value).lower()
        assert reader.records == {}
    finally:
        proxy.close()
        server.shutdown()


def test_auth_demanding_proxy_is_refused_clearly():
    shelf, record, server, url = shelf_with_work()
    proxy = FakeSocksProxy(demand_auth=True)
    try:
        reader = Node("reader")
        with pytest.raises(Exception) as caught:
            reader.sync_from_url(url, proxy=proxy.spec)
        assert "authentication" in str(caught.value).lower()
    finally:
        proxy.close()
        server.shutdown()


def test_bad_proxy_refused_before_any_dial():
    shelf, record, server, url = shelf_with_work()
    try:
        reader = Node("reader")
        with pytest.raises(ValueError):
            reader.sync_from_url(url, proxy="http://127.0.0.1:9050")
        assert reader.records == {}
    finally:
        server.shutdown()


def test_environment_proxy_variables_do_not_reroute(monkeypatch):
    shelf, record, server, url = shelf_with_work()
    shelf_port = int(url.rsplit(":", 1)[1])
    proxy = FakeSocksProxy(forward_to=("127.0.0.1", shelf_port))
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:1")
    monkeypatch.setenv("https_proxy", "http://127.0.0.1:1")
    try:
        reader = Node("reader")
        report = reader.sync_from_url(
            f"http://{ONION}:{shelf_port}", proxy=proxy.spec)
        assert report["works"] == 1
    finally:
        proxy.close()
        server.shutdown()


def test_sync_known_through_proxy_and_private_still_skipped():
    shelf, record, server, url = shelf_with_work()
    shelf_port = int(url.rsplit(":", 1)[1])
    proxy = FakeSocksProxy(forward_to=("127.0.0.1", shelf_port))
    try:
        reader = Node("reader")
        onion_peer = announce(
            Identity.generate(), "onion-shelf",
            [f"http://{ONION}:{shelf_port}"])
        private_peer = announce(
            Identity.generate(), "lan-shelf", ["http://192.168.1.9:8788"])
        assert reader.add_peer_announcement(onion_peer)
        assert reader.add_peer_announcement(private_peer)
        report = reader.sync_from_known_peers(proxy=proxy.spec)
        assert report["peers_synced"] == 1
        assert report["peers_skipped_private"] == 1
        assert reader.get_work(record.work_id) == DATA
        assert all(host == ONION for _, host, _ in proxy.requests)
    finally:
        proxy.close()
        server.shutdown()


def test_cli_sync_proxy(tmp_path, capsys):
    shelf, record, server, url = shelf_with_work()
    shelf_port = int(url.rsplit(":", 1)[1])
    proxy = FakeSocksProxy(forward_to=("127.0.0.1", shelf_port))
    try:
        # A malformed proxy is refused before anything dials.
        assert cli_main([
            "--data", str(tmp_path / "bad"), "sync",
            f"http://{ONION}:{shelf_port}", "--proxy", "http://x:1",
        ]) == 1
        assert proxy.requests == []

        assert cli_main([
            "--data", str(tmp_path / "reader"), "sync",
            f"http://{ONION}:{shelf_port}", "--proxy", proxy.spec,
        ]) == 0
        out = capsys.readouterr().out
        assert "SOCKS5 proxy" in out
        assert proxy.requests
    finally:
        proxy.close()
        server.shutdown()
