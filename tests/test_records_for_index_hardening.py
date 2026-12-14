"""Single-work catalog lookups from an index, not a full scan.

Reproduced before the fix: ``records_for`` scanned every record
for each call and the reader asks several times per work page
(plus ``editions_of``, which grouped the whole catalog), so 200
lookups over a 50,000-record catalog took ~1.8 s -- a large
shelf's reader slowed with every record it replicated even
though the page shows one work. The catalog dict now maintains
work/edition indexes on every mutation route (bundle import and
the starter shelf write ``node.records`` directly). These tests
pin the indexed answers to the naive scans under randomized
mutations, and keep a timing regression on the lookup.
"""

import hashlib
import random
import time

from cypherlibrary.catalog import CatalogRecord
from cypherlibrary.node import Node


def _work_id(i):
    return "cl1-" + hashlib.sha256(str(i).encode()).hexdigest()


def _naive_for(node, work_id):
    return [r for r in node.records.values() if r.work_id == work_id]


def _naive_editions(node, work_id):
    by_work = {}
    for record in node.records.values():
        by_work.setdefault(record.work_id, []).append(record)
    linked = []
    for record in node.records.values():
        if record.edition_of == work_id:
            linked.append(record)
        elif record.work_id == work_id and record.edition_of:
            linked.extend(by_work.get(record.edition_of, []))
    return linked


def _check(node, works):
    for work_id in works + [_work_id(999)]:
        assert node.records_for(work_id) == _naive_for(node, work_id)
        assert node.editions_of(work_id) == _naive_editions(node, work_id)


def test_index_matches_naive_scan_under_mutations():
    rng = random.Random(20261214)
    node = Node()
    works = [_work_id(i) for i in range(12)]
    live = []
    for step in range(400):
        action = rng.choice(
            ["set", "set", "set", "replace", "del", "pop", "update",
             "setdefault", "ior", "popitem", "clear"])
        record = CatalogRecord(
            work_id=rng.choice(works), title=f"T{step}",
            edition_of=rng.choice(works + ["", ""]))
        if action == "set" or not live:
            key = f"r{step}"
            node.records[key] = record
            live.append(key)
        elif action == "replace":
            # Same ID, possibly another work/edition: catalog order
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
            node.records.update({key: record})
            live.append(key)
        elif action == "setdefault":
            key = rng.choice(live + [f"s{step}"])
            kept = node.records.setdefault(key, record)
            if key not in live:
                live.append(key)
                assert kept is record
        elif action == "ior":
            key = f"i{step}"
            node.records |= {key: record}
            live.append(key)
        elif action == "popitem":
            key, _record = node.records.popitem()
            live.remove(key)
        elif action == "clear":
            node.records.clear()
            live = []
        if step % 25 == 0:
            _check(node, works)
    _check(node, works)


def test_plain_dict_swapped_in_is_scanned_not_trusted_stale():
    node = Node()
    node.records["a"] = CatalogRecord(work_id=_work_id(1), title="A")
    assert len(node.records_for(_work_id(1))) == 1
    # Wholesale replacement has no index; answers must follow the
    # new dict, not the old index.
    node.records = {
        "b": CatalogRecord(work_id=_work_id(2), title="B",
                           edition_of=_work_id(1)),
    }
    assert node.records_for(_work_id(1)) == []
    assert [r.title for r in node.records_for(_work_id(2))] == ["B"]
    assert [r.title for r in node.editions_of(_work_id(1))] == ["B"]


def test_single_work_lookup_is_not_linear_in_catalog_size():
    node = Node()
    for i in range(50000):
        node.records[f"r{i}"] = CatalogRecord(
            work_id=_work_id(i), title=f"Work {i}",
            edition_of=_work_id(i + 1) if i % 10 == 0 else "")
    started = time.monotonic()
    for i in range(200):
        assert len(node.records_for(_work_id(i * 37 % 50000))) == 1
        node.editions_of(_work_id(i * 53 % 50000))
    elapsed = time.monotonic() - started
    # The scans took ~1.8 s for the lookups alone at this size;
    # indexed answers are milliseconds. The bound stays loose for
    # slow machines while still failing on the scanning shape.
    assert elapsed < 0.5
