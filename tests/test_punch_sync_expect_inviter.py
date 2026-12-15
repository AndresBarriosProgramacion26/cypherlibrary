"""punch-sync --expect-inviter: enforce the inviter at dial time.

punch-invite-check lets a reader verify who signed an invite,
but it is a separate, forgettable step: nothing stopped a
bearer invite from dialing whoever signed it when the reader
skipped the check. ``punch-sync --invite <file>
--expect-inviter KEY`` carries the same expectation into the
dialing command itself — full key or 8+ hex prefix,
case-insensitive, malformed refused before the file is read,
mismatch refused before any datagram, token never printed.
Without ``--invite`` there is no inviter, so the flag is a
usage error there. punch-serve carries the same flag only
with --reader-invite (the reader's invite naming the peer);
with its own --invite or a hand-typed peer there is no reader
inviter to expect (see test_punch_serve_reader_invite.py).
"""

from __future__ import annotations

import pytest

from cypherlibrary import Identity, cli
from cypherlibrary.punchinvite import create_invite, write_invite_file

ADDRESS = "203.0.113.9:40000"


def fresh_invite(tmp_path, identity=None):
    invite = create_invite(identity or Identity.generate(),
                           ADDRESS, minutes=60)
    path = tmp_path / "invite.json"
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
    raise AssertionError("a refused expectation must dial nothing")


# -- match: the sync proceeds, addressed and tokened by the invite --------


def test_expect_inviter_full_key_match_syncs(tmp_path, capsys,
                                             monkeypatch):
    invite, path = fresh_invite(tmp_path)
    seen = {}
    monkeypatch.setattr(cli, "run_punch_sync",
                        fake_sync_factory(seen))
    assert sync(tmp_path, "--invite", str(path),
                "--expect-inviter", invite.inviter) == 0
    assert seen["peer"] == ADDRESS
    assert seen["kwargs"]["token"] == invite.token
    captured = capsys.readouterr()
    assert f"expected inviter: matches {invite.inviter}" \
        in captured.out
    assert invite.token not in captured.out + captured.err


def test_expect_inviter_prefix_match_is_case_insensitive(
        tmp_path, capsys, monkeypatch):
    invite, path = fresh_invite(tmp_path)
    seen = {}
    monkeypatch.setattr(cli, "run_punch_sync",
                        fake_sync_factory(seen))
    assert sync(tmp_path, "--invite", str(path),
                "--expect-inviter",
                invite.inviter[:12].upper()) == 0
    assert seen["peer"] == ADDRESS
    captured = capsys.readouterr()
    assert f"matches {invite.inviter[:12]}" in captured.out
    assert invite.token not in captured.out + captured.err


# -- mismatch: refused before any datagram ----------------------------------


def test_expect_inviter_mismatch_dials_nothing(tmp_path, capsys,
                                               monkeypatch):
    invite, path = fresh_invite(tmp_path)
    other = Identity.generate().public_key_hex
    monkeypatch.setattr(cli, "run_punch_sync", must_not_dial)
    assert sync(tmp_path, "--invite", str(path),
                "--expect-inviter", other) == 1
    captured = capsys.readouterr()
    assert "Using punch invite" not in captured.out
    assert "mismatch" in captured.err
    assert other in captured.err          # what was expected
    assert invite.inviter in captured.err  # the full actual key
    assert "Refusing to punch-sync" in captured.err
    assert "No datagram was sent" in captured.err
    assert invite.token not in captured.out + captured.err


def test_expect_inviter_prefix_mismatch_dials_nothing(
        tmp_path, capsys, monkeypatch):
    invite, path = fresh_invite(tmp_path)
    wrong = ("0" if invite.inviter[0] != "0" else "1") \
        + invite.inviter[1:12]
    monkeypatch.setattr(cli, "run_punch_sync", must_not_dial)
    assert sync(tmp_path, "--invite", str(path),
                "--expect-inviter", wrong) == 1
    captured = capsys.readouterr()
    assert wrong in captured.err
    assert invite.inviter in captured.err
    assert invite.token not in captured.out + captured.err


# -- malformed: usage error before the file is read -------------------------


@pytest.mark.parametrize("expected", [
    "abc123",          # too short: under the 8-hex minimum
    "zzzzzzzz",        # not hex
    "ab cd1234",       # space inside
    "",                # given but empty
    "a" * 65,          # longer than a key
    "0x" + "a" * 10,   # 0x is not part of the convention
])
def test_malformed_expect_inviter_is_an_error(tmp_path, capsys,
                                              monkeypatch,
                                              expected):
    invite, path = fresh_invite(tmp_path)
    monkeypatch.setattr(cli, "run_punch_sync", must_not_dial)
    assert sync(tmp_path, "--invite", str(path),
                "--expect-inviter", expected) == 2
    captured = capsys.readouterr()
    assert "--expect-inviter" in captured.err
    assert "8+" in captured.err
    assert invite.token not in captured.out + captured.err


def test_malformed_expect_inviter_refused_before_reading_invite(
        tmp_path, capsys, monkeypatch):
    # A nonexistent invite plus a malformed expectation reports
    # the expectation, not the missing file: validation happens
    # before the file is read, so it can never be mistaken for
    # an invite problem (or a successful check).
    monkeypatch.setattr(cli, "run_punch_sync", must_not_dial)
    assert sync(tmp_path, "--invite",
                str(tmp_path / "nope.json"),
                "--expect-inviter", "abc123") == 2
    captured = capsys.readouterr()
    assert "--expect-inviter" in captured.err
    assert "Refused punch invite" not in captured.err


# -- without --invite there is no inviter to expect -------------------------


def test_expect_inviter_without_invite_is_refused(
        tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(cli, "run_punch_sync", must_not_dial)
    key = Identity.generate().public_key_hex
    # With a hand-typed peer, and with no peer at all.
    assert sync(tmp_path, ADDRESS,
                "--expect-inviter", key) == 2
    assert sync(tmp_path, "--expect-inviter", key) == 2
    err = capsys.readouterr().err
    assert "--expect-inviter needs --invite" in err


def test_expect_inviter_does_not_weaken_invite_conflicts(
        tmp_path, capsys, monkeypatch):
    # A matching expectation does not license overriding the
    # signed invite with a peer argument or --token.
    invite, path = fresh_invite(tmp_path)
    monkeypatch.setattr(cli, "run_punch_sync", must_not_dial)
    assert sync(tmp_path, ADDRESS, "--invite", str(path),
                "--expect-inviter", invite.inviter) == 1
    assert sync(tmp_path, "--invite", str(path),
                "--token", "some-token-123",
                "--expect-inviter", invite.inviter) == 1
    err = capsys.readouterr().err
    assert "silently overrides" in err
    assert invite.token not in err


def test_punch_serve_expect_inviter_needs_reader_invite(
        tmp_path, capsys, monkeypatch):
    # The flag exists on punch-serve only for the reader's
    # invite; beside a hand-typed peer there is no inviter,
    # so it is a usage error, not an unknown argument.
    monkeypatch.setattr(cli, "run_punch_serve", must_not_dial)
    assert cli.main(["--data", str(tmp_path / "shelf"),
                     "punch-serve", ADDRESS,
                     "--expect-inviter",
                     Identity.generate().public_key_hex]) == 2
    assert "--expect-inviter needs --reader-invite" \
        in capsys.readouterr().err
