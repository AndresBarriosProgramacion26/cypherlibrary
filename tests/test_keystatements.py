"""Curator key revocation and rotation: the key's signed word on itself.

A leaked curator key could publish as that curator forever; each
shelf operator's only defence was a hand-typed local blocklist.
These tests pin down signed key statements: revocation purges and
refuses everything the key signed and is terminal, rotation keeps
earlier material and refuses later-dated material, statements gossip
on sync (in-process and HTTP) and in bundles, apply before the
records travelling with them, persist fail-closed, and stay honest
about their limits (whoever holds the key can sign one).
"""

import json
import time

import pytest

from cypherlibrary import (
    CatalogRecord,
    Identity,
    KeyStatement,
    Node,
    revoke_statement,
    rotate_statement,
    serve_in_thread,
)
from cypherlibrary.bundle import export_bundle, import_bundle
from cypherlibrary.cli import main as cli_main
from cypherlibrary.reader import Reader
from cypherlibrary.work import work_id_for

NOW = int(time.time())


def make_record(identity, title, created_at):
    record = CatalogRecord(
        work_id=work_id_for(title.encode()), title=title,
        created_at=created_at,
    )
    return record.sign_with(identity)


def test_statement_signs_verifies_and_rejects_tampering():
    identity, successor = Identity.generate(), Identity.generate()
    statement = rotate_statement(
        identity, successor.public_key_hex, reason="routine", issued_at=NOW)
    assert statement.verify()
    assert statement.curator == identity.public_key_hex
    statement.reason = "forged reason"
    assert not statement.verify()


def test_statement_structural_validation():
    identity, successor = Identity.generate(), Identity.generate()
    # Rotation without a successor, successor == self, unknown kind,
    # oversized reason: all refused even when signed.
    assert not rotate_statement(identity, "", issued_at=NOW).verify()
    assert not rotate_statement(
        identity, identity.public_key_hex, issued_at=NOW).verify()
    bogus = KeyStatement(kind="abdicate", issued_at=NOW).sign_with(identity)
    assert not bogus.verify()
    assert not revoke_statement(
        identity, reason="x" * 501, issued_at=NOW).verify()
    assert revoke_statement(
        identity, successor=successor.public_key_hex,
        reason="leaked", issued_at=NOW).verify()


def test_revocation_purges_refuses_and_keeps_pinned_bytes():
    curator, honest = Identity.generate(), Identity.generate()
    origin = Node("origin")
    origin.add_work(b"shared bytes", curator, title="By curator",
                    format="txt")
    origin.add_work(b"shared bytes", honest, title="By honest",
                    format="txt")
    collection = origin.publish_collection(
        curator, "Curator shelf", [work_id_for(b"shared bytes")])
    shelf = Node("shelf")
    shelf.sync_from(origin)
    assert len(shelf.records) == 2 and len(shelf.collections) == 1

    report = shelf.add_key_statement(
        revoke_statement(curator, reason="key leaked", issued_at=NOW))
    assert report["accepted"]
    assert report["records_purged"] == 1
    assert report["collections_purged"] == 1
    # The honest curator's record and the pinned bytes survive.
    assert [r.title for r in shelf.records.values()] == ["By honest"]
    assert shelf.has_work(work_id_for(b"shared bytes"))
    assert shelf.search("By curator") == []
    # And later syncs refuse the revoked key's material outright.
    again = shelf.sync_from(origin)
    assert again["records"] == 0 and again["rejected"] >= 2
    assert [r.title for r in shelf.records.values()] == ["By honest"]
    assert collection.collection_id not in shelf.collections


def test_revocation_is_terminal_and_replay_cannot_roll_back():
    curator, successor = Identity.generate(), Identity.generate()
    shelf = Node("shelf")
    assert shelf.add_key_statement(
        revoke_statement(curator, issued_at=NOW))["accepted"]
    # A fresher rotation must not rotate a revoked key back to life.
    assert not shelf.add_key_statement(rotate_statement(
        curator, successor.public_key_hex, issued_at=NOW + 3600))["accepted"]
    assert shelf.key_statement_for(curator.public_key_hex).kind == "revoke"
    # A newer revocation may still add successor information.
    assert shelf.add_key_statement(revoke_statement(
        curator, successor=successor.public_key_hex,
        issued_at=NOW + 7200))["accepted"]
    held = shelf.key_statement_for(curator.public_key_hex)
    assert held.successor == successor.public_key_hex
    # An older replay changes nothing.
    assert not shelf.add_key_statement(
        revoke_statement(curator, issued_at=NOW))["accepted"]


def test_rotation_keeps_earlier_material_refuses_later_dated():
    curator, successor = Identity.generate(), Identity.generate()
    shelf = Node("shelf")
    early = make_record(curator, "Early work", NOW - 3600)
    late = make_record(curator, "Late work", NOW + 3600)
    assert shelf.add_record(early) and shelf.add_record(late)

    report = shelf.add_key_statement(rotate_statement(
        curator, successor.public_key_hex, issued_at=NOW))
    assert report["accepted"] and report["records_purged"] == 1
    assert [r.title for r in shelf.records.values()] == ["Early work"]
    # Later-dated material from the old key is refused at ingest;
    # earlier-dated material (a shelf learning history late) is not.
    assert not shelf.add_record(make_record(curator, "Later still", NOW + 60))
    assert shelf.add_record(make_record(curator, "Old catalogue", NOW - 60))
    # The successor signs freely.
    assert shelf.add_record(make_record(successor, "Successor work", NOW + 60))


def test_stale_rotation_does_not_replace_newer_and_revoke_wins():
    curator = Identity.generate()
    first, second = Identity.generate(), Identity.generate()
    shelf = Node("shelf")
    assert shelf.add_key_statement(rotate_statement(
        curator, second.public_key_hex, issued_at=NOW))["accepted"]
    assert not shelf.add_key_statement(rotate_statement(
        curator, first.public_key_hex, issued_at=NOW - 3600))["accepted"]
    assert shelf.key_statement_for(
        curator.public_key_hex).successor == second.public_key_hex
    # Even an older-dated revocation kills a rotated-away key.
    assert shelf.add_key_statement(
        revoke_statement(curator, issued_at=NOW - 7200))["accepted"]
    assert shelf.key_statement_for(curator.public_key_hex).kind == "revoke"


def test_future_dated_and_forged_statements_refused():
    curator, successor = Identity.generate(), Identity.generate()
    shelf = Node("shelf")
    future = revoke_statement(curator, issued_at=NOW + 10 * 86_400)
    assert future.verify()  # signature fine; ingest still refuses it
    assert not shelf.add_key_statement(future)["accepted"]
    forged = rotate_statement(curator, successor.public_key_hex, issued_at=NOW)
    forged.successor = Identity.generate().public_key_hex
    assert not shelf.add_key_statement(forged)["accepted"]
    assert shelf.key_statements == {}


def test_statements_gossip_on_sync_and_apply_before_records():
    curator = Identity.generate()
    origin = Node("origin")
    origin.add_work(b"junk after leak", curator, title="Junk", format="txt")
    witness = Node("witness")
    witness.add_key_statement(revoke_statement(curator, issued_at=NOW))
    shelf = Node("shelf")
    # One round carrying both the junk and the revocation: the junk
    # is refused, never pinned, not ingested-then-purged.
    report = shelf.sync_from_many([origin, witness])
    assert report["key_statements"] == 1
    assert report["records"] == 0 and report["rejected"] == 1
    assert shelf.records == {} and shelf.pinned == set()
    # And the shelf now gossips the revocation onward itself.
    next_shelf = Node("next")
    next_shelf.sync_from(shelf)
    assert next_shelf.key_statement_for(curator.public_key_hex) is not None


def test_statements_gossip_over_http():
    curator = Identity.generate()
    origin = Node("origin")
    origin.add_work(b"leaked key junk", curator, title="Junk", format="txt")
    origin.add_key_statement(revoke_statement(curator, issued_at=NOW))
    server, url = serve_in_thread(origin)
    try:
        shelf = Node("shelf")
        report = shelf.sync_from_url(url)
    finally:
        server.shutdown()
    assert report["key_statements"] == 1
    assert shelf.records == {} and shelf.pinned == set()


def test_bundle_carries_statements_and_applies_them_first():
    curator = Identity.generate()
    origin = Node("origin")
    origin.add_work(b"bundle junk", curator, title="Junk", format="txt")
    payload = json.loads(export_bundle(origin))
    # A bundle assembled by hand carrying both the records and the
    # revocation: import must refuse the records.
    payload["key_statements"] = [
        revoke_statement(curator, issued_at=NOW).to_dict()]
    shelf = Node("shelf")
    report = import_bundle(shelf, json.dumps(payload).encode())
    assert report["key_statements"] == 1
    assert report["records"] == 0 and report["rejected"] >= 1
    assert shelf.records == {}
    # Re-importing the same bundle counts duplicates, changes nothing.
    again = import_bundle(shelf, json.dumps(payload).encode())
    assert again["duplicates"] == 1 and again["key_statements"] == 0
    # An honest export from a shelf that learned the revocation
    # carries the statement onward.
    exported = json.loads(export_bundle(shelf))
    assert len(exported["key_statements"]) == 1
    fresh = Node("fresh")
    assert import_bundle(fresh, export_bundle(shelf))["key_statements"] == 1


def test_statements_persist_and_corrupt_file_fails_closed(tmp_path):
    curator = Identity.generate()
    shelf = Node("shelf", path=tmp_path)
    shelf.add_work(b"before leak", curator, title="Mine", format="txt")
    shelf.add_key_statement(revoke_statement(curator, issued_at=NOW))
    reloaded = Node("shelf", path=tmp_path)
    assert reloaded.key_statement_for(curator.public_key_hex) is not None
    assert reloaded.records == {}
    assert reloaded.stats()["revoked_curators"] == 1
    (tmp_path / "key_statements.json").write_text("{ not json")
    with pytest.raises(ValueError, match="key statements"):
        Node("shelf", path=tmp_path)


def test_statement_cap_never_crowds_out_known_curator(monkeypatch):
    monkeypatch.setattr(
        "cypherlibrary.node.MAX_KNOWN_KEY_STATEMENTS", 2)
    shelf = Node("shelf")
    known = Identity.generate()
    shelf.add_record(make_record(known, "Known work", NOW - 60))
    for _ in range(2):
        stranger = Identity.generate()
        assert shelf.add_key_statement(
            revoke_statement(stranger, issued_at=NOW))["accepted"]
    # Cap reached: a stranger's statement is refused, but the
    # revocation of a curator this shelf actually holds material
    # from still gets in.
    assert not shelf.add_key_statement(
        revoke_statement(Identity.generate(), issued_at=NOW))["accepted"]
    assert shelf.add_key_statement(
        revoke_statement(known, issued_at=NOW))["accepted"]
    assert shelf.records == {}


def test_signing_with_dead_key_refused():
    curator, successor = Identity.generate(), Identity.generate()
    shelf = Node("shelf")
    shelf.add_key_statement(rotate_statement(
        curator, successor.public_key_hex, issued_at=NOW))
    with pytest.raises(ValueError, match="rotated away"):
        shelf.add_work(b"new book", curator, title="New", format="txt")
    record = shelf.add_work(b"new book", successor, title="New", format="txt")
    assert record.curator == successor.public_key_hex


def test_reader_curator_page_shows_revocation_and_successor():
    curator, successor = Identity.generate(), Identity.generate()
    shelf = Node("shelf")
    shelf.add_work(b"some book", curator, title="Some", format="txt")
    shelf.add_key_statement(revoke_statement(
        curator, successor=successor.public_key_hex,
        reason="<script>alert(1)</script>", issued_at=NOW))
    page = Reader(shelf).curator_page(curator.public_key_hex)
    assert page is not None  # page survives the purge of its records
    text = page.decode()
    assert "revoked" in text
    assert successor.pseudonym in text
    assert "<script>alert(1)</script>" not in text  # reason escaped


def test_cli_key_rotate_revoke_and_terminal_refusal(tmp_path, capsys):
    data = str(tmp_path / "shelf")
    book = tmp_path / "book.txt"
    book.write_text("a small book")
    # No curator key yet: nothing to revoke, and status says so.
    assert cli_main(["--data", data, "key", "status"]) == 0
    assert cli_main(["--data", data, "key", "revoke"]) == 1
    assert cli_main(["--data", data, "add", str(book),
                     "--title", "Mine"]) == 0
    successor = Identity.generate()
    assert cli_main(["--data", data, "key", "rotate",
                     successor.public_key_hex,
                     "--reason", "routine"]) == 0
    out = capsys.readouterr().out
    assert "rotated away" in out and successor.pseudonym in out
    assert cli_main(["--data", data, "key", "status"]) == 0
    assert "rotated away" in capsys.readouterr().out
    # Signing with the rotated-away key is refused, clearly.
    assert cli_main(["--data", data, "add", str(book),
                     "--title", "Nope"]) == 1
    assert "rotated away" in capsys.readouterr().err
    # Revoke outright, then rotation back is refused as terminal.
    assert cli_main(["--data", data, "key", "revoke",
                     "--successor", successor.public_key_hex]) == 0
    assert cli_main(["--data", data, "key", "rotate",
                     Identity.generate().public_key_hex]) == 1
    assert "terminal" in capsys.readouterr().err
    assert cli_main(["--data", data, "key", "list"]) == 0
    assert "REVOKED" in capsys.readouterr().out
