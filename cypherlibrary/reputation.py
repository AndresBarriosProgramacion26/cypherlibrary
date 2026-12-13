"""Local peer reputation: what this shelf itself has seen a peer do.

Until now ``sync-known`` dialed known peers in announcement order and
paid a full timeout for every dead address, every round, forever; a
peer that served corrupt chunks was asked first again next time.
This module remembers, per peer address, only outcomes this shelf
observed directly: catalog fetches that succeeded or failed, chunks
whose bytes hashed to the chunk ID asked for, and chunks whose bytes
did not. ``sync-known`` tries better peers first, picks a peer's
best-known address, and backs off an address that keeps failing;
chunk fetching asks better peers first. An explicit ``sync <url>``
is the operator's choice and is never skipped or reordered away.

Reputation is deliberately local and unsigned: it is never gossiped,
bundled, or exported. A shared reputation score would be a Sybil and
defamation machine — fresh keys are free, and a score nobody here
observed proves nothing. For the same reason a good score buys a
peer nothing but being asked first: every record, manifest, and
chunk is verified exactly as before, so a peer cannot earn its way
past a single check. A bad score likewise only delays: backoff is
bounded (at most one hour) and ``sync-known --force`` ignores it, so
a shelf that comes back is never locked out by its own history.

The file is derived state, like holdings sightings: corrupt or
hostile contents load as empty or drop entry by entry, deleting it
loses only ordering, and a backup leaves it out.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass

from .peers import is_valid_peer_address

MAX_REPUTATION_ENTRIES = 1_000
MAX_COUNT = 1_000_000
# Consecutive catalog failures before sync-known starts skipping an
# address, and the bounds of that skip: a minute, doubling per extra
# failure, never more than an hour.
BACKOFF_AFTER_FAILURES = 3
BACKOFF_BASE_SECONDS = 60
BACKOFF_MAX_SECONDS = 3600
# A timestamp slightly in the future is clock skew; far in the
# future is a hostile or corrupt file trying to pin a peer in
# backoff (or at the front of the queue) indefinitely.
MAX_CLOCK_SKEW_SECONDS = 3600


def normalize_address(address: object) -> str | None:
    """The reputation key for a peer base URL, or None when the
    address is not a valid peer address at all (such addresses are
    never recorded: a hostile announcement must not fill the file
    with keys sync would never dial). Trailing slashes do not make
    a different peer."""
    if not is_valid_peer_address(address):
        return None
    return str(address).rstrip("/")


@dataclass
class PeerReputation:
    address: str
    catalog_ok: int = 0
    catalog_failed: int = 0
    consecutive_failures: int = 0
    good_chunks: int = 0
    bad_chunks: int = 0
    last_seen: int = 0
    last_failure: int = 0

    @property
    def score(self) -> int:
        """Ordering score; unknown peers sit at 0. Catalog outcomes
        count once each, verified chunks count a little (a shelf
        that actually serves bytes is worth asking first, but volume
        must not drown out failures), and a chunk whose bytes do
        not hash to its ID counts heavily: that is corruption or
        dishonesty, not absence. A missing chunk counts for
        nothing — in multi-peer fetching most peers legitimately
        lack most chunks."""
        return (
            self.catalog_ok
            - 2 * self.catalog_failed
            + min(self.good_chunks, 100) // 10
            - 5 * self.bad_chunks
        )

    def backoff_until(self) -> int:
        """When sync-known may dial this address again (0 = now)."""
        if self.consecutive_failures < BACKOFF_AFTER_FAILURES:
            return 0
        extra = self.consecutive_failures - BACKOFF_AFTER_FAILURES
        wait = min(BACKOFF_BASE_SECONDS * 2 ** min(extra, 16),
                   BACKOFF_MAX_SECONDS)
        return self.last_failure + wait

    def in_backoff(self, now: int) -> bool:
        return now < self.backoff_until()

    def to_dict(self) -> dict:
        return {
            "address": self.address,
            "catalog_ok": self.catalog_ok,
            "catalog_failed": self.catalog_failed,
            "consecutive_failures": self.consecutive_failures,
            "good_chunks": self.good_chunks,
            "bad_chunks": self.bad_chunks,
            "last_seen": self.last_seen,
            "last_failure": self.last_failure,
        }


def _count(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    if value < 0:
        return None
    return min(value, MAX_COUNT)


def sanitize_reputation(raw: object, now: int) -> dict[str, PeerReputation]:
    """Load reputation from disk defensively: anything malformed is
    dropped entry by entry, never a crash and never a peer pinned
    by a crafted timestamp."""
    entries: dict[str, PeerReputation] = {}
    if not isinstance(raw, list):
        return entries
    for data in raw:
        if not isinstance(data, dict):
            continue
        address = normalize_address(data.get("address"))
        if address is None or address in entries:
            continue
        counts = {}
        for field in ("catalog_ok", "catalog_failed",
                      "consecutive_failures", "good_chunks", "bad_chunks",
                      "last_seen", "last_failure"):
            raw_value = data.get(field, 0)
            # Timestamps are checked before capping: a far-future
            # last_failure capped to MAX_COUNT would look like the
            # distant past and slip through.
            if field in ("last_seen", "last_failure") and \
                    isinstance(raw_value, int) and \
                    not isinstance(raw_value, bool) and \
                    raw_value > now + MAX_CLOCK_SKEW_SECONDS:
                counts = None
                break
            value = _count(raw_value)
            if value is None:
                counts = None
                break
            counts[field] = value
        if counts is None:
            continue
        entries[address] = PeerReputation(address=address, **counts)
    if len(entries) > MAX_REPUTATION_ENTRIES:
        freshest = sorted(entries.values(),
                          key=lambda e: e.last_seen, reverse=True)
        entries = {e.address: e for e in freshest[:MAX_REPUTATION_ENTRIES]}
    return entries


class ReputationBook:
    """Per-address outcomes this shelf observed, capped in size.

    Chunk outcomes are recorded from the parallel fetch workers, so
    every access is serialized on a lock: a lost increment would
    quietly rewrite what this shelf observed a peer do."""

    def __init__(self, entries: dict[str, PeerReputation] | None = None):
        self.entries: dict[str, PeerReputation] = entries or {}
        self._lock = threading.Lock()

    def __len__(self) -> int:
        with self._lock:
            return len(self.entries)

    def get(self, address: str) -> PeerReputation | None:
        key = normalize_address(address)
        with self._lock:
            return self.entries.get(key) if key else None

    def score(self, address: str) -> int:
        entry = self.get(address)
        return entry.score if entry else 0

    def in_backoff(self, address: str, now: int) -> bool:
        entry = self.get(address)
        return bool(entry and entry.in_backoff(now))

    def _entry(self, address: str, now: int) -> PeerReputation | None:
        key = normalize_address(address)
        if key is None:
            return None
        entry = self.entries.get(key)
        if entry is None:
            if len(self.entries) >= MAX_REPUTATION_ENTRIES:
                stalest = min(self.entries.values(),
                              key=lambda e: e.last_seen)
                del self.entries[stalest.address]
            entry = PeerReputation(address=key)
            self.entries[key] = entry
        entry.last_seen = max(entry.last_seen, now)
        return entry

    def record_catalog_ok(self, address: str, now: int) -> None:
        with self._lock:
            entry = self._entry(address, now)
            if entry is not None:
                entry.catalog_ok = min(entry.catalog_ok + 1, MAX_COUNT)
                entry.consecutive_failures = 0

    def record_catalog_failed(self, address: str, now: int) -> None:
        with self._lock:
            entry = self._entry(address, now)
            if entry is not None:
                entry.catalog_failed = min(entry.catalog_failed + 1, MAX_COUNT)
                entry.consecutive_failures = min(
                    entry.consecutive_failures + 1, MAX_COUNT)
                entry.last_failure = now

    def record_chunk(self, address: str, good: bool, now: int) -> None:
        with self._lock:
            entry = self._entry(address, now)
            if entry is None:
                return
            if good:
                entry.good_chunks = min(entry.good_chunks + 1, MAX_COUNT)
            else:
                entry.bad_chunks = min(entry.bad_chunks + 1, MAX_COUNT)

    def reset(self, address: str | None = None) -> int:
        """Forget one address, or all of them. Returns how many
        entries were dropped."""
        with self._lock:
            if address is None:
                dropped = len(self.entries)
                self.entries.clear()
                return dropped
            key = normalize_address(address)
            if key and self.entries.pop(key, None) is not None:
                return 1
            return 0

    def sorted_entries(self) -> list[PeerReputation]:
        with self._lock:
            return sorted(self.entries.values(),
                          key=lambda e: (-e.score, e.address))

    def to_list(self) -> list[dict]:
        with self._lock:
            return [e.to_dict() for e in sorted(
                self.entries.values(), key=lambda e: e.address)]
