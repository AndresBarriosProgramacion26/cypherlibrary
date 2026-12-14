"""Works: content-addressed files split into verifiable chunks.

A work (a book, a paper, any document) is identified by the SHA-256 of
its bytes: ``cl1-<sha256>``. The same file always gets the same ID, on
every node, forever — that is what makes deduplication automatic and
lets a reader verify a copy without trusting whoever served it.

For transfer and storage the file is split into fixed-size chunks. A
manifest lists every chunk's hash and a Merkle root over them, so a
single tampered or corrupted chunk is detected before the work is
handed to a reader, and a node can prove it holds a chunk without
sending the whole file.

Formats (PDF, EPUB, TXT, MD, anything else) are treated as opaque
bytes plus catalog metadata in v0.1; nothing here parses file internals.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass, field

DEFAULT_CHUNK_SIZE = 256 * 1024  # 256 KiB

# Ingest limits. A manifest arrives from an untrusted peer, so every
# number in it is a claim, not a fact: without bounds a hostile peer
# can make a node try to fetch millions of chunks or store a work of
# unbounded size. These caps are generous for books and documents and
# exist to refuse nonsense before any fetching or storing happens.
MAX_WORK_SIZE = 4 * 1024**3  # 4 GiB per work
MAX_CHUNK_SIZE = 16 * 1024**2  # 16 MiB per chunk
MAX_CHUNK_COUNT = 1_000_000

_HEX = set("0123456789abcdef")


def is_hex(value: object, length: int) -> bool:
    return (
        isinstance(value, str)
        and len(value) == length
        and all(c in _HEX for c in value)
    )


def is_valid_work_id(value: object) -> bool:
    """True for ``cl1-<64 lowercase hex chars>`` and nothing else."""
    return (
        isinstance(value, str)
        and value.startswith("cl1-")
        and is_hex(value[4:], 64)
    )


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


class IntegrityError(Exception):
    """Raised when bytes do not match the hashes that name them."""


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def work_id_for(data: bytes) -> str:
    """Content ID of a whole work: ``cl1-<sha256 of the file bytes>``."""
    return f"cl1-{sha256_hex(data)}"


def chunk_id_for(chunk: bytes) -> str:
    return sha256_hex(chunk)


def merkle_root(chunk_ids: list[str]) -> str:
    """Merkle root over chunk hashes (hex). Empty list hashes the empty
    string; an odd node at any level is promoted unchanged."""
    if not chunk_ids:
        return sha256_hex(b"")
    level = [bytes.fromhex(c) for c in chunk_ids]
    while len(level) > 1:
        nxt: list[bytes] = []
        for i in range(0, len(level) - 1, 2):
            nxt.append(hashlib.sha256(level[i] + level[i + 1]).digest())
        if len(level) % 2 == 1:
            nxt.append(level[-1])
        level = nxt
    return level[0].hex()


@dataclass
class Manifest:
    """Everything needed to reassemble and verify a work from chunks."""

    work_id: str
    size: int
    chunk_size: int
    chunk_ids: list[str] = field(default_factory=list)

    @property
    def merkle_root(self) -> str:
        return merkle_root(self.chunk_ids)

    @property
    def chunk_count(self) -> int:
        return len(self.chunk_ids)

    def to_dict(self) -> dict:
        return {
            "work_id": self.work_id,
            "size": self.size,
            "chunk_size": self.chunk_size,
            "chunk_ids": list(self.chunk_ids),
            "merkle_root": self.merkle_root,
        }

    def validate(self) -> bool:
        """Structural sanity of an untrusted manifest.

        Checks types, bounds, and internal consistency (the chunk list
        must be exactly as long as ``size`` and ``chunk_size`` imply).
        It does not prove the chunks assemble into ``work_id``; only
        :func:`assemble_work` proves that, and ingest must run it
        before pinning or replacing a manifest already held.
        """
        if not is_valid_work_id(self.work_id):
            return False
        if not _is_int(self.size) or not 0 <= self.size <= MAX_WORK_SIZE:
            return False
        if not _is_int(self.chunk_size) or not 1 <= self.chunk_size <= MAX_CHUNK_SIZE:
            return False
        if not isinstance(self.chunk_ids, list) or len(self.chunk_ids) > MAX_CHUNK_COUNT:
            return False
        if not all(is_hex(cid, 64) for cid in self.chunk_ids):
            return False
        expected = 0 if self.size == 0 else -(-self.size // self.chunk_size)
        return len(self.chunk_ids) == expected

    def expected_chunk_length(self, index: int) -> int:
        """Byte length chunk ``index`` must have in this manifest."""
        if index < len(self.chunk_ids) - 1:
            return self.chunk_size
        return self.size - self.chunk_size * (len(self.chunk_ids) - 1)

    @classmethod
    def from_dict(cls, data: dict) -> "Manifest":
        """Parse an untrusted manifest dict.

        Any malformed input raises IntegrityError (never KeyError,
        TypeError, or ValueError), so a sync loop can refuse one bad
        manifest without the whole sync crashing.
        """
        if not isinstance(data, dict):
            raise IntegrityError("manifest is not an object")
        try:
            manifest = cls(
                work_id=data["work_id"],
                size=data["size"],
                chunk_size=data["chunk_size"],
                chunk_ids=data["chunk_ids"],
            )
        except KeyError as error:
            raise IntegrityError(f"manifest missing field {error}") from error
        if not manifest.validate():
            raise IntegrityError("manifest failed structural validation")
        claimed = data.get("merkle_root")
        if claimed is not None and claimed != manifest.merkle_root:
            raise IntegrityError("manifest Merkle root does not match its chunks")
        return manifest


def split_work(data: bytes, chunk_size: int = DEFAULT_CHUNK_SIZE) -> tuple[Manifest, dict[str, bytes]]:
    """Split ``data`` into chunks. Returns (manifest, {chunk_id: bytes})."""
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    chunks: dict[str, bytes] = {}
    chunk_ids: list[str] = []
    for start in range(0, len(data), chunk_size):
        piece = data[start : start + chunk_size]
        cid = chunk_id_for(piece)
        chunk_ids.append(cid)
        chunks[cid] = piece  # identical chunks are stored once
    manifest = Manifest(
        work_id=work_id_for(data),
        size=len(data),
        chunk_size=chunk_size,
        chunk_ids=chunk_ids,
    )
    return manifest, chunks


def assemble_work(manifest: Manifest, chunks: Mapping[str, bytes]) -> bytes:
    """Reassemble a work from chunks, verifying every hash on the way.

    Raises IntegrityError if a chunk is missing, if any chunk's bytes do
    not hash to its ID, if the Merkle root differs, or if the assembled
    bytes do not hash to the work ID. A tampered copy never reaches the
    reader as if it were the real work.
    """
    pieces: list[bytes] = []
    for cid in manifest.chunk_ids:
        piece = chunks.get(cid)
        if piece is None:
            raise IntegrityError(f"missing chunk {cid}")
        if chunk_id_for(piece) != cid:
            raise IntegrityError(f"chunk {cid} failed its hash check (tampered or corrupt)")
        pieces.append(piece)
    data = b"".join(pieces)
    if len(data) != manifest.size:
        raise IntegrityError("assembled size does not match the manifest")
    if work_id_for(data) != manifest.work_id:
        raise IntegrityError("assembled work does not match its content ID")
    return data
