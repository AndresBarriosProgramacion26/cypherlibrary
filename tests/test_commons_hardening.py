"""Adversarial pass over the starter-commons surface.

Reproduced first, then fixed: a falsy non-list bundle section
(``"holders": 0``) verified clean and then failed inside the
bundle importer mid-adopt, leaving a partial import and a
traceback; deeply nested JSON crashed verify with RecursionError;
boolean totals passed as 1; unknown fields and lying derived IDs
inside embedded records/collections/manifests were silently
filtered; a license of zero-width characters counted as stated;
adopting a package the shelf had already moved past (or held one
fork branch of) pledged a different list than described while
reporting success; seeding a forked starter collection silently
started a second series, seeding with a blocked own key left
works pinned behind the refusal, and a same-title record claiming
different rights (or a tampered chunk) was waved through as
already seeded.
"""

import copy
import json

import pytest

from cypherlibrary import (
    Identity,
    Node,
    adopt_commons,
    build_commons,
    seed_starter,
    verify_commons,
)
from cypherlibrary.catalog import Collection
from cypherlibrary.commons import CommonsError
from cypherlibrary.keystatements import revoke_statement
from cypherlibrary.starter import (
    STARTER_COLLECTION_NAME,
    STARTER_LICENSE,
    STARTER_WORKS,
)
from cypherlibrary.work import split_work

ONE = b"original text one, written for this test. " * 10
TWO = b"original text two, written for this test. " * 10


def origin_with_commons():
    origin = Node("origin")
    identity = Identity.generate()
    one = origin.add_work(
        ONE, identity, title="Work One", license="CC0",
        provenance="written for the test suite")
    two = origin.add_work(
        TWO, identity, title="Work Two", license="CC0",
        provenance="written for the test suite")
    collection = origin.publish_collection(
        identity, "Starter Shelf", [one.work_id, two.work_id])
    return origin, identity, one, two, collection


def test_verify_reports_deeply_nested_json_instead_of_crashing():
    report = verify_commons(b"[" * 20000 + b"]" * 20000)
    assert not report["ok"]
    assert any("nested too deeply" in p for p in report["problems"])
    shelf = Node("shelf")
    with pytest.raises(CommonsError):
        adopt_commons(shelf, b"[" * 20000 + b"]" * 20000)
    assert not shelf.records and not shelf.pledges


@pytest.mark.parametrize("section,value", [
    ("holders", 0), ("peers", False), ("key_statements", ""),
    ("holders", None), ("peers", {}),
])
def test_falsy_non_list_bundle_section_refused_whole(section, value):
    origin, _, _, _, collection = origin_with_commons()
    data, _ = build_commons(origin, collection.follow_id)
    payload = json.loads(data)
    payload["bundle"][section] = value
    forged = json.dumps(payload).encode()
    assert not verify_commons(forged)["ok"]
    shelf = Node("shelf")
    with pytest.raises(CommonsError):
        adopt_commons(shelf, forged)
    # Nothing landed: no partial import behind the refusal.
    assert not shelf.records and not shelf.collections
    assert not shelf.pending and not shelf.pledges


def test_boolean_totals_and_lying_bundle_timestamp_refused():
    origin = Node("origin")
    identity = Identity.generate()
    work = origin.add_work(
        b"x", identity, title="One Byte", license="CC0",
        provenance="written for the test suite")
    collection = origin.publish_collection(
        identity, "Tiny", [work.work_id])
    data, _ = build_commons(origin, collection.follow_id)
    payload = json.loads(data)
    payload["totals"] = {"works": True, "total_bytes": True}
    assert not verify_commons(json.dumps(payload).encode())["ok"]

    payload = json.loads(data)
    payload["bundle"]["exported_at"] = "tomorrow"
    report = verify_commons(json.dumps(payload).encode())
    assert not report["ok"]
    assert any("exported_at" in p for p in report["problems"])


def test_embedded_unknown_fields_and_lying_ids_refused():
    origin, _, _, _, collection = origin_with_commons()
    data, _ = build_commons(origin, collection.follow_id)
    payload = json.loads(data)
    payload["bundle"]["records"][0]["private_key"] = "claimed"
    payload["bundle"]["collections"][0]["pin_everything"] = True
    payload["bundle"]["manifests"][0]["chunk_bytes"] = "AAAA"
    report = verify_commons(json.dumps(payload).encode())
    assert not report["ok"]
    assert sum("unknown field" in p for p in report["problems"]) == 3

    payload = json.loads(data)
    payload["bundle"]["records"][0]["record_id"] = "cl1rec-" + "0" * 64
    payload["bundle"]["collections"][0]["collection_id"] = (
        "cl1col-" + "0" * 64)
    report = verify_commons(json.dumps(payload).encode())
    assert not report["ok"]
    assert sum("does not match its signed content" in p
               for p in report["problems"]) == 2


def test_invisible_license_and_provenance_state_nothing():
    origin = Node("origin")
    identity = Identity.generate()
    # Refused even earlier now: catalog validation will not sign a
    # license/provenance made of invisible/control characters.
    with pytest.raises(ValueError):
        origin.add_work(
            ONE, identity, title="Ghost Rights",
            license="\u200b\u200d\ufeff", provenance="\x01\x02")

    # Signed into a package by hand, it still does not verify.
    origin2, identity2, _, _, collection2 = origin_with_commons()
    data, _ = build_commons(origin2, collection2.follow_id)
    payload = json.loads(data)
    payload["works"][0]["license"] = "\u200b"
    report = verify_commons(json.dumps(payload).encode())
    assert not report["ok"]
    assert any("license is blank" in p for p in report["problems"])


def test_report_is_bounded_and_summary_licenses_cleaned():
    origin = Node("origin")
    identity = Identity.generate()
    work = origin.add_work(
        ONE, identity, title="Escape Artist",
        license="CC0", provenance="written for the test")
    collection = origin.publish_collection(
        identity, "Escapes", [work.work_id])
    data, _ = build_commons(origin, collection.follow_id)
    # A hand-edited package smuggling an escape into the license:
    # the summary still cleans it before any terminal sees it.
    edited = json.loads(data)
    edited["works"][0]["license"] = "CC0\x1b[31mRED"
    summary = verify_commons(json.dumps(edited).encode())["summary"]
    assert summary["licenses"] == ["CC0?[31mRED"]

    payload = json.loads(data)
    payload["totals"]["works"] = "x" * 200000
    payload.update({f"unknown{i}": 1 for i in range(5000)})
    report = verify_commons(json.dumps(payload).encode())
    assert not report["ok"]
    assert all(len(p) < 1000 for p in report["problems"])


def test_forked_history_below_the_top_refused():
    origin, identity, one, two, collection = origin_with_commons()
    origin.update_collection(identity, collection.series,
                             remove=[two.work_id])
    data, _ = build_commons(origin, collection.follow_id)
    payload = json.loads(data)
    alternate = Collection(
        name="Starter Shelf", work_ids=[two.work_id],
        series=collection.series, version=1, previous="")
    alternate.sign_with(identity)
    payload["bundle"]["collections"].append(alternate.to_dict())
    report = verify_commons(json.dumps(payload).encode())
    assert not report["ok"]
    assert any("history is forked" in p for p in report["problems"])


def test_adopt_refuses_when_shelf_knows_newer_or_fork_branch():
    origin, identity, _, two, collection = origin_with_commons()
    data, _ = build_commons(origin, collection.follow_id)
    newer = origin.update_collection(
        identity, collection.series, remove=[two.work_id])

    shelf = Node("shelf")
    shelf.collections[newer.collection_id] = newer
    with pytest.raises(CommonsError, match="already knows version 2"):
        adopt_commons(shelf, data)
    assert not shelf.records and not shelf.pledges

    fork = Collection(
        name="Starter Shelf", work_ids=[two.work_id],
        series=collection.series, version=1, previous="")
    fork.sign_with(identity)
    shelf2 = Node("shelf2")
    shelf2.collections[fork.collection_id] = fork
    with pytest.raises(CommonsError, match="forked"):
        adopt_commons(shelf2, data)
    assert not shelf2.records and not shelf2.pledges
    # Adopting would have created the fork; the held branch is
    # still the shelf's current version, untouched.
    assert shelf2.current_collections() == [fork]


def test_seed_refuses_forked_or_duplicated_starter_without_side_effects():
    node = Node("shelf")
    identity = Identity.generate()
    seed_starter(node, identity)
    current = node.current_collections()[0]
    fork = Collection(
        name=STARTER_COLLECTION_NAME, work_ids=[],
        series=current.series, version=current.version,
        previous=current.previous)
    fork.sign_with(identity)
    node.collections[fork.collection_id] = fork
    records_before = len(node.records)
    collections_before = len(node.collections)
    with pytest.raises(ValueError, match="forked"):
        seed_starter(node, identity)
    # No second series was silently started behind the fork.
    assert len(node.records) == records_before
    assert len(node.collections) == collections_before

    node2 = Node("shelf2")
    identity2 = Identity.generate()
    seed_starter(node2, identity2)
    node2.publish_collection(identity2, STARTER_COLLECTION_NAME, [])
    with pytest.raises(ValueError, match="more than one starter"):
        seed_starter(node2, identity2)


def test_seed_with_blocked_or_revoked_own_key_touches_nothing():
    node = Node("shelf")
    identity = Identity.generate()
    node.block_curator(identity.public_key_hex)
    with pytest.raises(ValueError, match="blocklist"):
        seed_starter(node, identity)
    assert not node.records and not node.pinned
    assert not node.collections

    node2 = Node("shelf2")
    identity2 = Identity.generate()
    node2.add_key_statement(revoke_statement(identity2))
    with pytest.raises(ValueError, match="revoked"):
        seed_starter(node2, identity2)
    assert not node2.records and not node2.pinned
    assert not node2.collections


def test_seed_repairs_wrong_rights_record_and_tampered_chunk():
    node = Node("shelf")
    identity = Identity.generate()
    for work in STARTER_WORKS:
        node.add_work(
            work.data, identity, title=work.title,
            license="All rights reserved", provenance="mine")
    report = seed_starter(node, identity)
    assert report["added"] == len(STARTER_WORKS)
    # The package now stands behind the corrected, newest record.
    data, _ = build_commons(node, report["follow_id"])
    assert verify_commons(data)["summary"]["licenses"] == [
        STARTER_LICENSE]

    work_id = split_work(STARTER_WORKS[0].data)[0].work_id
    chunk_id = node.manifests[work_id].chunk_ids[0]
    node.chunks[chunk_id] = b"tampered"
    again = seed_starter(node, identity)
    assert again["added"] == 1
    assert node.get_work(work_id) == STARTER_WORKS[0].data
    # And a clean re-run is idempotent again.
    clean = seed_starter(node, identity)
    assert clean["added"] == 0
    assert clean["collection_action"] == "already-current"


def test_seed_repins_unpinned_work_without_duplicate_record():
    node = Node("shelf")
    identity = Identity.generate()
    seed_starter(node, identity)
    work_id = split_work(STARTER_WORKS[0].data)[0].work_id
    node.pinned.discard(work_id)
    node.declined.add(work_id)
    records_before = len(node.records)
    report = seed_starter(node, identity)
    assert report["added"] == 0
    assert work_id in node.pinned and work_id not in node.declined
    assert len(node.records) == records_before


def test_build_uses_curators_newest_record_for_a_work():
    origin = Node("origin")
    identity = Identity.generate()
    work = origin.add_work(
        ONE, identity, title="Work One", license="All rights reserved",
        provenance="first claim")
    # Backdate the first claim so the correction is unambiguously
    # the curator's newest record for the work.
    del origin.records[work.record_id]
    work.created_at -= 60
    work.sign_with(identity)
    origin.records[work.record_id] = work
    origin.add_work(
        ONE, identity, title="Work One", license="CC0",
        provenance="corrected claim")
    collection = origin.publish_collection(
        identity, "Corrected", [work.work_id])
    data, _ = build_commons(origin, collection.follow_id)
    payload = json.loads(data)
    assert payload["works"][0]["license"] == "CC0"
    assert payload["works"][0]["provenance"] == "corrected claim"
    assert verify_commons(data)["ok"]


def test_adopt_still_idempotent_after_hardening():
    origin, _, _, _, collection = origin_with_commons()
    data, _ = build_commons(origin, collection.follow_id)
    shelf = Node("shelf")
    first = adopt_commons(shelf, copy.deepcopy(data))
    second = adopt_commons(shelf, data)
    assert not first["pledge_renewed"] and second["pledge_renewed"]
    assert len(shelf.pledges) == 1
