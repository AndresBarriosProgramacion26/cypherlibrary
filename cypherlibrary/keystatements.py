"""Curator key statements: signed revocation and rotation.

A curator key is the whole identity. Until now there was no signed
way for its holder to say "this key is dead" or "follow that key
instead": if a key leaked, whoever held it could keep publishing as
that curator forever, and each shelf operator's only defence was the
local blocklist (trust.py) — which helps only shelves whose operator
heard about the leak out of band and typed the key in.

A :class:`KeyStatement` is signed by the curator key itself, so it
needs no one's permission and can gossip like records do (sync,
catalog bundles): every shelf that learns it applies it. Two kinds:

- ``revoke`` — the key is dead (leaked, lost control, retired in
  disgrace). Shelves refuse everything it signed, purge what they
  already hold from it, and stop re-serving it. Works already pinned
  stay pinned (hash-verified bytes; ``unpin`` prunes them), and other
  curators' records for the same works are untouched. An optional
  ``successor`` names the key to follow instead. Revocation is
  terminal: no later statement, however fresh, un-revokes a key —
  otherwise whoever leaked it could simply rotate it back to life.
- ``rotate`` — routine succession to a ``successor`` key. Records
  and collections the old key signed up to the statement's
  ``issued_at`` stay welcome (they were presumably honest), anything
  dated later is refused and purged: new material must come from
  the successor. A later rotation or a revocation supersedes it.

Honest limits. A statement proves the signer held the key, not that
the signer is the original owner: whoever leaked the key can also
revoke it (a denial of service against the curator) or rotate it to
an attacker's successor — shelves cannot tell owner from thief, and
the first statement to arrive wins the race. ``created_at`` on
records is signer-asserted, so after a rotation a thief holding the
old key can backdate junk to before ``issued_at`` and shelves will
accept it; rotation is for planned succession, revocation is the
compromise tool. A shelf that never syncs with anyone who learned
the statement never learns it. There is no pre-committed successor
or recovery key yet.
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import asdict, dataclass

from .catalog import MAX_CREATED_AT
from .identity import Identity, pseudonym_for, verify_signature
from .work import is_hex

KIND_REVOKE = "revoke"
KIND_ROTATE = "rotate"
KNOWN_KINDS = {KIND_REVOKE, KIND_ROTATE}

MAX_REASON_LENGTH = 500
# A statement dated far in the future would win every "newest wins"
# comparison forever. Ingest refuses statements issued more than this
# far ahead of the local clock (clock skew allowance), the same
# posture peer announcements take toward future-dating.
MAX_FUTURE_SKEW_SECONDS = 86_400


def _canonical(payload: dict) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


@dataclass
class KeyStatement:
    """A curator key's signed word about itself: revoke or rotate."""

    curator: str = ""  # public key hex of the signer (the key itself)
    kind: str = ""  # "revoke" or "rotate"
    successor: str = ""  # public key hex to follow instead, if any
    reason: str = ""  # free text, shown to readers, never interpreted
    issued_at: int = 0
    signature: str = ""  # hex

    def unsigned_payload(self) -> dict:
        payload = asdict(self)
        payload.pop("signature")
        return payload

    @property
    def statement_id(self) -> str:
        digest = hashlib.sha256(_canonical(self.unsigned_payload())).hexdigest()
        return f"cl1key-{digest}"

    @property
    def curator_pseudonym(self) -> str:
        return pseudonym_for(self.curator) if self.curator else ""

    @property
    def successor_pseudonym(self) -> str:
        return pseudonym_for(self.successor) if self.successor else ""

    def sign_with(self, identity: Identity) -> "KeyStatement":
        self.curator = identity.public_key_hex
        if not self.issued_at:
            self.issued_at = int(time.time())
        self.signature = identity.sign(_canonical(self.unsigned_payload())).hex()
        return self

    def validate(self) -> bool:
        """Structural sanity of an untrusted statement (types/bounds),
        checked before the signature, like records and collections."""
        # isinstance first: an unhashable kind (list/dict from hostile
        # JSON) must be refused, not raise TypeError on the set lookup.
        if not isinstance(self.kind, str) or self.kind not in KNOWN_KINDS:
            return False
        if not is_hex(self.curator, 64) or not is_hex(self.signature, 128):
            return False
        if self.successor:
            if not is_hex(self.successor, 64) or self.successor == self.curator:
                return False
        elif self.kind == KIND_ROTATE:
            return False  # rotation without a successor is a revocation
        if not isinstance(self.reason, str) or len(self.reason) > MAX_REASON_LENGTH:
            return False
        return (
            isinstance(self.issued_at, int)
            and not isinstance(self.issued_at, bool)
            and 0 <= self.issued_at <= MAX_CREATED_AT
        )

    def verify(self) -> bool:
        if not self.validate():
            return False
        return verify_signature(
            self.curator, _canonical(self.unsigned_payload()),
            bytes.fromhex(self.signature),
        )

    def is_timely(self, now: int | None = None) -> bool:
        """Not future-dated beyond clock-skew allowance. Checked at
        ingest, not in verify(): a statement's signature stays valid
        forever, but a shelf only *learns* timely ones."""
        moment = int(time.time()) if now is None else now
        return self.issued_at <= moment + MAX_FUTURE_SKEW_SECONDS

    def accepts_material(self, created_at: object) -> bool:
        """May a shelf accept a record/collection this key signed at
        ``created_at``? Revocation refuses everything, whenever dated.
        Rotation accepts material dated up to the rotation and refuses
        later-dated material (which must come from the successor).
        ``created_at`` is signer-asserted — see the module docstring
        for the backdating limit."""
        if self.kind == KIND_REVOKE:
            return False
        return (
            isinstance(created_at, int)
            and not isinstance(created_at, bool)
            and created_at <= self.issued_at
        )

    def to_dict(self) -> dict:
        data = asdict(self)
        data["statement_id"] = self.statement_id
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "KeyStatement":
        fields = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**fields)


def supersedes(new: KeyStatement, held: KeyStatement | None) -> bool:
    """Does ``new`` replace the statement already held for its key?

    Revocation is terminal against rotation: a rotation never
    replaces a revocation, however fresh (whoever leaked the key
    must not rotate it back to life), and a revocation replaces a
    rotation however old (the old key is dead either way). Within
    one kind, the newest ``issued_at`` wins, so a curator can
    correct a successor or add one to a revocation; an equal or
    older replay changes nothing."""
    if held is None:
        return True
    if new.kind == KIND_REVOKE and held.kind == KIND_ROTATE:
        return True
    if new.kind == KIND_ROTATE and held.kind == KIND_REVOKE:
        return False
    return new.issued_at > held.issued_at


def revoke_statement(
    identity: Identity, *, successor: str = "", reason: str = "",
    issued_at: int = 0,
) -> KeyStatement:
    """Sign a revocation of ``identity``'s own key. Irreversible:
    shelves that learn it refuse and purge everything the key signed,
    and no later statement undoes it."""
    statement = KeyStatement(
        kind=KIND_REVOKE, successor=successor.lower(), reason=reason,
        issued_at=issued_at,
    )
    return statement.sign_with(identity)


def rotate_statement(
    identity: Identity, successor: str, *, reason: str = "",
    issued_at: int = 0,
) -> KeyStatement:
    """Sign a rotation from ``identity``'s key to ``successor`` (the
    full 64-hex public key of the new identity). Material the old
    key already signed stays welcome; new material must be signed
    by the successor."""
    statement = KeyStatement(
        kind=KIND_ROTATE, successor=successor.lower(), reason=reason,
        issued_at=issued_at,
    )
    return statement.sign_with(identity)
