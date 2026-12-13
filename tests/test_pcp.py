"""PCP port mapping: explicit, leased, hostile-gateway-aware."""

from __future__ import annotations

import json
import socket
import stat
import struct

import pytest

from cypherlibrary.cli import main
from cypherlibrary.portmap import (
    PortMapError,
    map_port_pcp,
    unmap_port_pcp,
)

GATEWAY = "192.168.1.1"
HOST = "192.168.1.50"
NONCE = bytes.fromhex("00112233445566778899aabb")
OTHER_NONCE = bytes.fromhex("ffeeddccbbaa998877665544")


def map_reply(internal=8788, assigned=8788, lifetime=3600, result=0,
              nonce=NONCE, epoch=12345, external="91.198.174.2",
              options=b"", protocol=6):
    header = struct.pack(">BBBBII", 2, 0x81, 0, result, lifetime,
                         epoch) + b"\x00" * 12
    fields = nonce + struct.pack(">B3xHH", protocol, internal,
                                 assigned) \
        + b"\x00" * 10 + b"\xff\xff" + socket.inet_aton(external)
    return header + fields + options


class FakePcp:
    """A scripted gateway, mirroring FakeNatPmp in test_natpmp.py.

    A script entry is a list of (data, source) replies for one
    request, or "timeout" to answer nothing. ``sent`` records
    every request datagram; ``timeouts`` records the receive
    timeout the code asked for on each attempt.
    """

    def __init__(self, scripts):
        self.scripts = list(scripts)
        self.sent = []
        self.timeouts = []

    def factory(self):
        outer = self

        class Sock:
            def __init__(self):
                self.replies = []

            def settimeout(self, seconds):
                outer.timeouts.append(seconds)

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


def test_map_happy_path_reports_granted_mapping_and_wire_bytes():
    fake = FakePcp([[from_gateway(map_reply())]])
    mapping = map_port_pcp(gateway=GATEWAY, internal_host=HOST,
                           nonce=NONCE, sock_factory=fake.factory)
    assert mapping.protocol == "pcp"
    assert mapping.announce_address == "http://91.198.174.2:8788"
    assert mapping.lease_seconds == 3600
    assert mapping.mapping_nonce == NONCE.hex()
    assert mapping.epoch_seconds == 12345
    assert mapping.warnings == () and mapping.notes == ()
    # Exact wire format (RFC 6887 MAP): version 2, R=0, opcode 1,
    # lifetime, IPv4-mapped client address, 12-byte nonce,
    # protocol 6 (TCP), internal + suggested external ports,
    # suggested external address all zeros (no preference).
    expected = (
        struct.pack(">BBHI", 2, 1, 0, 3600)
        + b"\x00" * 10 + b"\xff\xff" + socket.inet_aton(HOST)
        + NONCE
        + struct.pack(">B3xHH", 6, 8788, 8788)
        + b"\x00" * 16)
    assert fake.sent == [(expected, (GATEWAY, 5351))]
    assert len(expected) == 60


def test_generated_nonce_is_12_random_bytes_and_returned():
    fake = FakePcp([[from_gateway(map_reply(nonce=b"\x00" * 12))],
                    [from_gateway(map_reply())]])
    # First reply echoes a nonce that is not the generated one, so
    # it is ignored and the request retransmitted; capture the
    # generated nonce from the request and answer it properly.
    sent_nonces = []
    real_factory = fake.factory

    def factory():
        sock = real_factory()
        real_sendto = sock.sendto

        def sendto(data, address):
            sent_nonces.append(data[24:36])
            if len(sent_nonces) == 2:
                fake.scripts[0] = [from_gateway(
                    map_reply(nonce=sent_nonces[0]))]
            real_sendto(data, address)

        sock.sendto = sendto
        return sock

    mapping = map_port_pcp(gateway=GATEWAY, internal_host=HOST,
                           timeout=5.0, initial_timeout=0.01,
                           sock_factory=factory)
    assert len(sent_nonces[0]) == 12
    assert mapping.mapping_nonce == sent_nonces[0].hex()
    assert sent_nonces[0] == sent_nonces[1]  # retransmit is identical


def test_granted_port_and_shorter_lease_are_reported_not_hidden():
    fake = FakePcp([[from_gateway(
        map_reply(assigned=40000, lifetime=1800))]])
    mapping = map_port_pcp(gateway=GATEWAY, internal_host=HOST,
                           nonce=NONCE, sock_factory=fake.factory)
    assert mapping.external_port == 40000
    assert mapping.lease_seconds == 1800
    assert any("40000" in note for note in mapping.notes)
    assert any("1800" in note for note in mapping.notes)


def test_cgnat_external_address_warns_instead_of_claiming_success():
    fake = FakePcp([[from_gateway(map_reply(external="100.64.3.9"))]])
    mapping = map_port_pcp(gateway=GATEWAY, internal_host=HOST,
                           nonce=NONCE, sock_factory=fake.factory)
    assert mapping.warnings  # shared space: not internet-reachable


def test_result_code_error_is_named_and_nothing_claimed_mapped():
    fake = FakePcp([[from_gateway(map_reply(result=2, lifetime=0))]])
    with pytest.raises(PortMapError, match="NOT_AUTHORIZED"):
        map_port_pcp(gateway=GATEWAY, internal_host=HOST,
                     nonce=NONCE, sock_factory=fake.factory)
    assert len(fake.sent) == 1  # a refusal is definitive, no retry


def test_short_error_response_is_still_a_definitive_refusal():
    # Common header only, as a gateway may send for a request it
    # cannot process at all.
    short = struct.pack(">BBBBII", 2, 0x81, 0, 1, 0, 99) + b"\x00" * 12
    fake = FakePcp([[from_gateway(short)]])
    with pytest.raises(PortMapError, match="UNSUPP_VERSION"):
        map_port_pcp(gateway=GATEWAY, internal_host=HOST,
                     nonce=NONCE, sock_factory=fake.factory)


def test_junk_replies_are_ignored_and_request_retransmitted():
    fake = FakePcp([
        # Wrong source, wrong port, truncated, overlong, wrong
        # version, request bit clear, wrong opcode: none believed.
        [from_gateway(map_reply(external="198.51.100.1"),
                      ip="192.168.1.99"),
         from_gateway(map_reply(external="198.51.100.2"), port=9999),
         from_gateway(map_reply()[:40]),
         from_gateway(map_reply() + b"\x00" * 1100),
         from_gateway(b"\x01" + map_reply()[1:]),
         from_gateway(map_reply()[:1] + b"\x01" + map_reply()[2:]),
         from_gateway(map_reply()[:1] + b"\x82" + map_reply()[2:])],
        [from_gateway(map_reply())],
    ])
    mapping = map_port_pcp(gateway=GATEWAY, internal_host=HOST,
                           nonce=NONCE, timeout=5.0,
                           initial_timeout=0.01,
                           sock_factory=fake.factory)
    assert mapping.external_ip == "91.198.174.2"
    assert len(fake.sent) == 2


def test_nonce_and_internal_port_mismatches_are_refused():
    for bad in (map_reply(nonce=OTHER_NONCE),
                map_reply(internal=9999),
                map_reply(protocol=17)):
        fake = FakePcp([[from_gateway(bad)]] + ["timeout"] * 20)
        with pytest.raises(PortMapError, match="no PCP answer"):
            map_port_pcp(gateway=GATEWAY, internal_host=HOST,
                         nonce=NONCE, timeout=0.3,
                         initial_timeout=0.01,
                         sock_factory=fake.factory)


def test_unknown_options_are_skipped_malformed_options_refused():
    # Option code 99, 5 bytes of data padded to 8: skipped whole.
    option = struct.pack(">BBH", 99, 0, 5) + b"hello\x00\x00\x00"
    fake = FakePcp([[from_gateway(map_reply(options=option))]])
    mapping = map_port_pcp(gateway=GATEWAY, internal_host=HOST,
                           nonce=NONCE, sock_factory=fake.factory)
    assert mapping.external_port == 8788
    # An option claiming more bytes than the message holds makes
    # the reply not believable.
    malformed = struct.pack(">BBH", 99, 0, 500) + b"short"
    fake = FakePcp([[from_gateway(map_reply(options=malformed))]]
                   + ["timeout"] * 20)
    with pytest.raises(PortMapError, match="no PCP answer"):
        map_port_pcp(gateway=GATEWAY, internal_host=HOST,
                     nonce=NONCE, timeout=0.3, initial_timeout=0.01,
                     sock_factory=fake.factory)


def test_overlong_lease_is_deleted_again_and_refused():
    fake = FakePcp([
        [from_gateway(map_reply(lifetime=7 * 24 * 3600))],
        [from_gateway(map_reply(lifetime=0))],  # the delete
    ])
    with pytest.raises(PortMapError, match="longer than"):
        map_port_pcp(gateway=GATEWAY, internal_host=HOST,
                     nonce=NONCE, sock_factory=fake.factory)
    delete = fake.sent[-1][0]
    assert struct.unpack_from(">I", delete, 4)[0] == 0  # lifetime 0
    assert delete[24:36] == NONCE  # same nonce names the mapping
    assert struct.unpack_from(">H", delete, 42)[0] == 0  # no suggestion


def test_privileged_granted_port_is_deleted_again_and_refused():
    fake = FakePcp([
        [from_gateway(map_reply(assigned=80))],
        [from_gateway(map_reply(assigned=80, lifetime=0))],
    ])
    with pytest.raises(PortMapError, match="privileged"):
        map_port_pcp(gateway=GATEWAY, internal_host=HOST,
                     nonce=NONCE, sock_factory=fake.factory)
    assert struct.unpack_from(">I", fake.sent[-1][0], 4)[0] == 0


def test_zero_grant_is_not_a_mapping():
    fake = FakePcp([[from_gateway(map_reply(assigned=0, lifetime=0))]])
    with pytest.raises(PortMapError, match="granted no PCP mapping"):
        map_port_pcp(gateway=GATEWAY, internal_host=HOST,
                     nonce=NONCE, sock_factory=fake.factory)


def test_silent_gateway_says_mapping_not_confirmed():
    fake = FakePcp(["timeout"] * 20)
    with pytest.raises(PortMapError, match="no PCP answer"):
        map_port_pcp(gateway=GATEWAY, internal_host=HOST,
                     nonce=NONCE, timeout=0.3, initial_timeout=0.01,
                     sock_factory=fake.factory)


def test_retransmission_doubles_with_bounded_jitter():
    fake = FakePcp(["timeout", "timeout",
                    [from_gateway(map_reply())]])
    mapping = map_port_pcp(gateway=GATEWAY, internal_host=HOST,
                           nonce=NONCE, timeout=60.0,
                           initial_timeout=3.0, rand=lambda: 0.0,
                           sock_factory=fake.factory)
    assert mapping.external_port == 8788
    assert len(fake.sent) == 3
    # RFC 6887 schedule with jitter pinned to zero: 3s, then 6s.
    assert fake.timeouts[0] == pytest.approx(3.0)
    assert fake.timeouts[1] == pytest.approx(6.0)


@pytest.mark.parametrize("gateway", [
    "203.0.113.1", "router.local", "999.1.1.1", "::1", ""])
def test_gateway_must_be_a_literal_local_address(gateway):
    with pytest.raises(PortMapError, match="PCP gateway"):
        map_port_pcp(gateway=gateway, internal_host=HOST,
                     nonce=NONCE, sock_factory=FakePcp([]).factory)


def test_privileged_or_permanent_requests_refused_before_sending():
    fake = FakePcp([])
    with pytest.raises(PortMapError, match="privileged"):
        map_port_pcp(internal_port=80, gateway=GATEWAY,
                     internal_host=HOST, nonce=NONCE,
                     sock_factory=fake.factory)
    with pytest.raises(PortMapError, match="permanent"):
        map_port_pcp(lease_seconds=0, gateway=GATEWAY,
                     internal_host=HOST, nonce=NONCE,
                     sock_factory=fake.factory)
    with pytest.raises(PortMapError, match="nonce"):
        map_port_pcp(gateway=GATEWAY, internal_host=HOST,
                     nonce="not-hex", sock_factory=fake.factory)
    assert fake.sent == []


def test_nonce_persisted_owner_only_and_reused_for_renewal(tmp_path):
    state = tmp_path / "pcp-mapping.json"
    fake = FakePcp([[from_gateway(map_reply())],
                    [from_gateway(map_reply(epoch=20000))]])
    first = map_port_pcp(gateway=GATEWAY, internal_host=HOST,
                         nonce=NONCE, state_path=state,
                         sock_factory=fake.factory)
    recorded = json.loads(state.read_text())
    assert recorded["format"] == "cypherlibrary-pcp-mapping/1"
    assert recorded["mappings"][0]["nonce"] == NONCE.hex()
    assert stat.S_IMODE(state.stat().st_mode) == 0o600
    second = map_port_pcp(gateway=GATEWAY, internal_host=HOST,
                          state_path=state, sock_factory=fake.factory)
    assert second.mapping_nonce == first.mapping_nonce  # renewal
    assert fake.sent[1][0][24:36] == bytes.fromhex(first.mapping_nonce)
    assert len(json.loads(state.read_text())["mappings"]) == 1


def test_epoch_going_backwards_reports_gateway_reboot(tmp_path):
    state = tmp_path / "pcp-mapping.json"
    state.write_text(json.dumps({
        "format": "cypherlibrary-pcp-mapping/1",
        "mappings": [{
            "gateway": GATEWAY, "internal_host": HOST,
            "internal_port": 8788, "external_port": 8788,
            "lease_seconds": 3600, "epoch_seconds": 999999,
            "nonce": NONCE.hex()}]}))
    fake = FakePcp([[from_gateway(map_reply(epoch=10))]])
    mapping = map_port_pcp(gateway=GATEWAY, internal_host=HOST,
                           state_path=state, sock_factory=fake.factory)
    assert any("rebooted" in note for note in mapping.notes)


def test_corrupt_state_file_fails_closed_before_sending(tmp_path):
    state = tmp_path / "pcp-mapping.json"
    state.write_text("{not json")
    fake = FakePcp([])
    with pytest.raises(PortMapError, match="corrupt"):
        map_port_pcp(gateway=GATEWAY, internal_host=HOST,
                     state_path=state, sock_factory=fake.factory)
    assert fake.sent == []
    assert state.read_text() == "{not json"  # never overwritten


def test_unmap_with_recorded_nonce_and_state_cleanup(tmp_path):
    state = tmp_path / "pcp-mapping.json"
    fake = FakePcp([[from_gateway(map_reply())],
                    [from_gateway(map_reply(lifetime=0))]])
    map_port_pcp(gateway=GATEWAY, internal_host=HOST, nonce=NONCE,
                 state_path=state, sock_factory=fake.factory)
    gateway, removed = unmap_port_pcp(
        gateway=GATEWAY, internal_host=HOST, state_path=state,
        sock_factory=fake.factory)
    assert (gateway, removed) == (GATEWAY, 8788)
    delete = fake.sent[-1][0]
    assert struct.unpack_from(">I", delete, 4)[0] == 0
    assert delete[24:36] == NONCE
    assert json.loads(state.read_text())["mappings"] == []


def test_unmap_with_explicit_nonce_and_no_state(tmp_path):
    fake = FakePcp([[from_gateway(map_reply(lifetime=0))]])
    gateway, removed = unmap_port_pcp(
        gateway=GATEWAY, internal_host=HOST, nonce=NONCE.hex(),
        state_path=tmp_path / "absent.json",
        sock_factory=fake.factory)
    assert (gateway, removed) == (GATEWAY, 8788)


def test_unmap_wrong_nonce_fails_honestly(tmp_path):
    state = tmp_path / "pcp-mapping.json"
    fake = FakePcp([[from_gateway(map_reply())]])
    map_port_pcp(gateway=GATEWAY, internal_host=HOST, nonce=NONCE,
                 state_path=state, sock_factory=fake.factory)
    # Wrong nonce vs the recorded one: refused locally, unsent.
    with pytest.raises(PortMapError, match="does not match"):
        unmap_port_pcp(gateway=GATEWAY, internal_host=HOST,
                       nonce=OTHER_NONCE.hex(), state_path=state,
                       sock_factory=fake.factory)
    assert len(fake.sent) == 1
    # No nonce and no record: nothing can be named to delete.
    with pytest.raises(PortMapError, match="--nonce"):
        unmap_port_pcp(gateway=GATEWAY, internal_host=HOST,
                       state_path=tmp_path / "absent.json",
                       sock_factory=fake.factory)
    assert len(fake.sent) == 1
    # Gateway refuses the delete (unknown/wrong nonce there):
    # reported with its result code, never as a removal.
    fake2 = FakePcp([[from_gateway(
        map_reply(result=2, lifetime=0, nonce=OTHER_NONCE))]])
    with pytest.raises(PortMapError, match="NOT_AUTHORIZED"):
        unmap_port_pcp(gateway=GATEWAY, internal_host=HOST,
                       nonce=OTHER_NONCE, sock_factory=fake2.factory)
    # Gateway names no mapping in its delete reply: not confirmed.
    fake3 = FakePcp([[from_gateway(
        map_reply(assigned=0, lifetime=0))]])
    with pytest.raises(PortMapError, match="no removal is confirmed"):
        unmap_port_pcp(gateway=GATEWAY, internal_host=HOST,
                       nonce=NONCE, sock_factory=fake3.factory)


def test_unmap_without_confirmation_is_an_error():
    fake = FakePcp([[from_gateway(map_reply(lifetime=3600))]])
    with pytest.raises(PortMapError, match="did not confirm"):
        unmap_port_pcp(gateway=GATEWAY, internal_host=HOST,
                       nonce=NONCE, sock_factory=fake.factory)


def test_cli_rejects_mixed_protocol_options(tmp_path, capsys):
    data = str(tmp_path / "shelf")
    assert main(["--data", data, "map-port", "--protocol", "pcp",
                 "--description-url", "http://192.168.1.1/desc"]) == 1
    assert "UPnP only" in capsys.readouterr().err
    assert main(["--data", data, "unmap-port", "--protocol", "pcp",
                 "--description-url", "http://192.168.1.1/desc"]) == 1
    assert "UPnP only" in capsys.readouterr().err
    assert main(["--data", data, "map-port",
                 "--nonce", NONCE.hex()]) == 1
    assert "PCP only" in capsys.readouterr().err
    assert main(["--data", data, "unmap-port", "--protocol", "nat-pmp",
                 "--nonce", NONCE.hex()]) == 1
    assert "PCP only" in capsys.readouterr().err


def test_pcp_nonce_state_is_excluded_from_backups(tmp_path):
    from cypherlibrary.backup import create_backup

    shelf = tmp_path / "shelf"
    shelf.mkdir()
    (shelf / "records.json").write_text("[]")
    (shelf / "pcp-mapping.json").write_text("{}")
    report = create_backup(shelf, tmp_path / "backup.zip")
    skipped = {item.path: item.reason for item in report.skipped}
    assert "local network state" in skipped["pcp-mapping.json"]
