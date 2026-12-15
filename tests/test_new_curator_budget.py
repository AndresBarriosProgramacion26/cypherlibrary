"""Fresh-key flood budget: per-sync cap on never-seen curators.

Blocking is per-key and local, so it cannot help against a peer
minting unlimited fresh curator keys and offering up to 100,000
records in one sync. These tests pin down the budget: known
curators are exempt from it (the per-curator budget in
test_curator_item_budget.py still caps every key), duplicates and
forgeries consume nothing, excess is deferred (counted in the
report, not stored, never fetched) rather than rejected, and a
legitimate large
catalog still bootstraps — the next sync admits the next slice,
because what was accepted made its curators known.
"""

import pytest

from cypherlibrary import Identity, Node, PinPolicy
from cypherlibrary.cli import main as cli_main


def origin_with(keys, per_key, prefix="Work"):
    origin = Node("origin")
    identities = []
    for k in range(keys):
        identity = Identity.generate()
        identities.append(identity)
        for i in range(per_key):
            origin.add_work(
                f"{prefix} {k} {i} ".encode() * 10, identity,
                title=f"{prefix} {k}-{i}", format="txt", chunk_size=128)
    return origin, identities


def test_item_budget_caps_flood_and_defers_the_rest():
    origin, _ = origin_with(keys=4, per_key=5)  # 20 fresh-key records
    shelf = Node("shelf", max_new_curator_items_per_sync=6)
    report = shelf.sync_from(origin)
    assert report["records"] == 6
    assert report["deferred_new_curator_items"] == 14
    assert report["deferred_new_curators"] >= 1
    assert report["rejected"] == 0  # deferred is not rejected
    assert len(shelf.records) == 6
    # Deferred records drive no fetching or pinning.
    assert len(shelf.pinned) == 6


def test_key_budget_caps_distinct_fresh_keys():
    origin, _ = origin_with(keys=5, per_key=2)
    shelf = Node("shelf", max_new_curators_per_sync=2)
    report = shelf.sync_from(origin)
    assert report["new_curators"] == 2
    assert report["records"] == 4
    assert report["deferred_new_curator_items"] == 6
    assert report["deferred_new_curators"] == 3
    assert len({r.curator for r in shelf.records.values()}) == 2


def test_bootstrap_continues_on_next_sync():
    # A fresh shelf syncing a real catalog sees every curator as
    # new; the budget must delay, not refuse, the bootstrap.
    origin, _ = origin_with(keys=3, per_key=4)  # 12 records
    shelf = Node("shelf", max_new_curator_items_per_sync=5)
    first = shelf.sync_from(origin)
    assert first["records"] == 5
    assert first["deferred_new_curator_items"] == 7
    # Curators admitted in the first sync are known now, so their
    # remaining records are unbudgeted and the third curator fits
    # the fresh budget: bootstrap completes on the second sync.
    # That is the honest shape of this defence — a first-contact
    # rate limit with a visible report, not a cumulative cap; the
    # operator who sees unexpected deferrals decides whether to
    # sync again, block keys, or lower the budget first.
    second = shelf.sync_from(origin)
    assert second["records"] == 7
    assert second["deferred_new_curator_items"] == 0
    assert len(shelf.records) == 12 and len(shelf.pinned) == 12


def test_known_curator_is_never_budgeted():
    origin, identities = origin_with(keys=1, per_key=1)
    shelf = Node("shelf", max_new_curator_items_per_sync=1,
                 max_new_curators_per_sync=1)
    shelf.sync_from(origin)  # curator now known
    for i in range(5):
        origin.add_work(f"more {i} ".encode() * 10, identities[0],
                        title=f"More {i}", format="txt", chunk_size=128)
    fresh = Identity.generate()
    origin.add_work(b"stranger " * 10, fresh, title="Stranger",
                    format="txt", chunk_size=128)
    report = shelf.sync_from(origin)
    # All five known-curator records arrive despite the budget of 1;
    # the one stranger record fits the budget exactly.
    assert report["records"] == 6
    assert report["deferred_new_curator_items"] == 0


def test_policy_named_curator_is_known_before_first_sync():
    origin, identities = origin_with(keys=1, per_key=4)
    shelf = Node(
        "shelf", max_new_curator_items_per_sync=0,
        pin_policy=PinPolicy(curators=[identities[0].public_key_hex]))
    report = shelf.sync_from(origin)
    assert report["records"] == 4
    assert report["deferred_new_curator_items"] == 0


def test_pledged_follow_id_curator_is_known_before_first_sync():
    origin, identities = origin_with(keys=1, per_key=3)
    collection = origin.publish_collection(
        identities[0], "Pledged shelf",
        [r.work_id for r in origin.records.values()])
    shelf = Node("shelf", max_new_curator_items_per_sync=0)
    shelf.pledge_collection(collection.follow_id)
    report = shelf.sync_from(origin)
    assert report["records"] == 3 and report["collections"] == 1
    assert report["deferred_new_curator_items"] == 0
    assert len(shelf.pinned) == 3


def test_zero_budget_admits_no_new_curator():
    origin, _ = origin_with(keys=2, per_key=3)
    shelf = Node("shelf", max_new_curators_per_sync=0)
    report = shelf.sync_from(origin)
    assert report["records"] == 0
    assert report["deferred_new_curator_items"] == 6
    assert shelf.records == {} and shelf.pinned == set()


def test_none_disables_budget_and_duplicates_consume_nothing():
    origin, _ = origin_with(keys=3, per_key=3)
    shelf = Node("shelf", max_new_curators_per_sync=None,
                 max_new_curator_items_per_sync=None)
    assert shelf.sync_from(origin)["records"] == 9
    again = shelf.sync_from(origin)
    assert again["records"] == 0
    assert again["deferred_new_curator_items"] == 0
    # Duplicates do not eat a tight budget either: re-offering the
    # held catalog under a zero budget defers nothing.
    shelf.max_new_curators_per_sync = 0
    shelf.max_new_curator_items_per_sync = 0
    assert shelf.sync_from(origin)["deferred_new_curator_items"] == 0


def test_collections_share_the_item_budget():
    origin, identities = origin_with(keys=1, per_key=2)
    origin.publish_collection(
        identities[0], "A shelf", [r.work_id for r in origin.records.values()])
    shelf = Node("shelf", max_new_curator_items_per_sync=2)
    report = shelf.sync_from(origin)
    # Collections ingest first: 1 collection + 1 record admitted,
    # the second record deferred; the total never exceeds budget.
    assert report["collections"] + report["records"] == 2
    assert report["deferred_new_curator_items"] == 1


def test_deferred_record_does_not_block_known_record_for_same_work():
    origin = Node("origin")
    known = Identity.generate()
    stranger = Identity.generate()
    record = origin.add_work(b"shared bytes " * 10, known,
                             title="Known copy", format="txt",
                             chunk_size=128)
    origin.add_work(b"shared bytes " * 10, stranger,
                    title="Stranger copy", format="txt", chunk_size=128)
    shelf = Node("shelf", max_new_curator_items_per_sync=0)
    # Seed only the known curator's record, then offer everything:
    # the stranger's record is deferred, but the work still pins
    # through the known curator's record.
    shelf.add_record(record)
    report = shelf.sync_from(origin)
    assert report["deferred_new_curator_items"] == 1
    assert shelf.has_work(record.work_id)
    assert {r.title for r in shelf.records.values()} == {"Known copy"}


def test_invalid_budget_refused():
    with pytest.raises(ValueError):
        Node("shelf", max_new_curators_per_sync=-1)
    with pytest.raises(ValueError):
        Node("shelf", max_new_curator_items_per_sync=True)


def test_cli_budget_flags(tmp_path, capsys):
    data = str(tmp_path / "shelf")
    assert cli_main(["--data", data,
                     "--max-new-curators-per-sync", "-2",
                     "stats"]) == 1
    assert "no limit" in capsys.readouterr().err
    assert cli_main(["--data", data,
                     "--max-new-curators-per-sync", "0",
                     "--max-new-curator-items-per-sync", "-1",
                     "stats"]) == 0
