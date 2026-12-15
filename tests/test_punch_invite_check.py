"""punch-invite-check: verify who signed an invite, dialing nothing.

Anyone can sign a punch invite with their own key, so the reader
needs a way to inspect one — inviter, address, window — and
compare the inviter key with the operator they expected *before*
punch-sync sends the first datagram. The check reuses the same
hostile-input refusal as punch-sync/punch-serve, opens or creates
no shelf, resolves nothing, and never prints the token.
"""

from __future__ import annotations

import json
import socket
import time

import pytest

from cypherlibrary import Identity, cli
from cypherlibrary.identity import pseudonym_for
from cypherlibrary.punchinvite import (
    MAX_INVITE_BYTES,
    create_invite,
    write_invite_file,
)

ADDRESS = "203.0.113.9:40000"


def fresh_invite(tmp_path, identity=None, **kwargs):
    kwargs.setdefault("minutes", 60)
    invite = create_invite(identity or Identity.generate(),
                           ADDRESS, **kwargs)
    path = tmp_path / "invite.json"
    write_invite_file(path, invite)
    return invite, path


def check(tmp_path, path, *extra):
    return cli.main(["--data", str(tmp_path / "shelf"),
                     "punch-invite-check", str(path), *extra])


# -- the valid invite -------------------------------------------------------


def test_valid_invite_reports_fields_warnings_and_no_token(
        tmp_path, capsys):
    identity = Identity.generate()
    invite, path = fresh_invite(
        tmp_path, identity, note="for the reading group")
    assert check(tmp_path, path) == 0
    captured = capsys.readouterr()
    out = captured.out
    assert captured.err == ""
    assert "Punch invite OK" in out
    assert pseudonym_for(invite.inviter) in out
    assert invite.inviter in out
    assert ADDRESS in out
    assert "issued:" in out and "UTC" in out
    assert "expires:" in out
    assert "remaining" in out
    assert "seconds)" in out
    assert "note: for the reading group" in out
    # The three warnings: signature scope, bearer credential,
    # and that checking itself touched no network.
    assert "anyone can sign an invite with their own key" in out
    assert "compare that key with the operator you expected" in out
    assert "bearer credential until it expires" in out
    assert "anyone holding the file can sync" in out
    assert "keep it private" in out
    assert "dialed and resolved nothing" in out
    assert "token is not printed" in out
    assert invite.token not in out + captured.err
    # Inspecting creates no node state and no curator key.
    assert not (tmp_path / "shelf").exists()


def test_valid_invite_without_note_prints_no_note_line(
        tmp_path, capsys):
    invite, path = fresh_invite(tmp_path)
    assert check(tmp_path, path) == 0
    out = capsys.readouterr().out
    assert "note:" not in out
    assert invite.token not in out


def test_check_dials_and_resolves_nothing(tmp_path, capsys,
                                           monkeypatch):
    # An unresolvable hostname still checks fine: the address is
    # shape-checked only, never looked up. Socket use of any kind
    # during the check is a failure, not a fallback.
    invite = create_invite(Identity.generate(),
                           "nonexistent.invalid:40000", minutes=60)
    path = tmp_path / "invite.json"
    write_invite_file(path, invite)

    def must_not_run(*args, **kwargs):
        raise AssertionError("punch-invite-check must not dial")

    monkeypatch.setattr(socket, "socket", must_not_run)
    monkeypatch.setattr(socket, "getaddrinfo", must_not_run)
    monkeypatch.setattr(socket, "gethostbyname", must_not_run)
    assert check(tmp_path, path) == 0
    out = capsys.readouterr().out
    assert "nonexistent.invalid:40000" in out
    assert invite.token not in out
    assert not (tmp_path / "shelf").exists()


# -- --expect-inviter -------------------------------------------------------


def test_expect_inviter_full_key_and_prefix_match(tmp_path, capsys):
    invite, path = fresh_invite(tmp_path)
    assert check(tmp_path, path,
                 "--expect-inviter", invite.inviter) == 0
    out = capsys.readouterr().out
    assert f"expected inviter: matches {invite.inviter}" in out
    assert invite.token not in out
    # Prefix, case-insensitive, as with search --curator.
    assert check(tmp_path, path, "--expect-inviter",
                 invite.inviter[:12].upper()) == 0
    out = capsys.readouterr().out
    assert f"matches {invite.inviter[:12]}" in out
    assert invite.token not in out


def test_expect_inviter_mismatch_is_refused_not_ok(tmp_path, capsys):
    invite, path = fresh_invite(tmp_path)
    other = Identity.generate().public_key_hex
    assert check(tmp_path, path, "--expect-inviter", other) == 1
    captured = capsys.readouterr()
    assert "OK" not in captured.out
    assert "mismatch" in captured.err
    assert other in captured.err          # what was expected
    assert invite.inviter in captured.err  # the full actual key
    assert "NOT ok" in captured.err
    assert invite.token not in captured.out + captured.err


def test_expect_inviter_prefix_mismatch_is_refused(tmp_path, capsys):
    invite, path = fresh_invite(tmp_path)
    # A well-formed prefix that is not the inviter's.
    wrong = ("0" if invite.inviter[0] != "0" else "1") \
        + invite.inviter[1:12]
    assert check(tmp_path, path, "--expect-inviter", wrong) == 1
    captured = capsys.readouterr()
    assert "OK" not in captured.out
    assert wrong in captured.err
    assert invite.inviter in captured.err
    assert invite.token not in captured.out + captured.err


@pytest.mark.parametrize("expected", [
    "abc123",          # too short: under the 8-hex minimum
    "zzzzzzzz",        # not hex
    "ab cd1234",       # space inside
    "",                # given but empty
    "a" * 65,          # longer than a key
    "0x" + "a" * 10,   # 0x is not part of the convention
])
def test_malformed_expect_inviter_is_an_error(tmp_path, capsys,
                                              expected):
    invite, path = fresh_invite(tmp_path)
    assert check(tmp_path, path,
                 "--expect-inviter", expected) == 2
    captured = capsys.readouterr()
    assert "OK" not in captured.out
    assert "--expect-inviter" in captured.err
    assert "8+" in captured.err
    assert invite.token not in captured.out + captured.err


# -- hostile invites: same refusal as punch-sync ----------------------------


def test_tampered_and_expired_invites_refused(tmp_path, capsys):
    fresh = create_invite(Identity.generate(), ADDRESS, minutes=60)
    data = fresh.to_dict()
    data["address"] = "198.51.100.7:40000"  # repointed after signing
    tampered_path = tmp_path / "tampered.json"
    tampered_path.write_text(json.dumps(data), encoding="utf-8")

    expired = create_invite(Identity.generate(), ADDRESS,
                            minutes=1, now=int(time.time()) - 3600)
    expired_path = tmp_path / "expired.json"
    write_invite_file(expired_path, expired)

    future = create_invite(Identity.generate(), ADDRESS,
                           minutes=60, now=int(time.time()) + 3600)
    future_path = tmp_path / "future.json"
    write_invite_file(future_path, future)

    oversized_path = tmp_path / "oversized.json"
    oversized_path.write_bytes(b"{" + b" " * MAX_INVITE_BYTES + b"}")

    for path in (tampered_path, expired_path, future_path,
                 oversized_path):
        assert check(tmp_path, path) == 1
    captured = capsys.readouterr()
    assert "OK" not in captured.out
    assert "signature does not verify" in captured.err
    assert "expired" in captured.err
    assert "future-dated" in captured.err
    assert "too large" in captured.err
    for invite in (fresh, expired, future):
        assert invite.token not in captured.out + captured.err
    assert not (tmp_path / "shelf").exists()


def test_missing_invite_file_refused(tmp_path, capsys):
    assert check(tmp_path, tmp_path / "nope.json") == 1
    captured = capsys.readouterr()
    assert "OK" not in captured.out
    assert "Refused punch invite" in captured.err


def test_hostile_note_never_reaches_the_terminal(tmp_path, capsys):
    # A note carrying terminal escapes is refused whole by the
    # parser; the escape sequence must not appear in any output.
    invite = create_invite(Identity.generate(), ADDRESS,
                           minutes=60, note="reading group")
    data = invite.to_dict()
    data["note"] = "esc\x1b[31mred"
    path = tmp_path / "hostile.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    assert check(tmp_path, path) == 1
    captured = capsys.readouterr()
    assert "\x1b" not in captured.out + captured.err
    assert "note" in captured.err
    assert invite.token not in captured.out + captured.err


def test_note_is_printed_through_the_printable_filter(
        tmp_path, capsys):
    # Markup-shaped notes are ordinary text on a terminal; they
    # print as written (via _printable, defense in depth) and
    # change nothing about the verdict.
    invite, path = fresh_invite(
        tmp_path, note="<b>reading</b> & friends")
    assert check(tmp_path, path) == 0
    out = capsys.readouterr().out
    assert "note: <b>reading</b> & friends" in out
    assert invite.token not in out
