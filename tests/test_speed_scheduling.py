"""Speed-aware chunk first choices.

First choice used to spread by rank weight alone, so a shelf on a
slow link was asked for its full weighted share and every parallel
window waited on it. The scheduler now measures how long each
source actually takes to serve verified chunks during the sync
and asks a slower shelf proportionally less — bounded, so it is
never starved or stops being measured, and only within the sync:
speed is a property of the moment, not a reputation.
"""

import threading
import time

from cypherlibrary import Identity, Node
from cypherlibrary.node import _FirstChoiceScheduler


def choose_many(scheduler, pool, count):
    picks = []
    for _ in range(count):
        chosen = scheduler.choose(pool)
        scheduler.done(chosen)  # sequential: nothing stays in flight
        picks.append(chosen)
    return picks


def test_equal_speed_keeps_rank_shares():
    scheduler = _FirstChoiceScheduler()
    for source in (0, 1):
        for _ in range(3):
            scheduler.record(source, 0.05, 262_144)
    picks = choose_many(scheduler, [0, 1], 24)
    assert picks.count(0) == 16 and picks.count(1) == 8


def test_slow_source_asked_less_but_never_starved():
    scheduler = _FirstChoiceScheduler()
    for _ in range(3):
        scheduler.record(0, 0.01, 262_144)   # fast, best-known
        scheduler.record(1, 0.16, 262_144)   # 16x slower
    picks = choose_many(scheduler, [0, 1], 36)
    # Rank weights 2:1, slow factor floored at 1/4 -> 8:1, and the
    # slow shelf still gets asked (and re-measured).
    assert picks.count(0) == 32 and picks.count(1) == 4


def test_unmeasured_source_is_explored_at_full_weight():
    scheduler = _FirstChoiceScheduler()
    for _ in range(3):
        scheduler.record(0, 0.01, 262_144)
    picks = choose_many(scheduler, [0, 1], 24)
    # Source 1 has no measurements: rank shares, not a penalty for
    # being unknown.
    assert picks.count(0) == 16 and picks.count(1) == 8


def test_sub_floor_timing_noise_is_not_a_speed_difference():
    scheduler = _FirstChoiceScheduler()
    for _ in range(3):
        scheduler.record(0, 0.0001, 262_144)
        scheduler.record(1, 0.004, 262_144)
    picks = choose_many(scheduler, [0, 1], 24)
    assert picks.count(0) == 16 and picks.count(1) == 8


def test_speed_recovers_when_the_shelf_does():
    scheduler = _FirstChoiceScheduler()
    for _ in range(3):
        scheduler.record(0, 0.01, 262_144)
        scheduler.record(1, 0.16, 262_144)
    # The slow shelf's link recovers; fresh samples pull its
    # average back toward the fast shelf's.
    for _ in range(12):
        scheduler.record(1, 0.01, 262_144)
    picks = choose_many(scheduler, [0, 1], 24)
    assert picks.count(1) >= 6  # near its rank share of 8 again


class SlowChunks(dict):
    def __init__(self, *args, delay=0.0):
        super().__init__(*args)
        self.delay = delay
        self.lock = threading.Lock()
        self.fetched = []

    def get(self, cid, default=None):
        with self.lock:
            self.fetched.append(cid)
        if self.delay:
            time.sleep(self.delay)
        return super().get(cid, default)


def test_sync_shifts_load_to_the_fast_shelf():
    count, chunk_size = 96, 100
    data = b"".join(
        i.to_bytes(4, "little") + bytes([65 + i % 26]) * (chunk_size - 4)
        for i in range(count))
    origin = Node("origin")
    record = origin.add_work(data, Identity.generate(), title="T",
                             chunk_size=chunk_size)

    def peer_copy(name, delay):
        peer = Node(name)
        peer.records.update(origin.records)
        peer.manifests[record.work_id] = origin.manifests[record.work_id]
        peer.chunks = SlowChunks(origin.chunks, delay=delay)
        return peer

    # The slow shelf is best-known (rank alone would ask it most);
    # measured speed must move most first choices to the fast one.
    slow = peer_copy("slow", delay=0.03)
    fast = peer_copy("fast", delay=0.0)
    reader = Node("reader")
    report = reader.sync_from_many([slow, fast])
    assert report["works"] == 1
    assert reader.get_work(record.work_id) == data
    assert len(slow.chunks.fetched) >= 1  # probed, never excluded
    # Rank alone would ask the slow best-known shelf for ~64 of 96;
    # measured speed moves the majority to the fast shelf.
    assert len(fast.chunks.fetched) > len(slow.chunks.fetched)
    assert len(slow.chunks.fetched) <= 40
