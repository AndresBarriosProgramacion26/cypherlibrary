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
loses only ordering, and a backup leaves it out. It travels in
copied shelves, so loading treats it as hostile: the scan is
bounded, timestamps are validated as timestamps (never capped
like counters), the newest duplicate of an address wins, entries
recording no observation at all are dropped, fields the writer
keeps in agreement are restored rather than trusted, addresses
that cannot be printed as written are not recorded, and every
score term saturates so a planted or ancient counter cannot pin
a peer's place in the dialing order forever.

The address key is canonical, not as written: the same endpoint
spelled with different host case, a trailing dot, the scheme's
default port, an alternate IP-literal spelling, or dot segments
in the path is one peer with one history. Keyed as written, a
dead or corrupt-serving peer shed its backoff and score by
re-announcing a respelling, and a thousand respellings of one
address filled the file and evicted every real entry. An address
carrying a query string is not recorded at all: a shelf base URL
has no query (sync appends ``/catalog`` after it, so the fetch
cannot reach the shelf), and folding it onto the bare address
would let anyone poison a healthy shelf's history by announcing
its address with a query attached.
"""

from __future__ import annotations

import ipaddress
import re
import threading
from dataclasses import dataclass
from urllib.parse import unquote, urlsplit

from .peers import is_valid_peer_address, literal_ip_for_host

MAX_REPUTATION_ENTRIES = 1_000
MAX_COUNT = 1_000_000
# Entries examined on load. A file this shelf wrote holds at most
# MAX_REPUTATION_ENTRIES entries; examining far more than that is
# work a planted file makes startup do (address validation parses
# a URL per entry), so the scan is bounded and entries past it are
# not read. Invalid entries inside the scan do not consume kept
# slots, so junk ahead of a real entry cannot evict it.
MAX_REPUTATION_SCANNED = 10_000
# Score saturation: each outcome kind can move the ordering score
# only so far. Without this a planted (or merely ancient) counter
# at the cap pins a peer first — or last — through hundreds of
# thousands of contrary observations, long after the behaviour it
# recorded stopped. The counters themselves are kept as counted;
# only their ordering weight saturates.
SCORE_CATALOG_OK_CAP = 100
SCORE_CATALOG_FAILED_CAP = 50
SCORE_BAD_CHUNKS_CAP = 20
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

_UNRESERVED = frozenset(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")
_PERCENT_ESCAPE = re.compile(r"%([0-9A-Fa-f]{2})")
_HOSTNAME_CHARS = re.compile(r"^[a-z0-9._-]+$")


def _canonical_path(path: str) -> str:
    """The path prefix as the endpoint itself sees it: percent
    escapes of unreserved characters decoded (``%7e`` is ``~``,
    ``%2e`` is ``.``), other escapes kept with uppercase hex (an
    encoded slash stays encoded — it is data, not a separator),
    dot segments resolved, and empty segments collapsed. A
    genuinely different prefix stays a different peer: shelves
    behind one reverse proxy are told apart by exactly this."""
    def decode_escape(match: re.Match) -> str:
        char = chr(int(match.group(1), 16))
        return char if char in _UNRESERVED else "%" + match.group(1).upper()

    segments: list[str] = []
    for raw in path.split("/"):
        segment = _PERCENT_ESCAPE.sub(decode_escape, raw)
        if segment in ("", "."):
            continue
        if segment == "..":
            if segments:
                segments.pop()
            continue
        segments.append(segment)
    return "".join("/" + segment for segment in segments)


def _canonical_host(hostname: str) -> str | None:
    """One spelling per host: percent escapes decoded (the HTTP
    stack decodes them before dialing), case folded, trailing dot
    dropped, and every IP-literal spelling the resolver accepts
    (``127.1``, ``2130706433``, ``0x7f000001``, an expanded or
    IPv4-mapped IPv6 form) written as the address it names. None
    when decoding produces something that is not a hostname —
    such an address is not recorded rather than keyed on a guess."""
    host = hostname
    if "%" in host and ":" not in host:
        # A percent escape in a DNS name or IPv4 spelling; an IPv6
        # zone (``fe80::1%25eth0``) contains colons and is handled
        # by the literal-IP path below, zone and all.
        host = unquote(host)
        if not host.isascii() or any(
                not char.isprintable() for char in host):
            return None
    zone = ""
    if ":" in host and "%" in host:
        # An IPv6 zone travels percent-encoded in a URL
        # (%25eth0) or bare (%eth0); it is one zone.
        host, _, zone = host.replace("%25", "%", 1).partition("%")
        zone = "%" + zone
    host = host.lower().rstrip(".") + zone
    if not host:
        return None
    ip = literal_ip_for_host(host)
    if ip is not None:
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        return f"[{ip}]" if isinstance(ip, ipaddress.IPv6Address) else str(ip)
    if not _HOSTNAME_CHARS.match(host):
        return None
    return host


def normalize_address(address: object) -> str | None:
    """The reputation key for a peer base URL, or None when the
    address is not a valid peer address at all (such addresses are
    never recorded: a hostile announcement must not fill the file
    with keys sync would never dial). The key is canonical — see
    the module docstring — so respelling one endpoint does not
    mint a fresh peer with a clean history."""
    if not is_valid_peer_address(address):
        return None
    # Peer-address validation refuses ASCII controls and spaces,
    # but a URL can still carry C1 controls, bidirectional
    # overrides, and zero-width characters, and this address is
    # printed back to the operator (`reputation list`). An address
    # that cannot be shown as written is not recorded: ordering
    # for it is lost, the operator's terminal is not repainted.
    if any(not char.isprintable() for char in str(address)):
        return None
    # urlsplit, not urlparse: urlparse strips ;-parameters from
    # the last path segment, folding /shelf;foo onto /shelf —
    # a different route whose failures must not be recorded
    # against the shelf at /shelf.
    parsed = urlsplit(str(address))
    if parsed.query:
        # A shelf base URL has no query: sync appends "/catalog"
        # after it, so this address cannot reach a shelf, and its
        # failures say nothing about the bare address. Recording
        # it under the bare address would let a hostile
        # announcement poison a healthy shelf's backoff; recording
        # it as written would let query respellings fill the file.
        return None
    host = _canonical_host(parsed.hostname or "")
    if host is None:
        return None
    scheme = parsed.scheme.lower()
    port = parsed.port
    if port == (443 if scheme == "https" else 80):
        port = None
    authority = host if port is None else f"{host}:{port}"
    return f"{scheme}://{authority}{_canonical_path(parsed.path)}"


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
        lack most chunks. Every term saturates (see the SCORE_*
        caps): ordering weight is bounded even when a counter is
        not, so old behaviour cannot pin a peer's place forever."""
        return (
            min(self.catalog_ok, SCORE_CATALOG_OK_CAP)
            - 2 * min(self.catalog_failed, SCORE_CATALOG_FAILED_CAP)
            + min(self.good_chunks, 100) // 10
            - 5 * min(self.bad_chunks, SCORE_BAD_CHUNKS_CAP)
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


def _timestamp(value: object, now: int) -> int | None:
    """A persisted timestamp, or None when it is not one this shelf
    could have written. Timestamps are not counts: capping them at
    MAX_COUNT (as an earlier version did) turned every real epoch
    time into January 1970 on load, so backoff never survived a
    restart and freshness ordering compared equal stamps."""
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    if value < 0 or value > now + MAX_CLOCK_SKEW_SECONDS:
        return None
    return value


def sanitize_reputation(raw: object, now: int) -> dict[str, PeerReputation]:
    """Load reputation from disk defensively: anything malformed is
    dropped entry by entry, never a crash and never a peer pinned
    by a crafted timestamp."""
    entries: dict[str, PeerReputation] = {}
    if not isinstance(raw, list):
        return entries
    for data in raw[:MAX_REPUTATION_SCANNED]:
        if not isinstance(data, dict):
            continue
        address = normalize_address(data.get("address"))
        if address is None:
            continue
        counts = {}
        for field in ("catalog_ok", "catalog_failed",
                      "consecutive_failures", "good_chunks", "bad_chunks"):
            value = _count(data.get(field, 0))
            if value is None:
                counts = None
                break
            counts[field] = value
        if counts is None:
            continue
        last_seen = _timestamp(data.get("last_seen", 0), now)
        last_failure = _timestamp(data.get("last_failure", 0), now)
        if last_seen is None or last_failure is None:
            continue
        if not any(counts.values()):
            # No observation was ever recorded for this address —
            # the writer only creates an entry to count an outcome.
            # A file full of such entries with fresh stamps would
            # otherwise evict every real entry at the cap.
            continue
        # Fields the writer keeps in agreement, restored rather
        # than trusted: a failure streak cannot exceed the failures
        # counted, a failure time with no failure counted (or a
        # streak with no failure time, which backoff cannot be
        # computed from) is not an observation, and a failure is
        # also a sighting, so last_seen never precedes it.
        counts["consecutive_failures"] = min(
            counts["consecutive_failures"], counts["catalog_failed"])
        if counts["catalog_failed"] == 0:
            last_failure = 0
        if last_failure == 0:
            counts["consecutive_failures"] = 0
        last_seen = max(last_seen, last_failure)
        entry = PeerReputation(
            address=address, last_seen=last_seen,
            last_failure=last_failure, **counts)
        held = entries.get(address)
        # Newest duplicate wins: an older copy later in the file
        # (trailing-slash spellings normalize to one address) must
        # not roll a peer back to stale counters or a stale
        # backoff. A tie keeps the first, as before.
        if held is None or (entry.last_seen, entry.last_failure) > \
                (held.last_seen, held.last_failure):
            entries[address] = entry
    if len(entries) > MAX_REPUTATION_ENTRIES:
        freshest = sorted(
            entries.values(),
            key=lambda e: (e.last_seen, e.last_failure), reverse=True)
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
