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
"""

from __future__ import annotations

import json
import time
from typing import TYPE_CHECKING

from .catalog import CatalogRecord, Collection
from .holders import HolderStatement
from .keystatements import KeyStatement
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
MAX_BUNDLE_MANIFESTS = 100_000
MAX_BUNDLE_PEERS = 1_000
MAX_BUNDLE_KEY_STATEMENTS = 10_000
MAX_BUNDLE_HOLDERS = 256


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


def import_bundle(node: "Node", data: bytes, *, now: int | None = None) -> dict:
    """Import bundle bytes into a node. Returns a report dict.

    Counts: ``records``/``collections``/``manifests``/``peers`` newly
    stored, ``duplicates`` already held, ``rejected`` entries that
    failed verification or matching, ``skipped`` entries beyond a
    cap. Raises BundleError only when the file is not a bundle at
    all (oversized, unparseable, wrong format, malformed section).
    Nothing is pinned, fetched, or dialed.
    """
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

    report = {"records": 0, "collections": 0, "manifests": 0, "peers": 0,
              "key_statements": 0, "holders": 0,
              "duplicates": 0, "rejected": 0, "skipped": 0}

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
        else:
            node.collections[collection.collection_id] = collection
            report["collections"] += 1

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
                and announcement.created_at == held.created_at \
                and announcement.verify():
            report["duplicates"] += 1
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
                and statement.created_at == held.created_at \
                and statement.verify():
            report["duplicates"] += 1
        elif node.add_holder_statement(statement, now=now, save=False):
            report["holders"] += 1
        else:
            report["rejected"] += 1

    node._save()
    return report


def _max_pending_works() -> int:
    from .node import MAX_PENDING_WORKS

    return MAX_PENDING_WORKS
