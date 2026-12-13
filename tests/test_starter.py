"""The bundled starter commons: a collection that actually exists.

Seed works are original, dedicated to the public domain in their
own text, identical on every shelf (same work IDs), and seeding is
idempotent — a fresh shelf gets something real to pin and read
without duplicate records or collection versions on re-runs.
"""

from cypherlibrary import Identity, Node, build_commons, seed_starter
from cypherlibrary.cli import main as cli_main
from cypherlibrary.starter import STARTER_WORKS
from cypherlibrary.work import split_work


def test_seed_pins_works_and_publishes_collection():
    node = Node("shelf")
    identity = Identity.generate()
    report = seed_starter(node, identity)
    assert report["works"] == len(STARTER_WORKS) == 4
    assert report["added"] == 4 and report["already"] == 0
    assert report["collection_action"] == "published"
    for work in STARTER_WORKS:
        manifest, _ = split_work(work.data)
        assert node.has_work(manifest.work_id)
        assert node.get_work(manifest.work_id) == work.data
        # Rights are stated in the work itself, not only claimed.
        assert "CC0" in work.text
    # Searchable in both languages it ships in.
    assert node.search("copies keep")
    assert node.search("biblioteca viva")


def test_seed_is_idempotent_and_ids_match_across_shelves():
    first, second = Node("a"), Node("b")
    identity = Identity.generate()
    report_a = seed_starter(first, identity)
    records_before = len(first.records)
    again = seed_starter(first, identity)
    assert again["added"] == 0 and again["already"] == 4
    assert again["collection_action"] == "already-current"
    assert again["collection_id"] == report_a["collection_id"]
    assert len(first.records) == records_before
    # Another shelf, another curator: same work IDs (dedup works),
    # different signed collection.
    report_b = seed_starter(second, Identity.generate())
    assert report_b["follow_id"] != report_a["follow_id"]
    assert {r.work_id for r in first.records.values()} == {
        r.work_id for r in second.records.values()}



def test_seed_updates_own_stale_starter_collection():
    node = Node("shelf")
    identity = Identity.generate()
    stale = node.publish_collection(
        identity, "CypherLibrary Starter Commons", [])
    report = seed_starter(node, identity)
    assert report["collection_action"] == "updated"
    current = node.current_collections()
    assert len(current) == 1
    assert current[0].version == stale.version + 1
    assert len(current[0].work_ids) == 4


def test_seeded_collection_builds_a_verifiable_commons_package():
    from cypherlibrary import verify_commons

    node = Node("shelf")
    report = seed_starter(node, Identity.generate())
    data, built = build_commons(node, report["follow_id"])
    assert built["works"] == 4 and built["held"] == 4
    assert built["warnings"] == []
    assert verify_commons(data)["ok"]


def test_cli_seed_twice(tmp_path, capsys):
    data = str(tmp_path / "shelf")
    assert cli_main(["--data", data, "commons", "seed"]) == 0
    out = capsys.readouterr().out
    assert "Starter commons published" in out
    assert "cl1ser-" in out
    assert cli_main(["--data", data, "commons", "seed"]) == 0
    out = capsys.readouterr().out
    assert "already-current" in out
    assert "0 added, 4 already here" in out
    assert cli_main(["--data", data, "search", "biblioteca"]) == 0
    assert "biblioteca viva" in capsys.readouterr().out
