"""The catalog: signed records describing works, and signed collections.

The catalog is the library's card index. Anyone may publish a record for
a work; the record is signed with the curator's local key, so a reader
can see *who* vouches for this description and follow curators whose
judgement they trust. Two records may describe the same work (different
curators, corrected metadata, another edition) — the work itself is
still identified only by its content hash.

A collection is a signed, ordered list of works: a reading list, a
preservation pledge ("this node keeps these"), a syllabus. Readers
choose which collections to follow; nobody's collection is canonical.
A curator updates a list by signing a new version in the same series
(see Collection); shelves keep the history and follow the newest
version, never a replayed old one.

Editions link to each other with ``edition_of`` (the work ID of another
edition), so a reader who finds the 1911 printing can walk to the 1923
one without any central authority declaring them the same book.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import time
import unicodedata
from dataclasses import asdict, dataclass, field

from .identity import Identity, pseudonym_for, verify_signature
from .work import MAX_CHUNK_COUNT, MAX_WORK_SIZE, Manifest, is_hex, is_valid_work_id

KNOWN_FORMATS = {"pdf", "epub", "txt", "md"}

# Ingest limits for untrusted records and collections. A signature
# proves who signed a record, not that its fields are sane: without
# bounds, one signed record with a 5 MB title (or a collection with
# 200,000 entries) is replicated and stored by every node that syncs,
# and wrong-typed fields (a numeric title, tags as one string) crash
# search on every node that accepted them. Validation therefore runs
# before signature checking, and verify() includes it.
MAX_TEXT_FIELD = 2_000  # title, author, edition, license, provenance
MAX_SHORT_FIELD = 200  # language, isbn, doi, format
MAX_TAGS = 64
MAX_TAG_LENGTH = 200
MAX_COLLECTION_NAME = 500
MAX_COLLECTION_DESCRIPTION = 5_000
MAX_COLLECTION_WORKS = 10_000
MAX_CREATED_AT = 4_102_444_800  # 2100-01-01 UTC
MAX_COLLECTION_VERSION = 1_000_000


def is_valid_collection_id(value: object) -> bool:
    return (isinstance(value, str) and value.startswith("cl1col-")
            and is_hex(value.removeprefix("cl1col-"), 64))


def is_valid_series_id(value: object) -> bool:
    """A collection series: the stable name of one curator's list
    across its signed versions. Scoped by the curator key, so the
    same series string under another key is a different list."""
    return (isinstance(value, str) and value.startswith("cl1ser-")
            and is_hex(value.removeprefix("cl1ser-"), 32))


def new_series_id() -> str:
    return f"cl1ser-{secrets.token_hex(16)}"


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _text(value: object, limit: int, *, multiline: bool = False) -> bool:
    """Bounded text with no terminal or direction controls.

    Catalog fields are untrusted even when signed: they are printed
    in terminals and shown in the reader on every shelf that syncs
    them. An escape sequence in a title could repaint the operator's
    screen (clear it, forge lines, set a window title or clipboard
    through OSC), and a bidirectional override could make a title or
    author read as something it is not. Both are refused here, at
    ingest, rather than relying on every display to sanitize.

    What stays allowed: ordinary Unicode spaces (a non-breaking
    space in a French title is not an attack) and the zero-width
    joiner/non-joiner that Indic and Persian/Arabic script and
    emoji sequences legitimately need. Long fields (license,
    provenance, a collection description) may also carry newlines
    and tabs; single-line fields may not.
    """
    if not isinstance(value, str) or len(value) > limit:
        return False
    for char in value:
        if char in "\u200c\u200d":
            continue
        if multiline and char in "\n\t":
            continue
        if unicodedata.category(char) in ("Cc", "Cf", "Zl", "Zp"):
            return False
    return True


def _visible(value: str) -> bool:
    """At least one character a reader can actually see: a title or
    name made only of spaces and joiners is a blank card that still
    occupies the catalog."""
    return any(char.isprintable() and not char.isspace()
               for char in value)


def _canonical(payload: dict) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _record_id(prefix: str, payload: dict) -> str:
    return f"{prefix}-{hashlib.sha256(_canonical(payload)).hexdigest()}"


@dataclass
class CatalogRecord:
    """A signed description of one work. ``author`` is bibliographic
    metadata about the work, not an account: the signer is the curator."""

    work_id: str
    title: str
    author: str = ""
    year: int | None = None
    language: str = ""
    edition: str = ""
    isbn: str = ""
    doi: str = ""
    license: str = ""
    provenance: str = ""
    tags: list[str] = field(default_factory=list)
    format: str = ""
    size: int = 0
    merkle_root: str = ""
    chunk_count: int = 0
    edition_of: str = ""  # work_id of another edition of the same work
    curator: str = ""  # public key hex of the signer
    created_at: int = 0
    signature: str = ""  # hex

    def unsigned_payload(self) -> dict:
        payload = asdict(self)
        payload.pop("signature")
        return payload

    @property
    def record_id(self) -> str:
        return _record_id("cl1rec", self.unsigned_payload())

    @property
    def curator_pseudonym(self) -> str:
        return pseudonym_for(self.curator) if self.curator else ""

    def sign_with(self, identity: Identity) -> "CatalogRecord":
        self.curator = identity.public_key_hex
        if not self.created_at:
            self.created_at = int(time.time())
        self.signature = identity.sign(_canonical(self.unsigned_payload())).hex()
        return self


    def validate(self) -> bool:
        """Structural sanity of an untrusted record (types and bounds).

        A record that fails is refused even if its signature is valid:
        the signer may be hostile or buggy, and every accepting node
        would otherwise store, replicate, and search over the damage.
        """
        if not is_valid_work_id(self.work_id):
            return False
        if not _text(self.title, MAX_TEXT_FIELD) or not _visible(self.title):
            return False
        for value in (self.author, self.edition):
            if not _text(value, MAX_TEXT_FIELD):
                return False
        for value in (self.license, self.provenance):
            if not _text(value, MAX_TEXT_FIELD, multiline=True):
                return False
        for value in (self.language, self.isbn, self.doi, self.format):
            if not _text(value, MAX_SHORT_FIELD):
                return False
        if self.year is not None and not (_is_int(self.year) and -5000 <= self.year <= 2200):
            return False
        if not isinstance(self.tags, list) or len(self.tags) > MAX_TAGS:
            return False
        if not all(_text(tag, MAX_TAG_LENGTH) and _visible(tag)
                   for tag in self.tags):
            return False
        if not _is_int(self.size) or not 0 <= self.size <= MAX_WORK_SIZE:
            return False
        if not _is_int(self.chunk_count) or not 0 <= self.chunk_count <= MAX_CHUNK_COUNT:
            return False
        if (self.size == 0) != (self.chunk_count == 0):
            return False
        if self.chunk_count and not is_hex(self.merkle_root, 64):
            return False
        if not self.chunk_count and self.merkle_root not in ("",):
            # An empty work still has a Merkle root (hash of empty);
            # accept either that or an unset field, nothing else.
            if not is_hex(self.merkle_root, 64):
                return False
        if self.edition_of and not is_valid_work_id(self.edition_of):
            return False
        if not is_hex(self.curator, 64) or not is_hex(self.signature, 128):
            return False
        return _is_int(self.created_at) and 0 <= self.created_at <= MAX_CREATED_AT

    def verify(self) -> bool:
        if not self.validate():
            return False
        signature = bytes.fromhex(self.signature)
        return verify_signature(self.curator, _canonical(self.unsigned_payload()), signature)

    def to_dict(self) -> dict:
        data = asdict(self)
        data["record_id"] = self.record_id
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "CatalogRecord":
        fields = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**fields)


def record_for_work(
    manifest: Manifest,
    identity: Identity,
    *,
    title: str,
    author: str = "",
    year: int | None = None,
    language: str = "",
    edition: str = "",
    isbn: str = "",
    doi: str = "",
    license: str = "",
    provenance: str = "",
    tags: list[str] | None = None,
    format: str = "",
    edition_of: str = "",
) -> CatalogRecord:
    """Build and sign a catalog record from a work's manifest."""
    record = CatalogRecord(
        work_id=manifest.work_id,
        title=title,
        author=author,
        year=year,
        language=language,
        edition=edition,
        isbn=isbn,
        doi=doi,
        license=license,
        provenance=provenance,
        tags=list(tags or []),
        format=format.lower().lstrip("."),
        size=manifest.size,
        merkle_root=manifest.merkle_root,
        chunk_count=manifest.chunk_count,
        edition_of=edition_of,
    )
    return record.sign_with(identity)


@dataclass
class Collection:
    """A signed, ordered list of work IDs curated by one key.

    Versioned collections carry a ``series`` (stable across updates),
    a ``version`` counting from 1, and ``previous`` (the collection
    ID this version replaces). An update is a new signed collection
    in the same series; shelves keep every version they have seen as
    history and treat the highest version as current, so replaying
    an old version can never roll a list back. Collections signed
    before versioning existed have none of the three fields (version
    0 here) and still verify: their payload omits the fields exactly
    as it did when they were signed.
    """

    name: str
    description: str = ""
    work_ids: list[str] = field(default_factory=list)
    curator: str = ""
    created_at: int = 0
    signature: str = ""
    series: str = ""
    version: int = 0
    previous: str = ""

    @property
    def is_versioned(self) -> bool:
        return bool(self.series)

    @property
    def follow_id(self) -> str:
        """What a follower puts in a pinning policy to track this
        list's current version: series *and* curator key. The bare
        series string is not enough — another key can copy it and
        sign its own list under it, and followers must never pin
        from the copy."""
        return f"{self.series}@{self.curator}" if self.series else ""

    def unsigned_payload(self) -> dict:
        payload = asdict(self)
        payload.pop("signature")
        if not self.series and not self.version and not self.previous:
            # Legacy collection: signed before these fields existed,
            # so they are not part of what was signed.
            for key in ("series", "version", "previous"):
                payload.pop(key)
        return payload

    @property
    def collection_id(self) -> str:
        return _record_id("cl1col", self.unsigned_payload())

    @property
    def curator_pseudonym(self) -> str:
        return pseudonym_for(self.curator) if self.curator else ""

    def sign_with(self, identity: Identity) -> "Collection":
        if not self.series and not self.version and not self.previous:
            # A newly signed collection starts a series at version 1.
            # (An update is constructed with its series/version/
            # previous already set; see Node.update_collection.)
            self.series = new_series_id()
            self.version = 1
        self.curator = identity.public_key_hex
        if not self.created_at:
            self.created_at = int(time.time())
        self.signature = identity.sign(_canonical(self.unsigned_payload())).hex()
        return self


    def validate(self) -> bool:
        """Structural sanity of an untrusted collection (see record)."""
        if not _text(self.name, MAX_COLLECTION_NAME) or not _visible(self.name):
            return False
        if not _text(self.description, MAX_COLLECTION_DESCRIPTION,
                     multiline=True):
            return False
        if not isinstance(self.work_ids, list) or len(self.work_ids) > MAX_COLLECTION_WORKS:
            return False
        if not all(is_valid_work_id(work_id) for work_id in self.work_ids):
            return False
        if not is_hex(self.curator, 64) or not is_hex(self.signature, 128):
            return False
        if not (_is_int(self.created_at)
                and 0 <= self.created_at <= MAX_CREATED_AT):
            return False
        if not self.series and not self.version and not self.previous:
            return True  # legacy, unversioned
        if not is_valid_series_id(self.series):
            return False
        if not (_is_int(self.version)
                and 1 <= self.version <= MAX_COLLECTION_VERSION):
            return False
        # Version 1 may name the legacy collection it succeeds;
        # later versions must name the version they replace.
        if self.version == 1:
            return not self.previous or is_valid_collection_id(self.previous)
        return is_valid_collection_id(self.previous)

    def verify(self) -> bool:
        if not self.validate():
            return False
        signature = bytes.fromhex(self.signature)
        return verify_signature(self.curator, _canonical(self.unsigned_payload()), signature)

    def to_dict(self) -> dict:
        data = asdict(self)
        data["collection_id"] = self.collection_id
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "Collection":
        fields = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**fields)
