"""Local peer reputation (v0.3 spam-resistance slice).

Before this slice sync-known dialed known peers in announcement
order and paid a full timeout for every dead address, every round;
a peer serving corrupt chunks was asked first again next time.
Reputation remembers only what this shelf observed at each address,
orders dialing by it, and backs off repeatedly failing addresses —
never shared, and never a substitute for verification.
"""

import time

import pytest

from cypherlibrary import Identity, Node, announce, serve_in_thread
from cypherlibrary.cli import main
from cypherlibrary.reputation import (
    BACKOFF_MAX_SECONDS,
    ReputationBook,
    sanitize_reputation,
)

DATA = b"A" * 100 + b"B" * 100 + b"C" * 100


def origin_with_work(name="origin"):
    origin = Node(name)
    record = origin.add_work(
        DATA, Identity.generate(), title="Reputed Work", chunk_size=100)
    return origin, record


def test_score_counts_outcomes_and_bad_chunks_heavily():
    book = ReputationBook()
    assert book.score("http://peer.example:8788") == 0  # unknown: neutral
    book.record_catalog_ok("http://peer.example:8788/", now=100)
    for _ in range(25):
        book.record_chunk("http://peer.example:8788", good=True, now=100)
    assert book.score("http://peer.example:8788") == 1 + 2
    book.record_chunk("http://peer.example:8788", good=False, now=100)
    assert book.score("http://peer.example:8788") == 3 - 5
    # Invalid addresses are never recorded.
    book.record_catalog_failed("ftp://peer.example", now=100)
    book.record_catalog_failed("http://user:pass@peer.example", now=100)
    assert len(book) == 1


def test_backoff_is_bounded_and_success_resets_it():
    book = ReputationBook()
    address = "http://dead.example:8788"
    for i in range(2):
        book.record_catalog_failed(address, now=1000 + i)
    assert not book.in_backoff(address, now=1002)
    book.record_catalog_failed(address, now=1002)
    assert book.in_backoff(address, now=1002 + 59)
    assert not book.in_backoff(address, now=1002 + 60)
    for i in range(30):
        book.record_catalog_failed(address, now=2000 + i)
    entry = book.get(address)
    assert entry.backoff_until() == entry.last_failure + BACKOFF_MAX_SECONDS
    book.record_catalog_ok(address, now=3000)
    assert entry.consecutive_failures == 0
    assert not book.in_backoff(address, now=3000)


def test_sanitize_drops_hostile_entries():
    now = 1_000_000
    raw = [
        {"address": "http://good.example:8788", "catalog_ok": 3},
        {"address": "http://future.example:8788", "catalog_failed": 9,
         "consecutive_failures": 9, "last_failure": now + 10**9},
        {"address": "not a url", "catalog_ok": 1},
        {"address": "http://bool.example:8788", "catalog_ok": True},
        {"address": "http://neg.example:8788", "catalog_ok": -5},
        "garbage",
        {"address": "http://good.example:8788", "catalog_ok": 99},
    ]
    entries = sanitize_reputation(raw, now)
    assert list(entries) == ["http://good.example:8788"]
    assert entries["http://good.example:8788"].catalog_ok == 3
    assert sanitize_reputation({"not": "a list"}, now) == {}
    assert sanitize_reputation(None, now) == {}


def test_sync_records_catalog_and_chunk_outcomes(tmp_path):
    origin, record = origin_with_work()
    server, url = serve_in_thread(origin)
    try:
        shelf = Node("shelf", path=tmp_path / "shelf")
        shelf.sync_from_url(url)
        entry = shelf.reputation.get(url)
        assert entry.catalog_ok == 1 and entry.catalog_failed == 0
        assert entry.good_chunks == 3 and entry.bad_chunks == 0
        assert shelf.get_work(record.work_id) == DATA
        # Persisted across restarts.
        reopened = Node("shelf", path=tmp_path / "shelf")
        assert reopened.reputation.get(url).good_chunks == 3
        assert reopened.stats()["peers_with_reputation"] == 1
    finally:
        server.shutdown()


def test_failed_sync_records_failure_and_persists_it(tmp_path):
    shelf = Node("shelf", path=tmp_path / "shelf")
    with pytest.raises(Exception):
        shelf.sync_from_url("http://127.0.0.1:1", timeout=1.0)
    entry = shelf.reputation.get("http://127.0.0.1:1")
    assert entry.catalog_failed == 1 and entry.consecutive_failures == 1
    reopened = Node("shelf", path=tmp_path / "shelf")
    assert reopened.reputation.get("http://127.0.0.1:1").catalog_failed == 1


def test_corrupt_reputation_file_loads_empty(tmp_path):
    path = tmp_path / "shelf"
    path.mkdir()
    (path / "reputation.json").write_text("{not json", encoding="utf-8")
    node = Node("shelf", path=path)
    assert len(node.reputation) == 0


def test_sync_known_skips_backoff_and_force_dials(tmp_path):
    origin, record = origin_with_work()
    server, url = serve_in_thread(origin)
    try:
        shelf = Node("shelf", path=tmp_path / "shelf")
        shelf.add_peer_announcement(
            announce(Identity.generate(), "origin", [url]))
        now = int(time.time())
        for _ in range(3):
            shelf.reputation.record_catalog_failed(url, now=now)
        report = shelf.sync_from_known_peers(allow_private=True)
        assert report["peers_skipped_backoff"] == 1
        assert report["peers_tried"] == 0
        assert not shelf.has_work(record.work_id)
        report = shelf.sync_from_known_peers(
            allow_private=True, force=True)
        assert report["peers_synced"] == 1
        assert shelf.has_work(record.work_id)
        # Success cleared the failure streak.
        assert shelf.reputation.get(url).consecutive_failures == 0
    finally:
        server.shutdown()


def test_sync_known_prefers_better_address_of_same_peer(tmp_path):
    origin, record = origin_with_work()
    server, url = serve_in_thread(origin)
    try:
        shelf = Node("shelf", path=tmp_path / "shelf")
        # Dead address announced first, live one second.
        shelf.add_peer_announcement(announce(
            Identity.generate(), "origin", ["http://127.0.0.1:1", url]))
        now = int(time.time())
        for _ in range(3):
            shelf.reputation.record_catalog_failed(
                "http://127.0.0.1:1", now=now)
        report = shelf.sync_from_known_peers(allow_private=True)
        assert report["peers_synced"] == 1
        assert report["peers_skipped_backoff"] == 0
        assert shelf.has_work(record.work_id)
    finally:
        server.shutdown()


def test_reputation_is_not_in_catalog_bundle(tmp_path):
    from cypherlibrary import export_bundle

    origin, _record = origin_with_work()
    server, url = serve_in_thread(origin)
    try:
        shelf = Node("shelf", path=tmp_path / "shelf")
        shelf.sync_from_url(url)
        bundle = export_bundle(shelf)
        assert b"reputation" not in bundle
        assert url.encode() not in bundle
    finally:
        server.shutdown()


def test_cli_reputation_list_and_reset(tmp_path, capsys):
    data = tmp_path / "shelf"
    node = Node("shelf", path=data)
    node.reputation.record_catalog_ok("http://peer.example:8788",
                                      now=int(time.time()))
    node._save()
    assert main(["--data", str(data), "reputation", "list"]) == 0
    out = capsys.readouterr().out
    assert "http://peer.example:8788 score=1" in out
    assert "never shared" in out
    assert main(["--data", str(data), "reputation", "reset",
                 "http://peer.example:8788"]) == 0
    assert main(["--data", str(data), "reputation", "list"]) == 0
    assert "No peer reputation yet" in capsys.readouterr().out
    assert main(["--data", str(data), "reputation", "reset",
                 "http://peer.example:8788"]) == 1
