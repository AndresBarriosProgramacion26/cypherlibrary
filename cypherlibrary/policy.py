"""Pinning policy: what a volunteer shelf chooses to preserve.

Until now the policy was a Python callback (``Node(accept_work=...)``),
which meant a volunteer running the CLI pinned *everything* a peer
offered, forever, with no way to say "Portuguese history, PDF only,
nothing over 50 MB, only from curators I chose". A shelf nobody can
bound is a shelf nobody runs — so the policy is now data: a
:class:`PinPolicy` the operator sets once (CLI ``policy set``), the
node persists in its data directory, and every sync applies.

Each filter is a set; an empty set means "no restriction on this
dimension". A record must pass every non-empty dimension:

- ``languages``: record language (case-insensitive, e.g. ``pt``).
- ``tags``: at least one of the record's tags (subject pinning).
- ``formats``: record format (``pdf``, ``epub``, ...; a leading dot
  is ignored).
- ``curators``: the signing curator's public key, hex. This is the
  only filter a hostile peer cannot fake: language, tags, and format
  are curator-asserted metadata, so a spammer can label anything
  "history". Pinning by subject alone therefore trusts whoever
  asserts the subject; pinning by curator does not.
- ``collections``: a version ID (``cl1col-...``, that version only)
  or a follow ID (``cl1ser-...@<curator-key>``, the current version
  of that curator's series as it is updated); the work must be
  listed in at least one of them (the node checks its replicated
  collections). The curator key is part of the follow ID so a series
  string copied by another key cannot redirect followers.
- ``max_work_bytes``: per-work size ceiling (0 = no ceiling). The
  node's overall disk budget (``max_storage_bytes``) is separate.

The policy governs sync only. ``add_work`` — the operator putting a
work on their own shelf by hand — always pins: an explicit act beats
a standing filter.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .catalog import CatalogRecord

# Bounds for a policy read back from disk: it is the operator's own
# file, but a corrupt or hostile one must not make the node allocate
# or compare unboundedly. Oversized input is refused, not truncated —
# silently dropping a filter would pin more than the operator chose.
MAX_POLICY_ENTRIES = 256
MAX_POLICY_ENTRY_LENGTH = 200


def _normalise(values, *, strip_dot: bool = False) -> frozenset:
    # The cap is checked on the raw input, before scanning: a file
    # with millions of duplicate entries must be refused without
    # normalizing them all first.
    if values is not None and len(values) > MAX_POLICY_ENTRIES:
        raise ValueError("too many policy entries")
    cleaned = set()
    for value in values or ():
        if not isinstance(value, str):
            raise ValueError("policy entries must be strings")
        entry = value.strip().lower()
        if strip_dot:
            entry = entry.lstrip(".")
        if not entry:
            continue
        if len(entry) > MAX_POLICY_ENTRY_LENGTH:
            raise ValueError("policy entry too long")
        # Entries reach the terminal in describe() ('policy show'):
        # escape sequences or bidi controls in a copied policy file
        # must not repaint the operator's screen.
        if any(not char.isprintable() for char in entry):
            raise ValueError("policy entries must be printable text")
        cleaned.add(entry)
    return frozenset(cleaned)


@dataclass(frozen=True)
class PinPolicy:
    """A volunteer's standing choice of what to pin on sync."""

    languages: frozenset = field(default_factory=frozenset)
    tags: frozenset = field(default_factory=frozenset)
    formats: frozenset = field(default_factory=frozenset)
    curators: frozenset = field(default_factory=frozenset)
    collections: frozenset = field(default_factory=frozenset)
    max_work_bytes: int = 0

    def __post_init__(self) -> None:
        object.__setattr__(self, "languages", _normalise(self.languages))
        object.__setattr__(self, "tags", _normalise(self.tags))
        object.__setattr__(
            self, "formats", _normalise(self.formats, strip_dot=True)
        )
        # Curator keys and collection IDs are hex-ish identifiers;
        # lower-casing is safe and matches how they are stored.
        object.__setattr__(self, "curators", _normalise(self.curators))
        object.__setattr__(self, "collections", _normalise(self.collections))
        if (
            not isinstance(self.max_work_bytes, int)
            or isinstance(self.max_work_bytes, bool)
            or self.max_work_bytes < 0
        ):
            raise ValueError("max_work_bytes must be a non-negative integer")

    @property
    def is_unrestricted(self) -> bool:
        return not (
            self.languages or self.tags or self.formats or self.curators
            or self.collections or self.max_work_bytes
        )

    def matches(
        self, record: CatalogRecord, *, in_selected_collection: bool = False
    ) -> bool:
        """True if a sync may pin the work this record describes.

        ``in_selected_collection`` is supplied by the node, which owns
        the replicated collections; it is consulted only when the
        policy names collections.
        """
        if self.languages and record.language.strip().lower() not in self.languages:
            return False
        if self.tags and not self.tags.intersection(
            tag.strip().lower() for tag in record.tags
        ):
            return False
        if self.formats and record.format.strip().lower().lstrip(".") not in self.formats:
            return False
        if self.curators and record.curator.lower() not in self.curators:
            return False
        if self.collections and not in_selected_collection:
            return False
        if self.max_work_bytes and record.size > self.max_work_bytes:
            return False
        return True

    def describe(self) -> str:
        if self.is_unrestricted:
            return "pin everything offered (no policy set)"
        parts = []
        for label, values in (
            ("languages", self.languages),
            ("tags", self.tags),
            ("formats", self.formats),
            ("curators", self.curators),
            ("collections", self.collections),
        ):
            if values:
                parts.append(f"{label}={','.join(sorted(values))}")
        if self.max_work_bytes:
            parts.append(f"max_work_bytes={self.max_work_bytes}")
        return "; ".join(parts)

    def to_dict(self) -> dict:
        return {
            "languages": sorted(self.languages),
            "tags": sorted(self.tags),
            "formats": sorted(self.formats),
            "curators": sorted(self.curators),
            "collections": sorted(self.collections),
            "max_work_bytes": self.max_work_bytes,
        }

    @classmethod
    def from_dict(cls, data: object) -> "PinPolicy":
        """Parse a persisted policy, refusing anything malformed.

        Unknown fields are refused too: a field this version does not
        understand might be a restriction it would silently ignore,
        pinning more than the operator chose.
        """
        if not isinstance(data, dict):
            raise ValueError("policy must be a JSON object")
        known = {
            "languages", "tags", "formats", "curators", "collections",
            "max_work_bytes",
        }
        unknown = set(data) - known
        if unknown:
            raise ValueError(f"unknown policy fields: {sorted(unknown)}")
        for name in known - {"max_work_bytes"}:
            value = data.get(name, [])
            if not isinstance(value, list):
                raise ValueError(f"policy field {name} must be a list")
        return cls(
            languages=data.get("languages", []),
            tags=data.get("tags", []),
            formats=data.get("formats", []),
            curators=data.get("curators", []),
            collections=data.get("collections", []),
            max_work_bytes=data.get("max_work_bytes", 0),
        )
