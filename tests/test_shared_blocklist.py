"""Spam resistance: shared signed blocklists, adopted by choice.

A local blocklist helps one shelf; every other operator had to meet
the same spammer and block them by hand. A signed blocklist file lets
an operator publish their list — but a hostile list applied blindly
is a censorship tool, so adoption is preview-first and explicit, the
signature proves only the publisher, and a list can never make a
shelf block its own key or the publisher's.
"""

import json
import time

import pytest

from cypherlibrary import Identity, Node
from cypherlibrary.cli import main as cli_main
from cypherlibrary.trust import (
    BlocklistError,
    parse_blocklist,
    sign_blocklist,
)


def shelf_with_spam():
    origin = Node("origin")
    spammer = Identity.generate()
    origin.add_work(b"junk " * 20, spammer, title="Junk", format="txt",
                    chunk_size=128)
    shelf = Node("shelf")
    shelf.sync_from(origin)
    assert len(shelf.records) == 1
    return origin, spammer, shelf


def test_signed_blocklist_round_trip_and_apply_purges():
    _origin, spammer, shelf = shelf_with_spam()
    publisher = Identity.generate()
    blocklist = parse_blocklist(json.dumps(
        sign_blocklist(publisher, [spammer.public_key_hex],
                       name="known spam").to_dict()))
    report = shelf.apply_blocklist(blocklist)
    assert report["newly_blocked"] == 1
    assert report["records_purged"] == 1
    assert shelf.records == {}
    assert shelf.trust_list.is_blocked(spammer.public_key_hex)
    # Applying again is counted, not an error.
    again = shelf.apply_blocklist(blocklist)
    assert again["newly_blocked"] == 0 and again["already_blocked"] == 1


def test_tampered_or_forged_list_refused_whole():
    publisher, victim = Identity.generate(), Identity.generate()
    data = sign_blocklist(publisher, []).to_dict()
    data["blocked"] = [victim.public_key_hex]  # added after signing
    with pytest.raises(BlocklistError):
        parse_blocklist(data)
    data = sign_blocklist(publisher, [victim.public_key_hex]).to_dict()
    data["publisher"] = Identity.generate().public_key_hex
    with pytest.raises(BlocklistError):
        parse_blocklist(data)


def test_hostile_list_shapes_refused():
    publisher = Identity.generate()
    good = sign_blocklist(publisher, []).to_dict()
    for mutate in (
        lambda d: d.update(format="other/1"),
        lambda d: d.update(extra="field"),
        lambda d: d.update(issued_at=int(time.time()) + 10 * 86_400),
        lambda d: d.update(issued_at=True),
        lambda d: d.update(name="x" * 121),
        lambda d: d.update(blocked=["curator-abcdef123456"]),
        lambda d: d.update(signature="zz"),
    ):
        data = dict(good)
        mutate(data)
        with pytest.raises(BlocklistError):
            parse_blocklist(data)
    with pytest.raises(BlocklistError):
        parse_blocklist(b"x" * (2 * 1024 * 1024 + 1))
    with pytest.raises(BlocklistError):
        parse_blocklist("not json")


def test_duplicate_keys_refused():
    publisher, spammer = Identity.generate(), Identity.generate()
    data = sign_blocklist(publisher, [spammer.public_key_hex]).to_dict()
    data["blocked"] = data["blocked"] * 2
    with pytest.raises(BlocklistError):
        parse_blocklist(data)


def test_list_never_blocks_own_or_publisher_key():
    publisher, own, spammer = (Identity.generate() for _ in range(3))
    blocklist = sign_blocklist(publisher, [
        publisher.public_key_hex, own.public_key_hex,
        spammer.public_key_hex])
    shelf = Node("shelf")
    report = shelf.apply_blocklist(blocklist,
                                   own_key=own.public_key_hex)
    assert report["newly_blocked"] == 1
    assert report["skipped_own"] == 1
    assert report["skipped_publisher"] == 1
    assert not shelf.trust_list.is_blocked(own.public_key_hex)
    assert not shelf.trust_list.is_blocked(publisher.public_key_hex)


def test_cli_export_preview_then_apply(tmp_path, capsys):
    spammer = Identity.generate()
    publisher_dir = tmp_path / "publisher"
    assert cli_main(["--data", str(publisher_dir), "trust", "block",
                     spammer.public_key_hex]) == 0
    list_file = tmp_path / "spam.json"
    assert cli_main(["--data", str(publisher_dir), "trust", "export",
                     str(list_file), "--name", "known spam"]) == 0
    shelf_dir = tmp_path / "shelf"
    # Preview blocks nothing.
    assert cli_main(["--data", str(shelf_dir), "trust", "import",
                     str(list_file)]) == 0
    out = capsys.readouterr().out
    assert "Preview only" in out and "1 new" in out
    assert cli_main(["--data", str(shelf_dir), "trust", "list"]) == 0
    assert "No curator is blocked" in capsys.readouterr().out
    # Apply blocks, and it persists across CLI invocations.
    assert cli_main(["--data", str(shelf_dir), "trust", "import",
                     str(list_file), "--apply"]) == 0
    assert "blocked 1 new" in capsys.readouterr().out
    assert cli_main(["--data", str(shelf_dir), "trust", "list"]) == 0
    assert spammer.public_key_hex in capsys.readouterr().out


def test_cli_import_refuses_tampered_file(tmp_path, capsys):
    publisher, victim = Identity.generate(), Identity.generate()
    data = sign_blocklist(publisher, []).to_dict()
    data["blocked"] = [victim.public_key_hex]
    list_file = tmp_path / "evil.json"
    list_file.write_text(json.dumps(data), encoding="utf-8")
    assert cli_main(["--data", str(tmp_path / "shelf"), "trust",
                     "import", str(list_file), "--apply"]) == 1
    assert "Refused" in capsys.readouterr().err
