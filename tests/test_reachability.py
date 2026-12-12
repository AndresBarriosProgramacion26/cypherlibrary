"""Reachability diagnosis: classification without dialing, probing
only the address the operator typed, and honest failure modes."""

import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from cypherlibrary.cli import main
from cypherlibrary.node import Node, serve_in_thread
from cypherlibrary.peers import is_public_address
from cypherlibrary.reachability import assess_address, probe_address


def test_classification_warns_about_unannounceable_addresses():
    cases = {
        "http://127.0.0.1:8788": "loopback",
        "http://192.168.1.20:8788": "private",
        "http://10.0.0.5:8788": "private",
        "http://[fd00::1]:8788": "private",
        "http://100.64.3.4:8788": "shared",  # carrier-grade NAT
        "http://169.254.1.1:8788": "link_local",
        "http://224.0.0.1:8788": "reserved",  # multicast
        "http://shelf.local:8788": "local_name",
        "http://localhost:8788": "local_name",
        "http://203.0.113.9:8788": "reserved",  # TEST-NET-3, not global
        "not a url": "invalid",
        "ftp://host.example": "invalid",
        "http://user:pass@host.example": "invalid",
    }
    for address, kind in cases.items():
        result = assess_address(address)
        assert result.kind == kind, address
        assert result.warnings, address
        assert not result.dialed_by_default, address


def test_public_and_dns_addresses():
    public = assess_address("http://8.8.8.8:8788")
    assert public.kind == "public_ip" and public.dialed_by_default
    assert public.warnings == ()
    dns = assess_address("https://shelf.example.org")
    assert dns.kind == "dns_name" and dns.dialed_by_default
    assert "another network" in dns.warnings[0]


def test_multicast_is_not_a_public_peer_address():
    # Regression: ipaddress reports multicast as is_global, so
    # sync-known would have dialed it by default.
    assert not is_public_address("http://224.0.0.1:8788")
    assert not is_public_address("http://[ff02::1]:8788")
    assert is_public_address("http://8.8.8.8:8788")


def test_probe_finds_a_real_shelf():
    server, url = serve_in_thread(Node(name="probe-shelf"))
    try:
        result = probe_address(url)
    finally:
        server.shutdown()
    assert result.answered and result.is_shelf
    assert result.shelf_name == "probe-shelf"
    assert result.protocol.startswith("cypherlibrary/")
    assert result.assessment.kind == "loopback"


def _serve(handler):
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


def test_probe_refuses_redirects_and_non_shelves():
    class Redirect(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            self.send_response(302)
            self.send_header("Location", "http://127.0.0.1:9/info")
            self.end_headers()

    server, url = _serve(Redirect)
    try:
        result = probe_address(url)
    finally:
        server.shutdown()
    assert result.answered and not result.is_shelf
    assert "302" in result.detail

    class NotAShelf(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            body = json.dumps({"protocol": "something-else/1"}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server, url = _serve(NotAShelf)
    try:
        result = probe_address(url)
    finally:
        server.shutdown()
    assert result.answered and not result.is_shelf


def test_probe_oversized_info_is_not_a_shelf():
    class Huge(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            body = json.dumps(
                {"protocol": "cypherlibrary/0.1", "pad": "x" * 200_000}
            ).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server, url = _serve(Huge)
    try:
        result = probe_address(url)
    finally:
        server.shutdown()
    assert result.answered and not result.is_shelf
    assert "oversized" in result.detail


def test_probe_unreachable_and_invalid():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()  # nothing listens there now
    result = probe_address(f"http://127.0.0.1:{port}", timeout=2.0)
    assert not result.answered and not result.is_shelf
    assert "nothing answered" in result.detail

    invalid = probe_address("ftp://host.example")
    assert not invalid.answered and "not probed" in invalid.detail


def test_cli_check_address_and_announce_warning(tmp_path, capsys):
    server, url = serve_in_thread(Node(name="cli-shelf"))
    try:
        assert main(["--data", str(tmp_path), "check-address", url]) == 0
    finally:
        server.shutdown()
    out = capsys.readouterr().out
    assert "loopback" in out and "answers there" in out
    assert "another network" in out  # the hairpin honesty note

    assert main(["--data", str(tmp_path), "check-address",
                 "http://192.168.1.20:9", "--timeout", "0.2"]) == 1
    out = capsys.readouterr().out
    assert "private" in out and "nothing answered" in out

    # Announcing a LAN address still works (a LAN shelf is legitimate)
    # but the operator is told sync-known skips it by default.
    assert main(["--data", str(tmp_path), "--name", "lan-shelf",
                 "announce", "http://192.168.1.20:8788"]) == 0
    out = capsys.readouterr().out
    assert "Warning" in out and "--allow-private" in out
    assert "check-address" in out
