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
from .statefile import JsonNestingError, loads_bounded_json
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
    if not parsed.hostname.isascii():
        # The HTTP stack cannot dial a raw Unicode hostname; an
        # internationalised name travels in its punycode spelling.
        return False
    if parsed.fragment:
        return False
    return port is None or 1 <= port <= 65535


def _numeric_part(part: str) -> int | None:
    """One inet_aton-style address part (decimal, ``0x`` hex, or
    leading-zero octal), or None when the part is not numeric in any
    of those spellings. A part too long to name an IPv4 value still
    counts as numeric — it is out of range, not a DNS label."""
    if not part or len(part) > 12:
        return None
    lowered = part.lower()
    try:
        if lowered.startswith("0x"):
            digits = lowered[2:]
            if digits and all(c in "0123456789abcdef" for c in digits):
                return int(digits, 16)
            return None
        if not part.isdigit():
            return None
        if len(part) > 1 and part.startswith("0"):
            if all(c in "01234567" for c in part):
                return int(part, 8)
            return None  # "08" is not octal and not a DNS label either
        return int(part, 10)
    except ValueError:
        return None


def _host_literal(hostname: str) -> tuple[object | None, bool]:
    """Judge a hostname without resolving it.

    Returns ``(ip, numeric)``: the literal IP the hostname names, if
    any, and whether it is numeric-looking at all. The resolver
    accepts far more spellings than dotted-quad — ``127.1``, the
    single integer ``2130706433``, hex ``0x7f000001``, octal
    ``0177.0.0.1`` — and percent-encoded hostnames are decoded by
    the HTTP stack, so every spelling is judged by the address it
    names. A numeric-looking host that names no valid address fails
    closed: no legitimate DNS name ends in a numeric label."""
    host = hostname.lower().rstrip(".")
    try:
        return ipaddress.ip_address(host), True
    except ValueError:
        pass
    if not host.isascii():
        # IDNA maps fullwidth digits and ideographic dots onto the
        # ASCII spelling (１２７。0。0。1 is 127.0.0.1); judge the
        # mapped name, not the raw one.
        try:
            host = host.encode("idna").decode("ascii").rstrip(".")
        except (UnicodeError, ValueError):
            return None, True
        try:
            return ipaddress.ip_address(host), True
        except ValueError:
            pass
    if "%" in host:
        # Percent-encoding is decoded before dialing ("%31%32%37.0.0.1"
        # reaches 127.0.0.1) and is never part of a real DNS name.
        return None, True
    parts = host.split(".")
    if not 1 <= len(parts) <= 4:
        return None, False
    values = [_numeric_part(part) for part in parts]
    if any(value is None for value in values):
        # Numeric-looking only when every label is a digit string or
        # a 0x-hex string; "08.0.0.1" and friends still fail closed
        # via this branch, while "abc123.example" stays a DNS name.
        def numeric_label(part: str) -> bool:
            lowered = part.lower()
            if lowered.startswith("0x"):
                return len(lowered) > 2 and all(
                    c in "0123456789abcdef" for c in lowered[2:])
            return part.isdigit()

        return None, all(numeric_label(part) for part in parts)
    # inet_aton widths: leading parts are single bytes, the last
    # part fills every remaining byte.
    if any(value > 255 for value in values[:-1]):
        return None, True
    last_bits = 8 * (5 - len(values))
    if values[-1] >= 1 << last_bits:
        return None, True
    packed = 0
    for value in values[:-1]:
        packed = (packed << 8) | value
    packed = (packed << last_bits) | values[-1]
    return ipaddress.IPv4Address(packed), True


def literal_ip_for_host(hostname: str):
    """The literal IP a hostname names in any spelling the resolver
    accepts, or None for a DNS name (or a numeric-looking host that
    names no valid address — see :func:`is_public_address`)."""
    return _host_literal(hostname)[0]


def is_local_hostname(hostname: str) -> bool:
    """``localhost`` and the local suffixes, trailing dot included:
    ``localhost.`` is the same name to the resolver."""
    host = hostname.lower().rstrip(".")
    if not host.isascii():
        try:
            host = host.encode("idna").decode("ascii").rstrip(".")
        except (UnicodeError, ValueError):
            return False
    return host == "localhost" or host.endswith(
        (".localhost", ".local", ".internal"))


def is_public_address(address: str) -> bool:
    """True unless the address is a loopback/private/reserved literal
    IP or a local hostname. Hostnames are not resolved here (that would
    make validation depend on DNS), so a public name that resolves to
    a private address is a known limit, documented in the threat
    model; literal-address probing is refused by default — in every
    spelling the resolver accepts, not only dotted-quad."""
    hostname = urlparse(address).hostname or ""
    if is_local_hostname(hostname):
        return False
    ip, numeric = _host_literal(hostname)
    if ip is None:
        # A DNS name; resolution is the operator's risk to see. A
        # numeric-looking host that named no valid address is not a
        # DNS name and fails closed.
        return not numeric
    # is_global alone is not enough: multicast addresses report
    # is_global in the standard library, and no shelf lives at one.
    return ip.is_global and not ip.is_multicast and not ip.is_unspecified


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
        # The name reaches terminals (the 'peers' listing) and is
        # signed, so it cannot be sanitized without breaking the
        # signature: a name carrying escape sequences or bidi
        # controls that could repaint the operator's screen makes
        # the whole announcement invalid, wherever it arrives from.
        if any(not char.isprintable() for char in self.name):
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
        whose own signature fails yields nothing at all.

        Cheap refusals come before signature verification, as on the
        other signed-object intake paths: an expired or future-dated
        entry is refused unverified, and per node key only the newest
        fresh entry is verified first — once it verifies, every older
        entry for that key is a duplicate whatever its signature says,
        so a directory padded with stale or forged copies costs one
        verification per key, not one per entry. A forged newest entry
        still falls through to the next-newest, exactly as before."""
        if not self.verify():
            return []
        groups: dict[str, list[PeerAnnouncement]] = {}
        for data in self.announcements:
            announcement = PeerAnnouncement.from_dict(data)
            if not announcement.validate() \
                    or not announcement.is_fresh(now):
                continue
            groups.setdefault(announcement.node_key, []).append(announcement)
        newest: list[PeerAnnouncement] = []
        for group in groups.values():
            group.sort(key=lambda a: a.created_at, reverse=True)
            for announcement in group:
                if announcement.verify():
                    newest.append(announcement)
                    break
        return newest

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


# -- directory files -------------------------------------------------------
#
# A directory a volunteer can actually hand to another volunteer: one
# JSON file, carried by hand, posted anywhere, or attached to a
# message. This is the bootstrap path for a shelf that knows nobody
# yet — before it, directories existed in the library but no CLI
# operator could publish or read one, so discovery still started
# with "somebody hands you a URL".
#
# The file is hostile input, like a bundle: size-capped before
# parsing, the publisher's signature must verify or the whole file
# is refused (entries slipped into somebody else's noticeboard learn
# nothing), and every entry still has to verify under its own node
# key and be fresh. Importing learns announcements; it dials
# nothing — ``sync-known`` stays the explicit operator action, with
# its refusal of non-public literal addresses, so a directory full
# of LAN addresses cannot probe the importer's network by itself.

DIRECTORY_FORMAT = "cypherlibrary-peer-directory/1"

# 1,000 entries (MAX_DIRECTORY_ENTRIES) of a few hundred bytes each
# fit well inside this; the cap exists so a giant file is refused
# before it is loaded whole, not to squeeze honest directories.
MAX_DIRECTORY_BYTES = 4 * 1024**2


class DirectoryError(ValueError):
    """The file is not a readable peer directory at all.

    Individual bad entries inside a readable, correctly signed
    directory are counted in the import report instead of raising:
    one forged or expired entry must not block the honest rest.
    """


@dataclass
class DirectoryImportReport:
    """What an import learned and what it refused, and why."""

    directory: PeerDirectory
    entries: int = 0  # announcements listed in the file
    learned: int = 0  # stored (new, or newer than the one held)
    # Not newer than the announcement already held for that key, or
    # a new key while the known-peer cap is full. Counted without
    # verifying: such an entry could not be learned whatever its
    # signature says, so a forged one lands here too, not in
    # ``rejected``.
    already_known: int = 0
    # Structure invalid, or the newest learnable entry for its key
    # and its signature did not verify.
    rejected: int = 0
    # Expired or future-dated, refused before verification: a
    # forged-and-expired entry counts here, not in ``rejected``.
    expired: int = 0
    # Older than the entry that won (or would have won) for its node
    # key, counted without verifying, forged or not.
    duplicates: int = 0

    def __str__(self) -> str:
        return (
            f"{self.learned} learned, {self.already_known} already known, "
            f"{self.rejected} rejected, {self.expired} expired, "
            f"{self.duplicates} duplicates "
            f"(of {self.entries} listed)"
        )


def serialize_directory(directory: PeerDirectory) -> bytes:
    """Directory to file bytes. The wrapper names the format so a
    directory file is never mistaken for a catalog bundle or a fetch
    list; it carries no keys and nothing beyond the signed
    directory itself."""
    payload = {"format": DIRECTORY_FORMAT, "directory": directory.to_dict()}
    return (json.dumps(payload, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def parse_directory(data: bytes, now: int | None = None) -> PeerDirectory:
    """Parse and authenticate a directory file, or raise
    ``DirectoryError``. Authentication is the publisher's signature
    over the exact list; entries are *not* trusted yet — each is
    verified again on import. A directory dated implausibly far in
    the future is refused whole: its publisher's clock (or honesty)
    cannot be relied on for the freshness of anything in it."""
    if len(data) > MAX_DIRECTORY_BYTES:
        raise DirectoryError(
            f"directory file is {len(data)} bytes; the cap is "
            f"{MAX_DIRECTORY_BYTES}"
        )
    try:
        payload = loads_bounded_json(data)
    except (UnicodeDecodeError, json.JSONDecodeError,
            JsonNestingError) as error:
        raise DirectoryError(f"not readable JSON: {error}") from error
    if not isinstance(payload, dict):
        raise DirectoryError("directory file must be a JSON object")
    if payload.get("format") != DIRECTORY_FORMAT:
        raise DirectoryError(
            f"format must be {DIRECTORY_FORMAT!r}, "
            f"got {payload.get('format')!r}"
        )
    raw = payload.get("directory")
    if not isinstance(raw, dict):
        raise DirectoryError("directory file carries no directory object")
    directory = PeerDirectory.from_dict(raw)
    if not directory.verify():
        raise DirectoryError(
            "publisher signature does not verify; refusing the whole "
            "file (entries may have been slipped into somebody "
            "else's directory)"
        )
    moment = int(time.time()) if now is None else now
    if directory.created_at > moment + MAX_CLOCK_SKEW:
        raise DirectoryError(
            "directory is dated in the future; refusing it until its "
            "publisher's clock agrees with yours"
        )
    return directory


def import_directory(node, data: bytes, now: int | None = None) -> DirectoryImportReport:
    """Learn a directory file's announcements into ``node``.

    Learns only: nothing is dialed, synced, or pinned. The newest
    valid, fresh entry per node key wins; everything else is counted
    in the report with its reason, so an operator can see whether a
    directory was stale, padded with forgeries, or simply already
    known. Entries that cannot be learned regardless of signature
    (expired, older than the winner, not newer than held, new key
    over the known-peer cap) are counted without being verified, so
    a forged entry in one of those positions counts under that
    reason, not as rejected. Unknown fields anywhere in the file —
    including anything claiming to be a key — are ignored, never
    stored.
    """
    directory = parse_directory(data, now=now)
    report = DirectoryImportReport(
        directory=directory, entries=len(directory.announcements)
    )
    # Cheap refusals before signature verification, as on the other
    # signed-object intake paths. Structure and freshness are judged
    # first; then, per node key, only entries that could actually be
    # learned are verified, newest first, until one verifies. An
    # entry that is expired, older than the winner for its key, not
    # newer than the announcement already held (replay cannot roll a
    # peer back), or a new key while the known-peer cap is full
    # cannot be learned whatever its signature says, so verifying it
    # would only let a padded directory spend this shelf's time. The
    # counts say so honestly: such entries are counted expired /
    # duplicates / already_known without their signatures being
    # checked, so a forged entry in one of those positions is no
    # longer counted rejected. Anything learned still verifies.
    from .node import MAX_KNOWN_PEERS

    held_peers = getattr(node, "peers", None)
    if not isinstance(held_peers, dict):
        held_peers = {}
    slots = max(0, MAX_KNOWN_PEERS - len(held_peers))
    groups: dict[str, list[PeerAnnouncement]] = {}
    for entry in directory.announcements:
        announcement = PeerAnnouncement.from_dict(entry)
        if not announcement.validate():
            report.rejected += 1
        elif not announcement.is_fresh(now):
            report.expired += 1
        else:
            groups.setdefault(announcement.node_key, []).append(announcement)
    for node_key, group in groups.items():
        group.sort(key=lambda a: a.created_at, reverse=True)
        held = held_peers.get(node_key)
        if held is None and slots == 0:
            report.already_known += 1
            report.duplicates += len(group) - 1
            continue
        held_at = held.created_at if held is not None \
            and _is_int(held.created_at) else None
        newer = [a for a in group
                 if held_at is None or a.created_at > held_at]
        stale = len(group) - len(newer)
        chosen = None
        for index, announcement in enumerate(newer):
            if announcement.verify():
                chosen = announcement
                report.duplicates += len(newer) - index - 1
                break
            report.rejected += 1
        if chosen is None:
            if stale:
                # Nothing learnable verified; the newest entry that
                # is not newer than held counts already_known and
                # the rest duplicates, unverified (see above).
                report.already_known += 1
                report.duplicates += stale - 1
            continue
        report.duplicates += stale
        if node.add_peer_announcement(
                chosen, now=now, save=False, _preverified=True):
            report.learned += 1
            if held is None:
                slots -= 1
        else:
            report.already_known += 1
    if report.learned:
        node._save()
    return report
