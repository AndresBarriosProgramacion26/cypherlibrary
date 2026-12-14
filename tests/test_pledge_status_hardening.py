"""Pledge status stays linear in what it lists.

Reproduced before the fix: ``pledge_status`` asked
``current_collections()`` once per pledge (rescanning and
re-deriving forks over every collection each time), tested
membership in the held *list* for every work, and re-asked
``has_work`` per work for the copy count. One pledge to a
collection at the 10,000-work cap, all held, took ~1.6 s;
500 pledges over 2,000 collections took ~1.3 s. A status report
is what an operator runs to see whether pledges are being kept,
so its cost must grow with the works listed, not their square.
"""

import time

from cypherlibrary import Identity, Node
from cypherlibrary.catalog import Collection, Manifest

_CHUNK = "a" * 64


def _work(i):
    return "cl1-" + "%064x" % i


def _hold(node, work_id):
    node.chunks[_CHUNK] = b"x"
    node.manifests[work_id] = Manifest(
        work_id=work_id, size=1, chunk_size=1, chunk_ids=[_CHUNK])


def _collection(node, identity, name, work_ids):
    collection = Collection(name=name, work_ids=list(work_ids))
    collection.sign_with(identity)
    node.collections[collection.collection_id] = collection
    return collection


def test_status_counts_held_pending_missing_and_copies():
    node = Node("shelf")
    identity = Identity.generate()
    held, pending, missing = _work(1), _work(2), _work(3)
    _hold(node, held)
    node.pending[pending] = Manifest(
        work_id=pending, size=1, chunk_size=1, chunk_ids=["b" * 64])
    node.holdings[held] = {
        "peer-a": {"served_at": 100},
        "peer-b": {"claimed_at": 100},
    }
    node.holdings[missing] = {"peer-c": {"served_at": 100}}
    collection = _collection(
        node, identity, "Mixed", [held, pending, missing, held])
    node.pledge_collection(collection.follow_id)
    node.pledge_collection(collection.collection_id)
    rows = node.pledge_status()
    assert len(rows) == 2
    for row in rows:
        assert row["state"] == "incomplete"
        assert row["works"] == 4
        assert row["held"] == 2  # the duplicate counts, as before
        assert row["pending"] == 1
        assert row["missing"] == 1
        assert row["missing_work_ids"] == [missing]
        # Held work: this shelf + one served sighting (the claim
        # never counts); missing work: one served sighting.
        assert row["min_known_copies"] == 0


def test_status_unknown_and_keeping_unchanged():
    node = Node("shelf")
    identity = Identity.generate()
    _hold(node, _work(1))
    kept = _collection(node, identity, "Kept", [_work(1)])
    node.pledge_collection(kept.follow_id)
    node.pledge_collection("cl1col-" + "c" * 64)
    rows = {row["target"]: row for row in node.pledge_status()}
    assert rows[kept.follow_id]["state"] == "keeping"
    assert rows[kept.follow_id]["held"] == 1
    unknown = rows["cl1col-" + "c" * 64]
    assert unknown["state"] == "unknown"
    assert unknown["works"] == 0
    assert unknown["min_known_copies"] is None


def test_large_pledge_status_is_not_quadratic():
    node = Node("shelf")
    identity = Identity.generate()
    works = [_work(i) for i in range(10_000)]
    for work_id in works:
        _hold(node, work_id)
    big = _collection(node, identity, "Big", works)
    node.pledge_collection(big.follow_id)
    start = time.perf_counter()
    rows = node.pledge_status()
    elapsed = time.perf_counter() - start
    assert rows[0]["state"] == "keeping" and rows[0]["held"] == 10_000
    assert elapsed < 0.5, f"pledge_status took {elapsed:.2f}s"


def test_many_pledges_do_not_rescan_collections_each():
    node = Node("shelf")
    identity = Identity.generate()
    collections = [
        _collection(node, identity, f"C{j}", [_work(j)])
        for j in range(2_000)
    ]
    for collection in collections[:500]:
        node.pledge_collection(collection.follow_id)
    start = time.perf_counter()
    rows = node.pledge_status()
    elapsed = time.perf_counter() - start
    assert len(rows) == 500
    assert elapsed < 0.5, f"pledge_status took {elapsed:.2f}s"
