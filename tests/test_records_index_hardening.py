"""Grouping records by work once, not rescanning per work.

Reproduced before the fix: ``replication_health`` asked
``records_for`` (a full catalog scan) for every work, so the report
cost quadratic time in catalog size — 8,000 records took ~4.3 s,
and a catalog near the 100,000-record per-sync cap would take
minutes for ``health`` alone. Full-text search, edition linking,
and packaging a starter commons (up to 10,000 listed works) had
the same shape. These tests pin the grouped answers to the naive
per-work scans and keep a timing regression on the health report.
"""

import hashlib
import time

from cypherlibrary.catalog import CatalogRecord
from cypherlibrary.node import Node


def _work_id(i):
    return "cl1-" + hashlib.sha256(str(i).encode()).hexdigest()


def _node_with_records(count):
    node = Node()
    for i in range(count):
        record = CatalogRecord(work_id=_work_id(i), title=f"Work {i}")
        node.records[f"r{i}"] = record
    return node


def test_records_by_work_matches_naive_scan():
    node = _node_with_records(50)
    # A second curator's record for one work, appended later: order
    # within the group must stay catalog order.
    extra = CatalogRecord(work_id=_work_id(7), title="Work 7, again")
    node.records["extra"] = extra
    grouped = node.records_by_work()
    for i in range(50):
        assert grouped[_work_id(i)] == node.records_for(_work_id(i))
    assert grouped[_work_id(7)][-1] is extra


def test_health_titles_match_naive_scan():
    node = _node_with_records(200)
    rows = {row["work_id"]: row for row in node.replication_health()}
    assert len(rows) == 200
    for i in range(200):
        assert rows[_work_id(i)]["title"] == f"Work {i}"


def test_health_report_is_not_quadratic():
    node = _node_with_records(8000)
    started = time.monotonic()
    rows = node.replication_health()
    elapsed = time.monotonic() - started
    assert len(rows) == 8000
    # The per-work rescan took ~4.3 s at this size; grouping once
    # is milliseconds. The bound stays loose for slow machines
    # while still failing on the quadratic shape.
    assert elapsed < 2.0


def test_editions_of_matches_naive_scan():
    node = _node_with_records(30)
    target = _work_id(3)
    other = _work_id(9)
    # A record of another work naming the target as its edition,
    # and a record of the target naming the other work.
    node.records["link-in"] = CatalogRecord(
        work_id=other, title="Other edition", edition_of=target)
    node.records["link-out"] = CatalogRecord(
        work_id=target, title="Target, other edition",
        edition_of=other)

    def naive(work_id):
        linked = []
        for record in node.records.values():
            if record.edition_of == work_id:
                linked.append(record)
            elif record.work_id == work_id and record.edition_of:
                linked.extend(node.records_for(record.edition_of))
        return linked

    assert node.editions_of(target) == naive(target)
    assert node.editions_of(other) == naive(other)
    assert node.editions_of(_work_id(0)) == []
