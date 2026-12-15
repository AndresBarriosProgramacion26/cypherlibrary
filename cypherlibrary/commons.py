"""Starter-commons packages: hand a curated collection to volunteers.

A starter commons is one JSON file
(``cypherlibrary-starter-commons/1``) describing one collection a
curator has already published — its identity (name, curator key,
series/follow ID or legacy version ID, version), the works it lists
with the license and provenance copied from their signed catalog
records, the totals a volunteer needs to judge the disk cost before
committing, and an embedded catalog bundle *filtered to this
collection only*: every held version of the series, one chosen
record per listed work, and the manifests those records vouch for.
No work bytes, no keys, no peer announcements, no holder statements,
no key statements — the package describes a collection, it is not a
shelf, and it must not smuggle in addresses to dial or claims about
who holds what.

Three verbs, in the order a volunteer meets them:

- ``build_commons`` (curator side) refuses to package a collection
  that is unknown, forked, superseded, or empty, and refuses when
  any listed work has no verified catalog record on this shelf or
  the chosen record states no license or no provenance. A starter
  commons whose rights claims are blank is exactly what this
  tooling exists to prevent. Works this shelf does not hold yet
  only warn: the package is still honest, and the warning says the
  curator cannot yet serve what they are asking others to keep.
- ``verify_commons`` treats the file as hostile, like a peer: size
  cap before parsing, strict field/type validation (unknown fields
  are problems, not ignored — a field this version does not
  understand might claim a key, a chunk, or a pin), every embedded
  record and collection signature-verified, the header identity
  matched against the signed collection, every listed work matched
  against its verified record (license and provenance included),
  totals recomputed. It never dials, pins, or imports. Cheap
  refusals come before expensive ones: the embedded sections are
  capped by what the package describes (one record and one
  manifest per listed work, one collection per version up to the
  header's), and an entry that cannot belong — a record for an
  unlisted or already-described work, a collection from another
  curator or series, a repeated or newer-than-header version —
  is refused without spending a signature
  verification on it, so a package listing one work cannot make
  the verifier check a hundred thousand forged signatures.
- ``adopt_commons`` verifies first and refuses a problem package
  whole, then imports the embedded bundle (catalog-only, exactly
  as ``import-catalog``) and pledges the collection, so the next
  sync pins its works. Nothing is dialed; adopting is a commitment,
  fetching stays the operator's explicit sync. A package this
  shelf has already moved past, or holds one fork branch of, is
  refused whole too: the pledge tracks the current version, so
  adopting would commit the shelf to a different list than the
  package describes.

Honest limits: license and provenance are curator-asserted claims.
Verification proves they are present and signed by the key named,
never that they are true — a package proves who curated it, not
that its rights claims are correct. No starter collection is
bundled with this software; this is tooling for a curator to build
one, and until a curator does, there is no starter commons.
Adopting pins on the next sync subject to the usual pledge
semantics: the curator blocklist, key revocation, and the disk
budget still apply, and a forked series selects nothing.
"""

from __future__ import annotations

import json
import time
from typing import TYPE_CHECKING

from .bundle import (
    BUNDLE_FORMAT,
    MAX_BUNDLE_COLLECTIONS,
    BundleError,
    import_bundle,
)
from .catalog import (
    MAX_COLLECTION_NAME,
    MAX_COLLECTION_WORKS,
    MAX_CREATED_AT,
    MAX_SHORT_FIELD,
    MAX_TEXT_FIELD,
    CatalogRecord,
    Collection,
    is_valid_collection_id,
    is_valid_series_id,
)
from .pledges import MAX_PLEDGES, Pledge, is_valid_pledge_target
from .statefile import JsonNestingError, loads_bounded_json
from .work import MAX_WORK_SIZE, IntegrityError, Manifest, is_hex, is_valid_work_id

if TYPE_CHECKING:  # pragma: no cover - typing only, avoids a cycle
    from .node import Node

COMMONS_FORMAT = "cypherlibrary-starter-commons/1"

# Same cap as a catalog bundle: the embedded bundle is most of the
# file, and a commons package gets no more trust than a bundle.
MAX_COMMONS_BYTES = 64 * 1024**2

_TOP_FIELDS = {"format", "built_at", "collection", "works", "totals", "bundle"}
_COLLECTION_FIELDS = {
    "name", "curator", "series", "follow_id", "collection_id", "version",
}
_WORK_FIELDS = {
    "work_id", "title", "author", "language", "format", "size",
    "license", "provenance",
}
_TOTAL_FIELDS = {"works", "total_bytes"}
_BUNDLE_FIELDS = {
    "format", "exported_at", "records", "collections", "manifests",
    "peers", "key_statements", "holders",
}
# Sections a commons package must leave empty: peer announcements
# would hand the adopter addresses to dial, holder statements are
# claims about shelves, and key statements travel by sync/bundle —
# none of them is part of describing one collection.
_EMPTY_BUNDLE_SECTIONS = ("peers", "key_statements", "holders")
# Embedded entries are held to the same strictness as the header:
# the dataclass fields plus the derived ID the exporter writes,
# which must then match the signed content it names. An unknown
# field inside a record (a claimed key, pin, or chunk) is a
# problem, not something to silently filter out on import.
_RECORD_FIELDS = set(CatalogRecord.__dataclass_fields__) | {"record_id"}
_COLLECTION_ENTRY_FIELDS = (
    set(Collection.__dataclass_fields__) | {"collection_id"})
_MANIFEST_FIELDS = {
    "work_id", "size", "chunk_size", "chunk_ids", "merkle_root"}


class CommonsError(ValueError):
    """A commons package cannot be built or adopted.

    ``problems`` carries every reason found, sanitized for the
    terminal: a curator fixing a collection, or a volunteer
    refusing a hostile file, should see the whole list at once.
    """

    def __init__(self, problems: list[str]):
        self.problems = [_clean(problem) for problem in problems]
        super().__init__("; ".join(self.problems))


def _clean(text: object, limit: int = 300) -> str:
    """Untrusted text reaching a terminal or a report: printable
    only, bounded, so a hostile title cannot repaint a screen."""
    cleaned = "".join(
        char if char.isprintable() else "?" for char in str(text))
    return cleaned[:limit]


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _visible(text: object) -> bool:
    """Text a human can actually read: at least one printable,
    non-space character. ``strip()`` alone is not the test — a
    license of zero-width joiners or control characters strips to
    itself yet states nothing a volunteer can read."""
    return isinstance(text, str) and any(
        char.isprintable() and not char.isspace() for char in text)


def _resolve_collection(node: "Node", target: str) -> Collection:
    """The current collection ``target`` names, or CommonsError.

    Accepts a follow ID (``cl1ser-...@<curator-key>``), a bare
    series ID (only when one curator's list uses it here), or an
    exact version ID. A package always describes the *current*
    version: packaging a superseded version would pledge followers
    to a follow ID whose current list is a different one, so an old
    version ID is refused with the current version named.
    """
    if not isinstance(target, str) or not target.strip():
        raise CommonsError(["no collection named"])
    target = target.strip().lower()
    collection = None
    if "@" in target:
        if not is_valid_pledge_target(target):
            raise CommonsError([
                "a follow ID must look like "
                "cl1ser-...@<curator-key> (from 'collection list')"])
        collection = next(
            (c for c in node.current_collections()
             if c.follow_id == target), None)
        if collection is None:
            forked = any(
                f"{leaders[0].series}@{leaders[0].curator}" == target
                for leaders in node.collection_forks())
            raise CommonsError([
                "this collection's newest version is forked; publish "
                "a new series to resolve it before packaging"
                if forked else
                f"no current collection {target} on this shelf"])
    else:
        collection = node.find_collection(target)
        if collection is None:
            raise CommonsError([
                f"no current collection {target} on this shelf "
                "(unknown, ambiguous, or its newest version is forked)"])
    if collection.series:
        current = next(
            (c for c in node.current_collections()
             if c.curator == collection.curator
             and c.series == collection.series), None)
        if current is None:
            raise CommonsError([
                "this collection's newest version is forked; publish "
                "a new series to resolve it before packaging"])
        if current.collection_id != collection.collection_id:
            raise CommonsError([
                f"version {collection.version} is superseded by "
                f"version {current.version}; package the current "
                f"version ({current.follow_id})"])
    if not collection.verify():
        raise CommonsError([
            f"collection {_clean(collection.name)!r} does not verify "
            "under its curator key on this shelf"])
    if node.trust_list.is_blocked(collection.curator) or \
            not node._statement_accepts(
                collection.curator, collection.created_at):
        raise CommonsError([
            "this shelf refuses the collection's curator (blocked, "
            "revoked, or rotated away); packaging it would hand "
            "volunteers a collection their shelves may refuse too"])
    return collection


def _choose_record(
    node: "Node", collection: Collection, work_id: str,
    records: list[CatalogRecord] | None = None,
) -> CatalogRecord | None:
    """The record a package stands behind for one work.

    The collection curator's own record is preferred — the package
    should carry the rights claim of the key asking volunteers to
    pin — but only among verified records that state a license and
    a provenance; another curator's complete record beats the
    collection curator's blank one. None when no record on this
    shelf can carry the work.
    """
    candidates = [
        record for record in (
            node.records_for(work_id) if records is None else records)
        if record.verify()
        and _visible(record.license) and _visible(record.provenance)
        and not node.trust_list.is_blocked(record.curator)
        and node._statement_accepts(record.curator, record.created_at)
    ]
    if not candidates:
        return None
    # The collection curator's own record first, and among one
    # curator's records the newest: signing a corrected record is
    # how a curator fixes a claim, so the package must stand behind
    # the correction, not whichever record ID sorts first.
    candidates.sort(key=lambda r: (
        r.curator != collection.curator, -r.created_at, r.record_id))
    top = candidates[0]
    copied = ("title", "author", "language", "format", "size",
              "license", "provenance")
    if any(
            other.curator == top.curator
            and other.created_at == top.created_at
            and any(getattr(other, field) != getattr(top, field)
                    for field in copied)
            for other in candidates[1:]):
        # Same curator, same second, different claims: timestamps
        # cannot say which record is the correction, and picking
        # by record ID would package a coin flip as the curator's
        # rights claim. Refuse until a newer record settles it.
        raise CommonsError([
            f"{work_id} ({_clean(top.title)}): the curator has "
            "signed conflicting records for this work in the same "
            "second, so no record can be chosen honestly; sign a "
            "fresh record stating the claim to stand behind"])
    return top


def build_commons(
    node: "Node", target: str, *, built_at: int | None = None
) -> tuple[bytes, dict]:
    """Package one collection as starter-commons bytes.

    Returns ``(data, report)``; the report carries the summary and
    ``warnings`` (works not held here, works with no manifest here,
    duplicate listings deduplicated). Raises CommonsError listing
    every curation problem when the collection is unknown, forked,
    superseded, or empty, or any listed work lacks a verified
    record stating a license and a provenance. Duplicate work IDs
    in the signed collection are deduplicated (first listing wins)
    rather than refused: the collection is signed as it is, and a
    duplicate listing is redundant, not dishonest.
    """
    if built_at is not None and (
            not _is_int(built_at) or not 0 <= built_at <= MAX_CREATED_AT):
        raise CommonsError(["built_at is not a sane Unix timestamp"])
    collection = _resolve_collection(node, target)
    work_ids = list(dict.fromkeys(collection.work_ids))
    warnings: list[str] = []
    if len(work_ids) != len(collection.work_ids):
        warnings.append(
            f"the signed collection lists "
            f"{len(collection.work_ids) - len(work_ids)} work(s) more "
            "than once; the package lists each once")
    if not work_ids:
        raise CommonsError([
            f"collection {_clean(collection.name)!r} lists no works; "
            "an empty starter commons preserves nothing"])

    problems: list[str] = []
    chosen: dict[str, CatalogRecord] = {}
    # Group once: a collection may list 10,000 works and the catalog
    # may hold far more records; records_for per work rescans all of
    # them for every listed work.
    by_work = node.records_by_work()
    for work_id in work_ids:
        record = _choose_record(
            node, collection, work_id, by_work.get(work_id, []))
        if record is None:
            known = [r for r in by_work.get(work_id, []) if r.verify()]
            if not known:
                problems.append(
                    f"{work_id}: no verified catalog record on this "
                    "shelf; sync or add one before packaging")
            else:
                problems.append(
                    f"{work_id} ({_clean(known[0].title)}): no record "
                    "on this shelf states both a license and a "
                    "provenance; a starter commons must say why "
                    "each work may be kept")
        else:
            chosen[work_id] = record
    if problems:
        raise CommonsError(problems)

    manifests: list[Manifest] = []
    for work_id in work_ids:
        record = chosen[work_id]
        manifest = node.manifests.get(work_id) or node.pending.get(work_id)
        if manifest is not None and manifest.validate() and (
                manifest.size, manifest.chunk_count,
                manifest.merkle_root) == (
                record.size, record.chunk_count, record.merkle_root):
            manifests.append(manifest)
        else:
            warnings.append(
                f"{work_id} ({_clean(record.title)}): no manifest "
                "this shelf can vouch for; adopters will need a sync "
                "that carries one before the work can complete")
        if not node.has_work(work_id):
            warnings.append(
                f"{work_id} ({_clean(record.title)}): not held on "
                "this shelf; the package asks volunteers to keep a "
                "work its curator cannot yet serve")

    when = int(time.time()) if built_at is None else built_at
    if collection.series:
        versions = node.collection_history(
            collection.curator, collection.series)
        if len({c.version for c in versions}) != len(versions):
            raise CommonsError([
                "this collection's history on this shelf is forked "
                "(two signed collections at one version); packaging "
                "it would hand volunteers a lineage that is not "
                "settled — publish a new series to resolve it"])
    else:
        versions = [collection]
    works = [{
        "work_id": work_id,
        "title": chosen[work_id].title,
        "author": chosen[work_id].author,
        "language": chosen[work_id].language,
        "format": chosen[work_id].format,
        "size": chosen[work_id].size,
        "license": chosen[work_id].license,
        "provenance": chosen[work_id].provenance,
    } for work_id in work_ids]
    payload = {
        "format": COMMONS_FORMAT,
        "built_at": when,
        "collection": {
            "name": collection.name,
            "curator": collection.curator,
            "series": collection.series,
            "follow_id": collection.follow_id,
            "collection_id": collection.collection_id,
            "version": collection.version,
        },
        "works": works,
        "totals": {
            "works": len(works),
            "total_bytes": sum(work["size"] for work in works),
        },
        "bundle": {
            "format": BUNDLE_FORMAT,
            "exported_at": when,
            "records": [chosen[w].to_dict() for w in work_ids],
            "collections": [c.to_dict() for c in versions],
            "manifests": [m.to_dict() for m in manifests],
            "peers": [],
            "key_statements": [],
            "holders": [],
        },
    }
    data = json.dumps(
        payload, ensure_ascii=False, indent=1).encode("utf-8") + b"\n"
    report = {
        "name": collection.name,
        "curator": collection.curator,
        "follow_id": collection.follow_id,
        "collection_id": collection.collection_id,
        "version": collection.version,
        "works": len(works),
        "total_bytes": payload["totals"]["total_bytes"],
        "held": sum(1 for w in work_ids if node.has_work(w)),
        "warnings": warnings,
    }
    return data, report


def _check_unknown(
    problems: list[str], where: str, entry: dict, known: set[str]
) -> None:
    unknown = sorted(set(entry) - known)
    if unknown:
        # Bounded: a hostile file with thousands of invented field
        # names must not turn the refusal into a flood.
        shown = ", ".join(_clean(name, 60) for name in unknown[:8])
        if len(unknown) > 8:
            shown += f", and {len(unknown) - 8} more"
        problems.append(
            f"{where} has unknown field(s) {shown}; "
            "refusing to guess what they claim")


def _parse_bundle_section(
    problems: list[str], bundle: dict, name: str, cap: int
) -> list:
    items = bundle.get(name, [])
    if not isinstance(items, list):
        problems.append(f"embedded bundle section {name!r} is not a list")
        return []
    if len(items) > cap:
        problems.append(
            f"embedded bundle section {name!r} has {len(items)} "
            f"entries, over the cap of {cap}")
        return items[:cap]
    return items


def _verify_payload(data: object) -> tuple[dict | None, dict]:
    """(payload, report); payload is None when unparseable at all."""
    report: dict = {"ok": False, "problems": [], "warnings": [],
                    "summary": {}}
    problems: list[str] = report["problems"]
    warnings: list[str] = report["warnings"]
    if not isinstance(data, (bytes, bytearray)):
        problems.append("a commons package must be bytes")
        return None, report
    if len(data) > MAX_COMMONS_BYTES:
        problems.append(
            f"package is over {MAX_COMMONS_BYTES} bytes; refusing "
            "to parse it")
        return None, report
    try:
        payload = loads_bounded_json(bytes(data))
    except JsonNestingError:
        # Deeply nested JSON is a hostile package to report, not a
        # crash to traceback.
        problems.append("package JSON is nested too deeply to parse")
        return None, report
    except (UnicodeDecodeError, ValueError) as error:
        problems.append(f"package is not valid JSON: {_clean(error)}")
        return None, report
    if not isinstance(payload, dict):
        problems.append("package is not a JSON object")
        return None, report
    if payload.get("format") != COMMONS_FORMAT:
        problems.append(f"not a {COMMONS_FORMAT} package")
        return None, report
    _check_unknown(problems, "package", payload, _TOP_FIELDS)

    built_at = payload.get("built_at")
    if not _is_int(built_at) or not 0 <= built_at <= MAX_CREATED_AT:
        problems.append("built_at is not a sane Unix timestamp")
        built_at = 0
    elif built_at > int(time.time()) + 24 * 3600:
        warnings.append(
            "built_at is more than a day in the future; the "
            "builder's clock (or honesty) is off")

    header = payload.get("collection")
    if not isinstance(header, dict):
        problems.append("collection identity is missing or not an object")
        header = {}
    else:
        _check_unknown(problems, "collection identity", header,
                       _COLLECTION_FIELDS)
    name = header.get("name")
    curator = header.get("curator")
    series = header.get("series")
    follow_id = header.get("follow_id")
    collection_id = header.get("collection_id")
    version = header.get("version")
    if not _visible(name) or len(name) > MAX_COLLECTION_NAME:
        problems.append("collection name is missing or oversized")
        name = ""
    if not is_hex(curator, 64):
        problems.append("collection curator is not a curator key")
        curator = ""
    if series == "":
        if follow_id != "" or version != 0:
            problems.append(
                "a legacy collection must have no follow ID and "
                "version 0")
    elif is_valid_series_id(series):
        if follow_id != f"{series}@{curator}":
            problems.append(
                "follow_id does not name this series and curator")
        if not _is_int(version) or version < 1:
            problems.append("collection version is not a positive integer")
    else:
        problems.append("collection series is not a series ID")
        series = ""
    if not is_valid_collection_id(collection_id):
        problems.append("collection_id is not a collection ID")
        collection_id = ""

    works = payload.get("works")
    if not isinstance(works, list) or not works:
        problems.append("works list is missing or empty")
        works = []
    if len(works) > MAX_COLLECTION_WORKS:
        problems.append(
            f"works list has {len(works)} entries, over the cap of "
            f"{MAX_COLLECTION_WORKS}")
        works = works[:MAX_COLLECTION_WORKS]
    listed: dict[str, dict] = {}
    listed_order: list[str] = []
    for entry in works:
        if not isinstance(entry, dict):
            problems.append("a works entry is not an object")
            continue
        _check_unknown(problems, "a works entry", entry, _WORK_FIELDS)
        work_id = entry.get("work_id")
        if not is_valid_work_id(work_id):
            problems.append("a works entry has no valid work ID")
            continue
        if work_id in listed:
            problems.append(f"{work_id} is listed more than once")
            continue
        for field_name, limit in (
                ("title", MAX_TEXT_FIELD), ("author", MAX_TEXT_FIELD),
                ("license", MAX_TEXT_FIELD),
                ("provenance", MAX_TEXT_FIELD),
                ("language", MAX_SHORT_FIELD),
                ("format", MAX_SHORT_FIELD)):
            value = entry.get(field_name)
            if not isinstance(value, str) or len(value) > limit:
                problems.append(
                    f"{work_id}: {field_name} is missing, not text, "
                    "or oversized")
        if not _is_int(entry.get("size")) \
                or not 0 <= entry["size"] <= MAX_WORK_SIZE:
            problems.append(f"{work_id}: size is not a sane byte count")
        if isinstance(entry.get("title"), str) \
                and not _visible(entry["title"]):
            problems.append(f"{work_id}: title is blank")
        if isinstance(entry.get("license"), str) \
                and not _visible(entry["license"]):
            problems.append(
                f"{work_id}: license is blank; a starter commons "
                "must say why each work may be kept")
        if isinstance(entry.get("provenance"), str) \
                and not _visible(entry["provenance"]):
            problems.append(f"{work_id}: provenance is blank")
        listed[work_id] = entry
        listed_order.append(work_id)

    totals = payload.get("totals")
    if not isinstance(totals, dict):
        problems.append("totals are missing or not an object")
        totals = {}
    else:
        _check_unknown(problems, "totals", totals, _TOTAL_FIELDS)
    total_bytes = sum(
        entry["size"] for entry in listed.values()
        if _is_int(entry.get("size")))
    # Strict ints: True == 1 in Python, and a boolean total is a
    # type lie even when the arithmetic happens to agree. The
    # claimed value is shown bounded — it is hostile text.
    if not _is_int(totals.get("works")) \
            or totals["works"] != len(listed_order):
        problems.append(
            f"totals claim {_clean(repr(totals.get('works')), 80)} "
            f"works but {len(listed_order)} are listed")
    if not _is_int(totals.get("total_bytes")) \
            or totals["total_bytes"] != total_bytes:
        problems.append(
            f"totals claim "
            f"{_clean(repr(totals.get('total_bytes')), 80)} bytes "
            f"but the listed works add up to {total_bytes}")

    bundle = payload.get("bundle")
    if not isinstance(bundle, dict):
        problems.append("embedded catalog bundle is missing")
        bundle = {}
    else:
        _check_unknown(problems, "embedded bundle", bundle, _BUNDLE_FIELDS)
        if bundle.get("format") != BUNDLE_FORMAT:
            problems.append("embedded bundle has the wrong format")
        if not _is_int(bundle.get("exported_at")) or not (
                0 <= bundle["exported_at"] <= MAX_CREATED_AT):
            problems.append(
                "embedded bundle exported_at is not a sane Unix "
                "timestamp")
        for section in _EMPTY_BUNDLE_SECTIONS:
            entries = bundle.get(section, [])
            # Exactly an empty list: a falsy non-list (0, false, "")
            # is not empty, it is malformed — and left through, it
            # would fail inside the bundle importer mid-adopt,
            # after records had already landed.
            if not isinstance(entries, list):
                problems.append(
                    f"embedded bundle section {section!r} is not a list")
            elif entries:
                problems.append(
                    f"embedded bundle carries {section}; a commons "
                    "package describes one collection and must not "
                    "smuggle in addresses, holder claims, or key "
                    "statements")

    # Cheap refusals before expensive ones, here and below: a
    # valid package carries at most one collection per version up
    # to the header's (exactly one for a legacy collection), one
    # record and one manifest per listed work. Capping the
    # embedded sections by what the package describes — not by
    # the generic bundle caps — and refusing entries that cannot
    # belong before verifying their signatures keeps a package
    # listing one work from spending a hundred thousand signature
    # verifications on forged material it was never going to
    # accept. Every refusal below is a problem the old order
    # reported too, just after paying for the verification.
    # One past what the package describes, so the first extra
    # entry is named for what it is (a fork, a duplicate, an
    # unlisted work) instead of only counted past the cap.
    collections_cap = (
        min(version + 1, MAX_BUNDLE_COLLECTIONS)
        if series and _is_int(version) and version >= 1 else 2)
    collections: list[Collection] = []
    seen_collections: set[str] = set()
    seen_versions: set[int] = set()
    for entry in _parse_bundle_section(
            problems, bundle, "collections", collections_cap):
        if not isinstance(entry, dict):
            problems.append("an embedded collection is not an object")
            continue
        _check_unknown(problems, "an embedded collection", entry,
                       _COLLECTION_ENTRY_FIELDS)
        try:
            collection = Collection.from_dict(entry)
        except TypeError:
            problems.append("an embedded collection is malformed")
            continue
        if collection.curator != curator \
                or collection.series != series:
            problems.append(
                f"embedded collection {_clean(collection.name)!r} "
                "is not part of this collection; the bundle must "
                "be filtered to it alone")
            continue
        if series and _is_int(collection.version) \
                and _is_int(version) \
                and collection.version > version:
            problems.append(
                "the bundle carries a newer version than the "
                "header names; package the current version")
            continue
        if collection.collection_id in seen_collections:
            problems.append("an embedded collection is repeated")
            continue
        if series and _is_int(collection.version) \
                and collection.version in seen_versions:
            # Two entries claim one version: a forked history if
            # both are signed, a forgery beside the real one if
            # not — refused either way, unverified either way.
            problems.append(
                "the collection's history is forked in this "
                "package (two collections claim version "
                f"{collection.version}); it selects nothing until "
                "the curator publishes a new series")
            continue
        if not collection.verify():
            problems.append(
                f"embedded collection {_clean(collection.name)!r} "
                "does not verify under its curator key")
            continue
        if "collection_id" in entry and (
                entry["collection_id"] != collection.collection_id):
            problems.append(
                "an embedded collection's stated collection_id does "
                "not match its signed content")
            continue
        seen_collections.add(collection.collection_id)
        if _is_int(collection.version):
            seen_versions.add(collection.version)
        collections.append(collection)
    current = next(
        (c for c in collections if c.collection_id == collection_id),
        None)
    if current is None:
        problems.append(
            "the signed collection named in the header is not in "
            "the embedded bundle")
    else:
        if (current.name, current.curator, current.series,
                current.follow_id, current.version) != (
                name, curator, series, follow_id, version):
            problems.append(
                "header identity does not match the signed "
                "collection in the bundle")
        signed_order = list(dict.fromkeys(current.work_ids))
        if signed_order != listed_order:
            problems.append(
                "works list does not match the signed collection's "
                "works (same works, same order, each once)")
    for collection in collections:
        if collection.curator != curator or collection.series != series:
            problems.append(
                f"embedded collection {_clean(collection.name)!r} "
                "is not part of this collection; the bundle must "
                "be filtered to it alone")
        elif series and current is not None \
                and collection.version > current.version:
            problems.append(
                "the bundle carries a newer version than the "
                "header names; package the current version")
    if series:
        versions = [c.version for c in collections]
        if len(set(versions)) != len(versions):
            # A fork below the top is still a forked history: two
            # signed lists claim the same version, and adopting
            # would import both as if the lineage were settled.
            problems.append(
                "the collection's history is forked in this "
                "package (two signed collections at one version); "
                "it selects nothing until the curator publishes a "
                "new series")
        by_version = {c.version: c for c in collections}
        for collection in collections:
            predecessor = by_version.get(collection.version - 1)
            if predecessor is not None and (
                    collection.previous != predecessor.collection_id):
                problems.append(
                    f"version {collection.version} does not name "
                    f"version {collection.version - 1} in this "
                    "package as its predecessor; the history chain "
                    "is broken")
    elif len(collections) > 1:
        problems.append(
            "a legacy package must carry exactly its one collection")

    records: dict[str, CatalogRecord] = {}
    for entry in _parse_bundle_section(
            problems, bundle, "records", len(listed_order) + 1):
        if not isinstance(entry, dict):
            problems.append("an embedded record is not an object")
            continue
        _check_unknown(problems, "an embedded record", entry,
                       _RECORD_FIELDS)
        try:
            record = CatalogRecord.from_dict(entry)
        except TypeError:
            problems.append("an embedded record is malformed")
            continue
        if not isinstance(record.work_id, str) \
                or record.work_id not in listed:
            problems.append(
                f"embedded record for {_clean(record.work_id)} "
                "describes a work the collection does not list; "
                "the bundle must be filtered to this collection "
                "alone")
            continue
        if record.work_id in records:
            problems.append(
                f"{record.work_id} has more than one embedded "
                "record; a package stands behind one record per work")
            continue
        if not record.verify():
            problems.append(
                f"embedded record for {record.work_id} "
                f"({_clean(record.title)}) does not verify under "
                "its curator key")
            continue
        if "record_id" in entry and entry["record_id"] != record.record_id:
            problems.append(
                "an embedded record's stated record_id does not "
                "match its signed content")
            continue
        records[record.work_id] = record
    for work_id in listed_order:
        entry = listed[work_id]
        record = records.get(work_id)
        if record is None:
            problems.append(
                f"{work_id} ({_clean(entry.get('title'))}) has no "
                "verified record in the embedded bundle")
            continue
        for field_name in ("title", "author", "language", "format",
                           "size", "license", "provenance"):
            if getattr(record, field_name) != entry.get(field_name):
                problems.append(
                    f"{work_id}: listed {field_name} "
                    f"{_clean(entry.get(field_name))!r} does not "
                    f"match the signed record's "
                    f"{_clean(getattr(record, field_name))!r}")
        if record.curator != curator:
            warnings.append(
                f"{work_id} ({_clean(record.title)}): the record "
                "standing behind this work was signed by a "
                "different curator than the collection")

    manifested: set[str] = set()
    for entry in _parse_bundle_section(
            problems, bundle, "manifests", len(listed_order) + 1):
        if not isinstance(entry, dict):
            problems.append("an embedded manifest is not an object")
            continue
        _check_unknown(problems, "an embedded manifest", entry,
                       _MANIFEST_FIELDS)
        # The vouched-for check reads the raw entry first:
        # Manifest.from_dict validates structure and recomputes
        # the Merkle root over every chunk ID, work a manifest
        # nobody vouched for has not earned.
        claimed_work = entry.get("work_id")
        record = records.get(claimed_work) \
            if isinstance(claimed_work, str) else None
        if record is None:
            problems.append(
                f"embedded manifest for {_clean(claimed_work)} has "
                "no verified record in this package vouching for it")
            continue
        try:
            manifest = Manifest.from_dict(entry)
        except IntegrityError:
            problems.append("an embedded manifest is malformed")
            continue
        if manifest.work_id in manifested:
            problems.append(
                f"{manifest.work_id} has more than one embedded "
                "manifest")
            continue
        if not manifest.validate() or (
                manifest.size, manifest.chunk_count,
                manifest.merkle_root) != (
                record.size, record.chunk_count, record.merkle_root):
            problems.append(
                f"embedded manifest for {manifest.work_id} does "
                "not match its signed record")
            continue
        manifested.add(manifest.work_id)
    for work_id in listed_order:
        if work_id in records and work_id not in manifested:
            warnings.append(
                f"{work_id} ({_clean(listed[work_id].get('title'))}): "
                "no manifest in the package; adopting leaves it "
                "missing until a sync carries one")

    report["summary"] = {
        "name": _clean(name, MAX_COLLECTION_NAME),
        "curator": curator,
        "series": series,
        "follow_id": follow_id if isinstance(follow_id, str) else "",
        "collection_id": collection_id,
        "version": version if _is_int(version) else 0,
        "works": len(listed_order),
        "total_bytes": total_bytes,
        "built_at": built_at,
        # Cleaned like every other untrusted string in the report:
        # a signed license carrying terminal escapes must not
        # repaint the volunteer's screen through the summary.
        "licenses": sorted({
            _clean(entry["license"], MAX_TEXT_FIELD)
            for entry in listed.values()
            if isinstance(entry.get("license"), str)}),
    }
    # Bounded report: a package with a hundred thousand bad
    # entries gets a refusal, not a hundred thousand lines.
    for key in ("problems", "warnings"):
        entries = report[key]
        if len(entries) > 100:
            report[key] = entries[:100] + [
                f"...and {len(entries) - 100} more"]
    report["ok"] = not problems
    return payload, report


def verify_commons(data: bytes) -> dict:
    """Verify a starter-commons package without touching a shelf.

    Returns ``{"ok", "problems", "warnings", "summary"}``. Hostile
    input is reported, never raised and never obeyed: oversized,
    non-JSON, forged, mismatched, and smuggling packages all come
    back as problems. Warnings alone (a work with no manifest in
    the package, a record signed by another curator, a future
    ``built_at``) leave ``ok`` true. Never dials, pins, or imports.
    """
    _, report = _verify_payload(data)
    return report


def adopt_commons(
    node: "Node", data: bytes, *, until: int | None = None,
    now: int | None = None,
) -> dict:
    """Adopt a starter commons: import its catalog, pledge it.

    Refuses whole (CommonsError, nothing imported or pledged) when
    verification finds problems, when this shelf's blocklist or a
    known key statement refuses the collection's or a record's
    curator, or when the pledge itself cannot be made. Otherwise
    the embedded bundle is imported catalog-only and the follow ID
    (or legacy version ID) is pledged, so the next sync pins the
    works — subject to blocklist, revocation, and disk budget, as
    every pledge is. Nothing is dialed. Adopting twice is
    idempotent: the import counts duplicates and the pledge renews.
    """
    payload, report = _verify_payload(data)
    if payload is None or report["problems"]:
        raise CommonsError(report["problems"] or ["unreadable package"])
    summary = report["summary"]
    target = summary["follow_id"] or summary["collection_id"]
    when = int(time.time()) if now is None else now
    # Validate the pledge before importing anything, so a refusal
    # leaves the shelf exactly as it was.
    try:
        Pledge(target=target, pledged_at=when, until=until)
    except ValueError as error:
        raise CommonsError([str(error)]) from error
    if target not in node.pledges and len(node.pledges) >= MAX_PLEDGES:
        raise CommonsError([f"too many pledges (cap {MAX_PLEDGES})"])
    bundle = payload["bundle"]
    signers = {
        (collection.curator, collection.created_at)
        for collection in map(Collection.from_dict,
                              bundle["collections"])}
    signers.update(
        (record.curator, record.created_at)
        for record in map(CatalogRecord.from_dict, bundle["records"]))
    refused = sorted({
        curator for curator, created_at in signers
        if node.trust_list.is_blocked(curator)
        or not node._statement_accepts(curator, created_at)})
    if refused:
        raise CommonsError([
            "this shelf refuses curator key(s) "
            + ", ".join(refused)
            + " (blocked, revoked, or rotated away); nothing was "
            "imported or pledged"])
    if summary["series"]:
        # The pledge tracks the series' current version, so
        # adopting a package this shelf has already moved past —
        # or one branch of a fork it already holds — would commit
        # the shelf to a different list than the package describes
        # (or to nothing at all) while reporting success.
        known = [
            held for held in node.collections.values()
            if held.curator == summary["curator"]
            and held.series == summary["series"]]
        newer = [held.version for held in known
                 if held.version > summary["version"]]
        if newer:
            raise CommonsError([
                f"this shelf already knows version {max(newer)} of "
                f"this collection, newer than the package's "
                f"version {summary['version']}; adopting would "
                "pledge the newer list, not the one described — "
                "pledge the follow ID directly if that is the "
                "commitment you mean; nothing was imported or "
                "pledged"])
        if any(held.version == summary["version"]
               and held.collection_id != summary["collection_id"]
               for held in known):
            raise CommonsError([
                "this shelf already holds a different signed "
                f"version {summary['version']} of this collection; "
                "the series is forked here and a pledge would "
                "select nothing until the curator publishes a new "
                "series; nothing was imported or pledged"])

    try:
        imported = import_bundle(
            node, json.dumps(bundle).encode("utf-8"), now=now)
    except BundleError as error:
        # Verification above is meant to make this unreachable; if
        # the importer still refuses, say so honestly instead of
        # tracebacking — the catalog may be partly imported, and
        # no pledge was made.
        raise CommonsError([
            f"catalog import refused the embedded bundle "
            f"({_clean(error)}); no pledge was made"]) from error
    note = _clean(f"starter commons: {summary['name']}", 200)
    pledged = node.pledge_collection(
        target, until=until, note=note, now=now)
    work_ids = [entry["work_id"] for entry in payload["works"]]
    held = [w for w in work_ids if node.has_work(w)]
    pending = [w for w in work_ids
               if w not in held and w in node.pending]
    missing = [w for w in work_ids
               if w not in held and w not in node.pending]
    return {
        "summary": summary,
        "warnings": report["warnings"],
        "import": imported,
        "pledge_target": target,
        "pledge_renewed": pledged["renewed"],
        "pledge_until": pledged["pledge"].until,
        "held": len(held),
        "pending": len(pending),
        "missing": len(missing),
        "missing_work_ids": missing,
        "dialed": False,
    }
