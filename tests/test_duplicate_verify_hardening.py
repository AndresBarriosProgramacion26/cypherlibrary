"""Already-held signed material is not verified again.

Every sync re-offers the peer's whole catalog, and ingest verified
each record twice -- once in the sync loop and again inside
``add_record`` -- including records the shelf already held.
Reproduced: re-syncing 50 already-held records cost 100 signature
verifications (~4.3 s with the pure-Python fallback, where one
verification is ~28 ms), so a 100,000-record catalog re-sync was
hours of CPU for zero new material, and a hostile peer could make
a shelf pay it on every round. The same shape held for collections,
key statements, peer announcements, holder statements, and bundle
re-import.

Fix: an exact duplicate (every field, signature included) of
material already held is recognised without verification -- the
held copy was verified when first accepted -- and stale replays of
statements/announcements are refused before verification, since
they are refused either way. A same-ID record with a different
signature is *not* a duplicate and is still verified and rejected.
New material is verified exactly once per sync.
"""

import copy

import pytest

from cypherlibrary import Identity, Node, announce, export_bundle, import_bundle
from cypherlibrary.catalog import CatalogRecord, Collection
from cypherlibrary.holders import HolderStatement
from cypherlibrary.keystatements import KeyStatement, revoke_statement
from cypherlibrary.peers import PeerAnnouncement

SIGNED = (CatalogRecord, Collection, KeyStatement, PeerAnnouncement,
          HolderStatement)


@pytest.fixture
def verify_counter(monkeypatch):
    counts = {cls.__name__: 0 for cls in SIGNED}
    for cls in SIGNED:
        original = cls.verify

        def counting(self, _cls=cls, _original=original):
            counts[_cls.__name__] += 1
            return _original(self)

        monkeypatch.setattr(cls, "verify", counting)
    return counts


def origin_with(count=5):
    origin = Node("origin")
    identity = Identity.generate()
    for i in range(count):
        origin.add_work(f"Work {i} ".encode() * 10, identity,
                        title=f"Work {i}", format="txt", chunk_size=128)
    return origin, identity


def test_resync_of_held_records_verifies_nothing(verify_counter):
    origin, _ = origin_with()
    shelf = Node("shelf")
    shelf.sync_from(origin)
    for key in verify_counter:
        verify_counter[key] = 0
    report = shelf.sync_from(origin)
    assert report["records"] == 0 and report["rejected"] == 0
    assert len(shelf.pinned) == 5
    assert verify_counter["CatalogRecord"] == 0


def test_new_records_are_verified_exactly_once(verify_counter):
    origin, identity = origin_with()
    origin.publish_collection(
        identity, "Shelf picks",
        [r.work_id for r in origin.records.values()])
    shelf = Node("shelf")
    for key in verify_counter:
        verify_counter[key] = 0
    report = shelf.sync_from(origin)
    assert report["records"] == 5 and report["collections"] == 1
    assert verify_counter["CatalogRecord"] == 5
    assert verify_counter["Collection"] == 1


def test_same_id_forged_signature_is_still_rejected(verify_counter):
    origin, _ = origin_with(count=1)
    shelf = Node("shelf")
    shelf.sync_from(origin)
    held = next(iter(shelf.records.values()))
    forged = copy.deepcopy(held)
    forged.signature = "00" * 64
    assert forged.record_id == held.record_id  # ID excludes signature
    origin.records = {forged.record_id: forged}
    verify_counter["CatalogRecord"] = 0
    report = shelf.sync_from(origin)
    assert report["rejected"] == 1 and report["records"] == 0
    assert verify_counter["CatalogRecord"] == 1
    assert next(iter(shelf.records.values())).signature == held.signature


def test_add_record_and_collection_duplicates_skip_verify(verify_counter):
    origin, identity = origin_with(count=1)
    collection = origin.publish_collection(
        identity, "Picks", [r.work_id for r in origin.records.values()])
    shelf = Node("shelf")
    shelf.sync_from(origin)
    record = next(iter(origin.records.values()))
    for key in verify_counter:
        verify_counter[key] = 0
    assert shelf.add_record(copy.deepcopy(record)) is False
    assert shelf.add_collection(copy.deepcopy(collection)) is False
    assert verify_counter["CatalogRecord"] == 0
    assert verify_counter["Collection"] == 0


def test_statement_and_announcement_replays_skip_verify(verify_counter):
    shelf = Node("shelf")
    statement = revoke_statement(Identity.generate())
    assert shelf.add_key_statement(statement)["accepted"]
    announcement = announce(Identity.generate(), "shelf-b",
                            ["http://203.0.113.10:8788"])
    assert shelf.add_peer_announcement(announcement)
    holder = HolderStatement(work_ids=[])
    holder.sign_with(Identity.generate())
    assert shelf.add_holder_statement(holder)
    for key in verify_counter:
        verify_counter[key] = 0
    assert not shelf.add_key_statement(copy.deepcopy(statement))["accepted"]
    assert not shelf.add_peer_announcement(copy.deepcopy(announcement))
    assert not shelf.add_holder_statement(copy.deepcopy(holder))
    assert verify_counter["KeyStatement"] == 0
    assert verify_counter["PeerAnnouncement"] == 0
    assert verify_counter["HolderStatement"] == 0


def test_bundle_reimport_verifies_nothing(verify_counter):
    origin, identity = origin_with(count=3)
    origin.publish_collection(
        identity, "Picks", [r.work_id for r in origin.records.values()])
    origin.add_peer_announcement(
        announce(Identity.generate(), "shelf-b",
                 ["http://203.0.113.10:8788"]))
    origin.publish_holder_statement(Identity.generate())
    origin.add_key_statement(revoke_statement(Identity.generate()))
    bundle = export_bundle(origin)
    shelf = Node("shelf")
    first = import_bundle(shelf, bundle)
    assert first["records"] == 3 and first["collections"] == 1
    for key in verify_counter:
        verify_counter[key] = 0
    second = import_bundle(shelf, bundle)
    assert second["records"] == 0 and second["rejected"] == 0
    assert second["duplicates"] >= 7  # records+collection+manifests+...
    assert all(count == 0 for count in verify_counter.values())
