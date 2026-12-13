"""Local curator trust list: whose catalog this shelf refuses.

Catalog records and collections are small, so sync replicates them
from everyone — which means one spammer with a fresh key can fill a
volunteer's catalog (and, through pinning, disk) with junk nobody
asked for, and until now the operator had no way to say "not from
you". The pinning policy can restrict *pinning* to chosen curators,
but the records themselves were still stored, searched, and
re-served to the next shelf.

A :class:`TrustList` is the operator's local blocklist of curator
public keys. A blocked curator's records and collections are refused
at every ingest path (sync, catalog bundles, direct adds), and
blocking purges the ones already held, so search and the reader stop
showing them and this shelf stops passing them on. Works already
pinned stay pinned — their bytes are hash-verified and may be worth
keeping; ``unpin`` prunes them individually.

Honest limits: the list is local to this shelf and blocks a *key*,
not a person. A spammer can mint a new key in seconds, so this stops
a known bad curator, not spam in general; a signed blocklist can be
shared by file (below), but adopting one is always an explicit,
previewed operator choice, and nothing here deletes a work other curators
described or that other shelves hold.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .statefile import loads_bounded_json
from .work import is_hex

# Bound for a trust list read back from disk: the operator's own file,
# but a corrupt or hostile one must not make the node allocate
# unboundedly. Oversized input is refused, not truncated — silently
# dropping entries would unblock curators the operator blocked.
MAX_BLOCKED_CURATORS = 10_000


def normalize_curator_key(value: object) -> str:
    """A curator public key as canonical lowercase hex, or ValueError.

    The pseudonym (``curator-<12 hex>``) is a hash prefix and cannot
    be reversed into the key, so only the full 64-hex public key is
    accepted — ``search`` and the reader's curator page show it.
    """
    if not isinstance(value, str):
        raise ValueError("curator key must be a string")
    key = value.strip().lower()
    if not is_hex(key, 64):
        raise ValueError(
            "curator key must be the full 64-hex public key "
            "(the curator-... pseudonym cannot be reversed into it; "
            "'search' and the reader's curator page show the key)"
        )
    return key


@dataclass
class TrustList:
    """Curator keys this shelf refuses catalog material from."""

    blocked: set = field(default_factory=set)

    def __post_init__(self) -> None:
        # The cap is checked on the raw input, before normalizing:
        # a file with millions of duplicate entries must be refused
        # without scanning them all first.
        if len(self.blocked) > MAX_BLOCKED_CURATORS:
            raise ValueError("too many blocked curators")
        self.blocked = {normalize_curator_key(key) for key in self.blocked}

    def is_blocked(self, curator: object) -> bool:
        return isinstance(curator, str) and curator.lower() in self.blocked

    def block(self, curator: str) -> bool:
        """Add a key. Returns True if it was not already blocked."""
        key = normalize_curator_key(curator)
        if key in self.blocked:
            return False
        if len(self.blocked) >= MAX_BLOCKED_CURATORS:
            raise ValueError("too many blocked curators")
        self.blocked.add(key)
        return True

    def unblock(self, curator: str) -> bool:
        """Remove a key. Returns True if it was blocked. Material
        purged when the key was blocked is not restored; the next
        sync or bundle import can bring it back."""
        key = normalize_curator_key(curator)
        if key not in self.blocked:
            return False
        self.blocked.discard(key)
        return True

    def to_dict(self) -> dict:
        return {"blocked": sorted(self.blocked)}

    @classmethod
    def from_dict(cls, data: object) -> "TrustList":
        if not isinstance(data, dict):
            raise ValueError("trust list must be a JSON object")
        unknown = set(data) - {"blocked"}
        if unknown:
            raise ValueError(f"unknown trust list fields: {sorted(unknown)}")
        blocked = data.get("blocked", [])
        if not isinstance(blocked, list):
            raise ValueError("trust list 'blocked' must be a list")
        if len(blocked) > MAX_BLOCKED_CURATORS:
            raise ValueError("too many blocked curators")
        # Iterate the list itself, never set(blocked) first: an
        # unhashable entry (a nested list from a damaged file) must
        # be a named ValueError the fail-closed loader reports, not
        # a TypeError traceback at startup.
        return cls(blocked=blocked)


# -- shared signed blocklists ---------------------------------------------
#
# A local blocklist helps one shelf. A *signed* blocklist lets an
# operator publish the keys they block so other operators can adopt
# the list — but adoption is always an explicit, previewed operator
# action. The signature proves only who published the list, never
# that its entries deserve blocking: a hostile list is a censorship
# tool if applied blindly, so nothing here auto-applies, gossips, or
# updates itself, and importing never blocks the importer's own key
# or the publisher's.

import json as _json
import time as _time

from .identity import verify_signature as _verify_signature

BLOCKLIST_FORMAT = "cypherlibrary-blocklist/1"
MAX_BLOCKLIST_BYTES = 2 * 1024 * 1024
MAX_BLOCKLIST_NAME = 120
MAX_BLOCKLIST_FUTURE_SKEW = 86_400


class BlocklistError(ValueError):
    """A shared blocklist file is malformed or unverifiable."""


def _canonical(payload: dict) -> bytes:
    return _json.dumps(payload, sort_keys=True, separators=(",", ":"),
                       ensure_ascii=False).encode("utf-8")


@dataclass(frozen=True)
class SignedBlocklist:
    publisher: str
    issued_at: int
    blocked: tuple
    name: str = ""
    signature: str = ""

    def unsigned_payload(self) -> dict:
        return {"format": BLOCKLIST_FORMAT, "publisher": self.publisher,
                "issued_at": self.issued_at, "name": self.name,
                "blocked": list(self.blocked)}

    def verify(self) -> bool:
        return (is_hex(self.signature, 128)
                and _verify_signature(self.publisher,
                                      _canonical(self.unsigned_payload()),
                                      bytes.fromhex(self.signature)))

    def to_dict(self) -> dict:
        return {**self.unsigned_payload(), "signature": self.signature}


def sign_blocklist(identity, blocked, name: str = "",
                   issued_at: int | None = None) -> SignedBlocklist:
    if not isinstance(name, str) or len(name) > MAX_BLOCKLIST_NAME:
        raise BlocklistError("blocklist name is too long")
    keys = tuple(sorted({normalize_curator_key(k) for k in blocked}))
    if len(keys) > MAX_BLOCKED_CURATORS:
        raise BlocklistError("too many blocked curators")
    unsigned = SignedBlocklist(
        publisher=identity.public_key_hex,
        issued_at=int(_time.time()) if issued_at is None else issued_at,
        blocked=keys, name=name)
    return SignedBlocklist(
        **{**unsigned.__dict__,
           "signature": identity.sign(
               _canonical(unsigned.unsigned_payload())).hex()})


def parse_blocklist(data: object, now: int | None = None) -> SignedBlocklist:
    """Parse and verify a shared blocklist (bytes, str, or dict).

    Hostile input: size capped before parsing, strict fields, every
    key full 64-hex and unique, future-dated lists refused, and the
    publisher signature must verify or the whole file is refused."""
    if isinstance(data, (bytes, bytearray)):
        if len(data) > MAX_BLOCKLIST_BYTES:
            raise BlocklistError("blocklist file is too large")
        try:
            data = bytes(data).decode("utf-8")
        except UnicodeDecodeError:
            raise BlocklistError("blocklist file is not UTF-8") from None
    if isinstance(data, str):
        if len(data.encode("utf-8")) > MAX_BLOCKLIST_BYTES:
            raise BlocklistError("blocklist file is too large")
        try:
            data = loads_bounded_json(data)
        except ValueError:
            raise BlocklistError("blocklist file is not valid JSON") from None
    if not isinstance(data, dict):
        raise BlocklistError("blocklist must be a JSON object")
    unknown = set(data) - {"format", "publisher", "issued_at", "name",
                           "blocked", "signature"}
    if unknown:
        raise BlocklistError(f"unknown blocklist fields: {sorted(unknown)}")
    if data.get("format") != BLOCKLIST_FORMAT:
        raise BlocklistError("not a cypherlibrary-blocklist/1 file")
    try:
        publisher = normalize_curator_key(data.get("publisher"))
    except ValueError:
        raise BlocklistError("blocklist publisher is not a curator key") from None
    issued_at = data.get("issued_at")
    if (not isinstance(issued_at, int) or isinstance(issued_at, bool)
            or issued_at < 0):
        raise BlocklistError("blocklist issued_at must be a timestamp")
    current = int(_time.time()) if now is None else now
    if issued_at > current + MAX_BLOCKLIST_FUTURE_SKEW:
        raise BlocklistError("blocklist is future-dated; refusing it")
    name = data.get("name", "")
    if not isinstance(name, str) or len(name) > MAX_BLOCKLIST_NAME:
        raise BlocklistError("blocklist name is invalid")
    raw_blocked = data.get("blocked")
    if not isinstance(raw_blocked, list):
        raise BlocklistError("blocklist 'blocked' must be a list")
    if len(raw_blocked) > MAX_BLOCKED_CURATORS:
        raise BlocklistError("too many blocked curators")
    try:
        keys = [normalize_curator_key(k) for k in raw_blocked]
    except ValueError:
        raise BlocklistError(
            "every blocked entry must be a full 64-hex curator key") from None
    if len(set(keys)) != len(keys):
        raise BlocklistError("blocklist contains duplicate keys")
    signature = data.get("signature")
    if not isinstance(signature, str) or not is_hex(signature.lower(), 128):
        raise BlocklistError("blocklist signature is invalid")
    blocklist = SignedBlocklist(publisher=publisher, issued_at=issued_at,
                                blocked=tuple(sorted(keys)), name=name,
                                signature=signature.lower())
    if not blocklist.verify():
        raise BlocklistError(
            "blocklist signature does not verify; refusing the whole file")
    return blocklist
