"""Signed punch invites: rendezvous without hand-copying.

The invite carries the serving side's reflexive address, a
generated token, and a bounded window, signed by the curator key.
Tests cover the roundtrip, tamper/expiry/hostile-file refusals
(all before any dial — parsing dials nothing), the owner-only
file, CLI resolution on both sides (the sync side needs only the
file and its local port; conflicts are errors, never overrides),
the token never reaching CLI output, and one end-to-end sync
driven by an invite's address and token over the fake datagram
network from the punch-transport tests.
"""

from __future__ import annotations

import json
import os
import stat

import pytest

from cypherlibrary import Identity, Node, cli
from cypherlibrary.punchinvite import (
    MAX_INVITE_BYTES,
    PunchInviteError,
    create_invite,
    parse_invite,
    write_invite_file,
)
from cypherlibrary.punchtransport import PunchServeStats, run_punch_sync
from test_punchtransport import (
    CLIENT_PORT,
    DATA,
    SERVER_PORT,
    FakeNetwork,
    seeded_node,
    serve_in_thread,
)

NOW = 1_800_000_000
ADDRESS = "203.0.113.9:40000"


def make_invite(**kwargs):
    kwargs.setdefault("now", NOW)
    return create_invite(Identity.generate(), ADDRESS, **kwargs)


def tampered(invite, **changes):
    data = invite.to_dict()
    data.update(changes)
    return json.dumps(data).encode("utf-8")


# -- roundtrip and creation -------------------------------------------------


def test_invite_roundtrips_signed_and_bounded():
    identity = Identity.generate()
    invite = create_invite(identity, ADDRESS, minutes=90,
                           note="for the reading group", now=NOW)
    parsed = parse_invite(invite.serialize(), now=NOW + 60)
    assert parsed == invite
    assert parsed.inviter == identity.public_key_hex
    assert parsed.address == ADDRESS
    assert parsed.expires_at - parsed.issued_at == 90 * 60
    assert parsed.note == "for the reading group"
    # Generated, from the token alphabet, long enough to not guess.
    assert len(parsed.token) == 32


def test_each_invite_gets_a_fresh_token():
    assert make_invite().token != make_invite().token


def test_ipv6_address_is_canonicalized():
    invite = create_invite(Identity.generate(),
                           "[2001:0db8:0000::0001]:40000", now=NOW)
    assert invite.address == "[2001:db8::1]:40000"
    assert parse_invite(invite.serialize(), now=NOW).address == \
        "[2001:db8::1]:40000"


@pytest.mark.parametrize("minutes", [0, -5, 1441, True, "60"])
def test_lifetime_is_bounded_at_creation(minutes):
    with pytest.raises(PunchInviteError, match="lifetime"):
        make_invite(minutes=minutes)


@pytest.mark.parametrize("address", [
    "224.0.0.1:40000",        # multicast
    "0.0.0.0:40000",          # unspecified
    "255.255.255.255:40000",  # broadcast
    "[ff02::1]:40000",        # IPv6 multicast
    "[::]:40000",             # IPv6 unspecified
    "https://203.0.113.9:40000",
    "203.0.113.9",            # no port
    "203.0.113.9:0",
    "203.0.113.9:70000",
    "user@203.0.113.9:40000",
    "203.0.113.9:40000/path",
    "",
])
def test_bad_addresses_refused_at_creation(address):
    with pytest.raises(PunchInviteError):
        create_invite(Identity.generate(), address, now=NOW)


@pytest.mark.parametrize("note", ["x" * 201, "bad\x1b[2Jnote",
                                  "line\nbreak", 42])
def test_hostile_notes_refused_at_creation(note):
    with pytest.raises(PunchInviteError, match="note"):
        make_invite(note=note)


# -- hostile files ----------------------------------------------------------


@pytest.mark.parametrize("changes", [
    {"address": "198.51.100.7:40000"},   # repointed
    {"token": "attacker-chosen-token"},
    {"expires_at": NOW + 86_400},        # life extended
    {"issued_at": NOW - 3600},
    {"note": "trust me"},
    {"inviter": Identity.generate().public_key_hex},
])
def test_tampering_breaks_the_signature(changes):
    invite = make_invite()
    with pytest.raises(PunchInviteError, match="signature"):
        parse_invite(tampered(invite, **changes), now=NOW)


def test_expired_and_future_dated_invites_refused():
    invite = make_invite(minutes=60)
    with pytest.raises(PunchInviteError, match="expired"):
        parse_invite(invite.serialize(), now=NOW + 3600)
    # Small clock skew is tolerated; beyond it is refused.
    parse_invite(invite.serialize(), now=NOW - 299)
    with pytest.raises(PunchInviteError, match="future-dated"):
        parse_invite(invite.serialize(), now=NOW - 301)


def test_overlong_lifetime_refused_even_when_signed():
    identity = Identity.generate()
    invite = create_invite(identity, ADDRESS, minutes=1440, now=NOW)
    data = invite.to_dict()
    # Re-sign a two-day life with the real key: the bound is on
    # the format, not only on honest issuers.
    from cypherlibrary.punchinvite import PunchInvite, _canonical
    forged = PunchInvite(
        inviter=identity.public_key_hex, address=ADDRESS,
        issued_at=NOW, expires_at=NOW + 2 * 86_400,
        token=invite.token)
    data = {**forged.unsigned_payload(),
            "signature": identity.sign(
                _canonical(forged.unsigned_payload())).hex()}
    with pytest.raises(PunchInviteError, match="24 hours"):
        parse_invite(json.dumps(data), now=NOW)


@pytest.mark.parametrize("raw", [
    b"not json",
    b"[1, 2, 3]",
    b'"just a string"',
    b"\xff\xfe{}",
    b"{" + b" " * MAX_INVITE_BYTES + b"}",  # oversized
])
def test_malformed_and_oversized_files_refused(raw):
    with pytest.raises(PunchInviteError):
        parse_invite(raw, now=NOW)


def test_exact_field_set_enforced():
    invite = make_invite()
    data = invite.to_dict()
    data["extra"] = "field"
    with pytest.raises(PunchInviteError, match="unknown fields"):
        parse_invite(json.dumps(data), now=NOW)
    data = invite.to_dict()
    del data["token"]
    with pytest.raises(PunchInviteError, match="missing fields"):
        parse_invite(json.dumps(data), now=NOW)


@pytest.mark.parametrize("changes", [
    {"format": "cypherlibrary-punch-invite/2"},
    {"role": "sync"},
    {"inviter": "not-a-key"},
    {"issued_at": "yesterday"},
    {"issued_at": True},
    {"expires_at": NOW - 1},
    {"token": "short"},
    {"token": "has spaces in it ok"},
    {"token": 12345678},
    {"note": "x" * 201},
    {"note": "esc\x1b[31mred"},
    {"address": "224.0.0.1:40000"},
    {"address": 40000},
    {"signature": "zz" * 64},
    {"signature": "ab" * 32},
])
def test_wrong_types_and_values_refused(changes):
    invite = make_invite()
    with pytest.raises(PunchInviteError):
        parse_invite(tampered(invite, **changes), now=NOW)


def test_error_messages_never_carry_the_token():
    invite = make_invite()
    with pytest.raises(PunchInviteError) as caught:
        parse_invite(tampered(invite, address="198.51.100.7:40000"),
                      now=NOW)
    assert invite.token not in str(caught.value)


# -- the file ---------------------------------------------------------------


def test_invite_file_is_owner_only_and_not_clobbered(tmp_path):
    invite = make_invite()
    path = tmp_path / "invite.json"
    write_invite_file(path, invite)
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert parse_invite(path.read_bytes(), now=NOW) == invite
    with pytest.raises(OSError, match="refusing to overwrite"):
        write_invite_file(path, make_invite())
    replacement = make_invite()
    write_invite_file(path, replacement, overwrite=True)
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert parse_invite(path.read_bytes(), now=NOW) == replacement


def test_invite_file_refuses_symlink(tmp_path):
    target = tmp_path / "target.json"
    target.write_text("keep me", encoding="utf-8")
    link = tmp_path / "invite.json"
    link.symlink_to(target)
    with pytest.raises(OSError):
        write_invite_file(link, make_invite())
    with pytest.raises(OSError, match="not a regular file"):
        write_invite_file(link, make_invite(), overwrite=True)
    assert target.read_text(encoding="utf-8") == "keep me"


# -- CLI --------------------------------------------------------------------


def test_cli_create_then_sync_side_needs_only_the_file(
        tmp_path, capsys, monkeypatch):
    invite_path = tmp_path / "invite.json"
    assert cli.main(["--data", str(tmp_path / "shelf"),
                     "punch-invite", ADDRESS, str(invite_path),
                     "--minutes", "30",
                     "--note", "reading group"]) == 0
    out = capsys.readouterr().out
    invite = parse_invite(invite_path.read_bytes())
    assert invite.token not in out
    assert "like a password" in out
    assert "punch-sync --invite" in out
    assert "punch-serve" in out
    assert invite.inviter in out
    if os.name == "posix":
        assert stat.S_IMODE(invite_path.stat().st_mode) == 0o600

    seen = {}

    def fake_sync(node, peer, **kwargs):
        seen["sync"] = (peer, kwargs)
        kwargs["on_ready"](41001, peer, ())
        return {"peers_failed": 0}

    def fake_serve(node, peer, **kwargs):
        seen["serve"] = (peer, kwargs)
        kwargs["on_ready"](41000, peer, ())
        return PunchServeStats(requests_served=1,
                               responses_completed=1)

    monkeypatch.setattr(cli, "run_punch_sync", fake_sync)
    monkeypatch.setattr(cli, "run_punch_serve", fake_serve)
    # Sync side: only the file and its own local port.
    assert cli.main(["--data", str(tmp_path / "reader"),
                     "punch-sync", "--invite", str(invite_path),
                     "--local-port", "41001"]) == 0
    assert seen["sync"][0] == ADDRESS
    assert seen["sync"][1]["token"] == invite.token
    assert seen["sync"][1]["local_port"] == 41001
    # Serve side: peer address still named, token from the file.
    assert cli.main(["--data", str(tmp_path / "shelf"),
                     "punch-serve", "198.51.100.7:41001",
                     "--invite", str(invite_path)]) == 0
    assert seen["serve"][0] == "198.51.100.7:41001"
    assert seen["serve"][1]["token"] == invite.token
    captured = capsys.readouterr()
    assert invite.token not in captured.out + captured.err
    assert "reading group" in captured.out


def test_cli_invite_conflicts_are_errors_not_overrides(
        tmp_path, capsys, monkeypatch):
    invite_path = tmp_path / "invite.json"
    assert cli.main(["--data", str(tmp_path / "shelf"),
                     "punch-invite", ADDRESS,
                     str(invite_path)]) == 0
    capsys.readouterr()

    def must_not_run(*args, **kwargs):
        raise AssertionError("a refused invite must dial nothing")

    monkeypatch.setattr(cli, "run_punch_sync", must_not_run)
    monkeypatch.setattr(cli, "run_punch_serve", must_not_run)
    base = ["--data", str(tmp_path / "reader")]
    # Peer or token alongside --invite on the sync side.
    assert cli.main(base + ["punch-sync", ADDRESS, "--invite",
                            str(invite_path)]) == 1
    assert cli.main(base + ["punch-sync", "--invite",
                            str(invite_path), "--token",
                            "some-token-123"]) == 1
    # No peer and no invite; invite but no peer on the serve side.
    assert cli.main(base + ["punch-sync"]) == 1
    assert cli.main(base + ["punch-serve", "--invite",
                            str(invite_path)]) == 1
    assert cli.main(base + ["punch-serve"]) == 1
    # Token and invite together on the serve side.
    assert cli.main(base + ["punch-serve", ADDRESS, "--invite",
                            str(invite_path), "--token",
                            "some-token-123"]) == 1
    err = capsys.readouterr().err
    assert "silently overrides" in err
    assert "cannot know" in err


def test_cli_refuses_expired_and_tampered_invites_before_dialing(
        tmp_path, capsys, monkeypatch):
    expired = create_invite(Identity.generate(), ADDRESS,
                            minutes=1, now=NOW)
    expired_path = tmp_path / "expired.json"
    write_invite_file(expired_path, expired)
    invite = make_invite()
    # A currently-valid invite, then repointed after signing.
    import time
    fresh = create_invite(Identity.generate(), ADDRESS,
                          minutes=60, now=int(time.time()))
    tampered_path = tmp_path / "tampered.json"
    tampered_path.write_bytes(
        tampered(fresh, address="198.51.100.7:40000"))
    oversized_path = tmp_path / "oversized.json"
    oversized_path.write_bytes(b"{" + b" " * MAX_INVITE_BYTES + b"}")

    def must_not_run(*args, **kwargs):
        raise AssertionError("a refused invite must dial nothing")

    monkeypatch.setattr(cli, "run_punch_sync", must_not_run)
    monkeypatch.setattr(cli, "run_punch_serve", must_not_run)
    for path in (expired_path, tampered_path, oversized_path):
        assert cli.main(["--data", str(tmp_path / "reader"),
                         "punch-sync", "--invite",
                         str(path)]) == 1
    assert cli.main(["--data", str(tmp_path / "reader"),
                     "punch-serve", ADDRESS, "--invite",
                     str(expired_path)]) == 1
    err = capsys.readouterr().err
    assert "expired" in err
    assert "signature does not verify" in err
    assert "too large" in err
    assert invite.token not in err


def test_cli_punch_invite_refusals(tmp_path, capsys):
    shelf = ["--data", str(tmp_path / "shelf")]
    invite_path = tmp_path / "invite.json"
    assert cli.main(shelf + ["punch-invite", "224.0.0.1:40000",
                             str(invite_path)]) == 1
    assert not invite_path.exists()
    assert cli.main(shelf + ["punch-invite", ADDRESS,
                             str(invite_path),
                             "--minutes", "2000"]) == 1
    assert cli.main(shelf + ["punch-invite", ADDRESS,
                             str(invite_path)]) == 0
    # Second write to the same name refuses; --force replaces.
    assert cli.main(shelf + ["punch-invite", ADDRESS,
                             str(invite_path)]) == 1
    assert cli.main(shelf + ["punch-invite", ADDRESS,
                             str(invite_path), "--force"]) == 0
    err = capsys.readouterr().err
    assert "refusing to overwrite" in err


# -- end to end -------------------------------------------------------------


def test_invite_drives_a_real_punch_sync():
    origin, record = seeded_node()
    invite = create_invite(
        Identity.generate(), f"127.0.0.1:{SERVER_PORT}",
        minutes=60)
    parsed = parse_invite(invite.serialize())
    network = FakeNetwork()
    stop, thread, outcome = serve_in_thread(
        origin, network, token=parsed.token)
    try:
        reader = Node("reader")
        report = run_punch_sync(
            reader, parsed.address, local_port=CLIENT_PORT,
            token=parsed.token, seconds=20.0,
            sock_factory=network.socket)
    finally:
        stop.set()
        thread.join(timeout=5)
    assert report["peers_failed"] == 0
    assert reader.get_work(record.work_id) == DATA
    assert outcome["stats"].requests_served >= 3
