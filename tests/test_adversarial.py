"""Adversarial ingest tests: hostile or buggy peers must not poison a
shelf, crash search/sync, or exhaust storage. See
docs/ADVERSARIAL_REVIEW.md for the findings these lock in."""

import json

import pytest

from cypherlibrary import Identity, Node
from cypherlibrary.catalog import CatalogRecord, Collection
from cypherlibrary.work import IntegrityError, Manifest, split_work


def poisoned_peer(victim_record):
    """A peer whose signed record claims the victim's work ID while its
    manifest chunks assemble into different bytes."""
    evil_manifest, evil_chunks = split_work(b"EVIL" * 400)
    evil_record = CatalogRecord(
        work_id=victim_record.work_id,
        title=victim_record.title,
        size=evil_manifest.size,
        merkle_root=evil_manifest.merkle_root,
        chunk_count=evil_manifest.chunk_count,
    ).sign_with(Identity.generate())
    peer = Node("attacker")
    peer.records[evil_record.record_id] = evil_record
    peer.manifests[victim_record.work_id] = Manifest(
        work_id=victim_record.work_id,
        size=evil_manifest.size,
        chunk_size=evil_manifest.chunk_size,
        chunk_ids=evil_manifest.chunk_ids,
    )
    peer.chunks.update(evil_chunks)
    return peer, evil_chunks


def test_manifest_poisoning_cannot_replace_held_work():
    origin, reader = Node("origin"), Node("reader")
    record = origin.add_work(b"real book bytes" * 100, Identity.generate(), title="Real")
    reader.sync_from(origin)
    peer, _ = poisoned_peer(record)
    reader.sync_from(peer)
    assert reader.get_work(record.work_id) == b"real book bytes" * 100


def test_manifest_poisoning_not_pinned_on_fresh_node():
    origin, fresh = Node("origin"), Node("fresh")
    record = origin.add_work(b"real book bytes" * 100, Identity.generate(), title="Real")
    peer, evil_chunks = poisoned_peer(record)
    report = fresh.sync_from(peer)
    assert report["rejected"] >= 1
    assert record.work_id not in fresh.pinned
    assert record.work_id not in fresh.manifests
    # Staged garbage chunks are discarded, not stored.
    assert not (set(evil_chunks) & set(fresh.chunks))


def test_wrong_typed_record_refused_and_search_survives():
    node = Node("n")
    bad = CatalogRecord(work_id="cl1-" + "0" * 64, title=12345, tags="notalist")
    bad.sign_with(Identity.generate())
    assert node.add_record(bad) is False
    assert node.search("123") == []


def test_oversized_fields_and_collections_refused():
    node = Node("n")
    big = CatalogRecord(work_id="cl1-" + "1" * 64, title="x" * 100_000)
    big.sign_with(Identity.generate())
    assert node.add_record(big) is False
    collection = Collection(name="spam", work_ids=["cl1-" + "2" * 64] * 50_000)
    collection.sign_with(Identity.generate())
    assert node.add_collection(collection) is False
    bad_ids = Collection(name="spam", work_ids=["not-a-work-id"])
    bad_ids.sign_with(Identity.generate())
    assert node.add_collection(bad_ids) is False


def test_record_with_bogus_work_id_or_counts_refused():
    node = Node("n")
    for kwargs in (
        {"work_id": "../../etc/passwd", "title": "T"},
        {"work_id": "cl1-" + "3" * 64, "title": "T", "size": -1},
        {"work_id": "cl1-" + "3" * 64, "title": "T", "size": 10, "chunk_count": 0},
        {"work_id": "cl1-" + "3" * 64, "title": "T", "year": "1911"},
        {"work_id": "cl1-" + "3" * 64, "title": "T", "edition_of": "cl1-nope"},
    ):
        record = CatalogRecord(**kwargs).sign_with(Identity.generate())
        assert node.add_record(record) is False, kwargs


@pytest.mark.parametrize(
    "payload",
    [
        {"work_id": "x"},
        {"work_id": "cl1-" + "0" * 64, "size": "abc", "chunk_size": 1, "chunk_ids": []},
        {"work_id": "cl1-" + "0" * 64, "size": -5, "chunk_size": 0, "chunk_ids": "abc"},
        # Chunk list far longer than size/chunk_size imply.
        {"work_id": "cl1-" + "0" * 64, "size": 10, "chunk_size": 256,
         "chunk_ids": ["a" * 64] * 1000},
        {"work_id": "cl1-" + "0" * 64, "size": 10, "chunk_size": 256,
         "chunk_ids": ["not-hex"]},
        "not-a-dict",
    ],
)
def test_malformed_manifest_raises_only_integrity_error(payload):
    with pytest.raises(IntegrityError):
        Manifest.from_dict(payload)


def test_storage_budget_skips_works_that_do_not_fit():
    origin = Node("origin")
    record = origin.add_work(b"a" * 5000, Identity.generate(), title="Biggish")
    tight = Node("tight", max_storage_bytes=1000)
    report = tight.sync_from(origin)
    assert report["skipped"] == 1
    assert record.work_id not in tight.pinned
    assert tight.chunks == {}
    roomy = Node("roomy", max_storage_bytes=100_000)
    assert roomy.sync_from(origin)["works"] == 1
    assert roomy.get_work(record.work_id) == b"a" * 5000


def test_chunk_with_wrong_length_refused():
    origin = Node("origin")
    record = origin.add_work(b"b" * 300, Identity.generate(), title="T", chunk_size=128)
    manifest = origin.manifests[record.work_id]
    # Replace a chunk with longer bytes that still hash to a listed ID
    # is impossible, so instead offer a manifest whose chunk sizes lie:
    # sync must refuse rather than store or pin anything.
    peer = Node("peer")
    peer.records.update(origin.records)
    peer.manifests[record.work_id] = Manifest(
        work_id=record.work_id, size=manifest.size,
        chunk_size=manifest.chunk_size, chunk_ids=manifest.chunk_ids,
    )
    peer.chunks = {cid: b"short" for cid in manifest.chunk_ids}
    fresh = Node("fresh")
    report = fresh.sync_from(peer)
    assert report["rejected"] >= 1
    assert record.work_id not in fresh.pinned
    assert fresh.chunks == {}


def test_corrupt_persisted_state_loads_what_still_verifies(tmp_path):
    node = Node("shelf", path=tmp_path)
    record = node.add_work(b"keep me", Identity.generate(), title="Keep")
    # Corrupt the records file and drop a tampered chunk file.
    (tmp_path / "records.json").write_text("{not json", encoding="utf-8")
    (tmp_path / "chunks" / ("f" * 64)).write_bytes(b"tampered")
    (tmp_path / "manifests.json").write_text(
        json.dumps([{"work_id": "bogus"}, node.manifests[record.work_id].to_dict()]),
        encoding="utf-8",
    )
    reloaded = Node("shelf", path=tmp_path)  # must not crash
    assert reloaded.get_work(record.work_id) == b"keep me"
    assert "f" * 64 not in reloaded.chunks


def test_empty_work_still_syncs_and_verifies():
    origin, reader = Node("origin"), Node("reader")
    record = origin.add_work(b"", Identity.generate(), title="Empty")
    assert reader.sync_from(origin)["works"] == 1
    assert reader.get_work(record.work_id) == b""


def test_hostile_http_peer_cannot_crash_sync():
    from cypherlibrary import serve_in_thread

    origin = Node("origin")
    good = origin.add_work(b"good bytes", Identity.generate(), title="Good")
    # Inject hostile entries directly into the serving node's state,
    # as a malicious peer's catalog would contain them.
    bad = CatalogRecord(work_id="cl1-" + "4" * 64, title=999, tags="x")
    bad.sign_with(Identity.generate())
    origin.records[bad.record_id] = bad
    origin.manifests["cl1-" + "5" * 64] = Manifest(
        work_id="cl1-" + "5" * 64, size=-1, chunk_size=0, chunk_ids=["zz"]
    )
    server, url = serve_in_thread(origin)
    try:
        reader = Node("reader")
        report = reader.sync_from_url(url)
    finally:
        server.shutdown()
    assert reader.get_work(good.work_id) == b"good bytes"
    # The serving node filters its own invalid state out of /catalog.
    assert bad.record_id not in reader.records
    assert report["works"] == 1


def test_raw_hostile_catalog_json_refused_entry_by_entry():
    """A peer not running our code can send arbitrary JSON; each bad
    entry is refused without crashing the sync."""
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    origin = Node("origin")
    good = origin.add_work(b"good bytes", Identity.generate(), title="Good")
    bad = CatalogRecord(work_id="cl1-" + "4" * 64, title=999, tags="x")
    bad.sign_with(Identity.generate())
    catalog = {
        "records": [bad.to_dict(), good.to_dict(), "junk", 42],
        "collections": [{"name": 1}, "junk"],
        "manifests": [
            {"work_id": "bogus"},
            {"work_id": "cl1-" + "5" * 64, "size": "x", "chunk_size": 1, "chunk_ids": []},
            origin.manifests[good.work_id].to_dict(),
        ],
    }
    chunks = {cid: data for cid, data in origin.chunks.items()}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            import base64

            if self.path == "/catalog":
                body = json.dumps(catalog).encode()
            elif self.path.startswith("/chunk/"):
                cid = self.path.removeprefix("/chunk/")
                body = json.dumps(
                    {"chunk_id": cid, "data_b64": base64.b64encode(chunks[cid]).decode()}
                ).encode()
            else:
                body = b"{}"
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        reader = Node("reader")
        report = reader.sync_from_url(f"http://127.0.0.1:{server.server_address[1]}")
    finally:
        server.shutdown()
    assert reader.get_work(good.work_id) == b"good bytes"
    assert bad.record_id not in reader.records
    assert report["rejected"] >= 1
