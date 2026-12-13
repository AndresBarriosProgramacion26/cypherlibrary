"""Load-spreading chunk first choices across peers.

Parallel fetching asked the best-known peer first for every chunk,
so it sped up one volunteer's shelf by hammering it while other
shelves offering the same work sat idle. First choice now rotates
with rank weights (best source most often, never exclusively),
fallbacks stay in reputation order, and a corrupt or missing first
choice is routed around exactly as before.
"""

import threading

from cypherlibrary import Identity, Node
from cypherlibrary.node import _first_choice_pattern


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


def test_pattern_weights_favour_best_without_excluding_others():
    assert _first_choice_pattern(1) == [0]
    two = _first_choice_pattern(2)
    assert two.count(0) == 2 and two.count(1) == 1
    three = _first_choice_pattern(3)
    assert [three.count(i) for i in range(3)] == [3, 2, 1]
    # Smoothed: choices interleave, the best source never bursts.
    assert three[0] == 0 and three[1] != 0
    # Only as many sources take first choices as can be in flight.
    many = _first_choice_pattern(50)
    assert max(many) < 8


def test_two_shelves_share_the_load_best_first():
    origin, record, data = origin_with_chunks(24)
    best = peer_copy(origin, record, "best")
    second = peer_copy(origin, record, "second")
    reader = Node("reader")
    report = reader.sync_from_many([best, second])
    assert report["works"] == 1
    assert reader.get_work(record.work_id) == data
    # 24 chunks at 2:1 weights, each asked exactly once.
    assert len(best.chunks.fetched) == 16
    assert len(second.chunks.fetched) == 8


def test_three_shelves_share_by_rank():
    origin, record, data = origin_with_chunks(24)
    peers = [peer_copy(origin, record, name)
             for name in ("best", "second", "third")]
    reader = Node("reader")
    assert reader.sync_from_many(peers)["works"] == 1
    assert reader.get_work(record.work_id) == data
    assert [len(p.chunks.fetched) for p in peers] == [12, 8, 4]


def test_corrupt_first_choice_is_routed_around():
    origin, record, data = origin_with_chunks(12)
    cids = origin.manifests[record.work_id].chunk_ids
    corrupt = peer_copy(origin, record, "corrupt",
                        {cid: b"X" * 100 for cid in cids})
    honest = peer_copy(origin, record, "honest")
    reader = Node("reader")
    report = reader.sync_from_many([corrupt, honest])
    assert report["works"] == 1
    assert reader.get_work(record.work_id) == data
    # Corrupt is asked first for its weighted share and counted each
    # time; chunks where honest is first choice never touch it.
    assert report["rejected"] == len(corrupt.chunks.fetched) == 8


def test_missing_first_choice_falls_back_in_order():
    origin, record, data = origin_with_chunks(12)
    empty = peer_copy(origin, record, "empty", {})
    honest = peer_copy(origin, record, "honest")
    reader = Node("reader")
    report = reader.sync_from_many([empty, honest])
    assert report["works"] == 1 and report["rejected"] == 0
    assert reader.get_work(record.work_id) == data
    # Availability is known in-process, so the empty shelf — which
    # states (by observation) that it lacks every chunk — is never
    # asked while a claiming shelf serves; honest served all.
    assert empty.chunks.fetched == []
    assert len(honest.chunks.fetched) == 12
