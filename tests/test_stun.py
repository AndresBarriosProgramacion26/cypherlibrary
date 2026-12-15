"""STUN reflexive address: explicit, bounded, hostile-reply-aware."""

from __future__ import annotations

import socket
import struct
import threading
import time

import pytest

from cypherlibrary.cli import main
from cypherlibrary.stun import (
    MAGIC_COOKIE,
    StunError,
    build_binding_request,
    discover_reflexive_address,
    parse_binding_response,
    parse_server_spec,
)

TXN = bytes(range(12))


def attr(attr_type, value):
    padding = b"\x00" * (-len(value) % 4)
    return struct.pack(">HH", attr_type, len(value)) + value + padding


def xor_mapped(ip, port, txn=TXN):
    raw_ip = socket.inet_pton(
        socket.AF_INET6 if ":" in ip else socket.AF_INET, ip)
    if ":" in ip:
        mask = struct.pack(">I", MAGIC_COOKIE) + txn
        family = 0x02
    else:
        mask = struct.pack(">I", MAGIC_COOKIE)
        family = 0x01
    xored = bytes(byte ^ key for byte, key in zip(raw_ip, mask))
    return attr(0x0020, struct.pack(
        ">BBH", 0, family, port ^ (MAGIC_COOKIE >> 16)) + xored)


def mapped(ip, port):
    family = 0x02 if ":" in ip else 0x01
    raw_ip = socket.inet_pton(
        socket.AF_INET6 if ":" in ip else socket.AF_INET, ip)
    return attr(0x0001, struct.pack(">BBH", 0, family, port) + raw_ip)


def response(txn=TXN, attrs=b"", message_type=0x0101):
    return struct.pack(">HHI", message_type, len(attrs),
                       MAGIC_COOKIE) + txn + attrs


class FakeStunServer:
    """A scripted UDP server on loopback.

    ``handler(request, count)`` returns a list of datagrams to send
    back for that request (empty/None: silence). ``requests``
    records every datagram received.
    """

    def __init__(self, handler, family=socket.AF_INET):
        self.handler = handler
        self.requests = []
        self.sock = socket.socket(family, socket.SOCK_DGRAM)
        self.sock.bind(("::1" if family == socket.AF_INET6
                        else "127.0.0.1", 0))
        self.sock.settimeout(0.05)
        self.port = self.sock.getsockname()[1]
        self._connected = False
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._serve,
                                        daemon=True)

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._thread.join(timeout=2)
        self.sock.close()

    @property
    def spec(self):
        host = self.sock.getsockname()[0]
        return f"[{host}]:{self.port}" if ":" in host \
            else f"{host}:{self.port}"

    def _serve(self):
        while not self._stop.is_set():
            try:
                data, address = self.sock.recvfrom(2048)
            except (TimeoutError, socket.timeout):
                continue
            except OSError:
                return
            self.requests.append(data)
            replies = self.handler(data, len(self.requests)) or []
            # This sandbox refuses sendto (EPERM) but allows a
            # connected UDP socket, so replies go through connect
            # + send; the client under test is the only peer.
            if replies and not self._connected:
                self.sock.connect(address)
                self._connected = True
            for reply in replies:
                if isinstance(reply, tuple):
                    payload, source_sock = reply
                    source_sock.connect(address)
                    source_sock.send(payload)
                else:
                    self.sock.send(reply)


def txn_of(request):
    return request[8:20]


# --- server spec parsing -------------------------------------------


@pytest.mark.parametrize("spec,expected", [
    ("stun.example.org:3478", ("stun.example.org", 3478)),
    ("192.0.2.1:3478", ("192.0.2.1", 3478)),
    ("[2001:db8::1]:3478", ("2001:db8::1", 3478)),
    ("localhost:3478", ("localhost", 3478)),
])
def test_parse_server_spec_valid(spec, expected):
    assert parse_server_spec(spec) == expected


@pytest.mark.parametrize("spec", [
    "", "stun.example.org", "stun.example.org:", ":3478",
    "stun.example.org:0", "stun.example.org:65536",
    "stun.example.org:abc", "stun://stun.example.org:3478",
    "user@stun.example.org:3478", "stun.example.org:3478/path",
    "stun.example.org:3478?x=1", "2001:db8::1:3478",
    "[2001:db8::1]", "[192.0.2.1]:3478", "[not-an-ip]:3478",
    "stun example.org:3478", "stun_example.org:3478",
    "fe80::1%eth0:3478", "[fe80::1%25eth0]:3478",
])
def test_parse_server_spec_refused(spec):
    with pytest.raises(StunError):
        parse_server_spec(spec)


def test_invalid_spec_refused_before_dialing():
    def exploding_factory(family):
        raise AssertionError("dialed despite an invalid spec")

    def exploding_resolver(host, port, socktype):
        raise AssertionError("resolved despite an invalid spec")

    with pytest.raises(StunError):
        discover_reflexive_address(
            "stun://example.org:3478",
            sock_factory=exploding_factory,
            resolver=exploding_resolver)


def test_resolution_failure_is_named_and_dials_nothing():
    def failing_resolver(host, port, socktype):
        raise socket.gaierror("Name or service not known")

    def exploding_factory(family):
        raise AssertionError("dialed despite resolution failure")

    with pytest.raises(StunError, match="cannot resolve"):
        discover_reflexive_address(
            "no-such-host.invalid:3478",
            sock_factory=exploding_factory, resolver=failing_resolver)


# --- response parsing ----------------------------------------------


def test_parse_ipv4_xor_mapped():
    data = response(attrs=xor_mapped("100.64.1.2", 54321))
    assert parse_binding_response(data, TXN) == (
        "100.64.1.2", 54321, "XOR-MAPPED-ADDRESS")


def test_parse_ipv6_xor_mapped():
    data = response(attrs=xor_mapped("2001:db8::5", 12345))
    assert parse_binding_response(data, TXN) == (
        "2001:db8::5", 12345, "XOR-MAPPED-ADDRESS")


def test_xor_preferred_and_mapped_is_fallback():
    both = response(attrs=mapped("192.0.2.9", 1111)
                    + xor_mapped("192.0.2.10", 2222))
    assert parse_binding_response(both, TXN) == (
        "192.0.2.10", 2222, "XOR-MAPPED-ADDRESS")
    only_mapped = response(attrs=mapped("192.0.2.9", 1111))
    assert parse_binding_response(only_mapped, TXN) == (
        "192.0.2.9", 1111, "MAPPED-ADDRESS")


def test_unknown_attributes_ignored():
    data = response(attrs=attr(0x8022, b"some-server")
                    + xor_mapped("192.0.2.10", 2222))
    assert parse_binding_response(data, TXN)[0] == "192.0.2.10"


@pytest.mark.parametrize("data", [
    b"",                                   # empty
    b"\x01\x01\x00\x00",                   # truncated header
    response(txn=b"\xff" * 12,
             attrs=xor_mapped("192.0.2.1", 1)),  # wrong transaction
    # bad magic cookie
    struct.pack(">HHI", 0x0101, 0, 0xDEADBEEF) + TXN,
    # top bits set
    struct.pack(">HHI", 0xC101, 0, MAGIC_COOKIE) + TXN,
    # declared length longer than the datagram
    struct.pack(">HHI", 0x0101, 12, MAGIC_COOKIE) + TXN,
    # trailing junk beyond the declared length
    response(attrs=xor_mapped("192.0.2.1", 1)) + b"junk",
    # attribute overruns the message
    response(attrs=struct.pack(">HH", 0x0020, 100) + b"\x00" * 4),
    # duplicate XOR-MAPPED-ADDRESS
    response(attrs=xor_mapped("192.0.2.1", 1)
             + xor_mapped("192.0.2.2", 2)),
    # success with no address at all
    response(attrs=attr(0x8022, b"some-server")),
    # claimed port 0 / unspecified address
    response(attrs=xor_mapped("192.0.2.1", 0)),
    response(attrs=xor_mapped("0.0.0.0", 1234)),
    # unexpected message type (a request, echoed back)
    response(attrs=xor_mapped("192.0.2.1", 1), message_type=0x0001),
])
def test_parse_refuses_malformed(data):
    with pytest.raises(StunError):
        parse_binding_response(data, TXN)


def test_parse_oversized_refused():
    data = response(attrs=attr(0x8022, b"x" * 3000)
                    + xor_mapped("192.0.2.1", 1))
    with pytest.raises(StunError, match="oversized"):
        parse_binding_response(data, TXN)


def test_error_response_reports_sanitized_code():
    error = attr(0x0009, struct.pack(">HBB", 0, 4, 0)
                 + b"Bad\x1b[31m Request\x00here")
    data = response(attrs=error, message_type=0x0111)
    with pytest.raises(StunError) as caught:
        parse_binding_response(data, TXN)
    message = str(caught.value)
    assert "400" in message
    assert "\x1b" not in message and "\x00" not in message


def test_binding_request_shape():
    request = build_binding_request(TXN)
    assert len(request) == 20
    assert struct.unpack(">HHI", request[:8]) == (
        0x0001, 0, MAGIC_COOKIE)
    assert request[8:] == TXN


# --- end to end over loopback UDP -----------------------------------


def test_discover_ipv4_cgnat_reflexive_with_warnings():
    def handler(request, count):
        return [response(txn=txn_of(request),
                         attrs=xor_mapped("100.64.1.2", 54321,
                                          txn=txn_of(request)))]

    with FakeStunServer(handler) as server:
        result = discover_reflexive_address(server.spec, timeout=2)
    assert result.address == "100.64.1.2:54321"
    assert result.source_attribute == "XOR-MAPPED-ADDRESS"
    assert result.assessment.kind == "shared"
    assert any("carrier-grade" in warning
               for warning in result.assessment.warnings)
    # The server asked was loopback: that limitation is stated.
    assert any("local" in warning for warning in result.warnings)
    assert len(server.requests) == 1
    request = server.requests[0]
    assert struct.unpack(">HHI", request[:8]) == (
        0x0001, 0, MAGIC_COOKIE)
    assert len(request) == 20  # no attributes volunteered


def test_discover_ipv6_reflexive():
    def handler(request, count):
        return [response(txn=txn_of(request),
                         attrs=xor_mapped("2001:db8::5", 12345,
                                          txn=txn_of(request)))]

    with FakeStunServer(handler, family=socket.AF_INET6) as server:
        result = discover_reflexive_address(server.spec, timeout=2)
    assert result.address == "[2001:db8::5]:12345"
    assert result.ip == "2001:db8::5" and result.port == 12345


def test_wrong_transaction_ignored_then_real_reply_wins():
    def handler(request, count):
        txn = txn_of(request)
        return [
            response(txn=b"\xff" * 12,
                     attrs=xor_mapped("192.0.2.66", 6666,
                                      txn=b"\xff" * 12)),
            response(txn=txn,
                     attrs=xor_mapped("192.0.2.10", 2222, txn=txn)),
        ]

    with FakeStunServer(handler) as server:
        result = discover_reflexive_address(server.spec, timeout=2)
    assert result.address == "192.0.2.10:2222"


def test_only_wrong_transaction_times_out_and_retransmits():
    def handler(request, count):
        return [response(txn=b"\xff" * 12,
                         attrs=xor_mapped("192.0.2.66", 6666,
                                          txn=b"\xff" * 12))]

    with FakeStunServer(handler) as server:
        with pytest.raises(StunError, match="different transaction"):
            discover_reflexive_address(server.spec, timeout=1.2)
    assert len(server.requests) >= 2  # retransmitted, not one shot


def test_malformed_reply_ignored_then_real_reply_wins():
    def handler(request, count):
        txn = txn_of(request)
        return [b"\x01\x01garbage",
                response(txn=txn,
                         attrs=xor_mapped("192.0.2.10", 2222,
                                          txn=txn))]

    with FakeStunServer(handler) as server:
        result = discover_reflexive_address(server.spec, timeout=2)
    assert result.address == "192.0.2.10:2222"


def test_reply_from_unasked_source_ignored():
    other = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    other.bind(("127.0.0.1", 0))
    try:
        def handler(request, count):
            txn = txn_of(request)
            forged = response(
                txn=txn, attrs=xor_mapped("192.0.2.66", 6666,
                                          txn=txn))
            real = response(
                txn=txn, attrs=xor_mapped("192.0.2.10", 2222,
                                          txn=txn))
            return [(forged, other), real]

        with FakeStunServer(handler) as server:
            result = discover_reflexive_address(server.spec,
                                                timeout=2)
        assert result.address == "192.0.2.10:2222"
    finally:
        other.close()


def test_source_check_holds_without_kernel_filtering():
    # End to end the connected socket's kernel filtering drops the
    # forged-source reply first; this scripted socket proves the
    # module's own source check refuses it too.
    scripted = []

    class ScriptedSock:
        def connect(self, sockaddr):
            self.sockaddr = sockaddr

        def settimeout(self, seconds):
            pass

        def send(self, data):
            txn = txn_of(data)
            forged = response(
                txn=txn, attrs=xor_mapped("192.0.2.66", 6666,
                                          txn=txn))
            real = response(
                txn=txn, attrs=xor_mapped("192.0.2.10", 2222,
                                          txn=txn))
            scripted.extend([(forged, ("192.0.2.99", 3478)),
                             (real, ("192.0.2.1", 3478))])

        def recvfrom(self, size):
            if not scripted:
                raise TimeoutError
            return scripted.pop(0)

        def close(self):
            pass

    def resolver(host, port, socktype):
        return [(socket.AF_INET, socket.SOCK_DGRAM, 0, "",
                 ("192.0.2.1", 3478))]

    result = discover_reflexive_address(
        "stun.example.org:3478", timeout=2,
        sock_factory=lambda family: ScriptedSock(),
        resolver=resolver)
    assert result.address == "192.0.2.10:2222"
    assert result.server_address == "192.0.2.1:3478"
    assert result.warnings == ()  # public server: no LAN warning


def test_error_response_is_definitive():
    def handler(request, count):
        error = attr(0x0009, struct.pack(">HBB", 0, 4, 20)
                     + b"Unknown Attribute")
        return [response(txn=txn_of(request), attrs=error,
                         message_type=0x0111)]

    with FakeStunServer(handler) as server:
        with pytest.raises(StunError, match="420"):
            discover_reflexive_address(server.spec, timeout=2)
    assert len(server.requests) == 1  # no retransmit after an error


def test_silent_server_times_out_bounded():
    with FakeStunServer(lambda request, count: []) as server:
        started = time.monotonic()
        with pytest.raises(StunError, match="no reply"):
            discover_reflexive_address(server.spec, timeout=1.2)
        elapsed = time.monotonic() - started
    assert elapsed < 3
    assert len(server.requests) >= 2


def test_cli_reflexive_address(tmp_path, capsys):
    def handler(request, count):
        txn = txn_of(request)
        return [response(txn=txn,
                         attrs=xor_mapped("100.64.1.2", 54321,
                                          txn=txn))]

    with FakeStunServer(handler) as server:
        assert main(["--data", str(tmp_path), "reflexive-address",
                     server.spec, "--timeout", "2"]) == 0
    out = capsys.readouterr().out
    assert "100.64.1.2:54321" in out
    assert "shared" in out
    assert "do not announce it" in out


def test_cli_reflexive_address_invalid_spec(tmp_path, capsys):
    assert main(["--data", str(tmp_path), "reflexive-address",
                 "stun://example.org:3478"]) == 1
    assert "not learned" in capsys.readouterr().err
