"""Collection listings must not re-hash every collection shown.

Reproduced before the fix: ``collection_id`` is a canonical-JSON
hash of the whole signed payload, work list included, and the
reader collections/curator pages, the collection page's history
links, and ``collection list`` asked every shown collection for
its ID -- while ``collection_history``/``collection_forks`` sorted
by it. A shelf with 100 collections at the 10,000-work cap paid
~0.7 s per collections or curator page, and a 100-version history
of such collections ~0.7 s to sort, on every reload. The node
already holds each collection under its computed ID (every write
path keys the dict that way), so listings now carry the ID from
the key (``*_items`` variants) instead of re-deriving it.
"""

import random
import time

from cypherlibrary import Identity, Node
from cypherlibrary.catalog import Collection
from cypherlibrary.reader import Reader


def _work(i):
    return "cl1-" + "%064x" % i


def _signed(node, identity, name, work_ids, **fields):
    collection = Collection(name=name, work_ids=list(work_ids), **fields)
    collection.sign_with(identity)
    node.collections[collection.collection_id] = collection
    return collection


def _shelf(rng):
    node = Node("shelf")
    identities = [Identity.generate() for _ in range(3)]
    made = []
    owners = []
    for i in range(24):
        owner = rng.choice(identities)
        owners.append(owner)
        made.append(_signed(
            node, owner, f"List {i}",
            [_work(rng.randrange(50)) for _ in range(rng.randrange(8))]))
    # A newer version of one series, and a forked newest version of
    # another (two different signed collections at one version).
    base = made[0]
    _signed(node, owners[0], base.name, [_work(999)],
            series=base.series, version=base.version + 1,
            previous=base.collection_id)
    forked = made[1]
    for extra in (_work(1000), _work(1001)):
        _signed(node, owners[1], forked.name, [extra],
                series=forked.series, version=forked.version + 1,
                previous=forked.collection_id)
    # A legacy unversioned collection (no series fields signed).
    legacy = Collection(name="Legacy", work_ids=[_work(7)])
    legacy.curator = identities[2].public_key_hex
    legacy.created_at = 1
    legacy.signature = "b" * 128
    node.collections[legacy.collection_id] = legacy
    return node, made


def test_items_match_naive_id_derivation():
    rng = random.Random(20261214)
    node, made = _shelf(rng)

    current = node.current_collection_items()
    assert [cid for cid, _ in current] == [
        c.collection_id for c in node.current_collections()]
    assert all(node.collections[cid] is c for cid, c in current)

    forks = node.collection_fork_items()
    assert [[cid for cid, _ in leaders] for leaders in forks] == [
        [c.collection_id for c in leaders]
        for leaders in node.collection_forks()]
    assert len(forks) == 1 and len(forks[0]) == 2
    assert [cid for cid, _ in forks[0]] == sorted(
        cid for cid, _ in forks[0])

    for collection in made:
        history = node.collection_history_items(
            collection.curator, collection.series)
        naive = sorted(
            (c for c in node.collections.values()
             if c.curator == collection.curator
             and c.series == collection.series),
            key=lambda c: (c.version, c.created_at, c.collection_id))
        assert [cid for cid, _ in history] == [
            c.collection_id for c in naive]


def test_reader_pages_link_the_held_ids():
    rng = random.Random(7)
    node, made = _shelf(rng)
    reader = Reader(node)
    page = reader.collections_page().decode()
    for cid, collection in node.current_collection_items():
        assert f"/collection/{cid}" in page
    for leaders in node.collection_fork_items():
        for cid, _ in leaders:
            assert f"/collection/{cid}" in page
    curator = made[0].curator
    page = reader.curator_page(curator).decode()
    for cid, collection in node.current_collection_items():
        if collection.curator == curator:
            assert f"/collection/{cid}" in page
    # The older version's page names and links the current one.
    base = made[0]
    page = reader.collection_page(base.collection_id).decode()
    current = node.current_collection_items()
    newer = [cid for cid, c in current if c.series == base.series]
    assert newer and f"/collection/{newer[0]}" in page


def test_large_collections_list_without_rehashing():
    node = Node("shelf")
    works = [_work(i) for i in range(10_000)]
    curator = "a" * 64
    for j in range(100):
        collection = Collection(
            name=f"List {j:03d}", work_ids=works, curator=curator,
            created_at=1, signature="b" * 128,
            series="cl1ser-%032x" % j, version=1)
        node.collections[collection.collection_id] = collection
    reader = Reader(node)
    start = time.perf_counter()
    assert b"List 099" in reader.collections_page()
    assert reader.curator_page(curator) is not None
    elapsed = time.perf_counter() - start
    # ~1.4 s for both pages before the fix.
    assert elapsed < 0.5, f"listing pages took {elapsed:.2f}s"

    history_node = Node("history")
    for version in range(1, 101):
        collection = Collection(
            name="Hist", work_ids=works, curator=curator,
            created_at=version, signature="b" * 128,
            series="cl1ser-%032x" % 7, version=version,
            previous="cl1col-" + "0" * 64)
        history_node.collections[collection.collection_id] = collection
    start = time.perf_counter()
    history = history_node.collection_history_items(
        curator, "cl1ser-%032x" % 7)
    assert [c.version for _, c in history] == list(range(1, 101))
    elapsed = time.perf_counter() - start
    # ~0.7 s before the fix, sorting by re-hashed IDs.
    assert elapsed < 0.5, f"history took {elapsed:.2f}s"
