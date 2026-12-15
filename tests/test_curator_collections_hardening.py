"""Curator collections from the index, and reader listings capped.

Reproduced before the fix: ``Reader.curator_page`` derived the
current version (and every fork) of *every* collection on the
shelf to list one curator's, and ``collection_history_items``
scanned them all too -- 50 curator pages over 50,000 collections
with one match took ~22 s, paid again on every reload. The
collections dict already kept a curator index for purges; the
page and the history now answer from it (a series is scoped by
its curator, so one curator's items derive exactly that
curator's slice of the whole-shelf answer). The same pages also
rendered without bound where every other listing caps at
``MAX_RESULTS``: 10,000 collections from one curator made a
5.6 MB curator page, 5,000 forked series a 3.8 MB collections
page, and a series history linked every version ever signed.
Those listings now cap with an honest count of what is shown.
"""

import random
import time

from cypherlibrary.catalog import Collection
from cypherlibrary.node import Node
from cypherlibrary.reader import MAX_RESULTS, Reader


def _collection(name, curator, series="", version=0, created_at=1,
                work_ids=()):
    return Collection(
        name=name, work_ids=list(work_ids), curator=curator,
        created_at=created_at, signature="b" * 128,
        series=series, version=version)


def _naive_items(node, curator):
    return [(cid, c) for cid, c in node.collections.items()
            if getattr(c, "curator", "") == curator]


def _check(node, curators):
    current = node.current_collection_items()
    for curator in curators + ["f" * 64]:
        items = node.collection_items_for_curator(curator)
        naive = _naive_items(node, curator)
        assert [cid for cid, _ in items] == [cid for cid, _ in naive]
        assert all(a is b for (_, a), (_, b) in zip(items, naive))
        mine = node.current_collection_items_for_curator(curator)
        expected = [item for item in current
                    if item[1].curator == curator]
        assert [cid for cid, _ in mine] == [
            cid for cid, _ in expected]
        for series in {"cl1ser-%032x" % i for i in range(4)}:
            history = node.collection_history_items(curator, series)
            naive_history = sorted(
                (item for item in naive
                 if item[1].series == series and series),
                key=lambda item: (item[1].version,
                                  item[1].created_at, item[0]))
            assert [cid for cid, _ in history] == [
                cid for cid, _ in naive_history]


def test_curator_collections_match_naive_scan_under_mutations():
    rng = random.Random(20261215)
    node = Node()
    curators = ["a" * 64, "b" * 64, "c" * 64, ""]
    live = []
    for step in range(400):
        action = rng.choice(
            ["set", "set", "replace", "del", "pop", "update",
             "setdefault", "ior", "popitem", "clear"])

        def fresh(tag):
            series = rng.choice(
                ["", "cl1ser-%032x" % rng.randrange(4)])
            return _collection(
                f"L{tag}", rng.choice(curators), series=series,
                version=rng.randrange(1, 4) if series else 0,
                created_at=rng.randrange(5))

        collection = fresh(step)
        if action == "set" or not live:
            key = f"c{step}"
            node.collections[key] = collection
            live.append(key)
        elif action == "replace":
            # Same ID, possibly another curator/series: catalog
            # order must stay the first-insertion order.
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
        elif action == "update":
            key = f"u{step}"
            node.collections.update(
                {key: collection,
                 rng.choice(live): fresh(f"u{step}b")})
            live.append(key)
        elif action == "setdefault":
            key = rng.choice(live + [f"s{step}"])
            kept = node.collections.setdefault(key, collection)
            if key not in live:
                live.append(key)
                assert kept is collection
        elif action == "ior":
            key = f"i{step}"
            node.collections |= {key: collection,
                                 rng.choice(live): fresh(f"i{step}b")}
            live.append(key)
        elif action == "popitem":
            key, _collection_gone = node.collections.popitem()
            live.remove(key)
        elif action == "clear":
            node.collections.clear()
            live = []
        if step % 25 == 0:
            _check(node, curators)
    _check(node, curators)


def test_plain_dict_swapped_in_is_scanned_not_trusted_stale():
    node = Node()
    node.collections["a"] = _collection(
        "Mine", "a" * 64, series="cl1ser-%032x" % 1, version=1)
    assert len(node.current_collection_items_for_curator(
        "a" * 64)) == 1
    node.collections = {
        "b": _collection("Theirs", "b" * 64,
                         series="cl1ser-%032x" % 2, version=1),
    }
    assert node.collection_items_for_curator("a" * 64) == []
    assert node.current_collection_items_for_curator("a" * 64) == []
    assert [c.name for _, c in
            node.current_collection_items_for_curator("b" * 64)] == [
                "Theirs"]
    assert Reader(node).curator_page("a" * 64) is None
    assert Reader(node).curator_page("b" * 64) is not None


def test_forked_only_curator_still_has_a_page():
    node = Node()
    curator = "a" * 64
    for i in range(2):
        node.collections[f"fork{i}"] = _collection(
            "Forked list", curator, series="cl1ser-%032x" % 3,
            version=2, work_ids=["cl1-" + "%064x" % i])
    assert node.current_collection_items_for_curator(curator) == []
    page = Reader(node).curator_page(curator)
    assert page is not None
    assert b"Forked list" in page


def test_curator_page_caps_collections_with_count():
    node = Node()
    curator = "a" * 64
    total = MAX_RESULTS + 150
    for j in range(total):
        node.collections[f"c{j}"] = _collection(
            f"List {j:04d}", curator,
            series="cl1ser-%032x" % j, version=1)
    page = Reader(node).curator_page(curator).decode()
    assert (f"Showing 1–{MAX_RESULTS} of {total} "
            "collections by name (page 1 of 3).") in page
    assert "List 0000" in page
    assert f"List {MAX_RESULTS - 1:04d}" in page
    assert f"List {MAX_RESULTS:04d}" not in page
    assert page.count("/collection/") == MAX_RESULTS


def test_collections_page_caps_forks_and_leaders_with_counts():
    node = Node()
    curator = "a" * 64
    forked_series = MAX_RESULTS + 50
    for j in range(forked_series):
        for i in range(2):
            node.collections[f"f{j}-{i}"] = _collection(
                f"Fork {j:04d}", curator,
                series="cl1ser-%032x" % j, version=2,
                work_ids=["cl1-" + "%064x" % i])
    # One series with more leaders than the cap, all at one
    # version, so its link list alone used to be unbounded.
    leaders = MAX_RESULTS + 50
    for i in range(leaders):
        node.collections[f"big-{i}"] = _collection(
            "Big fork", curator, series="cl1ser-%032x" % 999999,
            version=2, work_ids=["cl1-" + "%064x" % i])
    page = Reader(node).collections_page().decode()
    assert page.count(">forked<") == MAX_RESULTS
    assert (f"Showing the first {MAX_RESULTS} of "
            f"{forked_series + 1} forked series.") in page
    # The big fork was inserted last, past the fork cap; alone on
    # a shelf its leaders cap with their own count.
    alone = Node()
    for i in range(leaders):
        alone.collections[f"big-{i}"] = _collection(
            "Big fork", curator, series="cl1ser-%032x" % 999999,
            version=2, work_ids=["cl1-" + "%064x" % i])
    page = Reader(alone).collections_page().decode()
    assert page.count("/collection/") == MAX_RESULTS
    assert f"and {leaders - MAX_RESULTS} more" in page


def test_collection_page_caps_history_links_to_latest():
    node = Node()
    curator = "a" * 64
    total = MAX_RESULTS + 150
    for version in range(1, total + 1):
        node.collections[f"v{version}"] = _collection(
            "Hist", curator, series="cl1ser-%032x" % 7,
            version=version, created_at=version)
    page = Reader(node).collection_page(f"v{total}").decode()
    assert (f"History (latest {MAX_RESULTS} of {total} versions)"
            in page)
    assert f">v{total}<" in page
    assert f">v{total - MAX_RESULTS + 1}<" in page
    assert f">v{total - MAX_RESULTS}<" not in page
    assert ">v1<" not in page


def test_curator_page_and_history_are_not_linear_in_shelf_size():
    node = Node()
    for j in range(30000):
        node.collections[f"c{j}"] = _collection(
            f"L{j}", "%064x" % (j + 1),
            series="cl1ser-%032x" % j, version=1)
    curator = "a" * 64
    node.collections["mine"] = _collection(
        "Mine", curator, series="cl1ser-%032x" % 999999, version=1)
    reader = Reader(node)
    started = time.monotonic()
    for _ in range(100):
        assert reader.curator_page(curator) is not None
        assert len(node.collection_history_items(
            curator, "cl1ser-%032x" % 999999)) == 1
        assert len(node.current_collection_items_for_curator(
            curator)) == 1
    elapsed = time.monotonic() - started
    # The scans took ~0.4 s per page at 50,000 collections;
    # indexed answers are milliseconds. The bound stays loose
    # for slow machines while still failing on the scanning shape.
    assert elapsed < 0.5
