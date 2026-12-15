"""punch-serve --reader-invite: the mirror rendezvous.

The reader issues a punch invite naming the *reader's*
reflexive address and hands it to the serving operator, who
runs ``punch-serve --reader-invite <file>``: peer address and
token come from the signed file, so nobody hand-copies the
reader's address. ``--expect-inviter KEY`` carries the same
semantics as on punch-sync — full key or 8+ hex prefix,
case-insensitive, malformed refused before the file is read,
mismatch refused before any socket or datagram, token never
printed. Conflicts (a peer argument, ``--token``, or this
shelf's own ``--invite`` beside ``--reader-invite``) and
``--expect-inviter`` without ``--reader-invite`` are usage
errors, never overrides. Hostile or expired reader invites
are refused by the same reader helper as every other invite.
"""

from __future__ import annotations

import json
import threading
import time

import pytest

from cypherlibrary import Identity, Node, cli
from cypherlibrary.punchinvite import create_invite, write_invite_file
from cypherlibrary.punchtransport import (
    PunchServeStats,
    run_punch_serve,
    run_punch_sync,
)
from test_punchtransport import CLIENT_PORT, DATA, SERVER_PORT, FakeNetwork

READER_ADDRESS = "198.51.100.7:41001"
NOW = 1_800_000_000


def fresh_reader_invite(tmp_path, identity=None, address=READER_ADDRESS):
    invite = create_invite(identity or Identity.generate(),
                           address, minutes=60,
                           note="reader rendezvous")
    path = tmp_path / "reader-invite.json"
    write_invite_file(path, invite)
    return invite, path


def serve(tmp_path, *extra):
    return cli.main(["--data", str(tmp_path / "shelf"),
                     "punch-serve", *extra])


def fake_serve_factory(seen):
    def fake_serve(node, peer, **kwargs):
        seen["peer"] = peer
        seen["kwargs"] = kwargs
        kwargs["on_ready"](41000, peer, ())
        return PunchServeStats(requests_served=1,
                               responses_completed=1)
    return fake_serve


def must_not_serve(*args, **kwargs):
    raise AssertionError("a refused reader invite must serve nothing")


# -- match: peer and token come from the reader's file ----------------------


def test_reader_invite_drives_serve_without_peer_argument(
        tmp_path, capsys, monkeypatch):
    invite, path = fresh_reader_invite(tmp_path)
    seen = {}
    monkeypatch.setattr(cli, "run_punch_serve",
                        fake_serve_factory(seen))
    assert serve(tmp_path, "--reader-invite", str(path),
                 "--expect-inviter", invite.inviter,
                 "--local-port", "41000") == 0
    assert seen["peer"] == READER_ADDRESS
    assert seen["kwargs"]["token"] == invite.token
    assert seen["kwargs"]["local_port"] == 41000
    captured = capsys.readouterr()
    assert "Using reader punch invite from" in captured.out
    assert invite.inviter in captured.out
    assert READER_ADDRESS in captured.out
    assert f"expected inviter: matches {invite.inviter}" \
        in captured.out
    assert "reader rendezvous" in captured.out
    assert invite.token not in captured.out + captured.err


def test_reader_invite_without_expectation_serves(
        tmp_path, capsys, monkeypatch):
    invite, path = fresh_reader_invite(tmp_path)
    seen = {}
    monkeypatch.setattr(cli, "run_punch_serve",
                        fake_serve_factory(seen))
    assert serve(tmp_path, "--reader-invite", str(path)) == 0
    assert seen["peer"] == READER_ADDRESS
    assert seen["kwargs"]["token"] == invite.token
    captured = capsys.readouterr()
    assert "expected inviter" not in captured.out
    assert invite.token not in captured.out + captured.err


def test_expect_inviter_prefix_match_is_case_insensitive(
        tmp_path, capsys, monkeypatch):
    invite, path = fresh_reader_invite(tmp_path)
    seen = {}
    monkeypatch.setattr(cli, "run_punch_serve",
                        fake_serve_factory(seen))
    assert serve(tmp_path, "--reader-invite", str(path),
                 "--expect-inviter",
                 invite.inviter[:12].upper()) == 0
    assert seen["peer"] == READER_ADDRESS
    captured = capsys.readouterr()
    assert f"matches {invite.inviter[:12]}" in captured.out
    assert invite.token not in captured.out + captured.err


# -- mismatch: refused before any socket or datagram ------------------------


def test_expect_inviter_mismatch_serves_nothing(
        tmp_path, capsys, monkeypatch):
    invite, path = fresh_reader_invite(tmp_path)
    other = Identity.generate().public_key_hex
    monkeypatch.setattr(cli, "run_punch_serve", must_not_serve)
    assert serve(tmp_path, "--reader-invite", str(path),
                 "--expect-inviter", other) == 1
    captured = capsys.readouterr()
    assert "Using reader punch invite" not in captured.out
    assert "mismatch" in captured.err
    assert other in captured.err          # what was expected
    assert invite.inviter in captured.err  # the full actual key
    assert "Refusing to punch-serve" in captured.err
    assert "No datagram was sent" in captured.err
    assert "no socket was opened" in captured.err
    assert invite.token not in captured.out + captured.err


def test_expect_inviter_prefix_mismatch_serves_nothing(
        tmp_path, capsys, monkeypatch):
    invite, path = fresh_reader_invite(tmp_path)
    wrong = ("0" if invite.inviter[0] != "0" else "1") \
        + invite.inviter[1:12]
    monkeypatch.setattr(cli, "run_punch_serve", must_not_serve)
    assert serve(tmp_path, "--reader-invite", str(path),
                 "--expect-inviter", wrong) == 1
    captured = capsys.readouterr()
    assert wrong in captured.err
    assert invite.inviter in captured.err
    assert invite.token not in captured.out + captured.err


# -- conflicts: usage errors, before the file is read -----------------------


@pytest.mark.parametrize("extra", [
    ["203.0.113.9:40000"],                 # positional peer
    ["--token", "some-token-123"],
    ["--invite", "own-invite.json"],
])
def test_reader_invite_conflicts_are_usage_errors(
        tmp_path, capsys, monkeypatch, extra):
    # A nonexistent reader invite plus a conflict reports the
    # conflict, not the missing file: refused before reading.
    monkeypatch.setattr(cli, "run_punch_serve", must_not_serve)
    assert serve(tmp_path, "--reader-invite",
                 str(tmp_path / "nope.json"), *extra) == 2
    captured = capsys.readouterr()
    assert "--reader-invite" in captured.err
    assert "silently overrides" in captured.err
    assert "Refused punch invite" not in captured.err


def test_expect_inviter_without_reader_invite_is_refused(
        tmp_path, capsys, monkeypatch):
    invite, path = fresh_reader_invite(tmp_path)
    monkeypatch.setattr(cli, "run_punch_serve", must_not_serve)
    key = Identity.generate().public_key_hex
    # Hand-typed peer, this shelf's own invite, and neither:
    # no reader inviter exists in any of them.
    assert serve(tmp_path, READER_ADDRESS,
                 "--expect-inviter", key) == 2
    assert serve(tmp_path, READER_ADDRESS, "--invite", str(path),
                 "--expect-inviter", key) == 2
    assert serve(tmp_path, "--expect-inviter", key) == 2
    err = capsys.readouterr().err
    assert "--expect-inviter needs --reader-invite" in err
    assert invite.token not in err


@pytest.mark.parametrize("expected", [
    "abc123",          # too short: under the 8-hex minimum
    "zzzzzzzz",        # not hex
    "",                # given but empty
    "a" * 65,          # longer than a key
])
def test_malformed_expect_inviter_is_an_error(
        tmp_path, capsys, monkeypatch, expected):
    invite, path = fresh_reader_invite(tmp_path)
    monkeypatch.setattr(cli, "run_punch_serve", must_not_serve)
    assert serve(tmp_path, "--reader-invite", str(path),
                 "--expect-inviter", expected) == 2
    captured = capsys.readouterr()
    assert "--expect-inviter" in captured.err
    assert "8+" in captured.err
    assert invite.token not in captured.out + captured.err


def test_malformed_expect_inviter_refused_before_reading_invite(
        tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(cli, "run_punch_serve", must_not_serve)
    assert serve(tmp_path, "--reader-invite",
                 str(tmp_path / "nope.json"),
                 "--expect-inviter", "abc123") == 2
    captured = capsys.readouterr()
    assert "--expect-inviter" in captured.err
    assert "Refused punch invite" not in captured.err


# -- hostile / expired reader invites ----------------------------------------


def test_expired_and_tampered_reader_invites_refused(
        tmp_path, capsys, monkeypatch):
    expired = create_invite(Identity.generate(), READER_ADDRESS,
                            minutes=1, now=NOW)
    expired_path = tmp_path / "expired.json"
    write_invite_file(expired_path, expired)
    fresh = create_invite(Identity.generate(), READER_ADDRESS,
                          minutes=60, now=int(time.time()))
    data = fresh.to_dict()
    data["address"] = "203.0.113.9:40000"  # repointed after signing
    tampered_path = tmp_path / "tampered.json"
    tampered_path.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(cli, "run_punch_serve", must_not_serve)
    assert serve(tmp_path, "--reader-invite",
                 str(expired_path)) == 1
    assert serve(tmp_path, "--reader-invite",
                 str(tampered_path)) == 1
    captured = capsys.readouterr()
    assert "expired" in captured.err
    assert "signature does not verify" in captured.err
    assert fresh.token not in captured.out + captured.err


# -- help --------------------------------------------------------------------


def test_punch_serve_help_names_reader_invite(tmp_path, capsys):
    with pytest.raises(SystemExit) as excinfo:
        cli.main(["punch-serve", "--help"])
    assert excinfo.value.code == 0
    out = " ".join(capsys.readouterr().out.split())
    assert "--reader-invite" in out
    assert "--expect-inviter" in out
    assert "bearer" in out
    assert "out of band" in out


def test_punch_invite_help_mentions_reader_invite(capsys):
    with pytest.raises(SystemExit) as excinfo:
        cli.main(["punch-invite", "--help"])
    assert excinfo.value.code == 0
    out = " ".join(capsys.readouterr().out.split())
    assert "punch-serve --reader-invite" in out
    # And the top-level listing carries the same alternative.
    with pytest.raises(SystemExit) as excinfo:
        cli.main(["--help"])
    assert excinfo.value.code == 0
    out = " ".join(capsys.readouterr().out.split())
    assert "punch-serve --reader-invite" in out


# -- end to end over the fake datagram network -------------------------------


def test_reader_invite_drives_a_real_punch_serve(tmp_path, capsys,
                                                 monkeypatch):
    # Seed the serving shelf through the CLI, as an operator would.
    source = tmp_path / "doc.txt"
    source.write_bytes(DATA)
    shelf = str(tmp_path / "shelf")
    assert cli.main(["--data", shelf, "add", str(source),
                     "--title", "Punched Work",
                     "--license", "CC0"]) == 0
    out = capsys.readouterr().out
    work_id = next(line.split()[-1] for line in out.splitlines()
                   if "work ID" in line)
    # The reader issues the invite naming the reader's address.
    invite, path = fresh_reader_invite(
        tmp_path, address=f"127.0.0.1:{CLIENT_PORT}")
    network = FakeNetwork()
    stop = threading.Event()
    real_serve = run_punch_serve

    def serve_on_fake_network(node, peer, **kwargs):
        return real_serve(node, peer, sock_factory=network.socket,
                          stop_event=stop, rate_limiter=False,
                          **kwargs)

    monkeypatch.setattr(cli, "run_punch_serve",
                        serve_on_fake_network)
    outcome = {}

    def run_cli():
        outcome["code"] = cli.main(
            ["--data", shelf, "punch-serve",
             "--reader-invite", str(path),
             "--expect-inviter", invite.inviter,
             "--local-port", str(SERVER_PORT),
             "--seconds", "30"])

    thread = threading.Thread(target=run_cli, daemon=True)
    thread.start()
    try:
        reader = Node("reader")
        report = run_punch_sync(
            reader, f"127.0.0.1:{SERVER_PORT}",
            local_port=CLIENT_PORT, token=invite.token,
            seconds=20.0, sock_factory=network.socket)
    finally:
        stop.set()
        thread.join(timeout=10)
    assert report["peers_failed"] == 0
    assert reader.get_work(work_id) == DATA
    assert outcome["code"] == 0
    captured = capsys.readouterr()
    assert "Using reader punch invite from" in captured.out
    assert f"expected inviter: matches {invite.inviter}" \
        in captured.out
    assert invite.token not in captured.out + captured.err
