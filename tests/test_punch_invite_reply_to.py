"""punch-invite --reply-to: the counterpart invite.

Either invite flow still left one address hand-typed: a
server invite meant ``punch-serve --invite`` plus the
reader's address typed by hand, and a reader invite meant
``punch-sync --own-invite`` plus the server's address typed
by hand. ``punch-invite <own-address> <file> --reply-to
<received-file>`` answers a received invite with a
counterpart signed by this side's curator key, naming this
side's reflexive address and reusing the received token, so
``punch-serve --reader-invite <counterpart>`` meets
``punch-sync --invite <original>`` with nothing hand-typed.
The received invite is verified first (a refused one writes
nothing), ``--expect-inviter`` authenticates whose invite is
being answered and is a usage error without ``--reply-to``,
and the counterpart never outlives the invite it answers:
the default expiry is that invite's expiry, and ``--minutes``
reaching past the remaining window is refused, never
silently capped. Holding the received file already means
holding its bearer token, so a counterpart grants no new
power — but it is another bearer copy until expiry, and the
token is never printed.
"""

from __future__ import annotations

import json
import os
import stat
import threading
import time

import pytest

from cypherlibrary import Identity, Node, cli
from cypherlibrary.punchinvite import (
    MAX_INVITE_BYTES,
    PunchInviteError,
    counterpart_expiry,
    create_invite,
    create_reply_invite,
    parse_invite,
    write_invite_file,
)
from cypherlibrary.punchtransport import (
    run_punch_serve,
    run_punch_sync,
)
from test_punchtransport import CLIENT_PORT, DATA, SERVER_PORT, FakeNetwork

READER_ADDRESS = "198.51.100.7:41001"
SERVER_ADDRESS = "203.0.113.9:40000"
NOW = 1_800_000_000


def received_invite(tmp_path, identity=None, minutes=60,
                    address=SERVER_ADDRESS, now=None,
                    name="received-invite.json"):
    invite = create_invite(identity or Identity.generate(),
                           address, minutes=minutes,
                           note="server rendezvous", now=now)
    path = tmp_path / name
    write_invite_file(path, invite)
    return invite, path


def reply(tmp_path, received_path, *extra,
          address=READER_ADDRESS, out="counterpart.json"):
    return cli.main(["--data", str(tmp_path / "reader"),
                     "punch-invite", address,
                     str(tmp_path / out),
                     "--reply-to", str(received_path), *extra])


# -- library: token reused, expiry never extended ---------------------------


def test_counterpart_reuses_token_and_names_own_address():
    server = Identity.generate()
    reader = Identity.generate()
    received = create_invite(server, SERVER_ADDRESS, minutes=60,
                             now=NOW, note="server rendezvous")
    counterpart = create_reply_invite(
        reader, READER_ADDRESS, received, now=NOW + 600)
    assert counterpart.token == received.token
    assert counterpart.inviter == reader.public_key_hex
    assert counterpart.address == READER_ADDRESS
    # Default: expires exactly when the answered invite does.
    assert counterpart.expires_at == received.expires_at
    assert counterpart.issued_at == NOW + 600
    # The received note is not re-signed under the reader key.
    assert counterpart.note == ""
    assert counterpart.verify()
    parsed = parse_invite(counterpart.serialize(), now=NOW + 601)
    assert parsed.token == received.token


def test_counterpart_minutes_shorten_but_never_extend():
    received = create_invite(Identity.generate(), SERVER_ADDRESS,
                             minutes=60, now=NOW)
    reader = Identity.generate()
    shorter = create_reply_invite(reader, READER_ADDRESS, received,
                                  minutes=10, now=NOW + 600)
    assert shorter.expires_at == NOW + 600 + 600
    # Exactly the remaining window is allowed...
    exact = create_reply_invite(reader, READER_ADDRESS, received,
                                minutes=50, now=NOW + 600)
    assert exact.expires_at == received.expires_at
    # ...one minute past it is refused, not capped.
    with pytest.raises(PunchInviteError, match="must not outlive"):
        create_reply_invite(reader, READER_ADDRESS, received,
                            minutes=51, now=NOW + 600)
    with pytest.raises(PunchInviteError, match="must not outlive"):
        counterpart_expiry(received, 61, NOW)
    for bad in (0, -1, 1441, True, "10"):
        with pytest.raises(PunchInviteError, match="1-1440"):
            create_reply_invite(reader, READER_ADDRESS, received,
                                minutes=bad, now=NOW + 600)


def test_counterpart_to_expired_invite_refused():
    received = create_invite(Identity.generate(), SERVER_ADDRESS,
                             minutes=1, now=NOW)
    with pytest.raises(PunchInviteError, match="has expired"):
        create_reply_invite(Identity.generate(), READER_ADDRESS,
                            received, now=NOW + 3600)
    with pytest.raises(PunchInviteError, match="has expired"):
        counterpart_expiry(received, None, NOW + 3600)


def test_counterpart_lifetime_capped_at_24_hours_under_skew():
    # Received invite issued 5 minutes "in the future" (inside
    # the accepted skew) with a full 24-hour life: expiring
    # exactly with it would stretch the counterpart past the
    # lifetime every invite is refused beyond.
    received = create_invite(Identity.generate(), SERVER_ADDRESS,
                             minutes=1440, now=NOW + 300)
    counterpart = create_reply_invite(
        Identity.generate(), READER_ADDRESS, received, now=NOW)
    assert counterpart.expires_at - counterpart.issued_at == 24 * 3600
    assert counterpart.expires_at < received.expires_at
    assert parse_invite(counterpart.serialize(), now=NOW)


# -- CLI happy path -----------------------------------------------------------


def test_reply_to_writes_counterpart(tmp_path, capsys):
    received, received_path = received_invite(tmp_path, minutes=30)
    assert reply(tmp_path, received_path,
                 "--expect-inviter", received.inviter[:12].upper(),
                 "--note", "reader side") == 0
    out_path = tmp_path / "counterpart.json"
    counterpart = parse_invite(out_path.read_bytes())
    assert counterpart.token == received.token
    assert counterpart.address == READER_ADDRESS
    assert counterpart.inviter != received.inviter
    assert counterpart.expires_at == received.expires_at
    assert counterpart.note == "reader side"
    if os.name == "posix":
        assert stat.S_IMODE(out_path.stat().st_mode) == 0o600
    captured = capsys.readouterr()
    assert "Wrote counterpart punch invite" in captured.out
    assert received.inviter in captured.out
    assert counterpart.inviter in captured.out
    assert "another bearer copy" in captured.out
    assert "no signaling server" in captured.out
    assert "not encryption" in captured.out
    assert "punch-serve --reader-invite" in captured.out
    assert "punch-sync --invite" in captured.out
    assert received.token not in captured.out + captured.err


def test_reply_to_minutes_within_window(tmp_path, capsys):
    received, received_path = received_invite(tmp_path, minutes=30)
    before = int(time.time())
    assert reply(tmp_path, received_path, "--minutes", "5") == 0
    counterpart = parse_invite(
        (tmp_path / "counterpart.json").read_bytes())
    assert before + 300 <= counterpart.expires_at <= before + 305
    assert counterpart.expires_at < received.expires_at
    assert received.token not in capsys.readouterr().out


# -- refusals write nothing ---------------------------------------------------


def test_minutes_past_remaining_window_refused(tmp_path, capsys):
    received, received_path = received_invite(tmp_path, minutes=30)
    assert reply(tmp_path, received_path, "--minutes", "31") == 1
    assert not (tmp_path / "counterpart.json").exists()
    captured = capsys.readouterr()
    assert "must not outlive" in captured.err
    assert received.token not in captured.out + captured.err


def test_expect_inviter_mismatch_refused_before_writing(
        tmp_path, capsys):
    received, received_path = received_invite(tmp_path)
    expected = "a" * 64
    if received.inviter.startswith("a"):
        expected = "b" * 64
    assert reply(tmp_path, received_path,
                 "--expect-inviter", expected) == 1
    assert not (tmp_path / "counterpart.json").exists()
    captured = capsys.readouterr()
    assert "inviter mismatch" in captured.err
    assert expected in captured.err
    assert received.inviter in captured.err  # full actual key
    assert "Nothing was written" in captured.err
    assert received.token not in captured.out + captured.err


@pytest.mark.parametrize("bad", ["abc", "z" * 64, "a" * 65, ""])
def test_expect_inviter_malformed_is_usage_error(
        tmp_path, capsys, bad):
    received, received_path = received_invite(tmp_path)
    assert reply(tmp_path, received_path,
                 "--expect-inviter", bad) == 2
    assert not (tmp_path / "counterpart.json").exists()
    captured = capsys.readouterr()
    assert "--expect-inviter must be" in captured.err
    assert received.token not in captured.out + captured.err


def test_expect_inviter_without_reply_to_is_usage_error(
        tmp_path, capsys):
    out_path = tmp_path / "invite.json"
    assert cli.main(["--data", str(tmp_path / "reader"),
                     "punch-invite", READER_ADDRESS,
                     str(out_path),
                     "--expect-inviter", "a" * 64]) == 2
    assert not out_path.exists()
    captured = capsys.readouterr()
    assert "--expect-inviter needs --reply-to" in captured.err
    assert "no inviter to expect" in captured.err


def test_expired_tampered_oversized_reply_to_write_nothing(
        tmp_path, capsys):
    expired, expired_path = received_invite(
        tmp_path, minutes=1, now=NOW, name="expired.json")
    fresh, fresh_path = received_invite(tmp_path)
    data = fresh.to_dict()
    data["address"] = READER_ADDRESS  # repointed after signing
    tampered_path = tmp_path / "tampered.json"
    tampered_path.write_text(json.dumps(data), encoding="utf-8")
    oversized_path = tmp_path / "oversized.json"
    oversized_path.write_bytes(b" " * (MAX_INVITE_BYTES + 1))
    for path in (expired_path, tampered_path, oversized_path,
                 tmp_path / "nope.json"):
        assert reply(tmp_path, path) == 1
        assert not (tmp_path / "counterpart.json").exists()
    captured = capsys.readouterr()
    assert "expired" in captured.err
    assert "signature does not verify" in captured.err
    assert "Refused punch invite" in captured.err
    assert fresh.token not in captured.out + captured.err
    assert expired.token not in captured.out + captured.err


def test_reply_to_same_file_as_output_refused(tmp_path, capsys):
    received, received_path = received_invite(tmp_path)
    before = received_path.read_bytes()
    assert cli.main(["--data", str(tmp_path / "reader"),
                     "punch-invite", READER_ADDRESS,
                     str(received_path),
                     "--reply-to", str(received_path),
                     "--force"]) == 2
    assert received_path.read_bytes() == before
    captured = capsys.readouterr()
    assert "must not be the received invite file" in captured.err
    assert received.token not in captured.out + captured.err


def test_plain_invite_still_defaults_to_60_minutes(tmp_path, capsys):
    out_path = tmp_path / "invite.json"
    before = int(time.time())
    assert cli.main(["--data", str(tmp_path / "shelf"),
                     "punch-invite", SERVER_ADDRESS,
                     str(out_path)]) == 0
    invite = parse_invite(out_path.read_bytes())
    assert before + 3600 <= invite.expires_at <= before + 3605
    captured = capsys.readouterr()
    assert "--reply-to" in captured.out  # next-step guidance
    assert invite.token not in captured.out + captured.err


# -- help ---------------------------------------------------------------------


def test_punch_invite_help_names_reply_to(capsys):
    with pytest.raises(SystemExit) as excinfo:
        cli.main(["punch-invite", "--help"])
    assert excinfo.value.code == 0
    out = " ".join(capsys.readouterr().out.split())
    assert "--reply-to" in out
    assert "--expect-inviter" in out
    assert "bearer" in out
    assert "never outlives" in out
    with pytest.raises(SystemExit) as excinfo:
        cli.main(["--help"])
    assert excinfo.value.code == 0
    out = " ".join(capsys.readouterr().out.split())
    assert "--reply-to" in out


# -- end to end over the fake datagram network --------------------------------


def test_counterpart_completes_rendezvous_with_no_hand_typed_address(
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
    # The serving operator invites; the reader answers with a
    # counterpart. From here neither side names a peer address
    # or a token: serve takes the counterpart, sync the original.
    server_invite_path = tmp_path / "server-invite.json"
    assert cli.main(["--data", shelf, "punch-invite",
                     f"127.0.0.1:{SERVER_PORT}",
                     str(server_invite_path)]) == 0
    server_invite = parse_invite(server_invite_path.read_bytes())
    reader_dir = tmp_path / "reader"
    counterpart_path = tmp_path / "counterpart.json"
    assert cli.main(["--data", str(reader_dir), "punch-invite",
                     f"127.0.0.1:{CLIENT_PORT}",
                     str(counterpart_path),
                     "--reply-to", str(server_invite_path),
                     "--expect-inviter",
                     server_invite.inviter]) == 0
    counterpart = parse_invite(counterpart_path.read_bytes())
    assert counterpart.token == server_invite.token
    capsys.readouterr()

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
             "--reader-invite", str(counterpart_path),
             "--expect-inviter", counterpart.inviter,
             "--local-port", str(SERVER_PORT),
             "--seconds", "30"])

    thread = threading.Thread(target=run_serve_cli, daemon=True)
    thread.start()
    try:
        assert cli.main(
            ["--data", str(reader_dir), "punch-sync",
             "--invite", str(server_invite_path),
             "--expect-inviter", server_invite.inviter,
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
    assert server_invite.token not in captured.out + captured.err
