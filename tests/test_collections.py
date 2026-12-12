"""Signed collection updates: versioned series with history.

A curator corrects a list by signing the next version in the same
series. Shelves keep every version, follow the highest, and a
replayed old version never rolls a list back. Two different signed
collections at the same highest version are a fork: reported, with
no winner invented.
"""

import json

import pytest

from cypherlibrary import Identity, Node, PinPolicy
from cypherlibrary.catalog import Collection
from cypherlibrary.cli import main
from cypherlibrary.identity import verify_signature
from cypherlibrary.reader import Reader


def shelf_with_works():
    node = Node("origin")
    identity = Identity.generate()
    one = node.add_work(b"one", identity, title="One")
    two = node.add_work(b"two", identity, title="Two")
    return node, identity, one, two


def legacy_collection(identity, work_ids):
    """A collection as signed before versioning existed: the payload
    has no series/version/previous fields at all."""
    collection = Collection(name="Old list", work_ids=list(work_ids),
                            created_at=1_700_000_000)
    collection.curator = identity.public_key_hex
    payload = {
        "name": collection.name,
        "description": "",
        "work_ids": list(work_ids),
        "curator": collection.curator,
        "created_at": collection.created_at,
    }
    canonical = json.dumps(
        payload, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False).encode("utf-8")
    collection.signature = identity.sign(canonical).hex()
    assert verify_signature(
        collection.curator, canonical,
        bytes.fromhex(collection.signature))
    return collection


def test_publish_starts_series_and_update_succeeds_it():
    node, identity, one, two = shelf_with_works()
    v1 = node.publish_collection(identity, "Starter", [one.work_id])
    assert v1.version == 1 and v1.series.startswith("cl1ser-")
    assert v1.previous == "" and v1.verify()
    v2 = node.update_collection(identity, v1.series, add=[two.work_id])
    assert v2.version == 2 and v2.series == v1.series
    assert v2.previous == v1.collection_id and v2.verify()
    assert v2.work_ids == [one.work_id, two.work_id]
    assert [c.version for c in node.collection_history(
        identity.public_key_hex, v1.series)] == [1, 2]
    assert node.current_collections() == [v2]
    assert node.find_collection(v1.series) == v2
    # Updating by a stale version's ID still lands on top of v2.
    v3 = node.update_collection(
        identity, v1.collection_id, remove=[one.work_id],
        name="Starter, revised")
    assert v3.version == 3 and v3.previous == v2.collection_id
    assert v3.work_ids == [two.work_id] and v3.name == "Starter, revised"


def test_replayed_old_version_never_rolls_back():
    origin, identity, one, two = shelf_with_works()
    v1 = origin.publish_collection(identity, "Starter", [one.work_id])
    v2 = origin.update_collection(identity, v1.series, add=[two.work_id])
    shelf = Node("shelf")
    assert shelf.add_collection(v2)  # newest arrives first
    assert shelf.add_collection(v1)  # replay of the old version
    assert shelf.current_collections() == [v2]
    assert len(shelf.collections) == 2  # history kept, not current


def test_only_the_signing_key_can_update():
    node, identity, one, _two = shelf_with_works()
    v1 = node.publish_collection(identity, "Starter", [one.work_id])
    with pytest.raises(ValueError, match="only the curator key"):
        node.update_collection(Identity.generate(), v1.series, add=[])
    # Another key copying the series string signs its own list; it
    # does not become a version of the original.
    impostor = Identity.generate()
    copy = Collection(name="Starter", work_ids=[], series=v1.series,
                      version=99, previous=v1.collection_id)
    copy.sign_with(impostor)
    assert node.add_collection(copy)
    # Bare series is now ambiguous; the original is untouched, the
    # owner can still update by series, and followers of the
    # original's follow ID never select the copy's works.
    assert node.find_collection(v1.series) is None
    assert node.find_collection(v1.collection_id).version == 1
    node.set_pin_policy(PinPolicy(collections=[v1.follow_id]))
    assert node._selected_collection_works() == {one.work_id}
    v2 = node.update_collection(identity, v1.series, add=[])
    assert v2.version == 2


def test_fork_has_no_current_and_policy_selects_nothing():
    origin, identity, one, two = shelf_with_works()
    v1 = origin.publish_collection(identity, "Starter", [one.work_id])
    # The same key signs two different v2s (two machines, or stolen).
    left = Collection(name="Starter", work_ids=[one.work_id],
                      series=v1.series, version=2,
                      previous=v1.collection_id)
    left.sign_with(identity)
    right = Collection(name="Starter", work_ids=[two.work_id],
                       series=v1.series, version=2,
                       previous=v1.collection_id)
    right.sign_with(identity)
    shelf = Node("shelf", pin_policy=PinPolicy(collections=[v1.follow_id]))
    for collection in (v1, left, right):
        assert shelf.add_collection(collection)
    assert shelf.current_collections() == []
    assert len(shelf.collection_forks()) == 1
    assert shelf.find_collection(v1.series) is None
    assert shelf._selected_collection_works() == set()
    with pytest.raises(ValueError, match="forked"):
        shelf.update_collection(identity, v1.series, add=[])
    # An exact version ID in the policy still pins that version.
    shelf.set_pin_policy(PinPolicy(collections=[left.collection_id]))
    assert shelf._selected_collection_works() == {one.work_id}


def test_series_policy_follows_updates_on_sync():
    origin, identity, one, two = shelf_with_works()
    v1 = origin.publish_collection(identity, "Starter", [one.work_id])
    shelf = Node("shelf", pin_policy=PinPolicy(collections=[v1.follow_id]))
    shelf.sync_from(origin)
    assert one.work_id in shelf.pinned and two.work_id not in shelf.pinned
    origin.update_collection(
        identity, v1.series, add=[two.work_id], remove=[one.work_id])
    shelf.sync_from(origin)
    assert two.work_id in shelf.pinned
    # Already pinned stays pinned (policy governs future syncs);
    # what changed is that v2 no longer selects the dropped work.
    assert shelf._selected_collection_works() == {two.work_id}


def test_legacy_collection_verifies_and_can_be_succeeded():
    node, identity, one, two = shelf_with_works()
    legacy = legacy_collection(identity, [one.work_id])
    assert legacy.verify() and not legacy.is_versioned
    restored = Collection.from_dict(legacy.to_dict())
    assert restored.verify()
    assert restored.collection_id == legacy.collection_id
    assert node.add_collection(legacy)
    assert legacy in node.current_collections()
    v1 = node.update_collection(identity, legacy.collection_id,
                                add=[two.work_id])
    assert v1.version == 1 and v1.previous == legacy.collection_id
    assert v1.series and v1.verify()
    assert node.current_collections() == [legacy, v1] or \
        set(node.current_collections()) == {legacy, v1}


def test_structurally_bad_versions_refused():
    _node, identity, one, _two = shelf_with_works()
    shelf = Node("shelf")
    bad = [
        Collection(name="x", work_ids=[one.work_id], series="nope",
                   version=1),
        Collection(name="x", work_ids=[one.work_id],
                   series="cl1ser-" + "0" * 32, version=0),
        Collection(name="x", work_ids=[one.work_id],
                   series="cl1ser-" + "0" * 32, version=2,
                   previous=""),  # v2 must name what it replaces
        Collection(name="x", work_ids=[one.work_id],
                   series="cl1ser-" + "0" * 32, version=10**9,
                   previous="cl1col-" + "0" * 64),
        Collection(name="x", work_ids=[one.work_id], version=3),
    ]
    for collection in bad:
        collection.curator = identity.public_key_hex
        collection.created_at = 1_700_000_000
        # Sign honestly; structure alone must refuse them.
        from cypherlibrary.catalog import _canonical
        collection.signature = identity.sign(
            _canonical(collection.unsigned_payload())).hex()
        assert not collection.verify()
        assert shelf.add_collection(collection) is False
    assert shelf.collections == {}


def test_tampering_with_version_breaks_signature():
    node, identity, one, _two = shelf_with_works()
    v1 = node.publish_collection(identity, "Starter", [one.work_id])
    v1.version = 500  # claim to be far newer than signed
    assert not v1.verify()


def test_reader_shows_current_history_and_fork():
    node, identity, one, two = shelf_with_works()
    v1 = node.publish_collection(identity, "Starter", [one.work_id])
    v2 = node.update_collection(identity, v1.series, add=[two.work_id])
    reader = Reader(node)
    listing = reader.collections_page().decode()
    assert listing.count("Starter") == 1 and "version 2" in listing
    old_page = reader.collection_page(v1.collection_id).decode()
    assert "older version" in old_page and "History:" in old_page
    assert v1.series in old_page
    # Fork the series and the listing flags it instead of choosing.
    rival = Collection(name="Starter", work_ids=[],
                       series=v1.series, version=2,
                       previous=v1.collection_id)
    rival.sign_with(identity)
    node.add_collection(rival)
    listing = reader.collections_page().decode()
    assert "forked" in listing
    assert "forked" in reader.collection_page(v2.collection_id).decode()


def test_cli_publish_list_update(tmp_path, capsys):
    data = str(tmp_path / "shelf")
    book = tmp_path / "book.txt"
    book.write_text("an original text", encoding="utf-8")
    assert main(["--data", data, "add", str(book),
                 "--title", "Book"]) == 0
    out = capsys.readouterr().out
    work_id = next(
        token for token in out.replace(":", " ").split()
        if token.startswith("cl1-"))
    assert main(["--data", data, "collection", "publish",
                 "--name", "Starter", work_id]) == 0
    out = capsys.readouterr().out
    series = next(
        token for token in out.split() if token.startswith("cl1ser-"))
    assert main(["--data", data, "collection", "list"]) == 0
    out = capsys.readouterr().out
    assert "Starter (v1" in out and series in out
    assert main(["--data", data, "collection", "update", series,
                 "--remove", work_id]) == 0
    out = capsys.readouterr().out
    assert "to v2 (0 work(s))" in out
    assert main(["--data", data, "collection", "update", series]) == 1
    assert main(["--data", data, "collection", "update",
                 "cl1ser-" + "0" * 32, "--add", work_id]) == 1
