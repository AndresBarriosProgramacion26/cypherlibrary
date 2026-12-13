"""Starter-commons packages: build, verify, adopt one collection.

The package is the handoff a curator gives volunteers: the signed
collection, one record per work with license and provenance stated
(or the build refuses), totals to judge the disk cost, and a
catalog bundle filtered to that collection alone. Verification
treats the file as hostile; adoption imports the catalog and
pledges the collection, dialing nothing.
"""

import json

import pytest

from cypherlibrary import (
    Identity,
    Node,
    adopt_commons,
    build_commons,
    verify_commons,
)
from cypherlibrary.catalog import Collection
from cypherlibrary.cli import main as cli_main
from cypherlibrary.commons import MAX_COMMONS_BYTES, CommonsError

ONE = b"original text one, written for this test. " * 10
TWO = b"original text two, written for this test. " * 10


def origin_with_commons():
    origin = Node("origin")
    identity = Identity.generate()
    one = origin.add_work(
        ONE, identity, title="Work One", author="Test Author",
        language="en", format="txt", license="Public domain",
        provenance="written for the test suite")
    two = origin.add_work(
        TWO, identity, title="Work Two", author="Test Author",
        language="pt", format="txt", license="CC0",
        provenance="written for the test suite")
    collection = origin.publish_collection(
        identity, "Starter Shelf", [one.work_id, two.work_id])
    return origin, identity, one, two, collection


def test_build_verify_round_trip():
    origin, _, one, two, collection = origin_with_commons()
    data, report = build_commons(origin, collection.follow_id)
    assert report["works"] == 2 and report["held"] == 2
    assert report["total_bytes"] == len(ONE) + len(TWO)
    assert report["warnings"] == []
    # No work bytes, no keys travel in the package.
    assert ONE[:40] not in data and b"private" not in data

    verified = verify_commons(data)
    assert verified["ok"] and verified["problems"] == []
    assert verified["warnings"] == []
    summary = verified["summary"]
    assert summary["name"] == "Starter Shelf"
    assert summary["follow_id"] == collection.follow_id
    assert summary["works"] == 2
    assert summary["total_bytes"] == len(ONE) + len(TWO)
    assert summary["licenses"] == ["CC0", "Public domain"]

    # Series ID and current version ID name the same package.
    for target in (collection.series, collection.collection_id):
        again, _ = build_commons(origin, target)
        assert verify_commons(again)["ok"]


def test_build_refuses_blank_license_or_provenance():
    origin = Node("origin")
    identity = Identity.generate()
    no_license = origin.add_work(
        ONE, identity, title="No License", provenance="somewhere")
    no_provenance = origin.add_work(
        TWO, identity, title="No Provenance", license="Public domain")
    collection = origin.publish_collection(
        identity, "Gaps", [no_license.work_id, no_provenance.work_id])
    with pytest.raises(CommonsError) as refused:
        build_commons(origin, collection.follow_id)
    # Every gap is listed at once, so the curator fixes one round.
    assert len(refused.value.problems) == 2
    assert any("license" in p for p in refused.value.problems)
    assert any("provenance" in p for p in refused.value.problems)


def test_build_refuses_unknown_empty_and_superseded():
    origin, identity, one, _, collection = origin_with_commons()
    with pytest.raises(CommonsError, match="no current collection"):
        build_commons(origin, "cl1col-" + "0" * 64)
    empty = origin.publish_collection(identity, "Empty", [])
    with pytest.raises(CommonsError, match="lists no works"):
        build_commons(origin, empty.follow_id)
    origin.update_collection(identity, collection.series,
                             remove=[one.work_id])
    with pytest.raises(CommonsError, match="superseded"):
        build_commons(origin, collection.collection_id)
    # The current version packages, history included.
    data, report = build_commons(origin, collection.follow_id)
    assert report["version"] == 2 and report["works"] == 1
    payload = json.loads(data)
    assert len(payload["bundle"]["collections"]) == 2
    assert verify_commons(data)["ok"]


def test_build_refuses_work_with_no_record():
    origin, identity, one, _, _ = origin_with_commons()
    ghost = "cl1-" + "a" * 64
    collection = origin.publish_collection(
        identity, "Ghost", [one.work_id, ghost])
    with pytest.raises(CommonsError, match="no verified catalog record"):
        build_commons(origin, collection.follow_id)


def test_filtered_bundle_excludes_unrelated_catalog():
    origin, identity, one, two, collection = origin_with_commons()
    other = origin.add_work(
        b"unrelated original text", identity, title="Unrelated",
        license="Public domain", provenance="written for the test")
    origin.publish_collection(identity, "Other Shelf", [other.work_id])
    data, _ = build_commons(origin, collection.follow_id)
    payload = json.loads(data)
    bundle = payload["bundle"]
    assert {r["work_id"] for r in bundle["records"]} == {
        one.work_id, two.work_id}
    assert [c["name"] for c in bundle["collections"]] == ["Starter Shelf"]
    assert {m["work_id"] for m in bundle["manifests"]} == {
        one.work_id, two.work_id}
    assert bundle["peers"] == bundle["holders"] == []
    assert bundle["key_statements"] == []


def test_build_warns_about_works_not_held_and_dedupes():
    origin, identity, one, two, _ = origin_with_commons()
    # A shelf that knows the catalog but holds only one work.
    shelf = Node("shelf")
    shelf.records.update(origin.records)
    shelf.collections.update(origin.collections)
    shelf.manifests[one.work_id] = origin.manifests[one.work_id]
    shelf.chunks.update({
        cid: origin.chunks[cid]
        for cid in origin.manifests[one.work_id].chunk_ids})
    collection = next(iter(origin.collections.values()))
    data, report = build_commons(shelf, collection.follow_id)
    assert report["held"] == 1
    assert any("not held" in w for w in report["warnings"])
    assert any("no manifest" in w for w in report["warnings"])
    verified = verify_commons(data)
    # Missing manifest is a warning, not a problem: the package is
    # honest about it and a sync can still complete the work.
    assert verified["ok"]
    assert any("no manifest" in w for w in verified["warnings"])

    duplicated = Collection(
        name="Twice", work_ids=[one.work_id, one.work_id, two.work_id])
    duplicated.sign_with(identity)
    origin.add_collection(duplicated)
    data, report = build_commons(origin, duplicated.follow_id)
    assert report["works"] == 2
    assert any("more than once" in w for w in report["warnings"])
    assert verify_commons(data)["ok"]


def test_verify_catches_tampered_works_list_and_totals():
    origin, _, _, _, collection = origin_with_commons()
    data, _ = build_commons(origin, collection.follow_id)

    payload = json.loads(data)
    payload["works"][0]["license"] = "All rights reserved"
    report = verify_commons(json.dumps(payload).encode())
    assert not report["ok"]
    assert any("license" in p for p in report["problems"])

    payload = json.loads(data)
    payload["totals"]["total_bytes"] += 1
    payload["totals"]["works"] = 99
    report = verify_commons(json.dumps(payload).encode())
    assert not report["ok"]
    assert sum("totals claim" in p for p in report["problems"]) == 2

    payload = json.loads(data)
    payload["works"].append(dict(payload["works"][0]))
    report = verify_commons(json.dumps(payload).encode())
    assert not report["ok"]
    assert any("listed more than once" in p for p in report["problems"])

    payload = json.loads(data)
    payload["curator_key"] = "ab" * 32
    report = verify_commons(json.dumps(payload).encode())
    assert not report["ok"]
    assert any("unknown field" in p for p in report["problems"])


def test_verify_catches_forged_and_missing_records():
    origin, _, _, _, collection = origin_with_commons()
    data, _ = build_commons(origin, collection.follow_id)

    payload = json.loads(data)
    payload["bundle"]["records"][0]["license"] = "Forged license"
    report = verify_commons(json.dumps(payload).encode())
    assert not report["ok"]
    assert any("does not verify" in p for p in report["problems"])

    payload = json.loads(data)
    payload["bundle"]["records"] = payload["bundle"]["records"][1:]
    report = verify_commons(json.dumps(payload).encode())
    assert not report["ok"]
    assert any("no verified record" in p for p in report["problems"])

    payload = json.loads(data)
    payload["bundle"]["collections"][0]["name"] = "Forged Shelf"
    report = verify_commons(json.dumps(payload).encode())
    assert not report["ok"]

    payload = json.loads(data)
    payload["bundle"]["peers"] = [{"addresses": ["http://203.0.113.9"]}]
    report = verify_commons(json.dumps(payload).encode())
    assert not report["ok"]
    assert any("smuggle" in p for p in report["problems"])


def test_verify_reports_hostile_input_instead_of_raising():
    for bad in (b"not json", b"[]", b'{"format": "something-else"}',
                b"x" * (MAX_COMMONS_BYTES + 1), "not bytes"):
        report = verify_commons(bad)
        assert not report["ok"] and report["problems"]


def test_adopt_imports_pledges_and_sync_completes():
    origin, _, one, two, collection = origin_with_commons()
    data, _ = build_commons(origin, collection.follow_id)

    shelf = Node("shelf")
    report = adopt_commons(shelf, data)
    assert report["pledge_target"] == collection.follow_id
    assert not report["pledge_renewed"] and not report["dialed"]
    assert report["held"] == 0 and report["pending"] == 2
    assert report["missing"] == 0
    # Catalog-only until sync: known, pledged, not held, not pinned.
    assert not shelf.has_work(one.work_id)
    assert one.work_id not in shelf.pinned
    assert shelf.pledge_status()[0]["state"] == "incomplete"

    shelf.sync_from(origin)
    assert shelf.get_work(one.work_id) == ONE
    assert shelf.get_work(two.work_id) == TWO
    assert shelf.pledge_status()[0]["state"] == "keeping"


def test_adopt_reports_missing_works_and_is_idempotent():
    origin, identity, one, two, _ = origin_with_commons()
    # Package built where a manifest is missing: that work adopts
    # as missing, not pending, and the report says so.
    shelf = Node("builder")
    shelf.records.update(origin.records)
    shelf.collections.update(origin.collections)
    collection = next(iter(origin.collections.values()))
    data, _ = build_commons(shelf, collection.follow_id)

    adopter = Node("adopter")
    report = adopt_commons(adopter, data)
    assert report["held"] == 0 and report["pending"] == 0
    assert report["missing"] == 2
    assert set(report["missing_work_ids"]) == {one.work_id, two.work_id}

    again = adopt_commons(adopter, data)
    assert again["pledge_renewed"]
    assert again["import"]["records"] == 0
    assert again["import"]["duplicates"] >= 3
    assert len(adopter.pledges) == 1


def test_adopt_refuses_problem_package_and_pledges_nothing():
    origin, _, _, _, collection = origin_with_commons()
    data, _ = build_commons(origin, collection.follow_id)
    payload = json.loads(data)
    payload["works"][0]["provenance"] = "rewritten history"
    shelf = Node("shelf")
    with pytest.raises(CommonsError):
        adopt_commons(shelf, json.dumps(payload).encode())
    assert not shelf.records and not shelf.collections
    assert not shelf.pledges and not shelf.pending


def test_adopt_refuses_blocked_curator_before_importing():
    origin, identity, _, _, collection = origin_with_commons()
    data, _ = build_commons(origin, collection.follow_id)
    shelf = Node("shelf")
    shelf.block_curator(identity.public_key_hex)
    with pytest.raises(CommonsError, match="refuses curator"):
        adopt_commons(shelf, data)
    assert not shelf.records and not shelf.pledges


def test_cli_build_verify_adopt_round_trip(tmp_path, capsys):
    origin, identity, one, _, collection = origin_with_commons()
    origin_dir = tmp_path / "origin"
    persisted = Node("origin", path=origin_dir)
    persisted.records.update(origin.records)
    persisted.collections.update(origin.collections)
    persisted.manifests.update(origin.manifests)
    persisted.chunks.update(origin.chunks)
    persisted.pinned.update(origin.pinned)
    persisted._save()

    package = tmp_path / "starter.json"
    assert cli_main(["--data", str(origin_dir), "commons", "build",
                     collection.follow_id, str(package)]) == 0
    out = capsys.readouterr().out
    assert "commons adopt" in out and collection.follow_id in out
    # Never overwrites.
    assert cli_main(["--data", str(origin_dir), "commons", "build",
                     collection.follow_id, str(package)]) == 1

    # Verify touches no shelf: the data directory stays nonexistent.
    fresh_dir = tmp_path / "fresh"
    assert cli_main(["--data", str(fresh_dir), "commons", "verify",
                     str(package)]) == 0
    assert not fresh_dir.exists()
    capsys.readouterr()
    assert cli_main(["--data", str(fresh_dir), "commons", "verify",
                     "--json", str(package)]) == 0
    assert json.loads(capsys.readouterr().out)["ok"]

    assert cli_main(["--data", str(fresh_dir), "commons", "adopt",
                     str(package), "--until", "2099-01-01"]) == 0
    reopened = Node("fresh", path=fresh_dir)
    assert collection.follow_id in reopened.pledges
    assert one.work_id in reopened.pending

    bad = tmp_path / "bad.json"
    bad.write_bytes(b"{}")
    assert cli_main(["commons", "verify", str(bad)]) == 1
    assert cli_main(["--data", str(tmp_path / "other"), "commons",
                     "adopt", str(bad)]) == 1
