"""Sync ingest without rescanning the whole shelf per work.

Reproduced before the fix: on a shelf of 5,000 works / 100,000
chunks, each incomplete work a peer offered rebuilt the set of
every referenced chunk ID twice (the pending-cap check and the
held-chunk count, ~8 ms and ~4 ms), each completed work copied the
whole chunk dict to assemble, and pruning a poisoned pending
manifest rebuilt the referenced set again -- a peer offering a
thousand incomplete works made one sync pay seconds of rescanning
for works that each changed a handful of chunks, worse on a bigger
shelf. Ingest now builds chunk reference counts once and follows
each change. These tests pin the index to the naive scans under
randomized changes, check the pending cap and pruning still behave
through real syncs, and keep a timing regression.
"""

import random
import time

from cypherlibrary import Identity, Node
from cypherlibrary.node import _ChunkReferences
from cypherlibrary.work import Manifest


def _manifest(work, cids):
    return Manifest(work_id=f"cl1-{work:064x}", size=len(cids),
                    chunk_size=1, chunk_ids=list(cids))


def _naive_pending_bytes(manifests, pending, chunks,
                         extra=None, staged=None):
    held = {cid for m in manifests.values() for cid in m.chunk_ids}
    pending_cids = {cid for m in pending.values() for cid in m.chunk_ids}
    if extra is not None:
        pending_cids.update(extra.chunk_ids)
    staged = staged or {}
    total = 0
    for cid in pending_cids - held:
        if cid in chunks:
            total += len(chunks[cid])
        elif cid in staged:
            total += len(staged[cid])
    return total


def test_index_matches_naive_scans_under_random_changes():
    rng = random.Random(20261214)
    cids = [f"{i:064x}" for i in range(30)]
    chunks = {cid: b"x" * rng.randint(1, 9)
              for cid in cids if rng.random() < 0.7}
    manifests, pending = {}, {}
    refs = _ChunkReferences(manifests, pending, chunks)
    for step in range(500):
        action = rng.choice(
            ["held", "pending", "unheld", "unpending", "chunks",
             "prune", "prospective"])
        manifest = _manifest(
            step, [rng.choice(cids) for _ in range(rng.randint(0, 6))])
        if action == "held":
            manifests[manifest.work_id] = manifest
            refs.add_held(manifest, chunks)
        elif action == "pending":
            pending[manifest.work_id] = manifest
            refs.add_pending(manifest, chunks)
        elif action == "unheld" and manifests:
            old = manifests.pop(rng.choice(list(manifests)))
            refs.remove_held(old, chunks)
        elif action == "unpending" and pending:
            old = pending.pop(rng.choice(list(pending)))
            refs.remove_pending(old, chunks)
        elif action == "chunks":
            staged = {cid: b"y" * rng.randint(1, 9)
                      for cid in rng.sample(cids, rng.randint(0, 5))}
            refs.note_chunks(staged, chunks)
            chunks.update(staged)
        elif action == "prune":
            doomed = rng.sample(cids, rng.randint(0, 5))
            referenced = (
                {c for m in manifests.values() for c in m.chunk_ids}
                | {c for m in pending.values() for c in m.chunk_ids})
            expected = sum(len(chunks[c]) for c in set(doomed)
                           if c not in referenced and c in chunks)
            assert refs.prune_unreferenced(doomed, chunks) == expected
        elif action == "prospective":
            staged = {cid: b"z" * rng.randint(1, 9)
                      for cid in rng.sample(cids, rng.randint(0, 5))}
            assert refs.prospective_pending_bytes(
                manifest, staged, chunks) == _naive_pending_bytes(
                    manifests, pending, chunks, manifest, staged)
        assert refs.pending_bytes == _naive_pending_bytes(
            manifests, pending, chunks), (step, action)


def _origin(count):
    origin = Node("origin")
    identity = Identity.generate()
    records = []
    for i in range(count):
        data = (f"work {i} ".encode() * 30)
        records.append(origin.add_work(
            data, identity, title=f"W{i}", chunk_size=64))
    return origin, records


def test_pending_cap_and_resume_through_sync():
    origin, records = _origin(6)
    peer = Node("peer")
    peer.records.update(origin.records)
    peer.manifests.update(origin.manifests)
    # Withhold the last chunk of every work: all six go pending,
    # until the cap (sized for two works' fetched chunks) refuses.
    withheld = {origin.manifests[r.work_id].chunk_ids[-1]
                for r in records}
    peer.chunks = {cid: data for cid, data in origin.chunks.items()
                   if cid not in withheld}
    fetched_per_work = sum(
        len(origin.chunks[cid])
        for cid in origin.manifests[records[0].work_id].chunk_ids[:-1])
    reader = Node("reader", max_pending_bytes=fetched_per_work * 2)
    report = reader.sync_from(peer)
    assert report["pending"] == 2 and report["skipped"] == 4
    assert reader._pending_bytes() == fetched_per_work * 2
    # The honest peer completes the two pending works; the rest
    # arrive whole. Nothing pending remains.
    report = reader.sync_from(origin)
    assert report["works"] == 6 and reader.pending == {}
    assert reader._pending_bytes() == 0
    for record in records:
        assert reader.has_work(record.work_id)


def test_many_partial_works_on_a_large_shelf_stay_fast():
    origin, records = _origin(200)
    peer = Node("peer")
    peer.records.update(origin.records)
    peer.manifests.update(origin.manifests)
    withheld = {origin.manifests[r.work_id].chunk_ids[-1]
                for r in records}
    peer.chunks = {cid: data for cid, data in origin.chunks.items()
                   if cid not in withheld}
    reader = Node("reader")
    # A shelf that already holds 5,000 works / 100,000 chunks.
    for w in range(5_000):
        cids = [f"{w * 20 + i:064x}" for i in range(20)]
        for cid in cids:
            reader.chunks[cid] = b"x" * 10
        wid = f"cl1-{w:064x}"
        reader.manifests[wid] = Manifest(
            work_id=wid, size=200, chunk_size=10, chunk_ids=cids)
    # CPU time, not wall time: the regression this guards is
    # rescanning work, and wall time on a loaded machine (other
    # loops sharing the CPU) fails honest code.
    start = time.process_time()
    report = reader.sync_from(peer)
    elapsed = time.process_time() - start
    assert report["pending"] == 200
    # ~2.4 s of rescanning alone before the fix, on top of fetching.
    assert elapsed < 1.0, f"partial sync took {elapsed:.2f}s"
