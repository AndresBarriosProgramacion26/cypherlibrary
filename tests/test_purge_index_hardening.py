"""Purging one curator without rescanning the whole catalog.

Reproduced before the fix: ``Node._purge_curator_material``
scanned every record, every collection, rebuilt the vouched-work
set from every record, and scanned every pending partial -- per
key. A sync may carry 10,000 key statements and a shared
blocklist 10,000 keys, so one sync was quadratic in catalog size
(200 unknown-curator blocks over 50,000 records took ~5.2 s)
even when the key had signed nothing here. It also dropped every
unvouched pending partial on any purge, so an unrelated
revocation deleted other works' resumable state. The purge now
answers from the maintained curator indexes (collections gained
one, like records) and only pending works the purge itself may
have unvouched are candidates. Plain dicts swapped in wholesale
are still scanned, never trusted stale.
"""

import random
import time

from cypherlibrary import Node
from cypherlibrary.catalog import CatalogRecord, Collection
from cypherlibrary.work import Manifest

SPAMMER = "aa" * 32
HONEST = "bb" * 32


def _record(work, curator, created_at=100):
    return CatalogRecord(work_id=work, title="T", curator=curator,
                         created_at=created_at)


def test_unknown_curator_purge_leaves_everything_alone():
    node = Node("shelf")
    node.records["r1"] = _record("cl1-a", HONEST)
    node.collections["c1"] = Collection(name="L", curator=HONEST)
    # An unvouched pending partial is not this purge's to drop.
    node.pending["cl1-orphan"] = Manifest(
        work_id="cl1-orphan", size=4, chunk_size=4,
        chunk_ids=["cc" * 32])
    node.chunks["cc" * 32] = b"data"
    report = node.block_curator(SPAMMER)
    assert report["records_purged"] == 0
    assert report["collections_purged"] == 0
    assert report["pending_dropped"] == 0
    assert set(node.records) == {"r1"}
    assert set(node.collections) == {"c1"}
    assert set(node.pending) == {"cl1-orphan"}
    assert node.chunks == {"cc" * 32: b"data"}


def test_purge_drops_only_pending_it_unvouched():
    node = Node("shelf")
    shared, only_a = "11" * 32, "22" * 32
    node.chunks = {shared: b"s" * 10, only_a: b"a" * 4}
    node.manifests["cl1-kept"] = Manifest(
        work_id="cl1-kept", size=10, chunk_size=10,
        chunk_ids=[shared])
    node.pinned = {"cl1-kept"}
    node.records["r1"] = _record("cl1-junk", SPAMMER)
    # Same work also vouched for by the honest curator: its
    # pending partial survives the spammer's purge.
    node.records["r2"] = _record("cl1-shared-work", SPAMMER)
    node.records["r3"] = _record("cl1-shared-work", HONEST)
    node.collections["c1"] = Collection(name="Junk", curator=SPAMMER)
    node.collections["c2"] = Collection(name="Kept", curator=HONEST)
    node.pending["cl1-junk"] = Manifest(
        work_id="cl1-junk", size=14, chunk_size=10,
        chunk_ids=[shared, only_a])
    node.pending["cl1-shared-work"] = Manifest(
        work_id="cl1-shared-work", size=10, chunk_size=10,
        chunk_ids=[shared])
    report = node.block_curator(SPAMMER)
    assert report["records_purged"] == 2
    assert report["collections_purged"] == 1
    assert report["pending_dropped"] == 1
    assert report["bytes_freed"] == 4  # only_a; shared survives
    assert set(node.records) == {"r3"}
    assert set(node.collections) == {"c2"}
    assert set(node.pending) == {"cl1-shared-work"}


def test_rotation_purge_keeps_earlier_material():
    node = Node("shelf")
    node.records["old"] = _record("cl1-a", SPAMMER, created_at=50)
    node.records["new"] = _record("cl1-b", SPAMMER, created_at=150)
    node.collections["old"] = Collection(
        name="Old", curator=SPAMMER, created_at=50)
    node.collections["new"] = Collection(
        name="New", curator=SPAMMER, created_at=150)
    node.pending["cl1-b"] = Manifest(
        work_id="cl1-b", size=1, chunk_size=1, chunk_ids=[])
    report = node._purge_curator_material(SPAMMER, dated_after=100)
    assert report["records_purged"] == 1
    assert report["collections_purged"] == 1
    assert report["pending_dropped"] == 1
    assert set(node.records) == {"old"}
    assert set(node.collections) == {"old"}


def test_collection_index_matches_naive_scan_under_mutations():
    rng = random.Random(20261214)
    curators = [f"{i:064x}" for i in range(6)]
    node = Node("shelf")
    live = []
    for step in range(400):
        action = rng.choice(
            ["set", "set", "replace", "del", "pop", "popitem",
             "update", "setdefault", "ior", "clear"])
        collection = Collection(name=f"L{step}",
                                curator=rng.choice(curators))
        cid = f"c{step}"
        if action == "set" or not live:
            node.collections[cid] = collection
            live.append(cid)
        elif action == "replace":
            node.collections[rng.choice(live)] = collection
        elif action == "del":
            key = rng.choice(live)
            del node.collections[key]
            live.remove(key)
        elif action == "pop":
            key = rng.choice(live)
            assert node.collections.pop(key) is not None
            live.remove(key)
            assert node.collections.pop("absent", None) is None
        elif action == "popitem":
            key, _gone = node.collections.popitem()
            live.remove(key)
        elif action == "update":
            node.collections.update([(cid, collection)])
            live.append(cid)
        elif action == "setdefault":
            key = rng.choice(live + [cid])
            kept = node.collections.setdefault(key, collection)
            if key == cid and key not in live:
                live.append(key)
                assert kept is collection
        elif action == "ior":
            node.collections |= {cid: collection}
            live.append(cid)
        elif action == "clear":
            node.collections.clear()
            live.clear()
        if step % 25 == 0:
            for curator in curators:
                naive = sorted(
                    cid for cid, c in node.collections.items()
                    if c.curator == curator)
                assert sorted(node.collections.ids_for_curator(
                    curator)) == naive
            assert node.collections.curators() == {
                c.curator for c in node.collections.values()}
    # The record index answers the same way.
    for i, curator in enumerate(curators):
        node.records[f"r{i}"] = _record(f"cl1-{i}", curator)
    for curator in curators:
        assert node.records.ids_for_curator(curator) == [
            rid for rid, r in node.records.items()
            if r.curator == curator]
    assert node.records.curators() == set(curators)


def test_plain_dicts_swapped_in_are_scanned_not_trusted_stale():
    node = Node("shelf")
    node.records = {"r1": _record("cl1-a", SPAMMER),
                    "r2": _record("cl1-b", HONEST)}
    node.collections = {
        "c1": Collection(name="Junk", curator=SPAMMER),
        "c2": Collection(name="Kept", curator=HONEST)}
    node.pending["cl1-a"] = Manifest(
        work_id="cl1-a", size=1, chunk_size=1, chunk_ids=[])
    report = node.block_curator(SPAMMER)
    assert report["records_purged"] == 1
    assert report["collections_purged"] == 1
    assert report["pending_dropped"] == 1
    assert set(node.records) == {"r2"}
    assert set(node.collections) == {"c2"}


def test_many_unknown_purges_stay_fast_on_a_large_catalog():
    node = Node("shelf")
    for i in range(20_000):
        node.records[f"r{i}"] = _record(f"cl1-{i:064x}", HONEST)
        node.collections[f"c{i}"] = Collection(
            name="L", curator=HONEST)
    started = time.perf_counter()
    for i in range(500):
        node._purge_curator_material(f"{i:064x}")
    elapsed = time.perf_counter() - started
    # Before the fix each purge scanned 40,000 entries (~10 ms);
    # 500 purges took seconds. Indexed, they are near-instant.
    assert elapsed < 1.0
    assert len(node.records) == 20_000
    assert len(node.collections) == 20_000
