"""Cheap refusals before signature verification, remaining paths.

Reproduced first, counting ``verify()`` calls: a peer directory
listing one good announcement padded with 200 expired forged, 200
future-dated forged, and 200 older forged copies of the good key
cost 603 verifications to import (and 602 to re-import, when the
good entry was already held); a bundle carrying 100 same-timestamp
forged peer announcements and 100 same-timestamp forged holder
statements for held keys cost 200; 100 fresh forged announcements,
holder statements, or key statements arriving while their storage
cap was already full cost 100 each; and syncing 101 records signed
with a revoked key cost 101. Every one of those entries was refused
regardless of its signature — expired, not newer than held, over
cap, or signed with a dead key — so the verification bought
nothing.

Now those refusals are made on the cheap facts first, on every
signed-object intake path (directory import and ``entries()``,
bundle peer/holder sections, the node's announcement / holder /
key-statement intake, and sync ingest of records and collections).
Anything that can still be accepted is verified exactly as before,
and a revocation about a known curator is never refused by the
statement cap. Count reclassifications, documented where they
happen: a forged entry that is expired counts expired, one older
than the winner for its key counts as a duplicate, one not newer
than held or over cap counts already-known (directory) or rejected
(bundle) — in each case without its signature being checked.
"""

import copy
import json
import time

import pytest

import cypherlibrary.node as node_module
from cypherlibrary import Identity, Node, publish_directory
from cypherlibrary.bundle import BUNDLE_FORMAT, import_bundle
from cypherlibrary.catalog import CatalogRecord, Collection
from cypherlibrary.holders import HolderStatement
from cypherlibrary.keystatements import KeyStatement, revoke_statement
from cypherlibrary.peers import (
    PeerAnnouncement,
    PeerDirectory,
    import_directory,
    serialize_directory,
)

NOW = int(time.time())
SIGNED = (CatalogRecord, Collection, KeyStatement, PeerAnnouncement,
          PeerDirectory, HolderStatement)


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


def announcement(name, created, expires, identity=None,
                 address="http://203.0.113.10:8788"):
    return PeerAnnouncement(
        name=name, addresses=[address],
        created_at=created, expires_at=expires,
    ).sign_with(identity or Identity.generate())


def forged(entry):
    entry = copy.deepcopy(entry)
    entry.addresses = ["http://198.51.100.9:8788"]
    return entry


def directory_bytes(entries):
    return serialize_directory(
        publish_directory(Identity.generate(), "board", entries))


def test_padded_directory_costs_two_verifications(verify_counter):
    good_identity = Identity.generate()
    good = announcement("good", NOW, NOW + 3600, good_identity)
    entries = [good]
    for i in range(50):
        entries.append(forged(announcement(
            f"expired-{i}", NOW - 10_000, NOW - 5_000)))
        entries.append(forged(announcement(
            f"future-{i}", NOW + 10_000, NOW + 20_000)))
        entries.append(forged(announcement(
            "good", NOW - 3600 - i, NOW + 3600, good_identity)))
    data = directory_bytes(entries)
    node = Node("reader")
    report = import_directory(node, data, now=NOW)
    assert (report.learned, report.rejected) == (1, 0)
    assert (report.expired, report.duplicates) == (100, 50)
    # The publisher's signature and the one learnable entry.
    assert verify_counter["PeerDirectory"] == 1
    assert verify_counter["PeerAnnouncement"] == 1
    # Re-importing: the good entry is not newer than held, so only
    # the publisher's signature is checked at all.
    verify_counter["PeerAnnouncement"] = 0
    again = import_directory(node, data, now=NOW)
    assert (again.learned, again.already_known) == (0, 1)
    assert (again.expired, again.duplicates, again.rejected) == (100, 50, 0)
    assert verify_counter["PeerAnnouncement"] == 0


def test_forged_newest_directory_entry_falls_through(verify_counter):
    identity = Identity.generate()
    older = announcement("shelf", NOW - 3600, NOW + 3600, identity,
                         address="http://203.0.113.20:8788")
    newest_forged = forged(announcement("shelf", NOW, NOW + 3600, identity))
    node = Node("reader")
    report = import_directory(
        node, directory_bytes([older, newest_forged]), now=NOW)
    # The forged newest entry is verified and rejected; the older
    # valid one is still learned, exactly as before.
    assert (report.learned, report.rejected) == (1, 1)
    assert verify_counter["PeerAnnouncement"] == 2
    assert node.known_peers(now=NOW)[0].addresses == [
        "http://203.0.113.20:8788"]


def test_directory_over_peer_cap_refuses_unverified(
        verify_counter, monkeypatch):
    monkeypatch.setattr(node_module, "MAX_KNOWN_PEERS", 1)
    node = Node("reader")
    assert node.add_peer_announcement(
        announcement("held", NOW, NOW + 3600), now=NOW)
    entries = [forged(announcement(f"new-{i}", NOW, NOW + 3600))
               for i in range(20)]
    verify_counter["PeerAnnouncement"] = 0
    report = import_directory(node, directory_bytes(entries), now=NOW)
    assert (report.learned, report.already_known, report.duplicates) == \
        (0, 20, 0)
    assert verify_counter["PeerAnnouncement"] == 0


def test_directory_entries_and_add_verify_once(verify_counter):
    identity = Identity.generate()
    good = announcement("good", NOW, NOW + 3600, identity)
    entries = [good] + [
        forged(announcement("good", NOW - 3600 - i, NOW + 3600, identity))
        for i in range(20)
    ] + [
        forged(announcement(f"expired-{i}", NOW - 10_000, NOW - 5_000))
        for i in range(20)
    ]
    directory = publish_directory(Identity.generate(), "board", entries)
    node = Node("reader")
    assert node.add_peer_directory(directory, now=NOW) == 1
    # Publisher once, winning entry once: entries() does not verify
    # the padding, and adding does not re-verify the winner.
    assert verify_counter["PeerDirectory"] == 1
    assert verify_counter["PeerAnnouncement"] == 1


def test_bundle_same_timestamp_forgeries_cost_nothing(verify_counter):
    node = Node("reader")
    held_peer = announcement("held", NOW, NOW + 3600)
    assert node.add_peer_announcement(held_peer, now=NOW)
    held_holder = HolderStatement(
        work_ids=[], created_at=NOW, expires_at=NOW + 3600,
    ).sign_with(Identity.generate())
    assert node.add_holder_statement(held_holder, now=NOW)
    peers, holders = [], []
    for i in range(20):
        peer = copy.deepcopy(held_peer)
        peer.addresses = [f"http://198.51.100.{i + 1}:8788"]
        peers.append(peer.to_dict())
        holder = copy.deepcopy(held_holder)
        holder.work_ids = ["cl1-" + f"{i:064x}"]
        holders.append(holder.to_dict())
    # Exact duplicates still count as duplicates, also unverified.
    peers.append(held_peer.to_dict())
    holders.append(held_holder.to_dict())
    bundle = {"format": BUNDLE_FORMAT, "peers": peers, "holders": holders}
    for name in verify_counter:
        verify_counter[name] = 0
    report = import_bundle(node, json.dumps(bundle).encode(), now=NOW)
    assert (report["peers"], report["holders"]) == (0, 0)
    assert (report["duplicates"], report["rejected"]) == (2, 40)
    assert verify_counter["PeerAnnouncement"] == 0
    assert verify_counter["HolderStatement"] == 0


def test_caps_refuse_new_keys_unverified(verify_counter, monkeypatch):
    monkeypatch.setattr(node_module, "MAX_KNOWN_PEERS", 1)
    monkeypatch.setattr(node_module, "MAX_KNOWN_HOLDER_STATEMENTS", 1)
    monkeypatch.setattr(node_module, "MAX_KNOWN_KEY_STATEMENTS", 1)
    node = Node("full")
    assert node.add_peer_announcement(
        announcement("held", NOW, NOW + 3600), now=NOW)
    assert node.add_holder_statement(HolderStatement(
        work_ids=[], created_at=NOW, expires_at=NOW + 3600,
    ).sign_with(Identity.generate()), now=NOW)
    assert node.add_key_statement(
        revoke_statement(Identity.generate(), issued_at=NOW),
        now=NOW)["accepted"]
    for name in verify_counter:
        verify_counter[name] = 0
    for _ in range(20):
        assert not node.add_peer_announcement(
            forged(announcement("new", NOW, NOW + 3600)), now=NOW)
        holder = HolderStatement(
            work_ids=[], created_at=NOW, expires_at=NOW + 3600,
        ).sign_with(Identity.generate())
        holder.work_ids = ["cl1-" + "0" * 64]
        assert not node.add_holder_statement(holder, now=NOW)
        statement = revoke_statement(Identity.generate(), issued_at=NOW)
        statement.reason = "forged"
        assert not node.add_key_statement(statement, now=NOW)["accepted"]
    assert verify_counter["PeerAnnouncement"] == 0
    assert verify_counter["HolderStatement"] == 0
    assert verify_counter["KeyStatement"] == 0


def test_revocation_for_known_curator_never_capped(
        verify_counter, monkeypatch):
    monkeypatch.setattr(node_module, "MAX_KNOWN_KEY_STATEMENTS", 1)
    curator = Identity.generate()
    node = Node("shelf")
    node.add_work(b"hello world " * 10, curator, title="T",
                  license="CC0", provenance="written for the test")
    # Fill the statement cap with an unrelated curator's revocation.
    assert node.add_key_statement(
        revoke_statement(Identity.generate(), issued_at=NOW),
        now=NOW)["accepted"]
    # The revocation that matters still verifies and applies.
    report = node.add_key_statement(
        revoke_statement(curator, issued_at=NOW), now=NOW)
    assert report["accepted"] and report["records_purged"] == 1
    assert node.records == {}


def test_revoked_key_material_refused_unverified_on_sync(verify_counter):
    origin = Node("origin")
    curator = Identity.generate()
    record = origin.add_work(b"hello world " * 10, curator, title="T",
                             license="CC0",
                             provenance="written for the test")
    collection = origin.publish_collection(
        curator, "Shelf", [record.work_id])
    for i in range(20):
        forged_record = copy.deepcopy(record)
        forged_record.title = f"Forged {i}"
        forged_record.signature = "00" * 64
        origin.records[forged_record.record_id + f"-{i}"] = forged_record
        forged_collection = copy.deepcopy(collection)
        forged_collection.name = f"Forged {i}"
        forged_collection.signature = "00" * 64
        origin.collections[
            forged_collection.collection_id + f"-{i}"] = forged_collection
    victim = Node("victim")
    assert victim.add_key_statement(
        revoke_statement(curator, issued_at=NOW), now=NOW)["accepted"]
    for name in verify_counter:
        verify_counter[name] = 0
    report = victim.sync_from(origin)
    assert report["records"] == 0 and report["collections"] == 0
    assert verify_counter["CatalogRecord"] == 0
    assert verify_counter["Collection"] == 0


def test_fresh_forgery_still_caught_by_signature(verify_counter):
    node = Node("reader")
    # A fresh announcement for a new key can still be learned, so it
    # is verified — and refused — exactly as before.
    assert not node.add_peer_announcement(
        forged(announcement("new", NOW, NOW + 3600)), now=NOW)
    assert verify_counter["PeerAnnouncement"] == 1
    assert node.peers == {}
