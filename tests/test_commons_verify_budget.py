"""Commons verify budget: cheap refusals before signature checks.

Reproduced first: a starter-commons package listing one work,
carrying 2,000 forged records for unlisted works and 2,000 forged
collections from an unrelated series, made ``verify_commons``
spend 4,002 signature verifications before refusing it — the
embedded sections were capped by the generic bundle caps
(100,000 records / 10,000 collections) and every entry was
verified before the checks that say it cannot belong. A package
describes one collection, so its embedded sections are now
capped by what it describes (one record and one manifest per
listed work, one collection per version up to the header's, each
plus one so the first extra entry is named for what it is), and
entries that cannot belong are refused unverified. Verification
is still spent where it matters: a forged record for a listed
work is caught by its signature, as before.
"""

import copy
import json

import cypherlibrary.catalog as catalog_module
from cypherlibrary import Identity, Node, build_commons, verify_commons
from cypherlibrary.work import Manifest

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
    data, _ = build_commons(origin, collection.follow_id)
    return origin, identity, one, two, collection, json.loads(data)


def count_verifications(monkeypatch):
    calls = []
    real = catalog_module.verify_signature

    def counting(*args):
        calls.append(args)
        return real(*args)

    monkeypatch.setattr(catalog_module, "verify_signature", counting)
    return calls


def test_forged_flood_costs_no_verifications(monkeypatch):
    _, _, _, _, _, payload = origin_with_commons()
    for i in range(500):
        record = copy.deepcopy(payload["bundle"]["records"][0])
        record["work_id"] = "cl1-" + f"{i:064x}"
        record["signature"] = "00" * 64
        record.pop("record_id", None)
        payload["bundle"]["records"].append(record)
        collection = copy.deepcopy(payload["bundle"]["collections"][0])
        collection["series"] = "cl1ser-" + f"{i:032x}"
        collection["signature"] = "00" * 64
        collection.pop("collection_id", None)
        payload["bundle"]["collections"].append(collection)
        manifest = copy.deepcopy(payload["bundle"]["manifests"][0])
        manifest["work_id"] = "cl1-" + f"{i:064x}"
        payload["bundle"]["manifests"].append(manifest)
    calls = count_verifications(monkeypatch)
    report = verify_commons(json.dumps(payload).encode())
    assert not report["ok"]
    # Only the package's own material is verified: two records
    # and one collection. The flood is refused by the section
    # caps and the belonging checks, unverified.
    assert len(calls) == 3
    assert any("over the cap" in p for p in report["problems"])


def test_unvouched_manifests_never_reach_merkle(monkeypatch):
    _, _, _, _, _, payload = origin_with_commons()
    for i in range(50):
        manifest = copy.deepcopy(payload["bundle"]["manifests"][0])
        manifest["work_id"] = "cl1-" + f"{i:064x}"
        payload["bundle"]["manifests"].append(manifest)
    parsed = []
    real = Manifest.from_dict.__func__

    def counting(cls, data):
        parsed.append(data)
        return real(cls, data)

    monkeypatch.setattr(Manifest, "from_dict", classmethod(counting))
    report = verify_commons(json.dumps(payload).encode())
    assert not report["ok"]
    # Only the two vouched manifests are parsed and Merkle-checked.
    assert len(parsed) == 2


def test_extra_entries_named_without_verification(monkeypatch):
    _, _, _, _, _, payload = origin_with_commons()
    # One duplicate record, one duplicate collection, one
    # duplicate manifest: each is the first extra entry in its
    # section and is named, not merely counted past a cap.
    payload["bundle"]["records"].append(
        copy.deepcopy(payload["bundle"]["records"][0]))
    payload["bundle"]["collections"].append(
        copy.deepcopy(payload["bundle"]["collections"][0]))
    payload["bundle"]["manifests"].append(
        copy.deepcopy(payload["bundle"]["manifests"][0]))
    calls = count_verifications(monkeypatch)
    report = verify_commons(json.dumps(payload).encode())
    assert not report["ok"]
    assert len(calls) == 3
    assert any("more than one embedded record" in p
               for p in report["problems"])
    assert any("collection is repeated" in p
               for p in report["problems"])
    assert any("more than one embedded manifest" in p
               for p in report["problems"])


def test_newer_version_refused_unverified(monkeypatch):
    _, _, _, _, _, payload = origin_with_commons()
    newer = copy.deepcopy(payload["bundle"]["collections"][0])
    newer["version"] = 99
    newer["signature"] = "00" * 64
    newer.pop("collection_id", None)
    payload["bundle"]["collections"].append(newer)
    calls = count_verifications(monkeypatch)
    report = verify_commons(json.dumps(payload).encode())
    assert not report["ok"]
    assert len(calls) == 3
    assert any("newer version than the header" in p
               for p in report["problems"])


def test_forged_listed_record_still_caught_by_signature(monkeypatch):
    _, _, _, _, _, payload = origin_with_commons()
    payload["bundle"]["records"][0]["license"] = "Forged license"
    calls = count_verifications(monkeypatch)
    report = verify_commons(json.dumps(payload).encode())
    assert not report["ok"]
    assert any("does not verify" in p for p in report["problems"])
    assert len(calls) == 3


def test_valid_package_still_verifies():
    _, _, _, _, _, payload = origin_with_commons()
    report = verify_commons(json.dumps(payload).encode())
    assert report["ok"], report["problems"]
