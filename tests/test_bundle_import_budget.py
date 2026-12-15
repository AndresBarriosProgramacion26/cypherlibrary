"""Bundle-import intake budget: one file cannot dump a catalog.

Sync admission is budgeted (fresh-key flood budget + per-curator
item budget), but catalog-bundle import was not: a hostile bundle
could carry up to 100,000 records / 10,000 collections from keys
minted for the occasion — or from one key — and have every one
verified and stored in a single explicit import. These tests pin
down the import budget that closes that hole with the same
semantics as sync: only newly accepted records+collections count,
duplicates/forgeries/blocked/revoked material consumes nothing,
excess is deferred (counted, not stored, its manifests not kept)
instead of rejected, and importing the same file again admits the
next slice. ``0`` admits none of that kind; ``None`` (CLI ``-1``)
disables a budget for a file the operator takes whole.
"""

import json

import pytest

from cypherlibrary import Identity, Node, export_bundle, import_bundle
from cypherlibrary.bundle import (
    DEFAULT_MAX_ITEMS_PER_CURATOR_PER_IMPORT,
    DEFAULT_MAX_NEW_CURATOR_ITEMS_PER_IMPORT,
    DEFAULT_MAX_NEW_CURATORS_PER_IMPORT,
    BundleError,
)
from cypherlibrary.cli import _print_import_deferred_hint
from cypherlibrary.cli import main as cli_main
from cypherlibrary.node import (
    DEFAULT_MAX_ITEMS_PER_CURATOR_PER_SYNC,
    DEFAULT_MAX_NEW_CURATOR_ITEMS_PER_SYNC,
    DEFAULT_MAX_NEW_CURATORS_PER_SYNC,
)


def add_works(node, identity, count, prefix="Work"):
    return [
        node.add_work(f"{prefix} {i} ".encode() * 10, identity,
                      title=f"{prefix} {i}", format="txt", chunk_size=128)
        for i in range(count)
    ]


def origin_with(keys, per_key, prefix="Work"):
    origin = Node("origin")
    identities = []
    for k in range(keys):
        identity = Identity.generate()
        identities.append(identity)
        add_works(origin, identity, per_key, prefix=f"{prefix} {k}")
    return origin, identities


def test_defaults_mirror_the_sync_budgets():
    # One file may not move the catalog by more than one sync
    # round may; the two paths must not drift apart.
    assert DEFAULT_MAX_NEW_CURATORS_PER_IMPORT == \
        DEFAULT_MAX_NEW_CURATORS_PER_SYNC
    assert DEFAULT_MAX_NEW_CURATOR_ITEMS_PER_IMPORT == \
        DEFAULT_MAX_NEW_CURATOR_ITEMS_PER_SYNC
    assert DEFAULT_MAX_ITEMS_PER_CURATOR_PER_IMPORT == \
        DEFAULT_MAX_ITEMS_PER_CURATOR_PER_SYNC


def test_one_fresh_curator_flood_deferred_at_cap():
    origin, _ = origin_with(keys=1, per_key=7)
    shelf = Node("shelf")
    report = import_bundle(
        shelf, export_bundle(origin), max_items_per_curator=3)
    assert report["records"] == 3
    assert report["deferred_curator_items"] == 4
    assert report["deferred_curators"] == 1
    assert report["deferred_new_curator_items"] == 0
    assert report["rejected"] == 0  # deferred is not rejected
    assert len(shelf.records) == 3
    # Deferred records' manifests are not kept: no admitted record
    # vouches for them on this shelf.
    assert report["manifests"] == 3
    assert report["deferred_manifests"] == 4
    assert len(shelf.pending) == 3
    assert shelf.pinned == set() and not shelf.chunks


def test_reimport_admits_the_next_slice():
    origin, _ = origin_with(keys=1, per_key=7)
    bundle = export_bundle(origin)
    shelf = Node("shelf")
    first = import_bundle(shelf, bundle, max_items_per_curator=3)
    assert first["deferred_curator_items"] == 4
    second = import_bundle(shelf, bundle, max_items_per_curator=3)
    # The 3 held records are duplicates and consume nothing; the
    # next 3 deferred records (and their manifests) land.
    assert second["records"] == 3
    assert second["manifests"] == 3
    assert second["duplicates"] == 6  # 3 records + 3 manifests
    assert second["deferred_curator_items"] == 1
    assert second["deferred_manifests"] == 1
    third = import_bundle(shelf, bundle, max_items_per_curator=3)
    assert third["records"] == 1
    assert third["deferred_curator_items"] == 0
    assert len(shelf.records) == 7 and len(shelf.pending) == 7


def test_fresh_key_budgets_cap_keys_and_items():
    origin, _ = origin_with(keys=5, per_key=2)
    shelf = Node("shelf")
    report = import_bundle(shelf, export_bundle(origin),
                           max_new_curators=2)
    assert report["new_curators"] == 2
    assert report["records"] == 4
    assert report["deferred_new_curator_items"] == 6
    assert report["deferred_new_curators"] == 3
    assert len({r.curator for r in shelf.records.values()}) == 2
    # Re-import: admitted curators are known now, so the next
    # fresh keys get their slice.
    second = import_bundle(shelf, export_bundle(origin),
                           max_new_curators=2)
    assert second["new_curators"] == 2
    assert second["records"] == 4
    assert second["deferred_new_curators"] == 1

    origin, _ = origin_with(keys=4, per_key=5)
    shelf = Node("shelf")
    report = import_bundle(shelf, export_bundle(origin),
                           max_new_curator_items=6)
    assert report["records"] == 6
    assert report["deferred_new_curator_items"] == 14
    assert report["rejected"] == 0


def test_known_curator_exempt_from_fresh_budget_not_per_curator():
    origin, (curator,) = origin_with(keys=1, per_key=1, prefix="Seed")
    shelf = Node("shelf")
    import_bundle(shelf, export_bundle(origin))
    add_works(origin, curator, 5, prefix="More")
    report = import_bundle(
        shelf, export_bundle(origin),
        max_new_curators=0, max_new_curator_items=0,
        max_items_per_curator=2)
    # Known curator: fresh-key budget does not apply, the
    # per-curator budget still caps the import at 2 new items.
    assert report["records"] == 2
    assert report["deferred_new_curator_items"] == 0
    assert report["deferred_curator_items"] == 3


def test_each_curator_has_their_own_budget():
    origin, _ = origin_with(keys=3, per_key=4)
    shelf = Node("shelf")
    report = import_bundle(
        shelf, export_bundle(origin), max_items_per_curator=2)
    assert report["records"] == 6  # 2 per curator
    assert report["deferred_curator_items"] == 6
    assert report["deferred_curators"] == 3


def test_collections_share_the_budget():
    origin, (curator,) = origin_with(keys=1, per_key=2)
    origin.publish_collection(
        curator, "A shelf",
        [r.work_id for r in origin.records.values()])
    shelf = Node("shelf")
    report = import_bundle(
        shelf, export_bundle(origin), max_items_per_curator=2)
    # Records ingest first in a bundle: 2 records admitted, the
    # collection deferred; the total never exceeds the budget.
    assert report["records"] == 2
    assert report["collections"] == 0
    assert report["deferred_curator_items"] == 1
    second = import_bundle(
        shelf, export_bundle(origin), max_items_per_curator=2)
    assert second["collections"] == 1
    assert second["deferred_curator_items"] == 0


def test_duplicates_and_forgeries_consume_nothing():
    origin, (curator,) = origin_with(keys=1, per_key=3, prefix="Held")
    shelf = Node("shelf")
    import_bundle(shelf, export_bundle(origin))
    forged = add_works(origin, curator, 3, prefix="Forged")
    payload = json.loads(export_bundle(origin))
    forged_ids = {r.record_id for r in forged}
    for entry in payload["records"]:
        if entry["record_id"] in forged_ids:
            entry["title"] = "Tampered after signing"
    add_works(origin, curator, 2, prefix="Genuine")
    payload = json.loads(export_bundle(origin))
    for entry in payload["records"]:
        if entry["record_id"] in forged_ids:
            entry["title"] = "Tampered after signing"
    report = import_bundle(
        shelf, json.dumps(payload).encode(), max_items_per_curator=2)
    # Neither the 3 duplicates nor the 3 forgeries ate the budget:
    # both genuine new records fit it exactly.
    assert report["records"] == 2
    assert report["rejected"] >= 3
    assert report["deferred_curator_items"] == 0


def test_blocked_and_revoked_consume_nothing():
    origin, (blocked, good) = origin_with(keys=2, per_key=3)
    shelf = Node("shelf")
    shelf.block_curator(blocked.public_key_hex)
    report = import_bundle(
        shelf, export_bundle(origin),
        max_new_curator_items=3, max_items_per_curator=3)
    # The blocked curator's records are rejected before any
    # budget is asked; the good curator's 3 fit exactly.
    assert report["records"] == 3
    assert report["rejected"] >= 3
    assert report["deferred_new_curator_items"] == 0
    assert report["deferred_curator_items"] == 0


def test_both_budgets_apply_without_double_counting():
    origin, _ = origin_with(keys=1, per_key=4)
    shelf = Node("shelf")
    report = import_bundle(
        shelf, export_bundle(origin),
        max_new_curator_items=1, max_items_per_curator=1)
    assert report["records"] == 1
    assert report["deferred_new_curator_items"] == 3
    assert report["deferred_curator_items"] == 0
    assert (report["deferred_new_curator_items"]
            + report["deferred_curator_items"]) == 3


def test_per_curator_deferral_spends_no_fresh_budget():
    origin, _ = origin_with(keys=2, per_key=3)
    shelf = Node("shelf")
    report = import_bundle(
        shelf, export_bundle(origin),
        max_new_curator_items=3, max_items_per_curator=1)
    # One item from each curator; A's deferred excess did not
    # starve B of fresh-key budget.
    assert report["records"] == 2
    assert report["new_curators"] == 2
    assert report["deferred_curator_items"] == 4
    assert report["deferred_new_curator_items"] == 0


def test_zero_and_none_semantics():
    origin, _ = origin_with(keys=2, per_key=3)
    bundle = export_bundle(origin)
    shelf = Node("shelf")
    report = import_bundle(shelf, bundle, max_items_per_curator=0)
    assert report["records"] == 0
    assert report["deferred_curator_items"] == 6
    assert report["deferred_manifests"] == 6
    assert shelf.records == {} and shelf.pending == {}

    shelf = Node("shelf")
    report = import_bundle(shelf, bundle, max_new_curators=0)
    assert report["records"] == 0
    assert report["deferred_new_curator_items"] == 6
    assert report["deferred_new_curators"] == 2

    shelf = Node("shelf")
    report = import_bundle(
        shelf, bundle, max_new_curators=None,
        max_new_curator_items=None, max_items_per_curator=None)
    assert report["records"] == 6
    assert report["deferred_curator_items"] == 0
    assert report["deferred_new_curator_items"] == 0


def test_invalid_budget_refused():
    origin, _ = origin_with(keys=1, per_key=1)
    bundle = export_bundle(origin)
    for kwargs in ({"max_new_curators": -1},
                   {"max_new_curator_items": -2},
                   {"max_items_per_curator": True},
                   {"max_items_per_curator": 1.5}):
        with pytest.raises(BundleError):
            import_bundle(Node("shelf"), bundle, **kwargs)


def test_manifest_kept_when_another_record_vouches():
    # The same work catalogued by two curators: one record
    # deferred, the other admitted — the admitted record vouches
    # for the manifest, so it is kept, not deferred.
    origin = Node("origin")
    first, second = Identity.generate(), Identity.generate()
    data = b"shared work, catalogued twice. " * 10
    origin.add_work(data, first, title="Shared", format="txt")
    origin.add_work(data, second, title="Shared", format="txt")
    shelf = Node("shelf")
    report = import_bundle(
        shelf, export_bundle(origin), max_new_curator_items=1)
    assert report["records"] == 1
    assert report["deferred_new_curator_items"] == 1
    assert report["manifests"] == 1
    assert report["deferred_manifests"] == 0
    assert len(shelf.pending) == 1


def test_cli_import_budget_flags(tmp_path, capsys):
    origin, _ = origin_with(keys=1, per_key=5)
    bundle_file = tmp_path / "catalog.json"
    bundle_file.write_bytes(export_bundle(origin))
    data = str(tmp_path / "shelf")

    # -2 is refused before anything is imported.
    assert cli_main(["--data", data, "import-catalog",
                     str(bundle_file),
                     "--max-items-per-curator", "-2"]) == 1
    assert "no limit" in capsys.readouterr().err

    # A cap of 2 admits 2, defers 3, and prints the re-import hint.
    assert cli_main(["--data", data, "import-catalog",
                     str(bundle_file),
                     "--max-items-per-curator", "2"]) == 0
    out = capsys.readouterr().out
    assert "'records': 2" in out
    assert "'deferred_curator_items': 3" in out
    assert "Import the same file again" in out
    assert "--max-items-per-curator" in out

    # Re-importing admits the next slice; -1 takes the rest whole.
    assert cli_main(["--data", data, "import-catalog",
                     str(bundle_file),
                     "--max-items-per-curator", "-1"]) == 0
    out = capsys.readouterr().out
    assert "'records': 3" in out
    assert "deferred by" not in out

    # 0 admits no new item from any curator.
    fresh = str(tmp_path / "fresh")
    assert cli_main(["--data", fresh, "import-catalog",
                     str(bundle_file),
                     "--max-new-curators", "0"]) == 0
    out = capsys.readouterr().out
    assert "'records': 0" in out
    assert "'deferred_new_curator_items': 5" in out
    assert "fresh-key import budget" in out


def test_cli_import_deferred_hint(capsys):
    _print_import_deferred_hint({"deferred_curator_items": 4})
    out = capsys.readouterr().out
    assert "4 record(s)/collection(s)" in out
    assert "Import the same file again" in out
    _print_import_deferred_hint({"deferred_new_curator_items": 2})
    out = capsys.readouterr().out
    assert "--max-new-curators" in out
    _print_import_deferred_hint({"deferred_curator_items": 0,
                                 "deferred_new_curator_items": 0})
    assert capsys.readouterr().out == ""
