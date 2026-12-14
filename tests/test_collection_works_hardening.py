"""Collection-target resolution must not re-hash every collection.

Reproduced before the fix: ``_collection_works_for`` asked every
held collection for its ``collection_id`` -- a canonical-JSON hash
of the whole signed payload, work list included -- even when the
only target was a follow ID. A shelf with 200 collections at the
10,000-work cap paid ~6.6 s to resolve one pledge/policy target,
on every sync, health report, and unpin that resolved one.
Exact version IDs now resolve by direct lookup (every write path
keys the collections dict by the computed ID, and the matched
collection is re-hashed once to confirm), and follow IDs are the
only targets that derive current versions.
"""

import random
import time

from cypherlibrary import Identity, Node
from cypherlibrary.catalog import Collection


def _work(i):
    return "cl1-" + "%064x" % i


def _signed(node, identity, name, work_ids):
    collection = Collection(name=name, work_ids=list(work_ids))
    collection.sign_with(identity)
    node.collections[collection.collection_id] = collection
    return collection


def _naive(node, targets):
    works = set()
    for collection in node.collections.values():
        if collection.collection_id in targets:
            works.update(collection.work_ids)
    for collection in node.current_collections():
        if collection.follow_id and collection.follow_id in targets:
            works.update(collection.work_ids)
    return works


def test_resolution_matches_naive_scan():
    rng = random.Random(20261214)
    node = Node("shelf")
    identities = [Identity.generate() for _ in range(3)]
    collections = [
        _signed(node, rng.choice(identities), f"List {i}",
                [_work(rng.randrange(50)) for _ in range(rng.randrange(8))])
        for i in range(30)
    ]
    # A newer version of one series: follow ID must track it, the
    # exact old version ID must still name the old list.
    base = collections[0]
    newer = Collection(
        name=base.name, work_ids=[_work(999)], series=base.series,
        version=base.version + 1, previous=base.collection_id)
    # Sign as the base curator is impossible without its key here;
    # resolution does not verify, so set the curator directly.
    newer.curator = base.curator
    newer.created_at = base.created_at + 1
    newer.signature = "b" * 128
    node.collections[newer.collection_id] = newer
    pool = (
        [c.collection_id for c in collections]
        + [c.follow_id for c in collections]
        + [newer.collection_id, newer.follow_id, base.series,
           "cl1col-" + "0" * 64, "cl1ser-" + "0" * 32 + "@" + "a" * 64,
           "not-a-target", ""]
    )
    for _ in range(60):
        targets = set(rng.sample(pool, rng.randrange(len(pool) + 1)))
        assert node._collection_works_for(targets) == _naive(node, targets)
    assert node._collection_works_for(set()) == set()


def test_value_planted_under_another_id_selects_nothing():
    node = Node("shelf")
    identity = Identity.generate()
    real = _signed(node, identity, "Real", [_work(1)])
    planted = Collection(name="Planted", work_ids=[_work(2)])
    planted.sign_with(identity)
    # Hand-planted under the real collection's ID, replacing it:
    # the key no longer names the value, so nothing is selected.
    node.collections[real.collection_id] = planted
    assert node._collection_works_for({real.collection_id}) == set()
    # And under a wrong key it is not found by its own ID either
    # (documented limit; load re-keys from the on-disk list).
    node.collections = {"wrong-key": planted}
    assert node._collection_works_for({planted.collection_id}) == set()


def test_large_collections_resolve_without_rehashing_all():
    node = Node("shelf")
    works = [_work(i) for i in range(10_000)]
    curator = "a" * 64
    for j in range(200):
        collection = Collection(
            name=f"List {j}", work_ids=works, curator=curator,
            created_at=1, signature="b" * 128,
            series="cl1ser-%032x" % j, version=1)
        node.collections[f"key{j}"] = collection
    # One exact target, correctly keyed, among the 200.
    exact = Collection(
        name="Exact", work_ids=[_work(123_456)], curator=curator,
        created_at=1, signature="b" * 128,
        series="cl1ser-%032x" % 999, version=1)
    node.collections[exact.collection_id] = exact

    follow = "cl1ser-%032x@%s" % (0, curator)
    start = time.perf_counter()
    assert node._collection_works_for({follow}) == set(works)
    assert node._collection_works_for({exact.collection_id}) == {
        _work(123_456)}
    assert node._collection_works_for({"cl1col-" + "0" * 64}) == set()
    elapsed = time.perf_counter() - start
    # ~6.6 s before the fix for the follow target alone.
    assert elapsed < 1.0, f"resolution took {elapsed:.2f}s"
