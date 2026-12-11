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
from .search import search_records
from .work import (
    DEFAULT_CHUNK_SIZE,
    IntegrityError,
    Manifest,
    assemble_work,
    chunk_id_for,
    split_work,
)


class Node:
    """One volunteer's shelf.

    ``path``: optional directory for on-disk persistence (records,
    collections, manifests, chunks). Without it the node is in-memory.
    ``accept_work``: policy deciding which works this node pins when
    syncing. Default: pin everything offered. Catalog records and
    collections are always replicated (they are small); chunks follow
    the pinning policy.
    """

    def __init__(
        self,
        name: str = "node",
        path: str | Path | None = None,
        accept_work: Callable[[CatalogRecord], bool] | None = None,
    ) -> None:
        self.name = name
        self.path = Path(path) if path else None
        self.accept_work = accept_work or (lambda record: True)
        self.records: dict[str, CatalogRecord] = {}
        self.collections: dict[str, Collection] = {}
        self.manifests: dict[str, Manifest] = {}
        self.chunks: dict[str, bytes] = {}
        self.pinned: set[str] = set()
        if self.path:
            self.path.mkdir(parents=True, exist_ok=True)
            self._load()

    # -- persistence ----------------------------------------------------
    def _load(self) -> None:
        assert self.path is not None
        records_file = self.path / "records.json"
        if records_file.exists():
            for data in json.loads(records_file.read_text(encoding="utf-8")):
                record = CatalogRecord.from_dict(data)
                if record.verify():
                    self.records[record.record_id] = record
        collections_file = self.path / "collections.json"
        if collections_file.exists():
            for data in json.loads(collections_file.read_text(encoding="utf-8")):
                collection = Collection.from_dict(data)
                if collection.verify():
                    self.collections[collection.collection_id] = collection
        manifests_file = self.path / "manifests.json"
        if manifests_file.exists():
            for data in json.loads(manifests_file.read_text(encoding="utf-8")):
                manifest = Manifest.from_dict(data)
                self.manifests[manifest.work_id] = manifest
        pinned_file = self.path / "pinned.json"
        if pinned_file.exists():
            self.pinned = set(json.loads(pinned_file.read_text(encoding="utf-8")))
        chunk_dir = self.path / "chunks"
        if chunk_dir.exists():
            for chunk_file in chunk_dir.iterdir():
                self.chunks[chunk_file.name] = chunk_file.read_bytes()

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
        }

    # -- sync (gossip) ---------------------------------------------------
    def _ingest(self, records, collections, manifests, chunk_source) -> dict:
        """Shared ingest path for in-process and HTTP sync.

        ``chunk_source(chunk_id) -> bytes | None`` fetches one chunk.
        Every record/collection signature and every chunk hash is
        verified; anything that fails is refused, never stored.
        """
        report = {"records": 0, "collections": 0, "works": 0, "chunks": 0, "rejected": 0}
        for collection in collections:
            if self.add_collection(collection):
                report["collections"] += 1
            elif not collection.verify():
                report["rejected"] += 1
        wanted: dict[str, CatalogRecord] = {}
        for record in records:
            if not record.verify():
                report["rejected"] += 1
                continue
            if self.add_record(record):
                report["records"] += 1
            if self.accept_work(record):
                wanted[record.work_id] = record
        for work_id, record in wanted.items():
            manifest = manifests.get(work_id)
            if manifest is None:
                continue
            if manifest.merkle_root != record.merkle_root or manifest.chunk_count != record.chunk_count:
                report["rejected"] += 1
                continue
            self.manifests[work_id] = manifest
            complete = True
            for cid in manifest.chunk_ids:
                if cid in self.chunks:
                    continue
                data = chunk_source(cid)
                if data is None or chunk_id_for(data) != cid:
                    report["rejected"] += 1
                    complete = False
                    continue
                self.chunks[cid] = data
                report["chunks"] += 1
            if complete and self.has_work(work_id):
                if work_id not in self.pinned:
                    report["works"] += 1
                self.pinned.add(work_id)
        self._save()
        return report

    def sync_from(self, other: "Node") -> dict:
        """Pull catalog, collections, and pinned works from a peer node."""
        return self._ingest(
            list(other.records.values()),
            list(other.collections.values()),
            dict(other.manifests),
            lambda cid: other.chunks.get(cid),
        )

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
                elif self.path == "/catalog":
                    self._json({
                        "records": [r.to_dict() for r in node.records.values()],
                        "collections": [c.to_dict() for c in node.collections.values()],
                        "manifests": [m.to_dict() for m in node.manifests.values()],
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
        """Pull from a peer node over HTTP, verifying everything."""
        base = base_url.rstrip("/")

        def fetch_json(url: str):
            with urllib.request.urlopen(url, timeout=timeout) as response:
                return json.loads(response.read().decode("utf-8"))

        catalog = fetch_json(f"{base}/catalog")
        records = [CatalogRecord.from_dict(d) for d in catalog.get("records", [])]
        collections = [Collection.from_dict(d) for d in catalog.get("collections", [])]
        manifests = {}
        for data in catalog.get("manifests", []):
            try:
                manifest = Manifest.from_dict(data)
            except IntegrityError:
                continue
            manifests[manifest.work_id] = manifest

        def chunk_source(cid: str):
            try:
                payload = fetch_json(f"{base}/chunk/{cid}")
            except Exception:
                return None
            return base64.b64decode(payload["data_b64"])

        return self._ingest(records, collections, manifests, chunk_source)


def serve_in_thread(node: Node, host: str = "127.0.0.1", port: int = 0):
    """Start a node's HTTP server in a background thread (tests/demo)."""
    server = node.make_server(host, port)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://{host}:{server.server_address[1]}"
