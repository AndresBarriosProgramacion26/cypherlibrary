"""Client keepalive for punch-sync: the reader's NAT mapping
must not lapse while the sync ingests locally between GETs.
The serving side already probes every second; the syncing side
sent nothing between requests, so a slow ingest could let its
mapping expire mid-sync and the next chunk fetch would go to a
peer whose filter no longer admitted it.
"""

from __future__ import annotations

import socket
import threading
import time

import pytest

from cypherlibrary import Node
from cypherlibrary.holepunch import PROBE_BYTES, build_probe
from cypherlibrary.punchtransport import (
    KEEPALIVE_SECONDS,
    PunchClient,
    PunchTransportError,
    run_punch_sync,
)

PEER = ("127.0.0.1", 42101)


class RecordingSocket:
    def __init__(self):
        self.sent = []
        self.port = None
        self.closed = False
        self._lock = threading.Lock()

    def setsockopt(self, *args):
        pass

    def bind(self, address):
        self.port = address[1]

    def getsockname(self):
        return ("127.0.0.1", self.port)

    def settimeout(self, timeout):
        pass

    def sendto(self, data, sockaddr):
        with self._lock:
            self.sent.append((bytes(data), sockaddr))
        return len(data)

    def recvfrom(self, size):
        raise socket.timeout

    def close(self):
        self.closed = True


def make_client():
    sock = RecordingSocket()
    sock.bind(("127.0.0.1", 42102))
    return PunchClient(sock, PEER, token="agreed-token-1"), sock


def wait_for(predicate, seconds=2.0):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


def test_idle_client_probes_and_stop_ends_it():
    client, sock = make_client()
    client.start_keepalive(0.05)
    try:
        assert wait_for(lambda: client.keepalives_sent >= 2)
    finally:
        client.stop_keepalive()
    sent = len(sock.sent)
    assert sent == client.keepalives_sent
    for data, target in sock.sent:
        assert target == PEER
        assert len(data) == PROBE_BYTES
        # The agreed token's probe shape, never the token itself.
        assert data[:-4] == build_probe("agreed-token-1", 0)[:-4]
    time.sleep(0.15)
    assert len(sock.sent) == sent  # nothing after the window


def test_recent_traffic_postpones_the_probe():
    client, sock = make_client()
    client.start_keepalive(0.25)
    try:
        time.sleep(0.15)
        client.punch_once()  # traffic: idle clock restarts
        time.sleep(0.15)
        assert client.keepalives_sent == 0
        assert wait_for(lambda: client.keepalives_sent >= 1)
    finally:
        client.stop_keepalive()


def test_start_twice_is_one_thread_and_restart_works():
    client, _sock = make_client()
    client.start_keepalive(0.05)
    first = client._keepalive_thread
    client.start_keepalive(0.05)
    assert client._keepalive_thread is first
    client.stop_keepalive()
    client.stop_keepalive()  # repeating the stop is safe
    assert not first.is_alive()
    client.start_keepalive(0.05)
    try:
        assert wait_for(lambda: client.keepalives_sent >= 1)
    finally:
        client.stop_keepalive()


@pytest.mark.parametrize(
    "interval", [0, -1, 61, True, "15", float("nan"), float("inf")])
def test_invalid_interval_refused(interval):
    client, sock = make_client()
    with pytest.raises(PunchTransportError):
        client.start_keepalive(interval)
    assert sock.sent == []
    assert client._keepalive_thread is None


def test_default_interval_is_under_short_nat_timeouts():
    assert 0 < KEEPALIVE_SECONDS <= 20


def test_punch_sync_keeps_mapping_warm_between_gets(monkeypatch):
    # A sync whose local work between GETs outlasts the keepalive
    # interval still emits probes, and none after it returns.
    node = Node("reader")
    sockets = []

    def factory(family):
        sock = RecordingSocket()
        sockets.append(sock)
        return sock

    def slow_sync(url, timeout=None, source_label=None):
        time.sleep(0.4)
        return {"peers_failed": 0}

    monkeypatch.setattr(node, "sync_from_url", slow_sync)
    report = run_punch_sync(
        node, "127.0.0.1:42101", local_port=42102,
        token="agreed-token-1", seconds=10.0,
        sock_factory=factory, keepalive_seconds=0.05)
    assert report == {"peers_failed": 0}
    sock = sockets[0]
    probes = [data for data, _target in sock.sent
              if len(data) == PROBE_BYTES]
    # The opening punch plus keepalives during the slow ingest.
    assert len(probes) >= 3
    assert sock.closed
    sent = len(sock.sent)
    time.sleep(0.15)
    assert len(sock.sent) == sent
