"""Spam resistance, first slice: the local curator blocklist.

Catalog records were replicated from everyone with no way to refuse
a known spammer: their records filled the catalog, search, and —
through pinning — the disk, and this shelf re-served them onward.
These tests pin down the blocklist: refused at every ingest path,
purged when blocked, persisted fail-closed, and honest about what
it does not do (other curators, pinned bytes, new keys).
"""

import pytest

from cypherlibrary import Identity, Node, TrustList, normalize_curator_key
from cypherlibrary.bundle import export_bundle, import_bundle
from cypherlibrary.cli import main as cli_main


def spammer_with_junk(count=3):
    origin = Node("origin")
    identity = Identity.generate()
    records = [
        origin.add_work(
            f"junk {i} ".encode() * 20, identity, title=f"Junk {i}",
            format="txt", chunk_size=128,
        )
        for i in range(count)
    ]
    collection = origin.publish_collection(
        identity, "Junk shelf", [r.work_id for r in records])
    return origin, identity, records, collection


def test_blocked_curator_refused_at_sync_and_never_pinned():
    origin, identity, records, _collection = spammer_with_junk()
    shelf = Node("shelf")
    shelf.block_curator(identity.public_key_hex)
    report = shelf.sync_from(origin)
    assert report["records"] == 0
    assert report["collections"] == 0
    assert report["rejected"] == len(records) + 1
    assert shelf.records == {} and shelf.collections == {}
    assert shelf.pinned == set() and shelf.chunks == {}
    assert shelf.search("Junk") == []


def test_other_curator_for_same_work_still_syncs():
    origin, spammer, records, _collection = spammer_with_junk(1)
    honest = Identity.generate()
    origin.add_work(b"junk 0 " * 20, honest, title="Same bytes, honest",
                    format="txt", chunk_size=128)
    shelf = Node("shelf")
    shelf.block_curator(spammer.public_key_hex)
    shelf.sync_from(origin)
    assert [r.title for r in shelf.records.values()] == ["Same bytes, honest"]
    assert shelf.has_work(records[0].work_id)


def test_block_purges_held_records_but_keeps_pinned_bytes():
    origin, identity, records, _collection = spammer_with_junk()
    shelf = Node("shelf")
    shelf.sync_from(origin)
    assert len(shelf.records) == 3 and len(shelf.pinned) == 3
    report = shelf.block_curator(identity.public_key_hex)
    assert report["newly_blocked"] is True
    assert report["records_purged"] == 3
    assert report["collections_purged"] == 1
    assert shelf.records == {} and shelf.collections == {}
    assert shelf.search("Junk") == []
    # Bytes are hash-verified and may be worth keeping; unpin prunes.
    assert all(shelf.has_work(r.work_id) for r in records)
    # And the next sync does not bring the catalog back.
    shelf.sync_from(origin)
    assert shelf.records == {}


def test_block_drops_pending_no_remaining_record_vouches_for():
    origin, identity, records, _collection = spammer_with_junk(1)
    shelf = Node("shelf")
    import_bundle(shelf, export_bundle(origin))
    assert records[0].work_id in shelf.pending
    report = shelf.block_curator(identity.public_key_hex)
    assert report["pending_dropped"] == 1
    assert shelf.pending == {}


def test_bundle_import_refuses_blocked_curator_and_manifest():
    origin, identity, _records, _collection = spammer_with_junk(1)
    shelf = Node("shelf")
    shelf.block_curator(identity.public_key_hex)
    report = import_bundle(shelf, export_bundle(origin))
    assert report["records"] == 0 and report["collections"] == 0
    assert report["manifests"] == 0  # nobody left to vouch for it
    assert report["rejected"] >= 3
    assert shelf.records == {} and shelf.pending == {}


def test_block_persists_across_restarts_and_unblock_allows_again(tmp_path):
    origin, identity, _records, _collection = spammer_with_junk(1)
    shelf = Node("shelf", path=tmp_path)
    shelf.sync_from(origin)
    shelf.block_curator(identity.public_key_hex)
    reopened = Node("shelf", path=tmp_path)
    assert reopened.trust_list.is_blocked(identity.public_key_hex)
    assert reopened.records == {}
    reopened.sync_from(origin)
    assert reopened.records == {}
    assert reopened.unblock_curator(identity.public_key_hex) is True
    assert reopened.unblock_curator(identity.public_key_hex) is False
    reopened.sync_from(origin)
    assert len(reopened.records) == 1


def test_corrupt_trust_file_fails_closed(tmp_path):
    shelf = Node("shelf", path=tmp_path)
    shelf.block_curator(Identity.generate().public_key_hex)
    (tmp_path / "trust.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(ValueError, match="trust list"):
        Node("shelf", path=tmp_path)


def test_key_normalization_and_trust_list_validation():
    key = Identity.generate().public_key_hex
    assert normalize_curator_key("  " + key.upper() + " ") == key
    with pytest.raises(ValueError):
        normalize_curator_key("curator-0123456789ab")  # pseudonym, not key
    with pytest.raises(ValueError):
        normalize_curator_key("zz" * 32)
    with pytest.raises(ValueError):
        TrustList.from_dict({"blocklist": [key]})  # unknown field
    with pytest.raises(ValueError):
        TrustList.from_dict({"blocked": key})  # not a list
    with pytest.raises(ValueError):
        TrustList.from_dict({"blocked": ["not-a-key"]})
    trust = TrustList.from_dict({"blocked": [key.upper()]})
    assert trust.is_blocked(key) and trust.to_dict() == {"blocked": [key]}


def test_cli_trust_block_list_unblock_and_own_key_refusal(tmp_path, capsys):
    data = str(tmp_path)
    book = tmp_path / "book.txt"
    book.write_text("a small original text " * 10, encoding="utf-8")
    assert cli_main(["--data", data, "add", str(book),
                     "--title", "Mine"]) == 0
    capsys.readouterr()
    own_key = Identity.from_private_hex(
        (tmp_path / "curator.key").read_text(encoding="utf-8").strip()
    ).public_key_hex
    # Blocking your own key is refused, with the reason.
    assert cli_main(["--data", data, "trust", "block", own_key]) == 1
    assert "own curator key" in capsys.readouterr().err
    # A pseudonym is not a key.
    assert cli_main(["--data", data, "trust", "block",
                     "curator-0123456789ab"]) == 1
    capsys.readouterr()
    spammer = Identity.generate()
    assert cli_main(["--data", data, "trust", "block",
                     spammer.public_key_hex]) == 0
    assert "Blocked" in capsys.readouterr().out
    assert cli_main(["--data", data, "trust", "list"]) == 0
    assert spammer.public_key_hex in capsys.readouterr().out
    assert cli_main(["--data", data, "trust", "unblock",
                     spammer.public_key_hex]) == 0
    assert "Unblocked" in capsys.readouterr().out
    assert cli_main(["--data", data, "trust", "list"]) == 0
    assert "No curator is blocked" in capsys.readouterr().out
    # Search shows the curator key an operator would block.
    assert cli_main(["--data", data, "search", "Mine"]) == 0
    assert own_key in capsys.readouterr().out
