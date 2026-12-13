"""Rarest-first fetch scheduling across works.

Catalog order is the offering peer's choice. Before this slice a sync
fetched works in that order, so common works listed first could fill
the disk budget (or outlast a dying peer) before the work with the
fewest known copies was reached — the exact work replication exists
to save. Now pledged works go first, then fewest sources this shelf
has itself seen serving verified chunks; unknown counts as one
claimed copy (the offering peer), verified-rare beats unknown, a
pending partial beats a fresh start at equal rarity, and work ID
breaks ties so no peer controls the order.
"""

from cypherlibrary import Identity, Node


def shelf_with(*works):
    origin = Node("origin")
    identity = Identity.generate()
    records = [
        origin.add_work(data, identity, title=title)
        for title, data in works
    ]
    return origin, records


def test_rare_work_wins_the_disk_budget_over_common_listed_first():
    # Common is added (and so listed) first; the budget fits one work.
    origin, (common, rare) = shelf_with(
        ("Common", b"C" * 300), ("Rare", b"R" * 300))
    reader = Node("reader", max_storage_bytes=300)
    for record in (common, rare):
        reader.add_record(record)
    reader._record_holdings(
        {common.work_id: [f"shelf-{n}" for n in range(5)],
         rare.work_id: ["last-shelf"]},
        served=True)

    report = reader.sync_from(origin)

    assert reader.has_work(rare.work_id)
    assert not reader.has_work(common.work_id)
    assert report["works"] == 1 and report["skipped"] == 1


def test_fetch_order_pledged_then_rare_then_unknown_then_common():
    origin, (common, rare, unknown, pledged) = shelf_with(
        ("Common", b"C" * 10), ("Rare", b"R" * 10),
        ("Unknown", b"U" * 10), ("Pledged", b"P" * 10))
    reader = Node("reader")
    for record in (common, rare, unknown, pledged):
        reader.add_record(record)
    reader._record_holdings(
        {common.work_id: ["a", "b", "c"], rare.work_id: ["a"],
         pledged.work_id: ["a", "b", "c", "d"]},
        served=True)
    wanted = {r.work_id: [r] for r in (common, rare, unknown, pledged)}

    order = reader._fetch_order(wanted, {pledged.work_id})

    # Pledge outranks rarity; one verified source outranks unknown
    # (also one, but only claimed); three sources come last.
    assert order == [pledged.work_id, rare.work_id,
                     unknown.work_id, common.work_id]


def test_pending_partial_beats_fresh_start_at_equal_rarity():
    origin, (fresh, partial) = shelf_with(
        ("Fresh", b"F" * 10), ("Partial", b"P" * 10))
    reader = Node("reader")
    for record in (fresh, partial):
        reader.add_record(record)
    reader.pending[partial.work_id] = origin.manifests[partial.work_id]
    wanted = {r.work_id: [r] for r in (fresh, partial)}

    assert reader._fetch_order(wanted, set()) == [
        partial.work_id, fresh.work_id]


def test_claimed_sightings_do_not_make_a_work_look_common():
    # A manifest claim proves nothing about holding chunks, so it
    # must not push a work behind verified-common ones either.
    origin, (claimed, common) = shelf_with(
        ("Claimed", b"C" * 10), ("Common", b"K" * 10))
    reader = Node("reader")
    for record in (claimed, common):
        reader.add_record(record)
    reader._record_holdings(
        {claimed.work_id: [f"claimer-{n}" for n in range(9)]},
        served=False)
    reader._record_holdings(
        {common.work_id: ["a", "b"]}, served=True)
    wanted = {r.work_id: [r] for r in (common, claimed)}

    assert reader._fetch_order(wanted, set()) == [
        claimed.work_id, common.work_id]
