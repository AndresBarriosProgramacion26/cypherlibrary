"""Replication health: how many sources are known to keep a work.

A work survives only while some shelf keeps it, so a shelf should be
able to say which works it knows of are down to their last sources —
before they vanish, not after. This module keeps *observations* of
other shelves, gathered during ordinary sync, in two strengths:

- **served**: the source was seen serving hash-verified chunks of the
  work (or, in-process, directly held every chunk). It may have served
  only some chunks; multi-peer fetching means partial sources still
  help a work survive, but this is not proof of a complete copy.
- **claimed**: the source offered a manifest for the work in its
  catalog. A claim costs nothing and proves nothing — a shelf can
  list manifests for works whose chunks it withholds or never had —
  so claims are reported separately and never counted as copies.

Observations expire: a source seen 31 days ago may be gone, so stale
sightings stop counting (and are pruned) instead of comforting the
operator forever. Counts are of *sources this shelf has seen*, keyed
by the address or name it synced from — not of proven independent
nodes. One operator behind many addresses inflates the count, and
shelves this node never met are invisible. Treat the number as a
floor for action ("adopt an orphan"), never as a guarantee.
"""

from __future__ import annotations

from .work import is_valid_work_id

# Observations are advisory state a hostile peer can influence (every
# manifest it offers is a claim), so they are bounded like any other
# ingest: total works tracked, sources per work, and label length.
MAX_HOLDING_WORKS = 100_000
MAX_HOLDERS_PER_WORK = 64
MAX_HOLDER_LABEL = 512
# A sighting older than this no longer counts: the shelf may be gone.
HOLDING_FRESH_SECONDS = 30 * 24 * 3600
# Entries examined on load, as opposed to entries kept. A file this
# shelf wrote is already within the kept caps; scanning past
# invalid or stale entries means junk placed ahead of real
# sightings cannot consume the kept slots and evict them, while
# the scan bound keeps a planted file from making startup walk
# an unbounded structure. Entries past the scan are not read.
MAX_HOLDING_WORKS_SCANNED = 2 * MAX_HOLDING_WORKS
MAX_HOLDERS_SCANNED_PER_WORK = 8 * MAX_HOLDERS_PER_WORK


def _clean_label(label: object) -> str | None:
    if not isinstance(label, str):
        return None
    # Labels reach terminals and files; strip control characters so a
    # hostile peer name cannot repaint the operator's screen.
    cleaned = "".join(
        char if char.isprintable() else "?" for char in label.strip()
    )[:MAX_HOLDER_LABEL]
    return cleaned or None


def record_observation(
    holdings: dict,
    work_id: str,
    label: str,
    *,
    served: bool,
    now: int,
) -> bool:
    """Record one sighting. Returns True if stored.

    ``served`` and ``claimed`` sightings keep separate timestamps: a
    fresh claim must never refresh an old served sighting, or a shelf
    that stopped serving chunks could keep its "copy" alive forever
    by listing the manifest.
    """
    label = _clean_label(label)
    if label is None or not is_valid_work_id(work_id):
        return False
    holders = holdings.get(work_id)
    if holders is None:
        if len(holdings) >= MAX_HOLDING_WORKS:
            # Sightings that expired since they were recorded must
            # not keep the cap full and refuse every new work until
            # some other path happens to prune.
            prune_holdings(holdings, now)
        if len(holdings) >= MAX_HOLDING_WORKS:
            return False
        holders = holdings[work_id] = {}
    entry = holders.get(label)
    if entry is None:
        if len(holders) >= MAX_HOLDERS_PER_WORK:
            # Keep the freshest sources: evict the stalest sighting
            # rather than refusing every new shelf forever.
            stalest = min(
                holders,
                key=lambda key: max(
                    holders[key].get("served_at") or 0,
                    holders[key].get("claimed_at") or 0,
                ),
            )
            del holders[stalest]
        entry = holders[label] = {"served_at": None, "claimed_at": None}
    entry["served_at" if served else "claimed_at"] = now
    return True


def sanitize_holdings(raw: object, now: int) -> dict:
    """Validate persisted observations, dropping anything malformed.

    Holdings are advisory: a corrupt file loses sightings, never
    books, so bad entries are skipped rather than refusing to start.
    Future-dated sightings are dropped — they would count as fresh
    for longer than the freshness window allows — and so are
    sightings already past that window, which never count and
    would otherwise fill the caps against new sightings.
    """
    holdings: dict = {}
    if not isinstance(raw, dict):
        return holdings
    # The caps bound what is kept, not what is looked at: slicing
    # the raw mapping to the cap before validating (as an earlier
    # version did) let invalid work IDs or junk holders placed
    # first consume every slot and drop the real sightings after
    # them. Invalid, future-dated, and expired entries are skipped
    # without consuming a kept slot, up to the scan bounds.
    for scanned, (work_id, holders) in enumerate(raw.items()):
        if scanned >= MAX_HOLDING_WORKS_SCANNED:
            break
        if len(holdings) >= MAX_HOLDING_WORKS:
            break
        if not is_valid_work_id(work_id) or not isinstance(holders, dict):
            continue
        clean: dict = {}
        for holder_scanned, (label, entry) in enumerate(holders.items()):
            if holder_scanned >= MAX_HOLDERS_SCANNED_PER_WORK:
                break
            label = _clean_label(label)
            if label is None or not isinstance(entry, dict):
                continue
            sighting = {}
            for key in ("served_at", "claimed_at"):
                value = entry.get(key)
                # Fresh means the same window prune_holdings
                # applies: a sighting already expired on load
                # never counts, and keeping it would let stale
                # entries fill the caps and refuse new sightings.
                sighting[key] = (
                    value
                    if isinstance(value, int)
                    and not isinstance(value, bool)
                    and now - HOLDING_FRESH_SECONDS <= value <= now
                    and value > 0
                    else None
                )
            if sighting["served_at"] is None and sighting["claimed_at"] is None:
                continue
            held = clean.get(label)
            if held is None:
                clean[label] = sighting
            else:
                # Distinct raw labels can clean to the same label
                # (a control character becomes "?", surrounding
                # space is trimmed). Merge newest per field: the
                # older copy must not overwrite the newer sighting
                # just for coming later in the file.
                for key in ("served_at", "claimed_at"):
                    values = [v for v in (held[key], sighting[key])
                              if v is not None]
                    held[key] = max(values) if values else None
        if len(clean) > MAX_HOLDERS_PER_WORK:
            freshest = sorted(
                clean.items(),
                key=lambda item: max(
                    item[1].get("served_at") or 0,
                    item[1].get("claimed_at") or 0),
                reverse=True)
            clean = dict(freshest[:MAX_HOLDERS_PER_WORK])
        if clean:
            holdings[work_id] = clean
    return holdings


def prune_holdings(holdings: dict, now: int) -> bool:
    """Drop sightings past the freshness window. True if changed."""
    changed = False
    for work_id in list(holdings):
        holders = holdings[work_id]
        for label in list(holders):
            entry = holders[label]
            for key in ("served_at", "claimed_at"):
                seen = entry.get(key)
                if seen is not None and now - seen > HOLDING_FRESH_SECONDS:
                    entry[key] = None
                    changed = True
            if entry.get("served_at") is None and entry.get("claimed_at") is None:
                del holders[label]
                changed = True
        if not holders:
            del holdings[work_id]
            changed = True
    return changed
