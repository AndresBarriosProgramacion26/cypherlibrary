"""Per-curator per-sync item budget: one key cannot dump a catalog.

The fresh-key budget caps never-seen curators in aggregate, but a
curator who is already known — or a fresh key admitted once — could
still add up to 100,000 new records/collections in a single sync
and have them all stored and pinned. These tests pin down the
per-curator budget that closes that hole: it applies to every
curator key, counts only newly accepted records+collections
combined, defers the excess (counted, not stored, never fetched)
instead of rejecting it, and lets a legitimate large catalog
continue in slices over successive syncs. ``0`` admits no new item
from any curator; ``None`` disables it.
"""

import pytest

from cypherlibrary import Identity, Node, announce, serve_in_thread
from cypherlibrary.cli import _print_deferred_hint
from cypherlibrary.cli import main as cli_main


def add_works(node, identity, count, prefix="Work"):
    return [
        node.add_work(f"{prefix} {i} ".encode() * 10, identity,
                      title=f"{prefix} {i}", format="txt", chunk_size=128)
        for i in range(count)
    ]


def known_curator_origin(seed=1):
    """An origin and a shelf that already knows its curator."""
    origin = Node("origin")
    curator = Identity.generate()
    add_works(origin, curator, seed, prefix="Seed")
    return origin, curator


def test_known_curator_capped_and_deferred_not_pinned():
    origin, curator = known_curator_origin()
    shelf = Node("shelf", max_items_per_curator_per_sync=3)
    shelf.sync_from(origin)  # curator now known; fresh budget moot
    add_works(origin, curator, 7, prefix="Flood")
    report = shelf.sync_from(origin)
    assert report["records"] == 3
    assert report["deferred_curator_items"] == 4
    assert report["deferred_curators"] == 1
    assert report["deferred_new_curator_items"] == 0
    assert report["rejected"] == 0  # deferred is not rejected
    # Deferred records are not stored and drive no fetching/pinning.
    assert len(shelf.records) == 1 + 3
    assert len(shelf.pinned) == 1 + 3
    assert shelf.pending == {}


def test_next_sync_admits_the_next_slice():
    origin, curator = known_curator_origin()
    shelf = Node("shelf", max_items_per_curator_per_sync=3)
    shelf.sync_from(origin)
    add_works(origin, curator, 7, prefix="Catalog")
    assert shelf.sync_from(origin)["deferred_curator_items"] == 4
    second = shelf.sync_from(origin)
    assert second["records"] == 3
    assert second["deferred_curator_items"] == 1
    third = shelf.sync_from(origin)
    assert third["records"] == 1
    assert third["deferred_curator_items"] == 0
    assert len(shelf.records) == 8 and len(shelf.pinned) == 8


def test_fresh_curator_also_capped_per_curator():
    # One admitted fresh key must not take the whole fresh-key
    # aggregate in its first sync either.
    origin = Node("origin")
    add_works(origin, Identity.generate(), 5)
    shelf = Node("shelf", max_items_per_curator_per_sync=2)
    report = shelf.sync_from(origin)
    assert report["records"] == 2
    assert report["new_curators"] == 1
    assert report["deferred_curator_items"] == 3
    assert report["deferred_new_curator_items"] == 0


def test_each_curator_has_their_own_budget():
    origin, curator = known_curator_origin()
    shelf = Node("shelf", max_items_per_curator_per_sync=2)
    shelf.sync_from(origin)
    add_works(origin, curator, 4, prefix="Known")
    add_works(origin, Identity.generate(), 4, prefix="Other")
    report = shelf.sync_from(origin)
    assert report["records"] == 4  # 2 per curator
    assert report["deferred_curator_items"] == 4
    assert report["deferred_curators"] == 2


def test_duplicates_and_forgeries_consume_nothing():
    origin, curator = known_curator_origin(seed=5)
    shelf = Node("shelf", max_items_per_curator_per_sync=None)
    shelf.sync_from(origin)  # 5 held; they will be re-offered
    shelf.max_items_per_curator_per_sync = 2
    forged = add_works(origin, curator, 3, prefix="Forged")
    for record in forged:
        record.title = "Tampered after signing"
    add_works(origin, curator, 2, prefix="Genuine")
    report = shelf.sync_from(origin)
    # Neither the 5 duplicates nor the 3 forgeries ate the budget:
    # both genuine new records fit it exactly.
    assert report["records"] == 2
    assert report["rejected"] == 3
    assert report["deferred_curator_items"] == 0


def test_collections_share_the_per_curator_budget():
    origin, curator = known_curator_origin()
    shelf = Node("shelf", max_items_per_curator_per_sync=2)
    shelf.sync_from(origin)
    add_works(origin, curator, 2, prefix="Listed")
    origin.publish_collection(
        curator, "A shelf",
        [r.work_id for r in origin.records.values()])
    report = shelf.sync_from(origin)
    # Collections ingest first: 1 collection + 1 record admitted,
    # the second record deferred; the total never exceeds budget.
    assert report["collections"] + report["records"] == 2
    assert report["deferred_curator_items"] == 1


def test_zero_admits_no_new_item_from_any_curator():
    origin, curator = known_curator_origin()
    shelf = Node("shelf", max_items_per_curator_per_sync=0)
    # Even the first sync admits nothing: 0 is a catalog-intake
    # freeze, the per-curator analogue of the fresh-key 0.
    report = shelf.sync_from(origin)
    assert report["records"] == 0
    assert report["deferred_curator_items"] == 1
    assert report["deferred_curators"] == 1
    assert shelf.records == {} and shelf.pinned == set()
    # But material already held still completes: a held record
    # re-offered under a zero budget is a duplicate, consumes
    # nothing, and its work is fetched and pinned.
    record = next(iter(origin.records.values()))
    shelf.add_record(record)
    report = shelf.sync_from(origin)
    assert report["deferred_curator_items"] == 0
    assert shelf.has_work(record.work_id)
    assert record.work_id in shelf.pinned


def test_none_disables_the_budget():
    origin, curator = known_curator_origin()
    shelf = Node("shelf", max_items_per_curator_per_sync=None)
    shelf.sync_from(origin)
    add_works(origin, curator, 20, prefix="Flood")
    report = shelf.sync_from(origin)
    assert report["records"] == 20
    assert report["deferred_curator_items"] == 0


def test_both_budgets_apply_without_double_counting():
    # An item both budgets would defer is counted once, under the
    # fresh-key fields (their long-standing meaning); the two item
    # counts sum to the total deferred.
    origin = Node("origin")
    add_works(origin, Identity.generate(), 4)
    shelf = Node("shelf", max_new_curator_items_per_sync=1,
                 max_items_per_curator_per_sync=1)
    report = shelf.sync_from(origin)
    assert report["records"] == 1
    assert report["deferred_new_curator_items"] == 3
    assert report["deferred_curator_items"] == 0
    assert (report["deferred_new_curator_items"]
            + report["deferred_curator_items"]) == 3


def test_per_curator_deferral_spends_no_fresh_budget():
    # Curator A's deferred excess must not starve curator B: only
    # newly accepted items consume either budget.
    origin = Node("origin")
    add_works(origin, Identity.generate(), 3, prefix="A")
    add_works(origin, Identity.generate(), 2, prefix="B")
    shelf = Node("shelf", max_new_curator_items_per_sync=3,
                 max_items_per_curator_per_sync=1)
    report = shelf.sync_from(origin)
    assert report["records"] == 2  # one from each curator
    assert report["new_curators"] == 2
    assert report["deferred_curator_items"] == 3
    assert report["deferred_new_curator_items"] == 0


def test_sync_known_aggregates_deferred_items():
    origin_one, curator = known_curator_origin()
    seed = next(iter(origin_one.records.values()))
    origin_two = Node("origin-two")
    add_works(origin_two, curator, 5, prefix="Two")
    add_works(origin_one, curator, 5, prefix="One")
    # A shelf that knows the curator (holds the seed record) but
    # none of the flood records yet.
    shelf = Node("shelf", max_items_per_curator_per_sync=2)
    shelf.add_record(seed)
    servers = []
    try:
        for name, origin in (("one", origin_one), ("two", origin_two)):
            server, url = serve_in_thread(origin)
            servers.append(server)
            shelf.add_peer_announcement(
                announce(Identity.generate(), name, [url]))
        report = shelf.sync_from_known_peers(allow_private=True)
    finally:
        for server in servers:
            server.shutdown()
    # Each peer sync admits 2 and defers 3 of the curator's new
    # records (the seed is a duplicate on origin_one, absent on
    # origin_two); item deferrals sum across peers.
    assert report["peers_synced"] == 2
    assert report["records"] == 4
    assert report["deferred_curator_items"] == 6
    assert report["deferred_new_curator_items"] == 0


def test_invalid_budget_refused():
    with pytest.raises(ValueError):
        Node("shelf", max_items_per_curator_per_sync=-1)
    with pytest.raises(ValueError):
        Node("shelf", max_items_per_curator_per_sync=True)


def test_cli_budget_flag(tmp_path, capsys):
    data = str(tmp_path / "shelf")
    assert cli_main(["--data", data,
                     "--max-items-per-curator-per-sync", "-2",
                     "stats"]) == 1
    assert "no limit" in capsys.readouterr().err
    assert cli_main(["--data", data,
                     "--max-items-per-curator-per-sync", "0",
                     "stats"]) == 0
    assert cli_main(["--data", data,
                     "--max-items-per-curator-per-sync", "-1",
                     "stats"]) == 0


def test_cli_deferred_hint_mentions_per_curator_budget(capsys):
    _print_deferred_hint({"deferred_curator_items": 4})
    out = capsys.readouterr().out
    assert "4 record(s)/collection(s)" in out
    assert "--max-items-per-curator-per-sync" in out
    _print_deferred_hint({"deferred_curator_items": 0,
                          "deferred_new_curator_items": 0})
    assert capsys.readouterr().out == ""
