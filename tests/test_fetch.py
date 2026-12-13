"""Resumable, multi-peer chunk fetching (v0.2).

Before this slice, fetching was all-or-nothing from one peer: a peer
withholding one chunk made the whole work unfetchable, already
downloaded chunks were discarded, and two peers that together held a
work could not deliver it between them. These tests lock in pending
(partial) works, resume across peers and restarts, one-round
multi-peer fetch, and the caps that keep pending storage from becoming
a storage-exhaustion vector.
"""

import pytest

from cypherlibrary import Identity, Node, serve_in_thread
from cypherlibrary.catalog import CatalogRecord
from cypherlibrary.work import Manifest, split_work

DATA = b"A" * 100 + b"B" * 100 + b"C" * 100


def origin_with_work():
    origin = Node("origin")
    record = origin.add_work(DATA, Identity.generate(), title="T", chunk_size=100)
    return origin, record, origin.manifests[record.work_id].chunk_ids


def partial_peer(origin, record, cids, keep, manifest=True):
    peer = Node("peer")
    peer.records.update(origin.records)
    if manifest:
        peer.manifests[record.work_id] = origin.manifests[record.work_id]
    peer.chunks = {cid: origin.chunks[cid] for cid in keep}
    return peer


class CountingChunks(dict):
    def __init__(self, *args):
        super().__init__(*args)
        self.fetched = []

    def get(self, cid, default=None):
        self.fetched.append(cid)
        return super().get(cid, default)


def test_withheld_chunk_leaves_pending_and_next_peer_resumes():
    origin, record, cids = origin_with_work()
    first = partial_peer(origin, record, cids, cids[:2])
    second = partial_peer(origin, record, cids, cids[2:])
    second.chunks = CountingChunks(second.chunks)

    reader = Node("reader")
    report = reader.sync_from(first)
    assert report["works"] == 0 and report["pending"] == 1
    assert report["chunks"] == 2
    # Pending is not held, not pinned, not readable.
    assert not reader.has_work(record.work_id)
    assert record.work_id not in reader.pinned
    assert record.work_id not in reader.manifests
    with pytest.raises(KeyError):
        reader.get_work(record.work_id)
    assert reader.stats()["works_pending"] == 1

    report = reader.sync_from(second)
    assert report["works"] == 1 and report["chunks"] == 1
    assert reader.get_work(record.work_id) == DATA
    assert reader.pending == {}
    # Resume fetched only the missing chunk, not the whole work again.
    assert second.chunks.fetched == [cids[2]]


def test_peer_without_manifest_completes_pending_work():
    origin, record, cids = origin_with_work()
    reader = Node("reader")
    reader.sync_from(partial_peer(origin, record, cids, cids[:1]))
    no_manifest = partial_peer(origin, record, cids, cids[1:], manifest=False)
    assert reader.sync_from(no_manifest)["works"] == 1
    assert reader.get_work(record.work_id) == DATA


def test_multi_peer_one_round_and_corrupt_chunk_routed_around():
    origin, record, cids = origin_with_work()
    corrupt = partial_peer(origin, record, cids, cids[:2])
    corrupt.chunks[cids[0]] = b"X" * 100  # right length, wrong hash
    honest = partial_peer(origin, record, cids, cids[:])
    reader = Node("reader")
    report = reader.sync_from_many([corrupt, honest])
    assert report["works"] == 1
    # Chunk 0 is claimed by both peers, so rarest-first asks the
    # honest-only chunks first and load-spreading may give chunk 0
    # to either claimant first: if the corrupt peer is asked, its
    # offer is counted and the honest fallback serves the chunk;
    # if not, it is never asked at all. Either way the work is
    # intact — corrupt offers being counted and routed around is
    # pinned directly in test_load_spreading.
    assert report["rejected"] in (0, 1)
    assert reader.get_work(record.work_id) == DATA


def test_pending_survives_restart_and_resumes(tmp_path):
    origin, record, cids = origin_with_work()
    shelf = Node("shelf", path=tmp_path)
    shelf.sync_from(partial_peer(origin, record, cids, cids[:2]))

    reloaded = Node("shelf", path=tmp_path)
    assert record.work_id in reloaded.pending
    assert not reloaded.has_work(record.work_id)
    report = reloaded.sync_from(partial_peer(origin, record, cids, cids[2:]))
    assert report["works"] == 1 and report["chunks"] == 1
    assert reloaded.get_work(record.work_id) == DATA


def test_pending_cap_discards_partial_instead_of_storing():
    origin, record, cids = origin_with_work()
    tight = Node("tight", max_pending_bytes=150)  # two chunks = 200 bytes
    report = tight.sync_from(partial_peer(origin, record, cids, cids[:2]))
    assert report["skipped"] == 1 and report["pending"] == 0
    assert tight.chunks == {} and tight.pending == {}
    # A complete work is not pending storage and still fits the cap rule.
    assert tight.sync_from(origin)["works"] == 1
    assert tight.get_work(record.work_id) == DATA


def test_disk_budget_counts_pending_chunks():
    origin, record, cids = origin_with_work()
    tight = Node("tight", max_storage_bytes=250)
    report = tight.sync_from(partial_peer(origin, record, cids, cids[:2]))
    assert report["pending"] == 1  # 200 pending bytes fit the budget
    report = tight.sync_from(partial_peer(origin, record, cids, cids[2:]))
    # Completing would store 300 bytes total: over budget, refused,
    # and the pending partial is kept rather than silently dropped.
    assert report["skipped"] == 1 and report["works"] == 0
    assert record.work_id in tight.pending
    assert not tight.has_work(record.work_id)


def evil_peer(victim_record, keep_all=True):
    evil_manifest, evil_chunks = split_work(
        b"E" * 100 + b"V" * 100 + b"I" * 100 + b"L" * 100, chunk_size=100
    )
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
    cids = evil_manifest.chunk_ids
    peer.chunks = {cid: evil_chunks[cid] for cid in (cids if keep_all else cids[:2])}
    return peer, evil_chunks


def test_resumed_poisoning_is_discarded_when_assembly_proves_it(tmp_path):
    _, record, _ = origin_with_work()
    withholding, evil_chunks = evil_peer(record, keep_all=False)
    shelf = Node("shelf", path=tmp_path)
    report = shelf.sync_from(withholding)
    assert report["pending"] == 1  # not yet provably false
    complete, _ = evil_peer(record, keep_all=True)
    # Same evil manifest/record shape from a second attacker identity:
    # reuse the withholding peer's record so the manifest matches.
    complete.records = dict(withholding.records)
    report = shelf.sync_from(complete)
    assert report["rejected"] >= 1 and report["works"] == 0
    assert shelf.pending == {}
    assert record.work_id not in shelf.pinned
    assert not (set(evil_chunks) & set(shelf.chunks))
    # Discarded garbage does not resurrect from disk on reload.
    reloaded = Node("shelf", path=tmp_path)
    assert not (set(evil_chunks) & set(reloaded.chunks))
    assert reloaded.pending == {}


def test_poisoned_and_honest_peer_same_round_honest_wins():
    origin, record, _ = origin_with_work()
    evil, evil_chunks = evil_peer(record, keep_all=True)
    reader = Node("reader")
    report = reader.sync_from_many([evil, origin])
    assert report["works"] == 1
    assert reader.get_work(record.work_id) == DATA
    assert not (set(evil_chunks) & set(reader.chunks))


def test_http_multi_url_fetch_and_dead_peer_counted():
    origin, record, cids = origin_with_work()
    server_a, url_a = serve_in_thread(partial_peer(origin, record, cids, cids[:2]))
    server_b, url_b = serve_in_thread(partial_peer(origin, record, cids, cids[2:]))
    try:
        reader = Node("reader")
        report = reader.sync_from_urls(
            ["http://127.0.0.1:1", url_a, url_b], timeout=2.0
        )
    finally:
        server_a.shutdown()
        server_b.shutdown()
    assert report["peers_failed"] == 1
    assert report["works"] == 1
    assert reader.get_work(record.work_id) == DATA


def test_http_all_peers_dead_raises():
    reader = Node("reader")
    with pytest.raises(Exception):
        reader.sync_from_urls(["http://127.0.0.1:1"], timeout=2.0)
