"""Catalog bundles: move a catalog by file, without a live peer.

A bundle is one JSON file carrying signed catalog records, signed
collections, the manifests that match those records, fresh peer
announcements, fresh signed holder statements (claims about which
shelves hold which works — reported, never counted as copies), and
the curator key statements (revocations and rotations) the
exporting shelf has learned. It is the sneakernet
path: a new shelf can learn what
exists (and where shelves announced themselves) from a file carried
by hand, a backup can restore a catalog, and a starter collection can
be handed to volunteers before any of them can reach a peer.

A bundle carries *no work bytes and no keys*. Importing one never
pins, fetches, or dials anything: imported works are catalog-only
(their manifests are kept *pending*, so a later sync can complete
them from any peer that has the chunks), and imported announcements
are learned, not contacted — syncing stays the operator's explicit
action, exactly as with gossip.

Import treats the file as hostile, like any peer: the file is
size-capped before parsing, each section is count-capped, every
record and collection must verify under its own signature, a
manifest is kept only if it matches a verified record (size, chunk
count, Merkle root), and announcements must be fresh and verify.
Unknown fields — including anything claiming to be a key, a chunk,
or a pin — are ignored, never stored.

Import is also budgeted like a sync (see ``import_bundle``): one
file may not move the catalog by more than one sync round may, from
never-seen curator keys in aggregate or from any single key. Excess
is deferred — counted in the report, not stored — and importing the
same file again admits the next slice, exactly as re-syncing does.
"""

from __future__ import annotations

import json
import time
from typing import TYPE_CHECKING

from .catalog import CatalogRecord, Collection
from .holders import HolderStatement
from .keystatements import KeyStatement
from .notes import SignedNote
from .peers import PeerAnnouncement
from .statefile import loads_bounded_json
from .work import IntegrityError, Manifest

if TYPE_CHECKING:  # pragma: no cover - typing only, avoids a cycle
    from .node import Node

BUNDLE_FORMAT = "cypherlibrary-catalog-bundle/1"

# Same order of bounds as HTTP sync ingest: a bundle is a peer that
# arrived by file, so it gets no more trust than one on the wire.
MAX_BUNDLE_BYTES = 64 * 1024**2
MAX_BUNDLE_RECORDS = 100_000
MAX_BUNDLE_COLLECTIONS = 10_000
MAX_BUNDLE_NOTES = 10_000
MAX_BUNDLE_MANIFESTS = 100_000
MAX_BUNDLE_PEERS = 1_000
MAX_BUNDLE_KEY_STATEMENTS = 10_000
MAX_BUNDLE_HOLDERS = 256

# Per-import intake budgets, mirroring the per-sync budgets in
# node.py (DEFAULT_MAX_NEW_CURATORS_PER_SYNC and friends; a test
# pins these equal so the two paths cannot drift apart). The
# section caps above still let one hostile file carry 100,000
# records from keys minted for the occasion — or from one key —
# and have every one verified and stored in a single explicit
# import, where the same material arriving by sync would be
# admitted in slices. Importing is an operator act, but the file
# is not the operator: it may have been handed over by anyone, and
# "import this starter shelf" must not silently mean "store a
# hundred thousand records from strangers". So per import, newly
# accepted records+collections are capped the same way a sync caps
# them: never-seen curator keys in aggregate (known curators
# exempt), and every single curator key without exemption.
# Duplicates, forgeries, and blocked/revoked material consume
# nothing; excess is deferred, counted in the report, not stored,
# and its manifests are not kept either (no admitted record
# vouches for them). Importing the same file again admits the
# next slice, because what was accepted makes its curators known
# and duplicates consume nothing. Same honest limit as sync: a
# per-import rate limit, not a cumulative cap or a ban — blindly
# re-importing admits a flood in slices, so the deferral counts
# are the operator's decision point (0 = admit none of that kind;
# None = no budget, for a file the operator has decided to take
# whole).
DEFAULT_MAX_NEW_CURATORS_PER_IMPORT = 256
DEFAULT_MAX_NEW_CURATOR_ITEMS_PER_IMPORT = 10_000
DEFAULT_MAX_ITEMS_PER_CURATOR_PER_IMPORT = 10_000


class BundleError(ValueError):
    """The bundle file is not a readable catalog bundle at all.

    Individual bad entries inside a readable bundle are counted as
    rejected in the import report instead of raising: one forged
    record must not block the honest rest of the file.
    """


def export_bundle(node: "Node", *, exported_at: int | None = None) -> bytes:
    """Serialize a node's catalog to bundle bytes.

    Only entries that still verify are exported, and a manifest is
    exported only when an exported record vouches for its size, chunk
    count, and Merkle root — so an honest bundle always re-imports.
    Held and pending manifests both travel: a pending manifest is
    exactly what a later sync needs to fetch only missing chunks.
    Peer announcements travel only while fresh. No chunks, no pinned
    set, no keys: the file describes the library, it is not a shelf.
    """
    records = [r for r in node.records.values() if r.verify()]
    collections = [c for c in node.collections.values() if c.verify()]
    notes = [n for n in node.notes.values() if n.verify()]
    vouched = {
        (r.work_id, r.size, r.chunk_count, r.merkle_root) for r in records
    }
    manifests = []
    seen: set[str] = set()
    for manifest in list(node.manifests.values()) + list(node.pending.values()):
        if manifest.work_id in seen or not manifest.validate():
            continue
        key = (manifest.work_id, manifest.size,
               manifest.chunk_count, manifest.merkle_root)
        if key in vouched:
            seen.add(manifest.work_id)
            manifests.append(manifest)
    peers = [p for p in node.known_peers() if p.verify()]
    holders = [h for h in node.known_holder_statements() if h.verify()]
    statements = [s for s in node.key_statements.values() if s.verify()]
    payload = {
        "format": BUNDLE_FORMAT,
        "exported_at": int(time.time()) if exported_at is None else exported_at,
        "records": [r.to_dict() for r in sorted(records, key=lambda r: r.record_id)],
        "collections": [c.to_dict() for c in sorted(collections, key=lambda c: c.collection_id)],
        "notes": [n.to_dict() for n in sorted(notes, key=lambda n: n.note_id)],
        "manifests": [m.to_dict() for m in sorted(manifests, key=lambda m: m.work_id)],
        "peers": [p.to_dict() for p in sorted(peers, key=lambda p: p.node_key)],
        "key_statements": [s.to_dict() for s in sorted(statements, key=lambda s: s.curator)],
        "holders": [h.to_dict() for h in sorted(holders, key=lambda h: h.node_key)],
    }
    return json.dumps(payload, ensure_ascii=False, indent=1).encode("utf-8") + b"\n"


def _section(payload: dict, name: str, cap: int, report: dict) -> list:
    items = payload.get(name, [])
    if not isinstance(items, list):
        raise BundleError(f"bundle section {name!r} is not a list")
    if len(items) > cap:
        report["skipped"] += len(items) - cap
        items = items[:cap]
    return items


def import_bundle(
    node: "Node", data: bytes, *, now: int | None = None,
    max_new_curators: int | None = DEFAULT_MAX_NEW_CURATORS_PER_IMPORT,
    max_new_curator_items: int | None = (
        DEFAULT_MAX_NEW_CURATOR_ITEMS_PER_IMPORT),
    max_items_per_curator: int | None = (
        DEFAULT_MAX_ITEMS_PER_CURATOR_PER_IMPORT),
) -> dict:
    """Import bundle bytes into a node. Returns a report dict.

    Counts: ``records``/``collections``/``manifests``/``peers`` newly
    stored, ``duplicates`` already held, ``rejected`` entries that
    failed verification or matching, ``skipped`` entries beyond a
    section cap, and the intake-budget deferrals
    (``new_curators``, ``deferred_new_curator_items`` /
    ``deferred_new_curators``, ``deferred_curator_items`` /
    ``deferred_curators``, ``deferred_manifests`` — the same field
    meanings as a sync report). Raises BundleError only when the
    file is not a bundle at all (oversized, unparseable, wrong
    format, malformed section) or a budget is not a non-negative
    integer or ``None``. Nothing is pinned, fetched, or dialed.

    ``max_new_curators`` / ``max_new_curator_items``: the fresh-key
    flood budget for this import — at most this many curator keys
    the shelf has never seen, and this many newly accepted
    records+collections from them combined. Known curators (held
    material, pinning-policy keys, follow/pledge follow IDs, named
    successor of a known curator) are exempt. ``0`` admits no new
    curator at all; ``None`` disables that half.
    ``max_items_per_curator``: per import, each curator key —
    known or not — may add at most this many newly accepted
    records+collections combined; ``0`` admits no new item from
    any curator; ``None`` disables it. Both budgets are checked
    before either is consumed, so an item one budget defers spends
    neither and is counted once — under the fresh-key fields when
    that budget defers it, else under the per-curator fields.
    Deferred items are not stored, and a manifest whose only
    vouching record was deferred is not kept either (counted in
    ``deferred_manifests``); importing the same file again admits
    the next slice. Key statements, peer announcements, and holder
    statements are not budgeted: they carry their own section and
    storage caps, and a revocation must never wait behind a flood.
    """
    for label, budget in (
        ("max_new_curators", max_new_curators),
        ("max_new_curator_items", max_new_curator_items),
        ("max_items_per_curator", max_items_per_curator),
    ):
        if budget is not None and (
            not isinstance(budget, int)
            or isinstance(budget, bool) or budget < 0
        ):
            raise BundleError(
                f"{label} must be a non-negative integer or None")
    if not isinstance(data, (bytes, bytearray)):
        raise BundleError("bundle must be bytes")
    if len(data) > MAX_BUNDLE_BYTES:
        raise BundleError(f"bundle over {MAX_BUNDLE_BYTES} bytes")
    try:
        payload = loads_bounded_json(bytes(data))
    except (UnicodeDecodeError, ValueError) as error:
        raise BundleError(f"bundle is not valid JSON: {error}") from error
    if not isinstance(payload, dict) or payload.get("format") != BUNDLE_FORMAT:
        raise BundleError(f"not a {BUNDLE_FORMAT} bundle")

    report = {"records": 0, "collections": 0, "notes": 0,
              "manifests": 0, "peers": 0,
              "key_statements": 0, "holders": 0,
              "duplicates": 0, "rejected": 0, "skipped": 0,
              "new_curators": 0,
              "deferred_new_curator_items": 0,
              "deferred_new_curators": 0,
              "deferred_curator_items": 0,
              "deferred_curators": 0,
              "deferred_manifests": 0}

    # Key statements before records: a bundle carrying both a
    # revocation and the revoked key's records must refuse the
    # records. Applying one may purge material already held here —
    # that is what a revocation is for. Bundles exported before
    # statements existed simply have no such section.
    for entry in _section(payload, "key_statements",
                          MAX_BUNDLE_KEY_STATEMENTS, report):
        if not isinstance(entry, dict):
            report["rejected"] += 1
            continue
        try:
            statement = KeyStatement.from_dict(entry)
        except TypeError:
            report["rejected"] += 1
            continue
        held = node.key_statement_for(statement.curator)
        if held is not None and held == statement:
            # Exact duplicate (signature included): verified when
            # first accepted, not verified again on re-import.
            report["duplicates"] += 1
        elif node.add_key_statement(statement, now=now, save=False)["accepted"]:
            report["key_statements"] += 1
        else:
            report["rejected"] += 1

    # Intake budgets, mirroring Node._ingest: the known set is
    # snapshotted after key statements land — a revocation purging
    # a curator's material must not leave them "known", and a
    # rotation's successor named in this same bundle is not a
    # stranger. ``admit`` is asked only about material that
    # verified and is not already held, so forged, blocked,
    # revoked, or duplicate items consume no budget; a refusal
    # defers the item (counted, not stored) rather than rejecting
    # it — importing the file again can still bring the next
    # slice. ``deferred_vouched`` remembers the manifest keys
    # deferred records would have vouched for, so their manifests
    # below are counted deferred, not rejected, and never kept.
    known_curators = node._known_curators()
    admitted_new: set[str] = set()
    deferred_keys: set[str] = set()
    deferred_curator_keys: set[str] = set()
    curator_items: dict[str, int] = {}
    deferred_vouched: set[tuple] = set()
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
                and len(admitted_new) >= max_new_curators
            )
        ):
            report["deferred_new_curator_items"] += 1
            deferred_keys.add(key)
            return False
        if (
            max_items_per_curator is not None
            and curator_items.get(key, 0) >= max_items_per_curator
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

    # Records next: manifests are matched against verified records,
    # whether the record arrived in this bundle or was already held.
    for entry in _section(payload, "records", MAX_BUNDLE_RECORDS, report):
        if not isinstance(entry, dict):
            report["rejected"] += 1
            continue
        try:
            record = CatalogRecord.from_dict(entry)
        except TypeError:
            report["rejected"] += 1
            continue
        if not record.validate() \
                or node.trust_list.is_blocked(record.curator) \
                or not node._statement_accepts(record.curator, record.created_at):
            report["rejected"] += 1
        elif node.records.get(record.record_id) == record:
            # Exact duplicate: no second verification (see
            # Node.add_record). A same-ID record with a different
            # signature falls through to verification below.
            report["duplicates"] += 1
        elif not record.verify():
            report["rejected"] += 1
        elif record.record_id in node.records:
            report["duplicates"] += 1
        elif not admit(record.curator):
            # Deferred by an intake budget: not stored, and its
            # manifest is not kept below — no admitted record
            # vouches for it on this shelf.
            deferred_vouched.add(
                (record.work_id, record.size,
                 record.chunk_count, record.merkle_root))
        else:
            node.records[record.record_id] = record
            report["records"] += 1

    for entry in _section(payload, "collections", MAX_BUNDLE_COLLECTIONS, report):
        if not isinstance(entry, dict):
            report["rejected"] += 1
            continue
        try:
            collection = Collection.from_dict(entry)
        except TypeError:
            report["rejected"] += 1
            continue
        if not collection.validate() or node.trust_list.is_blocked(
            collection.curator
        ) or not node._statement_accepts(
            collection.curator, collection.created_at
        ):
            report["rejected"] += 1
        elif node.collections.get(collection.collection_id) == collection:
            report["duplicates"] += 1
        elif not collection.verify():
            report["rejected"] += 1
        elif collection.collection_id in node.collections:
            report["duplicates"] += 1
        elif not admit(collection.curator):
            pass  # deferred by an intake budget: counted, not stored
        else:
            node.collections[collection.collection_id] = collection
            report["collections"] += 1

    # Signed notes after records, so a note about a work this
    # bundle itself catalogues is known by the time it is judged;
    # same budgets, same refusal of blocked/dead keys before
    # verification. Older bundles have no notes section.
    for entry in _section(payload, "notes", MAX_BUNDLE_NOTES, report):
        if not isinstance(entry, dict):
            report["rejected"] += 1
            continue
        try:
            note = SignedNote.from_dict(entry)
        except TypeError:
            report["rejected"] += 1
            continue
        if not note.validate() or node.trust_list.is_blocked(
            note.curator
        ) or not node._statement_accepts(note.curator, note.created_at):
            report["rejected"] += 1
        elif node.notes.get(note.note_id) == note:
            report["duplicates"] += 1
        elif not note.verify():
            report["rejected"] += 1
        elif note.note_id in node.notes:
            report["duplicates"] += 1
        elif not admit(note.curator):
            pass  # deferred by an intake budget: counted, not stored
        elif node.add_note(note, save=False, _preverified=True):
            report["notes"] += 1
        else:
            # Unknown work or per-work caps full: refused, and a
            # re-import after the work is catalogued can admit it.
            report["rejected"] += 1

    report["deferred_new_curators"] = len(deferred_keys)
    report["deferred_curators"] = len(deferred_curator_keys)

    vouched = {
        (r.work_id, r.size, r.chunk_count, r.merkle_root)
        for r in node.records.values()
    }
    for entry in _section(payload, "manifests", MAX_BUNDLE_MANIFESTS, report):
        if not isinstance(entry, dict):
            report["rejected"] += 1
            continue
        try:
            manifest = Manifest.from_dict(entry)
        except IntegrityError:
            report["rejected"] += 1
            continue
        key = (manifest.work_id, manifest.size,
               manifest.chunk_count, manifest.merkle_root)
        if key not in vouched:
            # No verified record vouches for this manifest: keeping it
            # would let a file plant chunk lists nobody signed for.
            # When the only vouching record was deferred by an intake
            # budget, that is deferral, not rejection — the manifest
            # is not kept now and a re-import that admits the record
            # keeps it then. (A manifest already kept from before is
            # not deferred; it simply has no voucher in this file.)
            if key in deferred_vouched \
                    and manifest.work_id not in node.manifests \
                    and manifest.work_id not in node.pending:
                report["deferred_manifests"] += 1
            else:
                report["rejected"] += 1
        elif node.manifests.get(manifest.work_id) == manifest \
                or node.pending.get(manifest.work_id) == manifest:
            report["duplicates"] += 1
        elif manifest.work_id in node.manifests or manifest.work_id in node.pending:
            # A different manifest is already kept for this work. The
            # bundle does not get to replace it; sync's competing-
            # manifest handling is where candidates are proven.
            report["rejected"] += 1
        elif len(node.pending) >= _max_pending_works():
            report["skipped"] += 1
        else:
            # Pending, not held: catalog-only until a sync assembles
            # verified chunks into the work ID.
            node.pending[manifest.work_id] = manifest
            report["manifests"] += 1

    for entry in _section(payload, "peers", MAX_BUNDLE_PEERS, report):
        if not isinstance(entry, dict):
            report["rejected"] += 1
            continue
        try:
            announcement = PeerAnnouncement.from_dict(entry)
        except TypeError:
            report["rejected"] += 1
            continue
        held = node.peers.get(announcement.node_key) \
            if isinstance(announcement.node_key, str) else None
        if held is not None and held == announcement:
            report["duplicates"] += 1
        elif held is not None \
                and isinstance(announcement.created_at, int) \
                and announcement.created_at <= held.created_at:
            # Not newer than held: it cannot replace the held
            # announcement whatever its signature says, so it is
            # refused unverified (an older entry already counted
            # rejected this way; a same-timestamp entry that is not
            # the held one now counts rejected too, where a valid
            # one previously counted duplicates after verifying).
            report["rejected"] += 1
        elif node.add_peer_announcement(announcement, now=now, save=False):
            report["peers"] += 1
        else:
            report["rejected"] += 1

    # Holder statements last: they are claims about works, useful
    # only once the records they name are in, and they pin, fetch,
    # and dial nothing. Bundles exported before statements existed
    # simply have no such section.
    for entry in _section(payload, "holders", MAX_BUNDLE_HOLDERS, report):
        if not isinstance(entry, dict):
            report["rejected"] += 1
            continue
        try:
            statement = HolderStatement.from_dict(entry)
        except TypeError:
            report["rejected"] += 1
            continue
        held = node.holder_statements.get(statement.node_key) \
            if isinstance(statement.node_key, str) else None
        if held is not None and held == statement:
            report["duplicates"] += 1
        elif held is not None \
                and isinstance(statement.created_at, int) \
                and statement.created_at <= held.created_at:
            # Not newer than held: refused unverified, as with peer
            # announcements above.
            report["rejected"] += 1
        elif node.add_holder_statement(statement, now=now, save=False):
            report["holders"] += 1
        else:
            report["rejected"] += 1

    node._save()
    return report


def _max_pending_works() -> int:
    from .node import MAX_PENDING_WORKS

    return MAX_PENDING_WORKS
