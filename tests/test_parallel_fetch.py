"""Parallel chunk fetching (v0.2 resumable-fetch item, second half).

Fetching was sequential per chunk: a large book from a distant shelf
paid a full round trip per 256 KiB even with bandwidth to spare.
These tests lock in bounded pipelining — several chunk requests in
flight at once, never more than the cap — with the semantics
unchanged apart from load-spread first choices (see
test_load_spreading.py): fallbacks in order per chunk, corrupt offers counted
and routed around, missing chunks leave the work pending, a repeated
chunk ID is fetched once, and reputation outcomes recorded from the
fetch workers are not lost.
"""

import threading
import time
from concurrent.futures import ThreadPoolExecutor

from cypherlibrary import Identity, Node, serve_in_thread
from cypherlibrary.node import MAX_PARALLEL_CHUNK_FETCHES
from cypherlibrary.reputation import ReputationBook


class SlowChunks(dict):
    """A chunk store whose reads overlap measurably, recording the
    most reads ever in flight at once."""

    def __init__(self, *args, delay=0.05):
        super().__init__(*args)
        self.delay = delay
        self.lock = threading.Lock()
        self.in_flight = 0
        self.max_in_flight = 0
        self.fetched = []

    def get(self, cid, default=None):
        with self.lock:
            self.in_flight += 1
            self.max_in_flight = max(self.max_in_flight, self.in_flight)
            self.fetched.append(cid)
        try:
            time.sleep(self.delay)
            return super().get(cid, default)
        finally:
            with self.lock:
                self.in_flight -= 1


def origin_with_chunks(count, chunk_size=100):
    data = b"".join(bytes([65 + i % 26]) * chunk_size for i in range(count))
    # Distinct bytes per chunk so no chunk ID repeats.
    data = b"".join(
        i.to_bytes(4, "little") + bytes([65 + i % 26]) * (chunk_size - 4)
        for i in range(count)
    )
    origin = Node("origin")
    record = origin.add_work(data, Identity.generate(), title="T",
                             chunk_size=chunk_size)
    return origin, record, data


def test_chunk_requests_pipeline_up_to_the_cap():
    origin, record, data = origin_with_chunks(24)
    origin.chunks = SlowChunks(origin.chunks)
    reader = Node("reader")
    report = reader.sync_from(origin)
    assert report["works"] == 1 and report["chunks"] == 24
    assert reader.get_work(record.work_id) == data
    # Requests really overlapped (not one round trip at a time)...
    assert origin.chunks.max_in_flight >= 4
    # ...and never past the bound that keeps a serving shelf's
    # chunk rate budget and unverified bytes in check.
    assert origin.chunks.max_in_flight <= MAX_PARALLEL_CHUNK_FETCHES


def test_parallel_fetch_routes_around_corrupt_and_missing():
    origin, record, data = origin_with_chunks(12)
    cids = origin.manifests[record.work_id].chunk_ids
    corrupt = Node("corrupt")
    corrupt.records.update(origin.records)
    corrupt.manifests[record.work_id] = origin.manifests[record.work_id]
    corrupt.chunks = SlowChunks(
        {cid: b"X" * 100 for cid in cids[::2]}, delay=0.01)
    honest = Node("honest")
    honest.records.update(origin.records)
    honest.manifests[record.work_id] = origin.manifests[record.work_id]
    honest.chunks = SlowChunks(origin.chunks, delay=0.01)

    reader = Node("reader")
    report = reader.sync_from_many([corrupt, honest])
    assert report["works"] == 1
    # Corrupt offers are counted when that peer is asked. First
    # choice rotates by rank weight, shifted by requests still in
    # flight (honest is also serving the chunks corrupt lacks), so
    # of its six corrupt chunks it is asked first for most but not
    # necessarily all; chunks where honest is first choice never
    # touch it. The exact split is timing-dependent under parallel
    # fetching; routing around every corrupt offer is not.
    assert 4 <= report["rejected"] <= 6
    assert reader.get_work(record.work_id) == data


def test_parallel_partial_fetch_stays_pending_and_resumes():
    origin, record, data = origin_with_chunks(10)
    cids = origin.manifests[record.work_id].chunk_ids
    partial = Node("partial")
    partial.records.update(origin.records)
    partial.manifests[record.work_id] = origin.manifests[record.work_id]
    partial.chunks = SlowChunks(
        {cid: origin.chunks[cid] for cid in cids[:6]}, delay=0.01)

    reader = Node("reader")
    report = reader.sync_from(partial)
    assert report["works"] == 0 and report["pending"] == 1
    assert report["chunks"] == 6
    assert not reader.has_work(record.work_id)

    report = reader.sync_from(origin)
    assert report["works"] == 1 and report["chunks"] == 4
    assert reader.get_work(record.work_id) == data


def test_repeated_chunk_id_is_fetched_once():
    # The same 100 bytes three times: one chunk ID, three positions.
    data = b"A" * 100 + b"B" * 100 + b"A" * 100
    origin = Node("origin")
    record = origin.add_work(data, Identity.generate(), title="T",
                             chunk_size=100)
    origin.chunks = SlowChunks(origin.chunks, delay=0.01)
    reader = Node("reader")
    assert reader.sync_from(origin)["works"] == 1
    assert reader.get_work(record.work_id) == data
    assert len(origin.chunks.fetched) == 2  # A once, B once


def test_http_sync_of_many_chunks_and_reputation_counts():
    origin, record, data = origin_with_chunks(20)
    server, url = serve_in_thread(origin)
    try:
        reader = Node("reader")
        report = reader.sync_from_url(url, timeout=5.0)
    finally:
        server.shutdown()
    assert report["works"] == 1 and report["chunks"] == 20
    assert reader.get_work(record.work_id) == data
    # Every chunk outcome the parallel workers observed was recorded.
    entry = reader.reputation.get(url)
    assert entry is not None and entry.good_chunks == 20
    assert entry.bad_chunks == 0


def test_reputation_recording_is_thread_safe():
    book = ReputationBook()
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(
            lambda _: book.record_chunk("http://127.0.0.1:9", True, 1000),
            range(500),
        ))
    entry = book.get("http://127.0.0.1:9")
    assert entry is not None and entry.good_chunks == 500
