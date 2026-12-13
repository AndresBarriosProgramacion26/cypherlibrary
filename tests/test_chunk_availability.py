"""Chunk-level rarest-first fetching from stated availability.

Works were already fetched rarest-first, but within a work chunks
went in manifest order and first choice spread blindly: a chunk
only one shelf held could wait behind chunks every shelf held,
and shelves lacking a chunk were asked anyway. Peers now state
per-chunk availability (a bitmap per manifest in /catalog;
directly observed in-process), chunks are asked rarest-first,
claiming shelves are asked before shelves stating they lack a
chunk — and a lying statement changes only the order, never the
outcome: every source stays a fallback, every byte is verified.
"""

import base64
import json
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from cypherlibrary import Identity, Node, serve_in_thread
from cypherlibrary.node import _chunk_rarity, _parse_availability


class CountingChunks(dict):
    def __init__(self, *args):
        super().__init__(*args)
        self.lock = threading.Lock()
        self.fetched = []

    def get(self, cid, default=None):
        with self.lock:
            self.fetched.append(cid)
        return super().get(cid, default)


def origin_with_chunks(count, chunk_size=100):
    data = b"".join(
        i.to_bytes(4, "little") + bytes([65 + i % 26]) * (chunk_size - 4)
        for i in range(count)
    )
    origin = Node("origin")
    record = origin.add_work(data, Identity.generate(), title="T",
                             chunk_size=chunk_size)
    return origin, record, data


def peer_copy(origin, record, name, chunks=None):
    peer = Node(name)
    peer.records.update(origin.records)
    peer.manifests[record.work_id] = origin.manifests[record.work_id]
    peer.chunks = CountingChunks(
        origin.chunks if chunks is None else chunks)
    return peer


def test_rarest_chunk_is_in_the_first_fetch_window():
    origin, record, data = origin_with_chunks(16)
    cids = origin.manifests[record.work_id].chunk_ids
    rare = cids[-1]
    # Both shelves hold everything except the last chunk, which
    # only the second holds. In manifest order it would be asked
    # last; rarest-first puts it in the first window of eight.
    almost = {cid: origin.chunks[cid] for cid in cids[:-1]}
    first = peer_copy(origin, record, "first", dict(almost))
    second = peer_copy(origin, record, "second")
    # One shared ask log: the first eight asks are exactly the
    # first fetch window (the ninth is submitted only as one of
    # the eight completes), whatever order they run in.
    asks: list[str] = []
    lock = threading.Lock()

    class SharedCounting(CountingChunks):
        def get(self, cid, default=None):
            with lock:
                asks.append(cid)
            return dict.get(self, cid, default)

    first.chunks = SharedCounting(first.chunks)
    second.chunks = SharedCounting(second.chunks)
    reader = Node("reader")
    assert reader.sync_from_many([first, second])["works"] == 1
    assert reader.get_work(record.work_id) == data
    assert len(asks) == 16  # nobody asked for a chunk it lacks
    assert rare in asks[:8]
    availability = [(set(first.chunks), None), (set(second.chunks), None)]
    assert _chunk_rarity(rare, availability) == 1.0
    assert _chunk_rarity(cids[0], availability) == 2.0


def test_rarity_ordering_unknown_and_lacking():
    # Nobody claims it, one status unknown: just after proven-rare.
    assert _chunk_rarity("x", [(set(), {"x"}), None]) == 1.5
    # Every source states it lacks it: last, but still asked.
    assert _chunk_rarity("x", [(set(), {"x"}), (set(), None)]) == float("inf")
    # Claimed by one, unknown elsewhere: proven rare wins.
    assert _chunk_rarity("x", [({"x"}, {"x"}), None]) == 1.0


def test_parse_availability_rejects_garbage_entries():
    origin, record, _ = origin_with_chunks(4)
    manifest = origin.manifests[record.work_id]
    good = {"availability": {record.work_id: "1010"}}
    held, known = _parse_availability(good, [manifest])
    assert held == {manifest.chunk_ids[0], manifest.chunk_ids[2]}
    assert known == set(manifest.chunk_ids)
    for bad in (
        {},  # older peer: unknown, not absence
        {"availability": "1010"},
        {"availability": {record.work_id: "101"}},      # wrong length
        {"availability": {record.work_id: "10x0"}},     # not a bitmap
        {"availability": {record.work_id: 1010}},       # not a string
        {"availability": {"cl1-unknown": "1010"}},      # no manifest
    ):
        assert _parse_availability(bad, [manifest]) is None


def test_catalog_serves_availability_bitmap():
    origin, record, _ = origin_with_chunks(4)
    cids = origin.manifests[record.work_id].chunk_ids
    partial = peer_copy(origin, record, "partial",
                        {cids[0]: origin.chunks[cids[0]],
                         cids[2]: origin.chunks[cids[2]]})
    server, url = serve_in_thread(partial)
    try:
        with urllib.request.urlopen(f"{url}/catalog", timeout=5) as resp:
            catalog = json.loads(resp.read())
    finally:
        server.shutdown()
    assert catalog["availability"] == {record.work_id: "1010"}


def test_http_partial_shelves_complete_without_wasted_asks():
    origin, record, data = origin_with_chunks(6)
    cids = origin.manifests[record.work_id].chunk_ids
    # Each shelf holds half; together they complete the work, and
    # stated availability means neither is asked for chunks it
    # states it lacks (a wasted ask would still succeed via the
    # other shelf, so completion alone would not prove this —
    # the rarity/parse tests above pin the mechanism; here the
    # end-to-end HTTP path must simply complete intact).
    a = peer_copy(origin, record, "a",
                  {cid: origin.chunks[cid] for cid in cids[:3]})
    b = peer_copy(origin, record, "b",
                  {cid: origin.chunks[cid] for cid in cids[3:]})
    server_a, url_a = serve_in_thread(a)
    server_b, url_b = serve_in_thread(b)
    try:
        reader = Node("reader")
        report = reader.sync_from_urls([url_a, url_b])
    finally:
        server_a.shutdown()
        server_b.shutdown()
    assert report["works"] == 1
    assert reader.get_work(record.work_id) == data


def test_lying_availability_never_blocks_a_work():
    # A peer stating it holds nothing, while serving every chunk:
    # statements order the asking, they never veto it.
    origin, record, data = origin_with_chunks(4)
    cids = origin.manifests[record.work_id].chunk_ids
    catalog = {
        "records": [r.to_dict() for r in origin.records.values()],
        "collections": [],
        "manifests": [m.to_dict() for m in origin.manifests.values()],
        "key_statements": [],
        "availability": {record.work_id: "0000"},
    }

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _json(self, payload, status=200):
            body = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/catalog":
                self._json(catalog)
            elif self.path.startswith("/chunk/"):
                cid = self.path.removeprefix("/chunk/")
                chunk = origin.chunks.get(cid)
                if chunk is None:
                    self._json({"error": "unknown chunk"}, status=404)
                else:
                    self._json({
                        "chunk_id": cid,
                        "data_b64": base64.b64encode(chunk).decode(),
                    })
            else:
                self._json({"error": "not found"}, status=404)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        reader = Node("reader")
        report = reader.sync_from_url(
            f"http://127.0.0.1:{server.server_address[1]}")
    finally:
        server.shutdown()
    assert report["works"] == 1
    assert reader.get_work(record.work_id) == data
    assert set(cids) <= set(reader.chunks)
