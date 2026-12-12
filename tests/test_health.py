"""Replication health (v0.3 first slice).

Before this slice nothing counted how many sources held a work, so an
under-replicated work could vanish unnoticed. Sightings gathered
during sync come in two strengths: served (seen serving verified
chunks — counted) and claimed (offered a manifest — never counted,
because listing a manifest proves nothing about holding its chunks).
"""

import json
import time

from cypherlibrary import Identity, Node, serve_in_thread
from cypherlibrary.cli import main
from cypherlibrary.health import (
    HOLDING_FRESH_SECONDS,
    MAX_HOLDERS_PER_WORK,
    record_observation,
    sanitize_holdings,
)

DATA = b"A" * 100 + b"B" * 100 + b"C" * 100


def origin_with_work(name="origin"):
    origin = Node(name)
    record = origin.add_work(
        DATA, Identity.generate(), title="Fragile Work", chunk_size=100)
    return origin, record


def health_row(node, work_id, **kwargs):
    rows = node.replication_health(**kwargs)
    return next(row for row in rows if row["work_id"] == work_id)


def test_sync_counts_local_copy_plus_serving_source():
    origin, record = origin_with_work()
    shelf = Node("shelf")
    shelf.sync_from(origin)
    row = health_row(shelf, record.work_id)
    assert row["held_here"] and row["known_copies"] == 2
    assert row["served_holders"] == ["node:origin"]
    assert row["status"] == "at-risk"  # below the default 3
    assert health_row(shelf, record.work_id, min_copies=2)["status"] == "ok"


def test_catalog_only_work_is_an_orphan():
    origin, record = origin_with_work()
    shelf = Node("shelf", accept_work=lambda record: False)
    shelf.sync_from(origin)  # catalog replicates, chunks do not
    # The origin was still seen holding it in-process, so one known
    # copy exists — elsewhere. With no sighting at all it is orphan.
    row = health_row(shelf, record.work_id)
    assert not row["held_here"] and row["known_copies"] == 1
    shelf.holdings.clear()
    row = health_row(shelf, record.work_id)
    assert row["known_copies"] == 0 and row["status"] == "orphan"


def test_manifest_claim_over_http_is_not_counted_as_a_copy():
    # A shelf that lists the manifest but withholds every chunk must
    # not inflate the copy count: claims are reported, never counted.
    origin, record = origin_with_work()
    withholding = Node("withholding")
    withholding.records.update(origin.records)
    withholding.manifests.update(origin.manifests)
    server, url = serve_in_thread(withholding)
    try:
        shelf = Node("shelf")
        shelf.sync_from_url(url)
    finally:
        server.shutdown()
    row = health_row(shelf, record.work_id)
    assert row["claimed_holders"] == [url]
    assert row["served_holders"] == []
    assert row["known_copies"] == 0 and row["status"] == "orphan"


def test_serving_peer_over_http_counts_and_claim_is_absorbed():
    origin, record = origin_with_work()
    server, url = serve_in_thread(origin)
    try:
        shelf = Node("shelf")
        shelf.sync_from_url(url)
    finally:
        server.shutdown()
    row = health_row(shelf, record.work_id)
    assert row["held_here"] and row["known_copies"] == 2
    assert row["served_holders"] == [url]
    assert row["claimed_holders"] == []  # served is the stronger sighting


def test_partial_source_counts_as_a_source_not_a_full_copy():
    origin, record = origin_with_work()
    cids = origin.manifests[record.work_id].chunk_ids
    partial = Node("partial")
    partial.records.update(origin.records)
    partial.manifests.update(origin.manifests)
    partial.chunks = {cids[0]: origin.chunks[cids[0]]}
    shelf = Node("shelf")
    shelf.sync_from(partial)
    row = health_row(shelf, record.work_id)
    assert row["pending_here"] and not row["held_here"]
    assert row["served_holders"] == ["node:partial"]
    assert row["known_copies"] == 1


def test_stale_sightings_expire_and_are_pruned(tmp_path):
    origin, record = origin_with_work()
    shelf = Node("shelf", path=tmp_path)
    shelf.sync_from(origin)
    later = int(time.time()) + HOLDING_FRESH_SECONDS + 1
    row = health_row(shelf, record.work_id, now=later)
    assert row["served_holders"] == []
    assert row["known_copies"] == 1  # only this shelf, still holding
    assert shelf.holdings == {}  # pruned, not merely hidden
    reloaded = Node("shelf", path=tmp_path)
    assert reloaded.holdings == {}


def test_sightings_persist_across_restarts(tmp_path):
    origin, record = origin_with_work()
    shelf = Node("shelf", path=tmp_path)
    shelf.sync_from(origin)
    reloaded = Node("shelf", path=tmp_path)
    row = health_row(reloaded, record.work_id)
    assert row["served_holders"] == ["node:origin"]
    assert row["known_copies"] == 2


def test_fresh_claim_never_refreshes_a_stale_served_sighting():
    holdings = {}
    work_id = "cl1-" + "a" * 64
    assert record_observation(
        holdings, work_id, "http://peer.example", served=True, now=1_000)
    assert record_observation(
        holdings, work_id, "http://peer.example", served=False, now=2_000)
    entry = holdings[work_id]["http://peer.example"]
    assert entry == {"served_at": 1_000, "claimed_at": 2_000}


def test_holder_cap_evicts_stalest_and_labels_are_sanitized():
    holdings = {}
    work_id = "cl1-" + "b" * 64
    for index in range(MAX_HOLDERS_PER_WORK):
        record_observation(
            holdings, work_id, f"http://peer-{index}.example",
            served=True, now=1_000 + index)
    record_observation(
        holdings, work_id, "http://new.example", served=True, now=9_999)
    holders = holdings[work_id]
    assert len(holders) == MAX_HOLDERS_PER_WORK
    assert "http://peer-0.example" not in holders  # stalest evicted
    assert "http://new.example" in holders
    record_observation(
        holdings, work_id, "evil\x1b[2Jname", served=True, now=10_000)
    assert all("\x1b" not in label for label in holdings[work_id])


def test_hostile_holdings_file_loses_sightings_not_books(tmp_path):
    origin, record = origin_with_work()
    shelf = Node("shelf", path=tmp_path)
    shelf.sync_from(origin)
    (tmp_path / "holdings.json").write_text(json.dumps({
        record.work_id: {
            "http://future.example": {
                "served_at": int(time.time()) + 10**9, "claimed_at": None},
            "http://ok.example": {"served_at": int(time.time()),
                                  "claimed_at": "yesterday"},
            "": {"served_at": 1},
        },
        "not-a-work-id": {"http://x.example": {"served_at": 1}},
        "cl1-" + "c" * 64: "garbage",
    }), encoding="utf-8")
    reloaded = Node("shelf", path=tmp_path)
    assert reloaded.get_work(record.work_id) == DATA  # books intact
    holders = reloaded.holdings[record.work_id]
    assert list(holders) == ["http://ok.example"]  # future-dated dropped
    assert holders["http://ok.example"]["claimed_at"] is None
    assert sanitize_holdings("garbage", now=1) == {}


def test_manifest_without_a_record_records_no_sighting():
    # Invented work IDs in a peer catalog must not fill holdings:
    # sightings attach only to works known from a verified record.
    origin, record = origin_with_work()
    spammer = Node("spammer")
    spammer.manifests.update(origin.manifests)  # manifest, no record
    server, url = serve_in_thread(spammer)
    try:
        shelf = Node("shelf")
        shelf.sync_from_url(url)
    finally:
        server.shutdown()
    assert shelf.holdings == {}
    assert shelf.replication_health() == []


def test_health_cli_lists_orphans_and_summary(tmp_path, capsys):
    data_dir = tmp_path / "shelf"
    work = tmp_path / "work.txt"
    work.write_bytes(DATA)
    assert main(["--data", str(data_dir), "add", str(work),
                 "--title", "Fragile Work"]) == 0
    capsys.readouterr()
    assert main(["--data", str(data_dir), "health"]) == 0
    out = capsys.readouterr().out
    assert "at-risk: Fragile Work — 1 known copy" in out
    assert "keep pinning it" in out
    assert "1 known work(s), 0 orphan(s), 1 at risk" in out
    assert "not proven independent nodes" in out
    assert main(["--data", str(data_dir), "health",
                 "--min-copies", "0"]) == 1
