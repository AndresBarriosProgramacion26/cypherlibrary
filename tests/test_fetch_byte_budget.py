"""Per-sync fetch-byte budget: one sync cannot download unboundedly.

The item budgets bound how many records/collections one sync
admits, but not how many bytes those records make the shelf fetch
and pin: with the default pin policy and no disk budget, a peer
offering many admitted works could fill the disk and the link in a
single round. These tests pin down the fetch-byte budget: newly
fetched verified chunk bytes are capped per sync, a work whose
missing chunks would exceed the remaining budget is deferred whole
(counted, record kept, nothing fetched for it) while smaller works
may still proceed, successive syncs continue in slices, a pending
partial only pays for its missing chunks, and ``0`` / ``None``
mean catalog-only / no budget.
"""

import hashlib

import pytest

from cypherlibrary import Identity, Node
from cypherlibrary.cli import _print_deferred_hint
from cypherlibrary.cli import main as cli_main
from cypherlibrary.node import DEFAULT_MAX_FETCH_BYTES_PER_SYNC


def origin_with_works(sizes):
    origin = Node("origin")
    identity = Identity.generate()
    # Distinct bytes per work: repeated patterns would share
    # chunks between works and blur the byte accounting.
    records = [
        origin.add_work(
            hashlib.shake_256(f"work-{i}".encode()).digest(size),
            identity, title=f"Work {i}", format="txt")
        for i, size in enumerate(sizes)
    ]
    return origin, records


def test_default_is_two_gibibytes():
    assert DEFAULT_MAX_FETCH_BYTES_PER_SYNC == 2 * 1024**3
    assert Node("shelf").max_fetch_bytes_per_sync == 2 * 1024**3


def test_sync_fetches_up_to_budget_and_defers_the_rest():
    origin, _ = origin_with_works([300_000] * 20)
    shelf = Node("shelf", max_fetch_bytes_per_sync=1_000_000)
    report = shelf.sync_from(origin)
    assert report["records"] == 20  # catalog still admitted
    assert report["works"] == 3
    assert report["fetched_bytes"] == 900_000
    assert report["fetched_bytes"] <= 1_000_000
    assert report["deferred_fetch_works"] == 17
    assert report["deferred_fetch_bytes"] == 17 * 300_000
    assert report["rejected"] == 0  # deferred is not rejected
    assert len(shelf.pinned) == 3
    assert shelf.pending == {}  # deferred whole, no partials


def test_next_sync_fetches_the_next_slice():
    origin, _ = origin_with_works([300_000] * 7)
    shelf = Node("shelf", max_fetch_bytes_per_sync=1_000_000)
    assert shelf.sync_from(origin)["deferred_fetch_works"] == 4
    second = shelf.sync_from(origin)
    assert second["works"] == 3
    assert second["deferred_fetch_works"] == 1
    third = shelf.sync_from(origin)
    assert third["works"] == 1
    assert third["deferred_fetch_works"] == 0
    assert len(shelf.pinned) == 7


def test_smaller_work_proceeds_past_a_deferred_large_one():
    origin, records = origin_with_works([900_000, 100_000, 100_000])
    shelf = Node("shelf", max_fetch_bytes_per_sync=500_000)
    report = shelf.sync_from(origin)
    # The 900 kB work cannot fit the budget at all and is deferred;
    # the two small works still arrive in the same round.
    assert report["deferred_fetch_works"] == 1
    assert report["deferred_fetch_bytes"] == 900_000
    assert report["works"] == 2
    assert records[0].work_id not in shelf.pinned
    assert records[1].work_id in shelf.pinned
    assert records[2].work_id in shelf.pinned


def test_work_larger_than_budget_needs_a_raised_budget():
    origin, _ = origin_with_works([900_000])
    shelf = Node("shelf", max_fetch_bytes_per_sync=500_000)
    assert shelf.sync_from(origin)["deferred_fetch_works"] == 1
    assert shelf.sync_from(origin)["deferred_fetch_works"] == 1
    shelf.max_fetch_bytes_per_sync = None
    report = shelf.sync_from(origin)
    assert report["works"] == 1
    assert report["fetched_bytes"] == 900_000


def test_zero_budget_is_catalog_only():
    origin, _ = origin_with_works([100_000, 100_000])
    shelf = Node("shelf", max_fetch_bytes_per_sync=0)
    report = shelf.sync_from(origin)
    assert report["records"] == 2
    assert report["works"] == 0
    assert report["fetched_bytes"] == 0
    assert report["deferred_fetch_works"] == 2
    assert shelf.chunks == {}


def test_none_disables_the_budget():
    origin, _ = origin_with_works([300_000] * 5)
    shelf = Node("shelf", max_fetch_bytes_per_sync=None)
    report = shelf.sync_from(origin)
    assert report["works"] == 5
    assert report["fetched_bytes"] == 1_500_000
    assert report["deferred_fetch_works"] == 0


def test_already_held_chunks_are_not_charged_again():
    origin, _ = origin_with_works([300_000] * 3)
    shelf = Node("shelf", max_fetch_bytes_per_sync=None)
    shelf.sync_from(origin)
    shelf.max_fetch_bytes_per_sync = 0
    report = shelf.sync_from(origin)
    assert report["fetched_bytes"] == 0
    assert report["deferred_fetch_works"] == 0
    assert len(shelf.pinned) == 3


def test_pending_partial_only_pays_for_missing_chunks():
    # A work larger than the budget can still complete once most of
    # it is already here: only the missing bytes are charged.
    origin, records = origin_with_works([600_000])
    shelf = Node("shelf", max_fetch_bytes_per_sync=None)
    # Seed a pending partial by syncing from a peer missing a chunk.
    partial = Node("partial")
    partial.sync_from(origin)
    manifest = partial.manifests[records[0].work_id]
    del partial.chunks[manifest.chunk_ids[-1]]
    shelf.sync_from(partial)
    assert records[0].work_id in shelf.pending
    held = sum(len(c) for c in shelf.chunks.values())
    shelf.max_fetch_bytes_per_sync = 600_000 - held
    report = shelf.sync_from(origin)
    assert report["works"] == 1
    assert report["fetched_bytes"] == 600_000 - held
    assert report["deferred_fetch_works"] == 0


def test_invalid_budget_refused():
    with pytest.raises(ValueError):
        Node("shelf", max_fetch_bytes_per_sync=-1)
    with pytest.raises(ValueError):
        Node("shelf", max_fetch_bytes_per_sync=True)


def test_hint_names_the_flag(capsys):
    _print_deferred_hint({"deferred_fetch_works": 2,
                          "deferred_fetch_bytes": 123})
    out = capsys.readouterr().out
    assert "--max-fetch-mb-per-sync" in out
    assert "123" in out


def test_cli_rejects_bad_flag_value(tmp_path):
    assert cli_main(["--data", str(tmp_path),
                     "--max-fetch-mb-per-sync", "-2",
                     "stats"]) == 1
