"""Curator-page records from an index, not a full catalog scan.

Reproduced before the fix: ``Reader.curator_page`` scanned every
record in the catalog to list one curator's works, so the page
cost linear time in catalog size even for a curator with a single
record -- 100 pages over a 50,000-record catalog with one match
took ~2.7 s, paid again identically on every reload. The catalog
dict's work/edition indexes now carry a by-curator index too,
maintained on every mutation route (bundle import and the starter
shelf write ``node.records`` directly). These tests pin the
indexed answers to the naive scan under randomized mutations, and
keep a timing regression on the lookup and the page.
"""

import hashlib
import random
import time
from types import SimpleNamespace

from cypherlibrary.catalog import CatalogRecord
from cypherlibrary.node import Node
from cypherlibrary.reader import Reader


def _work_id(i):
    return "cl1-" + hashlib.sha256(str(i).encode()).hexdigest()


def _naive_for_curator(node, curator):
    return [r for r in node.records.values()
            if getattr(r, "curator", "") == curator]


def _check(node, curators):
    for curator in curators + ["f" * 64]:
        indexed = node.records_for_curator(curator)
        naive = _naive_for_curator(node, curator)
        assert len(indexed) == len(naive)
        assert all(a is b for a, b in zip(indexed, naive))


def test_curator_index_matches_naive_scan_under_mutations():
    rng = random.Random(20261214)
    node = Node()
    works = [_work_id(i) for i in range(8)]
    curators = ["a" * 64, "b" * 64, "c" * 64, ""]
    live = []
    for step in range(400):
        action = rng.choice(
            ["set", "set", "set", "replace", "del", "pop", "update",
             "setdefault", "ior", "popitem", "clear"])

        def fresh(tag):
            return CatalogRecord(
                work_id=rng.choice(works), title=f"T{tag}",
                curator=rng.choice(curators))

        record = fresh(step)
        if action == "set" or not live:
            key = f"r{step}"
            node.records[key] = record
            live.append(key)
        elif action == "replace":
            # Same ID, possibly another curator/work: catalog order
            # must stay the first-insertion order, as the scan's did.
            node.records[rng.choice(live)] = record
        elif action == "del":
            key = rng.choice(live)
            del node.records[key]
            live.remove(key)
        elif action == "pop":
            key = rng.choice(live)
            assert node.records.pop(key) is not None
            live.remove(key)
            assert node.records.pop("absent", None) is None
        elif action == "update":
            key = f"u{step}"
            # One new key and one replacement in the same update.
            node.records.update({key: record,
                                 rng.choice(live): fresh(f"u{step}b")})
            live.append(key)
        elif action == "setdefault":
            key = rng.choice(live + [f"s{step}"])
            kept = node.records.setdefault(key, record)
            if key not in live:
                live.append(key)
                assert kept is record
        elif action == "ior":
            key = f"i{step}"
            node.records |= {key: record,
                             rng.choice(live): fresh(f"i{step}b")}
            live.append(key)
        elif action == "popitem":
            key, _record = node.records.popitem()
            live.remove(key)
        elif action == "clear":
            node.records.clear()
            live = []
        if step % 25 == 0:
            _check(node, curators)
    _check(node, curators)


def test_replacement_keeps_catalog_order_within_curator():
    node = Node()
    curator = "a" * 64
    node.records["first"] = CatalogRecord(
        work_id=_work_id(1), title="First", curator=curator)
    node.records["middle"] = CatalogRecord(
        work_id=_work_id(2), title="Middle", curator="b" * 64)
    node.records["last"] = CatalogRecord(
        work_id=_work_id(3), title="Last", curator=curator)
    # Replacing the middle record with one by the same curator
    # lists it at its original catalog position, not at the end.
    node.records["middle"] = CatalogRecord(
        work_id=_work_id(4), title="Middle, now theirs",
        curator=curator)
    titles = [r.title for r in node.records_for_curator(curator)]
    assert titles == ["First", "Middle, now theirs", "Last"]
    assert node.records_for_curator("b" * 64) == []
    # Deleting and re-inserting is a new insertion: it goes last.
    del node.records["first"]
    node.records["first"] = CatalogRecord(
        work_id=_work_id(1), title="First again", curator=curator)
    titles = [r.title for r in node.records_for_curator(curator)]
    assert titles == ["Middle, now theirs", "Last", "First again"]


def test_plain_dict_swapped_in_is_scanned_not_trusted_stale():
    node = Node()
    node.records["a"] = CatalogRecord(
        work_id=_work_id(1), title="A", curator="a" * 64)
    assert len(node.records_for_curator("a" * 64)) == 1
    # Wholesale replacement has no index; answers must follow the
    # new dict, not the old index.
    node.records = {
        "b": CatalogRecord(work_id=_work_id(2), title="B",
                           curator="b" * 64),
    }
    assert node.records_for_curator("a" * 64) == []
    assert [r.title for r in node.records_for_curator("b" * 64)] == ["B"]


def test_record_without_curator_attribute_counts_as_unsigned():
    # A hand-planted object lacking ``curator`` must not crash the
    # index or the fallback scan; it lists under the empty curator,
    # like a record nobody signed.
    node = Node()
    planted = SimpleNamespace(work_id=_work_id(1), title="Planted")
    node.records["p"] = planted
    assert node.records_for_curator("") == [planted]
    assert node.records_for_curator("a" * 64) == []
    node.records = {"p": planted}
    assert node.records_for_curator("") == [planted]
    assert node.records_for_curator("a" * 64) == []


def test_reader_curator_page_shows_only_that_curators_records():
    node = Node()
    curator = "a" * 64
    node.records["mine"] = CatalogRecord(
        work_id=_work_id(1), title="Kept Work", curator=curator)
    node.records["theirs"] = CatalogRecord(
        work_id=_work_id(2), title="Other Work", curator="b" * 64)
    reader = Reader(node)
    page = reader.curator_page(curator)
    assert page is not None
    assert b"Kept Work" in page
    assert b"Other Work" not in page
    assert reader.curator_page("f" * 64) is None


def test_curator_lookup_is_not_linear_in_catalog_size():
    node = Node()
    for i in range(50000):
        node.records[f"r{i}"] = CatalogRecord(
            work_id=_work_id(i), title=f"Work {i}", curator="a" * 64)
    node.records["mine"] = CatalogRecord(
        work_id=_work_id(999999), title="Mine", curator="b" * 64)
    reader = Reader(node)
    started = time.monotonic()
    for _ in range(200):
        assert len(node.records_for_curator("b" * 64)) == 1
    for _ in range(50):
        assert reader.curator_page("b" * 64) is not None
    elapsed = time.monotonic() - started
    # The scan took ~2.7 s for 100 pages alone at this size;
    # indexed answers are milliseconds. The bound stays loose for
    # slow machines while still failing on the scanning shape.
    assert elapsed < 0.5
