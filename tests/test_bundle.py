"""Catalog bundles: move a catalog by file, without a live peer.

A bundle is the sneakernet path — bootstrap, backup, starter
collection handoff — but the file is untrusted input exactly like a
peer: forged entries are refused one by one, a manifest nobody signed
for is not kept, and importing never pins, fetches, or dials.
"""

import json
import time

import pytest

from cypherlibrary import Identity, Node, announce, export_bundle, import_bundle
from cypherlibrary.bundle import MAX_BUNDLE_BYTES, BundleError
from cypherlibrary.cli import main as cli_main

DATA = b"original demo text, written for this test. " * 10


def origin_with_catalog():
    origin = Node("origin")
    identity = Identity.generate()
    record = origin.add_work(
        DATA, identity, title="Bundle Demo", author="Test Author",
        license="Public domain", provenance="written for the test suite",
        format="txt",
    )
    origin.publish_collection(identity, "Starter shelf", [record.work_id])
    origin.add_peer_announcement(
        announce(Identity.generate(), "shelf-a", ["http://203.0.113.10:8788"])
    )
    return origin, record


def test_round_trip_is_catalog_only_and_then_sync_completes():
    origin, record = origin_with_catalog()
    bundle = export_bundle(origin)
    # No work bytes, no keys travel in the file.
    assert DATA[:40] not in bundle
    assert b"private" not in bundle and b"curator.key" not in bundle

    reader = Node("reader")
    report = import_bundle(reader, bundle)
    assert report == {"records": 1, "collections": 1, "notes": 0,
                      "manifests": 1,
                      "peers": 1, "key_statements": 0, "holders": 0,
                      "duplicates": 0,
                      "rejected": 0, "skipped": 0,
                      # Intake-budget fields (see
                      # test_bundle_import_budget.py): the one
                      # curator here is new, nothing deferred.
                      "new_curators": 1,
                      "deferred_new_curator_items": 0,
                      "deferred_new_curators": 0,
                      "deferred_curator_items": 0,
                      "deferred_curators": 0,
                      "deferred_manifests": 0}
    assert [r.title for r in reader.search("bundle demo")] == ["Bundle Demo"]
    # Catalog-only: known, pending, not held, not pinned, not readable.
    assert not reader.has_work(record.work_id)
    assert record.work_id in reader.pending
    assert record.work_id not in reader.pinned
    assert not reader.chunks
    assert [p.name for p in reader.known_peers()] == ["shelf-a"]

    # The pending manifest lets a later sync complete the work even
    # from a peer that has chunks but no manifest of its own.
    chunk_peer = Node("chunks-only")
    chunk_peer.records.update(origin.records)
    chunk_peer.chunks.update(origin.chunks)
    reader.sync_from(chunk_peer)
    assert reader.get_work(record.work_id) == DATA


def test_reimport_is_idempotent():
    origin, _ = origin_with_catalog()
    reader = Node("reader")
    import_bundle(reader, export_bundle(origin))
    report = import_bundle(reader, export_bundle(origin))
    assert report["records"] == report["collections"] == 0
    assert report["manifests"] == report["peers"] == 0
    assert report["duplicates"] == 4 and report["rejected"] == 0


def test_forged_entries_refused_one_by_one():
    origin, record = origin_with_catalog()
    payload = json.loads(export_bundle(origin))
    payload["records"][0]["title"] = "Forged Title"  # breaks signature
    payload["collections"][0]["name"] = "Forged Shelf"
    payload["peers"][0]["addresses"] = ["http://198.51.100.99:8788"]
    payload["records"].append({"nonsense": True})
    payload["records"].append("not an object")

    reader = Node("reader")
    report = import_bundle(reader, json.dumps(payload).encode())
    # The manifest is refused too: its only vouching record was forged.
    assert report["records"] == report["collections"] == 0
    assert report["manifests"] == report["peers"] == 0
    assert report["rejected"] == 6
    assert not reader.records and not reader.pending and not reader.peers


def test_manifest_without_vouching_record_not_kept():
    origin, _ = origin_with_catalog()
    payload = json.loads(export_bundle(origin))
    payload["records"] = []
    reader = Node("reader")
    report = import_bundle(reader, json.dumps(payload).encode())
    assert report["manifests"] == 0 and report["rejected"] == 1
    assert not reader.pending


def test_bundle_cannot_replace_kept_manifest_or_plant_pins_and_keys():
    origin, record = origin_with_catalog()
    reader = Node("reader")
    import_bundle(reader, export_bundle(origin))
    kept = reader.pending[record.work_id]

    payload = json.loads(export_bundle(origin))
    # A second, different manifest for the same work (different chunk
    # size), vouched by its own freshly signed record, plus fields a
    # hostile bundle might use to plant state.
    other = Node("other")
    other.add_work(DATA, Identity.generate(), title="Bundle Demo",
                   chunk_size=64, format="txt")
    other_payload = json.loads(export_bundle(other))
    payload["records"] += other_payload["records"]
    payload["manifests"] += other_payload["manifests"]
    payload["pinned"] = [record.work_id]
    payload["curator_key"] = "ab" * 32
    payload["chunks"] = {"deadbeef": "AAAA"}

    report = import_bundle(reader, json.dumps(payload).encode())
    assert reader.pending[record.work_id] == kept
    assert report["rejected"] == 1  # the competing manifest
    assert record.work_id not in reader.pinned
    assert not reader.chunks


def test_expired_peer_announcement_not_learned():
    origin, _ = origin_with_catalog()
    payload = json.loads(export_bundle(origin))
    from cypherlibrary.peers import PeerAnnouncement

    created = int(time.time()) - 8 * 24 * 3600
    stale = PeerAnnouncement(
        name="old-shelf", addresses=["http://203.0.113.11:8788"],
        created_at=created, expires_at=created + 7 * 24 * 3600,
    ).sign_with(Identity.generate())
    payload["peers"].append(stale.to_dict())
    reader = Node("reader")
    report = import_bundle(reader, json.dumps(payload).encode())
    assert report["peers"] == 1 and report["rejected"] == 1
    assert [p.name for p in reader.known_peers()] == ["shelf-a"]


def test_not_a_bundle_raises_and_imports_nothing():
    reader = Node("reader")
    for bad in (b"not json", b"[]", b'{"format": "something-else"}',
                b'{"format": "cypherlibrary-catalog-bundle/1",'
                b' "records": {"not": "a list"}}',
                b"x" * (MAX_BUNDLE_BYTES + 1)):
        with pytest.raises(BundleError):
            import_bundle(reader, bad)
    assert not reader.records and not reader.pending


def test_section_caps_count_excess_as_skipped(monkeypatch):
    import cypherlibrary.bundle as bundle_module

    origin, _ = origin_with_catalog()
    monkeypatch.setattr(bundle_module, "MAX_BUNDLE_RECORDS", 0)
    reader = Node("reader")
    report = import_bundle(reader, export_bundle(origin))
    assert report["records"] == 0 and report["skipped"] == 1
    # Without its record, the manifest is unvouched and refused.
    assert report["manifests"] == 0


def test_import_persists_and_cli_round_trip(tmp_path):
    origin, record = origin_with_catalog()
    bundle_file = tmp_path / "catalog.json"
    bundle_file.write_bytes(export_bundle(origin))

    data_dir = tmp_path / "shelf"
    assert cli_main(["--data", str(data_dir), "import-catalog",
                     str(bundle_file)]) == 0
    reopened = Node("reader", path=data_dir)
    assert [r.title for r in reopened.search("bundle")] == ["Bundle Demo"]
    assert record.work_id in reopened.pending

    out_file = tmp_path / "again.json"
    assert cli_main(["--data", str(data_dir), "export-catalog",
                     str(out_file)]) == 0
    fresh = Node("fresh")
    report = import_bundle(fresh, out_file.read_bytes())
    assert report["records"] == 1 and report["manifests"] == 1

    bad_file = tmp_path / "bad.json"
    bad_file.write_bytes(b"{}")
    assert cli_main(["--data", str(data_dir), "import-catalog",
                     str(bad_file)]) == 1
