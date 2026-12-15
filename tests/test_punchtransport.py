"""Integrated hole-punch transport: shelf traffic over punched UDP.

The sandbox refuses unconnected UDP sendto (EPERM), even on
loopback, so network tests drive an in-memory datagram network
through the sock_factory seam, as the hole-punch probe tests do.
The datagram core is also driven directly for the
anti-amplification properties: no fragments before the challenge
cookie is echoed, silence for a wrong token, and malformed
datagrams counted, never crashed on. The bridge and the sync
above it are real loopback HTTP and the real verified sync.
"""

from __future__ import annotations

import json
import socket
import struct
import threading
import urllib.error
import urllib.request

import pytest

from cypherlibrary import Identity, Node, cli
from cypherlibrary.punchtransport import (
    FRAGMENT_PAYLOAD,
    MAGIC,
    PunchClient,
    PunchServeStats,
    PunchServer,
    PunchTransportError,
    _build_request,
    is_allowlisted_path,
    make_punch_bridge,
    run_punch_serve,
    run_punch_sync,
)
from cypherlibrary.ratelimit import RateLimiter

DATA = b"A punched document, copied many times over. " * 40
TOKEN = "agreed-token-1"
SERVER_PORT = 42101
CLIENT_PORT = 42102
PEER = ("127.0.0.1", CLIENT_PORT)


class FakeNetwork:
    """In-memory UDP: endpoints by port, optional drop predicate."""

    def __init__(self, drop=None):
        self.endpoints = {}
        self.drop = drop  # (data, src_port, dst_port) -> bool
        self.sent = []  # (data, src_port, dst_port)
        self._lock = threading.Lock()

    def socket(self, family):
        return FakeSocket(self)

    def deliver(self, data, src_port, dst_port):
        with self._lock:
            self.sent.append((data, src_port, dst_port))
            if self.drop is not None and self.drop(
                    data, src_port, dst_port):
                return
            target = self.endpoints.get(dst_port)
        if target is not None:
            target._enqueue(data, ("127.0.0.1", src_port))


class FakeSocket:
    def __init__(self, network):
        self.network = network
        self.port = None
        self.timeout = None
        self.closed = False
        self._queue = []
        self._condition = threading.Condition()

    def setsockopt(self, *args):
        pass

    def bind(self, address):
        self.port = address[1]
        with self.network._lock:
            self.network.endpoints[self.port] = self

    def getsockname(self):
        return ("127.0.0.1", self.port)

    def settimeout(self, timeout):
        self.timeout = timeout

    def sendto(self, data, sockaddr):
        self.network.deliver(bytes(data), self.port, sockaddr[1])
        return len(data)

    def _enqueue(self, data, source):
        with self._condition:
            self._queue.append((data, source))
            self._condition.notify()

    def recvfrom(self, size):
        with self._condition:
            if not self._queue:
                self._condition.wait(self.timeout)
            if not self._queue:
                raise socket.timeout
            return self._queue.pop(0)

    def close(self):
        self.closed = True
        with self.network._lock:
            self.network.endpoints.pop(self.port, None)


def seeded_node(name="origin", data=DATA, chunk_size=128):
    node = Node(name)
    record = node.add_work(
        data, Identity.generate(), title="Punched Work",
        author="A. Writer", format="txt", chunk_size=chunk_size)
    return node, record


def serve_in_thread(node, network, token=None, seconds=30.0):
    stop = threading.Event()
    outcome = {}

    def run():
        outcome["stats"] = run_punch_serve(
            node, f"127.0.0.1:{CLIENT_PORT}", local_port=SERVER_PORT,
            token=token, seconds=seconds,
            sock_factory=network.socket, stop_event=stop,
            rate_limiter=False)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return stop, thread, outcome


def client_on(network, token=None):
    sock = network.socket(socket.AF_INET)
    sock.bind(("127.0.0.1", CLIENT_PORT))
    return PunchClient(sock, ("127.0.0.1", SERVER_PORT), token=token)


# -- end to end ----------------------------------------------------------


def test_work_syncs_over_punched_udp_and_verifies():
    origin, record = seeded_node()
    network = FakeNetwork()
    stop, thread, outcome = serve_in_thread(origin, network,
                                            token=TOKEN)
    try:
        reader = Node("reader")
        report = run_punch_sync(
            reader, f"127.0.0.1:{SERVER_PORT}",
            local_port=CLIENT_PORT, token=TOKEN, seconds=20.0,
            sock_factory=network.socket)
    finally:
        stop.set()
        thread.join(timeout=5)
    assert report["peers_failed"] == 0
    assert reader.get_work(record.work_id) == DATA
    stats = outcome["stats"]
    assert stats.requests_served >= 3  # catalog, chunks, gossip
    assert stats.responses_completed >= 3
    assert stats.challenges_sent >= 3  # every GET proved itself
    assert stats.probes_received >= 1


def test_fragment_loss_is_recovered_by_retransmit():
    # One large chunk: the answer spans several windows.
    data = bytes(range(256)) * 700  # ~179 KiB, one chunk
    origin, record = seeded_node(data=data, chunk_size=262144)
    chunk_id = origin.manifests[record.work_id].chunk_ids[0]
    dropped = {"done": False}

    def drop(data_bytes, src, dst):
        if src != SERVER_PORT or dropped["done"]:
            return False
        if data_bytes.startswith(MAGIC + b"F"):
            sequence, = struct.unpack(
                ">I", data_bytes[len(MAGIC) + 1 + 8 + 2:
                                  len(MAGIC) + 1 + 8 + 2 + 4])
            if sequence == 3:
                dropped["done"] = True
                return True
        return False

    network = FakeNetwork(drop=drop)
    stop, thread, outcome = serve_in_thread(origin, network)
    try:
        client = client_on(network)
        status, body = client.get(f"/chunk/{chunk_id}", timeout=20.0)
    finally:
        stop.set()
        thread.join(timeout=5)
    assert dropped["done"]
    assert status == 200
    assert len(body) > 64 * FRAGMENT_PAYLOAD  # several windows
    payload = json.loads(body)
    assert payload["chunk_id"] == chunk_id
    assert outcome["stats"].fragments_retransmitted >= 1


def test_bridge_is_loopback_and_refuses_other_paths():
    origin, _ = seeded_node()
    network = FakeNetwork()
    stop, thread, _ = serve_in_thread(origin, network)
    bridge = make_punch_bridge(client_on(network), timeout=10.0)
    bridge_thread = threading.Thread(
        target=bridge.serve_forever, daemon=True)
    bridge_thread.start()
    try:
        assert bridge.server_address[0] == "127.0.0.1"
        base = f"http://127.0.0.1:{bridge.server_address[1]}"
        with urllib.request.urlopen(f"{base}/info", timeout=10) as r:
            assert json.loads(r.read())["name"] == "origin"
        with pytest.raises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(f"{base}/admin", timeout=10)
        assert caught.value.code == 404
    finally:
        bridge.shutdown()
        bridge.server_close()
        stop.set()
        thread.join(timeout=5)


# -- anti-amplification / refusal properties (datagram core) -------------


def core_server(token=None, **kwargs):
    origin, record = seeded_node()
    kwargs.setdefault("rate_limiter", False)
    return PunchServer(origin, peer=PEER, token=token, **kwargs), record


def ask(server, path, token=None, source=PEER, request_id=b"12345678"):
    """Drive one request through challenge + echo; return replies."""
    request = _build_request(token, request_id, bytes(16), path)
    replies = server.handle_datagram(request, source)
    assert len(replies) == 1
    challenge = replies[0]
    assert challenge.startswith(MAGIC + b"C")
    assert len(challenge) <= len(request)  # never amplifies
    cookie = challenge[len(MAGIC) + 1 + 8:]
    return server.handle_datagram(
        _build_request(token, request_id, cookie, path), source)


def test_no_fragments_before_cookie_echoed():
    server, _ = core_server()
    request = _build_request(None, b"12345678", bytes(16), "/catalog")
    replies = server.handle_datagram(request, PEER)
    assert len(replies) == 1
    assert replies[0].startswith(MAGIC + b"C")
    assert server.stats.requests_served == 0
    assert server.stats.fragments_sent == 0
    # A forged cookie gets a fresh challenge, still no fragments.
    forged = _build_request(None, b"12345678", b"\x01" * 16, "/catalog")
    replies = server.handle_datagram(forged, PEER)
    assert len(replies) == 1
    assert replies[0].startswith(MAGIC + b"C")
    assert server.stats.fragments_sent == 0


def test_cookie_is_bound_to_source_and_path():
    server, _ = core_server()
    request = _build_request(None, b"12345678", bytes(16), "/catalog")
    challenge = server.handle_datagram(request, PEER)[0]
    cookie = challenge[len(MAGIC) + 1 + 8:]
    # Same cookie, different path: not proof for that path.
    replies = server.handle_datagram(
        _build_request(None, b"12345678", cookie, "/peers"), PEER)
    assert replies[0].startswith(MAGIC + b"C")
    assert server.stats.fragments_sent == 0


def test_wrong_token_gets_silence():
    server, _ = core_server(token=TOKEN)
    for token in (None, "wrong-token-1"):
        request = _build_request(token, b"12345678", bytes(16),
                                 "/catalog")
        assert server.handle_datagram(request, PEER) == []
    assert server.stats.ignored_token_mismatch == 2
    assert server.stats.challenges_sent == 0
    assert server.stats.fragments_sent == 0


def test_wrong_source_gets_nothing():
    server, _ = core_server()
    request = _build_request(None, b"12345678", bytes(16), "/catalog")
    assert server.handle_datagram(
        request, ("127.0.0.1", CLIENT_PORT + 9)) == []
    assert server.stats.ignored_wrong_source == 1
    assert server.stats.challenges_sent == 0


def test_non_allowlisted_path_refused_after_cookie():
    server, _ = core_server()
    replies = ask(server, "/etc/passwd")
    assert len(replies) == 1
    fragment = replies[0]
    status, = struct.unpack(
        ">H", fragment[len(MAGIC) + 1 + 8:len(MAGIC) + 1 + 8 + 2])
    assert status == 403
    assert server.stats.refused_path == 1
    assert not is_allowlisted_path("/etc/passwd")
    assert is_allowlisted_path("/chunk/" + "a" * 64)
    assert not is_allowlisted_path("/chunk/" + "a" * 63)


def test_malformed_datagrams_never_crash_the_server():
    server, _ = core_server()
    junk = [b"", b"\x00" * 100, MAGIC, MAGIC + b"Z" + b"x" * 50,
            MAGIC + b"Q" + b"short", MAGIC + b"A" + b"x" * 10,
            b"y" * 5000, MAGIC + b"Q" + b"1" * 8 + bytes(32)
            + b"/catalog?x=1"]
    for datagram in junk:
        assert server.handle_datagram(datagram, PEER) == []
    assert server.stats.ignored_malformed == len(junk)
    # Still serving afterwards.
    replies = ask(server, "/info")
    assert replies and replies[0].startswith(MAGIC + b"F")


def test_rate_limit_answers_429_after_cookie():
    limiter = RateLimiter(catalog_burst=1, catalog_per_second=0.01,
                          global_catalog_burst=1,
                          global_catalog_per_second=0.01,
                          exempt_loopback=False)
    server, _ = core_server(rate_limiter=limiter)
    ask(server, "/info", request_id=b"11111111")
    replies = ask(server, "/info", request_id=b"22222222")
    status, = struct.unpack(
        ">H", replies[0][len(MAGIC) + 1 + 8:len(MAGIC) + 1 + 8 + 2])
    assert status == 429
    assert server.stats.rate_limited == 1


def test_oversized_answer_is_capped(monkeypatch):
    import cypherlibrary.punchtransport as transport
    monkeypatch.setattr(transport, "MAX_BODY_BYTES", 64)
    server, _ = core_server()
    replies = ask(server, "/catalog")
    status, = struct.unpack(
        ">H", replies[0][len(MAGIC) + 1 + 8:len(MAGIC) + 1 + 8 + 2])
    assert status == 503


def test_client_times_out_against_silence():
    network = FakeNetwork()  # nobody serves SERVER_PORT
    client = client_on(network, token="wrong-token-1")
    with pytest.raises(PunchTransportError, match="no complete answer"):
        client.get("/catalog", timeout=0.6)


def test_wrong_token_sync_fails_honestly():
    origin, _ = seeded_node()
    network = FakeNetwork()
    stop, thread, outcome = serve_in_thread(origin, network,
                                            token=TOKEN)
    try:
        reader = Node("reader")
        with pytest.raises(PunchTransportError,
                           match="no complete answer"):
            run_punch_sync(
                reader, f"127.0.0.1:{SERVER_PORT}",
                local_port=CLIENT_PORT, token="wrong-token-1",
                seconds=1.5, sock_factory=network.socket)
    finally:
        stop.set()
        thread.join(timeout=5)
    assert outcome["stats"].requests_served == 0
    assert outcome["stats"].ignored_token_mismatch >= 1


# -- CLI -------------------------------------------------------------------


def test_cli_punch_serve_and_sync(tmp_path, capsys, monkeypatch):
    seen = {}

    def fake_serve(node, peer, **kwargs):
        seen["serve"] = (peer, kwargs)
        kwargs["on_ready"](41000, peer, ())
        return PunchServeStats(requests_served=2,
                               responses_completed=2)

    def fake_sync(node, peer, **kwargs):
        seen["sync"] = (peer, kwargs)
        kwargs["on_ready"](41001, peer, ())
        return {"peers_failed": 0}

    monkeypatch.setattr(cli, "run_punch_serve", fake_serve)
    monkeypatch.setattr(cli, "run_punch_sync", fake_sync)
    assert cli.main(["--data", str(tmp_path), "punch-serve",
                     "203.0.113.9:40000", "--local-port", "41000",
                     "--seconds", "60", "--token", TOKEN]) == 0
    assert cli.main(["--data", str(tmp_path), "punch-sync",
                     "203.0.113.9:40000", "--token", TOKEN]) == 0
    out = capsys.readouterr().out
    assert TOKEN not in out
    assert "not anonymity" in out
    assert seen["serve"][1]["local_port"] == 41000
    assert seen["sync"][1]["seconds"] == 120.0


def test_cli_punch_sync_failure_is_reported(tmp_path, capsys,
                                            monkeypatch):
    def fake_sync(node, peer, **kwargs):
        raise PunchTransportError("no complete answer for /catalog")

    monkeypatch.setattr(cli, "run_punch_sync", fake_sync)
    assert cli.main(["--data", str(tmp_path), "punch-sync",
                     "203.0.113.9:40000"]) == 1
    assert "did not complete" in capsys.readouterr().err
