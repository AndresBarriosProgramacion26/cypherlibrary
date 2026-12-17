"""Volunteer nodes: store, pinning policy, gossip sync, HTTP serving.

A node is a volunteer's shelf. It replicates catalog records and
collections from peers, and stores the actual chunks for the works it
chooses to pin. That choice is the node's own: there is no central
delete switch, and equally no one can force a volunteer to host a work.
A work survives exactly as long as at least one node keeps pinning it —
which is why the network wants many small nodes, not a few big ones.

Sync is pull-based gossip: a node asks a peer what it has, verifies
every signature and hash, and keeps what its policy accepts. The same
sync runs in-process (tests, demo) and over plain HTTP between real
machines (``serve`` + ``sync_from_url``).
"""

from __future__ import annotations

import base64
from collections import ChainMap, Counter
import contextlib
import hashlib
import json
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import math
import os
import ssl
import stat
import threading
import time
import urllib.error
import urllib.request
from dataclasses import replace as _replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable

from .catalog import (
    MAX_COLLECTION_VERSION,
    CatalogRecord,
    Collection,
    is_valid_collection_id,
    is_valid_series_id,
    new_series_id,
    record_for_work,
)
from .fulltext import (
    MAX_TOTAL_TEXT_CHARS,
    MAX_WORK_BYTES,
    MAX_WORKS_SCANNED,
    READABLE_FORMATS,
    FullTextHit,
    FullTextIndex,
    FullTextReport,
    extract_segments,
    match_segments,
    truncate_segments,
)
from .health import prune_holdings, record_observation, sanitize_holdings
from .holders import HolderStatement
from .httpserver import (
    HANDLER_TIMEOUT_SECONDS,
    BoundedThreadingHTTPServer,
    display_url,
)
from .identity import Identity
from .keystatements import KIND_REVOKE, KeyStatement, supersedes
from .notes import MAX_NOTE_TEXT, NOTE_KINDS, SignedNote
from .peers import PeerAnnouncement, PeerDirectory, is_public_address
from .pledges import MAX_PLEDGE_FUTURE_SKEW, MAX_PLEDGES, Pledge
from .policy import PinPolicy
from .ratelimit import CATALOG as RATE_CATALOG
from .ratelimit import CHUNK as RATE_CHUNK
from .ratelimit import RateLimiter
from .reputation import ReputationBook, sanitize_reputation
from .search import SearchFilters, search_records
from .statefile import (
    loads_bounded_json,
    read_state_json_with_digest,
    write_state_bytes,
    write_state_text,
)
from .socks import ProxyConfig, make_proxy_opener, parse_proxy
from .tls import client_context, server_context
from .trust import TrustList, normalize_curator_key
from .work import (
    DEFAULT_CHUNK_SIZE,
    MAX_CHUNK_SIZE,
    IntegrityError,
    Manifest,
    assemble_work,
    chunk_id_for,
    is_hex,
    is_valid_work_id,
    split_work,
)

# Per-sync ingest caps and HTTP response caps: a peer is untrusted, so
# neither its catalog nor a single chunk response may be unbounded.
MAX_RECORDS_PER_SYNC = 100_000
MAX_COLLECTIONS_PER_SYNC = 10_000
MAX_NOTES_PER_SYNC = 10_000
# Signed-note storage caps: comments are cheap to mint, so a
# work keeps at most this many notes, and one key at most this
# many notes on the same work. Excess is refused at ingest
# (counted rejected on sync), never silently evicting older
# notes a reader may already have seen.
MAX_NOTES_PER_WORK = 1_000
MAX_NOTES_PER_CURATOR_PER_WORK = 50
# Followed curators: a purely local reader choice (who you follow
# is your business, so it is never signed, gossiped, or bundled).
# Capped like the blocklist so a corrupt or hostile follows file
# cannot make the reader scan unboundedly.
MAX_FOLLOWED_CURATORS = 256
# Fresh-key flood budget: curator keys are free to mint, so the caps
# above still let one peer fill a shelf with 100,000 records from
# keys this shelf has never seen (blocking is per-key and local, so
# it cannot help against keys minted for the occasion). Per sync,
# material from curator keys never seen before is therefore budgeted:
# at most this many new curator keys, and this many newly accepted
# records+collections from them combined. Curators already known —
# material held, named in the pinning policy, followed/pledged by
# follow ID, or named successor of a known curator — are never
# budgeted, and duplicates consume nothing. The defaults are sized
# for bootstrap: a fresh shelf syncing a real starter commons sees
# every curator as new, and 256 curators / 10,000 items covers a
# commons in one round; a larger one simply continues on the next
# sync, because deferred material is counted in the report, not
# stored, and what was accepted makes its curators known. This is a
# rate limit, not a ban: repeated syncs admit further slices, which
# is exactly what lets a legitimate large catalog bootstrap — the
# operator who sees deferrals they did not expect can block keys,
# pin by curator, or lower the budget (0 = known curators only;
# None = no budget).
DEFAULT_MAX_NEW_CURATORS_PER_SYNC = 256
DEFAULT_MAX_NEW_CURATOR_ITEMS_PER_SYNC = 10_000
# Per-curator item budget: the fresh-key budget alone leaves every
# curator uncapped once known (or once admitted), so one key —
# a spammer who got a first slice in, a leaked key, a curator gone
# rogue — could still add up to MAX_RECORDS_PER_SYNC new records in
# a single sync and have them all stored and pinned. Per sync, each
# curator key may therefore add at most this many newly accepted
# records+collections combined, known or not; there is no exemption
# for policy-named or pledged curators either, because deferral is
# not refusal — a legitimate catalog larger than the budget simply
# continues in slices over successive syncs, each slice visible in
# the report. The default matches the fresh-key item budget: no
# single key can move this shelf's catalog by more in one round
# than all never-seen keys together may, and 10,000 new items from
# one curator in one sync is already a very large catalog update.
# Duplicates, forgeries, and blocked/revoked material consume
# nothing. Same honest limit as the fresh-key budget: a per-sync
# rate limit, not a cumulative cap or a ban — blind re-syncing
# admits the flood in slices, so the deferral counts are the
# operator's decision point (0 = no new items from any curator
# this sync, a catalog-intake freeze; None = no budget).
DEFAULT_MAX_ITEMS_PER_CURATOR_PER_SYNC = 10_000
# Per-sync fetch-byte budget: the item budgets above bound how many
# records/collections one sync admits, but not how many bytes those
# records make this shelf download and pin. With the default pin
# policy and no disk budget, one peer offering 10,000 admitted works
# could make a single sync fetch unboundedly (each work may be up
# to MAX_WORK_SIZE) -- filling the disk and the link in one round
# the operator only meant as a catalog refresh. Per sync, newly
# fetched verified chunk bytes are therefore budgeted: a work whose
# still-missing chunks would push the sync past the budget is
# deferred whole (counted in the report, its record kept, nothing
# fetched for it) and smaller works later in the round may still
# proceed; the next sync continues where this one stopped, and a
# pending partial only pays for its missing chunks. The default
# matches the fetch-list total cap: 2 GiB is a very large round of
# books, and a single work larger than the budget needs the
# operator to raise it (0 = fetch no new chunk bytes this sync,
# catalog only; None = no budget). Bytes fetched for a manifest
# that proves to be poisoning still count -- the bandwidth was
# spent. Same honest limit as the item budgets: a per-sync rate
# limit, not a cumulative cap; the disk budget
# (``max_storage_bytes``) remains the cumulative bound.
DEFAULT_MAX_FETCH_BYTES_PER_SYNC = 2 * 1024**3
MAX_PEERS_PER_SYNC = 1_000
MAX_KNOWN_PEERS = 1_000
# Holder statements are cheap to mint for fresh keys and each lists
# up to 1,000 work IDs, so stored statements are capped tighter than
# announcements: 256 statements is a bounded ~18 MB worst case, and
# claims beyond that are refused rather than crowding the disk.
MAX_HOLDERS_PER_SYNC = 64
MAX_KNOWN_HOLDER_STATEMENTS = 256
# Key statements (revocation/rotation) are cheap to mint for fresh
# keys nobody follows, so stored statements are capped like blocked
# curators. A statement about a curator this shelf holds material
# from is always accepted past the cap: that is exactly the
# revocation that must not be crowded out by a flood.
MAX_KEY_STATEMENTS_PER_SYNC = 10_000
MAX_KNOWN_KEY_STATEMENTS = 100_000
# Partial (pending) works: chunks fetched for a work no single peer
# completed yet. They are kept so the next peer only has to supply the
# missing chunks, but a manifest is not proven until the assembled
# bytes hash to the work ID, so pending storage gets its own caps —
# a peer that withholds the last chunk of many fake works must not
# fill the disk with unverifiable partials.
MAX_PENDING_WORKS = 1_000
MAX_MANIFESTS_PER_WORK = 4
# Load scans for the capped state files: the kept caps above apply
# after validation, never by slicing the raw list first — a copied
# or restored shelf whose pending.json / holder_statements.json
# starts with junk entries must not lose the real entries behind
# them. The scan bounds keep a planted file from making startup
# validate an unbounded list; entries past them are not read.
MAX_PENDING_SCANNED = 10_000
MAX_HOLDER_STATEMENTS_SCANNED = 10_000
# Peer announcements are signed, so validating one costs a signature
# check; a copied peers.json must not make startup verify an
# unbounded list of them (the shelf itself never writes more than
# MAX_KNOWN_PEERS). Same scan bound as pending/holder state.
MAX_PEERS_SCANNED = 10_000
# Declined works are operator choices (unpin decisions), one per
# work the operator refused; the cap is generous and refusal is
# fail-closed, never truncation — silently dropping an entry would
# let sync re-pin a work the operator unpinned.
MAX_DECLINED_WORKS = 100_000
DEFAULT_MAX_PENDING_BYTES = 512 * 1024**2
MAX_CATALOG_BYTES = 64 * 1024**2
MAX_PEERS_BYTES = 4 * 1024**2
MAX_HOLDERS_BYTES = 4 * 1024**2
# A chunk is at most MAX_CHUNK_SIZE bytes; base64 inflates by 4/3.
MAX_CHUNK_RESPONSE_BYTES = MAX_CHUNK_SIZE * 4 // 3 + 4096
# Serving: how many HTTP requests one shelf answers at once. Each
# request runs in its own thread, so without a cap a flood is also a
# thread flood; excess requests get 503 and may retry.
DEFAULT_MAX_CONCURRENT_REQUESTS = 32
# Sync client: a peer answering 429 is asked to wait, not refused
# forever. Retries are bounded and each wait capped, so a hostile
# peer cannot stall a sync by demanding long sleeps.
MAX_RATE_LIMIT_RETRIES = 3
MAX_RATE_LIMIT_WAIT_SECONDS = 5.0
# The retry bound that matters against a hostile peer is total
# stall, not retry count: three 5-second waits. A peer pacing at
# sub-second intervals (a tight chunk budget under parallel
# fetching) may legitimately need more, shorter waits to let every
# worker through, so retries continue while the cumulative wait
# stays within that same total — and never past a hard attempt
# cap, so a peer answering instant 429s cannot keep a sync asking
# forever either.
MAX_RATE_LIMIT_TOTAL_WAIT_SECONDS = 15.0
MAX_RATE_LIMIT_ATTEMPTS = 60
# Chunk fetching pipelines a bounded number of requests per work:
# sequential fetching pays a full round trip per 256 KiB chunk, so a
# large book from a distant shelf crawls even when both ends have
# bandwidth to spare. Eight in flight hides that latency while
# staying well inside a serving shelf's chunk rate budget (burst
# 300, 30/second per client) and bounding the unverified bytes held
# at once to about 2 MiB. First choice among sources is spread
# across peers (see _first_choice_pattern) so parallelism does not
# hammer the best-known shelf alone; fallbacks stay in reputation
# order. Which *work* is fetched
# first is rarest-first (see Node._fetch_order): when disk budget or
# a dying peer cuts a sync short, the work with the fewest known
# copies is the one that must already be safe. Within a work,
# chunks are rarest-first too, from per-chunk availability each
# peer states in its catalog (a bitmap per manifest, below): the
# chunk only one shelf claims is asked for before chunks every
# shelf claims, and a shelf that states it lacks a chunk is asked
# last, not first. Availability is a scheduling hint only — a peer
# may lie either way, so every source stays a fallback and every
# byte is hash-verified exactly as before.
MAX_PARALLEL_CHUNK_FETCHES = 8
# Availability bitmaps in one catalog: total characters a peer may
# make this node parse (and the most this node will serve). Past
# the cap a work's availability is simply unknown, never guessed.
MAX_AVAILABILITY_CHARS = 4_000_000


def _first_choice_pattern(source_count: int) -> list[int]:
    """Deterministic load-spreading pattern for chunk first choices.

    Sources arrive in reputation order (best first). Asking the best
    peer first for every chunk would make parallel fetching speed up
    one volunteer's shelf by hammering it, while other shelves that
    offered the same work sit idle. Instead first choice rotates
    with rank weights — best source weight ``n``, next ``n-1``, and
    so on — smoothed so choices interleave rather than burst (two
    sources: best, second, best, repeating; three: 3:2:1). Only the
    first ``MAX_PARALLEL_CHUNK_FETCHES`` sources take first choices
    (more cannot be in flight at once anyway); the rest remain
    fallbacks, always tried in reputation order after the first
    choice. The pattern is a pure function of source count: no peer
    controls it, and a corrupt or withholding first choice is routed
    around exactly as before.
    """
    pool = min(source_count, MAX_PARALLEL_CHUNK_FETCHES)
    if pool <= 1:
        return [0]
    weights = [pool - i for i in range(pool)]
    total = sum(weights)
    pattern: list[int] = []
    current = [0] * pool
    for _ in range(total):
        for i in range(pool):
            current[i] += weights[i]
        best = max(range(pool), key=lambda i: current[i])
        current[best] -= total
        pattern.append(best)
    return pattern


# A chunk served faster than this is "fast" full stop: below a few
# milliseconds the measurement is scheduler noise (an in-process or
# same-machine shelf), not a speed difference worth scheduling on.
MIN_MEASURED_CHUNK_SECONDS = 0.005
# How far measured slowness may cut a source's first-choice weight.
# Bounded so a slow shelf is asked less, never starved: it keeps
# being probed, its speed keeps being measured, and if it is the
# only holder of a chunk nothing here delays asking it (fallbacks
# and claiming order are unchanged).
MAX_SPEED_PENALTY = 4.0


class _FirstChoiceScheduler:
    """Stride scheduling of chunk first choices, speed-aware.

    Replaces asking by a fixed rank-weight pattern: each source
    carries a pass value, the pool member with the smallest pass
    is asked first, and its pass advances by ``1 / weight``.
    Weight is rank weight (best-known source in the pool heaviest,
    as ``_first_choice_pattern``) scaled by a measured-speed
    factor: the time each source actually took to serve verified
    chunks in this sync, as an exponentially weighted average of
    seconds per byte. A source slower than the fastest measured
    one is asked proportionally less, down to ``1 /
    MAX_SPEED_PENALTY`` of its rank weight; a source not yet
    measured (or measured once) keeps full weight, so every shelf
    is explored before it is judged. Measurements live only for
    this sync — speed is a property of the moment and the path,
    not a reputation to persist — and only verified chunks count,
    so a fast corrupt offer buys no speed credit. Thread-safe:
    fetch workers choose and record concurrently.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._passes: dict[int, float] = {}
        self._outstanding: dict[int, int] = {}
        self._seconds_per_byte: dict[int, float] = {}
        self._samples: dict[int, int] = {}

    def record(self, source: int, seconds: float, nbytes: int) -> None:
        if nbytes <= 0 or not math.isfinite(seconds) or seconds < 0:
            return
        sample = max(seconds, MIN_MEASURED_CHUNK_SECONDS) / nbytes
        with self._lock:
            previous = self._seconds_per_byte.get(source)
            self._seconds_per_byte[source] = (
                sample if previous is None
                else 0.7 * previous + 0.3 * sample)
            self._samples[source] = self._samples.get(source, 0) + 1

    def _speed_factor(self, source: int) -> float:
        # Caller holds the lock. Judged only once at least two
        # sources have two samples each; until then everyone is
        # explored at full rank weight.
        qualified = [value for index, value
                     in self._seconds_per_byte.items()
                     if self._samples.get(index, 0) >= 2]
        if len(qualified) < 2 or self._samples.get(source, 0) < 2:
            return 1.0
        fastest = min(qualified)
        return max(1.0 / MAX_SPEED_PENALTY,
                   min(1.0, fastest / self._seconds_per_byte[source]))

    def choose(self, pool: list[int]) -> int:
        """First choice among ``pool`` (source indices in
        reputation order); only the first
        ``MAX_PARALLEL_CHUNK_FETCHES`` take first choices, the
        rest remain fallbacks. The caller must call ``done`` when
        the first-choice attempt finishes: requests still in
        flight count against a source's effective pass, so a slow
        shelf does not collect a queue of first choices before its
        first measured sample lands. A forced solo choice advances
        no pass — serving alone is not a scheduling win to repay
        when a competitor appears."""
        candidates = pool[:MAX_PARALLEL_CHUNK_FETCHES]
        with self._lock:
            weights = [(len(candidates) - position)
                       * self._speed_factor(source)
                       for position, source in enumerate(candidates)]

            def key(position_source):
                position, source = position_source
                effective = (
                    self._passes.get(source, 0.0)
                    + self._outstanding.get(source, 0)
                    / weights[position])
                return (effective, position)
            position, chosen = min(enumerate(candidates), key=key)
            if len(candidates) > 1:
                self._passes[chosen] = (
                    self._passes.get(chosen, 0.0)
                    + 1.0 / weights[position])
            self._outstanding[chosen] = (
                self._outstanding.get(chosen, 0) + 1)
            return chosen

    def done(self, source: int) -> None:
        """The first-choice attempt on ``source`` finished."""
        with self._lock:
            if self._outstanding.get(source, 0) > 0:
                self._outstanding[source] -= 1


def _availability_bitmap(manifest, chunks) -> str:
    """``1``/``0`` per chunk of ``manifest``, in manifest order:
    which of its chunks this shelf actually holds right now."""
    return "".join("1" if cid in chunks else "0"
                   for cid in manifest.chunk_ids)


def _parse_availability(catalog, manifests):
    """One peer's stated per-chunk availability, defensively.

    ``catalog`` is the peer's raw catalog object; ``manifests`` the
    manifests parsed from that same catalog. Returns
    ``(held, known)`` — chunk IDs the peer claims to hold, and
    chunk IDs whose status it stated at all — or ``None`` when it
    stated nothing usable (an older peer, or garbage): unknown,
    never read as absence. A bitmap is believed as a hint only
    when it is a ``0``/``1`` string exactly as long as its
    manifest's chunk list; anything else is ignored entry by
    entry, as is a work the peer sent two different manifests for
    (which manifest the bitmap describes would be a guess), and
    entries past ``MAX_AVAILABILITY_CHARS`` in total.
    """
    raw = catalog.get("availability") if isinstance(catalog, dict) else None
    if not isinstance(raw, dict):
        return None
    by_work: dict[str, list] = {}
    for manifest in manifests:
        if manifest.validate():
            by_work.setdefault(manifest.work_id, []).append(manifest)
    held: set[str] = set()
    known: set[str] = set()
    budget = MAX_AVAILABILITY_CHARS
    for work_id, bitmap in raw.items():
        candidates = by_work.get(work_id) or []
        if len({tuple(m.chunk_ids) for m in candidates}) != 1:
            continue
        chunk_ids = candidates[0].chunk_ids
        if (not isinstance(bitmap, str)
                or len(bitmap) != len(chunk_ids)
                or len(bitmap) > budget
                or set(bitmap) - {"0", "1"}):
            continue
        budget -= len(bitmap)
        known.update(chunk_ids)
        held.update(cid for cid, bit in zip(chunk_ids, bitmap)
                    if bit == "1")
    if not known:
        return None
    return held, known


def _chunk_rarity(cid, availability) -> float:
    """Scheduling rarity of one chunk across sources.

    ``availability`` aligns with the sources: ``None`` (status
    unknown), or ``(held, known)`` with ``known`` a set of chunk
    IDs whose status was stated, or ``None`` for "every status
    known" (in-process, where holding is directly observable).
    Fewer claimed holders sorts earlier. A chunk nobody claims but
    somebody might hold sorts just after a proven single-holder
    chunk (it may be the rarest of all, or nobody's); a chunk
    every source states it lacks sorts last — still asked, since
    a statement can lie, but never before a chunk somebody claims.
    """
    holders = 0
    unknown = 0
    for entry in availability:
        if entry is None:
            unknown += 1
            continue
        held, known = entry
        if cid in held:
            holders += 1
        elif known is not None and cid not in known:
            unknown += 1
    if holders:
        return float(holders)
    return 1.5 if unknown else float("inf")


def _rate_limit_wait(error: urllib.error.HTTPError) -> float | None:
    """Seconds a 429 asks us to wait, capped; None if unusable.

    Prefers the body's ``retry_after_seconds`` (sub-second pacing
    for chunk budgets) over the whole-second ``Retry-After`` header.
    A peer demanding a wait past the cap, or a nonsensical one, is
    not obeyed: the request fails and resumable fetching retries on
    a later sync instead.
    """
    wait = None
    try:
        payload = loads_bounded_json(error.read(4096))
        if isinstance(payload, dict):
            wait = float(payload["retry_after_seconds"])
    except Exception:
        wait = None
    if wait is None:
        try:
            wait = float(error.headers.get("Retry-After", ""))
        except (TypeError, ValueError):
            return None
    if not math.isfinite(wait) or wait < 0 or wait > MAX_RATE_LIMIT_WAIT_SECONDS:
        return None
    return wait



class _RateLimitGate:
    """Per-peer pacing for parallel chunk fetching.

    Eight workers asking one shelf at once can outrun its chunk
    budget even when each worker politely waits out its own 429:
    they all wake together, most are refused again, and the bounded
    retries run out — the sync starts contending with itself. So
    the first 429 from a peer switches that peer to serialized
    chunk requests for the rest of the sync (the pacing the
    sequential client always had), while other peers keep
    pipelining. The gate is per sync round, not remembered: a
    shelf that was busy once is not throttled forever."""

    def __init__(self):
        self._limited = False
        self._lock = threading.Lock()

    def note_rate_limited(self) -> None:
        self._limited = True

    @contextlib.contextmanager
    def attempt(self):
        if not self._limited:
            yield
            return
        with self._lock:
            yield

class _RecordsByWork(dict):
    """The catalog dict, keeping work/edition/curator indexes current.

    ``records_for`` and ``editions_of`` are asked on every reader
    work page; scanning the whole catalog for each made a page cost
    linear time in catalog size (200 single-work lookups over
    50,000 records took ~1.8 s), so a large shelf's reader slowed
    with every record it replicated even though the page shows one
    work. The curator page had the same shape: it scanned every
    record to list one curator's (100 pages over 50,000 records
    with one match took ~2.7 s). The indexes are maintained on
    every mutation route the codebase uses -- assignment, deletion,
    ``pop``, ``clear``, ``update``, ``setdefault``, ``|=`` --
    because bundle import and the starter shelf write
    ``node.records`` directly, not through a Node method. Each
    record keeps the sequence number of its first insertion, so a
    record replaced in place (same ID, another work or curator)
    still lists in catalog order, exactly as the naive scan listed
    it. If ``node.records`` is ever replaced wholesale with a plain
    dict, the Node falls back to scanning rather than trusting a
    stale index. Mutating a stored record's
    ``work_id``/``edition_of``/``curator`` in place is not tracked;
    nothing in the codebase does that -- records are replaced, not
    edited.
    """

    def __init__(self, *args, **kwargs):
        self._by_work: dict[str, dict[str, CatalogRecord]] = {}
        self._by_edition: dict[str, dict[str, CatalogRecord]] = {}
        self._by_curator: dict[str, dict[str, CatalogRecord]] = {}
        self._sequence: dict[str, int] = {}
        self._next_sequence = 0
        # Bumped on every mutation route; Node._save compares it
        # with the version it last wrote to skip re-serializing and
        # rewriting an unchanged catalog (see _save).
        self.version = 0
        super().__init__()
        if args or kwargs:
            self.update(*args, **kwargs)

    @staticmethod
    def _drop(index, key, record_id):
        group = index.get(key)
        if group is not None:
            group.pop(record_id, None)
            if not group:
                del index[key]

    def _index(self, record_id, record):
        if record_id not in self._sequence:
            self._sequence[record_id] = self._next_sequence
            self._next_sequence += 1
        self._by_work.setdefault(record.work_id, {})[record_id] = record
        edition_of = getattr(record, "edition_of", "")
        if edition_of:
            self._by_edition.setdefault(edition_of, {})[record_id] = record
        curator = getattr(record, "curator", "")
        self._by_curator.setdefault(curator, {})[record_id] = record

    def _unindex(self, record_id, record):
        self._drop(self._by_work, record.work_id, record_id)
        edition_of = getattr(record, "edition_of", "")
        if edition_of:
            self._drop(self._by_edition, edition_of, record_id)
        self._drop(self._by_curator, getattr(record, "curator", ""),
                   record_id)
        self._sequence.pop(record_id, None)

    def __setitem__(self, record_id, record):
        old = self.get(record_id)
        if old is not None:
            if old.work_id != record.work_id:
                self._drop(self._by_work, old.work_id, record_id)
            old_edition = getattr(old, "edition_of", "")
            if old_edition and old_edition != getattr(
                    record, "edition_of", ""):
                self._drop(self._by_edition, old_edition, record_id)
            old_curator = getattr(old, "curator", "")
            if old_curator != getattr(record, "curator", ""):
                self._drop(self._by_curator, old_curator, record_id)
        super().__setitem__(record_id, record)
        self.version += 1
        self._index(record_id, record)

    def __delitem__(self, record_id):
        record = self[record_id]
        super().__delitem__(record_id)
        self.version += 1
        self._unindex(record_id, record)

    def pop(self, record_id, *default):
        if record_id not in self:
            if default:
                return default[0]
            raise KeyError(record_id)
        record = self[record_id]
        del self[record_id]
        return record

    def popitem(self):
        record_id, record = super().popitem()
        self.version += 1
        self._unindex(record_id, record)
        return record_id, record

    def clear(self):
        super().clear()
        self.version += 1
        self._by_work.clear()
        self._by_edition.clear()
        self._by_curator.clear()
        self._sequence.clear()

    def setdefault(self, record_id, default=None):
        if record_id in self:
            return self[record_id]
        self[record_id] = default
        return default

    def update(self, *args, **kwargs):
        for record_id, record in dict(*args, **kwargs).items():
            self[record_id] = record

    def __ior__(self, other):
        self.update(other)
        return self

    def _in_catalog_order(self, group):
        return [record for _id, record in sorted(
            group.items(), key=lambda item: self._sequence[item[0]])]

    def for_work(self, work_id):
        group = self._by_work.get(work_id)
        return self._in_catalog_order(group) if group else []

    def for_curator(self, curator):
        group = self._by_curator.get(curator)
        return self._in_catalog_order(group) if group else []

    def ids_for_curator(self, curator):
        """Record IDs signed by ``curator``, without scanning."""
        return list(self._by_curator.get(curator, ()))

    def curators(self):
        """Every curator key with a record here, without scanning."""
        return set(self._by_curator)

    def editions(self, work_id):
        """``Node.editions_of`` from the indexes, in the naive
        scan's exact order: walking the catalog, a record naming
        this work as its edition lists itself, and a record of
        this work naming another edition lists that work's
        records at its own position (duplicates included, as the
        scan produced them)."""
        events = []  # (catalog position, records listed there)
        for record_id, record in self._by_edition.get(work_id, {}).items():
            events.append((self._sequence[record_id], [record]))
        for record_id, record in self._by_work.get(work_id, {}).items():
            edition_of = getattr(record, "edition_of", "")
            if edition_of and edition_of != work_id:
                events.append((self._sequence[record_id],
                               self.for_work(edition_of)))
        linked = []
        for _position, records in sorted(events, key=lambda e: e[0]):
            linked.extend(records)
        return linked


class _CollectionsByCurator(dict):
    """The collections dict, keeping a curator index current.

    Purging one curator (block, revocation, rotation) scanned every
    collection to find that curator's, so each of up to 10,000 key
    statements in one sync -- or each key in a 10,000-entry shared
    blocklist -- cost linear time in catalog size even when the key
    had signed nothing here. The index is maintained on every
    mutation route the codebase uses -- assignment, deletion,
    ``pop``, ``popitem``, ``clear``, ``update``, ``setdefault``,
    ``|=`` -- because bundle import writes ``node.collections``
    directly. If ``node.collections`` is ever replaced wholesale
    with a plain dict, the Node falls back to scanning rather than
    trusting a stale index. Mutating a stored collection's
    ``curator`` in place is not tracked; collections are replaced,
    not edited.
    """

    def __init__(self, *args, **kwargs):
        self._by_curator: dict[str, dict[str, Collection]] = {}
        # First-insertion sequence, as in _RecordsByWork, so a
        # curator's collections list in catalog order even after a
        # replacement moved one between curators and back.
        self._sequence: dict[str, int] = {}
        self._next_sequence = 0
        self.version = 0  # mutation counter, as in _RecordsByWork
        super().__init__()
        if args or kwargs:
            self.update(*args, **kwargs)

    def _drop(self, curator, collection_id):
        group = self._by_curator.get(curator)
        if group is not None:
            group.pop(collection_id, None)
            if not group:
                del self._by_curator[curator]

    def ids_for_curator(self, curator):
        """Collection IDs signed by ``curator``, without scanning."""
        return list(self._by_curator.get(curator, ()))

    def items_for_curator(self, curator):
        """``(collection ID, collection)`` pairs signed by
        ``curator``, in catalog order, without scanning."""
        group = self._by_curator.get(curator)
        if not group:
            return []
        return sorted(
            group.items(),
            key=lambda item: self._sequence[item[0]])

    def curators(self):
        """Every curator key with a collection here, no scanning."""
        return set(self._by_curator)

    def __setitem__(self, collection_id, collection):
        old = self.get(collection_id)
        if old is not None:
            old_curator = getattr(old, "curator", "")
            if old_curator != getattr(collection, "curator", ""):
                self._drop(old_curator, collection_id)
        super().__setitem__(collection_id, collection)
        self.version += 1
        if collection_id not in self._sequence:
            self._sequence[collection_id] = self._next_sequence
            self._next_sequence += 1
        curator = getattr(collection, "curator", "")
        self._by_curator.setdefault(curator, {})[collection_id] = \
            collection

    def __delitem__(self, collection_id):
        collection = self[collection_id]
        super().__delitem__(collection_id)
        self.version += 1
        self._sequence.pop(collection_id, None)
        self._drop(getattr(collection, "curator", ""), collection_id)

    def pop(self, collection_id, *default):
        if collection_id not in self:
            if default:
                return default[0]
            raise KeyError(collection_id)
        collection = self[collection_id]
        del self[collection_id]
        return collection

    def popitem(self):
        collection_id, collection = super().popitem()
        self.version += 1
        self._sequence.pop(collection_id, None)
        self._drop(getattr(collection, "curator", ""), collection_id)
        return collection_id, collection

    def clear(self):
        super().clear()
        self.version += 1
        self._by_curator.clear()
        self._sequence.clear()

    def setdefault(self, collection_id, default=None):
        if collection_id in self:
            return self[collection_id]
        self[collection_id] = default
        return default

    def update(self, *args, **kwargs):
        for collection_id, collection in dict(
                *args, **kwargs).items():
            self[collection_id] = collection

    def __ior__(self, other):
        self.update(other)
        return self


class _ChunkCountedManifests(dict):
    """A manifest dict (held or pending) counting chunk references.

    ``Node._prune_unreferenced`` is asked by single-operation
    callers -- ``unpin`` freeing one work, a curator purge dropping
    pending partials -- which chunks nothing references any more.
    Answering from scratch rebuilt the set of every chunk ID every
    held and pending manifest references, so freeing one work cost
    linear time in shelf size (reproduced: ~9 ms per prune on a
    5,000-work / 100,000-chunk shelf, ~54 ms at 20,000 works /
    400,000 chunks, paid again identically for every work
    unpinned). The counts here are maintained on every mutation
    route the codebase uses -- assignment/replacement, deletion,
    ``pop``, ``popitem``, ``clear``, ``update``, ``setdefault``,
    ``|=`` -- because bundle import writes ``node.pending``
    directly, not through a Node method. A chunk ID repeated inside
    one manifest counts once, as the set-based scan counted it. If
    ``node.manifests`` or ``node.pending`` is ever replaced
    wholesale with a plain dict, the Node falls back to scanning
    rather than trusting a stale index. Mutating a stored
    manifest's ``chunk_ids`` in place is not tracked; nothing in
    the codebase does that -- manifests are replaced, not edited.
    """

    def __init__(self, *args, **kwargs):
        self._chunk_counts: dict[str, int] = {}
        self.version = 0  # mutation counter, as in _RecordsByWork
        super().__init__()
        if args or kwargs:
            self.update(*args, **kwargs)

    def _count(self, manifest, delta):
        for cid in set(manifest.chunk_ids):
            count = self._chunk_counts.get(cid, 0) + delta
            if count > 0:
                self._chunk_counts[cid] = count
            else:
                self._chunk_counts.pop(cid, None)

    def chunk_references(self, cid) -> int:
        """How many manifests here reference ``cid`` (a manifest
        naming it twice still counts once)."""
        return self._chunk_counts.get(cid, 0)

    def __setitem__(self, work_id, manifest):
        # Read the new manifest's chunk IDs before mutating, so a
        # value without them fails here, not at prune time.
        set(manifest.chunk_ids)
        old = self.get(work_id)
        if old is not None:
            self._count(old, -1)
        super().__setitem__(work_id, manifest)
        self.version += 1
        self._count(manifest, 1)

    def __delitem__(self, work_id):
        manifest = self[work_id]
        super().__delitem__(work_id)
        self.version += 1
        self._count(manifest, -1)

    def pop(self, work_id, *default):
        if work_id not in self:
            if default:
                return default[0]
            raise KeyError(work_id)
        manifest = self[work_id]
        del self[work_id]
        return manifest

    def popitem(self):
        work_id, manifest = super().popitem()
        self.version += 1
        self._count(manifest, -1)
        return work_id, manifest

    def clear(self):
        super().clear()
        self.version += 1
        self._chunk_counts.clear()

    def setdefault(self, work_id, default=None):
        if work_id in self:
            return self[work_id]
        self[work_id] = default
        return default

    def update(self, *args, **kwargs):
        for work_id, manifest in dict(*args, **kwargs).items():
            self[work_id] = manifest

    def __ior__(self, other):
        self.update(other)
        return self


class _ChunkReferences:
    """Chunk reference counts for one sync's ingest, built once.

    Ingest asks, per work it completes or leaves pending, how many
    bytes are held only for pending works (the pending cap) and
    which chunks a discarded manifest leaves unreferenced (pruning
    poisoning). Answering either from scratch rebuilds the set of
    every chunk ID every held and pending manifest references --
    reproduced: on a shelf of 5,000 works / 100,000 chunks each
    answer cost ~8 ms, so a peer offering a thousand incomplete
    works made the sync pay seconds of rescanning for works that
    each changed a handful of chunks, worse on a bigger shelf.
    This index counts references once at the start of the fetch
    loop and then follows each manifest/chunk change ingest makes,
    so each work costs its own chunks. ``pending_bytes`` is exactly
    ``Node._pending_bytes()`` for the state the index has followed:
    bytes of stored chunks referenced by a pending manifest and by
    no held one. A chunk ID repeated inside one manifest counts
    once, as the set-based scan counted it.
    """

    def __init__(self, manifests, pending, chunks) -> None:
        self._held: Counter = Counter()
        self._pending: Counter = Counter()
        for manifest in manifests.values():
            self._held.update(set(manifest.chunk_ids))
        for manifest in pending.values():
            self._pending.update(set(manifest.chunk_ids))
        self.pending_bytes = sum(
            len(chunks[cid]) for cid, count in self._pending.items()
            if count and not self._held.get(cid) and cid in chunks)

    def _pending_only(self, cid) -> bool:
        return bool(self._pending.get(cid)) and not self._held.get(cid)

    def add_held(self, manifest, chunks) -> None:
        for cid in set(manifest.chunk_ids):
            if self._pending_only(cid) and cid in chunks:
                self.pending_bytes -= len(chunks[cid])
            self._held[cid] += 1

    def remove_held(self, manifest, chunks) -> None:
        for cid in set(manifest.chunk_ids):
            self._held[cid] -= 1
            if self._pending_only(cid) and cid in chunks:
                self.pending_bytes += len(chunks[cid])

    def add_pending(self, manifest, chunks) -> None:
        for cid in set(manifest.chunk_ids):
            was = self._pending_only(cid)
            self._pending[cid] += 1
            if not was and self._pending_only(cid) and cid in chunks:
                self.pending_bytes += len(chunks[cid])

    def remove_pending(self, manifest, chunks) -> None:
        for cid in set(manifest.chunk_ids):
            was = self._pending_only(cid)
            self._pending[cid] -= 1
            if was and not self._pending_only(cid) and cid in chunks:
                self.pending_bytes -= len(chunks[cid])

    def note_chunks(self, staged, chunks) -> None:
        """Follow ``chunks.update(staged)`` before it happens: a
        newly stored (or length-corrected) pending-only chunk
        starts counting toward the pending bytes."""
        for cid, data in staged.items():
            if self._pending_only(cid):
                self.pending_bytes += len(data) - (
                    len(chunks[cid]) if cid in chunks else 0)

    def prospective_pending_bytes(self, manifest, staged, chunks) -> int:
        """``Node._pending_bytes(manifest, staged)`` from the index:
        pending bytes if this manifest and its staged chunks were
        stored, counting the pending state already here (a replaced
        pending manifest's chunks still count, as the scan's union
        counted them)."""
        total = self.pending_bytes
        extra = set(manifest.chunk_ids)
        for cid in extra:
            if self._held.get(cid):
                continue
            counted = len(chunks[cid]) if (
                self._pending.get(cid) and cid in chunks) else 0
            stored = chunks.get(cid, staged.get(cid))
            total += (len(stored) if stored is not None else 0) - counted
        # The scan also counts a staged chunk belonging to an
        # already-pending work; ingest only stages this manifest's
        # chunks, but the equivalence is kept exact regardless.
        for cid, data in staged.items():
            if (cid not in extra and self._pending_only(cid)
                    and cid not in chunks):
                total += len(data)
        return total

    def prune_unreferenced(self, cids, chunks) -> int:
        """``Node._prune_unreferenced`` from the index: drop stored
        chunks no held or pending manifest references."""
        freed = 0
        for cid in dict.fromkeys(cids):
            if (not self._held.get(cid) and not self._pending.get(cid)
                    and cid in chunks):
                freed += len(chunks.pop(cid))
        return freed


def _state_file_stamp(path: Path):
    """The on-disk identity of a state file: (inode, size, mtime)
    for a regular file, a distinct marker for anything else
    present (a symlink, a device), None when absent. ``_save``
    skips rewriting a file only while its stamp is exactly the one
    the remembered write -- or the load that seeded the memory --
    left, so anything deleted, edited, or swapped since is
    rewritten over its own name. Ctime is deliberately not part
    of the stamp: on some filesystems (overlay/FUSE mounts) it
    keeps moving after a write with no edit at all, which made
    every save rewrite every file there; an edit still changes
    size or mtime, and a swap changes the inode or the marker."""
    try:
        info = path.lstat()
    except OSError:
        return None
    if not stat.S_ISREG(info.st_mode):
        return ("not-regular", info.st_ino)
    return (info.st_ino, info.st_size, info.st_mtime_ns)


class Node:
    """One volunteer's shelf.

    ``path``: optional directory for on-disk persistence (records,
    collections, manifests, chunks). Without it the node is in-memory.
    ``accept_work``: policy deciding which works this node pins when
    syncing. Default: pin everything offered. Catalog records and
    collections are always replicated (they are small); chunks follow
    the pinning policy.
    ``max_storage_bytes``: optional disk budget for chunks. When set,
    sync refuses works that would push stored chunks past the budget
    (counted as ``skipped`` in the sync report) instead of filling
    the volunteer's disk. Default: no budget — pin selectively.
    ``pin_policy``: a :class:`~cypherlibrary.policy.PinPolicy` —
    pin only works matching the operator's languages/tags/formats/
    curators/collections/size ceiling. Persisted as ``policy.json``
    in the data directory and reloaded on start, so a CLI volunteer
    sets it once (``policy set``) and every sync obeys it. Default:
    the persisted policy if one exists, else pin everything.
    ``trust_list``: a :class:`~cypherlibrary.trust.TrustList` of
    curator keys whose records and collections this shelf refuses at
    every ingest path. Persisted as ``trust.json`` and reloaded on
    start. Default: the persisted list if one exists, else nobody
    blocked.
    ``max_pending_bytes``: cap on chunks kept for incomplete works
    (fetched, hash-verified, but the work is not assembled yet).
    Keeping them makes fetching resumable across peers; the cap
    bounds what a chunk-withholding peer can make this node store
    for works that may never complete or prove genuine.
    ``max_new_curators_per_sync`` /
    ``max_new_curator_items_per_sync``: the fresh-key flood budget
    (see ``DEFAULT_MAX_NEW_CURATORS_PER_SYNC``). Per sync, newly
    accepted records/collections from curator keys this shelf has
    never seen are capped; known curators are exempt from this
    budget and excess is deferred — counted in the sync report,
    not stored — so a later sync can still bring it. ``0`` admits
    no new curator at all; ``None`` disables that half of the
    budget.
    ``max_items_per_curator_per_sync``: the per-curator item budget
    (see ``DEFAULT_MAX_ITEMS_PER_CURATOR_PER_SYNC``). Per sync, each
    curator key — known, policy-named, pledged, or fresh — may add
    at most this many newly accepted records/collections combined;
    excess is deferred the same way, so a larger legitimate catalog
    continues over successive syncs. ``0`` admits no new item from
    any curator (already-held material still completes fetching);
    ``None`` disables the budget. Both budgets apply together: an
    item either budget defers consumes neither, and is counted
    once in the report — under ``deferred_new_curator_items`` when
    the fresh-key budget defers it, else under
    ``deferred_curator_items`` — so the two counts sum to the total
    deferred, with ``deferred_new_curators`` / ``deferred_curators``
    the distinct keys behind each.
    ``max_fetch_bytes_per_sync``: the per-sync fetch-byte budget
    (see ``DEFAULT_MAX_FETCH_BYTES_PER_SYNC``). Per sync, newly
    fetched verified chunk bytes are capped; a work whose missing
    chunks would exceed the remaining budget is deferred whole —
    counted as ``deferred_fetch_works`` / ``deferred_fetch_bytes``
    in the report, its record kept, nothing fetched for it — while
    smaller works may still proceed, and the report's
    ``fetched_bytes`` says what the round actually downloaded.
    ``0`` fetches no new chunk bytes (catalog only); ``None``
    disables the budget.

    The node also keeps the operator's preservation pledges
    (pledges.py), persisted as ``pledges.json``: an active pledge to
    a collection binds this shelf to pin its works on sync — over
    the pinning policy and an earlier ``unpin`` — and refuses
    ``unpin`` of a pledged work until the pledge is removed or
    expires. Pledges are local and unsigned; they prove nothing to
    anyone else.

    The node also keeps the curator key statements it has learned
    (signed revocations/rotations, see keystatements.py), persisted
    as ``key_statements.json``: a revoked curator's material is
    refused and purged, a rotated-away key's later-dated material is
    refused. Statements gossip on sync and in catalog bundles.
    """

    def __init__(
        self,
        name: str = "node",
        path: str | Path | None = None,
        accept_work: Callable[[CatalogRecord], bool] | None = None,
        pin_policy: PinPolicy | None = None,
        trust_list: TrustList | None = None,
        max_storage_bytes: int | None = None,
        max_pending_bytes: int = DEFAULT_MAX_PENDING_BYTES,
        max_new_curators_per_sync: int | None = (
            DEFAULT_MAX_NEW_CURATORS_PER_SYNC),
        max_new_curator_items_per_sync: int | None = (
            DEFAULT_MAX_NEW_CURATOR_ITEMS_PER_SYNC),
        max_items_per_curator_per_sync: int | None = (
            DEFAULT_MAX_ITEMS_PER_CURATOR_PER_SYNC),
        max_fetch_bytes_per_sync: int | None = (
            DEFAULT_MAX_FETCH_BYTES_PER_SYNC),
    ) -> None:
        for label, budget in (
            ("max_new_curators_per_sync", max_new_curators_per_sync),
            ("max_new_curator_items_per_sync",
             max_new_curator_items_per_sync),
            ("max_items_per_curator_per_sync",
             max_items_per_curator_per_sync),
            ("max_fetch_bytes_per_sync", max_fetch_bytes_per_sync),
        ):
            if budget is not None and (
                not isinstance(budget, int)
                or isinstance(budget, bool) or budget < 0
            ):
                raise ValueError(
                    f"{label} must be a non-negative integer or None")
        self.name = name
        self.path = Path(path) if path else None
        self.accept_work = accept_work or (lambda record: True)
        self.pin_policy = pin_policy
        self._trust_list_given = trust_list is not None
        self.trust_list = trust_list if trust_list is not None else TrustList()
        self.max_storage_bytes = max_storage_bytes
        self.max_pending_bytes = max_pending_bytes
        self.max_new_curators_per_sync = max_new_curators_per_sync
        self.max_new_curator_items_per_sync = (
            max_new_curator_items_per_sync)
        self.max_items_per_curator_per_sync = (
            max_items_per_curator_per_sync)
        self.max_fetch_bytes_per_sync = max_fetch_bytes_per_sync
        self.records: dict[str, CatalogRecord] = _RecordsByWork()
        self.collections: dict[str, Collection] = \
            _CollectionsByCurator()
        # Signed comments/reviews by note ID (see notes.py).
        self.notes: dict[str, SignedNote] = {}
        # Curator keys this reader follows: local-only highlighting
        # and replication preference, never published.
        self.followed_curators: set[str] = set()
        self.manifests: dict[str, Manifest] = _ChunkCountedManifests()
        # Incomplete works: manifest kept, some chunks held, never
        # pinned or served as held until assembly verifies.
        self.pending: dict[str, Manifest] = _ChunkCountedManifests()
        self.chunks: dict[str, bytes] = {}
        self.pinned: set[str] = set()
        # Works the operator explicitly unpinned: sync must not
        # quietly re-pin them next round. ``allow_work`` lifts this.
        self.declined: set[str] = set()
        self.peers: dict[str, PeerAnnouncement] = {}
        # Signed curator key statements learned so far, by curator
        # key: at most one per key, the one supersedes() kept.
        self.key_statements: dict[str, KeyStatement] = {}
        # Replication-health sightings of other shelves, gathered
        # during sync: work ID -> source label -> served/claimed
        # timestamps (see health.py for why they stay separate).
        self.holdings: dict = {}
        # Local peer reputation: outcomes this shelf observed at
        # each peer address (catalog ok/failed, verified/corrupt
        # chunks), used only to order dialing and back off dead
        # addresses. Never gossiped or bundled — see reputation.py.
        self.reputation = ReputationBook()
        # Signed holder statements learned so far, by node key: at
        # most one per key, the newest. Claims only — see holders.py
        # for why they never count as copies.
        self.holder_statements: dict[str, HolderStatement] = {}
        # Preservation pledges by target (follow ID or version ID).
        self.pledges: dict[str, Pledge] = {}
        # Extracted-text cache for full-text search: derived, local,
        # never synced or bundled (see fulltext.py). Loaded with the
        # node and pruned to held works at the end of _load.
        self.fulltext_index = FullTextIndex(self.path)
        # What _save last wrote -- or _load proved already on
        # disk -- per state file: (on-disk stamp, serialized
        # text, dict version, digest of the bytes read at load),
        # (None, None, None, None) for a file known absent.
        # _load seeds it only for files it read cleanly and
        # completely, so the first save after loading rewrites
        # nothing unchanged, while a section loading cleaned
        # (dropped, pruned, or repaired entries) is still written.
        self._saved_state: dict = {}
        # The reader's network service syncs and serves from
        # background threads while the reader itself adds works:
        # saves are serialized so two writers never interleave
        # state files. (Mutation itself stays the callers' care;
        # a save racing a mutation may snapshot either side.)
        self._save_lock = threading.RLock()
        if self.path:
            self.path.mkdir(parents=True, exist_ok=True)
            self._load()

    # -- persistence ----------------------------------------------------
    def _load(self) -> None:
        """Load persisted state, refusing anything that no longer
        verifies. A corrupt or tampered file must not crash the node
        or poison its shelf: bad entries are skipped, good ones load.
        Every state file is read under the shared size cap and
        nested JSON is refused, never a crash (see statefile.py);
        the fail-closed files turn that refusal into a startup
        error naming the file. Chunk files are re-hashed, so bytes
        that do not match their file name are never served as that
        chunk."""
        assert self.path is not None

        # Seed _saved_state for what this load proves is already
        # on disk, so the first _save after loading rewrites
        # nothing unchanged instead of every state file (the
        # save-skip round left that as its remaining limit:
        # loading drops bad entries, and that cleaning must be
        # persisted -- but only the sections it actually
        # cleaned). Two proofs, by section kind:
        #
        # - The versioned dicts (records, collections, manifests,
        #   pending) are seeded with the dict's mutation version
        #   only when every entry in the file was kept exactly
        #   once, in file order, round-tripping exactly (the key
        #   set _save writes, and the computed ID the file
        #   claims): from_dict copies those fields verbatim and
        #   validation pins their types, so that is the whole
        #   payload _save would serialize. Any entry dropped,
        #   deduplicated, capped, filtered by the blocklist or a
        #   key statement, or repaired (extra/missing fields, a
        #   wrong claimed ID) leaves the file unseeded, and the
        #   first save persists the cleaning exactly as before.
        # - The smaller sections are seeded with the digest of
        #   the bytes read. _save already serializes those on
        #   every save, and skips only when the serialized bytes
        #   hash to that digest under an unchanged stamp -- so
        #   any load-time transformation (sanitizing, pruning,
        #   normalizing, deduplicating) makes the serialization
        #   differ from the file and the file is rewritten,
        #   with no per-section audit to get wrong and no file
        #   text retained in memory.
        #
        # The stamp is captured before reading: a file changed
        # during or after the load has a different stamp at save
        # time and is rewritten. An absent file _save would
        # remove is seeded absent (a file planted since is
        # still removed); an absent file _save always writes is
        # not seeded, so the first save creates it as before.
        # A file this load did not read -- an operator-supplied
        # trust list or pinning policy -- is never seeded.
        def seed(filename: str, stamp, digest) -> None:
            if stamp is not None and digest is not None:
                self._saved_state[filename] = (stamp, None, None, digest)

        def seed_absent(filename: str) -> None:
            self._saved_state[filename] = (None, None, None, None)

        def load_list(filename: str) -> tuple[list, object, str | None]:
            """(entries, stamp, digest): entries is [] when the
            file is absent, unreadable, or not a list; stamp and
            digest are set only when a present file parsed as a
            list, stamp None only when the file was absent."""
            file = self.path / filename
            # lexists, not exists: a dangling symlink is present
            # state that cannot be read, not absent state — for
            # the fail-closed files below that difference is the
            # difference between refusing to start and silently
            # unblocking everyone / un-revoking a curator.
            if not os.path.lexists(file):
                return [], None, None
            stamp = _state_file_stamp(file)
            try:
                data, digest = read_state_json_with_digest(file)
            except (OSError, ValueError):
                return [], stamp, None
            if not isinstance(data, list):
                return [], stamp, None
            return data, stamp, digest

        # The trust list loads first and fails closed, like the
        # policy: a corrupt file must stop the node, never silently
        # unblock curators the operator blocked.
        trust_file = self.path / "trust.json"
        if not self._trust_list_given:
            if os.path.lexists(trust_file):
                stamp = _state_file_stamp(trust_file)
                try:
                    raw_trust, digest = read_state_json_with_digest(
                        trust_file)
                    self.trust_list = TrustList.from_dict(raw_trust)
                except (OSError, ValueError) as error:
                    raise ValueError(
                        f"refusing to start with an unreadable trust list "
                        f"in {trust_file}: {error}. Fix or delete the file; "
                        f"deleting it means nobody is blocked."
                    ) from error
                seed("trust.json", stamp, digest)
            else:
                seed_absent("trust.json")
        # Key statements load before the catalog and fail closed,
        # like the trust list: a corrupt file must stop the node,
        # never silently resurrect a revoked curator. Deleting the
        # file is the operator's explicit reset; statements re-gossip
        # from peers on later syncs.
        statements_file = self.path / "key_statements.json"
        if not os.path.lexists(statements_file):
            seed_absent("key_statements.json")
        else:
            stamp = _state_file_stamp(statements_file)
            try:
                raw_statements, digest = read_state_json_with_digest(
                    statements_file)
                if not isinstance(raw_statements, list):
                    raise ValueError("key statements must be a JSON list")
                if len(raw_statements) > MAX_KNOWN_KEY_STATEMENTS:
                    raise ValueError("too many key statements")
                for data in raw_statements:
                    if not isinstance(data, dict):
                        raise ValueError("key statement is not an object")
                    statement = KeyStatement.from_dict(data)
                    if not statement.verify():
                        raise ValueError(
                            "key statement does not verify: "
                            f"{statement.curator!r}")
                    if not statement.is_timely():
                        # Ingest refuses to learn a future-dated
                        # statement (it would win every newest-wins
                        # comparison for years, so no later honest
                        # rotation could supersede it); a copied
                        # file must not smuggle one past that rule.
                        raise ValueError(
                            "key statement is future-dated: "
                            f"{statement.curator!r}")
                    held = self.key_statements.get(statement.curator)
                    if supersedes(statement, held):
                        self.key_statements[statement.curator] = statement
                seed("key_statements.json", stamp, digest)
            except (OSError, ValueError, TypeError) as error:
                raise ValueError(
                    f"refusing to start with unreadable key statements "
                    f"in {statements_file}: {error}. Fix or delete the "
                    f"file; deleting it means no curator is treated as "
                    f"revoked or rotated until statements gossip back."
                ) from error
        # Malformed entries (missing fields, wrong types) are skipped
        # like unverifiable ones: from_dict raises TypeError on a
        # record without work_id/title, and one corrupt entry must
        # not crash the node with a traceback. 'doctor' reports what
        # was skipped and why.
        record_keys = frozenset(CatalogRecord.__dataclass_fields__) \
            | {"record_id"}
        entries, stamp, digest = load_list("records.json")
        clean = digest is not None
        for data in entries:
            if not isinstance(data, dict):
                clean = False
                continue
            try:
                record = CatalogRecord.from_dict(data)
                verified = record.verify()
            except (TypeError, ValueError, AttributeError):
                clean = False
                continue
            if verified and not self.trust_list.is_blocked(
                record.curator
            ) and self._statement_accepts(
                    record.curator, record.created_at):
                record_id = record.record_id
                if record_id in self.records \
                        or set(data) != record_keys \
                        or data.get("record_id") != record_id:
                    clean = False
                self.records[record_id] = record
            else:
                clean = False
        if clean:
            self._saved_state["records.json"] = (
                stamp, None, self.records.version, digest)
        collection_keys = frozenset(Collection.__dataclass_fields__) \
            | {"collection_id"}
        entries, stamp, digest = load_list("collections.json")
        clean = digest is not None
        for data in entries:
            if not isinstance(data, dict):
                clean = False
                continue
            try:
                collection = Collection.from_dict(data)
                verified = collection.verify()
            except (TypeError, ValueError, AttributeError):
                clean = False
                continue
            if verified and not self.trust_list.is_blocked(
                collection.curator
            ) and self._statement_accepts(
                collection.curator, collection.created_at
            ):
                collection_id = collection.collection_id
                if collection_id in self.collections \
                        or set(data) != collection_keys \
                        or data.get("collection_id") != collection_id:
                    clean = False
                self.collections[collection_id] = collection
            else:
                clean = False
        if clean:
            self._saved_state["collections.json"] = (
                stamp, None, self.collections.version, digest)
        entries, stamp, digest = load_list("notes.json")
        if stamp is None:
            seed_absent("notes.json")
        else:
            seed("notes.json", stamp, digest)
        for data in entries:
            if not isinstance(data, dict):
                continue
            try:
                note = SignedNote.from_dict(data)
                verified = note.verify()
            except (TypeError, ValueError, AttributeError):
                continue
            if verified and not self.trust_list.is_blocked(
                note.curator
            ) and self._statement_accepts(
                note.curator, note.created_at
            ) and self._note_caps_allow(note):
                self.notes.setdefault(note.note_id, note)
        manifest_keys = {"work_id", "size", "chunk_size",
                         "chunk_ids", "merkle_root"}
        entries, stamp, digest = load_list("manifests.json")
        clean = digest is not None
        for data in entries:
            try:
                manifest = Manifest.from_dict(data)
            except IntegrityError:
                clean = False
                continue
            # First valid manifest for a work wins: a duplicate
            # later in the file must not replace the manifest the
            # shelf's chunks were verified against.
            if manifest.work_id in self.manifests \
                    or set(data) != manifest_keys:
                clean = False
            self.manifests.setdefault(manifest.work_id, manifest)
        if clean:
            self._saved_state["manifests.json"] = (
                stamp, None, self.manifests.version, digest)
        entries, stamp, digest = load_list("pending.json")
        clean = digest is not None \
            and len(entries) <= MAX_PENDING_SCANNED
        for data in entries[:MAX_PENDING_SCANNED]:
            if len(self.pending) >= MAX_PENDING_WORKS:
                clean = False
                break
            try:
                manifest = Manifest.from_dict(data)
            except IntegrityError:
                clean = False
                continue
            if manifest.work_id in self.manifests \
                    or manifest.work_id in self.pending \
                    or set(data) != manifest_keys:
                clean = False
            if manifest.work_id not in self.manifests:
                self.pending.setdefault(manifest.work_id, manifest)
        if clean:
            self._saved_state["pending.json"] = (
                stamp, None, self.pending.version, digest)
        entries, stamp, digest = load_list("pinned.json")
        self.pinned = {
            work_id for work_id in entries
            if is_valid_work_id(work_id)
        }
        seed("pinned.json", stamp, digest)
        entries, stamp, digest = load_list("peers.json")
        seed("peers.json", stamp, digest)
        for data in entries[:MAX_PEERS_SCANNED]:
            if isinstance(data, dict):
                try:
                    announcement = PeerAnnouncement.from_dict(data)
                    verified = announcement.verify()
                except (TypeError, ValueError, AttributeError):
                    continue
                if verified and announcement.is_fresh():
                    held = self.peers.get(announcement.node_key)
                    # Newest wins, as in gossip: an older copy later
                    # in the file must not roll a peer back to a
                    # stale address.
                    if held is None or \
                            announcement.created_at > held.created_at:
                        self.peers[announcement.node_key] = announcement
        if len(self.peers) > MAX_KNOWN_PEERS:
            # The known-peer cap gossip enforces applies to a loaded
            # file too; the newest announcements are the ones kept.
            newest = sorted(
                self.peers.values(),
                key=lambda a: a.created_at, reverse=True,
            )[:MAX_KNOWN_PEERS]
            self.peers = {a.node_key: a for a in newest}
        entries, stamp, digest = load_list("holder_statements.json")
        if stamp is None:
            seed_absent("holder_statements.json")
        else:
            seed("holder_statements.json", stamp, digest)
        for data in entries[:MAX_HOLDER_STATEMENTS_SCANNED]:
            if isinstance(data, dict):
                try:
                    statement = HolderStatement.from_dict(data)
                    verified = statement.verify()
                except (TypeError, ValueError, AttributeError):
                    continue
                if verified and statement.is_fresh():
                    held = self.holder_statements.get(statement.node_key)
                    if held is not None:
                        # Newest wins for a key already kept, even
                        # once the kept cap is full.
                        if statement.created_at > held.created_at:
                            self.holder_statements[
                                statement.node_key] = statement
                    elif len(self.holder_statements) < \
                            MAX_KNOWN_HOLDER_STATEMENTS:
                        self.holder_statements[statement.node_key] = statement
        holdings_file = self.path / "holdings.json"
        if os.path.lexists(holdings_file):
            stamp = _state_file_stamp(holdings_file)
            try:
                raw_holdings, digest = read_state_json_with_digest(
                    holdings_file)
            except (OSError, ValueError):
                raw_holdings, digest = None, None
            self.holdings = sanitize_holdings(raw_holdings, int(time.time()))
            seed("holdings.json", stamp, digest)
        # Reputation is derived local state like holdings: a corrupt
        # file loads empty (ordering is lost, books are not), and
        # hostile entries drop one by one in sanitize_reputation.
        reputation_file = self.path / "reputation.json"
        if not os.path.lexists(reputation_file):
            seed_absent("reputation.json")
        else:
            stamp = _state_file_stamp(reputation_file)
            try:
                raw_reputation, digest = read_state_json_with_digest(
                    reputation_file)
            except (OSError, ValueError):
                raw_reputation, digest = None, None
            self.reputation = ReputationBook(
                sanitize_reputation(raw_reputation, int(time.time())))
            seed("reputation.json", stamp, digest)
        chunk_dir = self.path / "chunks"
        if os.path.lexists(chunk_dir):
            # The chunks directory itself must be a plain directory
            # inside the shelf. A symlink here used to be followed
            # both ways: outside chunks loaded and were served as
            # this shelf's, and the save-time prune then deleted
            # every 64-hex file in the target directory that this
            # shelf did not hold. Repair and backup already refuse
            # to follow it; the node now refuses to start, like the
            # fail-closed state files, rather than guess.
            info = chunk_dir.lstat()
            if stat.S_ISLNK(info.st_mode) or \
                    not stat.S_ISDIR(info.st_mode):
                raise ValueError(
                    f"refusing to start: {chunk_dir} is "
                    f"{'a symbolic link' if stat.S_ISLNK(info.st_mode) else 'not a directory'}, "
                    f"not a plain chunks directory inside the shelf. "
                    f"Move it aside and restore the chunks directory "
                    f"from a backup, or let the shelf rebuild it by "
                    f"syncing; 'doctor' and 'repair' report it "
                    f"without following it")
            for chunk_file in chunk_dir.iterdir():
                if not is_hex(chunk_file.name, 64):
                    continue
                try:
                    # lstat, not stat: a chunk is a regular file in
                    # this directory, never a link to somewhere else
                    # whose bytes this shelf would then serve (and
                    # whose target a later prune might be blamed
                    # for). A file larger than any chunk this
                    # protocol writes is refused unread, and the
                    # read itself is capped in case it grows.
                    info = chunk_file.lstat()
                    if not stat.S_ISREG(info.st_mode) or \
                            info.st_size > MAX_CHUNK_SIZE:
                        continue
                    # O_NOFOLLOW/O_NONBLOCK + fstat: a swap for a
                    # link or FIFO between lstat and open must not
                    # be followed or hang the load.
                    descriptor = os.open(
                        chunk_file,
                        os.O_RDONLY
                        | getattr(os, "O_NOFOLLOW", 0)
                        | getattr(os, "O_NONBLOCK", 0))
                    try:
                        opened = os.fstat(descriptor)
                        if not stat.S_ISREG(opened.st_mode) or \
                                opened.st_size > MAX_CHUNK_SIZE:
                            continue
                        with os.fdopen(descriptor, "rb") as handle:
                            descriptor = -1
                            data = handle.read(MAX_CHUNK_SIZE + 1)
                    finally:
                        if descriptor >= 0:
                            os.close(descriptor)
                except OSError:
                    continue
                if len(data) <= MAX_CHUNK_SIZE and \
                        chunk_id_for(data) == chunk_file.name:
                    self.chunks[chunk_file.name] = data
        # Operator choices fail closed: a corrupt policy or declined
        # list must stop the node, never silently widen what it pins
        # back to "everything".
        policy_file = self.path / "policy.json"
        if self.pin_policy is None:
            if os.path.lexists(policy_file):
                stamp = _state_file_stamp(policy_file)
                try:
                    raw_policy, digest = read_state_json_with_digest(
                        policy_file)
                    self.pin_policy = PinPolicy.from_dict(raw_policy)
                except (OSError, ValueError) as error:
                    raise ValueError(
                        f"refusing to start with an unreadable pinning "
                        f"policy in {policy_file}: {error}. Fix or delete "
                        f"the file; deleting it means pin everything."
                    ) from error
                seed("policy.json", stamp, digest)
            else:
                seed_absent("policy.json")
        declined_file = self.path / "declined.json"
        if os.path.lexists(declined_file):
            stamp = _state_file_stamp(declined_file)
            try:
                declined, digest = read_state_json_with_digest(
                    declined_file)
            except (OSError, ValueError) as error:
                raise ValueError(
                    f"refusing to start with an unreadable declined "
                    f"list in {declined_file}: {error}"
                ) from error
            if not isinstance(declined, list):
                raise ValueError(
                    f"declined list in {declined_file} must be a JSON list"
                )
            if len(declined) > MAX_DECLINED_WORKS:
                raise ValueError(
                    f"declined list in {declined_file} holds too many "
                    f"works; refusing to start rather than truncate it"
                )
            # Fail closed on any malformed entry, like the policy:
            # silently dropping one could be dropping the operator's
            # unpin decision for a real work, and sync would re-pin
            # it. The operator fixes or deletes the file explicitly.
            if not all(is_valid_work_id(work_id) for work_id in declined):
                raise ValueError(
                    f"declined list in {declined_file} holds entries "
                    f"that are not work IDs; refusing to start rather "
                    f"than silently drop an unpin decision. Fix or "
                    f"delete the file; deleting it means sync may "
                    f"re-pin works you unpinned."
                )
            self.declined = set(declined)
            seed("declined.json", stamp, digest)
        # Follows fail closed like the policy: a corrupt file must
        # stop the node, never silently drop who the reader chose
        # to follow (or invent follows nobody chose).
        follows_file = self.path / "follows.json"
        if os.path.lexists(follows_file):
            stamp = _state_file_stamp(follows_file)
            try:
                raw_follows, digest = read_state_json_with_digest(
                    follows_file)
                if not isinstance(raw_follows, list):
                    raise ValueError("follows must be a JSON list")
                if len(raw_follows) > MAX_FOLLOWED_CURATORS:
                    raise ValueError("too many followed curators")
                self.followed_curators = {
                    normalize_curator_key(key) for key in raw_follows}
                seed("follows.json", stamp, digest)
            except (OSError, ValueError) as error:
                raise ValueError(
                    f"refusing to start with unreadable followed "
                    f"curators in {follows_file}: {error}. Fix or "
                    f"delete the file; deleting it means following "
                    f"nobody."
                ) from error
        else:
            seed_absent("follows.json")
        # Pledges fail closed like the policy: a corrupt file must
        # stop the node, never silently drop a commitment the
        # operator made to keep a collection alive.
        pledges_file = self.path / "pledges.json"
        if not os.path.lexists(pledges_file):
            seed_absent("pledges.json")
        else:
            stamp = _state_file_stamp(pledges_file)
            try:
                raw_pledges, digest = read_state_json_with_digest(
                    pledges_file)
                if not isinstance(raw_pledges, list):
                    raise ValueError("pledges must be a JSON list")
                if len(raw_pledges) > MAX_PLEDGES:
                    raise ValueError("too many pledges")
                for data in raw_pledges:
                    pledge = Pledge.from_dict(data)
                    if pledge.pledged_at > \
                            int(time.time()) + MAX_PLEDGE_FUTURE_SKEW:
                        raise ValueError(
                            "pledge is dated in the future: "
                            f"{pledge.target}")
                    if pledge.target in self.pledges:
                        raise ValueError(
                            f"duplicate pledge target {pledge.target}")
                    self.pledges[pledge.target] = pledge
                seed("pledges.json", stamp, digest)
            except (OSError, ValueError, TypeError) as error:
                raise ValueError(
                    f"refusing to start with unreadable preservation "
                    f"pledges in {pledges_file}: {error}. Fix or delete "
                    f"the file; deleting it means no pledge binds this "
                    f"shelf."
                ) from error

        # Extracted text must not outlive the copy it came from: an
        # index entry for a work this shelf no longer holds (unpinned
        # while offline, chunks lost) is dropped and the drop saved.
        self.fulltext_index.retain(
            {wid for wid in self.manifests if self.has_work(wid)})
        self.fulltext_index.save_if_dirty()

    def _save(self) -> None:
        with self._save_lock:
            self._save_locked()

    def _save_locked(self) -> None:
        if not self.path:
            return
        # Checked before anything is written: if chunks/ was
        # swapped for a symlink (or a plain file) after load, the
        # chunk writes and the prune below would otherwise operate
        # on whatever directory the link names, deleting its
        # 64-hex files. Refuse the whole save instead.
        chunk_dir = self.path / "chunks"
        if os.path.lexists(chunk_dir):
            info = chunk_dir.lstat()
            if stat.S_ISLNK(info.st_mode) or \
                    not stat.S_ISDIR(info.st_mode):
                raise ValueError(
                    f"refusing to save: {chunk_dir} is not a plain "
                    f"chunks directory inside the shelf (it is "
                    f"{'a symbolic link' if stat.S_ISLNK(info.st_mode) else 'not a directory'}); "
                    f"nothing was written through it")
        # Every state file is replaced atomically (see statefile.py):
        # a crash mid-save leaves the previous file whole, and a
        # symlink planted at a state file's name is replaced itself
        # rather than followed onto whatever it points at.
        #
        # A file whose payload this process already wrote -- or
        # _load proved already on disk -- and whose on-disk
        # stamp (inode, size, mtime) is exactly the stamp
        # that write or load left, is not rewritten: every save
        # used to re-serialize and rewrite every state file and
        # lstat every chunk, so a save that changed only
        # reputation on a 20,000-record / 20,000-chunk shelf cost
        # ~1.2 s and rewrote a 15 MB records.json identically,
        # paid again on every round, and the first save after
        # loading paid it again even when nothing had changed.
        # The stamp check is what keeps the old guarantees: a
        # state file deleted, edited, or swapped for a symlink
        # since the write or load has a different (or no, or
        # non-regular) stamp and is written again, over the name
        # itself. The catalog/collections/manifest dicts carry
        # a mutation version, so an unchanged one is not even
        # re-serialized; the smaller sections compare their
        # serialized text, or -- on the first save after a load
        # that seeded only the digest of the bytes read -- the
        # digest of that text. A section loading cleaned was
        # never seeded (versioned dicts) or serializes to
        # different bytes than the file held (the rest), so the
        # cleaning is still persisted by that first save.
        # Mutating a stored record/collection/manifest in place is
        # not tracked, as with the indexes; they are replaced, not
        # edited, everywhere in the codebase.

        def write_json(filename: str, payload,
                       ensure_ascii: bool = True,
                       version: int | None = None) -> None:
            # ``payload`` is a callable so a version-matched file
            # is skipped without building its payload at all.
            path = self.path / filename
            cached = self._saved_state.get(filename)
            if cached is not None and version is not None \
                    and cached[2] == version \
                    and cached[0] is not None \
                    and _state_file_stamp(path) == cached[0]:
                return
            text = json.dumps(payload(), ensure_ascii=ensure_ascii,
                              indent=1)
            if cached is not None and cached[0] is not None \
                    and _state_file_stamp(path) == cached[0] \
                    and (cached[1] == text
                         or (cached[3] is not None
                             and hashlib.sha256(
                                 text.encode("utf-8")).hexdigest()
                             == cached[3])):
                self._saved_state[filename] = (
                    cached[0],
                    text if version is None else None, version, None)
                return
            write_state_text(path, text)
            # A versioned file needs no retained text (the version
            # is the comparison); keeping a large catalog's whole
            # serialization in memory just to skip rewriting it
            # would trade disk work for resident memory.
            self._saved_state[filename] = (
                _state_file_stamp(path),
                text if version is None else None, version, None)

        def remove(filename: str) -> None:
            path = self.path / filename
            if self._saved_state.get(filename) == (None, None, None, None) \
                    and not os.path.lexists(path):
                return
            path.unlink(missing_ok=True)
            self._saved_state[filename] = (None, None, None, None)

        def write_or_remove(filename: str, payload,
                            ensure_ascii: bool = True) -> None:
            # ``payload`` is a callable returning a falsy value
            # when the file should not exist.
            value = payload()
            if value:
                write_json(filename, lambda: value, ensure_ascii)
            else:
                remove(filename)

        def version_of(mapping) -> int | None:
            # A plain dict swapped in wholesale has no version;
            # its file then goes through the text comparison.
            return getattr(mapping, "version", None)

        write_json("records.json",
                   lambda: [r.to_dict()
                            for r in self.records.values()], False,
                   version_of(self.records))
        write_json("collections.json",
                   lambda: [c.to_dict()
                            for c in self.collections.values()], False,
                   version_of(self.collections))
        write_json("manifests.json",
                   lambda: [m.to_dict()
                            for m in self.manifests.values()],
                   version=version_of(self.manifests))
        write_json("pending.json",
                   lambda: [m.to_dict()
                            for m in self.pending.values()],
                   version=version_of(self.pending))
        write_json("pinned.json", lambda: sorted(self.pinned))
        write_json("declined.json", lambda: sorted(self.declined))
        if self.pin_policy is None or self.pin_policy.is_unrestricted:
            remove("policy.json")
        else:
            write_json("policy.json",
                       lambda: self.pin_policy.to_dict())
        write_or_remove("trust.json",
                        lambda: self.trust_list.to_dict()
                        if self.trust_list.blocked else None)
        write_or_remove("follows.json",
                        lambda: sorted(self.followed_curators)
                        if self.followed_curators else None)
        write_or_remove(
            "notes.json",
            lambda: [n.to_dict() for n in sorted(
                self.notes.values(), key=lambda n: n.note_id)],
            False)
        write_or_remove(
            "key_statements.json",
            lambda: [s.to_dict() for s in sorted(
                self.key_statements.values(), key=lambda s: s.curator)],
            False)
        write_or_remove(
            "pledges.json",
            lambda: [p.to_dict() for p in sorted(
                self.pledges.values(), key=lambda p: p.target)],
            False)
        write_json("peers.json",
                   lambda: [p.to_dict()
                            for p in self.peers.values()], False)
        write_or_remove(
            "holder_statements.json",
            lambda: [s.to_dict() for s in sorted(
                self.holder_statements.values(),
                key=lambda s: s.node_key)],
            False)
        write_json("holdings.json", lambda: self.holdings, False)
        write_or_remove(
            "reputation.json",
            lambda: self.reputation.to_list()
            if len(self.reputation) else None)
        self.fulltext_index.save_if_dirty()
        chunk_dir = self.path / "chunks"
        chunk_dir.mkdir(exist_ok=True)
        # The chunk directory is listed (names and types only,
        # no per-file stat) and the repair scan below runs only
        # when the listing disagrees with the chunk set: a chunk
        # file deleted, an orphan planted, or a symlink swapped
        # over a chunk's name all show in the listing and are
        # repaired exactly as before, while an untouched
        # directory of 20,000 chunks is not lstat-ed file by file
        # on every save. (The directory's own timestamps were
        # tried first and are too coarse: an unlink-and-symlink
        # inside one timestamp tick left them unchanged.)
        # Editing a chunk file's bytes in place shows in neither
        # listing nor set, and the old scan left a regular file
        # as it was anyway; loading re-hashes it.
        on_disk = {}
        try:
            with os.scandir(chunk_dir) as entries:
                for entry in entries:
                    # Chunk IDs are hex by construction, so a name
                    # the shelf holds needs no hex check; only an
                    # unknown name is checked, to tell an orphan
                    # chunk from an unrelated file.
                    if entry.name in self.chunks or \
                            is_hex(entry.name, 64):
                        on_disk[entry.name] = entry.is_file(
                            follow_symlinks=False)
        except OSError:
            on_disk = {}
        if on_disk.keys() == self.chunks.keys() \
                and all(on_disk.values()):
            return
        for cid, data in self.chunks.items():
            chunk_file = chunk_dir / cid
            try:
                info = chunk_file.lstat()
            except OSError:
                info = None
            if info is None or not stat.S_ISREG(info.st_mode):
                # Missing, or a symlink/device planted at the chunk's
                # name: write the verified bytes over the name itself
                # (atomic replace), never through a link onto its
                # target. A regular file already there is left as
                # it is, as before; loading re-hashes it.
                write_state_bytes(chunk_file, data)
        # Chunks dropped from memory (a pending work that proved to
        # be manifest poisoning) must not resurrect from disk on the
        # next load: the in-memory set is the shelf's truth.
        for chunk_file in chunk_dir.iterdir():
            if is_hex(chunk_file.name, 64) and chunk_file.name not in self.chunks:
                try:
                    chunk_file.unlink()
                except OSError:
                    pass

    # -- adding works ---------------------------------------------------
    def _refuse_dead_key(self, identity: Identity, what: str) -> None:
        statement = self.key_statements.get(identity.public_key_hex)
        if statement is not None:
            successor = (
                f" Sign with the successor key {statement.successor} "
                f"({statement.successor_pseudonym}) instead."
                if statement.successor else ""
            )
            raise ValueError(
                f"curator key {identity.pseudonym} is "
                f"{'revoked' if statement.kind == KIND_REVOKE else 'rotated away'}"
                f" on this shelf; refusing to sign new {what} with it."
                f"{successor}"
            )

    def add_work(
        self,
        data: bytes,
        identity: Identity,
        *,
        title: str,
        chunk_size: int = DEFAULT_CHUNK_SIZE,
        save: bool = True,
        **metadata,
    ) -> CatalogRecord:
        """Add a work's bytes plus a signed catalog record, and pin it.

        Adding the same bytes again returns a record for the same work
        ID and stores no duplicate chunks (deduplication by hash).

        Refuses to sign with a key this shelf knows is revoked or
        rotated away: every shelf that learned the statement would
        refuse the record, so signing anyway would silently publish
        into the void. Sign with the successor key instead.
        """
        self._refuse_dead_key(identity, "records")
        manifest, chunks = split_work(data, chunk_size=chunk_size)
        record = record_for_work(manifest, identity, title=title, **metadata)
        if not record.validate():
            # Refuse before touching the shelf: a record other
            # shelves would reject at ingest (oversized fields,
            # terminal/bidi controls in the title) must not be
            # signed, stored, and pinned here either.
            raise ValueError(
                "the catalog fields failed validation (a field is "
                "oversized, or the title/author/tags carry control "
                "or direction-override characters); fix the fields "
                "and add the work again")
        self.pending.pop(manifest.work_id, None)
        self.declined.discard(manifest.work_id)
        self.manifests[manifest.work_id] = manifest
        self.chunks.update(chunks)
        self.pinned.add(manifest.work_id)
        self.records[record.record_id] = record
        if save:
            self._save()
        return record

    def add_record(self, record: CatalogRecord, save: bool = True,
                   _preverified: bool = False) -> bool:
        """Accept a catalog record if its signature verifies, its
        curator is not on this shelf's blocklist, and no key statement
        (revocation, or rotation dated before the record) refuses it.

        An exact duplicate of a record already held -- every field,
        signature included -- is not verified again: the copy held
        here was verified when it was accepted, and re-checking the
        same bytes on every sync made re-syncing a large catalog
        cost two signature verifications per record already on the
        shelf. A record that merely shares the held record's ID
        (the ID does not cover the signature) is verified as usual.
        ``_preverified`` is for the sync ingest path, which has just
        verified this record itself; blocked/statement checks still
        run here."""
        if self.trust_list.is_blocked(record.curator):
            return False
        if not self._statement_accepts(record.curator, record.created_at):
            # Revoked (or rotated-away) key: refused either way, so
            # refuse before signature verification — a flood signed
            # with a dead key must not cost a verification each.
            return False
        if not _preverified:
            if record.validate() and \
                    self.records.get(record.record_id) == record:
                return False  # exact duplicate: already held, verified
            if not record.verify():
                return False
        is_new = record.record_id not in self.records
        self.records[record.record_id] = record
        if is_new and save:
            self._save()
        return is_new

    def add_collection(self, collection: Collection, save: bool = True,
                       _preverified: bool = False) -> bool:
        if self.trust_list.is_blocked(collection.curator):
            return False
        if not self._statement_accepts(
                collection.curator, collection.created_at):
            return False  # dead key: refused before verification
        if not _preverified:
            if collection.validate() and \
                    self.collections.get(collection.collection_id) \
                    == collection:
                return False  # exact duplicate, as in add_record
            if not collection.verify():
                return False
        is_new = collection.collection_id not in self.collections
        self.collections[collection.collection_id] = collection
        if is_new and save:
            self._save()
        return is_new

    # -- signed notes (comments and reviews) -------------------------
    def _note_caps_allow(self, note: SignedNote) -> bool:
        """Per-work and per-curator-per-work storage caps. A note
        already held always passes (it is not new storage)."""
        if note.note_id in self.notes:
            return True
        on_work = [n for n in self.notes.values()
                   if n.work_id == note.work_id]
        if len(on_work) >= MAX_NOTES_PER_WORK:
            return False
        mine = sum(1 for n in on_work
                   if n.curator.lower() == note.curator.lower())
        return mine < MAX_NOTES_PER_CURATOR_PER_WORK

    def add_note(self, note: SignedNote, save: bool = True,
                 _preverified: bool = False) -> bool:
        """Accept a signed note if it verifies, its curator is not
        blocked, no key statement refuses it, the work is known to
        this shelf (a catalog record or a manifest — notes about
        works nobody here has heard of are unbounded spam surface,
        and a later sync re-offers the note once the work is
        known), and the per-work caps allow it."""
        if not isinstance(note, SignedNote):
            return False
        if self.trust_list.is_blocked(note.curator):
            return False
        if not self._statement_accepts(note.curator, note.created_at):
            return False
        if not _preverified:
            if note.validate() and \
                    self.notes.get(note.note_id) == note:
                return False  # exact duplicate, verified when held
            if not note.verify():
                return False
        if note.work_id not in self.manifests \
                and not self.records_for(note.work_id):
            return False
        if not self._note_caps_allow(note):
            return False
        is_new = note.note_id not in self.notes
        self.notes[note.note_id] = note
        if is_new and save:
            self._save()
        return is_new

    def publish_note(self, identity: Identity, work_id: str,
                     text: str, kind: str = "comment",
                     rating: int | None = None) -> SignedNote:
        """Sign a comment/review with this shelf's curator key and
        keep it. Refuses a dead key, an unknown work, and text the
        network would refuse at ingest, with a reason a person can
        act on."""
        self._refuse_dead_key(identity, "notes")
        if kind not in NOTE_KINDS:
            raise ValueError("a note is a comment or a review")
        if rating is not None and kind != "review":
            raise ValueError("only a review carries a rating")
        text = text.strip()
        if not text:
            raise ValueError("write something first — the note is empty")
        if len(text) > MAX_NOTE_TEXT:
            raise ValueError(
                f"that note is longer than {MAX_NOTE_TEXT} characters; "
                "shorten it and post again")
        if work_id not in self.manifests \
                and not self.records_for(work_id):
            raise ValueError(
                "this shelf does not know that work, so it cannot "
                "keep a note about it")
        note = SignedNote(work_id=work_id, text=text, kind=kind,
                          rating=rating)
        note.sign_with(identity)
        if not note.validate():
            raise ValueError(
                "the note failed validation (control or "
                "direction-override characters in the text?)")
        if not self.add_note(note, _preverified=True):
            raise ValueError(
                "this shelf refused the note (blocked curator key, "
                "or the per-work note caps are full)")
        return note

    def notes_for(self, work_id: str) -> list[SignedNote]:
        """Signed notes about one work: curators this reader
        follows first, then oldest claimed date first within each
        group. No ranking beyond that local choice. Blocked
        curators' notes are purged on block and filtered here too,
        so a hand-planted note cannot show either."""
        notes = [n for n in self.notes.values()
                 if n.work_id == work_id
                 and not self.trust_list.is_blocked(n.curator)]
        return sorted(notes, key=lambda n: (
            not self.is_following(n.curator),
            n.created_at, n.note_id))

    # -- followed curators (local reader choice) -------------------
    def is_following(self, curator: object) -> bool:
        """True if this reader follows the key. Blocked beats
        followed, always."""
        return (isinstance(curator, str)
                and curator.lower() in self.followed_curators
                and not self.trust_list.is_blocked(curator))

    def follow_curator(self, curator: str) -> bool:
        """Follow a curator key on this shelf only. Returns True
        if newly followed. Never published: no signed record, no
        gossip, no bundle carries who you follow."""
        key = normalize_curator_key(curator)
        if self.trust_list.is_blocked(key):
            raise ValueError(
                "that curator is blocked on this shelf; unblock "
                "them before following")
        if key in self.followed_curators:
            return False
        if len(self.followed_curators) >= MAX_FOLLOWED_CURATORS:
            raise ValueError(
                f"this shelf already follows "
                f"{MAX_FOLLOWED_CURATORS} curators; unfollow one "
                f"first")
        self.followed_curators.add(key)
        self._save()
        return True

    def unfollow_curator(self, curator: str) -> bool:
        """Stop following a curator key. Returns True if they
        were followed. Their material stays; only the local
        highlighting and replication preference end."""
        key = normalize_curator_key(curator)
        if key not in self.followed_curators:
            return False
        self.followed_curators.discard(key)
        self._save()
        return True

    def followed_notes(self, limit: int = 50) -> list[SignedNote]:
        """Recent signed notes from followed curators, across all
        works, newest claimed date first (claimed, not proven —
        callers label it). Chronological only: no ranking, no
        engagement metrics."""
        notes = [n for n in self.notes.values()
                 if self.is_following(n.curator)]
        notes.sort(key=lambda n: (n.created_at, n.note_id),
                   reverse=True)
        return notes[:max(0, limit)]

    def followed_collections(
            self) -> list[tuple[str, Collection]]:
        """Current collections from followed curators, newest
        claimed date first, as (collection ID, collection)."""
        items = [(cid, c) for cid, c
                 in self.current_collection_items()
                 if self.is_following(c.curator)]
        items.sort(key=lambda item: (item[1].created_at, item[0]),
                   reverse=True)
        return items

    def publish_collection(
        self, identity: Identity, name: str, work_ids: list[str], description: str = ""
    ) -> Collection:
        """Sign version 1 of a new collection series and keep it.

        Refuses a dead (revoked/rotated) key and a blocked own key
        instead of returning a collection this shelf did not keep.
        """
        self._refuse_dead_key(identity, "collections")
        collection = Collection(
            name=name, description=description,
            work_ids=list(dict.fromkeys(work_ids)),
        )
        collection.sign_with(identity)
        if not self.add_collection(collection):
            raise ValueError(
                "this shelf refused the collection (blocked curator "
                "key, or the fields failed validation)"
            )
        return collection

    # -- collection versions -------------------------------------------
    # The *_items variants carry each collection's ID from the dict
    # key it is held under. ``collection_id`` is a canonical-JSON
    # hash of the whole signed payload, work list included, so a
    # page or listing that asks every shown collection for its ID
    # re-hashes up to 10,000 work IDs per collection -- reproduced:
    # 100 collections at the cap cost ~0.7 s on every reader
    # collections/curator page and ~0.7 s to sort a 100-version
    # history, paid again identically on every reload. Every write
    # path (load, add, bundle import) keys ``self.collections`` by
    # the computed ID, so the key *is* the ID; a collection
    # hand-planted in memory under a wrong key is listed under
    # that key (which is also the key its page resolves by), and
    # cannot persist that way, since collections.json is a list
    # and load re-keys by ID.
    def collection_items_for_curator(
        self, curator: str
    ) -> list[tuple[str, Collection]]:
        """One curator's collections in catalog order, from the
        index the collections dict maintains -- the reader curator
        page and a series history used to scan every collection
        the shelf had replicated (and derive every fork) to list
        one curator's, so the page cost linear time in shelf size
        even for a curator with a single list. A plain dict
        swapped in wholesale has no index, so it is scanned,
        never trusted stale."""
        if isinstance(self.collections, _CollectionsByCurator):
            return self.collections.items_for_curator(curator)
        return [(cid, c) for cid, c in self.collections.items()
                if getattr(c, "curator", "") == curator]

    def collection_history_items(
        self, curator: str, series: str
    ) -> list[tuple[str, Collection]]:
        """Every held version of one curator's series, oldest
        first, as (collection ID, collection) pairs."""
        return sorted(
            ((cid, c)
             for cid, c in self.collection_items_for_curator(curator)
             if c.series == series and series),
            key=lambda item: (item[1].version, item[1].created_at,
                              item[0]),
        )

    def collection_history(
        self, curator: str, series: str
    ) -> list[Collection]:
        """Every held version of one curator's series, oldest first."""
        return [c for _, c in self.collection_history_items(
            curator, series)]

    @staticmethod
    def _fork_items_from(items):
        by_series: dict[
            tuple[str, str], list[tuple[str, Collection]]] = {}
        for cid, collection in items:
            if collection.series:
                by_series.setdefault(
                    (collection.curator, collection.series), []
                ).append((cid, collection))
        forks = []
        for versions in by_series.values():
            top = max(c.version for _, c in versions)
            leaders = [item for item in versions
                       if item[1].version == top]
            if len(leaders) > 1:
                forks.append(sorted(leaders, key=lambda item: item[0]))
        return forks

    def collection_fork_items(
        self,
    ) -> list[list[tuple[str, Collection]]]:
        """Forked series (see ``collection_forks``) as
        (collection ID, collection) pairs, leaders sorted by ID."""
        return self._fork_items_from(self.collections.items())

    def collection_forks(self) -> list[list[Collection]]:
        """Series whose highest version arrived as two different
        signed collections (the curator signed twice at one version,
        or a stolen key did). There is no honest winner: the fork is
        reported, and no version of it counts as current."""
        return [[c for _, c in leaders]
                for leaders in self.collection_fork_items()]

    @staticmethod
    def _current_items_from(items):
        # A series is scoped by its curator, so deriving forks and
        # current versions from one curator's items alone gives
        # exactly that curator's slice of the whole-shelf answer.
        items = list(items)
        forked = {
            (leaders[0][1].curator, leaders[0][1].series)
            for leaders in Node._fork_items_from(items)
        }
        current: dict[tuple[str, str], tuple[str, Collection]] = {}
        legacy: list[tuple[str, Collection]] = []
        for cid, collection in items:
            if not collection.series:
                legacy.append((cid, collection))
                continue
            key = (collection.curator, collection.series)
            if key in forked:
                continue
            held = current.get(key)
            if held is None or collection.version > held[1].version:
                current[key] = (cid, collection)
        return legacy + list(current.values())

    def current_collection_items(
        self,
    ) -> list[tuple[str, Collection]]:
        """Current collections (see ``current_collections``) as
        (collection ID, collection) pairs."""
        return self._current_items_from(self.collections.items())

    def current_collection_items_for_curator(
        self, curator: str
    ) -> list[tuple[str, Collection]]:
        """One curator's current collections, without scanning
        every other curator's (see
        ``collection_items_for_curator``)."""
        return self._current_items_from(
            self.collection_items_for_curator(curator))

    def current_collections(self) -> list[Collection]:
        """The version of each list a reader should see: the highest
        version of every series, plus legacy unversioned collections
        (each its own list). A forked series contributes nothing —
        picking a winner by arrival order would let whoever syncs
        first decide what followers pin."""
        return [c for _, c in self.current_collection_items()]

    def find_collection(self, target: str) -> Collection | None:
        """Resolve a collection ID, or a series ID to its current
        version (None when the series is unknown or forked)."""
        held = self.collections.get(target)
        if held is not None:
            return held
        if is_valid_series_id(target):
            matches = [
                c for c in self.current_collections()
                if c.series == target
            ]
            # A series string is scoped by curator; if two curators
            # somehow use it, the bare series names neither.
            if len(matches) == 1:
                return matches[0]
        return None

    def update_collection(
        self,
        identity: Identity,
        target: str,
        *,
        work_ids: list[str] | None = None,
        add: list[str] | None = None,
        remove: list[str] | None = None,
        name: str | None = None,
        description: str | None = None,
    ) -> Collection:
        """Sign the next version of your own collection.

        ``target`` is a series ID or any held version's collection
        ID; the new version always succeeds the current one, so an
        update based on a stale copy still lands on top of the
        newest list instead of forking it. Only the curator key
        that signed the series can update it — a series string
        copied by another key is that key's own list. Updating a
        legacy unversioned collection starts a series whose first
        version names the legacy collection as its predecessor.
        """
        self._refuse_dead_key(identity, "collections")
        base = self.find_collection(target)
        if base is None and is_valid_series_id(target):
            # Bare series, ambiguous across curators in general —
            # but the updating key disambiguates its own list.
            own = [
                c for c in self.current_collections()
                if c.series == target
                and c.curator == identity.public_key_hex
            ]
            base = own[0] if len(own) == 1 else None
        if base is None:
            raise ValueError(
                f"no current collection {target!r} on this shelf "
                "(unknown, or its newest version is forked — publish "
                "a new series to resolve a fork)"
            )
        if base.curator != identity.public_key_hex:
            raise ValueError(
                "only the curator key that signed a collection can "
                "update it; publish your own collection instead"
            )
        if base.series:
            own = [
                c for c in self.current_collections()
                if c.series == base.series
                and c.curator == identity.public_key_hex
            ]
            current = own[0] if len(own) == 1 else None
            if current is None:
                raise ValueError(
                    "this collection's newest version is forked; "
                    "publish a new series to resolve it"
                )
            base = current
            if base.version >= MAX_COLLECTION_VERSION:
                raise ValueError("collection version limit reached")
            series, version = base.series, base.version + 1
        else:
            series, version = new_series_id(), 1
        works = list(base.work_ids) if work_ids is None else list(work_ids)
        for work_id in remove or []:
            works = [w for w in works if w != work_id]
        for work_id in add or []:
            if work_id not in works:
                works.append(work_id)
        works = list(dict.fromkeys(works))
        if not all(is_valid_work_id(w) for w in works):
            raise ValueError("work IDs must look like cl1-<sha256>")
        updated = Collection(
            name=base.name if name is None else name,
            description=(
                base.description if description is None else description
            ),
            work_ids=works,
            series=series,
            version=version,
            previous=base.collection_id,
        )
        updated.sign_with(identity)
        if not self.add_collection(updated):
            raise ValueError(
                "this shelf refused the update (blocked curator key, "
                "or the fields failed validation)"
            )
        return updated

    # -- operator control: policy, unpin, prune ---------------------------
    def set_pin_policy(self, policy: PinPolicy | None) -> None:
        """Set (or clear, with None) the standing pinning policy.

        Persisted in the data directory, so it survives restarts and
        binds every later sync. It governs future syncs only: works
        already pinned stay pinned until ``unpin`` — narrowing a
        policy must not silently delete a shelf.
        """
        self.pin_policy = policy
        self._save()

    def _collection_works_for(self, targets) -> set[str]:
        """Work IDs a set of collection targets selects: exact
        version IDs as named, plus the *current* version of each
        series named as ``series@curator`` so a copied series string
        under another key selects nothing (an update that drops a
        work stops selecting it; one that adds a work starts; a
        forked series selects nothing until the curator resolves
        it). Shared by the pinning policy and preservation pledges,
        which must agree on what a follow ID means."""
        if not targets:
            return set()
        works: set[str] = set()
        # Exact version IDs resolve by direct lookup, never by
        # scanning: ``collection_id`` is a canonical-JSON hash of
        # the whole signed payload, work list included, so asking
        # every held collection for its ID cost ~6.6 s on a shelf
        # with 200 collections at the 10,000-work cap -- paid on
        # every sync, health report, and unpin that resolved a
        # pledge or policy, even when the only target was a follow
        # ID. Every write path (load, add, bundle import) keys
        # ``self.collections`` by the computed ID, so the lookup
        # finds exactly the named version; the matched collection
        # is re-hashed once to confirm the key still names it, so a
        # value planted under another collection's ID selects
        # nothing. A collection hand-planted under a wrong key is
        # not found by exact ID (it cannot persist that way:
        # collections.json is a list and load re-keys by ID).
        for target in targets:
            if is_valid_collection_id(target):
                collection = self.collections.get(target)
                if collection is not None and \
                        collection.collection_id == target:
                    works.update(collection.work_ids)
        # Follow IDs are the only targets that need the current
        # version of each series; exact-only targets skip that
        # derivation too.
        if any(isinstance(target, str) and "@" in target
               for target in targets):
            for collection in self.current_collections():
                if collection.follow_id and \
                        collection.follow_id in targets:
                    works.update(collection.work_ids)
        return works

    def _selected_collection_works(self) -> set[str]:
        """Work IDs the pinning policy's collection filter selects."""
        if self.pin_policy is None:
            return set()
        return self._collection_works_for(self.pin_policy.collections)

    # -- preservation pledges -------------------------------------------
    def _active_pledge_targets(self, now: int | None = None) -> set[str]:
        when = int(time.time()) if now is None else now
        return {p.target for p in self.pledges.values() if p.is_active(when)}

    def _pledged_works(self, now: int | None = None) -> set[str]:
        """Works an active pledge currently binds this shelf to keep."""
        return self._collection_works_for(self._active_pledge_targets(now))

    def pledge_collection(
        self, target: str, *, until: int | None = None, note: str = "",
        now: int | None = None,
    ) -> dict:
        """Pledge this shelf to preserve a collection's works.

        ``target`` is a follow ID (tracks the series' current
        version) or an exact version ID. The collection need not be
        known yet — pledging a follow ID someone handed you, then
        syncing, is the point — but until it arrives the pledge
        selects nothing and ``pledge_status`` says so. Pledging a
        target already pledged renews it (new expiry/note, original
        ``pledged_at`` kept). While active, the pledge overrides
        the pinning policy and an earlier ``unpin`` on sync, and
        ``unpin`` refuses its works; it does not override the
        blocklist, key revocation, or the disk budget. This fetches
        nothing by itself: the next sync does the keeping.
        """
        when = int(time.time()) if now is None else now
        # Validate (and normalise) before touching state; a renewal
        # must still name a sane expiry from today, not from the
        # original pledge date.
        candidate = Pledge(target=target, pledged_at=when,
                           until=until, note=note)
        existing = self.pledges.get(candidate.target)
        if existing is None and len(self.pledges) >= MAX_PLEDGES:
            raise ValueError(f"too many pledges (cap {MAX_PLEDGES})")
        pledge = Pledge(
            target=candidate.target,
            pledged_at=existing.pledged_at if existing else when,
            until=until, note=note,
        )
        self.pledges[pledge.target] = pledge
        self._save()
        return {"pledge": pledge, "renewed": existing is not None}

    def remove_pledge(self, target: str) -> bool:
        """End a pledge. Works already pinned stay pinned — the
        policy governs future syncs, and ``unpin`` prunes — so
        removing a pledge never deletes a shelf by surprise.
        Returns True if a pledge was removed."""
        key = target.strip().lower() if isinstance(target, str) else ""
        if key not in self.pledges:
            return False
        del self.pledges[key]
        self._save()
        return True

    def pledge_status(self, now: int | None = None) -> list[dict]:
        """Whether this shelf is keeping each pledge, plainly.

        ``state`` is ``expired`` (no longer binding), ``unknown``
        (the collection has not reached this shelf), ``forked``
        (the series' newest version is forked, so it selects
        nothing), ``keeping`` (every listed work held here), or
        ``incomplete`` (some listed works missing or only pending —
        sync from a shelf that holds them). ``min_known_copies`` is
        the fewest known sources (this shelf plus fresh served
        sightings) among the listed works, the number that says how
        close the weakest work is to vanishing."""
        when = int(time.time()) if now is None else now
        if prune_holdings(self.holdings, when):
            self._save()
        forked = {
            f"{leaders[0].series}@{leaders[0].curator}"
            for leaders in self.collection_forks()
        }
        # Resolve every follow target and every held check once.
        # Asking current_collections() per pledge rescans (and
        # re-derives forks over) every collection each time, and
        # testing membership in the held *list* made one pledge to
        # a 10,000-work collection quadratic in its works -- a
        # status report must stay linear in what it lists.
        current_by_follow: dict[str, Collection] = {}
        for collection in self.current_collections():
            if collection.follow_id:
                current_by_follow.setdefault(
                    collection.follow_id, collection)
        held_cache: dict[str, bool] = {}

        def is_held(work_id: str) -> bool:
            held = held_cache.get(work_id)
            if held is None:
                held = held_cache[work_id] = self.has_work(work_id)
            return held

        rows = []
        for pledge in sorted(self.pledges.values(),
                             key=lambda p: (p.pledged_at, p.target)):
            if pledge.is_follow:
                collection = current_by_follow.get(pledge.target)
            else:
                collection = self.collections.get(pledge.target)
            works = list(collection.work_ids) if collection else []
            held_flags = [is_held(w) for w in works]
            held = sum(held_flags)
            pending = sum(
                1 for w, is_held_work in zip(works, held_flags)
                if not is_held_work and w in self.pending)
            missing = [
                w for w, is_held_work in zip(works, held_flags)
                if not is_held_work and w not in self.pending]
            known = [
                (1 if is_held_work else 0) + sum(
                    1 for entry in self.holdings.get(w, {}).values()
                    if entry.get("served_at") is not None)
                for w, is_held_work in zip(works, held_flags)
            ]
            if not pledge.is_active(when):
                state = "expired"
            elif pledge.target in forked:
                state = "forked"
            elif collection is None:
                state = "unknown"
            elif missing or pending:
                state = "incomplete"
            else:
                state = "keeping"
            rows.append({
                "target": pledge.target,
                "note": pledge.note,
                "pledged_at": pledge.pledged_at,
                "until": pledge.until,
                "active": pledge.is_active(when),
                "state": state,
                "collection_name": collection.name if collection else "",
                "collection_version": (
                    collection.version if collection else None),
                "works": len(works),
                "held": held,
                "pending": pending,
                "missing": len(missing),
                "missing_work_ids": missing,
                "min_known_copies": min(known) if known else None,
            })
        return rows

    def _accepts(
        self, record: CatalogRecord,
        selected_works: set[str] | None = None,
        pledged_works: set[str] | None = None,
    ) -> bool:
        """May sync pin the work this record describes? An active
        preservation pledge for a collection listing it says yes
        outright — the operator's explicit commitment beats the
        standing policy, the callback, and an earlier ``unpin``.
        Otherwise the callback, the policy, and the declined list
        must all allow it. A record from a curator the policy does
        not name cannot pass a curator filter by asserting the
        right tags. (Blocklist and key-statement refusal happen
        before this is asked, so a pledge never resurrects refused
        material.)"""
        if pledged_works is None:
            pledged_works = self._pledged_works()
        if record.work_id in pledged_works:
            return True
        if record.work_id in self.declined:
            return False
        if not self.accept_work(record):
            return False
        if self.pin_policy is None:
            return True
        if selected_works is None:
            selected_works = self._selected_collection_works()
        in_selected = record.work_id in selected_works
        return self.pin_policy.matches(
            record, in_selected_collection=in_selected
        )

    def unpin(self, work_id: str) -> dict:
        """Stop preserving a work here, and prune its bytes.

        Removes the pin (and any pending partial), drops the
        manifest, and deletes chunks no other held or pending work
        references — shared chunks survive. The catalog record stays:
        the shelf still knows the work exists, it just no longer
        keeps a copy. The work is added to the declined list so the
        next sync does not quietly re-pin it; ``allow_work`` lifts
        that. Returns what was freed.

        Refuses a work an active preservation pledge binds this
        shelf to keep: ending the pledge (``remove_pledge``) is the
        explicit act, so a pledged work cannot be pruned by a stray
        unpin and then silently re-fetched — or worse, not.
        """
        if work_id in self._pledged_works():
            raise ValueError(
                f"{work_id} is covered by an active preservation "
                f"pledge on this shelf; remove the pledge first "
                f"('pledge list' shows it), then unpin")
        was_pinned = work_id in self.pinned
        self.pinned.discard(work_id)
        # The extracted text goes with the bytes: unpinning must not
        # leave a searchable shadow copy behind.
        self.fulltext_index.discard(work_id)
        manifest = self.manifests.pop(work_id, None)
        pending = self.pending.pop(work_id, None)
        self.declined.add(work_id)
        candidate_cids = set()
        for held in (manifest, pending):
            if held is not None:
                candidate_cids.update(held.chunk_ids)
        before = len(self.chunks)
        freed = self._prune_unreferenced(candidate_cids)
        self._save()
        return {
            "work_id": work_id,
            "was_pinned": was_pinned,
            "chunks_removed": before - len(self.chunks),
            "bytes_freed": freed,
        }

    def allow_work(self, work_id: str) -> bool:
        """Lift an earlier ``unpin``: the next sync may pin the work
        again (subject to policy). Returns True if it was declined.
        This fetches nothing by itself."""
        was_declined = work_id in self.declined
        self.declined.discard(work_id)
        if was_declined:
            self._save()
        return was_declined

    # -- curator trust list ------------------------------------------------
    def block_curator(self, curator: str) -> dict:
        """Block a curator key on this shelf and purge what it signed.

        Their records and collections already held are removed (so
        search and the reader stop showing them and this shelf stops
        re-serving them), pending partials no remaining record
        vouches for are dropped with their unreferenced chunks, and
        every later sync or bundle import refuses their material.
        Works already pinned stay pinned — the bytes are
        hash-verified; ``unpin`` prunes them individually. Blocking
        is local to this shelf and blocks a key, not a person: a
        spammer can mint a new key, and other curators' records for
        the same works are untouched.
        """
        key = normalize_curator_key(curator)
        newly = self.trust_list.block(key)
        # Blocked beats followed: blocking ends the follow too.
        self.followed_curators.discard(key)
        purged = self._purge_curator_material(key)
        self._save()
        return {"curator": key, "newly_blocked": newly, **purged}

    def _purge_curator_material(
        self, key: str, *, dated_after: int | None = None
    ) -> dict:
        """Remove held records/collections signed by ``key`` (all of
        them, or only those dated after ``dated_after`` — a rotation
        keeps the old key's earlier material), drop pending partials
        no remaining record vouches for, and prune their unreferenced
        chunks. Pinned works stay pinned. Does not save; callers do."""
        def doomed(created_at: object) -> bool:
            if dated_after is None:
                return True
            return not (
                isinstance(created_at, int)
                and not isinstance(created_at, bool)
                and created_at <= dated_after
            )

        # Answer from the curator indexes, not a catalog scan: a
        # sync may carry 10,000 key statements and a shared
        # blocklist 10,000 keys, and scanning every record and
        # collection per key made one sync quadratic in catalog
        # size (200 unknown-curator blocks over 50,000 records
        # took ~5.2 s) even when the key had signed nothing here.
        # Plain dicts swapped in wholesale have no index; scan
        # those rather than trusting a stale one.
        if isinstance(self.records, _RecordsByWork):
            record_ids = self.records.ids_for_curator(key)
        else:
            record_ids = [
                record_id for record_id, record in self.records.items()
                if record.curator == key]
        purged_records = [
            record_id for record_id in record_ids
            if record_id in self.records
            and doomed(self.records[record_id].created_at)
        ]
        affected_works = {
            self.records[record_id].work_id
            for record_id in purged_records}
        for record_id in purged_records:
            del self.records[record_id]
        if isinstance(self.collections, _CollectionsByCurator):
            collection_ids = self.collections.ids_for_curator(key)
        else:
            collection_ids = [
                collection_id
                for collection_id, collection
                in self.collections.items()
                if collection.curator == key]
        purged_collections = [
            collection_id for collection_id in collection_ids
            if collection_id in self.collections
            and doomed(self.collections[collection_id].created_at)
        ]
        for collection_id in purged_collections:
            del self.collections[collection_id]
        purged_notes = [
            note_id for note_id, note in self.notes.items()
            if note.curator.lower() == key and doomed(note.created_at)
        ]
        for note_id in purged_notes:
            del self.notes[note_id]
        # Only pending works this purge may have unvouched are
        # candidates: dropping every unvouched pending partial on
        # any curator's purge let an unrelated revocation delete
        # another work's resumable state, and cost a pending scan
        # per key. A work another record still vouches for, or a
        # pinned work, keeps its pending partial.
        candidate_cids = set()
        dropped_pending = 0
        if affected_works:
            if isinstance(self.records, _RecordsByWork):
                vouched = {
                    work_id for work_id in affected_works
                    if self.records.for_work(work_id)}
            else:
                vouched = {record.work_id
                           for record in self.records.values()}
            for work_id in affected_works:
                if work_id in self.pending \
                        and work_id not in vouched \
                        and work_id not in self.pinned:
                    candidate_cids.update(
                        self.pending.pop(work_id).chunk_ids)
                    dropped_pending += 1
        freed = self._prune_unreferenced(candidate_cids)
        return {
            "records_purged": len(purged_records),
            "collections_purged": len(purged_collections),
            "notes_purged": len(purged_notes),
            "pending_dropped": dropped_pending,
            "bytes_freed": freed,
        }

    def apply_blocklist(self, blocklist, own_key: str = "") -> dict:
        """Adopt a verified signed blocklist the operator chose.

        Every listed key is blocked and purged exactly as with
        ``block_curator``, except the operator's own key and the
        publisher's own key, which are skipped and counted — a list
        must never make a shelf block itself or its publisher.
        Already-blocked keys are counted, not re-purged. The caller
        is responsible for having previewed the list and for the
        decision to trust its publisher; the signature alone proves
        only who published it."""
        own = own_key.lower() if isinstance(own_key, str) else ""
        report = {"newly_blocked": 0, "already_blocked": 0,
                  "skipped_own": 0, "skipped_publisher": 0,
                  "records_purged": 0, "collections_purged": 0,
                  "notes_purged": 0,
                  "pending_dropped": 0, "bytes_freed": 0}
        for key in blocklist.blocked:
            if own and key == own:
                report["skipped_own"] += 1
                continue
            if key == blocklist.publisher:
                report["skipped_publisher"] += 1
                continue
            if self.trust_list.is_blocked(key):
                report["already_blocked"] += 1
                continue
            self.trust_list.block(key)
            purged = self._purge_curator_material(key)
            report["newly_blocked"] += 1
            for field in ("records_purged", "collections_purged",
                          "notes_purged",
                          "pending_dropped", "bytes_freed"):
                report[field] += purged[field]
        if report["newly_blocked"]:
            self._save()
        return report

    def unblock_curator(self, curator: str) -> bool:
        """Lift a block. Returns True if the key was blocked. Purged
        material is not restored; a later sync can bring it back."""
        lifted = self.trust_list.unblock(curator)
        if lifted:
            self._save()
        return lifted

    # -- curator key statements ------------------------------------------
    def key_statement_for(self, curator: object) -> KeyStatement | None:
        """The revocation/rotation this shelf has learned for a
        curator key, or None if the key has said nothing we know of."""
        if not isinstance(curator, str):
            return None
        return self.key_statements.get(curator.lower())

    def _statement_accepts(self, curator: object, created_at: object) -> bool:
        statement = self.key_statement_for(curator)
        return statement is None or statement.accepts_material(created_at)

    def add_key_statement(
        self, statement: KeyStatement, now: int | None = None,
        save: bool = True,
    ) -> dict:
        """Learn a signed revocation/rotation and apply it at once.

        Refused (``accepted`` False, nothing changes): unverifiable,
        future-dated beyond clock skew, stale against the statement
        already held (a replay cannot un-revoke or roll a rotation
        back), or a fresh key beyond the stored-statement cap when
        this shelf holds nothing from that curator. On acceptance a
        revocation purges everything the key signed here; a rotation
        purges only its later-dated material. Pinned works stay
        pinned either way. Returns what was purged."""
        report = {"accepted": False, "records_purged": 0,
                  "collections_purged": 0, "notes_purged": 0,
                  "pending_dropped": 0,
                  "bytes_freed": 0}
        if not isinstance(statement, KeyStatement):
            return report
        if not statement.validate() or not statement.is_timely(now):
            return report
        held = self.key_statements.get(statement.curator)
        if not supersedes(statement, held):
            # A replay or stale statement is refused either way, so
            # refuse it before paying for signature verification:
            # gossip re-offers the statements a shelf already holds
            # on every sync.
            return report
        if held is None and len(self.key_statements) >= MAX_KNOWN_KEY_STATEMENTS:
            # At the cap, a statement from a curator this shelf holds
            # nothing from is refused either way, so refuse it before
            # signature verification; a statement about a known
            # curator — the revocation that matters — is never
            # refused or delayed by the cap and still verifies below.
            # From the curator indexes when present: at the cap,
            # every further statement asked this, and scanning the
            # whole catalog per statement made a statement flood
            # quadratic exactly when the shelf was fullest.
            if isinstance(self.records, _RecordsByWork):
                known_here = bool(
                    self.records.ids_for_curator(statement.curator))
            else:
                known_here = any(
                    record.curator == statement.curator
                    for record in self.records.values())
            if not known_here:
                if isinstance(self.collections, _CollectionsByCurator):
                    known_here = bool(self.collections.ids_for_curator(
                        statement.curator))
                else:
                    known_here = any(
                        collection.curator == statement.curator
                        for collection in self.collections.values())
            if not known_here:
                return report
        if not statement.verify():
            return report
        self.key_statements[statement.curator] = statement
        if statement.kind == KIND_REVOKE:
            purged = self._purge_curator_material(statement.curator)
        else:
            purged = self._purge_curator_material(
                statement.curator, dated_after=statement.issued_at)
        report.update(purged)
        report["accepted"] = True
        if save:
            self._save()
        return report

    # -- peer discovery ---------------------------------------------------
    def add_peer_announcement(
        self, announcement: PeerAnnouncement, now: int | None = None,
        save: bool = True, _preverified: bool = False,
    ) -> bool:
        """Learn a peer from its signed announcement. Returns True if
        stored. Refused: unverifiable, expired or future-dated, older
        than the announcement already held for that key (replay cannot
        roll a peer back to a stale address), or beyond the known-peer
        cap (announcements are cheap to mint; storage is not). Every
        refusal that does not depend on the signature is made before
        verifying, so a flood of announcements that cannot be stored
        costs no verifications. ``_preverified`` is for callers that
        have just verified this announcement themselves (directory
        import); the other checks still run here."""
        if not isinstance(announcement, PeerAnnouncement):
            return False
        if not announcement.validate() or not announcement.is_fresh(now):
            return False
        held = self.peers.get(announcement.node_key)
        if held is not None and announcement.created_at <= held.created_at:
            # Duplicate or stale replay: refused either way, so
            # refuse before signature verification (see
            # add_key_statement).
            return False
        if held is None and len(self.peers) >= MAX_KNOWN_PEERS:
            # Over the cap: refused either way, unverified.
            return False
        if not _preverified and not announcement.verify():
            return False
        self.peers[announcement.node_key] = announcement
        if save:
            self._save()
        return True

    def add_peer_directory(
        self, directory: PeerDirectory, now: int | None = None
    ) -> int:
        """Learn peers from a directory the operator chose to read.
        Returns how many announcements were stored."""
        learned = sum(
            1 for entry in directory.entries(now)
            if self.add_peer_announcement(
                entry, now=now, save=False, _preverified=True)
        )
        if learned:
            self._save()
        return learned

    def known_peers(self, now: int | None = None) -> list[PeerAnnouncement]:
        """Fresh announcements this node has learned, oldest first.
        Expired ones are pruned, not merely hidden."""
        expired = [key for key, peer in self.peers.items() if not peer.is_fresh(now)]
        for key in expired:
            del self.peers[key]
        if expired:
            self._save()
        return sorted(self.peers.values(), key=lambda peer: peer.created_at)

    # -- holder statements ------------------------------------------------
    def add_holder_statement(
        self, statement: HolderStatement, now: int | None = None,
        save: bool = True,
    ) -> bool:
        """Learn a shelf's signed claim about what it holds. Returns
        True if stored. Refused: unverifiable, expired or
        future-dated, older than the statement already held for that
        key (replay cannot resurrect works the shelf has dropped),
        or beyond the known-statement cap (statements are cheap to
        mint; storage is not). A stored statement is a claim only:
        it feeds ``claimed_holders`` in replication health and never
        raises ``known_copies``."""
        if not isinstance(statement, HolderStatement):
            return False
        if not statement.validate() or not statement.is_fresh(now):
            return False
        held = self.holder_statements.get(statement.node_key)
        if held is not None and statement.created_at <= held.created_at:
            # Duplicate or stale replay: refused before signature
            # verification (see add_key_statement).
            return False
        if held is None and len(self.holder_statements) >= MAX_KNOWN_HOLDER_STATEMENTS:
            # Expired statements must not hold their slots forever;
            # if the cap is still full after pruning, the statement
            # is refused either way, so refuse it unverified.
            self.known_holder_statements(now=now)
            if len(self.holder_statements) >= MAX_KNOWN_HOLDER_STATEMENTS:
                return False
        if not statement.verify():
            return False
        self.holder_statements[statement.node_key] = statement
        if save:
            self._save()
        return True

    def known_holder_statements(
        self, now: int | None = None
    ) -> list[HolderStatement]:
        """Fresh holder statements this node has learned, oldest
        first. Expired ones are pruned, not merely hidden."""
        expired = [
            key for key, statement in self.holder_statements.items()
            if not statement.is_fresh(now)
        ]
        for key in expired:
            del self.holder_statements[key]
        if expired:
            self._save()
        return sorted(
            self.holder_statements.values(),
            key=lambda statement: statement.created_at,
        )

    def publish_holder_statement(
        self, identity: Identity, lifetime: int | None = None,
        now: int | None = None,
    ) -> HolderStatement:
        """Sign and store this shelf's own holder statement, listing
        the works it currently holds complete, so sync partners can
        relay the claim to shelves this one never meets.

        Explicit operator action only: nothing calls this on serve,
        announce, or sync, because the statement publishes what this
        shelf holds to everyone gossip reaches. Sign with the node
        key, never the curator key, so the claim does not link the
        curator identity to this shelf. At most
        ``MAX_WORKS_PER_STATEMENT`` works are listed (sorted order);
        a larger shelf's statement is a partial claim, and health
        elsewhere understates it rather than overstating."""
        from .holders import DEFAULT_STATEMENT_LIFETIME

        statement = HolderStatement(
            work_ids=sorted(
                work_id for work_id in self.manifests
                if self.has_work(work_id)
            ),
        )
        if now is not None:
            statement.created_at = now
        statement.sign_with(
            identity,
            lifetime=DEFAULT_STATEMENT_LIFETIME if lifetime is None else lifetime,
        )
        # Replace any older statement of ours even at the cap: the
        # operator publishing is not gossip ingest.
        self.holder_statements[statement.node_key] = statement
        self._save()
        return statement

    def sync_from_known_peers(
        self, allow_private: bool = False, timeout: float = 10.0,
        proxy: str | ProxyConfig | None = None,
        tls_ca: str | Path | None = None,
        force: bool = False,
        fetch_accept=None, budgets=None,
    ) -> dict:
        """Sync from every known peer, one address each. This is the
        explicit operator action discovery feeds: learning an
        announcement never dials it on its own. Non-public literal
        addresses (loopback/private/reserved, ``.local`` names) are
        skipped unless ``allow_private`` — a hostile announcement must
        not turn this node into a probe of its own local network; LAN
        volunteers opt in knowingly. A dead or hostile peer is counted
        and skipped, never aborts the rest. With ``proxy`` every
        dial goes through that SOCKS5 proxy or not at all (see
        socks.py); the private-address skip still applies, because a
        hostile announcement must not probe the proxy's network
        either.

        Local reputation (reputation.py) orders the round: each
        peer's best-known eligible address is dialed, better peers
        first, and an address that has failed repeatedly is skipped
        for a bounded backoff (counted in ``peers_skipped_backoff``)
        instead of costing a full timeout every round. ``force``
        ignores backoff. Ordering is all reputation buys: every
        byte is verified exactly as for an unknown peer."""
        if proxy is not None:
            proxy = parse_proxy(proxy)  # refuse a bad proxy before any dial
        if tls_ca is not None:
            client_context(tls_ca)  # refuse a bad CA file before any dial
        report = {"peers_tried": 0, "peers_synced": 0, "peers_failed": 0,
                  "peers_skipped_private": 0, "peers_skipped_backoff": 0,
                  "records": 0, "works": 0,
                  "deferred_new_curator_items": 0,
                  "deferred_curator_items": 0,
                  "fetched_bytes": 0, "deferred_fetch_works": 0,
                  "deferred_fetch_bytes": 0}
        now = int(time.time())
        candidates = []
        for peer in self.known_peers():
            eligible = [a for a in peer.addresses
                        if allow_private or is_public_address(a)]
            if not eligible:
                report["peers_skipped_private"] += 1
                continue
            # Best-known address first, but an address in backoff
            # loses to any address that is not: a peer that moved
            # house should be reached at its new address, not
            # skipped for its old one's failures.
            address = min(
                eligible,
                key=lambda a: (self.reputation.in_backoff(a, now),
                               -self.reputation.score(a)),
            )
            candidates.append((address, peer))
        # Stable sort: equal scores keep announcement order, so an
        # unknown peer is neither favoured nor punished.
        candidates.sort(key=lambda item: -self.reputation.score(item[0]))
        for address, _peer in candidates:
            if not force and self.reputation.in_backoff(
                    address, int(time.time())):
                report["peers_skipped_backoff"] += 1
                continue
            report["peers_tried"] += 1
            try:
                result = self.sync_from_url(
                    address, timeout=timeout, proxy=proxy, tls_ca=tls_ca,
                    fetch_accept=fetch_accept, budgets=budgets)
            except Exception:
                report["peers_failed"] += 1
                continue
            report["peers_synced"] += 1
            report["records"] += result["records"]
            report["works"] += result["works"]
            # Item deferrals sum across peers; the distinct-key
            # counts do not (one curator deferred by two peers is
            # still one curator), so only items aggregate here.
            report["deferred_new_curator_items"] += result.get(
                "deferred_new_curator_items", 0)
            report["deferred_curator_items"] += result.get(
                "deferred_curator_items", 0)
            # Fetch deferrals and bytes sum the same way; each
            # peer round was budgeted separately.
            report["fetched_bytes"] += result.get("fetched_bytes", 0)
            report["deferred_fetch_works"] += result.get(
                "deferred_fetch_works", 0)
            report["deferred_fetch_bytes"] += result.get(
                "deferred_fetch_bytes", 0)
        return report

    # -- reading ---------------------------------------------------------
    def has_work(self, work_id: str) -> bool:
        manifest = self.manifests.get(work_id)
        return bool(manifest) and all(cid in self.chunks for cid in manifest.chunk_ids)

    def get_work(self, work_id: str) -> bytes:
        """Retrieve and verify a work. Raises IntegrityError if chunks
        are missing or any hash fails; KeyError if unknown here."""
        manifest = self.manifests.get(work_id)
        if manifest is None:
            raise KeyError(f"unknown work {work_id}")
        return assemble_work(manifest, self.chunks)

    def records_for(self, work_id: str) -> list[CatalogRecord]:
        """This work's records in catalog order, from the index the
        catalog dict maintains -- one reader page asks several
        times, and each answer used to scan every record the shelf
        had replicated. A plain dict swapped in wholesale has no
        index, so it is scanned, never trusted stale."""
        if isinstance(self.records, _RecordsByWork):
            return self.records.for_work(work_id)
        return [r for r in self.records.values() if r.work_id == work_id]

    def records_for_curator(self, curator: str) -> list[CatalogRecord]:
        """This curator's records in catalog order, from the index
        the catalog dict maintains -- the reader curator page used
        to scan every record the shelf had replicated to list one
        curator's works. A plain dict swapped in wholesale has no
        index, so it is scanned, never trusted stale."""
        if isinstance(self.records, _RecordsByWork):
            return self.records.for_curator(curator)
        return [r for r in self.records.values()
                if getattr(r, "curator", "") == curator]

    def records_by_work(self) -> dict[str, list[CatalogRecord]]:
        """Every record grouped by work, in catalog order.

        One pass over the catalog. Callers that need the records of
        many works (the health report, full-text search, packaging a
        collection) must group once through here: asking
        ``records_for`` per work rescans the whole catalog each time,
        so a shelf near the per-sync record cap paid quadratic time
        for a report that is linear in the works it lists."""
        grouped: dict[str, list[CatalogRecord]] = {}
        for record in self.records.values():
            grouped.setdefault(record.work_id, []).append(record)
        return grouped

    def editions_of(self, work_id: str) -> list[CatalogRecord]:
        """Records linked to this work as another edition, either way."""
        if isinstance(self.records, _RecordsByWork):
            return self.records.editions(work_id)
        by_work = self.records_by_work()
        linked = []
        for record in self.records.values():
            if record.edition_of == work_id:
                linked.append(record)
            elif record.work_id == work_id and record.edition_of:
                linked.extend(by_work.get(record.edition_of, []))
        return linked

    def search(
        self, query: str, limit: int = 50,
        filters: SearchFilters | None = None,
    ) -> list[CatalogRecord]:
        """Search the local catalog, optionally narrowed by facet
        filters. ``held_only`` is answered from this shelf's own
        chunks: the caller asks, the node supplies which works it
        holds, so a filter can never claim a work is held here."""
        if filters is not None and filters.held_only:
            filters = _replace(filters, held_work_ids=frozenset(
                work_id for work_id in self.manifests
                if self.has_work(work_id)))
        return search_records(list(self.records.values()), query,
                              limit=limit, filters=filters)

    def search_full_text(self, query: str, limit: int = 50) -> FullTextReport:
        """Search inside held TXT/MD/EPUB/PDF works (never catalog-only
        ones — nothing is fetched to search). Bounded scan; extracted
        segments are cached in the local full-text index, but the held
        bytes are re-verified before a cached entry is trusted, so a
        tampered chunk is skipped exactly as without the cache."""
        report = FullTextReport()
        held = []
        by_work = self.records_by_work()
        for work_id, manifest in self.manifests.items():
            records = by_work.get(work_id, [])
            fmt = next((f for f in READABLE_FORMATS
                        if any(r.format == f for r in records)), "")
            if records and fmt and self.has_work(work_id):
                held.append((records[0].title.lower(), work_id, manifest,
                             records[0], fmt))
        held.sort()
        self.fulltext_index.retain(
            {wid for wid in self.manifests if self.has_work(wid)})
        total_chars = 0
        for _, work_id, manifest, record, fmt in held:
            if report.scanned >= MAX_WORKS_SCANNED or \
                    total_chars >= MAX_TOTAL_TEXT_CHARS:
                report.truncated = True
                break
            if manifest.size > MAX_WORK_BYTES:
                report.skipped += 1
                continue
            try:
                data = self.get_work(work_id)  # verifies every hash
            except (IntegrityError, KeyError):
                self.fulltext_index.discard(work_id)
                report.skipped += 1
                continue
            segments = self.fulltext_index.get(work_id, fmt)
            if segments is None:
                try:
                    segments = extract_segments(fmt, data)
                except ValueError:
                    report.skipped += 1
                    continue
                self.fulltext_index.put(work_id, fmt, segments)
            report.scanned += 1
            # The character budget binds inside one work too: a
            # single TXT may carry far more text than the whole
            # scan budget, and checking the budget only between
            # works let that one work be searched entire (and,
            # past the index cap, re-extracted and re-searched on
            # every query). Search what the budget allows and say
            # the scan stopped early.
            segments, cut = truncate_segments(
                segments, MAX_TOTAL_TEXT_CHARS - total_chars)
            if cut:
                report.truncated = True
            total_chars += sum(len(text) for _, text in segments)
            matched = match_segments(segments, query)
            if matched:
                snippet, location, occurrences = matched
                report.hits.append(FullTextHit(
                    record=record, snippet=snippet, location=location,
                    occurrences=occurrences))
        report.hits.sort(key=lambda h: (-h.occurrences, h.record.title.lower()))
        report.total_hits = len(report.hits)
        report.hits = report.hits[:limit]
        self.fulltext_index.save_if_dirty()
        return report

    def stats(self) -> dict:
        return {
            "name": self.name,
            "records": len(self.records),
            "collections": len(self.collections),
            "notes": len(self.notes),
            "works_pinned": len(self.pinned),
            "works_held": sum(1 for wid in self.manifests if self.has_work(wid)),
            "works_pending": len(self.pending),
            "chunks": len(self.chunks),
            "chunk_bytes": sum(len(c) for c in self.chunks.values()),
            "known_peers": len(self.known_peers()),
            "works_declined": len(self.declined),
            "pledges": len(self.pledges),
            "pledges_active": len(self._active_pledge_targets()),
            "blocked_curators": len(self.trust_list.blocked),
            "revoked_curators": sum(
                1 for s in self.key_statements.values()
                if s.kind == KIND_REVOKE),
            "rotated_curators": sum(
                1 for s in self.key_statements.values()
                if s.kind != KIND_REVOKE),
            "fulltext_indexed_works": len(self.fulltext_index),
            "holding_observations": sum(
                len(holders) for holders in self.holdings.values()),
            "holder_statements": len(self.known_holder_statements()),
            "peers_with_reputation": len(self.reputation),
            "pin_policy": (
                self.pin_policy.describe() if self.pin_policy
                else "pin everything offered (no policy set)"
            ),
        }

    # -- replication health ----------------------------------------------
    def _record_holdings(self, sightings: dict, *, served: bool,
                         now: int | None = None) -> None:
        """Store sync sightings, but only for works this shelf knows
        from a verified catalog record (or holds / has pending): a
        peer offering manifests for invented work IDs must not fill
        holdings.json with sightings of works that do not exist."""
        known = {record.work_id for record in self.records.values()}
        known |= set(self.manifests) | set(self.pending)
        when = int(time.time()) if now is None else now
        for work_id, labels in sightings.items():
            if work_id not in known:
                continue
            for label in labels:
                record_observation(
                    self.holdings, work_id, label, served=served, now=when)

    def replication_health(self, min_copies: int = 3,
                           now: int | None = None) -> list[dict]:
        """Per-work replication report, fewest known sources first.

        ``known_copies`` counts this shelf (when it holds the work)
        plus distinct sources seen *serving* verified chunks within
        the freshness window. Claims — a manifest offered in a
        catalog, or a signed holder statement relayed from a shelf
        this one never met — are reported as ``claimed_holders``
        but never counted: claiming proves nothing about holding
        chunks. ``status`` is
        ``orphan`` (no known copy anywhere, including here),
        ``at-risk`` (below ``min_copies``), or ``ok``. The count is
        of sources this shelf has seen, not proven independent
        nodes — see health.py.
        """
        if min_copies < 1:
            raise ValueError("min_copies must be at least 1")
        when = int(time.time()) if now is None else now
        if prune_holdings(self.holdings, when):
            self._save()
        work_ids = {record.work_id for record in self.records.values()}
        work_ids |= set(self.manifests) | set(self.pending)
        work_ids |= set(self.holdings)
        pledged = self._pledged_works(now=when)
        # Holder-statement claims are derived from the statements
        # themselves, not copied into holdings: expiry, a newer
        # statement dropping a work, and a statement learned before
        # the work's record arrived all take effect without any
        # sighting bookkeeping going stale.
        statement_claims: dict[str, set[str]] = {}
        for statement in self.known_holder_statements(now=when):
            for work_id in statement.work_ids:
                statement_claims.setdefault(work_id, set()).add(statement.label)
        by_work = self.records_by_work()
        report = []
        for work_id in work_ids:
            holders = self.holdings.get(work_id, {})
            served = sorted(
                label for label, entry in holders.items()
                if entry.get("served_at") is not None)
            claimed = sorted(
                {label for label, entry in holders.items()
                 if entry.get("claimed_at") is not None
                 and entry.get("served_at") is None}
                | statement_claims.get(work_id, set()))
            held_here = self.has_work(work_id)
            known = len(served) + (1 if held_here else 0)
            records = by_work.get(work_id, [])
            report.append({
                "work_id": work_id,
                "title": records[0].title if records else "",
                "held_here": held_here,
                "pinned_here": work_id in self.pinned,
                "declined_here": work_id in self.declined,
                "pledged_here": work_id in pledged,
                "pending_here": work_id in self.pending,
                "served_holders": served,
                "claimed_holders": claimed,
                "known_copies": known,
                "status": (
                    "orphan" if known == 0
                    else "at-risk" if known < min_copies else "ok"),
                "last_served_at": max(
                    (entry["served_at"] for entry in holders.values()
                     if entry.get("served_at") is not None),
                    default=None),
            })
        report.sort(key=lambda row: (row["known_copies"],
                                     row["title"].lower(), row["work_id"]))
        return report

    # -- sync (gossip) ---------------------------------------------------
    def _holds_verified(self, work_id: str) -> bool:
        """True if this node already holds the work and it verifies."""
        if not self.has_work(work_id):
            return False
        try:
            self.get_work(work_id)
        except IntegrityError:
            return False
        return True

    # -- pending (incomplete) works --------------------------------------
    def _pending_bytes(self, extra_manifest=None, extra_chunks=None) -> int:
        """Bytes held only for pending works (not for held works),
        optionally counting a manifest/chunks about to be stored."""
        held_cids = {
            cid for manifest in self.manifests.values()
            for cid in manifest.chunk_ids
        }
        pending_cids = {
            cid for manifest in self.pending.values()
            for cid in manifest.chunk_ids
        }
        if extra_manifest is not None:
            pending_cids.update(extra_manifest.chunk_ids)
        extra_chunks = extra_chunks or {}
        total = 0
        for cid in pending_cids - held_cids:
            if cid in self.chunks:
                total += len(self.chunks[cid])
            elif cid in extra_chunks:
                total += len(extra_chunks[cid])
        return total

    def _prune_unreferenced(self, cids) -> int:
        """Drop stored chunks no held or pending manifest references.
        Returns bytes freed. Used when a pending manifest proves to
        be poisoning: its garbage must not stay on the shelf.

        Answered from the manifest dicts' chunk reference counts, so
        freeing one work costs that work's chunks, not a rescan of
        every chunk ID on the shelf; a plain dict swapped in
        wholesale for either is scanned, never trusted stale."""
        manifests, pending = self.manifests, self.pending
        if isinstance(manifests, _ChunkCountedManifests) and isinstance(
                pending, _ChunkCountedManifests):
            freed = 0
            for cid in cids:
                if (not manifests.chunk_references(cid)
                        and not pending.chunk_references(cid)
                        and cid in self.chunks):
                    freed += len(self.chunks.pop(cid))
            return freed
        referenced = {
            cid
            for manifest in list(manifests.values()) + list(pending.values())
            for cid in manifest.chunk_ids
        }
        freed = 0
        for cid in cids:
            if cid not in referenced and cid in self.chunks:
                freed += len(self.chunks.pop(cid))
        return freed

    def _known_curators(self) -> set[str]:
        """Curator keys this shelf already has a relationship with,
        for the fresh-key flood budget: material held from them,
        named in the pinning policy, followed or pledged by follow
        ID (``cl1ser-...@<key>``), or named as successor by a known
        curator's key statement (rotation must not make the
        successor a stranger). Snapshot at sync start: a key first
        admitted during a sync stays "new" for that whole sync, or
        its first record would make the rest of its flood free."""
        if isinstance(self.records, _RecordsByWork):
            known = self.records.curators()
        else:
            known = {record.curator for record in self.records.values()}
        if isinstance(self.collections, _CollectionsByCurator):
            known.update(self.collections.curators())
        else:
            known.update(c.curator for c in self.collections.values())
        known.update(n.curator for n in self.notes.values())
        # Followed curators are known by the reader's own choice:
        # their material is not fresh-key budgeted, so following
        # preferentially replicates their notes/collections/records
        # within the same per-curator and byte budgets as everyone.
        known.update(self.followed_curators)
        if self.pin_policy is not None:
            known.update(self.pin_policy.curators)
            targets = list(self.pin_policy.collections)
        else:
            targets = []
        targets.extend(self.pledges)
        for target in targets:
            _series, sep, key = target.partition("@")
            if sep and is_hex(key, 64):
                known.add(key.lower())
        for statement in self.key_statements.values():
            if statement.curator in known and statement.successor:
                known.add(statement.successor.lower())
        return {key.lower() for key in known}

    def _fetch_order(self, wanted: dict, pledged_works) -> list:
        """Work IDs in the order this sync should fetch them.

        Rarest-first across works: catalog order is the offering
        peer's choice, so a peer (honest or hostile) listing common
        works first could fill this shelf's disk budget — or outlast
        a dying connection — before the one work nobody else holds
        is reached. Order: pledged works first (the operator's own
        commitment), then fewest sources this shelf has itself seen
        serving verified chunks, a verified-rare work before an
        unknown one (unknown is not rare: the offering peer is at
        least one claimed copy, so unknown counts as one), a pending
        partial before a fresh start at equal rarity (completing it
        makes a new copy sooner), and work ID last so the order is
        deterministic and no peer controls it. Sightings are a
        scheduling hint only — verification, pinning policy, and
        budgets are unchanged, and a stale sighting can at worst
        fetch a common work early."""
        prune_holdings(self.holdings, int(time.time()))

        def key(work_id):
            served = sum(
                1 for entry in self.holdings.get(work_id, {}).values()
                if entry.get("served_at") is not None)
            return (
                0 if work_id in pledged_works else 1,
                max(1, served),
                0 if served else 1,
                0 if work_id in self.pending else 1,
                work_id,
            )

        return sorted(wanted, key=key)

    def _ingest(self, records, collections, manifests, chunk_source,
                source_labels=None, claimed_holders=None,
                served_holders=None, key_statements=(),
                chunk_availability=None, notes=(),
                fetch_accept=None, budgets=None) -> dict:
        """Shared ingest path for in-process and HTTP sync.

        ``chunk_source`` is one callable ``(chunk_id) -> bytes | None``
        or a list of them, tried in order per chunk: a work can be
        assembled from several peers at once, and one peer withholding
        or corrupting a chunk does not block chunks another peer has.
        ``manifests`` maps work ID to a manifest or a list of candidate
        manifests (peers may disagree; each candidate must match a
        signed record, and only assembly proves it).

        Records and collections must be structurally valid and signed.
        A work is pinned only after the assembled bytes hash to the
        work ID: manifest poisoning can neither replace a manifest
        already held nor get garbage pinned, and chunks fetched for a
        manifest that proves false are discarded. A work no peer could
        complete is kept *pending*: its hash-verified chunks and
        manifest are stored (bounded by the pending caps and the disk
        budget) so a later sync fetches only the missing chunks —
        resumable across peers and restarts, never served as held.

        ``fetch_accept`` replaces the standing pinning decision for
        this round only: a callable record -> bool saying which
        works' chunks may be fetched (the catalog still replicates
        under the usual budgets, and blocked/revoked material is
        still refused before it is asked). The automatic network
        sync uses it to fetch only followed curators / policy
        matches, and an on-demand download to fetch exactly one
        work, instead of pinning everything offered. A preservation
        pledge still binds either way. ``budgets`` optionally
        overrides the per-sync budgets for this round (keys:
        ``max_new_curators``, ``max_new_curator_items``,
        ``max_items_per_curator``, ``max_fetch_bytes``); the
        automatic sync runs tighter budgets than an operator's
        explicit round.
        """
        sources = [chunk_source] if callable(chunk_source) else list(chunk_source)
        labels = list(source_labels) if source_labels else [None] * len(sources)
        # Per-source stated chunk availability (see
        # _parse_availability), aligned with sources; missing or
        # short means unknown. A scheduling hint only: ordering
        # changes, verification and fallbacks do not.
        availability = list(chunk_availability or [])
        availability += [None] * (len(sources) - len(availability))
        # Sources seen serving verified chunks, per work. Committed
        # only when the manifest was not proven poisoning: chunks
        # fetched for a false manifest prove nothing about the work.
        served_sightings: dict[str, set] = {}
        report = {"records": 0, "collections": 0, "notes": 0,
                  "works": 0,
                  "chunks": 0, "pending": 0, "rejected": 0, "skipped": 0,
                  "key_statements": 0, "new_curators": 0,
                  "deferred_new_curator_items": 0,
                  "deferred_new_curators": 0,
                  "deferred_curator_items": 0,
                  "deferred_curators": 0,
                  "fetched_bytes": 0, "deferred_fetch_works": 0,
                  "deferred_fetch_bytes": 0}
        # Key statements first: a sync carrying both a revocation and
        # the revoked key's records must refuse the records, not
        # ingest them and purge a moment later (the purge would also
        # drop pending state the same sync just fetched for).
        for statement in list(key_statements)[:MAX_KEY_STATEMENTS_PER_SYNC]:
            if self.add_key_statement(statement, save=False)["accepted"]:
                report["key_statements"] += 1
        # Sync budgets (see the DEFAULT_MAX_NEW_CURATOR_* and
        # DEFAULT_MAX_ITEMS_PER_CURATOR_PER_SYNC constants): the
        # fresh-key flood budget caps never-seen curators in
        # aggregate, and the per-curator budget caps every single
        # curator key — known or not — so one key cannot add a
        # whole catalog in one round. The known set is snapshotted
        # after key statements land — a revocation purging a
        # curator's material must not leave them "known", and a
        # rotation's successor named in this same sync is not a
        # stranger. ``admit`` is asked only about material that
        # verified and is not already held, so forged, blocked, or
        # duplicate items consume no budget; a refusal defers the
        # item (counted, not stored, never wanted for fetching)
        # rather than rejecting it — a later sync can still bring
        # the next slice. Both budgets are checked before either is
        # consumed, so an item one budget defers never spends the
        # other; and it is counted once, under the fresh-key fields
        # when that budget defers it (its long-standing meaning),
        # else under the per-curator fields — the two item counts
        # sum to the total deferred, never double-counting.
        known_curators = self._known_curators()
        budgets = budgets or {}
        max_new_curators = budgets.get(
            "max_new_curators", self.max_new_curators_per_sync)
        max_new_curator_items = budgets.get(
            "max_new_curator_items",
            self.max_new_curator_items_per_sync)
        max_items_per_curator = budgets.get(
            "max_items_per_curator",
            self.max_items_per_curator_per_sync)
        max_fetch_bytes = budgets.get(
            "max_fetch_bytes", self.max_fetch_bytes_per_sync)
        admitted_new: set[str] = set()
        deferred_keys: set[str] = set()
        deferred_curator_keys: set[str] = set()
        curator_items: dict[str, int] = {}
        new_items = 0

        def admit(curator: str) -> bool:
            nonlocal new_items
            key = curator.lower()
            fresh = key not in known_curators
            if fresh and (
                (
                    max_new_curator_items is not None
                    and new_items >= max_new_curator_items
                ) or (
                    key not in admitted_new
                    and max_new_curators is not None
                    and len(admitted_new)
                    >= max_new_curators
                )
            ):
                report["deferred_new_curator_items"] += 1
                deferred_keys.add(key)
                return False
            if (
                max_items_per_curator is not None
                and curator_items.get(key, 0)
                >= max_items_per_curator
            ):
                report["deferred_curator_items"] += 1
                deferred_curator_keys.add(key)
                return False
            if fresh:
                if key not in admitted_new:
                    admitted_new.add(key)
                    report["new_curators"] += 1
                new_items += 1
            curator_items[key] = curator_items.get(key, 0) + 1
            return True

        for collection in list(collections)[:MAX_COLLECTIONS_PER_SYNC]:
            if collection.collection_id in self.collections:
                continue  # duplicate: no budget, nothing changes
            if self.trust_list.is_blocked(collection.curator) \
                    or not self._statement_accepts(
                        collection.curator, collection.created_at) \
                    or not collection.verify():
                # Blocked and dead-key collections are refused
                # before verification, as in bundle import: a flood
                # signed with a revoked key costs no verifications.
                report["rejected"] += 1
                continue
            if not admit(collection.curator):
                continue
            if self.add_collection(collection, save=False,
                                   _preverified=True):
                report["collections"] += 1
        wanted: dict[str, list[CatalogRecord]] = {}
        # Collections from this sync are in; resolve the policy's
        # collection filter once, not once per record.
        selected_works = self._selected_collection_works()
        pledged_works = self._pledged_works()
        for record in list(records)[:MAX_RECORDS_PER_SYNC]:
            if self.trust_list.is_blocked(record.curator):
                # Refused before verification and never wanted: a
                # blocked curator must not drive fetching or pinning
                # either. Another curator's record for the same work
                # still can.
                report["rejected"] += 1
                continue
            # An exact duplicate of a held record was verified when
            # first accepted; verifying it again on every sync (and
            # again inside add_record) made a re-sync of a large
            # catalog cost two verifications per record already
            # here. It still counts as wanted below, so a pending
            # work can complete from this sync's chunks.
            if not self._statement_accepts(record.curator, record.created_at):
                # Revoked key, or rotated away before this record's
                # date: refused before verification (as in bundle
                # import), and never wanted for fetching.
                report["rejected"] += 1
                continue
            exact_duplicate = record.validate() and \
                self.records.get(record.record_id) == record
            if not exact_duplicate and not record.verify():
                report["rejected"] += 1
                continue
            if record.record_id not in self.records \
                    and not admit(record.curator):
                # Deferred by a sync budget: not stored and
                # never wanted, so a deferred record cannot drive
                # fetching or pinning either. Another curator's
                # admitted record for the same work still can.
                continue
            if self.add_record(record, save=False, _preverified=True):
                report["records"] += 1
            if record.work_id in pledged_works or (
                fetch_accept(record) if fetch_accept is not None
                else self._accepts(
                    record, selected_works, pledged_works)
            ):
                wanted.setdefault(record.work_id, []).append(record)
        # Signed notes replicate under the same budgets as records
        # and collections: a fresh key's comment flood is deferred
        # exactly like its catalog flood, and notes about works
        # this shelf does not know are refused (add_note) rather
        # than stored as unbounded spam surface.
        for note in list(notes)[:MAX_NOTES_PER_SYNC]:
            if not isinstance(note, SignedNote):
                report["rejected"] += 1
                continue
            if note.note_id in self.notes:
                continue  # duplicate: no budget, nothing changes
            if self.trust_list.is_blocked(note.curator) \
                    or not self._statement_accepts(
                        note.curator, note.created_at) \
                    or not note.verify():
                report["rejected"] += 1
                continue
            if not admit(note.curator):
                continue
            if self.add_note(note, save=False, _preverified=True):
                report["notes"] += 1
            else:
                report["rejected"] += 1
        report["deferred_new_curators"] = len(deferred_keys)
        report["deferred_curators"] = len(deferred_curator_keys)
        stored_bytes = sum(len(c) for c in self.chunks.values())
        # Reference counts for the pending cap and pruning, built
        # once here and followed through every change below: asking
        # either question from scratch per work rescanned every
        # chunk ID on the shelf (see _ChunkReferences).
        references = _ChunkReferences(
            self.manifests, self.pending, self.chunks)
        # Chunk first-choice spreading continues across works in one
        # sync, so many small works do not each restart on the best
        # peer, and speed measured on one work informs the next
        # (see _FirstChoiceScheduler).
        first_choice = _FirstChoiceScheduler()
        poisoned_works: set[str] = set()
        for work_id in self._fetch_order(wanted, pledged_works):
            candidates = wanted[work_id]
            if self._holds_verified(work_id):
                stale_pending = self.pending.pop(work_id, None)
                if stale_pending is not None:
                    references.remove_pending(stale_pending, self.chunks)
                if work_id not in self.pinned:
                    self.pinned.add(work_id)
                    report["works"] += 1
                continue
            offered = manifests.get(work_id)
            offered = [] if offered is None else (
                offered if isinstance(offered, list) else [offered]
            )
            # The pending manifest from an earlier partial fetch is a
            # candidate too: a peer with chunks but no manifest can
            # still complete the work.
            pool = list(offered[:MAX_MANIFESTS_PER_WORK])
            if work_id in self.pending and self.pending[work_id] not in pool:
                pool.append(self.pending[work_id])
            if not pool:
                continue
            usable = [
                manifest for manifest in pool
                if isinstance(manifest, Manifest) and manifest.validate()
                and manifest.work_id == work_id
                and any(
                    manifest.merkle_root == r.merkle_root
                    and manifest.chunk_count == r.chunk_count
                    and manifest.size == r.size
                    for r in candidates
                )
            ]
            if not usable:
                report["rejected"] += 1
                continue
            fetched: dict[str, bytes] = {}
            best_partial = None  # (held_count, manifest, staged)
            completed = None  # (manifest, staged)
            # Fetch-byte budget: the smallest still-missing byte
            # count among candidates this round cannot afford, or
            # None. Counted once per work below, and only when no
            # candidate completed or left a partial -- a work that
            # made progress was not deferred.
            deferred_fetch_bytes = None
            for manifest in usable:
                if max_fetch_bytes is not None:
                    # What this candidate would still make the sync
                    # download: distinct chunks neither held nor
                    # already fetched for an earlier candidate, at
                    # their expected lengths. Checking before any
                    # chunk is asked keeps fetched_bytes within the
                    # budget even across candidate retries.
                    seen_cids: set[str] = set()
                    missing_bytes = 0
                    for index, cid in enumerate(manifest.chunk_ids):
                        if cid in seen_cids:
                            continue
                        seen_cids.add(cid)
                        if cid not in self.chunks and cid not in fetched:
                            missing_bytes += \
                                manifest.expected_chunk_length(index)
                    if report["fetched_bytes"] + missing_bytes > \
                            max_fetch_bytes:
                        if deferred_fetch_bytes is None or \
                                missing_bytes < deferred_fetch_bytes:
                            deferred_fetch_bytes = missing_bytes
                        continue
                staged: dict[str, bytes] = {}
                missing = 0
                # Distinct chunks this shelf still needs, rarest
                # first by stated availability (manifest order
                # breaks ties, so no peer controls the order): if
                # the round is cut short, the chunk only one shelf
                # claims is already safe. A chunk ID repeated in
                # the manifest is fetched once; chunks already held
                # or fetched for an earlier candidate manifest are
                # never re-asked.
                needed: list[tuple[int, str]] = []
                seen: set[str] = set()
                for index, cid in enumerate(manifest.chunk_ids):
                    if cid in seen or cid in self.chunks:
                        continue
                    seen.add(cid)
                    if cid in fetched:
                        staged[cid], label = fetched[cid]
                        if label:
                            served_sightings.setdefault(work_id, set()).add(label)
                        continue
                    needed.append((index, cid))
                needed.sort(key=lambda item: (
                    _chunk_rarity(item[1], availability), item[0]))
                todo = list(needed)

                def fetch_one(task, manifest=manifest):
                    """One chunk, first choice spread across the
                    sources that claim it (or, when none claim it,
                    those whose status is unknown), fallbacks after
                    that in reputation order, sources stating they
                    lack it last — a statement can lie, so they are
                    still asked when nobody else serves it. Runs in
                    a worker thread: it touches no node state — the
                    caller folds the result (staged bytes,
                    corrupt-offer count, serving label) in on the
                    main thread."""
                    index, cid = task
                    rejected = 0
                    claiming, unknown, lacking = [], [], []
                    for i, entry in enumerate(availability):
                        if entry is None:
                            unknown.append(i)
                        elif cid in entry[0]:
                            claiming.append(i)
                        elif entry[1] is not None and cid not in entry[1]:
                            unknown.append(i)
                        else:
                            lacking.append(i)
                    pool = claiming or unknown or lacking
                    first = first_choice.choose(pool)
                    order = [first] + [
                        i for i in claiming + unknown + lacking
                        if i != first
                    ]
                    for i in order:
                        source, label = sources[i], labels[i]
                        started = time.monotonic()
                        try:
                            offered_chunk = source(cid)
                        except Exception:
                            offered_chunk = None
                        elapsed = time.monotonic() - started
                        if i == first:
                            first_choice.done(first)
                        if offered_chunk is None:
                            continue
                        if (
                            not isinstance(offered_chunk, (bytes, bytearray))
                            or len(offered_chunk) != manifest.expected_chunk_length(index)
                            or chunk_id_for(bytes(offered_chunk)) != cid
                        ):
                            # Corrupt offer: count it, try the next peer.
                            rejected += 1
                            continue
                        # Only a verified chunk earns speed credit:
                        # a fast corrupt offer must not look fast.
                        first_choice.record(
                            i, elapsed, len(offered_chunk))
                        return cid, bytes(offered_chunk), label, rejected
                    return cid, None, None, rejected

                def fold(result):
                    nonlocal missing
                    cid, data, label, rejected = result
                    report["rejected"] += rejected
                    if data is None:
                        missing += 1
                        return
                    staged[cid] = data
                    fetched[cid] = (data, label)
                    # Bandwidth spent counts even if this manifest
                    # later proves to be poisoning and the chunk is
                    # discarded; reuse across candidates does not
                    # recount (fold runs once per fetched chunk).
                    report["fetched_bytes"] += len(data)
                    if label:
                        served_sightings.setdefault(work_id, set()).add(label)

                if len(todo) <= 1:
                    for task in todo:
                        fold(fetch_one(task))
                else:
                    # Windowed submission: at most
                    # MAX_PARALLEL_CHUNK_FETCHES requests in flight,
                    # the next chunk asked as one finishes, so a
                    # huge manifest never queues unbounded work (or
                    # unbounded unverified bytes) ahead of itself.
                    with ThreadPoolExecutor(
                        max_workers=MAX_PARALLEL_CHUNK_FETCHES,
                        thread_name_prefix="cypherlibrary-fetch",
                    ) as pool:
                        pending_futures = {}
                        tasks = iter(todo)
                        for task in tasks:
                            pending_futures[pool.submit(fetch_one, task)] = task
                            if len(pending_futures) >= MAX_PARALLEL_CHUNK_FETCHES:
                                break
                        while pending_futures:
                            done, _ = wait(
                                pending_futures, return_when=FIRST_COMPLETED)
                            for future in done:
                                del pending_futures[future]
                                fold(future.result())
                            for task in tasks:
                                pending_futures[pool.submit(fetch_one, task)] = task
                                if len(pending_futures) >= MAX_PARALLEL_CHUNK_FETCHES:
                                    break
                if missing:
                    # Counted per manifest chunk, never by copying
                    # every chunk ID on the shelf into a set.
                    held = sum(
                        1 for cid in set(manifest.chunk_ids)
                        if cid in self.chunks or cid in staged)
                    if best_partial is None or held > best_partial[0]:
                        best_partial = (held, manifest, staged)
                    continue
                try:
                    # Staged over stored, as the merged dict had it,
                    # without copying every stored chunk per work.
                    assemble_work(manifest, ChainMap(staged, self.chunks))
                except IntegrityError:
                    # Every chunk hashes, yet they do not assemble into
                    # this work: this manifest is poisoning. Discard
                    # its fetched chunks and try the next candidate.
                    report["rejected"] += 1
                    for cid in manifest.chunk_ids:
                        fetched.pop(cid, None)
                    if self.pending.get(work_id) == manifest:
                        old = self.pending.pop(work_id)
                        references.remove_pending(old, self.chunks)
                        stored_bytes -= references.prune_unreferenced(
                            old.chunk_ids, self.chunks)
                    poisoned_works.add(work_id)
                    continue
                completed = (manifest, staged)
                break
            if completed is not None:
                manifest, staged = completed
                new_bytes = sum(len(c) for c in staged.values())
                if self.max_storage_bytes is not None \
                        and stored_bytes + new_bytes > self.max_storage_bytes:
                    report["skipped"] += 1
                    continue
                old_pending = self.pending.pop(work_id, None)
                if old_pending is not None:
                    references.remove_pending(old_pending, self.chunks)
                old_manifest = self.manifests.get(work_id)
                if old_manifest is not None and old_manifest is not manifest:
                    references.remove_held(old_manifest, self.chunks)
                references.note_chunks(staged, self.chunks)
                self.chunks.update(staged)
                stored_bytes += new_bytes
                report["chunks"] += len(staged)
                self.manifests[work_id] = manifest
                if old_manifest is not manifest:
                    references.add_held(manifest, self.chunks)
                if old_pending is not None:
                    stored_bytes -= references.prune_unreferenced(
                        old_pending.chunk_ids, self.chunks)
                if work_id not in self.pinned:
                    report["works"] += 1
                self.pinned.add(work_id)
                continue
            if best_partial is None:
                if deferred_fetch_bytes is not None:
                    report["deferred_fetch_works"] += 1
                    report["deferred_fetch_bytes"] += \
                        deferred_fetch_bytes
                continue
            _, manifest, staged = best_partial
            new_bytes = sum(len(c) for c in staged.values())
            if self.max_storage_bytes is not None \
                    and stored_bytes + new_bytes > self.max_storage_bytes:
                report["skipped"] += 1
                continue
            if work_id not in self.pending and len(self.pending) >= MAX_PENDING_WORKS:
                report["skipped"] += 1
                continue
            if references.prospective_pending_bytes(
                    manifest, staged, self.chunks) > self.max_pending_bytes:
                # Keeping this partial would exceed the pending cap:
                # discard the newly fetched chunks, keep any older
                # pending state for the work untouched.
                report["skipped"] += 1
                continue
            old_pending = self.pending.get(work_id)
            if old_pending is not None and old_pending is not manifest:
                references.remove_pending(old_pending, self.chunks)
            references.note_chunks(staged, self.chunks)
            self.chunks.update(staged)
            stored_bytes += new_bytes
            report["chunks"] += len(staged)
            self.pending[work_id] = manifest
            if old_pending is not manifest:
                references.add_pending(manifest, self.chunks)
            report["pending"] += 1
        for work_id in poisoned_works:
            # A later candidate may still have completed the work;
            # only sightings tied to a work nothing could assemble
            # (and no partial was kept for) are discarded.
            if work_id not in self.manifests and work_id not in self.pending:
                served_sightings.pop(work_id, None)
        if claimed_holders:
            self._record_holdings(claimed_holders, served=False)
        if served_holders:
            self._record_holdings(served_holders, served=True)
        if served_sightings:
            self._record_holdings(served_sightings, served=True)
        self._save()
        return report

    def sync_from(self, other: "Node", fetch_accept=None,
                  budgets=None) -> dict:
        """Pull catalog, collections, and pinned works from a peer node,
        and learn the peer announcements it knows (discovery gossip:
        each shelf you sync with can introduce you to others, and every
        introduction still has to verify under its own key). Works the
        peer cannot complete stay pending; a later sync from any peer
        fetches only their missing chunks."""
        return self.sync_from_many(
            [other], fetch_accept=fetch_accept, budgets=budgets)

    def sync_from_many(self, others: list["Node"],
                       fetch_accept=None, budgets=None) -> dict:
        """Pull from several peers in one round, fetching each chunk
        from whichever peer has it. No single peer needs the whole
        work, and a peer withholding or corrupting a chunk is routed
        around when another peer serves it."""
        records, collections, statements, notes = [], [], [], []
        manifests: dict[str, list[Manifest]] = {}
        for other in others:
            records.extend(other.records.values())
            collections.extend(other.collections.values())
            notes.extend(other.notes.values())
            statements.extend(other.key_statements.values())
            for work_id, manifest in other.manifests.items():
                candidates = manifests.setdefault(work_id, [])
                if manifest not in candidates:
                    candidates.append(manifest)
        # In-process, holding is directly observable: a peer with
        # every chunk is a served sighting even if this shelf needed
        # no chunk from it this round.
        observed: dict[str, list[str]] = {}
        for other in others:
            for work_id in other.manifests:
                if other.has_work(work_id):
                    observed.setdefault(work_id, []).append(
                        f"node:{other.name}")
        report = self._ingest(
            records,
            collections,
            manifests,
            [lambda cid, other=other: other.chunks.get(cid) for other in others],
            source_labels=[f"node:{other.name}" for other in others],
            served_holders=observed,
            key_statements=statements,
            # In-process, holding is directly observable: every
            # chunk status is known, not merely claimed.
            chunk_availability=[
                (set(other.chunks), None) for other in others
            ],
            notes=notes,
            fetch_accept=fetch_accept, budgets=budgets,
        )
        announcements = [
            announcement
            for other in others
            for announcement in list(other.peers.values())
        ][:MAX_PEERS_PER_SYNC]
        report["peers"] = sum(
            1 for announcement in announcements
            if self.add_peer_announcement(announcement, save=False)
        )
        # Holder-statement gossip, same terms as announcements:
        # each shelf you sync with can relay claims from shelves
        # you have never met, and every claim still has to verify
        # under its own key and stay a claim.
        statements = [
            statement
            for other in others
            for statement in list(other.holder_statements.values())
        ][:MAX_HOLDERS_PER_SYNC]
        report["holders"] = sum(
            1 for statement in statements
            if self.add_holder_statement(statement, save=False)
        )
        if report["peers"] or report["holders"]:
            self._save()
        return report

    def sync_with(self, other: "Node") -> tuple[dict, dict]:
        """Bidirectional gossip: both nodes end up holding the union."""
        mine = self.sync_from(other)
        theirs = other.sync_from(self)
        return mine, theirs

    # -- HTTP serving ----------------------------------------------------
    def handle_get(self, path: str):
        """Answer one read-only shelf GET as ``(status, payload)``.

        The single source of what a shelf serves: the HTTP server
        below and the relay client (relay.py) both call this, so a
        relayed shelf can serve nothing a direct shelf would not,
        and no transport can invent an answer.
        """
        node = self
        if path == "/info":
            return 200, {"name": node.name, "protocol": "cypherlibrary/0.1", **node.stats()}
        if path == "/peers":
            return 200, {
                "peers": [p.to_dict() for p in node.known_peers() if p.validate()],
            }
        if path == "/holders":
            return 200, {
                "holders": [s.to_dict() for s in node.known_holder_statements() if s.validate()],
            }
        if path == "/catalog":
            # Never serve structurally invalid state: a bad entry
            # must not crash /catalog for every peer. Availability
            # bitmaps state which chunks of each manifest this
            # shelf holds, so a syncing peer can fetch rarest
            # chunks first. Past the total cap a work is omitted —
            # unknown, never guessed. (This reveals partial
            # holdings of works whose manifests are already in the
            # catalog; the chunk endpoint was always probeable.)
            availability = {}
            budget = MAX_AVAILABILITY_CHARS
            for m in node.manifests.values():
                if not m.validate() or len(m.chunk_ids) > budget:
                    continue
                budget -= len(m.chunk_ids)
                availability[m.work_id] = _availability_bitmap(m, node.chunks)
            return 200, {
                "records": [r.to_dict() for r in node.records.values() if r.validate()],
                "collections": [c.to_dict() for c in node.collections.values() if c.validate()],
                "notes": [n.to_dict() for n in node.notes.values() if n.validate()],
                "manifests": [m.to_dict() for m in node.manifests.values() if m.validate()],
                "key_statements": [s.to_dict() for s in node.key_statements.values() if s.validate()],
                "availability": availability,
            }
        if path.startswith("/chunk/"):
            cid = path.removeprefix("/chunk/")
            data = node.chunks.get(cid)
            if data is None:
                return 404, {"error": "unknown chunk"}
            return 200, {"chunk_id": cid,
                         "data_b64": base64.b64encode(data).decode()}
        return 404, {"error": "not found"}

    def make_server(
        self,
        host: str = "127.0.0.1",
        port: int = 0,
        rate_limiter: RateLimiter | bool | None = None,
        max_concurrent_requests: int = DEFAULT_MAX_CONCURRENT_REQUESTS,
        tls_context: ssl.SSLContext | None = None,
    ) -> ThreadingHTTPServer:
        """HTTP server for this shelf.

        ``rate_limiter``: ``None`` (default) builds a
        :class:`~cypherlibrary.ratelimit.RateLimiter` with the
        default budgets; pass one to tune them, or ``False`` to
        serve without limits (a trusted LAN only — a reachable
        shelf otherwise lets anyone spend the volunteer's bandwidth
        and CPU at full speed). ``max_concurrent_requests`` caps
        simultaneous connections — partial requests and TLS
        handshakes included, not just parsed requests (see
        httpserver.py); excess plain-HTTP connections get 503,
        excess HTTPS connections are closed. ``tls_context`` (see
        tls.py) serves HTTPS; without it the shelf serves plain
        HTTP, readable to anyone on the path.
        """
        if isinstance(max_concurrent_requests, bool) \
                or not isinstance(max_concurrent_requests, int) \
                or max_concurrent_requests < 1:
            raise ValueError("max_concurrent_requests must be at least 1")
        node = self
        limiter = RateLimiter() if rate_limiter is None else rate_limiter or None

        class Handler(BaseHTTPRequestHandler):
            # A client that stops sending or reading loses its
            # thread after this much socket inactivity.
            timeout = HANDLER_TIMEOUT_SECONDS

            def log_message(self, *args):  # keep test/demo output clean
                pass

            def _json(self, payload, status=200, retry_after=None):
                body = json.dumps(payload).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                if retry_after is not None:
                    self.send_header(
                        "Retry-After", str(max(1, math.ceil(retry_after))))
                self.end_headers()
                self.wfile.write(body)

            def _rate_limited(self, kind) -> bool:
                if limiter is None:
                    return False
                wait = limiter.check(self.client_address[0], kind)
                if wait is None:
                    return False
                self._json(
                    {
                        "error": "rate limited",
                        "retry_after_seconds": round(wait, 3),
                    },
                    status=429, retry_after=wait,
                )
                return True

            def do_GET(self):
                kind = (
                    RATE_CHUNK
                    if self.path.startswith("/chunk/")
                    else RATE_CATALOG
                )
                if self._rate_limited(kind):
                    return
                status, payload = node.handle_get(self.path)
                self._json(payload, status=status)

            def _method_not_allowed(self):
                # The shelf is read-only.  Answer other methods
                # ourselves, inside the rate limit, instead of the
                # stock 501 that bypassed it.
                if self._rate_limited(RATE_CATALOG):
                    return
                body = json.dumps(
                    {"error": "method not allowed"}).encode("utf-8")
                self.send_response(405)
                self.send_header("Allow", "GET")
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(body)

            do_POST = _method_not_allowed
            do_PUT = _method_not_allowed
            do_DELETE = _method_not_allowed
            do_PATCH = _method_not_allowed
            do_HEAD = _method_not_allowed
            do_OPTIONS = _method_not_allowed
            do_TRACE = _method_not_allowed

        return BoundedThreadingHTTPServer(
            (host, port), Handler,
            max_connections=max_concurrent_requests,
            tls_context=tls_context,
            busy_error="shelf busy",
        )

    def serve(
        self,
        host: str = "127.0.0.1",
        port: int = 8788,
        rate_limiter: RateLimiter | bool | None = None,
        max_concurrent_requests: int = DEFAULT_MAX_CONCURRENT_REQUESTS,
        tls_cert: str | Path | None = None,
        tls_key: str | Path | None = None,
    ) -> None:
        # Build the context before binding: asking for TLS with
        # unusable certificate material must fail, never serve plain.
        context = (
            server_context(tls_cert, tls_key)
            if tls_cert is not None or tls_key is not None else None
        )
        server = self.make_server(
            host, port,
            rate_limiter=rate_limiter,
            max_concurrent_requests=max_concurrent_requests,
            tls_context=context,
        )
        scheme = "https" if context is not None else "http"
        print(f"Shelf serving at "
              f"{display_url(host, server.server_address[1], scheme)} "
              "— Ctrl+C to stop", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()

    def sync_from_url(
        self, base_url: str, timeout: float = 10.0,
        proxy: str | ProxyConfig | None = None,
        tls_ca: str | Path | None = None,
        source_label: str | None = None,
        fetch_accept=None, budgets=None,
    ) -> dict:
        """Pull from one peer node over HTTP, verifying everything.
        Raises if the peer's catalog cannot be fetched at all; works
        it cannot complete stay pending for a later peer.

        ``source_label`` names the peer in holdings sightings and
        reputation instead of ``base_url``: the punch-transport
        bridge (punchtransport.py) syncs through an ephemeral
        loopback address, and sightings must name the punched
        peer stably or every window would mint a new "source"
        and inflate copy counts."""
        return self.sync_from_urls(
            [base_url], timeout=timeout, proxy=proxy, tls_ca=tls_ca,
            source_labels=[source_label] if source_label else None,
            fetch_accept=fetch_accept, budgets=budgets)

    def sync_from_urls(
        self, base_urls: list[str], timeout: float = 10.0,
        proxy: str | ProxyConfig | None = None,
        tls_ca: str | Path | None = None,
        source_labels: list[str] | None = None,
        fetch_accept=None, budgets=None,
    ) -> dict:
        """Pull from several peers over HTTP in one round, fetching
        each chunk from whichever peer has it.

        Responses are size-capped and parsed defensively: one
        malformed record, collection, or manifest from a hostile or
        buggy peer is refused, never crashes the sync, and a peer
        whose catalog cannot be fetched is counted in
        ``peers_failed`` while the others still serve. Raises only
        when no peer's catalog could be fetched.

        With ``proxy`` (``socks5://host:port``) every request —
        catalog, chunks, peer gossip, and any redirect — travels
        through that SOCKS5 proxy, hostnames are resolved by the
        proxy (so ``.onion`` shelves work and nothing leaks to local
        DNS), and a proxy failure raises instead of falling back to
        a direct connection.

        An ``https://`` peer address is verified against the system
        trust store, or — with ``tls_ca`` — only against that pinned
        anchor (a shelf's self-signed certificate; see tls.py).
        Verification is never skipped, and a bad CA file refuses
        before any peer is dialed.
        """
        # Parse first: a malformed proxy or CA file must refuse
        # before any peer is dialed, never after some requests
        # already went direct or unverified.
        context = client_context(tls_ca) if tls_ca is not None else None
        if proxy is not None:
            open_url = make_proxy_opener(proxy, tls_context=context).open
        elif context is not None:
            open_url = urllib.request.build_opener(
                urllib.request.HTTPSHandler(context=context)).open
        else:
            open_url = urllib.request.urlopen

        def fetch_json(url: str, max_bytes: int, gate=None):
            # A rate-limited (429) peer is pacing us, not refusing:
            # wait as asked and retry, bounded, so a sync that
            # outruns a volunteer's chunk budget still completes
            # instead of leaving works pending. The wait is capped
            # and the retry count small, so a hostile peer cannot
            # stall the sync with long demanded sleeps. ``gate``
            # (chunk fetches) serializes requests to a peer that has
            # answered 429, so parallel workers stop contending
            # with each other for its budget.
            attempt = 0
            total_wait = 0.0
            while True:
                try:
                    with gate.attempt() if gate else contextlib.nullcontext():
                        with open_url(url, timeout=timeout) as response:
                            body = response.read(max_bytes + 1)
                    break
                except urllib.error.HTTPError as error:
                    if error.code != 429:
                        raise
                    wait = _rate_limit_wait(error)
                    if wait is None or attempt >= MAX_RATE_LIMIT_ATTEMPTS:
                        raise
                    if attempt >= MAX_RATE_LIMIT_RETRIES and \
                            total_wait + wait > MAX_RATE_LIMIT_TOTAL_WAIT_SECONDS:
                        raise
                    if gate is not None:
                        gate.note_rate_limited()
                    time.sleep(wait)
                    total_wait += wait
                    attempt += 1
            if len(body) > max_bytes:
                raise IntegrityError(f"peer response over {max_bytes} bytes")
            try:
                return loads_bounded_json(body)
            except ValueError as error:
                raise IntegrityError(
                    f"peer response is not valid JSON: {error}"
                ) from error

        records, collections, statements, notes = [], [], [], []
        manifests: dict[str, list[Manifest]] = {}
        claimed: dict[str, list[str]] = {}
        availability_by_base: dict[str, object] = {}
        bases = []
        label_by_base: dict[str, str] = {}
        first_error = None
        peers_failed = 0
        labels = source_labels or [None] * len(base_urls)
        for base_url, source_label in zip(base_urls, labels):
            base = base_url.rstrip("/")
            label = source_label or base
            label_by_base[base] = label
            try:
                catalog = fetch_json(f"{base}/catalog", MAX_CATALOG_BYTES)
                if not isinstance(catalog, dict):
                    raise IntegrityError("peer catalog is not an object")
            except Exception as error:
                peers_failed += 1
                # Reputation blames the peer only for a direct dial:
                # through a proxy the failure may be the proxy's,
                # and a dead proxy must not ruin every peer's name.
                if proxy is None:
                    self.reputation.record_catalog_failed(
                        label, int(time.time()))
                if first_error is None:
                    first_error = error
                continue
            self.reputation.record_catalog_ok(label, int(time.time()))
            bases.append(base)

            def parse_list(key, factory, catalog=catalog):
                items = catalog.get(key, [])
                if not isinstance(items, list):
                    return []
                parsed = []
                for data in items:
                    if isinstance(data, dict):
                        try:
                            parsed.append(factory(data))
                        except Exception:
                            continue
                return parsed

            records.extend(parse_list("records", CatalogRecord.from_dict))
            collections.extend(parse_list("collections", Collection.from_dict))
            # Older peers do not send notes; missing means empty.
            notes.extend(parse_list("notes", SignedNote.from_dict))
            # Older peers do not send key_statements; parse_list
            # treats a missing section as empty.
            statements.extend(parse_list("key_statements", KeyStatement.from_dict))
            peer_manifests = parse_list("manifests", Manifest.from_dict)
            # Stated per-chunk availability: a scheduling hint,
            # parsed as hostile input; an older peer stating
            # nothing leaves every chunk status unknown.
            availability_by_base[base] = _parse_availability(
                catalog, peer_manifests)
            for manifest in peer_manifests:
                candidates = manifests.setdefault(manifest.work_id, [])
                if manifest not in candidates:
                    candidates.append(manifest)
                # A manifest in the catalog is a claim to hold the
                # work, recorded as such — never counted as a copy
                # until the peer is seen serving verified chunks.
                if manifest.validate():
                    claimed.setdefault(manifest.work_id, []).append(label)
        if not bases:
            # Persist the failures just recorded: backoff must
            # survive the process that observed them.
            self._save()
            raise first_error if first_error is not None else IntegrityError(
                "no peer URLs given"
            )

        def make_chunk_source(base: str):
            gate = _RateLimitGate()

            def chunk_source(cid: str):
                try:
                    payload = fetch_json(
                        f"{base}/chunk/{cid}", MAX_CHUNK_RESPONSE_BYTES,
                        gate=gate)
                    data = base64.b64decode(payload["data_b64"], validate=True)
                except Exception:
                    # Absence is not dishonesty: in multi-peer
                    # fetching most peers lack most chunks, so a
                    # missing chunk records nothing.
                    return None
                self.reputation.record_chunk(
                    label_by_base[base], chunk_id_for(data) == cid,
                    int(time.time()))
                return data

            return chunk_source

        # Ask better-known peers for chunks first (stable for equal
        # scores); labels follow the same order so holdings
        # sightings still name the shelf that served each chunk.
        ordered_bases = sorted(
            bases, key=lambda b: -self.reputation.score(
                label_by_base[b]))
        report = self._ingest(
            records, collections, manifests,
            [make_chunk_source(base) for base in ordered_bases],
            source_labels=[label_by_base[b] for b in ordered_bases],
            claimed_holders=claimed,
            key_statements=statements,
            chunk_availability=[
                availability_by_base.get(base) for base in ordered_bases
            ],
            notes=notes,
            fetch_accept=fetch_accept, budgets=budgets,
        )
        report["peers_failed"] = peers_failed
        # Discovery gossip, best-effort: an older peer without /peers,
        # or a hostile one serving garbage there, must not fail a sync
        # that already succeeded. Learned announcements are verified
        # and capped like any other ingest, and learning one never
        # dials it (see sync_from_known_peers).
        report["peers"] = 0
        for base in bases:
            try:
                payload = fetch_json(f"{base}/peers", MAX_PEERS_BYTES)
                entries = payload.get("peers", []) if isinstance(payload, dict) else []
                if isinstance(entries, list):
                    for data in entries[:MAX_PEERS_PER_SYNC]:
                        if isinstance(data, dict) and self.add_peer_announcement(
                            PeerAnnouncement.from_dict(data), save=False
                        ):
                            report["peers"] += 1
            except Exception:
                pass
        # Holder-statement gossip, best-effort on the same terms:
        # an older peer without /holders, or a hostile one serving
        # garbage there, must not fail a sync that already
        # succeeded, and a learned claim is never counted as a copy.
        report["holders"] = 0
        for base in bases:
            try:
                payload = fetch_json(f"{base}/holders", MAX_HOLDERS_BYTES)
                entries = payload.get("holders", []) if isinstance(payload, dict) else []
                if isinstance(entries, list):
                    for data in entries[:MAX_HOLDERS_PER_SYNC]:
                        if isinstance(data, dict) and self.add_holder_statement(
                            HolderStatement.from_dict(data), save=False
                        ):
                            report["holders"] += 1
            except Exception:
                pass
        if report["peers"] or report["holders"]:
            self._save()
        return report


def serve_in_thread(
    node: Node,
    host: str = "127.0.0.1",
    port: int = 0,
    rate_limiter: RateLimiter | bool | None = None,
    max_concurrent_requests: int = DEFAULT_MAX_CONCURRENT_REQUESTS,
    tls_context: ssl.SSLContext | None = None,
):
    """Start a node's HTTP server in a background thread (tests/demo)."""
    server = node.make_server(
        host, port,
        rate_limiter=rate_limiter,
        max_concurrent_requests=max_concurrent_requests,
        tls_context=tls_context,
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    scheme = "https" if tls_context is not None else "http"
    return server, display_url(host, server.server_address[1], scheme)
