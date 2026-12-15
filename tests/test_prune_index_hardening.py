"""Pruning one work without rescanning every chunk on the shelf.

Reproduced before the fix: ``Node._prune_unreferenced`` rebuilt the
set of every chunk ID every held and pending manifest references on
each call, so ``unpin`` and a curator purge cost linear time in
shelf size even to free one work's chunks -- ~9 ms per prune on a
5,000-work / 100,000-chunk shelf, ~54 ms at 20,000 works / 400,000
chunks (20 unpins there took ~1.1 s), paid again identically for
every work freed. The held/pending manifest dicts now maintain
chunk reference counts on every mutation route (bundle import
writes ``node.pending`` directly), and pruning answers from the
counts. These tests pin the counts to the naive scan under
randomized mutations, check shared chunks survive unpin and purge,
and keep a timing regression.
"""

import hashlib
import json
import random
import time

from cypherlibrary import Node
from cypherlibrary.catalog import CatalogRecord
from cypherlibrary.work import Manifest


def _manifest(work, cids):
    return Manifest(work_id=f"cl1-{work:064x}", size=len(cids),
                    chunk_size=1, chunk_ids=list(cids))


def _naive_counts(manifests):
    counts = {}
    for manifest in manifests.values():
        for cid in set(manifest.chunk_ids):
            counts[cid] = counts.get(cid, 0) + 1
    return counts


def _check_counts(node, cids):
    for manifests in (node.manifests, node.pending):
        naive = _naive_counts(manifests)
        for cid in cids:
            assert manifests.chunk_references(cid) == naive.get(cid, 0)


def test_counts_match_naive_scan_under_random_mutations():
    rng = random.Random(20261214)
    cids = [f"{i:064x}" for i in range(30)]
    node = Node("shelf")
    for cid in cids:
        node.chunks[cid] = b"x" * rng.randint(1, 9)
    live = {id(node.manifests): [], id(node.pending): []}
    for step in range(600):
        manifests = rng.choice([node.manifests, node.pending])
        keys = live[id(manifests)]
        action = rng.choice(
            ["set", "set", "replace", "del", "pop", "popitem",
             "update", "setdefault", "ior", "clear", "prune"])
        # Chunk IDs sampled with replacement: a manifest may name
        # the same chunk twice, which must count once.
        manifest = _manifest(
            step, [rng.choice(cids) for _ in range(rng.randint(0, 6))])
        if action == "set" or not keys:
            manifests[manifest.work_id] = manifest
            keys.append(manifest.work_id)
        elif action == "replace":
            manifests[rng.choice(keys)] = manifest
        elif action == "del":
            key = rng.choice(keys)
            del manifests[key]
            keys.remove(key)
        elif action == "pop":
            key = rng.choice(keys)
            assert manifests.pop(key) is not None
            keys.remove(key)
            assert manifests.pop("cl1-absent", None) is None
        elif action == "popitem":
            key, _manifest_gone = manifests.popitem()
            keys.remove(key)
        elif action == "update":
            manifests.update([(manifest.work_id, manifest)])
            keys.append(manifest.work_id)
        elif action == "setdefault":
            key = rng.choice(keys + [manifest.work_id])
            kept = manifests.setdefault(key, manifest)
            if key == manifest.work_id and key not in keys:
                keys.append(key)
                assert kept is manifest
        elif action == "ior":
            manifests |= {manifest.work_id: manifest}
            keys.append(manifest.work_id)
        elif action == "clear":
            manifests.clear()
            keys.clear()
        elif action == "prune":
            # Candidates with duplicates, as a caller passing a
            # manifest's raw chunk list would produce.
            candidates = [rng.choice(cids)
                          for _ in range(rng.randint(0, 8))]
            referenced = (
                {c for m in node.manifests.values() for c in m.chunk_ids}
                | {c for m in node.pending.values() for c in m.chunk_ids})
            expected = sum(
                len(node.chunks[c]) for c in set(candidates)
                if c not in referenced and c in node.chunks)
            remaining = {c for c in node.chunks
                         if c in referenced or c not in set(candidates)}
            assert node._prune_unreferenced(candidates) == expected
            assert set(node.chunks) == remaining
            # Restock so later prunes still have bytes to free.
            for cid in cids:
                node.chunks.setdefault(cid, b"y" * rng.randint(1, 9))
        if step % 25 == 0:
            _check_counts(node, cids)
    _check_counts(node, cids)


def _shelf_with_shared_chunk():
    node = Node("shelf")
    shared, only_a, only_b = (f"{i:064x}" for i in (1, 2, 3))
    node.chunks = {shared: b"s" * 10, only_a: b"a" * 4, only_b: b"b" * 6}
    node.manifests["cl1-a"] = Manifest(
        work_id="cl1-a", size=14, chunk_size=10,
        chunk_ids=[shared, only_a])
    node.manifests["cl1-b"] = Manifest(
        work_id="cl1-b", size=16, chunk_size=10,
        chunk_ids=[shared, only_b])
    node.pinned = {"cl1-a", "cl1-b"}
    return node, shared, only_a, only_b


def test_unpin_keeps_chunks_other_works_reference():
    node, shared, only_a, only_b = _shelf_with_shared_chunk()
    # A pending partial referencing the shared chunk protects it
    # even after both held works are unpinned.
    node.pending["cl1-c"] = Manifest(
        work_id="cl1-c", size=10, chunk_size=10, chunk_ids=[shared])
    report = node.unpin("cl1-a")
    assert report["chunks_removed"] == 1
    assert report["bytes_freed"] == 4
    assert set(node.chunks) == {shared, only_b}
    report = node.unpin("cl1-b")
    assert report["chunks_removed"] == 1
    assert report["bytes_freed"] == 6
    assert set(node.chunks) == {shared}
    # Dropping the pending partial finally frees the shared chunk.
    report = node.unpin("cl1-c")
    assert report["chunks_removed"] == 1
    assert report["bytes_freed"] == 10
    assert node.chunks == {}


def test_block_curator_purge_keeps_shared_chunks():
    node, shared, only_a, only_b = _shelf_with_shared_chunk()
    spammer, honest = "aa" * 32, "bb" * 32
    # The spammer's work is only pending (never pinned); the honest
    # curator's held work shares a chunk with it.
    del node.manifests["cl1-a"]
    node.pending["cl1-a"] = Manifest(
        work_id="cl1-a", size=14, chunk_size=10,
        chunk_ids=[shared, only_a])
    node.pinned = {"cl1-b"}
    node.records["r1"] = CatalogRecord(
        work_id="cl1-a", title="Junk", curator=spammer)
    node.records["r2"] = CatalogRecord(
        work_id="cl1-b", title="Kept", curator=honest)
    report = node.block_curator(spammer)
    assert report["pending_dropped"] == 1
    assert report["bytes_freed"] == 4  # only_a; shared survives
    assert set(node.chunks) == {shared, only_b}
    assert node.pending == {} and "cl1-b" in node.manifests


def test_plain_dict_swapped_in_is_scanned_not_trusted_stale():
    node, shared, only_a, only_b = _shelf_with_shared_chunk()
    # Wholesale replacement has no counts; pruning must follow the
    # new dicts, not the old index. The plain pending dict is the
    # only thing referencing `only_a` now.
    node.manifests = {}
    node.pending = {"cl1-c": Manifest(
        work_id="cl1-c", size=4, chunk_size=4, chunk_ids=[only_a])}
    assert node._prune_unreferenced([shared, only_a, only_b]) == 16
    assert set(node.chunks) == {only_a}
    # Mixed: one indexed dict, one plain -- still scanned, so a
    # chunk the plain dict references survives.
    node, shared, only_a, only_b = _shelf_with_shared_chunk()
    node.pending = {"cl1-c": Manifest(
        work_id="cl1-c", size=4, chunk_size=4, chunk_ids=[only_a])}
    del node.manifests["cl1-a"]
    assert node._prune_unreferenced([only_a, only_b]) == 0
    assert set(node.chunks) == {shared, only_a, only_b}


def test_duplicate_chunk_ids_in_one_manifest_count_once():
    node = Node("shelf")
    cid = f"{7:064x}"
    node.chunks[cid] = b"x" * 5
    node.manifests["cl1-a"] = Manifest(
        work_id="cl1-a", size=15, chunk_size=5,
        chunk_ids=[cid, cid, cid])
    assert node.manifests.chunk_references(cid) == 1
    node.pending["cl1-b"] = Manifest(
        work_id="cl1-b", size=10, chunk_size=5, chunk_ids=[cid, cid])
    assert node.pending.chunk_references(cid) == 1
    # Duplicate candidates free the bytes once, not per mention --
    # and only once nothing references the chunk.
    assert node._prune_unreferenced([cid, cid]) == 0
    del node.manifests["cl1-a"]
    assert node._prune_unreferenced([cid, cid]) == 0
    del node.pending["cl1-b"]
    assert node._prune_unreferenced([cid, cid]) == 5
    assert node.chunks == {}


def test_manifest_dicts_behave_like_dicts_and_persist(tmp_path):
    node = Node("shelf", path=tmp_path)
    # Real chunk IDs, so the chunks survive the load-time re-hash.
    cid_a = hashlib.sha256(b"a").hexdigest()
    cid_b = hashlib.sha256(b"bb").hexdigest()
    manifest = _manifest(1, [cid_a, cid_b])
    node.manifests[manifest.work_id] = manifest
    pending = _manifest(2, [cid_b])
    node.pending[pending.work_id] = pending
    assert node.manifests == {manifest.work_id: manifest}
    assert dict(node.manifests) == {manifest.work_id: manifest}
    copied = node.manifests.copy()
    assert copied == node.manifests and type(copied) is dict
    # State saving serializes the values, as before.
    payload = json.dumps(
        [m.to_dict() for m in node.manifests.values()])
    assert json.loads(payload)[0]["work_id"] == manifest.work_id
    node.chunks = {cid_a: b"a", cid_b: b"bb"}
    node._save()
    reloaded = Node("shelf", path=tmp_path)
    assert reloaded.manifests == node.manifests
    assert reloaded.pending == node.pending
    assert reloaded.chunks == node.chunks
    # Counts are rebuilt by the load path (setdefault), so pruning
    # after a restart still keeps referenced chunks.
    assert reloaded._prune_unreferenced([cid_a, cid_b]) == 0
    del reloaded.manifests[manifest.work_id]
    assert reloaded._prune_unreferenced([cid_a, cid_b]) == 1


def test_unpin_is_not_linear_in_shelf_size():
    node = Node("shelf")
    # A shelf that already holds 20,000 works / 400,000 chunks.
    for w in range(20_000):
        cids = [f"{w * 20 + i:064x}" for i in range(20)]
        for cid in cids:
            node.chunks[cid] = b"x" * 10
        wid = f"cl1-{w:064x}"
        node.manifests[wid] = Manifest(
            work_id=wid, size=200, chunk_size=10, chunk_ids=cids)
    # CPU time, not wall time: the regression this guards is
    # rescanning work, and wall time on a loaded machine (other
    # loops sharing the CPU) fails honest code.
    start = time.process_time()
    for w in range(200):
        report = node.unpin(f"cl1-{w:064x}")
        assert report["chunks_removed"] == 20
        assert report["bytes_freed"] == 200
    elapsed = time.process_time() - start
    # ~54 ms of rescanning per unpin before the fix: 200 unpins
    # cost ~11 s. Indexed pruning is milliseconds; the bound stays
    # loose for slow machines while failing on the scanning shape.
    assert elapsed < 1.0, f"200 unpins took {elapsed:.2f}s"
