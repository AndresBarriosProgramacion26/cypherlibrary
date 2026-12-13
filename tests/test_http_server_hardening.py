"""HTTP serving hardening: slow-loris connections and TLS handshakes.

Reproduced before the fix: the concurrency slot was taken inside
``do_GET`` after headers were parsed, and the shelf/reader handlers
had no socket timeout, so forty partial requests against a cap of
four pinned forty threads forever.  Worse, wrapping the listening
socket for TLS made ``accept()`` perform each handshake, so one raw
connection that never spoke TLS blocked every later HTTPS peer.
"""

import json
import shutil
import socket
import ssl
import subprocess
import threading
import time

import pytest

from cypherlibrary import Node
from cypherlibrary.httpserver import HANDLER_TIMEOUT_SECONDS
from cypherlibrary.reader import make_reader_server
from cypherlibrary.relay import Relay, make_relay_server
from cypherlibrary.tls import server_context


def serve(server):
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, server.server_address[1]


def raw_request(port, request=b"GET /info HTTP/1.0\r\n\r\n", timeout=5):
    with socket.create_connection(("127.0.0.1", port), timeout=timeout) as sock:
        sock.sendall(request)
        chunks = []
        while True:
            chunk = sock.recv(65536)
            if not chunk:
                return b"".join(chunks)
            chunks.append(chunk)


def partial_connection(port):
    sock = socket.create_connection(("127.0.0.1", port), timeout=5)
    sock.sendall(b"GET /catalog HTTP/1.1\r\nHost: shelf\r\n")
    return sock


def test_partial_requests_count_against_the_shelf_cap():
    server, port = serve(Node("shelf").make_server(
        "127.0.0.1", 0, rate_limiter=False, max_concurrent_requests=2))
    partials = [partial_connection(port) for _ in range(2)]
    try:
        # Both slots are held by requests that never finished their
        # headers; a complete third request is refused, not threaded.
        response = raw_request(port)
        assert response.startswith(b"HTTP/1.1 503")
        assert json.loads(response.split(b"\r\n\r\n", 1)[1])["error"] \
            == "shelf busy"
    finally:
        for sock in partials:
            sock.close()
    try:
        # Once the partial connections go away the shelf answers.
        deadline = time.monotonic() + 5
        while True:
            response = raw_request(port)
            if response.startswith(b"HTTP/1.0 200"):
                break
            assert time.monotonic() < deadline, response
            time.sleep(0.05)
    finally:
        server.shutdown()
        server.server_close()


def test_partial_request_loses_its_thread_on_timeout():
    server, port = serve(Node("shelf").make_server(
        "127.0.0.1", 0, rate_limiter=False, max_concurrent_requests=1))
    server.RequestHandlerClass.timeout = 0.3
    try:
        sock = partial_connection(port)
        sock.settimeout(5)
        # The server gives up on the unfinished headers and closes,
        # instead of holding the only slot forever.
        assert sock.recv(4096) == b""
        sock.close()
        assert raw_request(port).startswith(b"HTTP/1.0 200")
    finally:
        server.shutdown()
        server.server_close()


def test_all_three_servers_have_a_handler_timeout():
    shelf = Node("shelf").make_server("127.0.0.1", 0)
    reader = make_reader_server(Node("shelf"), "127.0.0.1", 0)
    relay = make_relay_server(Relay("token"), "127.0.0.1", 0)
    try:
        for server in (shelf, reader, relay):
            assert server.RequestHandlerClass.timeout \
                == HANDLER_TIMEOUT_SECONDS
    finally:
        for server in (shelf, reader, relay):
            server.server_close()


def test_partial_requests_count_against_the_reader_cap():
    server, port = serve(make_reader_server(
        Node("shelf"), "127.0.0.1", 0, max_concurrent_requests=1))
    partial = partial_connection(port)
    try:
        response = raw_request(port, b"GET / HTTP/1.0\r\nHost: 127.0.0.1\r\n\r\n")
        assert response.startswith(b"HTTP/1.1 503")
        assert json.loads(response.split(b"\r\n\r\n", 1)[1])["error"] \
            == "reader busy"
    finally:
        partial.close()
        server.shutdown()
        server.server_close()


def test_partial_requests_count_against_the_relay_cap():
    server, port = serve(make_relay_server(
        Relay("token"), "127.0.0.1", 0, rate_limiter=False,
        max_concurrent_requests=1))
    partial = partial_connection(port)
    try:
        response = raw_request(port)
        assert response.startswith(b"HTTP/1.1 503")
        assert json.loads(response.split(b"\r\n\r\n", 1)[1])["error"] \
            == "relay busy"
    finally:
        partial.close()
        server.shutdown()
        server.server_close()


def test_shelf_answers_other_methods_405_inside_the_limit():
    server, port = serve(Node("shelf").make_server(
        "127.0.0.1", 0, rate_limiter=False))
    try:
        for method in (b"POST", b"PUT", b"DELETE", b"PATCH",
                       b"OPTIONS", b"TRACE"):
            response = raw_request(
                port, method + b" /catalog HTTP/1.0\r\n"
                b"Content-Length: 0\r\n\r\n")
            assert response.startswith(b"HTTP/1.0 405"), (method, response)
            assert b"Allow: GET" in response
        head = raw_request(port, b"HEAD /info HTTP/1.0\r\n\r\n")
        assert head.startswith(b"HTTP/1.0 405")
        assert head.split(b"\r\n\r\n", 1)[1] == b""
    finally:
        server.shutdown()
        server.server_close()


def test_connection_cap_must_be_a_positive_int():
    for bad in (0, -1, True, 1.5, "4"):
        with pytest.raises(ValueError):
            Node("shelf").make_server(
                "127.0.0.1", 0, max_concurrent_requests=bad)
        with pytest.raises(ValueError):
            make_reader_server(
                Node("shelf"), "127.0.0.1", 0,
                max_concurrent_requests=bad)


@pytest.mark.skipif(shutil.which("openssl") is None,
                    reason="openssl is needed to mint a test certificate")
def test_idle_raw_connection_does_not_block_https(tmp_path):
    cert = tmp_path / "shelf.crt"
    key = tmp_path / "shelf.key"
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "rsa:2048",
         "-keyout", str(key), "-out", str(cert), "-days", "2",
         "-nodes", "-subj", "/CN=127.0.0.1",
         "-addext", "subjectAltName=IP:127.0.0.1"],
        check=True, capture_output=True)
    server, port = serve(Node("shelf").make_server(
        "127.0.0.1", 0, rate_limiter=False,
        tls_context=server_context(cert, key)))
    # One raw connection that never starts the handshake, and one
    # that speaks garbage instead of TLS: neither may stall the
    # accept loop or the peers behind them.
    idle = socket.create_connection(("127.0.0.1", port), timeout=5)
    garbage = socket.create_connection(("127.0.0.1", port), timeout=5)
    garbage.sendall(b"this is not TLS at all\r\n\r\n")
    try:
        context = ssl.create_default_context(cafile=str(cert))
        with socket.create_connection(("127.0.0.1", port), timeout=5) as raw:
            with context.wrap_socket(raw, server_hostname="127.0.0.1") as tls:
                tls.sendall(b"GET /info HTTP/1.0\r\n\r\n")
                assert tls.recv(4096).startswith(b"HTTP/1.0 200")
    finally:
        idle.close()
        garbage.close()
        server.shutdown()
        server.server_close()
