"""NAT-PMP port mapping: explicit, leased, hostile-gateway-aware."""

from __future__ import annotations

import socket
import struct

import pytest

from cypherlibrary.cli import main
from cypherlibrary.portmap import (
    PortMapError,
    default_gateway,
    map_port_natpmp,
    unmap_port_natpmp,
)

GATEWAY = "192.168.1.1"


def external_reply(ip="91.198.174.2", result=0):
    return struct.pack(">BBHI", 0, 128, result, 12345) \
        + socket.inet_aton(ip)


def mapping_reply(internal=8788, mapped=8788, lifetime=3600, result=0):
    return struct.pack(">BBHIHHI", 0, 130, result, 12345,
                       internal, mapped, lifetime)


class FakeNatPmp:
    """A scripted gateway: each exchange pops the next script.

    A script entry is a list of (data, source) replies for one
    request, or "timeout" to answer nothing. ``sent`` records every
    request datagram across all sockets the code opens.
    """

    def __init__(self, scripts):
        self.scripts = list(scripts)
        self.sent = []

    def factory(self):
        outer = self

        class Sock:
            def __init__(self):
                self.replies = []

            def settimeout(self, _seconds):
                pass

            def sendto(self, data, address):
                outer.sent.append((data, address))
                script = outer.scripts.pop(0) if outer.scripts else []
                self.replies = [] if script == "timeout" else list(script)

            def recvfrom(self, _size):
                if not self.replies:
                    raise TimeoutError("no reply scripted")
                return self.replies.pop(0)

            def close(self):
                pass

        return Sock()


def from_gateway(data, port=5351, ip=GATEWAY):
    return (data, (ip, port))


def test_map_happy_path_reports_granted_mapping():
    fake = FakeNatPmp([
        [from_gateway(external_reply())],
        [from_gateway(mapping_reply())],
    ])
    mapping = map_port_natpmp(
        gateway=GATEWAY, internal_host="192.168.1.50",
        sock_factory=fake.factory)
    assert mapping.protocol == "nat-pmp"
    assert mapping.announce_address == "http://91.198.174.2:8788"
    assert mapping.lease_seconds == 3600
    assert mapping.warnings == () and mapping.notes == ()
    # Exact wire format: external-address request, then TCP mapping.
    assert fake.sent[0] == (b"\x00\x00", (GATEWAY, 5351))
    assert fake.sent[1][0] == struct.pack(
        ">BBHHHI", 0, 2, 0, 8788, 8788, 3600)


def test_granted_port_and_shorter_lease_are_reported_not_hidden():
    fake = FakeNatPmp([
        [from_gateway(external_reply())],
        [from_gateway(mapping_reply(mapped=40000, lifetime=1800))],
    ])
    mapping = map_port_natpmp(
        gateway=GATEWAY, internal_host="192.168.1.50",
        sock_factory=fake.factory)
    assert mapping.external_port == 40000
    assert mapping.lease_seconds == 1800
    assert any("40000" in note for note in mapping.notes)
    assert any("1800" in note for note in mapping.notes)


def test_cgnat_external_address_warns_instead_of_claiming_success():
    fake = FakeNatPmp([
        [from_gateway(external_reply("100.64.3.9"))],
        [from_gateway(mapping_reply())],
    ])
    mapping = map_port_natpmp(
        gateway=GATEWAY, internal_host="192.168.1.50",
        sock_factory=fake.factory)
    assert mapping.warnings  # shared space: not internet-reachable


def test_junk_replies_are_ignored_and_request_retransmitted():
    fake = FakeNatPmp([
        # Wrong source, wrong port, wrong length, then silence:
        # none of it is believed, so the request is sent again.
        [from_gateway(external_reply("198.51.100.1"), ip="192.168.1.99"),
         from_gateway(external_reply("198.51.100.2"), port=9999),
         from_gateway(b"\x00\x80\x00")],
        [from_gateway(external_reply())],
        # A mapping reply echoing another internal port is not ours.
        [from_gateway(mapping_reply(internal=9999))],
        [from_gateway(mapping_reply())],
    ])
    mapping = map_port_natpmp(
        gateway=GATEWAY, internal_host="192.168.1.50", timeout=5.0,
        sock_factory=fake.factory)
    assert mapping.external_ip == "91.198.174.2"
    assert len(fake.sent) == 4


def test_gateway_refusal_is_reported_with_its_result_code():
    fake = FakeNatPmp([[from_gateway(external_reply(result=2))]])
    with pytest.raises(PortMapError, match="not authorized"):
        map_port_natpmp(gateway=GATEWAY, internal_host="192.168.1.50",
                        sock_factory=fake.factory)
    assert len(fake.sent) == 1  # a refusal is definitive, no retry


def test_silent_gateway_opens_nothing_and_says_so():
    fake = FakeNatPmp(["timeout"] * 20)
    with pytest.raises(PortMapError, match="no NAT-PMP answer"):
        map_port_natpmp(gateway=GATEWAY, internal_host="192.168.1.50",
                        timeout=0.3, sock_factory=fake.factory)
    # Only external-address requests were sent; no mapping asked for.
    assert all(data == b"\x00\x00" for data, _addr in fake.sent)


def test_overlong_lease_is_deleted_again_and_refused():
    fake = FakeNatPmp([
        [from_gateway(external_reply())],
        [from_gateway(mapping_reply(lifetime=7 * 24 * 3600))],
        [from_gateway(mapping_reply(lifetime=0))],  # the delete
    ])
    with pytest.raises(PortMapError, match="longer than"):
        map_port_natpmp(gateway=GATEWAY, internal_host="192.168.1.50",
                        sock_factory=fake.factory)
    assert fake.sent[-1][0] == struct.pack(">BBHHHI", 0, 2, 0, 8788, 0, 0)


def test_privileged_granted_port_is_deleted_again_and_refused():
    fake = FakeNatPmp([
        [from_gateway(external_reply())],
        [from_gateway(mapping_reply(mapped=80))],
        [from_gateway(mapping_reply(mapped=80, lifetime=0))],
    ])
    with pytest.raises(PortMapError, match="privileged"):
        map_port_natpmp(gateway=GATEWAY, internal_host="192.168.1.50",
                        sock_factory=fake.factory)


@pytest.mark.parametrize("gateway", [
    "203.0.113.1", "router.local", "999.1.1.1", "::1", ""])
def test_gateway_must_be_a_literal_local_address(gateway):
    with pytest.raises(PortMapError, match="NAT-PMP gateway"):
        map_port_natpmp(gateway=gateway, internal_host="192.168.1.50",
                        sock_factory=FakeNatPmp([]).factory)


def test_privileged_or_permanent_requests_refused_before_sending():
    fake = FakeNatPmp([])
    with pytest.raises(PortMapError, match="privileged"):
        map_port_natpmp(internal_port=80, gateway=GATEWAY,
                        internal_host="192.168.1.50",
                        sock_factory=fake.factory)
    with pytest.raises(PortMapError, match="permanent"):
        map_port_natpmp(lease_seconds=0, gateway=GATEWAY,
                        internal_host="192.168.1.50",
                        sock_factory=fake.factory)
    assert fake.sent == []


def test_unmap_deletes_by_internal_port():
    fake = FakeNatPmp([[from_gateway(mapping_reply(lifetime=0))]])
    gateway, removed = unmap_port_natpmp(
        gateway=GATEWAY, sock_factory=fake.factory)
    assert (gateway, removed) == (GATEWAY, 8788)
    assert fake.sent[0][0] == struct.pack(">BBHHHI", 0, 2, 0, 8788, 0, 0)


def test_unmap_without_confirmation_is_an_error():
    fake = FakeNatPmp([[from_gateway(mapping_reply(lifetime=3600))]])
    with pytest.raises(PortMapError, match="did not confirm"):
        unmap_port_natpmp(gateway=GATEWAY, sock_factory=fake.factory)


ROUTE = """Iface\tDestination\tGateway\tFlags\tRefCnt\tUse\tMetric\tMask
eth0\t00000000\t0101A8C0\t0003\t0\t0\t600\t00000000
eth0\t0000FEA9\t00000000\t0001\t0\t0\t1000\t0000FFFF
wlan0\t00000000\t0201A8C0\t0003\t0\t0\t100\t00000000
"""


def test_default_gateway_picks_lowest_metric_default_route():
    # 0101A8C0 little-endian is 192.168.1.1, 0201A8C0 is 192.168.1.2.
    assert default_gateway(route_text=ROUTE) == "192.168.1.2"


def test_default_gateway_absent_tells_operator_to_name_it():
    with pytest.raises(PortMapError, match="--gateway"):
        default_gateway(route_text="Iface\tDestination\n")
    with pytest.raises(PortMapError, match="--gateway"):
        default_gateway(route_path="/nonexistent/route")


def test_cli_rejects_mixed_protocol_options(tmp_path, capsys):
    data = str(tmp_path / "shelf")
    assert main(["--data", data, "map-port", "--protocol", "nat-pmp",
                 "--description-url", "http://192.168.1.1/desc"]) == 1
    assert "UPnP only" in capsys.readouterr().err
    assert main(["--data", data, "unmap-port",
                 "--gateway", "192.168.1.1"]) == 1
    assert "NAT-PMP only" in capsys.readouterr().err
