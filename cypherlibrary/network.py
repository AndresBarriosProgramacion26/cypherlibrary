"""Automatic network connection for the reader: opt-in, ownerless.

Until now the installed reader was a local shelf: the peer engine
(signed announcements, gossip sync over HTTP, verification of every
record and chunk) existed, but only an operator with a terminal ever
ran ``serve`` / ``sync-known``. This module is the missing layer a
common reader can switch on from the reader itself ("Conectar à
rede"), and it is off until that person switches it on:

- **Off by default, and off means zero network.** The choice is
  persisted in ``network.json`` in the data directory; a missing,
  corrupt, or malformed file means off, never on. Nothing here runs
  — no socket, no announcement, no key file — until the reader
  explicitly enables it, and an update never enables it.
- **On means: serve, announce, discover, sync, repeat.** The shelf
  serves its catalog and held chunks read-only over HTTP (the same
  :meth:`Node.handle_get` answers and rate limits as ``serve``,
  with tighter budgets and a connection cap), announces itself with
  a signed, expiring peer announcement under a separate node key
  (never the curator key), discovers other shelves, and syncs the
  catalog periodically from several peers in rotation.
- **The mesh is transitive gossip.** A round syncs with several
  known/discovered peers (not literally everyone — that does not
  scale), and the catalog learned from one peer — including
  third-party records that peer only knows from *its* catalog — is
  re-served to the next peers, under the same blocklist, trust,
  fresh-curator deferral, and anti-spam budgets as any sync. So the
  catalog converges among online shelves with no central node:
  A publishes, B syncs with A, A goes offline, C syncs only with B
  and still learns A's work — and downloads it verified when B
  pinned the blocks. Catalog convergence does not conjure content:
  bytes download from whoever is online holding them, and a work
  whose holders are all offline waits in the catalog until one
  returns.
- **Discovery has no owner.** Three replaceable paths, none
  indispensable, no account, no server of ours: (1) a public
  distributed hash table (the widely deployed KRPC protocol) under
  a fixed info-hash for this network — the entry-point addresses in
  the default configuration are mere routing hints, user-replaceable
  in ``network.json``, and the table itself is kept by its
  participants, not by any one of them; (2) gossip — every shelf
  synced with introduces the shelves it knows (``/peers``), each
  announcement still verified under its own key; (3) manual paths —
  a peer address somebody handed you, a meeting-point address (a
  shelf, or a signed directory file at a URL), or a directory /
  invite file imported in the reader. If every entry point vanished
  tomorrow, paths (2) and (3) would still connect shelves that know
  one address between them.
- **Catalog syncs; heavy content does not flood in.** An automatic
  round fetches chunks only for followed curators, for works the
  operator's pinning policy selects, and for preservation pledges.
  Everything else arrives as catalog records marked available on
  the network and downloads on demand — verified chunk by chunk,
  resumable from the pending state a partial fetch leaves — when
  the reader clicks to read or download it. Per-round budgets
  (new curators, items, fetched bytes) and a cumulative network
  download cap bound what a hostile or merely huge peer can make
  this shelf store.
- **Reachability is attempted, never promised.** On connect, the
  service asks the home router to forward the shelf port (UPnP,
  then NAT-PMP, then PCP — the existing ``portmap.py`` paths, each
  a bounded lease) when the reader left that option on, and
  announces the public address that results. Behind carrier-grade
  NAT no home-router mapping helps: such a shelf still pulls the
  catalog and downloads from reachable peers, but peers cannot pull
  from it until a relay or hole punching carries it (the operator
  paths in ``relay.py`` / ``punchtransport.py`` remain). The status
  page says which situation this shelf is in, in plain words.

Privacy, stated before the switch: a connected shelf is visible to
other nodes, its IP address is visible to peers and to the
discovery table's participants, its catalog and held works are
served to whoever asks within the rate limits, and no account or
personal data is involved — the node key is a pseudonym generated
on this machine. Local paths and reading state are never served:
the shelf answers only the five read-only protocol paths.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import math
import secrets
import socket
import threading
import time
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

from .identity import Identity, load_or_create_identity_file
from .peers import (
    MAX_DIRECTORY_BYTES,
    PeerAnnouncement,
    import_directory,
    is_local_hostname,
    is_public_address,
    is_valid_peer_address,
    literal_ip_for_host,
    publish_directory,
    serialize_directory,
)
from .statefile import loads_bounded_json, write_state_text

SETTINGS_FILENAME = "network.json"
SETTINGS_FORMAT = "cypherlibrary-network/1"
MAX_SETTINGS_BYTES = 256 * 1024

DEFAULT_SERVE_PORT = 8788
DEFAULT_SYNC_INTERVAL_SECONDS = 600  # 10 minutes between rounds
MIN_SYNC_INTERVAL_SECONDS = 60
MAX_SYNC_INTERVAL_SECONDS = 24 * 3600
# Peers per automatic round, in rotation over the candidate list:
# several shelves each round is what makes the mesh converge
# transitively; a cap is what keeps a large peer list from turning
# every round into a full-catalog download from everybody.
MAX_PEERS_PER_ROUND = 12
SYNC_BATCH_PEERS = 4
MAX_MANUAL_PEERS = 32
MAX_MEETING_POINTS = 16
MAX_DISCOVERED_PEERS = 64
MAX_ENTRY_POINTS = 16
# Automatic-round budgets: tighter than an operator's explicit sync.
# A fresh shelf still bootstraps a real commons in a few rounds
# (deferred material is counted and arrives next round), while one
# hostile peer cannot move the catalog by more than this per round.
ROUND_MAX_NEW_CURATORS = 64
ROUND_MAX_NEW_CURATOR_ITEMS = 2_000
ROUND_MAX_ITEMS_PER_CURATOR = 2_000
ROUND_MAX_FETCH_BYTES = 256 * 1024**2
# Cumulative cap on bytes the network may make this shelf download
# (automatic rounds and on-demand fetches together), until the
# reader raises it on the network page. 0 means no cumulative cap.
DEFAULT_DOWNLOAD_CAP_BYTES = 5 * 1024**3
# Serving budgets for a home shelf: enough for several peers to sync
# and download at once, far below handing one stranger the uplink.
SERVE_MAX_CONCURRENT = 16
ANNOUNCE_LIFETIME_SECONDS = 24 * 3600
# The discovery table key for this network. Anyone may announce
# under it; that is fine — a discovered address is only ever a
# candidate to sync from, and everything synced is verified.
NETWORK_INFO_HASH = hashlib.sha1(
    b"cypherlibrary-shelf-network-v1").digest()
# Public entry points into the distributed discovery table: routing
# hints only, replaceable in network.json, none indispensable (see
# the module docstring). Addresses, not endorsements.
DEFAULT_ENTRY_POINTS = (
    "router.bittorrent.com:6881",
    "dht.transmissionbt.com:6881",
    "router.utorrent.com:6881",
)


class NetworkError(ValueError):
    """A network action was refused or could not complete.

    Messages are reader-facing source strings (the reader translates
    them); they never carry a local path or a peer's raw error.
    """


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _checked_address_list(value: object, cap: int) -> list[str]:
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for item in value[:cap]:
        if is_valid_peer_address(item):
            address = item.rstrip("/")
            if address not in out:
                out.append(address)
    return out


def _checked_entry_points(value: object) -> list[str]:
    if not isinstance(value, list):
        return list(DEFAULT_ENTRY_POINTS)
    out: list[str] = []
    for item in value[:MAX_ENTRY_POINTS]:
        if isinstance(item, str) and _parse_host_port(item) is not None:
            if item not in out:
                out.append(item)
    return out


def _parse_host_port(text: object) -> tuple[str, int] | None:
    if not isinstance(text, str) or not text or len(text) > 300:
        return None
    if any(ord(c) <= 0x20 or ord(c) == 0x7F for c in text):
        return None
    host, sep, port_text = text.rpartition(":")
    if not sep or not host or not port_text.isdigit():
        return None
    port = int(port_text)
    if not 1 <= port <= 65535:
        return None
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1]
    return host, port


@dataclass
class NetworkSettings:
    """The reader's persisted network choice. Off unless enabled."""

    enabled: bool = False
    serve_port: int = DEFAULT_SERVE_PORT
    sync_interval_seconds: int = DEFAULT_SYNC_INTERVAL_SECONDS
    allow_lan: bool = False
    try_port_mapping: bool = True
    manual_peers: list[str] = field(default_factory=list)
    meeting_points: list[str] = field(default_factory=list)
    entry_points: list[str] = field(
        default_factory=lambda: list(DEFAULT_ENTRY_POINTS))
    discovered_peers: list[str] = field(default_factory=list)
    download_cap_bytes: int = DEFAULT_DOWNLOAD_CAP_BYTES
    downloaded_bytes: int = 0
    last_sync_at: int = 0
    last_new_works: int = 0
    total_new_works: int = 0

    @classmethod
    def from_dict(cls, data: object) -> "NetworkSettings":
        """Parse persisted settings, failing closed: anything
        malformed yields the disabled defaults, because a corrupt
        file must never switch the network on."""
        if not isinstance(data, dict):
            return cls()
        settings = cls()
        # Only the exact boolean true enables; a truthy string in a
        # hand-edited or planted file does not.
        settings.enabled = data.get("enabled") is True
        port = data.get("serve_port")
        if _is_int(port) and 1024 <= port <= 65535:
            settings.serve_port = port
        interval = data.get("sync_interval_seconds")
        if _is_int(interval):
            settings.sync_interval_seconds = min(
                MAX_SYNC_INTERVAL_SECONDS,
                max(MIN_SYNC_INTERVAL_SECONDS, interval))
        settings.allow_lan = data.get("allow_lan") is True
        settings.try_port_mapping = data.get("try_port_mapping") is not False
        settings.manual_peers = _checked_address_list(
            data.get("manual_peers"), MAX_MANUAL_PEERS)
        settings.meeting_points = _checked_address_list(
            data.get("meeting_points"), MAX_MEETING_POINTS)
        settings.entry_points = _checked_entry_points(
            data.get("entry_points"))
        settings.discovered_peers = _checked_address_list(
            data.get("discovered_peers"), MAX_DISCOVERED_PEERS)
        cap = data.get("download_cap_bytes")
        if _is_int(cap) and cap >= 0:
            settings.download_cap_bytes = cap
        for name in ("downloaded_bytes", "last_sync_at",
                     "last_new_works", "total_new_works"):
            value = data.get(name)
            if _is_int(value) and value >= 0:
                setattr(settings, name, value)
        return settings

    def to_dict(self) -> dict:
        return {
            "format": SETTINGS_FORMAT,
            "enabled": self.enabled,
            "serve_port": self.serve_port,
            "sync_interval_seconds": self.sync_interval_seconds,
            "allow_lan": self.allow_lan,
            "try_port_mapping": self.try_port_mapping,
            "manual_peers": list(self.manual_peers),
            "meeting_points": list(self.meeting_points),
            "entry_points": list(self.entry_points),
            "discovered_peers": list(self.discovered_peers),
            "download_cap_bytes": self.download_cap_bytes,
            "downloaded_bytes": self.downloaded_bytes,
            "last_sync_at": self.last_sync_at,
            "last_new_works": self.last_new_works,
            "total_new_works": self.total_new_works,
        }


def load_settings(data_dir: str | Path | None) -> NetworkSettings:
    if data_dir is None:
        return NetworkSettings()
    path = Path(data_dir) / SETTINGS_FILENAME
    try:
        if path.is_symlink() or not path.is_file():
            return NetworkSettings()
        raw = path.read_bytes()
    except OSError:
        return NetworkSettings()
    if len(raw) > MAX_SETTINGS_BYTES:
        return NetworkSettings()
    try:
        return NetworkSettings.from_dict(loads_bounded_json(raw))
    except ValueError:
        return NetworkSettings()


def save_settings(data_dir: str | Path | None,
                  settings: NetworkSettings) -> None:
    if data_dir is None:
        return
    path = Path(data_dir) / SETTINGS_FILENAME
    path.parent.mkdir(parents=True, exist_ok=True)
    write_state_text(
        path, json.dumps(settings.to_dict(), indent=1) + "\n")


# -- distributed discovery table (KRPC) -----------------------------------
#
# A minimal client and participant for the public distributed hash
# table protocol (BEP 5): ping, find_node, get_peers, announce_peer
# over UDP, bencoded. Only what shelf discovery needs: ask the table
# who announced under this network's info-hash, and announce this
# shelf's port under it. Everything from the table is hostile input:
# responses are size-capped, bdecoding is depth- and count-bounded,
# node/peer lists are capped, and a discovered address is only a
# sync candidate — never trusted, never dialed if it names a
# non-public address (unless the reader allowed the local network).

MAX_DHT_MESSAGE_BYTES = 64 * 1024
MAX_DHT_NODES_PER_MESSAGE = 64
MAX_DHT_PEERS_PER_MESSAGE = 128
DHT_QUERY_TIMEOUT_SECONDS = 2.0
DHT_ROUND_BUDGET_SECONDS = 6.0
DHT_PEER_TTL_SECONDS = 35 * 60


def bencode(value: object) -> bytes:
    if isinstance(value, int) and not isinstance(value, bool):
        return b"i" + str(value).encode() + b"e"
    if isinstance(value, bytes):
        return str(len(value)).encode() + b":" + value
    if isinstance(value, str):
        return bencode(value.encode("utf-8"))
    if isinstance(value, (list, tuple)):
        return b"l" + b"".join(bencode(item) for item in value) + b"e"
    if isinstance(value, dict):
        items = sorted(
            ((k if isinstance(k, bytes) else str(k).encode(), v)
             for k, v in value.items()),
            key=lambda item: item[0])
        return b"d" + b"".join(
            bencode(key) + bencode(item) for key, item in items) + b"e"
    raise TypeError(f"cannot bencode {type(value).__name__}")


def bdecode(data: bytes, _depth: int = 0) -> object:
    """Decode one bencoded value, refusing hostile shapes.

    The whole input must be exactly one value; nesting, string
    length, and total size are bounded by the caller's cap and the
    depth limit here.
    """
    value, rest = _bdecode_at(data, 0, _depth)
    if rest != len(data):
        raise ValueError("trailing bytes after bencoded value")
    return value


def _bdecode_at(data: bytes, pos: int, depth: int) -> tuple[object, int]:
    if depth > 16 or pos >= len(data):
        raise ValueError("bencoded value too deep or truncated")
    token = data[pos:pos + 1]
    if token == b"i":
        end = data.find(b"e", pos)
        if end < 0 or end - pos > 24:
            raise ValueError("bad bencoded integer")
        try:
            return int(data[pos + 1:end]), end + 1
        except ValueError:
            raise ValueError("bad bencoded integer") from None
    if token == b"l":
        items: list[object] = []
        pos += 1
        while data[pos:pos + 1] != b"e":
            if pos >= len(data) or len(items) > 4096:
                raise ValueError("bad bencoded list")
            item, pos = _bdecode_at(data, pos, depth + 1)
            items.append(item)
        return items, pos + 1
    if token == b"d":
        mapping: dict[bytes, object] = {}
        pos += 1
        while data[pos:pos + 1] != b"e":
            if pos >= len(data) or len(mapping) > 1024:
                raise ValueError("bad bencoded dict")
            key, pos = _bdecode_at(data, pos, depth + 1)
            if not isinstance(key, bytes):
                raise ValueError("bencoded dict key is not a string")
            mapping[key], pos = _bdecode_at(data, pos, depth + 1)
        return mapping, pos + 1
    if token.isdigit():
        colon = data.find(b":", pos, pos + 12)
        if colon < 0:
            raise ValueError("bad bencoded string")
        try:
            length = int(data[pos:colon])
        except ValueError:
            raise ValueError("bad bencoded string") from None
        start = colon + 1
        if length < 0 or start + length > len(data):
            raise ValueError("bencoded string overruns the message")
        return data[start:start + length], start + length
    raise ValueError("unknown bencode token")


def _compact_nodes(raw: object) -> list[tuple[bytes, str, int]]:
    """(node id, ip, port) triples from a compact node string."""
    out: list[tuple[bytes, str, int]] = []
    if not isinstance(raw, bytes):
        return out
    for offset in range(0, len(raw) - 25, 26):
        entry = raw[offset:offset + 26]
        node_id = entry[:20]
        ip = str(ipaddress.IPv4Address(entry[20:24]))
        port = int.from_bytes(entry[24:26], "big")
        if port:
            out.append((node_id, ip, port))
        if len(out) >= MAX_DHT_NODES_PER_MESSAGE:
            break
    return out


def _compact_peers(raw: object) -> list[tuple[str, int]]:
    out: list[tuple[str, int]] = []
    values = raw if isinstance(raw, list) else [raw]
    for value in values:
        if not isinstance(value, bytes):
            continue
        for offset in range(0, len(value) - 5, 6):
            entry = value[offset:offset + 6]
            ip = str(ipaddress.IPv4Address(entry[:4]))
            port = int.from_bytes(entry[4:6], "big")
            if port:
                out.append((ip, port))
            if len(out) >= MAX_DHT_PEERS_PER_MESSAGE:
                return out
    return out


def _distance(a: bytes, b: bytes) -> int:
    return int.from_bytes(a, "big") ^ int.from_bytes(b, "big")


class DhtClient:
    """Iterative get_peers / announce_peer against the table.

    ``transport`` is injectable for tests: a callable
    ``(host, port, message_bytes, timeout) -> bytes | None``.
    The default transport is one UDP socket per query round.
    """

    def __init__(self, node_id: bytes, entry_points: list[str],
                 transport=None,
                 timeout: float = DHT_QUERY_TIMEOUT_SECONDS,
                 budget_seconds: float = DHT_ROUND_BUDGET_SECONDS,
                 allow_private: bool = False):
        if len(node_id) != 20:
            raise ValueError("DHT node id must be 20 bytes")
        self.node_id = node_id
        self.entry_points = list(entry_points)
        self._transport = transport
        # A hostile table must not aim this shelf's UDP at the
        # local network: entry points and nodes named in replies
        # that are literal private/loopback/local addresses are
        # never dialed unless the reader allowed the local network.
        self.allow_private = allow_private
        self.timeout = timeout
        self.budget_seconds = budget_seconds
        self._socket: socket.socket | None = None

    def close(self) -> None:
        if self._socket is not None:
            try:
                self._socket.close()
            except OSError:
                pass
            self._socket = None

    def _dialable(self, host: str) -> bool:
        if self.allow_private:
            return True
        if is_local_hostname(host):
            return False
        ip = literal_ip_for_host(host)
        if ip is None:
            return True  # a DNS name; resolution is checked at dial
        return ip.is_global and not ip.is_multicast \
            and not ip.is_unspecified

    def _exchange(self, host: str, port: int,
                  message: bytes, tid: bytes) -> dict | None:
        if self._transport is not None:
            raw = self._transport(host, port, message, self.timeout)
        else:
            raw = self._udp_exchange(host, port, message)
        if not raw or len(raw) > MAX_DHT_MESSAGE_BYTES:
            return None
        try:
            decoded = bdecode(raw)
        except ValueError:
            return None
        if not isinstance(decoded, dict):
            return None
        # Only the answer to this query counts: a datagram with a
        # different transaction id is somebody else's traffic (or a
        # forgery) and must not supply peers or announce tokens.
        if decoded.get(b"t") != tid:
            return None
        return decoded

    def _udp_exchange(self, host: str, port: int,
                      message: bytes) -> bytes | None:
        try:
            infos = socket.getaddrinfo(
                host, port, socket.AF_INET, socket.SOCK_DGRAM)
        except OSError:
            return None
        if not infos:
            return None
        target = infos[0][4]
        if not self.allow_private:
            # A name that resolves into the local network (planted
            # entry point, hostile DNS) is not dialed either.
            try:
                resolved = ipaddress.ip_address(target[0])
            except ValueError:
                return None
            if not (resolved.is_global and not resolved.is_multicast
                    and not resolved.is_unspecified):
                return None
        if self._socket is None:
            self._socket = socket.socket(
                socket.AF_INET, socket.SOCK_DGRAM)
        sock = self._socket
        sock.settimeout(self.timeout)
        try:
            sock.sendto(message, target)
            deadline = time.monotonic() + self.timeout
            while time.monotonic() < deadline:
                data, addr = sock.recvfrom(MAX_DHT_MESSAGE_BYTES)
                if addr[0] != target[0]:
                    continue  # not from the node we asked
                # Queries from other table participants may arrive on
                # the same socket; only a response counts here. The
                # responder socket is separate, so a query here is
                # answered by nobody — it is simply not ours.
                try:
                    decoded = bdecode(data)
                except ValueError:
                    continue
                if isinstance(decoded, dict) and \
                        decoded.get(b"y") in (b"r", b"e"):
                    return data
            return None
        except OSError:
            return None

    def _query(self, host: str, port: int, method: bytes,
               args: dict) -> dict | None:
        if not self._dialable(host):
            return None
        tid = secrets.token_bytes(2)
        message = bencode({
            b"t": tid,
            b"y": b"q",
            b"q": method,
            b"a": {b"id": self.node_id, **args},
        })
        reply = self._exchange(host, port, message, tid)
        if reply is None or reply.get(b"y") != b"r":
            return None
        result = reply.get(b"r")
        return result if isinstance(result, dict) else None

    def lookup(self, info_hash: bytes = NETWORK_INFO_HASH,
               announce_port: int | None = None,
               max_peers: int = 64) -> list[tuple[str, int]]:
        """Peers announced under ``info_hash``, announcing this shelf
        too when ``announce_port`` is given.

        Iterative: start from the entry points, ask get_peers, follow
        the closest nodes named in replies, collect peer values and
        announce tokens, then announce to the closest nodes that
        gave a token. Bounded by time and query count; a table that
        answers nothing yields an empty list, never an exception.
        """
        deadline = time.monotonic() + self.budget_seconds
        # (distance, host, port, node id or None)
        frontier: list[tuple[int, str, int, bytes | None]] = []
        seen: set[tuple[str, int]] = set()
        for entry in self.entry_points[:MAX_ENTRY_POINTS]:
            parsed = _parse_host_port(entry)
            if parsed is None:
                continue
            host, port = parsed
            if (host, port) not in seen:
                seen.add((host, port))
                frontier.append((1 << 161, host, port, None))
        peers: list[tuple[str, int]] = []
        peer_set: set[tuple[str, int]] = set()
        tokens: list[tuple[int, str, int, bytes]] = []
        queries = 0
        while frontier and queries < 48 and \
                time.monotonic() < deadline and len(peers) < max_peers:
            frontier.sort(key=lambda item: item[0])
            batch, frontier = frontier[:4], frontier[4:]
            for _dist, host, port, _nid in batch:
                if time.monotonic() >= deadline:
                    break
                queries += 1
                result = self._query(
                    host, port, b"get_peers",
                    {b"info_hash": info_hash})
                if result is None:
                    continue
                token = result.get(b"token")
                if isinstance(token, bytes) and token:
                    responder = result.get(b"id")
                    dist = _distance(responder, info_hash) \
                        if isinstance(responder, bytes) \
                        and len(responder) == 20 else 1 << 161
                    tokens.append((dist, host, port, token))
                for ip, peer_port in _compact_peers(result.get(b"values")):
                    if (ip, peer_port) not in peer_set:
                        peer_set.add((ip, peer_port))
                        peers.append((ip, peer_port))
                for node_id, ip, node_port in _compact_nodes(
                        result.get(b"nodes")):
                    if node_id == self.node_id:
                        continue
                    if (ip, node_port) in seen:
                        continue
                    seen.add((ip, node_port))
                    frontier.append((
                        _distance(node_id, info_hash),
                        ip, node_port, node_id))
                # Keep the frontier bounded and closest-first.
                frontier.sort(key=lambda item: item[0])
                frontier = frontier[:64]
        if announce_port is not None and tokens:
            tokens.sort(key=lambda item: item[0])
            for _dist, host, port, token in tokens[:8]:
                if time.monotonic() >= deadline + self.timeout:
                    break
                self._query(host, port, b"announce_peer", {
                    b"info_hash": info_hash,
                    b"port": announce_port,
                    b"implied_port": 0,
                    b"token": token,
                })
        return peers[:max_peers]


class DhtResponder:
    """This shelf's participation in the discovery table.

    Answers ping / find_node / get_peers / announce_peer for the
    network info-hash (and stores peer announcements only for it),
    so connected shelves are part of the table they use instead of
    only consuming it. Rate-limited per source, caps on stored
    peers and known nodes, tokens bound to the announcer's address.
    """

    def __init__(self, node_id: bytes, host: str = "0.0.0.0",
                 port: int = 0):
        self.node_id = node_id
        self._secret = secrets.token_bytes(16)
        self._peers: dict[tuple[str, int], float] = {}
        self._nodes: dict[bytes, tuple[str, int]] = {}
        self._lock = threading.Lock()
        self._rates: dict[str, list[float]] = {}
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._socket.bind((host, port))
        self.port = self._socket.getsockname()[1]
        self._stop = threading.Event()
        self._thread = threading.Thread(
            target=self._serve, name="cypherlibrary-dht", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        try:
            self._socket.close()
        except OSError:
            pass

    def _token_for(self, ip: str) -> bytes:
        return hmac.new(
            self._secret, ip.encode(), hashlib.sha1).digest()[:8]

    def _rate_ok(self, ip: str) -> bool:
        now = time.monotonic()
        with self._lock:
            stamps = [t for t in self._rates.get(ip, [])
                      if now - t < 60]
            if len(stamps) >= 120:
                self._rates[ip] = stamps
                return False
            stamps.append(now)
            if len(self._rates) > 4096:
                # Evict the oldest half; clearing everything would
                # reset every abuser's budget at once.
                for old in list(self._rates)[:2048]:
                    del self._rates[old]
            self._rates[ip] = stamps
            return True

    def _closest_nodes(self, target: bytes) -> bytes:
        with self._lock:
            known = list(self._nodes.items())
        known.sort(key=lambda item: _distance(item[0], target))
        out = b""
        for node_id, (ip, port) in known[:8]:
            try:
                packed = ipaddress.IPv4Address(ip).packed
            except ValueError:
                continue
            out += node_id + packed + port.to_bytes(2, "big")
        return out

    def handle(self, data: bytes,
               addr: tuple[str, int]) -> bytes | None:
        """One KRPC message in, one response (or None) out."""
        if len(data) > MAX_DHT_MESSAGE_BYTES:
            return None
        try:
            message = bdecode(data)
        except ValueError:
            return None
        if not isinstance(message, dict) or message.get(b"y") != b"q":
            return None
        method = message.get(b"q")
        args = message.get(b"a")
        tid = message.get(b"t")
        if not isinstance(args, dict) or not isinstance(tid, bytes):
            return None
        sender_id = args.get(b"id")
        if isinstance(sender_id, bytes) and len(sender_id) == 20 \
                and sender_id != self.node_id:
            with self._lock:
                if len(self._nodes) >= 1024 \
                        and sender_id not in self._nodes:
                    # Evict the oldest instead of freezing the
                    # table forever once a flood fills it.
                    self._nodes.pop(next(iter(self._nodes)))
                self._nodes[sender_id] = addr
        ip = addr[0]
        if method == b"ping":
            result: dict = {b"id": self.node_id}
        elif method == b"find_node":
            target = args.get(b"target")
            if not isinstance(target, bytes) or len(target) != 20:
                return None
            result = {b"id": self.node_id,
                      b"nodes": self._closest_nodes(target)}
        elif method == b"get_peers":
            info_hash = args.get(b"info_hash")
            if not isinstance(info_hash, bytes) or len(info_hash) != 20:
                return None
            result = {b"id": self.node_id,
                      b"token": self._token_for(ip),
                      b"nodes": self._closest_nodes(info_hash)}
            if info_hash == NETWORK_INFO_HASH:
                now = time.monotonic()
                with self._lock:
                    live = [peer for peer, expiry in self._peers.items()
                            if expiry > now]
                    self._peers = {
                        peer: self._peers[peer] for peer in live}
                values = []
                # Cap the answer well below the stored set: a small
                # spoofed-source query must not reflect a response
                # many times its size at a victim.
                for peer_ip, peer_port in live[:32]:
                    try:
                        values.append(
                            ipaddress.IPv4Address(peer_ip).packed
                            + peer_port.to_bytes(2, "big"))
                    except ValueError:
                        continue
                if values:
                    result[b"values"] = values
        elif method == b"announce_peer":
            info_hash = args.get(b"info_hash")
            token = args.get(b"token")
            port = args.get(b"port")
            if info_hash != NETWORK_INFO_HASH:
                return None
            if not isinstance(token, bytes) or not hmac.compare_digest(
                    token, self._token_for(ip)):
                return None
            if args.get(b"implied_port"):
                port = addr[1]
            if not _is_int(port) or not 1024 <= port <= 65535:
                return None
            with self._lock:
                if len(self._peers) >= 4096 \
                        and (ip, port) not in self._peers:
                    now = time.monotonic()
                    expired = [peer for peer, expiry
                               in self._peers.items() if expiry <= now]
                    for peer in expired:
                        del self._peers[peer]
                    if len(self._peers) >= 4096:
                        oldest = min(self._peers,
                                     key=self._peers.get)
                        del self._peers[oldest]
                self._peers[(ip, port)] = (
                    time.monotonic() + DHT_PEER_TTL_SECONDS)
            result = {b"id": self.node_id}
        else:
            return None
        return bencode({b"t": tid, b"y": b"r", b"r": result})

    def _serve(self) -> None:
        self._socket.settimeout(1.0)
        while not self._stop.is_set():
            try:
                data, addr = self._socket.recvfrom(
                    MAX_DHT_MESSAGE_BYTES)
            except socket.timeout:
                continue
            except OSError:
                return
            if not self._rate_ok(addr[0]):
                continue
            reply = self.handle(data, addr)
            if reply is not None:
                try:
                    self._socket.sendto(reply, addr)
                except OSError:
                    pass


def _lan_ipv4() -> str | None:
    """This machine's LAN IPv4, judged locally; dials nothing."""
    try:
        infos = socket.getaddrinfo(
            socket.gethostname(), None, socket.AF_INET)
    except OSError:
        return None
    for info in infos:
        ip = info[4][0]
        try:
            address = ipaddress.IPv4Address(ip)
        except ValueError:
            continue
        if address.is_private and not address.is_loopback:
            return ip
    return None


class NetworkService:
    """The reader's automatic network connection (see module docs).

    One service per reader. Constructing it reads the persisted
    choice and does nothing else; :meth:`start_if_enabled` is what
    the reader calls on open, and it is a no-op — zero network —
    unless the reader previously switched the network on.
    """

    def __init__(self, node, data_dir: str | Path | None = None,
                 settings: NetworkSettings | None = None,
                 dht_transport=None, allow_port_mapping: bool = True):
        self.node = node
        self.data_dir = Path(data_dir) if data_dir is not None else (
            node.path if getattr(node, "path", None) is not None
            else None)
        self.settings = settings if settings is not None else \
            load_settings(self.data_dir)
        self._dht_transport = dht_transport
        self._allow_port_mapping = allow_port_mapping
        self._identity: Identity | None = None
        self._server = None
        self._server_thread: threading.Thread | None = None
        self._loop_thread: threading.Thread | None = None
        self._dht_responder: DhtResponder | None = None
        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._sync_lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._lifecycle_lock = threading.Lock()
        # Bumped on every start/stop: a loop or port-mapping
        # thread from a previous on-period must not survive into
        # the next one when the reader toggles quickly.
        self._generation = 0
        self.running = False
        self.syncing = False
        self.actual_port: int | None = None
        self.public_address: str | None = None
        self.mapping_note = ""
        self.last_error = ""
        self.peers_reached_last = 0
        self.peers_tried_last = 0
        self._rotation = 0
        self._mapping = None
        self._mapping_expires_at = 0.0
        self._last_report: dict = {}

    # -- identity and addresses --------------------------------------
    def _node_identity(self) -> Identity:
        if self._identity is None:
            if self.data_dir is not None:
                identity, _created = load_or_create_identity_file(
                    self.data_dir / "node.key")
                self._identity = identity
            else:
                self._identity = Identity.generate()
        return self._identity

    @property
    def enabled(self) -> bool:
        return self.settings.enabled

    def own_addresses(self) -> dict:
        """Addresses a person can hand to another person."""
        port = self.actual_port or self.settings.serve_port
        lan = _lan_ipv4()
        return {
            "public": self.public_address,
            "lan": f"http://{lan}:{port}" if lan else None,
            "local": f"http://127.0.0.1:{port}",
        }

    def _announce_addresses(self, for_invite: bool = False) -> list[str]:
        addresses: list[str] = []
        if self.public_address:
            addresses.append(self.public_address)
        lan = self.own_addresses()["lan"]
        if lan and (for_invite or self.settings.allow_lan):
            addresses.append(lan)
        if for_invite and not addresses:
            # Loopback names the recipient's own machine, not
            # this shelf, so it never rides an invite that has a
            # real address to give. It remains only when nothing
            # else exists (same-machine testing).
            addresses.append(self.own_addresses()["local"])
        return addresses

    def _refresh_announcement(self, for_invite: bool = False):
        """Sign and store this shelf's announcement, if it has an
        address worth announcing. Returns it or None."""
        addresses = self._announce_addresses(for_invite=for_invite)
        if not addresses:
            return None
        identity = self._node_identity()
        name = (self.node.name or "shelf").strip()[:200] or "shelf"
        if any(not char.isprintable() for char in name):
            name = "shelf"
        now = int(time.time())
        held = self.node.peers.get(identity.public_key_hex)
        created = now
        if held is not None and held.created_at >= created:
            # Replace-if-newer: a same-second re-announce with a new
            # address must still win over the one it replaces.
            created = held.created_at + 1
        announcement = PeerAnnouncement(
            name=name, addresses=addresses,
            created_at=created,
            expires_at=created + ANNOUNCE_LIFETIME_SECONDS)
        announcement.sign_with(
            identity, lifetime=ANNOUNCE_LIFETIME_SECONDS)
        # sign_with keeps the created/expires set above.
        if for_invite:
            return announcement
        self.node.peers[identity.public_key_hex] = announcement
        self.node._save()
        return announcement

    def note_local_change(self) -> None:
        """A work was added here while connected: refresh what this
        shelf announces and claims to hold. Dials nobody; peers pick
        it up on their next round."""
        if not self.running:
            return
        try:
            self._refresh_announcement()
            self.node.publish_holder_statement(self._node_identity())
        except Exception:
            pass

    # -- lifecycle -----------------------------------------------------
    def start_if_enabled(self) -> bool:
        if not self.settings.enabled:
            return False
        try:
            with self._lifecycle_lock:
                self._start()
            return True
        except Exception as error:
            self.last_error = str(error)
            return False

    def set_enabled(self, enabled: bool) -> None:
        with self._lifecycle_lock:
            self._set_enabled(enabled)

    def _set_enabled(self, enabled: bool) -> None:
        if enabled:
            if self.running:
                self.settings.enabled = True
                save_settings(self.data_dir, self.settings)
                return
            self.settings.enabled = True
            try:
                self._start()
            except Exception:
                self.settings.enabled = False
                save_settings(self.data_dir, self.settings)
                raise
            save_settings(self.data_dir, self.settings)
        else:
            self.settings.enabled = False
            save_settings(self.data_dir, self.settings)
            self._stop()

    def _start(self) -> None:
        if self.running:
            return
        from .ratelimit import RateLimiter as _Limiter

        limiter = _Limiter(
            catalog_burst=10, catalog_per_second=0.25,
            chunk_burst=120, chunk_per_second=20.0,
            global_catalog_burst=40, global_catalog_per_second=2.0,
            global_chunk_burst=400, global_chunk_per_second=40.0)
        last_error: Exception | None = None
        for offset in range(10):
            port = self.settings.serve_port + offset
            if port > 65535:
                break
            try:
                server = self.node.make_server(
                    host="0.0.0.0", port=port, rate_limiter=limiter,
                    max_concurrent_requests=SERVE_MAX_CONCURRENT)
            except OSError as error:
                last_error = error
                continue
            self._server = server
            self.actual_port = server.server_address[1]
            break
        if self._server is None:
            raise NetworkError(
                "could not open the shelf port on this machine; "
                "another program may be using it — choose another "
                "port on the network page") from last_error
        self._stop_event.clear()
        self._wake_event.clear()
        self._generation += 1
        generation = self._generation
        self._server_thread = threading.Thread(
            target=self._server.serve_forever,
            name="cypherlibrary-shelf", daemon=True)
        self._server_thread.start()
        # Discovery-table participation on the same port number
        # (UDP); failure only means client-only discovery.
        try:
            node_id = hashlib.sha1(
                bytes.fromhex(
                    self._node_identity().public_key_hex)).digest()
            self._dht_responder = DhtResponder(
                node_id, port=self.actual_port)
            self._dht_responder.start()
        except OSError:
            self._dht_responder = None
        self.running = True
        self.last_error = ""
        self._refresh_announcement()
        try:
            self.node.publish_holder_statement(self._node_identity())
        except Exception:
            pass
        if self.settings.try_port_mapping and \
                self._allow_port_mapping:
            threading.Thread(
                target=self._try_port_mapping, args=(generation,),
                name="cypherlibrary-portmap", daemon=True).start()
        self._loop_thread = threading.Thread(
            target=self._loop, args=(generation,),
            name="cypherlibrary-network", daemon=True)
        self._loop_thread.start()

    def _stop(self) -> None:
        self._generation += 1
        self._stop_event.set()
        self._wake_event.set()
        if self._dht_responder is not None:
            self._dht_responder.stop()
            self._dht_responder = None
        if self._server is not None:
            server, self._server = self._server, None
            try:
                server.shutdown()
            except Exception:
                pass
            try:
                server.server_close()
            except Exception:
                pass
        # Stop announcing: drop our own announcement so no later
        # gossip from this shelf carries it. Copies other shelves
        # already learned expire on their own.
        if self._identity is not None:
            if self.node.peers.pop(
                    self._identity.public_key_hex, None) is not None:
                try:
                    self.node._save()
                except Exception:
                    pass
        if self._mapping is not None:
            mapping, self._mapping = self._mapping, None
            self.public_address = None
            threading.Thread(
                target=self._unmap, args=(mapping,),
                name="cypherlibrary-unmap", daemon=True).start()
        self.running = False
        self.actual_port = None

    def shutdown(self) -> None:
        """Reader closing: stop serving/syncing, keep the choice."""
        with self._lifecycle_lock:
            self._stop()

    # -- port mapping --------------------------------------------------
    def _try_port_mapping(self, generation: int | None = None) -> None:
        if self.actual_port is None:
            return
        if generation is None:
            generation = self._generation
        from .portmap import (
            PortMapError, map_port, map_port_natpmp, map_port_pcp)
        attempts = (
            lambda: map_port(
                internal_port=self.actual_port,
                external_port=self.actual_port,
                lease_seconds=3600, timeout=3.0),
            lambda: map_port_natpmp(
                internal_port=self.actual_port,
                external_port=self.actual_port,
                lease_seconds=3600, timeout=3.0),
            lambda: map_port_pcp(
                internal_port=self.actual_port,
                external_port=self.actual_port,
                lease_seconds=3600, timeout=3.0,
                state_path=(self.data_dir / "pcp-mappings.json"
                            if self.data_dir is not None else None)),
        )
        for attempt in attempts:
            if self._stop_event.is_set() or not self.running \
                    or generation != self._generation:
                return
            try:
                mapping = attempt()
            except Exception:
                continue
            if self._stop_event.is_set() or not self.running \
                    or generation != self._generation:
                # Disabled while the router was answering: undo
                # the mapping instead of announcing a stopped shelf.
                self._unmap(mapping)
                return
            self._mapping = mapping
            self._mapping_expires_at = (
                time.monotonic() + mapping.lease_seconds)
            if mapping.warnings:
                self.mapping_note = (
                    "the router opened a port, but its outside "
                    "address is itself behind another NAT "
                    "(carrier-grade NAT): this shelf can download "
                    "from reachable peers, but peers cannot reach "
                    "it directly")
                self.public_address = None
            else:
                self.public_address = mapping.announce_address
                self.mapping_note = ""
                self._refresh_announcement()
            return
        self.mapping_note = (
            "the router did not open a port (or does not offer "
            "that): this shelf can download from reachable peers "
            "and sync on the local network, but peers on the "
            "internet cannot reach it directly")

    def _unmap(self, mapping) -> None:
        try:
            from .portmap import (
                unmap_port, unmap_port_natpmp, unmap_port_pcp)
            if mapping.protocol == "nat-pmp":
                unmap_port_natpmp(
                    internal_port=mapping.internal_port, timeout=3.0)
            elif mapping.protocol == "pcp":
                unmap_port_pcp(
                    internal_port=mapping.internal_port, timeout=3.0,
                    state_path=(self.data_dir / "pcp-mappings.json"
                                if self.data_dir is not None else None))
            else:
                unmap_port(
                    external_port=mapping.external_port, timeout=3.0)
        except Exception:
            pass  # the bounded lease expires on its own

    # -- candidates ----------------------------------------------------
    def _own_url_set(self) -> set[str]:
        return {address for address in self.own_addresses().values()
                if address}

    def _candidate_urls(self, explicit_first: bool = False) -> list[str]:
        explicit: list[str] = []
        for address in (self.settings.manual_peers
                        + [m for m in self.settings.meeting_points
                           if not m.lower().endswith(".json")]):
            if address not in explicit:
                explicit.append(address)
        gossip: list[str] = []
        for peer in self.node.known_peers():
            if self._identity is not None and \
                    peer.node_key == self._identity.public_key_hex:
                continue
            for address in peer.addresses:
                if self.settings.allow_lan or \
                        is_public_address(address):
                    gossip.append(address.rstrip("/"))
                    break
        for address in self.settings.discovered_peers:
            if self.settings.allow_lan or is_public_address(address):
                gossip.append(address)
        own = self._own_url_set()
        ordered: list[str] = []
        for address in explicit + gossip:
            if address not in ordered and address not in own:
                ordered.append(address)
        if explicit_first or len(ordered) <= MAX_PEERS_PER_ROUND:
            return ordered[:MAX_PEERS_PER_ROUND] \
                if not explicit_first else ordered
        # Rotation: successive rounds start at different points of
        # the list, so a large peer set is covered over rounds
        # instead of the same first shelves every time.
        start = self._rotation % len(ordered)
        self._rotation += MAX_PEERS_PER_ROUND
        rotated = ordered[start:] + ordered[:start]
        return rotated[:MAX_PEERS_PER_ROUND]

    def _fetch_meeting_directories(self) -> int:
        learned = 0
        for url in self.settings.meeting_points:
            if not url.lower().endswith(".json"):
                continue
            if not self.settings.allow_lan \
                    and not is_public_address(url):
                # A directory URL is fetched automatically every
                # round; a private/loopback one (planted config, a
                # link somebody talked the reader into adding)
                # would make this shelf probe the local network.
                # A peer address typed by hand is different: that
                # is the reader naming a shelf at home.
                continue
            try:
                request = urllib.request.Request(
                    url, headers={"User-Agent": "cypherlibrary"})
                opener = urllib.request.build_opener(
                    _NoRedirect())
                with opener.open(request, timeout=10) as response:
                    data = response.read(MAX_DIRECTORY_BYTES + 1)
                if len(data) > MAX_DIRECTORY_BYTES:
                    continue
                report = import_directory(self.node, data)
                learned += report.learned
            except Exception:
                continue
        return learned

    def _discover_via_table(self) -> list[str]:
        if not self.settings.entry_points:
            return []
        identity = self._node_identity()
        node_id = hashlib.sha1(
            bytes.fromhex(identity.public_key_hex)).digest()
        client = DhtClient(
            node_id, self.settings.entry_points,
            transport=self._dht_transport,
            allow_private=self.settings.allow_lan)
        try:
            announce_port = self.actual_port
            if self._mapping is not None and self.public_address:
                announce_port = self._mapping.external_port
            found = client.lookup(announce_port=announce_port)
        except Exception:
            return []
        finally:
            client.close()
        own = self._own_url_set()
        urls: list[str] = []
        for ip, port in found:
            if port < 1024:
                continue
            url = f"http://{ip}:{port}"
            if url in own:
                continue
            if not self.settings.allow_lan and \
                    not is_public_address(url):
                continue
            if url not in urls:
                urls.append(url)
        if urls:
            merged = urls + [
                u for u in self.settings.discovered_peers
                if u not in urls]
            self.settings.discovered_peers = \
                merged[:MAX_DISCOVERED_PEERS]
            save_settings(self.data_dir, self.settings)
        return urls

    # -- sync ----------------------------------------------------------
    def _auto_fetch_accept(self, record) -> bool:
        if record.work_id in self.node.declined:
            return False
        policy = self.node.pin_policy
        if policy is not None and not policy.is_unrestricted:
            return self.node._accepts(record)
        return record.curator.lower() in {
            key.lower() for key in self.node.followed_curators}

    def _round_budgets(self) -> dict:
        fetch_bytes = ROUND_MAX_FETCH_BYTES
        cap = self.settings.download_cap_bytes
        if cap > 0:
            remaining = cap - self.settings.downloaded_bytes
            fetch_bytes = min(fetch_bytes, max(0, remaining))
        return {
            "max_new_curators": ROUND_MAX_NEW_CURATORS,
            "max_new_curator_items": ROUND_MAX_NEW_CURATOR_ITEMS,
            "max_items_per_curator": ROUND_MAX_ITEMS_PER_CURATOR,
            "max_fetch_bytes": fetch_bytes,
        }

    def _known_peer_count(self) -> int:
        own = self._identity.public_key_hex \
            if self._identity is not None else None
        return sum(1 for peer in self.node.known_peers()
                   if peer.node_key != own)

    def _sync_candidates(self, candidates: list[str],
                         fetch_accept, budgets) -> dict:
        """Sync in batches under ONE budget for the whole call.

        ``budgets`` is spent down in place as batches land, so a
        round split into batches (and the discovered-peers extra
        that shares the dict) cannot multiply the per-round caps
        or the reader's cumulative download limit. Switching the
        network off stops the round between batches: the batch in
        flight finishes its current requests, nothing new starts.
        """
        totals = {"records": 0, "works": 0, "fetched_bytes": 0,
                  "peers_tried": 0, "peers_reached": 0,
                  "deferred_new_curator_items": 0,
                  "deferred_curator_items": 0}
        for start in range(0, len(candidates), SYNC_BATCH_PEERS):
            if self._stop_event.is_set() or not self.running:
                break
            batch = candidates[start:start + SYNC_BATCH_PEERS]
            totals["peers_tried"] += len(batch)
            known_before = self.node._known_curators()
            counts_before: dict[str, int] = {}
            for record in self.node.records.values():
                key = record.curator.lower()
                counts_before[key] = counts_before.get(key, 0) + 1
            try:
                report = self.node.sync_from_urls(
                    batch, timeout=15.0,
                    fetch_accept=fetch_accept, budgets=budgets)
            except Exception:
                continue
            totals["peers_reached"] += max(
                0, len(batch) - report.get("peers_failed", 0))
            for key in ("records", "works", "fetched_bytes",
                        "deferred_new_curator_items",
                        "deferred_curator_items"):
                totals[key] += report.get(key, 0)
            if budgets:
                if budgets.get("max_fetch_bytes") is not None:
                    budgets["max_fetch_bytes"] = max(
                        0, budgets["max_fetch_bytes"]
                        - report.get("fetched_bytes", 0))
                counts_after: dict[str, int] = {}
                for record in self.node.records.values():
                    key = record.curator.lower()
                    counts_after[key] = counts_after.get(key, 0) + 1
                admitted = {
                    key: count - counts_before.get(key, 0)
                    for key, count in counts_after.items()
                    if count > counts_before.get(key, 0)}
                new_curators = [key for key in admitted
                                if key not in known_before]
                if budgets.get("max_new_curators") is not None:
                    budgets["max_new_curators"] = max(
                        0, budgets["max_new_curators"]
                        - len(new_curators))
                if budgets.get("max_new_curator_items") is not None:
                    budgets["max_new_curator_items"] = max(
                        0, budgets["max_new_curator_items"]
                        - sum(admitted[key] for key in new_curators))
                if budgets.get("max_items_per_curator") is not None \
                        and admitted:
                    # One number must stand for every curator in
                    # the next batch; spending the largest single
                    # admission keeps any one curator within the
                    # round cap, at the price of deferring some
                    # others to the next round.
                    budgets["max_items_per_curator"] = max(
                        0, budgets["max_items_per_curator"]
                        - max(admitted.values()))
        return totals

    def sync_now(self, explicit_first: bool = True) -> dict:
        """One sync round now. Serialized with the periodic loop."""
        if not self.settings.enabled or not self.running:
            raise NetworkError(
                "the network is off; connect to the network first")
        with self._sync_lock:
            return self._sync_round(explicit_first=explicit_first)

    def _sync_round(self, explicit_first: bool = False) -> dict:
        self.syncing = True
        try:
            before = {r.work_id for r in self.node.records.values()}
            self._fetch_meeting_directories()
            candidates = self._candidate_urls(
                explicit_first=explicit_first)
            if explicit_first:
                candidates = candidates[:MAX_PEERS_PER_ROUND]
            budgets = self._round_budgets()
            totals = self._sync_candidates(
                candidates, self._auto_fetch_accept, budgets)
            # Discovery after the known peers: a manual address
            # answers fast even when the table is slow or blocked,
            # and newly discovered shelves join this same round —
            # under the same spent-down budget, and never after
            # the reader switched the network off mid-round.
            discovered = [] if self._stop_event.is_set() \
                or not self.running else self._discover_via_table()
            fresh = [url for url in discovered
                     if url not in candidates]
            room = MAX_PEERS_PER_ROUND - totals["peers_tried"]
            if fresh and room > 0:
                extra = self._sync_candidates(
                    fresh[:room], self._auto_fetch_accept, budgets)
                for key, value in extra.items():
                    totals[key] = totals.get(key, 0) + value
            after = {r.work_id for r in self.node.records.values()}
            new_works = len(after - before)
            self.settings.last_sync_at = int(time.time())
            self.settings.last_new_works = new_works
            self.settings.total_new_works += new_works
            self.settings.downloaded_bytes += totals["fetched_bytes"]
            save_settings(self.data_dir, self.settings)
            self.peers_tried_last = totals["peers_tried"]
            self.peers_reached_last = totals["peers_reached"]
            self.last_error = ""
            if self.running and not self._stop_event.is_set():
                self._refresh_announcement()
                try:
                    self.node.publish_holder_statement(
                        self._node_identity())
                except Exception:
                    pass
            totals["new_works"] = new_works
            totals["peers_known"] = self._known_peer_count()
            self._last_report = dict(totals)
            return totals
        except Exception as error:
            self.last_error = str(error)
            raise
        finally:
            self.syncing = False

    def _loop(self, generation: int | None = None) -> None:
        # First round soon after connecting, then periodically.
        # The wake event lets "sync now" neighbours (a manual peer
        # just added, an invite just imported) pull a round forward.
        # The generation pins this loop to one on-period: toggling
        # off and on quickly must not leave two loops running.
        if generation is None:
            generation = self._generation
        while not self._stop_event.is_set() \
                and generation == self._generation:
            try:
                with self._sync_lock:
                    if self.running and \
                            not self._stop_event.is_set() \
                            and generation == self._generation:
                        self._sync_round()
            except Exception:
                pass  # last_error already recorded; next round retries
            if generation != self._generation:
                return
            if self._mapping is not None and \
                    time.monotonic() > self._mapping_expires_at - 600 \
                    and self.settings.try_port_mapping and \
                    self._allow_port_mapping:
                self._try_port_mapping(generation)
            self._wake_event.wait(
                self.settings.sync_interval_seconds)
            self._wake_event.clear()

    def wake(self) -> None:
        self._wake_event.set()

    # -- on-demand download ---------------------------------------------
    def fetch_work(self, work_id: str) -> dict:
        """Download one catalogued work from whoever serves it.

        Verified chunk by chunk by the sync engine; a partial fetch
        stays pending, so asking again resumes with only the missing
        chunks. Raises NetworkError with a plain reason when nobody
        online is serving it.
        """
        if self.node.has_work(work_id):
            return {"works": 0, "already_held": True}
        if not self.settings.enabled or not self.running:
            raise NetworkError(
                "the network is off; connect to the network first, "
                "then download this work")
        records = self.node.records_for(work_id)
        size = records[0].size if records else 0
        cap = self.settings.download_cap_bytes
        if cap > 0 and size and \
                self.settings.downloaded_bytes + size > cap:
            raise NetworkError(
                "this download would pass the network download "
                "limit set on the network page; raise the limit "
                "there and try again")
        if not self._sync_lock.acquire(timeout=30):
            raise NetworkError(
                "a sync is already running; wait for it to finish "
                "and try the download again")
        try:
            if self.node.has_work(work_id):
                return {"works": 0, "already_held": True}
            if not self.settings.enabled or not self.running:
                raise NetworkError(
                    "the network is off; connect to the network "
                    "first, then download this work")
            # One click tries at most a round's worth of shelves,
            # explicit addresses first — not every address ever
            # learned, each with its own timeout, while the
            # reader stares at a spinning page.
            candidates = self._candidate_urls(
                explicit_first=True)[:MAX_PEERS_PER_ROUND]
            budgets = self._round_budgets()
            wanted = size + 1024**2 if size \
                else ROUND_MAX_FETCH_BYTES
            if cap > 0:
                # The cumulative limit binds even when the work's
                # size is unknown or the round budget is larger.
                wanted = min(
                    wanted,
                    max(0, cap - self.settings.downloaded_bytes))
            budgets["max_fetch_bytes"] = wanted
            totals = self._sync_candidates(
                candidates,
                lambda record: record.work_id == work_id,
                budgets)
            if not self.node.has_work(work_id) \
                    and self.running \
                    and not self._stop_event.is_set():
                discovered = self._discover_via_table()
                fresh = [url for url in discovered
                         if url not in candidates]
                room = MAX_PEERS_PER_ROUND - totals["peers_tried"]
                if fresh and room > 0:
                    extra = self._sync_candidates(
                        fresh[:room],
                        lambda record: record.work_id == work_id,
                        budgets)
                    for key, value in extra.items():
                        totals[key] = totals.get(key, 0) + value
            self.settings.downloaded_bytes += totals["fetched_bytes"]
            save_settings(self.data_dir, self.settings)
            if self.node.has_work(work_id):
                # Clicking download is the explicit act that lifts
                # an earlier unpin.
                if work_id in self.node.declined:
                    self.node.declined.discard(work_id)
                    self.node.pinned.add(work_id)
                    self.node._save()
                self.note_local_change()
                return totals
            raise NetworkError(
                "nobody online is serving this work right now; it "
                "stays in the catalog and can download when a shelf "
                "holding it connects again")
        finally:
            self._sync_lock.release()

    # -- reader-facing settings actions ----------------------------------
    def _checked_new_address(self, address: str) -> str:
        address = (address or "").strip().rstrip("/")
        if not is_valid_peer_address(address):
            raise NetworkError(
                "that is not a shelf address; it should look like "
                "http://192.168.0.10:8788 or https://shelf.example")
        return address

    def add_manual_peer(self, address: str) -> str:
        address = self._checked_new_address(address)
        if address not in self.settings.manual_peers:
            if len(self.settings.manual_peers) >= MAX_MANUAL_PEERS:
                raise NetworkError(
                    "too many manual peer addresses; remove one first")
            self.settings.manual_peers.append(address)
            save_settings(self.data_dir, self.settings)
        self.wake()
        return address

    def remove_manual_peer(self, address: str) -> None:
        self.settings.manual_peers = [
            a for a in self.settings.manual_peers if a != address]
        save_settings(self.data_dir, self.settings)

    def add_meeting_point(self, address: str) -> str:
        address = self._checked_new_address(address)
        if address not in self.settings.meeting_points:
            if len(self.settings.meeting_points) >= MAX_MEETING_POINTS:
                raise NetworkError(
                    "too many meeting points; remove one first")
            self.settings.meeting_points.append(address)
            save_settings(self.data_dir, self.settings)
        self.wake()
        return address

    def remove_meeting_point(self, address: str) -> None:
        self.settings.meeting_points = [
            a for a in self.settings.meeting_points if a != address]
        save_settings(self.data_dir, self.settings)

    def import_invite(self, data: bytes) -> dict:
        """Import a directory / invite file: learn its shelves.

        Learning dials nobody by itself; the next round (pulled
        forward when connected) syncs from the public addresses,
        and from local-network addresses only when the reader
        allowed those.
        """
        if len(data) > MAX_DIRECTORY_BYTES:
            raise NetworkError("that invite file is too large")
        try:
            report = import_directory(self.node, data)
        except ValueError:
            raise NetworkError(
                "that file is not a valid LIV invite or directory; "
                "nothing was learned from it") from None
        self.wake()
        return {"learned": report.learned, "entries": report.entries,
                "rejected": report.rejected,
                "expired": report.expired}

    def invite_bytes(self) -> bytes:
        """A signed directory file to hand to another person: this
        shelf's announcement plus the shelves it knows."""
        if not self.settings.enabled or not self.running:
            raise NetworkError(
                "connect to the network first, then download an "
                "invite to hand to someone")
        identity = self._node_identity()
        announcements = []
        own = self._refresh_announcement(for_invite=True)
        if own is not None:
            announcements.append(own)
        for peer in self.node.known_peers():
            if peer.node_key != identity.public_key_hex:
                announcements.append(peer)
        directory = publish_directory(
            identity, "LIV shelf invite", announcements[:1000])
        return serialize_directory(directory)

    def update_options(self, *, allow_lan: bool,
                       try_port_mapping: bool, serve_port: int,
                       download_cap_gb: float) -> None:
        if not _is_int(serve_port) or not 1024 <= serve_port <= 65535:
            raise NetworkError(
                "the shelf port must be a number between 1024 and "
                "65535")
        if isinstance(download_cap_gb, bool) \
                or not isinstance(download_cap_gb, (int, float)) \
                or not math.isfinite(download_cap_gb) \
                or download_cap_gb < 0 or download_cap_gb > 100000:
            raise NetworkError("that download limit does not work")
        with self._lifecycle_lock:
            port_changed = serve_port != self.settings.serve_port
            self.settings.allow_lan = bool(allow_lan)
            self.settings.try_port_mapping = bool(try_port_mapping)
            self.settings.serve_port = serve_port
            self.settings.download_cap_bytes = int(
                download_cap_gb * 1024**3)
            save_settings(self.data_dir, self.settings)
            if port_changed and self.running:
                self._stop()
                self._start()
            elif self.running:
                self._refresh_announcement()
                self.wake()

    def status(self) -> dict:
        known = self._known_peer_count()
        return {
            "enabled": self.settings.enabled,
            "running": self.running,
            "syncing": self.syncing,
            "serve_port": self.actual_port or self.settings.serve_port,
            "addresses": self.own_addresses(),
            "peers_known": known,
            "peers_tried_last": self.peers_tried_last,
            "peers_reached_last": self.peers_reached_last,
            "last_sync_at": self.settings.last_sync_at,
            "last_new_works": self.settings.last_new_works,
            "total_new_works": self.settings.total_new_works,
            "downloaded_bytes": self.settings.downloaded_bytes,
            "download_cap_bytes": self.settings.download_cap_bytes,
            "mapping_note": self.mapping_note,
            "last_error": self.last_error,
            "allow_lan": self.settings.allow_lan,
            "try_port_mapping": self.settings.try_port_mapping,
            "manual_peers": list(self.settings.manual_peers),
            "meeting_points": list(self.settings.meeting_points),
            "sync_interval_seconds":
                self.settings.sync_interval_seconds,
        }


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None
