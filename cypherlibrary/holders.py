"""Signed holder statements: seeing shelves beyond your sync partners.

Replication health used to know only what this shelf had seen itself:
sources met during sync. A work could look orphaned here while three
shelves two hops away held it, because nothing carried that knowledge
across the middle shelf.

A **holder statement** is a node saying, under its own node key (the
same key peer announcements use, never the curator key), "these are
the works I held at this time, until this expiry." Statements gossip
like announcements — in-process sync, ``GET /holders``, catalog
bundles — so a shelf can learn that a shelf it has never met claims
to hold a work, and the operator can go looking for it (its
announcement, if it made one, says where).

A statement is a *claim*, in exactly the sense health.py already
defines: it costs nothing, proves nothing about chunks, and is
reported as claimed, never counted as a copy. Only being seen
serving hash-verified chunks counts. The signature proves *who*
claimed it — so one key cannot forge another shelf's claim, a newer
statement replaces an older one, and replaying a stale statement
cannot resurrect works the shelf has since dropped — but a spammer
can mint fresh keys and claim anything. That is why claims never
raise ``known_copies``: Sybil claims can make the claimed list
longer, never make a work look safer than it is.

Publishing is the operator's explicit choice (``holders publish``):
a statement lists what a shelf holds, and gossip carries that list
further than a direct sync would. A node never creates its own
statement unasked; it only relays statements others chose to sign.
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import asdict, dataclass, field

from .identity import Identity, pseudonym_for, verify_signature
from .work import is_hex, is_valid_work_id

# A statement is a list of work IDs; cap it so one statement is a
# bounded object on the wire and on disk (1,000 IDs is ~70 KB).
MAX_WORKS_PER_STATEMENT = 1_000
MAX_STATEMENT_LIFETIME = 30 * 24 * 3600  # 30 days; re-publish to stay listed
DEFAULT_STATEMENT_LIFETIME = 7 * 24 * 3600
MAX_CLOCK_SKEW = 3600  # a statement may be dated at most 1h ahead
MAX_CREATED_AT = 4_102_444_800  # 2100-01-01 UTC


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _canonical(payload: dict) -> bytes:
    return json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


@dataclass
class HolderStatement:
    """One node's signed claim about the works it holds.

    ``work_ids`` is sorted and unique; a newer statement from the
    same ``node_key`` replaces the older one wholesale, so works
    dropped since simply stop being claimed.
    """

    work_ids: list[str] = field(default_factory=list)
    node_key: str = ""
    created_at: int = 0
    expires_at: int = 0
    signature: str = ""

    def unsigned_payload(self) -> dict:
        payload = asdict(self)
        payload.pop("signature")
        return payload

    @property
    def statement_id(self) -> str:
        digest = hashlib.sha256(_canonical(self.unsigned_payload())).hexdigest()
        return f"cl1holder-{digest}"

    @property
    def pseudonym(self) -> str:
        return pseudonym_for(self.node_key) if self.node_key else ""

    @property
    def label(self) -> str:
        """How health reports name this claimant: stable per key,
        distinct from sync-source labels (addresses, node names), so
        a claim is never mistaken for a sighting."""
        return f"holder:{self.node_key[:16]}"

    def sign_with(
        self, identity: Identity, lifetime: int = DEFAULT_STATEMENT_LIFETIME
    ) -> "HolderStatement":
        self.work_ids = sorted(set(self.work_ids))[:MAX_WORKS_PER_STATEMENT]
        self.node_key = identity.public_key_hex
        if not self.created_at:
            self.created_at = int(time.time())
        if not self.expires_at:
            self.expires_at = self.created_at + lifetime
        self.signature = identity.sign(_canonical(self.unsigned_payload())).hex()
        return self

    def validate(self) -> bool:
        """Structural sanity of an untrusted statement."""
        if not isinstance(self.work_ids, list):
            return False
        if len(self.work_ids) > MAX_WORKS_PER_STATEMENT:
            return False
        if not all(is_valid_work_id(work_id) for work_id in self.work_ids):
            return False
        if self.work_ids != sorted(set(self.work_ids)):
            return False
        if not is_hex(self.node_key, 64) or not is_hex(self.signature, 128):
            return False
        if not _is_int(self.created_at) or not 0 <= self.created_at <= MAX_CREATED_AT:
            return False
        if not _is_int(self.expires_at):
            return False
        lifetime = self.expires_at - self.created_at
        return 0 < lifetime <= MAX_STATEMENT_LIFETIME

    def verify(self) -> bool:
        if not self.validate():
            return False
        return verify_signature(
            self.node_key,
            _canonical(self.unsigned_payload()),
            bytes.fromhex(self.signature),
        )

    def is_fresh(self, now: int | None = None) -> bool:
        """Not expired, and not dated implausibly far in the future
        (a future-dated statement would otherwise win every
        replace-if-newer comparison for as long as it claims)."""
        moment = int(time.time()) if now is None else now
        return self.created_at <= moment + MAX_CLOCK_SKEW and moment < self.expires_at

    def to_dict(self) -> dict:
        data = asdict(self)
        data["statement_id"] = self.statement_id
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "HolderStatement":
        fields = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**fields)
