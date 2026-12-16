"""Signed notes: comments and reviews bound to a work.

A note is a small signed record about one work, identified by the
work's content hash. It is signed with the same curator key that
signs catalog records and collections, so a reader can see *who*
wrote it (a pseudonym derived from the key), follow or block that
key, and verify the text was not altered on its way between
shelves. There is no central moderation: each shelf decides whose
notes it keeps and shows, exactly as it decides whose catalog
records to accept. Identity is the key — a person who mints a new
key starts with a new pseudonym and no history.

Notes replicate like catalog records (sync and catalog bundles),
under the same fresh-key and per-curator budgets, plus per-work
caps in the node: a signature proves who signed a note, not that
a work needs ten thousand of them from one key.
"""

from __future__ import annotations

import secrets
import time
from dataclasses import asdict, dataclass

from .catalog import MAX_CREATED_AT, _canonical, _record_id, _text, _visible
from .identity import Identity, pseudonym_for, verify_signature
from .work import is_hex, is_valid_work_id

NOTE_KINDS = ("comment", "review")
MAX_NOTE_TEXT = 5_000


def is_valid_note_id(value: object) -> bool:
    return (isinstance(value, str) and value.startswith("cl1note-")
            and is_hex(value.removeprefix("cl1note-"), 64))


@dataclass
class SignedNote:
    """A signed comment or review about one work.

    ``kind`` is ``comment`` or ``review``; a review may carry a
    ``rating`` of 1-5, a comment may not. ``created_at`` is claimed
    by the signer, not proven — shelves order notes by it but no
    rule depends on it being true. ``nonce`` makes two identical
    notes by the same key in the same second distinct records.
    """

    work_id: str
    text: str
    kind: str = "comment"
    rating: int | None = None
    curator: str = ""  # public key hex of the signer
    created_at: int = 0
    nonce: str = ""
    signature: str = ""  # hex

    def unsigned_payload(self) -> dict:
        payload = asdict(self)
        payload.pop("signature")
        return payload

    @property
    def note_id(self) -> str:
        return _record_id("cl1note", self.unsigned_payload())

    @property
    def curator_pseudonym(self) -> str:
        return pseudonym_for(self.curator) if self.curator else ""

    def sign_with(self, identity: Identity) -> "SignedNote":
        self.curator = identity.public_key_hex
        if not self.created_at:
            self.created_at = int(time.time())
        if not self.nonce:
            self.nonce = secrets.token_hex(16)
        self.signature = identity.sign(
            _canonical(self.unsigned_payload())).hex()
        return self

    def validate(self) -> bool:
        """Structural sanity of an untrusted note (types and bounds).

        Refused even when the signature is valid: every accepting
        shelf stores, replicates, and renders the text, so control
        and direction-override characters are refused at ingest,
        as with catalog fields.
        """
        if not is_valid_work_id(self.work_id):
            return False
        if self.kind not in NOTE_KINDS:
            return False
        if not _text(self.text, MAX_NOTE_TEXT, multiline=True) \
                or not _visible(self.text):
            return False
        if self.rating is not None:
            if self.kind != "review":
                return False
            if not isinstance(self.rating, int) \
                    or isinstance(self.rating, bool) \
                    or not 1 <= self.rating <= 5:
                return False
        if not is_hex(self.curator, 64) \
                or not is_hex(self.signature, 128) \
                or not is_hex(self.nonce, 32):
            return False
        return isinstance(self.created_at, int) \
            and not isinstance(self.created_at, bool) \
            and 0 <= self.created_at <= MAX_CREATED_AT

    def verify(self) -> bool:
        if not self.validate():
            return False
        return verify_signature(
            self.curator,
            _canonical(self.unsigned_payload()),
            bytes.fromhex(self.signature))

    def to_dict(self) -> dict:
        data = asdict(self)
        data["note_id"] = self.note_id
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "SignedNote":
        fields = {k: v for k, v in data.items()
                  if k in cls.__dataclass_fields__}
        return cls(**fields)
