"""Reputation keys are canonical addresses, not spellings.

Reproduced first: reputation was keyed by the address as written
(trailing slashes aside), so a dead or corrupt-serving peer shed
its backoff and score by re-announcing the same endpoint respelled
— host case, trailing dot, default port, an alternate IP-literal
spelling, dot segments in the path — and a thousand query-string
respellings of one address filled the capped file and evicted
every real entry. The key is now the canonical endpoint, and an
address carrying a query is not recorded at all: folding it onto
the bare address would let a hostile announcement poison a
healthy shelf's history, since sync appends "/catalog" after the
query and the fetch cannot reach the shelf.
"""

import time

from cypherlibrary import Identity, Node, announce
from cypherlibrary.reputation import (
    ReputationBook,
    normalize_address,
    sanitize_reputation,
)

NOW = 1_000_000


def test_respelled_endpoint_keeps_its_history_and_backoff():
    book = ReputationBook()
    for i in range(3):
        book.record_catalog_failed("http://Dead.Example:80", now=NOW + i)
    for variant in (
        "http://dead.example",
        "http://dead.example./",
        "http://DEAD.example:80/",
        "http://dead.example:080",
        "http://dead.example/.",
        "http://dead.example/%2e",
    ):
        assert book.in_backoff(variant, NOW + 10), variant
        assert book.score(variant) == -6, variant
    assert len(book) == 1
    # A success under any spelling clears the one streak.
    book.record_catalog_ok("http://dead.example./", now=NOW + 100)
    assert not book.in_backoff("http://dead.example", NOW + 100)
    assert len(book) == 1


def test_ip_literal_spellings_are_one_peer():
    book = ReputationBook()
    book.record_catalog_failed("http://127.0.0.1:8787", now=NOW)
    for variant in (
        "http://127.1:8787",
        "http://2130706433:8787",
        "http://0x7f000001:8787",
        "http://0177.0.0.1:8787",
        "http://[0:0:0:0:0:ffff:7f00:1]:8787",
        "http://%31%32%37.0.0.1:8787",
    ):
        assert book.get(variant) is not None, variant
        assert book.score(variant) == -2, variant
    assert len(book) == 1
    assert normalize_address("http://[0:0::1]:8787") == \
        normalize_address("http://[::1]:8787")
    assert normalize_address("https://shelf.example:443") == \
        normalize_address("https://shelf.example")
    # A non-default port is a different endpoint, kept apart.
    assert normalize_address("http://127.0.0.1:8788") != \
        normalize_address("http://127.0.0.1:8787")


def test_path_prefix_canonicalised_but_not_merged():
    assert normalize_address("http://host/a/./b/../shelf/") == \
        "http://host/a/shelf"
    assert normalize_address("http://host/%73helf") == \
        "http://host/shelf"
    assert normalize_address("http://host//shelf//") == \
        "http://host/shelf"
    # Genuinely different prefixes stay different peers: shelves
    # behind one reverse proxy are told apart by the prefix, an
    # encoded slash is data rather than a separator, and
    # ;-parameters name a different route.
    assert normalize_address("http://host/shelf-a") != \
        normalize_address("http://host/shelf-b")
    assert normalize_address("http://host/shelf%2fsub") != \
        normalize_address("http://host/shelf/sub")
    assert normalize_address("http://host/shelf;foo") != \
        normalize_address("http://host/shelf")


def test_query_address_is_not_recorded_and_cannot_poison():
    book = ReputationBook()
    book.record_catalog_ok("http://good.example:8788", now=NOW)
    # Failures at the healthy shelf's address with a query attached
    # (a hostile announcement can mint exactly that) record
    # nothing: the fetch never reached the shelf, so its history
    # must not move.
    for i in range(5):
        book.record_catalog_failed(
            f"http://good.example:8788?x={i}", now=NOW + 1 + i)
    entry = book.get("http://good.example:8788")
    assert entry.catalog_ok == 1 and entry.catalog_failed == 0
    assert not book.in_backoff("http://good.example:8788", NOW + 10)
    assert len(book) == 1
    # Nor can query respellings fill the capped file and evict
    # real entries, as they did when keyed as written.
    for i in range(1_005):
        book.record_catalog_failed(
            f"http://dead.example:8788?x={i}", now=NOW + 10 + i)
    assert book.get("http://good.example:8788") is not None
    assert len(book) == 1


def test_sanitize_merges_respellings_newest_wins():
    raw = [
        {"address": "http://Dead.Example:80", "catalog_failed": 3,
         "consecutive_failures": 3, "last_failure": NOW - 100,
         "last_seen": NOW - 100},
        {"address": "http://dead.example./", "catalog_ok": 7,
         "last_seen": NOW - 10},
        {"address": "http://dead.example?x=1", "catalog_failed": 9,
         "consecutive_failures": 9, "last_failure": NOW - 5,
         "last_seen": NOW - 5},
    ]
    entries = sanitize_reputation(raw, NOW)
    assert list(entries) == ["http://dead.example"]
    assert entries["http://dead.example"].catalog_ok == 7


def test_sync_known_backoff_survives_respelled_announcement():
    shelf = Node("shelf")
    now = int(time.time())
    for _ in range(3):
        shelf.reputation.record_catalog_failed(
            "http://127.0.0.1:1", now=now)
    # The same dead endpoint re-announced in another spelling is
    # still in backoff, not a fresh peer worth a full timeout.
    shelf.add_peer_announcement(announce(
        Identity.generate(), "dead", ["http://127.1:1"]))
    report = shelf.sync_from_known_peers(allow_private=True)
    assert report["peers_skipped_backoff"] == 1
    assert report["peers_tried"] == 0


def test_reset_by_any_spelling():
    book = ReputationBook()
    book.record_catalog_ok("http://peer.example:8788", now=NOW)
    assert book.reset("http://PEER.example.:8788/") == 1
    assert len(book) == 0
