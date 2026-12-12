"""Peer discovery: signed, expiring announcements and directories.

Until now a node could only sync from a URL somebody handed it. That
is the difference between a mechanism and a network: volunteers must be
able to *find* each other without a central registry anyone can seize,
block, or quietly edit.

Two signed objects, no registry:

- A **peer announcement** is a node saying, under its own key, "I am
  reachable at these addresses until this time." It is self-signed, so
  nobody can announce somebody else's shelf at an address of their
  choosing, and it expires, so a dead or moved node does not haunt
  peer lists forever. A newer announcement from the same key replaces
  an older one; an older one never replaces a newer one, so replaying
  a stale announcement cannot roll a node back to an old address.
- A **peer directory** is anyone's signed list of announcements: a
  reading-room noticeboard. Readers and nodes choose which directories
  to trust, exactly as they choose which curators to follow. A
  directory publisher can omit or include, but cannot forge an entry —
  every announcement inside still has to verify under its own key and
  still has to be fresh.

Discovery is not trust and not an instruction to connect. Learning an
announcement never makes a node dial it; syncing from known peers is an
explicit operator action, and by default it refuses loopback, private,
and other non-public literal addresses, so a hostile announcement
cannot turn a volunteer node into a probe of its own local network
(see ``Node.sync_from_known_peers``). Announcing is also a choice: a
node that never announces is simply not discoverable this way, and an
announced address is public information — it says where a shelf lives.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import time
from dataclasses import asdict, dataclass, field
from urllib.parse import urlparse

from .identity import Identity, pseudonym_for, verify_signature
from .work import is_hex

MAX_PEER_NAME = 200
MAX_ADDRESSES = 8
MAX_ADDRESS_LENGTH = 500
MAX_DIRECTORY_NAME = 500
MAX_DIRECTORY_ENTRIES = 1_000
MAX_ANNOUNCEMENT_LIFETIME = 30 * 24 * 3600  # 30 days; re-announce to stay listed
DEFAULT_ANNOUNCEMENT_LIFETIME = 7 * 24 * 3600
MAX_CLOCK_SKEW = 3600  # an announcement may be dated at most 1h ahead
MAX_CREATED_AT = 4_102_444_800  # 2100-01-01 UTC


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _canonical(payload: dict) -> bytes:
    return json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def is_valid_peer_address(address: object) -> bool:
    """A peer address is an http(s) base URL with a host and nothing
    that could confuse a client: no embedded credentials (they would
    leak to whoever copies the announcement, and invite look-alike
    URLs), no fragment, no whitespace or control characters."""
    if not isinstance(address, str) or not address:
        return False
    if len(address) > MAX_ADDRESS_LENGTH:
        return False
    if any(ord(char) <= 0x20 or ord(char) == 0x7F for char in address):
        return False
    try:
        parsed = urlparse(address)
        port = parsed.port  # raises ValueError on a malformed port
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https"):
        return False
    if not parsed.hostname or parsed.username or parsed.password:
        return False
    if parsed.fragment:
        return False
    return port is None or 1 <= port <= 65535


def is_public_address(address: str) -> bool:
    """True unless the address is a loopback/private/reserved literal
    IP or a local hostname. Hostnames are not resolved here (that would
    make validation depend on DNS), so a public name that resolves to
    a private address is a known limit, documented in the threat
    model; literal-address probing is refused by default."""
    hostname = urlparse(address).hostname or ""
    if hostname in ("localhost",) or hostname.endswith((".localhost", ".local", ".internal")):
        return False
    try:
        ip = ipaddress.ip_address(hostname)
    except ValueError:
        return True  # a DNS name; resolution is the operator's risk to see
    return ip.is_global


@dataclass
class PeerAnnouncement:
    """A node announcing its own reachable addresses, signed by its
    own key and expiring. ``node_key`` is the public key hex; the
    pseudonym derived from it is stable across address changes."""

    name: str
    addresses: list[str] = field(default_factory=list)
    node_key: str = ""
    created_at: int = 0
    expires_at: int = 0
    signature: str = ""

    def unsigned_payload(self) -> dict:
        payload = asdict(self)
        payload.pop("signature")
        return payload

    @property
    def announcement_id(self) -> str:
        digest = hashlib.sha256(_canonical(self.unsigned_payload())).hexdigest()
        return f"cl1peer-{digest}"

    @property
    def pseudonym(self) -> str:
        return pseudonym_for(self.node_key) if self.node_key else ""

    def sign_with(
        self, identity: Identity, lifetime: int = DEFAULT_ANNOUNCEMENT_LIFETIME
    ) -> "PeerAnnouncement":
        self.node_key = identity.public_key_hex
        if not self.created_at:
            self.created_at = int(time.time())
        if not self.expires_at:
            self.expires_at = self.created_at + lifetime
        self.signature = identity.sign(_canonical(self.unsigned_payload())).hex()
        return self

    def validate(self) -> bool:
        """Structural sanity of an untrusted announcement."""
        if not isinstance(self.name, str) or not self.name.strip():
            return False
        if len(self.name) > MAX_PEER_NAME:
            return False
        if not isinstance(self.addresses, list):
            return False
        if not 1 <= len(self.addresses) <= MAX_ADDRESSES:
            return False
        if not all(is_valid_peer_address(address) for address in self.addresses):
            return False
        if len(set(self.addresses)) != len(self.addresses):
            return False
        if not is_hex(self.node_key, 64) or not is_hex(self.signature, 128):
            return False
        if not _is_int(self.created_at) or not 0 <= self.created_at <= MAX_CREATED_AT:
            return False
        if not _is_int(self.expires_at):
            return False
        lifetime = self.expires_at - self.created_at
        return 0 < lifetime <= MAX_ANNOUNCEMENT_LIFETIME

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
        (a future-dated announcement would otherwise win every
        replace-if-newer comparison for as long as it claims)."""
        moment = int(time.time()) if now is None else now
        return self.created_at <= moment + MAX_CLOCK_SKEW and moment < self.expires_at

    def to_dict(self) -> dict:
        data = asdict(self)
        data["announcement_id"] = self.announcement_id
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "PeerAnnouncement":
        fields = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**fields)


def announce(
    identity: Identity,
    name: str,
    addresses: list[str],
    lifetime: int = DEFAULT_ANNOUNCEMENT_LIFETIME,
) -> PeerAnnouncement:
    """Build and sign an announcement for one's own node."""
    announcement = PeerAnnouncement(name=name, addresses=list(addresses))
    return announcement.sign_with(identity, lifetime=lifetime)


@dataclass
class PeerDirectory:
    """A signed list of peer announcements, published by anyone and
    chosen by whoever reads it. The publisher's signature covers the
    exact list, so entries cannot be slipped into somebody else's
    directory; each entry must still verify on its own."""

    name: str
    announcements: list[dict] = field(default_factory=list)
    publisher: str = ""
    created_at: int = 0
    signature: str = ""

    def unsigned_payload(self) -> dict:
        payload = asdict(self)
        payload.pop("signature")
        return payload

    @property
    def directory_id(self) -> str:
        digest = hashlib.sha256(_canonical(self.unsigned_payload())).hexdigest()
        return f"cl1dir-{digest}"

    @property
    def publisher_pseudonym(self) -> str:
        return pseudonym_for(self.publisher) if self.publisher else ""

    def sign_with(self, identity: Identity) -> "PeerDirectory":
        self.publisher = identity.public_key_hex
        if not self.created_at:
            self.created_at = int(time.time())
        self.signature = identity.sign(_canonical(self.unsigned_payload())).hex()
        return self

    def validate(self) -> bool:
        if not isinstance(self.name, str) or not self.name.strip():
            return False
        if len(self.name) > MAX_DIRECTORY_NAME:
            return False
        if not isinstance(self.announcements, list):
            return False
        if len(self.announcements) > MAX_DIRECTORY_ENTRIES:
            return False
        if not all(isinstance(entry, dict) for entry in self.announcements):
            return False
        if not is_hex(self.publisher, 64) or not is_hex(self.signature, 128):
            return False
        return _is_int(self.created_at) and 0 <= self.created_at <= MAX_CREATED_AT

    def verify(self) -> bool:
        if not self.validate():
            return False
        return verify_signature(
            self.publisher,
            _canonical(self.unsigned_payload()),
            bytes.fromhex(self.signature),
        )

    def entries(self, now: int | None = None) -> list[PeerAnnouncement]:
        """The announcements in this directory that verify under their
        own keys and are still fresh, newest per node key. A directory
        whose own signature fails yields nothing at all."""
        if not self.verify():
            return []
        newest: dict[str, PeerAnnouncement] = {}
        for data in self.announcements:
            announcement = PeerAnnouncement.from_dict(data)
            if not announcement.verify() or not announcement.is_fresh(now):
                continue
            held = newest.get(announcement.node_key)
            if held is None or announcement.created_at > held.created_at:
                newest[announcement.node_key] = announcement
        return list(newest.values())

    def to_dict(self) -> dict:
        data = asdict(self)
        data["directory_id"] = self.directory_id
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "PeerDirectory":
        fields = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**fields)


def publish_directory(
    identity: Identity, name: str, announcements: list[PeerAnnouncement]
) -> PeerDirectory:
    directory = PeerDirectory(
        name=name, announcements=[a.to_dict() for a in announcements]
    )
    return directory.sign_with(identity)
