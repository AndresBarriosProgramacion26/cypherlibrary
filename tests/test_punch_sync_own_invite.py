"""punch-sync --own-invite: the reader presents its own token.

The reader issued a punch invite naming the *reader's*
reflexive address and handed it to the serving operator, who
runs ``punch-serve --reader-invite <file>``. The reader's
half was missing: presenting the token from that same file
meant hand-copying it (it is never printed, by design).
``punch-sync --own-invite <file> <server-address>`` takes the
token from the reader's own invite and still names the
serving peer by hand, because the file names the reader's
address, not the server's. Conflicts (``--invite``,
``--token``, or ``--expect-inviter`` — the invite is the
reader's own, so there is no inviter to expect) and a missing
server address are usage errors refused before the file is
read; a hostile or expired own invite is refused by the same
reader helper as every other invite, before any datagram;
the token is never printed.
"""

from __future__ import annotations

import json
import threading
import time

import pytest

from cypherlibrary import Identity, Node, cli
from cypherlibrary.punchinvite import create_invite, write_invite_file
from cypherlibrary.punchtransport import (
    run_punch_serve,
    run_punch_sync,
)
from test_punchtransport import CLIENT_PORT, DATA, SERVER_PORT, FakeNetwork

READER_ADDRESS = "198.51.100.7:41001"
SERVER_ADDRESS = "203.0.113.9:40000"
NOW = 1_800_000_000


def fresh_own_invite(tmp_path, identity=None, address=READER_ADDRESS):
    invite = create_invite(identity or Identity.generate(),
                           address, minutes=60,
                           note="reader rendezvous")
    path = tmp_path / "reader-invite.json"
    write_invite_file(path, invite)
    return invite, path


def sync(tmp_path, *extra):
    return cli.main(["--data", str(tmp_path / "reader"),
                     "punch-sync", *extra])


def fake_sync_factory(seen):
    def fake_sync(node, peer, **kwargs):
        seen["peer"] = peer
        seen["kwargs"] = kwargs
        kwargs["on_ready"](41001, peer, ())
        return {"peers_failed": 0}
    return fake_sync


def must_not_dial(*args, **kwargs):
    raise AssertionError("a refused own invite must dial nothing")


# -- match: token from the file, server named by hand ------------------------


def test_own_invite_drives_sync_toward_named_server(
        tmp_path, capsys, monkeypatch):
    invite, path = fresh_own_invite(tmp_path)
    seen = {}
    monkeypatch.setattr(cli, "run_punch_sync",
                        fake_sync_factory(seen))
    assert sync(tmp_path, "--own-invite", str(path),
                SERVER_ADDRESS, "--local-port", "41001") == 0
    # The peer is the hand-named server, never the reader
    # address the invite itself names.
    assert seen["peer"] == SERVER_ADDRESS
    assert seen["kwargs"]["token"] == invite.token
    assert seen["kwargs"]["local_port"] == 41001
    captured = capsys.readouterr()
    assert "Using your own punch invite signed by" in captured.out
    assert invite.inviter in captured.out
    assert READER_ADDRESS in captured.out
    assert SERVER_ADDRESS in captured.out
    assert "reader rendezvous" in captured.out
    assert invite.token not in captured.out + captured.err


def test_own_invite_accepts_server_before_the_flag(
        tmp_path, capsys, monkeypatch):
    invite, path = fresh_own_invite(tmp_path)
    seen = {}
    monkeypatch.setattr(cli, "run_punch_sync",
                        fake_sync_factory(seen))
    assert sync(tmp_path, SERVER_ADDRESS,
                "--own-invite", str(path)) == 0
    assert seen["peer"] == SERVER_ADDRESS
    assert seen["kwargs"]["token"] == invite.token
    captured = capsys.readouterr()
    assert invite.token not in captured.out + captured.err


# -- conflicts: usage errors, before the file is read -----------------------


@pytest.mark.parametrize("extra", [
    ["--invite", "server-invite.json"],
    ["--token", "some-token-123"],
    ["--expect-inviter", "a" * 64],
])
def test_own_invite_conflicts_are_usage_errors(
        tmp_path, capsys, monkeypatch, extra):
    # A nonexistent own invite plus a conflict reports the
    # conflict, not the missing file: refused before reading.
    monkeypatch.setattr(cli, "run_punch_sync", must_not_dial)
    assert sync(tmp_path, "--own-invite",
                str(tmp_path / "nope.json"),
                SERVER_ADDRESS, *extra) == 2
    captured = capsys.readouterr()
    assert "--own-invite" in captured.err
    assert "silently overrides" in captured.err
    assert "Refused punch invite" not in captured.err


def test_own_invite_expect_inviter_has_no_inviter_to_expect(
        tmp_path, capsys, monkeypatch):
    invite, path = fresh_own_invite(tmp_path)
    monkeypatch.setattr(cli, "run_punch_sync", must_not_dial)
    # Even the reader's own key: the expectation authenticates
    # nobody here, so it is refused, not silently accepted.
    assert sync(tmp_path, "--own-invite", str(path),
                SERVER_ADDRESS,
                "--expect-inviter", invite.inviter) == 2
    captured = capsys.readouterr()
    assert "no inviter to expect" in captured.err
    assert invite.token not in captured.out + captured.err


def test_own_invite_without_server_address_is_usage_error(
        tmp_path, capsys, monkeypatch):
    # Refused before the file is read: a nonexistent file
    # reports the missing address, not the missing file.
    monkeypatch.setattr(cli, "run_punch_sync", must_not_dial)
    assert sync(tmp_path, "--own-invite",
                str(tmp_path / "nope.json")) == 2
    captured = capsys.readouterr()
    assert "--own-invite needs the serving peer" in captured.err
    assert "Refused punch invite" not in captured.err


def test_own_invite_without_server_never_uses_own_address(
        tmp_path, capsys, monkeypatch):
    # The invite names the reader; syncing toward it would
    # punch at oneself. A valid file changes nothing.
    invite, path = fresh_own_invite(tmp_path)
    monkeypatch.setattr(cli, "run_punch_sync", must_not_dial)
    assert sync(tmp_path, "--own-invite", str(path)) == 2
    captured = capsys.readouterr()
    assert "names your address" in captured.err
    assert invite.token not in captured.out + captured.err


# -- hostile / expired / missing own invites ---------------------------------


def test_expired_and_tampered_own_invites_refused(
        tmp_path, capsys, monkeypatch):
    expired = create_invite(Identity.generate(), READER_ADDRESS,
                            minutes=1, now=NOW)
    expired_path = tmp_path / "expired.json"
    write_invite_file(expired_path, expired)
    fresh = create_invite(Identity.generate(), READER_ADDRESS,
                          minutes=60, now=int(time.time()))
    data = fresh.to_dict()
    data["address"] = SERVER_ADDRESS  # repointed after signing
    tampered_path = tmp_path / "tampered.json"
    tampered_path.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(cli, "run_punch_sync", must_not_dial)
    assert sync(tmp_path, "--own-invite", str(expired_path),
                SERVER_ADDRESS) == 1
    assert sync(tmp_path, "--own-invite", str(tampered_path),
                SERVER_ADDRESS) == 1
    assert sync(tmp_path, "--own-invite",
                str(tmp_path / "nope.json"),
                SERVER_ADDRESS) == 1
    captured = capsys.readouterr()
    assert "expired" in captured.err
    assert "signature does not verify" in captured.err
    assert "Refused punch invite" in captured.err
    assert fresh.token not in captured.out + captured.err


# -- help --------------------------------------------------------------------


def test_punch_sync_help_names_own_invite(capsys):
    with pytest.raises(SystemExit) as excinfo:
        cli.main(["punch-sync", "--help"])
    assert excinfo.value.code == 0
    out = " ".join(capsys.readouterr().out.split())
    assert "--own-invite" in out
    assert "punch-serve --reader-invite" in out
    assert "bearer" in out
    assert "out of band" in out


def test_punch_invite_help_mentions_own_invite(capsys):
    with pytest.raises(SystemExit) as excinfo:
        cli.main(["punch-invite", "--help"])
    assert excinfo.value.code == 0
    out = " ".join(capsys.readouterr().out.split())
    assert "punch-sync --own-invite" in out
    # And the top-level listing carries the same alternative.
    with pytest.raises(SystemExit) as excinfo:
        cli.main(["--help"])
    assert excinfo.value.code == 0
    out = " ".join(capsys.readouterr().out.split())
    assert "punch-sync --own-invite" in out


# -- end to end over the fake datagram network -------------------------------


def test_own_invite_completes_the_reader_invite_rendezvous(
        tmp_path, capsys, monkeypatch):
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
    # The reader issues the invite naming the reader's address;
    # the same file drives both sides, no token hand-copied.
    invite, path = fresh_own_invite(
        tmp_path, address=f"127.0.0.1:{CLIENT_PORT}")
    network = FakeNetwork()
    stop = threading.Event()
    real_serve = run_punch_serve
    real_sync = run_punch_sync

    def serve_on_fake_network(node, peer, **kwargs):
        return real_serve(node, peer, sock_factory=network.socket,
                          stop_event=stop, rate_limiter=False,
                          **kwargs)

    def sync_on_fake_network(node, peer, **kwargs):
        return real_sync(node, peer, sock_factory=network.socket,
                         **kwargs)

    monkeypatch.setattr(cli, "run_punch_serve",
                        serve_on_fake_network)
    monkeypatch.setattr(cli, "run_punch_sync",
                        sync_on_fake_network)
    outcome = {}

    def run_serve_cli():
        outcome["code"] = cli.main(
            ["--data", shelf, "punch-serve",
             "--reader-invite", str(path),
             "--expect-inviter", invite.inviter,
             "--local-port", str(SERVER_PORT),
             "--seconds", "30"])

    thread = threading.Thread(target=run_serve_cli, daemon=True)
    thread.start()
    try:
        reader_dir = tmp_path / "reader"
        assert cli.main(
            ["--data", str(reader_dir), "punch-sync",
             "--own-invite", str(path),
             f"127.0.0.1:{SERVER_PORT}",
             "--local-port", str(CLIENT_PORT),
             "--seconds", "20"]) == 0
    finally:
        stop.set()
        thread.join(timeout=10)
    assert outcome["code"] == 0
    reader = Node(name="reader", path=reader_dir)
    assert reader.get_work(work_id) == DATA
    captured = capsys.readouterr()
    assert "Using reader punch invite from" in captured.out
    assert "Using your own punch invite signed by" in captured.out
    assert invite.token not in captured.out + captured.err
