"""UDP hole-punch probe: explicit, bounded, exact-peer only.

The sandbox refuses unconnected UDP sendto (EPERM), so network
tests drive a scripted fake socket through the sock_factory seam,
as the NAT-PMP/SSDP tests do; the CLI tests monkeypatch the
runner. Timing uses short real windows.
"""

from __future__ import annotations

import socket
import time

import pytest

from cypherlibrary import cli
from cypherlibrary.holepunch import (
    MAGIC,
    PROBE_BYTES,
    PunchError,
    PunchResult,
    build_probe,
    parse_peer_spec,
    run_punch_probe,
    validate_token,
)

PEER = ("203.0.113.9", 40000)
TOKEN = "agreed-token-1"


class FakeSocket:
    """Scripted UDP socket: queued inbound, recorded outbound."""

    def __init__(self, inbound=(), send_error=None, bind_error=None):
        self.inbound = list(inbound)  # (data, (ip, port)) or None=timeout
        self.send_error = send_error
        self.bind_error = bind_error
        self.sent = []  # (data, sockaddr)
        self.bound = None
        self.closed = False
        self._local_port = 41000

    def bind(self, address):
        if self.bind_error is not None:
            raise self.bind_error
        self.bound = address
        if address[1]:
            self._local_port = address[1]

    def getsockname(self):
        return (self.bound[0], self._local_port)

    def settimeout(self, timeout):
        self.timeout = timeout

    def sendto(self, data, sockaddr):
        if self.send_error is not None:
            raise self.send_error
        self.sent.append((data, sockaddr))
        return len(data)

    def recvfrom(self, size):
        time.sleep(0.002)
        if self.inbound:
            item = self.inbound.pop(0)
            if item is not None:
                return item
        raise socket.timeout

    def close(self):
        self.closed = True


def probe(peer_spec="203.0.113.9:40000", inbound=(), **kwargs):
    fake = FakeSocket(inbound=inbound, **{
        key: kwargs.pop(key) for key in
        ("send_error", "bind_error") if key in kwargs})
    kwargs.setdefault("seconds", 0.35)
    kwargs.setdefault("interval", 0.1)
    result = run_punch_probe(
        peer_spec, sock_factory=lambda family: fake, **kwargs)
    return result, fake


# -- spec / token validation -------------------------------------------

@pytest.mark.parametrize("spec,expected", [
    ("203.0.113.9:40000", ("203.0.113.9", 40000)),
    ("peer.example.org:3478", ("peer.example.org", 3478)),
    ("[2001:db8::1]:40000", ("2001:db8::1", 40000)),
])
def test_parse_peer_spec_valid(spec, expected):
    assert parse_peer_spec(spec) == expected


@pytest.mark.parametrize("spec", [
    "", "203.0.113.9", "203.0.113.9:0", "203.0.113.9:65536",
    "203.0.113.9:abc", "udp://203.0.113.9:40000",
    "user@203.0.113.9:40000", "203.0.113.9:40000/path",
    "2001:db8::1:40000", "[203.0.113.9]:40000", "host name:40000",
    "fe80::1%eth0:40000", ":40000",
])
def test_parse_peer_spec_refused(spec):
    with pytest.raises(PunchError):
        parse_peer_spec(spec)


@pytest.mark.parametrize("token", ["short", "has space in it",
                                   "x" * 65, "token!", ""])
def test_token_refused_without_echo(token):
    with pytest.raises(PunchError) as caught:
        validate_token(token)
    if token:
        assert token not in str(caught.value)


def test_token_valid_and_none():
    assert validate_token(TOKEN) == TOKEN
    assert validate_token(None) is None


def test_probe_shape_and_token_not_on_wire():
    data = build_probe(TOKEN, 7)
    assert len(data) == PROBE_BYTES
    assert data.startswith(MAGIC)
    assert TOKEN.encode() not in data
    assert build_probe(None, 7) != data
    assert build_probe(TOKEN, 7) != build_probe(TOKEN, 8)


# -- bounds -------------------------------------------------------------

@pytest.mark.parametrize("kwargs", [
    {"seconds": 0}, {"seconds": -1}, {"seconds": 121},
    {"interval": 0.01}, {"interval": 11},
    {"local_port": 80}, {"local_port": 65536}, {"local_port": -1},
    {"token": "short"},
])
def test_bounds_refused_before_dialing(kwargs):
    def factory(family):  # pragma: no cover - must not be called
        raise AssertionError("socket created for invalid bounds")

    with pytest.raises(PunchError):
        run_punch_probe("203.0.113.9:40000",
                        sock_factory=factory, **kwargs)


@pytest.mark.parametrize("spec", ["224.0.0.1:40000",
                                  "0.0.0.0:40000",
                                  "255.255.255.255:40000"])
def test_multicast_unspecified_broadcast_refused(spec):
    with pytest.raises(PunchError, match="no single peer"):
        probe(spec)


def test_unresolvable_peer_named():
    def resolver(host, port, socktype):
        raise socket.gaierror("nope")

    with pytest.raises(PunchError, match="cannot resolve"):
        run_punch_probe("peer.example.org:40000", resolver=resolver)


def test_bind_failure_named():
    with pytest.raises(PunchError, match="cannot bind"):
        probe(bind_error=OSError("address in use"),
              local_port=41000)


# -- window behaviour ---------------------------------------------------

def test_success_counts_valid_and_keeps_sending_grace():
    inbound = [None, (build_probe(TOKEN, 0), PEER)]
    result, fake = probe(inbound=inbound, token=TOKEN,
                         seconds=2.0, interval=0.1)
    assert result.path_open
    assert result.received == 1
    assert result.first_received_after is not None
    assert result.peer_address == "203.0.113.9:40000"
    # Grace: probes kept going after the first valid arrival, but
    # the window ended well before the full 2 seconds.
    assert result.sent >= 2
    assert result.seconds < 1.5
    assert all(addr == PEER for _data, addr in fake.sent)
    assert all(len(data) == PROBE_BYTES for data, _ in fake.sent)
    assert fake.closed


def test_timeout_is_result_not_error():
    result, fake = probe(seconds=0.35, interval=0.1)
    assert not result.path_open
    assert result.received == 0
    assert result.sent >= 3
    assert result.first_received_after is None


def test_wrong_source_ignored_and_named():
    inbound = [(build_probe(None, 0), ("203.0.113.9", 40001)),
               (build_probe(None, 1), ("198.51.100.7", 40000))]
    result, _fake = probe(inbound=inbound)
    assert not result.path_open
    assert result.ignored_wrong_source == 2
    assert result.first_unexpected_source == "203.0.113.9:40001"


def test_token_mismatch_and_bad_shape_ignored():
    inbound = [(build_probe("other-token-9", 0), PEER),
               (b"hello", PEER),
               (build_probe(TOKEN, 0) + b"junk", PEER),
               (build_probe(TOKEN, 1), PEER)]
    result, _fake = probe(inbound=inbound, token=TOKEN)
    assert result.path_open
    assert result.received == 1
    assert result.ignored_token_mismatch == 1
    assert result.ignored_bad_shape == 2


def test_no_token_any_probe_shape_from_peer_counts():
    result, _fake = probe(inbound=[(build_probe(None, 0), PEER)])
    assert result.path_open
    assert any("no --token" in w for w in result.warnings)


def test_send_errors_counted_not_fatal():
    result, _fake = probe(send_error=OSError("no route"))
    assert not result.path_open
    assert result.sent == 0
    assert result.send_errors >= 3


def test_local_port_bound_and_reported():
    result, fake = probe(local_port=41000)
    assert fake.bound == ("0.0.0.0", 41000)
    assert result.local_port == 41000


def test_private_and_cgnat_peer_warn():
    result, _ = probe("192.168.1.5:40000")
    assert any("local network" in w for w in result.warnings)
    result, _ = probe("100.64.1.2:40000")
    assert any("carrier-grade" in w for w in result.warnings)


def test_hostname_resolved_once_first_address():
    calls = []

    def resolver(host, port, socktype):
        calls.append(host)
        return [(socket.AF_INET, socket.SOCK_DGRAM, 0, "",
                 ("203.0.113.9", port)),
                (socket.AF_INET, socket.SOCK_DGRAM, 0, "",
                 ("203.0.113.10", port))]

    fake = FakeSocket()
    result = run_punch_probe(
        "peer.example.org:40000", seconds=0.25, interval=0.1,
        sock_factory=lambda family: fake, resolver=resolver)
    assert calls == ["peer.example.org"]
    assert result.peer_address == "203.0.113.9:40000"
    assert all(addr == PEER for _data, addr in fake.sent)


# -- CLI wiring -----------------------------------------------------------

def _result(**overrides):
    fields = dict(
        peer="203.0.113.9:40000", peer_address="203.0.113.9:40000",
        local_port=41000, seconds=1.0, sent=3, send_errors=0,
        received=1, ignored_wrong_source=0, ignored_bad_shape=0,
        ignored_token_mismatch=0, first_unexpected_source=None,
        first_received_after=0.4, truncated=False, warnings=())
    fields.update(overrides)
    return PunchResult(**fields)


def test_cli_punch_probe_open(tmp_path, capsys, monkeypatch):
    seen = {}

    def fake_run(peer, **kwargs):
        seen.update(peer=peer, **kwargs)
        return _result()

    monkeypatch.setattr(cli, "run_punch_probe", fake_run)
    assert cli.main(["--data", str(tmp_path), "punch-probe",
                     "203.0.113.9:40000", "--local-port", "41000",
                     "--seconds", "20", "--token", TOKEN]) == 0
    out = capsys.readouterr().out
    assert "UDP path open" in out
    assert "does not make the TCP shelf reachable" in out
    assert TOKEN not in out
    assert seen == {"peer": "203.0.113.9:40000",
                    "local_port": 41000, "seconds": 20.0,
                    "interval": 1.0, "token": TOKEN}


def test_cli_punch_probe_timeout(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(
        cli, "run_punch_probe",
        lambda peer, **kwargs: _result(
            received=0, first_received_after=None,
            first_unexpected_source="203.0.113.9:40001"))
    assert cli.main(["--data", str(tmp_path), "punch-probe",
                     "203.0.113.9:40000"]) == 1
    captured = capsys.readouterr()
    assert "symmetric" in captured.out
    assert "did not open" in captured.err


def test_cli_punch_probe_invalid(tmp_path, capsys):
    assert cli.main(["--data", str(tmp_path), "punch-probe",
                     "udp://203.0.113.9:40000"]) == 1
    assert "not run" in capsys.readouterr().err
