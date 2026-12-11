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

Editions link to each other with ``edition_of`` (the work ID of another
edition), so a reader who finds the 1911 printing can walk to the 1923
one without any central authority declaring them the same book.
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import asdict, dataclass, field

from .identity import Identity, pseudonym_for, verify_signature
from .work import Manifest

KNOWN_FORMATS = {"pdf", "epub", "txt", "md"}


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

    def verify(self) -> bool:
        if not self.curator or not self.signature:
            return False
        try:
            signature = bytes.fromhex(self.signature)
        except ValueError:
            return False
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
    """A signed, ordered list of work IDs curated by one key."""

    name: str
    description: str = ""
    work_ids: list[str] = field(default_factory=list)
    curator: str = ""
    created_at: int = 0
    signature: str = ""

    def unsigned_payload(self) -> dict:
        payload = asdict(self)
        payload.pop("signature")
        return payload

    @property
    def collection_id(self) -> str:
        return _record_id("cl1col", self.unsigned_payload())

    @property
    def curator_pseudonym(self) -> str:
        return pseudonym_for(self.curator) if self.curator else ""

    def sign_with(self, identity: Identity) -> "Collection":
        self.curator = identity.public_key_hex
        if not self.created_at:
            self.created_at = int(time.time())
        self.signature = identity.sign(_canonical(self.unsigned_payload())).hex()
        return self

    def verify(self) -> bool:
        if not self.curator or not self.signature:
            return False
        try:
            signature = bytes.fromhex(self.signature)
        except ValueError:
            return False
        return verify_signature(self.curator, _canonical(self.unsigned_payload()), signature)

    def to_dict(self) -> dict:
        data = asdict(self)
        data["collection_id"] = self.collection_id
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "Collection":
        fields = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**fields)
