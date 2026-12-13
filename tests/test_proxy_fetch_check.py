"""SOCKS5 proxy in fetch-list and check-address (v0.3 anonymity).

Sync already routed through a proxy; the other two commands that
dial out did not, so building a starter shelf told every collection
the curator's address, and a .onion shelf could not be checked at
all. The properties under test match sync's: hostnames travel to
the proxy as names (remote resolution), redirects stay inside the
proxy under the same checked rules, and a failing proxy fails
closed — the target is never dialed directly as a fallback.
"""

import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from cypherlibrary import Identity, Node, serve_in_thread
from cypherlibrary.cli import main as cli_main
from cypherlibrary.fetchlist import (
    FetchListError,
    apply_fetch_list,
    download_work,
    parse_fetch_list,
)
from cypherlibrary.reachability import assess_address, probe_address
from tests.test_socks import FakeSocksProxy

ONION = "b" * 56 + ".onion"
TEXT = b"a public-domain text fetched through a proxy\n"


class Collection:
    """A tiny HTTP collection that records every hit."""

    def __init__(self, routes):
        self.routes = routes  # path -> (status, headers, body)
        self.hits = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                outer.hits.append(self.path)
                status, headers, body = outer.routes.get(
                    self.path, (404, {}, b"nope"))
                self.send_response(status)
                for name, value in headers.items():
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self._server.server_address[1]
        threading.Thread(target=self._server.serve_forever,
                         daemon=True).start()

    def close(self):
        self._server.shutdown()


def dead_proxy_spec():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return f"socks5://127.0.0.1:{port}"


def fetch_plan(url):
    return parse_fetch_list(json.dumps({
        "format": "cypherlibrary-fetch-list/1",
        "works": [{"url": url, "title": "Proxied Work",
                   "license": "Public domain", "format": "txt"}],
    }).encode(), allow_http=True)


def test_fetch_list_through_proxy_resolves_names_remotely(tmp_path):
    collection = Collection({"/work.txt": (200, {}, TEXT)})
    proxy = FakeSocksProxy(forward_to=("127.0.0.1", collection.port))
    try:
        node = Node("curator", tmp_path)
        plan = fetch_plan(f"http://{ONION}/work.txt")
        assert plan.ready, plan.skipped[0].problem
        report = apply_fetch_list(
            node, Identity.generate(), plan,
            allow_http=True, proxy=proxy.spec)
        assert len(report.added) == 1, report.skipped
        # The .onion name travelled to the proxy as a name (type 3);
        # it was never resolved or dialed on this machine.
        assert proxy.requests == [(3, ONION, 80)]
        assert collection.hits == ["/work.txt"]
    finally:
        proxy.close()
        collection.close()


def test_fetch_list_dead_proxy_fetches_nothing_directly(tmp_path):
    collection = Collection({"/work.txt": (200, {}, TEXT)})
    try:
        node = Node("curator", tmp_path)
        # The URL itself is directly reachable (loopback, allowed);
        # with a dead proxy configured it must still not be dialed.
        plan = parse_fetch_list(json.dumps({
            "format": "cypherlibrary-fetch-list/1",
            "works": [{"url": f"http://127.0.0.1:{collection.port}/work.txt",
                       "title": "Proxied Work",
                       "license": "Public domain", "format": "txt"}],
        }).encode(), allow_http=True, allow_private=True)
        report = apply_fetch_list(
            node, Identity.generate(), plan, allow_http=True,
            allow_private=True, proxy=dead_proxy_spec())
        assert report.added == []
        assert len(report.skipped) == 1
        assert collection.hits == []
    finally:
        collection.close()


def test_fetch_redirect_stays_in_proxy_and_stays_checked(tmp_path):
    collection = Collection({
        "/old.txt": (302, {"Location": "http://mirror.example/work.txt"},
                     b""),
        "/work.txt": (200, {}, TEXT),
        "/to-lan.txt": (302, {"Location": "http://127.0.0.1:9/work.txt"},
                        b""),
    })
    proxy = FakeSocksProxy(forward_to=("127.0.0.1", collection.port))
    try:
        node = Node("curator", tmp_path)
        report = apply_fetch_list(
            node, Identity.generate(),
            fetch_plan("http://collection.example/old.txt"),
            allow_http=True, proxy=proxy.spec)
        assert len(report.added) == 1, report.skipped
        # Both hops went to the proxy as names.
        assert [host for _, host, _ in proxy.requests] == [
            "collection.example", "mirror.example"]

        # A redirect into private space is refused even though the
        # proxy could reach it: the proxy is not a LAN-probe bypass.
        report = apply_fetch_list(
            node, Identity.generate(),
            fetch_plan("http://collection.example/to-lan.txt"),
            allow_http=True, proxy=proxy.spec)
        assert report.added == []
        assert "redirect refused" in report.skipped[0][1]
        assert all(host != "127.0.0.1" for _, host, _ in proxy.requests)
    finally:
        proxy.close()
        collection.close()


def test_bad_proxy_refused_before_any_dial(tmp_path):
    collection = Collection({"/work.txt": (200, {}, TEXT)})
    try:
        node = Node("curator", tmp_path)
        with pytest.raises(FetchListError, match="refused proxy"):
            apply_fetch_list(
                node, Identity.generate(),
                fetch_plan("http://collection.example/work.txt"),
                allow_http=True, proxy="http://127.0.0.1:9050")
        entry = fetch_plan("http://collection.example/work.txt").ready[0]
        with pytest.raises(FetchListError, match="either opener or proxy"):
            download_work(entry, allow_http=True,
                          opener=lambda *a, **k: None,
                          proxy="socks5://127.0.0.1:9050")
        assert collection.hits == []
    finally:
        collection.close()


def test_check_address_onion_through_proxy(tmp_path):
    shelf = Node("onion-shelf", tmp_path)
    server, url = serve_in_thread(shelf)
    port = int(url.rsplit(":", 1)[1])
    proxy = FakeSocksProxy(forward_to=("127.0.0.1", port))
    try:
        result = probe_address(f"http://{ONION}", proxy=proxy.spec)
        assert result.is_shelf, result.detail
        assert result.assessment.kind == "onion"
        assert proxy.requests == [(3, ONION, 80)]
    finally:
        proxy.close()
        server.shutdown()


def test_check_address_dead_proxy_never_dials_directly(tmp_path):
    shelf = Node("direct-shelf", tmp_path)
    server, url = serve_in_thread(shelf)
    try:
        # Directly reachable, but the configured proxy is dead:
        # fail closed instead of quietly probing directly.
        result = probe_address(url, proxy=dead_proxy_spec())
        assert not result.answered
        assert not result.is_shelf
        assert "not dialed directly" in result.detail
        with pytest.raises(ValueError, match="proxy"):
            probe_address(url, proxy="socks5://127.0.0.1")
    finally:
        server.shutdown()


def test_check_address_redirect_not_followed_through_proxy():
    collection = Collection({
        "/info": (302, {"Location": "http://elsewhere.example/info"}, b""),
    })
    proxy = FakeSocksProxy(forward_to=("127.0.0.1", collection.port))
    try:
        result = probe_address("http://shelf.example", proxy=proxy.spec)
        assert result.answered and not result.is_shelf
        assert [host for _, host, _ in proxy.requests] == ["shelf.example"]
    finally:
        proxy.close()
        collection.close()


def test_onion_assessment_warns_proxy_only():
    assessment = assess_address(f"http://{ONION}")
    assert assessment.kind == "onion"
    assert any("--proxy" in warning for warning in assessment.warnings)


def test_environment_proxy_cannot_reroute_direct_probe(
        tmp_path, monkeypatch):
    shelf = Node("env-shelf", tmp_path)
    server, url = serve_in_thread(shelf)
    try:
        monkeypatch.setenv("http_proxy", dead_proxy_spec().replace(
            "socks5://", "http://"))
        monkeypatch.setenv("HTTP_PROXY", dead_proxy_spec().replace(
            "socks5://", "http://"))
        result = probe_address(url)
        assert result.is_shelf, result.detail
    finally:
        server.shutdown()


def test_cli_proxy_flags_refuse_bad_spec(tmp_path, capsys):
    listing = tmp_path / "list.json"
    listing.write_text(json.dumps({
        "format": "cypherlibrary-fetch-list/1",
        "works": [{"url": "https://collection.example/work.txt",
                   "title": "Proxied Work",
                   "license": "Public domain", "format": "txt"}],
    }))
    base = ["--data", str(tmp_path / "node")]
    assert cli_main(base + ["fetch-list", str(listing),
                            "--proxy", "http://127.0.0.1:9050"]) == 1
    assert "Refused --proxy" in capsys.readouterr().err
    # Dry run with a good proxy still dials nothing, but says where
    # --apply would fetch from.
    assert cli_main(base + ["fetch-list", str(listing), "--proxy",
                            "socks5://127.0.0.1:9050"]) == 0
    assert "through SOCKS5 proxy" in capsys.readouterr().out
    assert cli_main(base + ["check-address", f"http://{ONION}",
                            "--proxy", "socks5://127.0.0.1"]) == 1
    assert "Refused --proxy" in capsys.readouterr().err
