"""Derived-state hardening: reputation.json and holdings.json.

Both files travel in backups and copied shelves and are loaded as
local observation state, so they arrive as hostile input. A
dedicated pass reproduced, before fixing: reputation timestamps
capped like counters on load (every epoch time became January
1970, so backoff never survived a restart and freshness ordering
compared equal stamps), an older duplicate address rolling a peer
back, zero-observation entries with fresh stamps evicting every
real entry at the cap, field combinations the writer can never
produce loading as written, a counter at the cap pinning dialing
order through hundreds of thousands of contrary observations,
addresses carrying bidi/C1 characters that `reputation list`
prints, an unbounded load scan (300k entries, ~6 s of URL parsing
at startup), holdings caps sliced before validation so junk
placed first evicted real sightings, cleaned-label collisions
letting an older sighting overwrite a newer one, and expired
sightings loading and filling the caps against new works.

Saving needed no fix: both files already go through statefile.py's
atomic replace (exclusively created temporary file, planted
symlink replaced rather than followed), and labels were already
cleaned of control/bidi characters. One test locks the save
behaviour in for these two files specifically.
"""

import json
import time

from cypherlibrary import Node
from cypherlibrary.health import (
    HOLDING_FRESH_SECONDS,
    MAX_HOLDERS_PER_WORK,
    MAX_HOLDING_WORKS,
    record_observation,
    sanitize_holdings,
)
from cypherlibrary.reputation import (
    MAX_REPUTATION_ENTRIES,
    ReputationBook,
    sanitize_reputation,
)

NOW = 1_800_000_000
WORK = "cl1-" + "a" * 64


def rep(address, **fields):
    entry = {
        "address": address,
        "catalog_ok": 0,
        "catalog_failed": 0,
        "consecutive_failures": 0,
        "good_chunks": 0,
        "bad_chunks": 0,
        "last_seen": NOW - 10,
        "last_failure": 0,
    }
    entry.update(fields)
    return entry


def test_reputation_timestamps_survive_reload_and_backoff_with_them():
    book = ReputationBook()
    for _ in range(5):
        book.record_catalog_failed("http://dead.example", now=NOW)
    assert book.in_backoff("http://dead.example", NOW)
    loaded = ReputationBook(sanitize_reputation(
        json.loads(json.dumps(book.to_list())), NOW))
    entry = loaded.get("http://dead.example")
    assert entry.last_seen == NOW
    assert entry.last_failure == NOW
    assert loaded.in_backoff("http://dead.example", NOW)


def test_reputation_newest_duplicate_wins():
    entries = sanitize_reputation([
        rep("http://a.example", catalog_failed=5,
            consecutive_failures=5, last_failure=NOW - 5,
            last_seen=NOW - 100),
        # Same address, trailing-slash spelling, newer sighting.
        rep("http://a.example/", catalog_ok=50, last_seen=NOW - 1),
        # Older copy after the newer one must not roll it back.
        rep("http://a.example", catalog_failed=9,
            consecutive_failures=9, last_failure=NOW - 50,
            last_seen=NOW - 50),
    ], NOW)
    entry = entries["http://a.example"]
    assert entry.catalog_ok == 50
    assert entry.consecutive_failures == 0


def test_reputation_zero_observation_junk_cannot_evict_real_entries():
    raw = [rep(f"http://junk{i}.example", last_seen=NOW)
           for i in range(MAX_REPUTATION_ENTRIES)]
    raw.append(rep("http://real.example", catalog_ok=10,
                   last_seen=NOW - 1000))
    entries = sanitize_reputation(raw, NOW)
    assert "http://real.example" in entries
    assert len(entries) == 1  # no observation recorded: dropped


def test_reputation_inconsistent_fields_are_restored_not_trusted():
    entries = sanitize_reputation([
        # Streak longer than the failures counted.
        rep("http://a.example", catalog_failed=1,
            consecutive_failures=99, last_failure=NOW - 1),
        # Failure time with no failure counted.
        rep("http://b.example", catalog_ok=1, last_failure=NOW - 1),
        # Streak with no failure time: backoff cannot be computed.
        rep("http://c.example", catalog_failed=3,
            consecutive_failures=3, last_failure=0),
        # Failure after the last sighting: a failure is a sighting.
        rep("http://d.example", catalog_failed=3,
            consecutive_failures=3, last_failure=NOW - 1,
            last_seen=NOW - 10_000),
    ], NOW)
    assert entries["http://a.example"].consecutive_failures == 1
    assert entries["http://b.example"].last_failure == 0
    assert entries["http://c.example"].consecutive_failures == 0
    assert entries["http://d.example"].last_seen == NOW - 1


def test_reputation_score_saturates_so_counters_cannot_pin_order():
    entries = sanitize_reputation([
        rep("http://planted.example", catalog_ok=10**9,
            good_chunks=10**9),
        rep("http://corrupt.example", bad_chunks=10**9),
        rep("http://failing.example", catalog_failed=10**9,
            consecutive_failures=3, last_failure=NOW - 1),
    ], NOW)
    # Bounded weight in both directions: contrary observations a
    # shelf can actually make move the order again.
    assert entries["http://planted.example"].score == 110
    assert entries["http://corrupt.example"].score == -100
    assert entries["http://failing.example"].score == -100


def test_reputation_unprintable_addresses_are_not_recorded():
    for address in ("http://a.example/\u202egnp.exe",
                    "http://a.example/\u009b31mred",
                    "http://a.example/\u200bpath",
                    "http://\u202ea.example"):
        assert sanitize_reputation(
            [rep(address, catalog_ok=1)], NOW) == {}
        book = ReputationBook()
        book.record_catalog_ok(address, now=NOW)
        assert len(book) == 0


def test_reputation_load_scan_is_bounded(monkeypatch):
    import cypherlibrary.reputation as reputation

    monkeypatch.setattr(reputation, "MAX_REPUTATION_SCANNED", 10)
    raw = [rep(f"http://junk{i}.example") for i in range(10)]
    raw.append(rep("http://real.example", catalog_ok=1))
    # Past the scan bound nothing is read, however valid: a file
    # this shelf wrote never holds more than the entry cap.
    assert sanitize_reputation(raw, NOW) == {}
    # Inside the bound, invalid entries consume no kept slot.
    raw = ["garbage", {"address": "not a url"}] + raw[2:9] + \
        [rep("http://real.example", catalog_ok=1)]
    assert "http://real.example" in sanitize_reputation(raw, NOW)


def test_holdings_junk_first_cannot_evict_real_sightings():
    holders = {f"junk{i}": {"served_at": None, "claimed_at": None}
               for i in range(MAX_HOLDERS_PER_WORK)}
    holders["also-junk"] = "not-a-dict"
    holders["http://real.example"] = {"served_at": NOW - 5,
                                      "claimed_at": None}
    raw = {f"junk{i}": {"x": {"served_at": NOW, "claimed_at": None}}
           for i in range(2000)}
    raw[WORK] = holders
    holdings = sanitize_holdings(raw, NOW)
    assert holdings[WORK] == {
        "http://real.example": {"served_at": NOW - 5,
                                "claimed_at": None}}


def test_holdings_holder_cap_keeps_freshest_not_first():
    holders = {f"http://peer{i}.example":
               {"served_at": NOW - 10_000 + i, "claimed_at": None}
               for i in range(MAX_HOLDERS_PER_WORK)}
    holders["http://fresh.example"] = {"served_at": NOW,
                                       "claimed_at": None}
    holdings = sanitize_holdings({WORK: holders}, NOW)
    kept = holdings[WORK]
    assert len(kept) == MAX_HOLDERS_PER_WORK
    assert "http://fresh.example" in kept
    assert "http://peer0.example" not in kept  # stalest dropped


def test_holdings_cleaned_label_collision_merges_newest():
    holdings = sanitize_holdings({WORK: {
        "shelf\x01a": {"served_at": NOW - 5, "claimed_at": None},
        "shelf?a": {"served_at": NOW - 90_000,
                    "claimed_at": NOW - 90_000},
        "  http://a.example  ": {"served_at": NOW - 5,
                                 "claimed_at": None},
        "http://a.example": {"served_at": NOW - 90_000,
                             "claimed_at": NOW - 7},
    }}, NOW)
    assert holdings[WORK]["shelf?a"] == {
        "served_at": NOW - 5, "claimed_at": NOW - 90_000}
    assert holdings[WORK]["http://a.example"] == {
        "served_at": NOW - 5, "claimed_at": NOW - 7}


def test_holdings_expired_sightings_drop_on_load_and_free_the_cap():
    stale_at = NOW - HOLDING_FRESH_SECONDS - 1
    raw = {f"cl1-{i:064x}": {"http://x.example":
                             {"served_at": stale_at,
                              "claimed_at": None}}
           for i in range(MAX_HOLDING_WORKS)}
    holdings = sanitize_holdings(raw, NOW)
    assert holdings == {}
    # A sighting exactly at the window edge still counts, matching
    # prune_holdings.
    edge = NOW - HOLDING_FRESH_SECONDS
    holdings = sanitize_holdings(
        {WORK: {"http://x.example": {"served_at": edge,
                                     "claimed_at": None}}}, NOW)
    assert holdings[WORK]["http://x.example"]["served_at"] == edge
    # And a new work can be recorded after the expired load.
    assert record_observation(holdings, "cl1-" + "f" * 64,
                              "http://y.example", served=True, now=NOW)


def test_record_observation_prunes_expired_before_refusing_at_cap():
    stale_at = NOW - HOLDING_FRESH_SECONDS - 1
    holdings = {f"cl1-{i:064x}": {"http://x.example":
                                  {"served_at": stale_at,
                                   "claimed_at": None}}
                for i in range(MAX_HOLDING_WORKS)}
    assert record_observation(holdings, WORK, "http://y.example",
                              served=True, now=NOW)
    assert holdings[WORK]["http://y.example"]["served_at"] == NOW


def test_derived_files_save_through_planted_symlink_not_onto_it(tmp_path):
    # Already sound via statefile.py; locked in for these two files.
    shelf = tmp_path / "shelf"
    shelf.mkdir()
    victim = tmp_path / "victim.txt"
    victim.write_text("do not overwrite", encoding="utf-8")
    for name in ("holdings.json", "reputation.json"):
        (shelf / name).symlink_to(victim)
    node = Node("shelf", path=shelf)
    node.reputation.record_catalog_ok("http://peer.example",
                                      now=int(time.time()))
    node._save()
    assert victim.read_text(encoding="utf-8") == "do not overwrite"
    for name in ("holdings.json", "reputation.json"):
        assert not (shelf / name).is_symlink()
