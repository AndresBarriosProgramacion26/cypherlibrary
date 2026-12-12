"""Volunteer nodes: store, pinning policy, gossip sync, HTTP serving.

A node is a volunteer's shelf. It replicates catalog records and
collections from peers, and stores the actual chunks for the works it
chooses to pin. That choice is the node's own: there is no central
delete switch, and equally no one can force a volunteer to host a work.
A work survives exactly as long as at least one node keeps pinning it —
which is why the network wants many small nodes, not a few big ones.

Sync is pull-based gossip: a node asks a peer what it has, verifies
every signature and hash, and keeps what its policy accepts. The same
sync runs in-process (tests, demo) and over plain HTTP between real
machines (``serve`` + ``sync_from_url``).
"""

from __future__ import annotations

import base64
import json
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable

from .catalog import CatalogRecord, Collection, record_for_work
from .identity import Identity
from .peers import PeerAnnouncement, PeerDirectory, is_public_address
from .search import search_records
from .work import (
    DEFAULT_CHUNK_SIZE,
    MAX_CHUNK_SIZE,
    IntegrityError,
    Manifest,
    assemble_work,
    chunk_id_for,
    is_hex,
    is_valid_work_id,
    split_work,
)

# Per-sync ingest caps and HTTP response caps: a peer is untrusted, so
# neither its catalog nor a single chunk response may be unbounded.
MAX_RECORDS_PER_SYNC = 100_000
MAX_COLLECTIONS_PER_SYNC = 10_000
MAX_PEERS_PER_SYNC = 1_000
MAX_KNOWN_PEERS = 1_000
MAX_CATALOG_BYTES = 64 * 1024**2
MAX_PEERS_BYTES = 4 * 1024**2
# A chunk is at most MAX_CHUNK_SIZE bytes; base64 inflates by 4/3.
MAX_CHUNK_RESPONSE_BYTES = MAX_CHUNK_SIZE * 4 // 3 + 4096


class Node:
    """One volunteer's shelf.

    ``path``: optional directory for on-disk persistence (records,
    collections, manifests, chunks). Without it the node is in-memory.
    ``accept_work``: policy deciding which works this node pins when
    syncing. Default: pin everything offered. Catalog records and
    collections are always replicated (they are small); chunks follow
    the pinning policy.
    ``max_storage_bytes``: optional disk budget for chunks. When set,
    sync refuses works that would push stored chunks past the budget
    (counted as ``skipped`` in the sync report) instead of filling
    the volunteer's disk. Default: no budget — pin selectively.
    """

    def __init__(
        self,
        name: str = "node",
        path: str | Path | None = None,
        accept_work: Callable[[CatalogRecord], bool] | None = None,
        max_storage_bytes: int | None = None,
    ) -> None:
        self.name = name
        self.path = Path(path) if path else None
        self.accept_work = accept_work or (lambda record: True)
        self.max_storage_bytes = max_storage_bytes
        self.records: dict[str, CatalogRecord] = {}
        self.collections: dict[str, Collection] = {}
        self.manifests: dict[str, Manifest] = {}
        self.chunks: dict[str, bytes] = {}
        self.pinned: set[str] = set()
        self.peers: dict[str, PeerAnnouncement] = {}
        if self.path:
            self.path.mkdir(parents=True, exist_ok=True)
            self._load()

    # -- persistence ----------------------------------------------------
    def _load(self) -> None:
        """Load persisted state, refusing anything that no longer
        verifies. A corrupt or tampered file must not crash the node
        or poison its shelf: bad entries are skipped, good ones load.
        Chunk files are re-hashed, so bytes that do not match their
        file name are never served as that chunk."""
        assert self.path is not None

        def load_list(filename: str) -> list:
            file = self.path / filename
            if not file.exists():
                return []
            try:
                data = json.loads(file.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return []
            return data if isinstance(data, list) else []

        for data in load_list("records.json"):
            if isinstance(data, dict):
                record = CatalogRecord.from_dict(data)
                if record.verify():
                    self.records[record.record_id] = record
        for data in load_list("collections.json"):
            if isinstance(data, dict):
                collection = Collection.from_dict(data)
                if collection.verify():
                    self.collections[collection.collection_id] = collection
        for data in load_list("manifests.json"):
            try:
                manifest = Manifest.from_dict(data)
            except IntegrityError:
                continue
            self.manifests[manifest.work_id] = manifest
        self.pinned = {
            work_id for work_id in load_list("pinned.json")
            if is_valid_work_id(work_id)
        }
        for data in load_list("peers.json"):
            if isinstance(data, dict):
                announcement = PeerAnnouncement.from_dict(data)
                if announcement.verify() and announcement.is_fresh():
                    self.peers[announcement.node_key] = announcement
        chunk_dir = self.path / "chunks"
        if chunk_dir.exists():
            for chunk_file in chunk_dir.iterdir():
                if not is_hex(chunk_file.name, 64) or not chunk_file.is_file():
                    continue
                try:
                    data = chunk_file.read_bytes()
                except OSError:
                    continue
                if chunk_id_for(data) == chunk_file.name:
                    self.chunks[chunk_file.name] = data

    def _save(self) -> None:
        if not self.path:
            return
        (self.path / "records.json").write_text(
            json.dumps([r.to_dict() for r in self.records.values()], ensure_ascii=False, indent=1),
            encoding="utf-8",
        )
        (self.path / "collections.json").write_text(
            json.dumps([c.to_dict() for c in self.collections.values()], ensure_ascii=False, indent=1),
            encoding="utf-8",
        )
        (self.path / "manifests.json").write_text(
            json.dumps([m.to_dict() for m in self.manifests.values()], indent=1),
            encoding="utf-8",
        )
        (self.path / "pinned.json").write_text(
            json.dumps(sorted(self.pinned), indent=1), encoding="utf-8"
        )
        (self.path / "peers.json").write_text(
            json.dumps([p.to_dict() for p in self.peers.values()], ensure_ascii=False, indent=1),
            encoding="utf-8",
        )
        chunk_dir = self.path / "chunks"
        chunk_dir.mkdir(exist_ok=True)
        for cid, data in self.chunks.items():
            chunk_file = chunk_dir / cid
            if not chunk_file.exists():
                chunk_file.write_bytes(data)

    # -- adding works ---------------------------------------------------
    def add_work(
        self,
        data: bytes,
        identity: Identity,
        *,
        title: str,
        chunk_size: int = DEFAULT_CHUNK_SIZE,
        **metadata,
    ) -> CatalogRecord:
        """Add a work's bytes plus a signed catalog record, and pin it.

        Adding the same bytes again returns a record for the same work
        ID and stores no duplicate chunks (deduplication by hash).
        """
        manifest, chunks = split_work(data, chunk_size=chunk_size)
        self.manifests[manifest.work_id] = manifest
        self.chunks.update(chunks)
        self.pinned.add(manifest.work_id)
        record = record_for_work(manifest, identity, title=title, **metadata)
        self.records[record.record_id] = record
        self._save()
        return record

    def add_record(self, record: CatalogRecord) -> bool:
        """Accept a catalog record if its signature verifies."""
        if not record.verify():
            return False
        is_new = record.record_id not in self.records
        self.records[record.record_id] = record
        if is_new:
            self._save()
        return is_new

    def add_collection(self, collection: Collection) -> bool:
        if not collection.verify():
            return False
        is_new = collection.collection_id not in self.collections
        self.collections[collection.collection_id] = collection
        if is_new:
            self._save()
        return is_new

    def publish_collection(
        self, identity: Identity, name: str, work_ids: list[str], description: str = ""
    ) -> Collection:
        collection = Collection(name=name, description=description, work_ids=list(work_ids))
        collection.sign_with(identity)
        self.add_collection(collection)
        return collection

    # -- peer discovery ---------------------------------------------------
    def add_peer_announcement(
        self, announcement: PeerAnnouncement, now: int | None = None
    ) -> bool:
        """Learn a peer from its signed announcement. Returns True if
        stored. Refused: unverifiable, expired or future-dated, older
        than the announcement already held for that key (replay cannot
        roll a peer back to a stale address), or beyond the known-peer
        cap (announcements are cheap to mint; storage is not)."""
        if not isinstance(announcement, PeerAnnouncement):
            return False
        if not announcement.verify() or not announcement.is_fresh(now):
            return False
        held = self.peers.get(announcement.node_key)
        if held is not None and announcement.created_at <= held.created_at:
            return False
        if held is None and len(self.peers) >= MAX_KNOWN_PEERS:
            return False
        self.peers[announcement.node_key] = announcement
        self._save()
        return True

    def add_peer_directory(
        self, directory: PeerDirectory, now: int | None = None
    ) -> int:
        """Learn peers from a directory the operator chose to read.
        Returns how many announcements were stored."""
        return sum(
            1 for entry in directory.entries(now)
            if self.add_peer_announcement(entry, now=now)
        )

    def known_peers(self, now: int | None = None) -> list[PeerAnnouncement]:
        """Fresh announcements this node has learned, oldest first.
        Expired ones are pruned, not merely hidden."""
        expired = [key for key, peer in self.peers.items() if not peer.is_fresh(now)]
        for key in expired:
            del self.peers[key]
        if expired:
            self._save()
        return sorted(self.peers.values(), key=lambda peer: peer.created_at)

    def sync_from_known_peers(
        self, allow_private: bool = False, timeout: float = 10.0
    ) -> dict:
        """Sync from every known peer, one address each. This is the
        explicit operator action discovery feeds: learning an
        announcement never dials it on its own. Non-public literal
        addresses (loopback/private/reserved, ``.local`` names) are
        skipped unless ``allow_private`` — a hostile announcement must
        not turn this node into a probe of its own local network; LAN
        volunteers opt in knowingly. A dead or hostile peer is counted
        and skipped, never aborts the rest."""
        report = {"peers_tried": 0, "peers_synced": 0, "peers_failed": 0,
                  "peers_skipped_private": 0, "records": 0, "works": 0}
        for peer in self.known_peers():
            address = next(
                (a for a in peer.addresses if allow_private or is_public_address(a)),
                None,
            )
            if address is None:
                report["peers_skipped_private"] += 1
                continue
            report["peers_tried"] += 1
            try:
                result = self.sync_from_url(address, timeout=timeout)
            except Exception:
                report["peers_failed"] += 1
                continue
            report["peers_synced"] += 1
            report["records"] += result["records"]
            report["works"] += result["works"]
        return report

    # -- reading ---------------------------------------------------------
    def has_work(self, work_id: str) -> bool:
        manifest = self.manifests.get(work_id)
        return bool(manifest) and all(cid in self.chunks for cid in manifest.chunk_ids)

    def get_work(self, work_id: str) -> bytes:
        """Retrieve and verify a work. Raises IntegrityError if chunks
        are missing or any hash fails; KeyError if unknown here."""
        manifest = self.manifests.get(work_id)
        if manifest is None:
            raise KeyError(f"unknown work {work_id}")
        return assemble_work(manifest, self.chunks)

    def records_for(self, work_id: str) -> list[CatalogRecord]:
        return [r for r in self.records.values() if r.work_id == work_id]

    def editions_of(self, work_id: str) -> list[CatalogRecord]:
        """Records linked to this work as another edition, either way."""
        linked = []
        for record in self.records.values():
            if record.edition_of == work_id:
                linked.append(record)
            elif record.work_id == work_id and record.edition_of:
                linked.extend(self.records_for(record.edition_of))
        return linked

    def search(self, query: str, limit: int = 50) -> list[CatalogRecord]:
        return search_records(list(self.records.values()), query, limit=limit)

    def stats(self) -> dict:
        return {
            "name": self.name,
            "records": len(self.records),
            "collections": len(self.collections),
            "works_pinned": len(self.pinned),
            "works_held": sum(1 for wid in self.manifests if self.has_work(wid)),
            "chunks": len(self.chunks),
            "chunk_bytes": sum(len(c) for c in self.chunks.values()),
            "known_peers": len(self.known_peers()),
        }

    # -- sync (gossip) ---------------------------------------------------
    def _holds_verified(self, work_id: str) -> bool:
        """True if this node already holds the work and it verifies."""
        if not self.has_work(work_id):
            return False
        try:
            self.get_work(work_id)
        except IntegrityError:
            return False
        return True

    def _ingest(self, records, collections, manifests, chunk_source) -> dict:
        """Shared ingest path for in-process and HTTP sync.

        ``chunk_source(chunk_id) -> bytes | None`` fetches one chunk.
        Records and collections must be structurally valid and signed.
        A work is pinned only after its chunks have been fetched into
        staging and the assembled bytes hash to the work ID: a peer
        offering a manifest whose chunks assemble into something else
        (manifest poisoning) can neither replace a manifest already
        held nor get garbage pinned, and its staged chunks are
        discarded rather than stored.
        """
        report = {"records": 0, "collections": 0, "works": 0,
                  "chunks": 0, "rejected": 0, "skipped": 0}
        for collection in list(collections)[:MAX_COLLECTIONS_PER_SYNC]:
            if self.add_collection(collection):
                report["collections"] += 1
            elif not collection.verify():
                report["rejected"] += 1
        wanted: dict[str, list[CatalogRecord]] = {}
        for record in list(records)[:MAX_RECORDS_PER_SYNC]:
            if not record.verify():
                report["rejected"] += 1
                continue
            if self.add_record(record):
                report["records"] += 1
            if self.accept_work(record):
                wanted.setdefault(record.work_id, []).append(record)
        stored_bytes = sum(len(c) for c in self.chunks.values())
        for work_id, candidates in wanted.items():
            if self._holds_verified(work_id):
                if work_id not in self.pinned:
                    self.pinned.add(work_id)
                    report["works"] += 1
                continue
            manifest = manifests.get(work_id)
            if manifest is None:
                continue
            if not isinstance(manifest, Manifest) or not manifest.validate() \
                    or manifest.work_id != work_id:
                report["rejected"] += 1
                continue
            # The manifest must match at least one signed record for
            # this work (size, Merkle root, and chunk count).
            if not any(
                manifest.merkle_root == r.merkle_root
                and manifest.chunk_count == r.chunk_count
                and manifest.size == r.size
                for r in candidates
            ):
                report["rejected"] += 1
                continue
            staged: dict[str, bytes] = {}
            complete = True
            for index, cid in enumerate(manifest.chunk_ids):
                if cid in self.chunks or cid in staged:
                    continue
                data = chunk_source(cid)
                if (
                    data is None
                    or not isinstance(data, (bytes, bytearray))
                    or len(data) != manifest.expected_chunk_length(index)
                    or chunk_id_for(bytes(data)) != cid
                ):
                    report["rejected"] += 1
                    complete = False
                    break
                staged[cid] = bytes(data)
            if not complete:
                continue
            try:
                assemble_work(manifest, {**self.chunks, **staged})
            except IntegrityError:
                # Chunks hash individually but do not assemble into
                # this work: refuse, keep any manifest already held.
                report["rejected"] += 1
                continue
            new_bytes = sum(len(c) for c in staged.values())
            if self.max_storage_bytes is not None \
                    and stored_bytes + new_bytes > self.max_storage_bytes:
                report["skipped"] += 1
                continue
            self.chunks.update(staged)
            stored_bytes += new_bytes
            report["chunks"] += len(staged)
            self.manifests[work_id] = manifest
            if work_id not in self.pinned:
                report["works"] += 1
            self.pinned.add(work_id)
        self._save()
        return report

    def sync_from(self, other: "Node") -> dict:
        """Pull catalog, collections, and pinned works from a peer node,
        and learn the peer announcements it knows (discovery gossip:
        each shelf you sync with can introduce you to others, and every
        introduction still has to verify under its own key)."""
        report = self._ingest(
            list(other.records.values()),
            list(other.collections.values()),
            dict(other.manifests),
            lambda cid: other.chunks.get(cid),
        )
        report["peers"] = sum(
            1 for announcement in list(other.peers.values())[:MAX_PEERS_PER_SYNC]
            if self.add_peer_announcement(announcement)
        )
        return report

    def sync_with(self, other: "Node") -> tuple[dict, dict]:
        """Bidirectional gossip: both nodes end up holding the union."""
        mine = self.sync_from(other)
        theirs = other.sync_from(self)
        return mine, theirs

    # -- HTTP serving ----------------------------------------------------
    def make_server(self, host: str = "127.0.0.1", port: int = 0) -> ThreadingHTTPServer:
        node = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):  # keep test/demo output clean
                pass

            def _json(self, payload, status=200):
                body = json.dumps(payload).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path == "/info":
                    self._json({"name": node.name, "protocol": "cypherlibrary/0.1", **node.stats()})
                elif self.path == "/peers":
                    self._json({
                        "peers": [p.to_dict() for p in node.known_peers() if p.validate()],
                    })
                elif self.path == "/catalog":
                    # Never serve structurally invalid state: a bad
                    # entry must not crash /catalog for every peer.
                    self._json({
                        "records": [r.to_dict() for r in node.records.values() if r.validate()],
                        "collections": [c.to_dict() for c in node.collections.values() if c.validate()],
                        "manifests": [m.to_dict() for m in node.manifests.values() if m.validate()],
                    })
                elif self.path.startswith("/chunk/"):
                    cid = self.path.removeprefix("/chunk/")
                    data = node.chunks.get(cid)
                    if data is None:
                        self._json({"error": "unknown chunk"}, status=404)
                    else:
                        self._json({"chunk_id": cid, "data_b64": base64.b64encode(data).decode()})
                else:
                    self._json({"error": "not found"}, status=404)

        return ThreadingHTTPServer((host, port), Handler)

    def serve(self, host: str = "127.0.0.1", port: int = 8788) -> None:
        server = self.make_server(host, port)
        print(f"{self.name} serving on http://{host}:{server.server_address[1]} (Ctrl+C to stop)")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()

    def sync_from_url(self, base_url: str, timeout: float = 10.0) -> dict:
        """Pull from a peer node over HTTP, verifying everything.

        Responses are size-capped and parsed defensively: one
        malformed record, collection, or manifest from a hostile or
        buggy peer is refused, never crashes the sync.
        """
        base = base_url.rstrip("/")

        def fetch_json(url: str, max_bytes: int):
            with urllib.request.urlopen(url, timeout=timeout) as response:
                body = response.read(max_bytes + 1)
            if len(body) > max_bytes:
                raise IntegrityError(f"peer response over {max_bytes} bytes")
            return json.loads(body.decode("utf-8"))

        catalog = fetch_json(f"{base}/catalog", MAX_CATALOG_BYTES)
        if not isinstance(catalog, dict):
            raise IntegrityError("peer catalog is not an object")

        def parse_list(key, factory):
            items = catalog.get(key, [])
            if not isinstance(items, list):
                return []
            parsed = []
            for data in items:
                if isinstance(data, dict):
                    try:
                        parsed.append(factory(data))
                    except Exception:
                        continue
            return parsed

        records = parse_list("records", CatalogRecord.from_dict)
        collections = parse_list("collections", Collection.from_dict)
        manifests = {}
        for manifest in parse_list("manifests", Manifest.from_dict):
            manifests[manifest.work_id] = manifest

        def chunk_source(cid: str):
            try:
                payload = fetch_json(f"{base}/chunk/{cid}", MAX_CHUNK_RESPONSE_BYTES)
                return base64.b64decode(payload["data_b64"], validate=True)
            except Exception:
                return None

        report = self._ingest(records, collections, manifests, chunk_source)
        # Discovery gossip, best-effort: an older peer without /peers,
        # or a hostile one serving garbage there, must not fail a sync
        # that already succeeded. Learned announcements are verified
        # and capped like any other ingest, and learning one never
        # dials it (see sync_from_known_peers).
        report["peers"] = 0
        try:
            payload = fetch_json(f"{base}/peers", MAX_PEERS_BYTES)
            entries = payload.get("peers", []) if isinstance(payload, dict) else []
            if isinstance(entries, list):
                for data in entries[:MAX_PEERS_PER_SYNC]:
                    if isinstance(data, dict) and self.add_peer_announcement(
                        PeerAnnouncement.from_dict(data)
                    ):
                        report["peers"] += 1
        except Exception:
            pass
        return report

def serve_in_thread(node: Node, host: str = "127.0.0.1", port: int = 0):
    """Start a node's HTTP server in a background thread (tests/demo)."""
    server = node.make_server(host, port)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://{host}:{server.server_address[1]}"
