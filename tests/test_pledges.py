"""Preservation pledges (v0.3 replication-health slice).

Health could say a work was down to its last known sources, but
nothing recorded a volunteer's decision to *be* a source for a whole
collection — a policy change or a stray unpin could quietly drop
the works the operator meant to keep. A pledge binds this shelf:
sync pins the collection's works over policy/declined, unpin refuses
them while the pledge is active, expiry stops the binding but stays
listed, and status says plainly when the pledge is not being kept.
"""

import json
import time

import pytest

from cypherlibrary import Identity, Node, PinPolicy
from cypherlibrary.cli import main
from cypherlibrary.pledges import Pledge, is_valid_pledge_target


def origin_with_collection():
    origin = Node("origin")
    identity = Identity.generate()
    one = origin.add_work(b"one", identity, title="One", language="pt")
    two = origin.add_work(b"two", identity, title="Two", language="pt")
    collection = origin.publish_collection(
        identity, "Starter", [one.work_id, two.work_id])
    return origin, identity, one, two, collection


def test_pledge_before_sync_pins_over_policy_and_declined():
    origin, identity, one, two, collection = origin_with_collection()
    # Policy would refuse both works (wrong language), and one was
    # explicitly unpinned earlier. The pledge is the newer, explicit
    # commitment and wins on sync.
    shelf = Node("shelf", pin_policy=PinPolicy(languages=["en"]))
    shelf.declined.add(one.work_id)
    result = shelf.pledge_collection(collection.follow_id)
    assert not result["renewed"]
    assert shelf.pledge_status()[0]["state"] == "unknown"
    shelf.sync_from(origin)
    assert shelf.has_work(one.work_id) and shelf.has_work(two.work_id)
    row = shelf.pledge_status()[0]
    assert row["state"] == "keeping" and row["held"] == 2
    assert row["min_known_copies"] == 2  # this shelf + origin served


def test_pledge_tracks_collection_updates_but_version_pledge_does_not():
    origin, identity, one, two, collection = origin_with_collection()
    follower = Node("follower", pin_policy=PinPolicy(languages=["en"]))
    follower.pledge_collection(collection.follow_id)
    follower.sync_from(origin)
    three = origin.add_work(b"three", identity, title="Three",
                            language="pt")
    origin.update_collection(identity, collection.series,
                             add=[three.work_id])
    follower.sync_from(origin)
    assert follower.has_work(three.work_id)
    assert follower.pledge_status()[0]["works"] == 3

    exact = Node("exact", pin_policy=PinPolicy(languages=["en"]))
    exact.pledge_collection(collection.collection_id)
    exact.sync_from(origin)  # origin now serves v2 as current
    assert exact.has_work(one.work_id) and exact.has_work(two.work_id)
    assert not exact.has_work(three.work_id)
    assert exact.pledge_status()[0]["works"] == 2


def test_copied_series_under_another_key_selects_nothing():
    origin, identity, one, two, collection = origin_with_collection()
    thief = Identity.generate()
    copy = Node("copy")
    forged = origin.publish_collection(thief, "Copy", [one.work_id])
    # Same series string, different curator: the follow ID names the
    # key, so the pledge must not pin from the copy.
    forged.series = collection.series
    forged.sign_with(thief)
    shelf = Node("shelf", pin_policy=PinPolicy(languages=["en"]))
    shelf.pledge_collection(collection.follow_id)
    shelf.add_collection(forged)
    shelf.sync_from(origin)
    assert shelf.has_work(one.work_id)  # via the real collection
    row = shelf.pledge_status()[0]
    assert row["collection_name"] == "Starter"


def test_unpin_refused_while_pledged_then_allowed_after_removal():
    origin, identity, one, two, collection = origin_with_collection()
    shelf = Node("shelf")
    shelf.pledge_collection(collection.follow_id)
    shelf.sync_from(origin)
    with pytest.raises(ValueError, match="preservation pledge"):
        shelf.unpin(one.work_id)
    assert shelf.has_work(one.work_id)
    assert shelf.remove_pledge(collection.follow_id)
    assert not shelf.remove_pledge(collection.follow_id)
    # Removing the pledge deletes nothing by itself...
    assert shelf.has_work(one.work_id)
    # ...but unpin works again afterwards.
    shelf.unpin(one.work_id)
    assert not shelf.has_work(one.work_id)


def test_expired_pledge_stops_binding_but_stays_listed():
    origin, identity, one, two, collection = origin_with_collection()
    now = int(time.time())
    shelf = Node("shelf", pin_policy=PinPolicy(languages=["en"]))
    shelf.pledge_collection(collection.follow_id, until=now - 60,
                            now=now - 3600)
    row = shelf.pledge_status(now=now)[0]
    assert row["state"] == "expired" and not row["active"]
    # Expired: sync obeys the policy again, unpin is free again.
    shelf.sync_from(origin)
    assert not shelf.has_work(one.work_id)
    shelf.unpin(one.work_id)  # no raise
    # Renewing keeps the original pledge date, moves the expiry.
    result = shelf.pledge_collection(
        collection.follow_id, until=now + 3600, now=now)
    assert result["renewed"]
    assert result["pledge"].pledged_at == now - 3600
    shelf.sync_from(origin)
    assert shelf.has_work(one.work_id)


def test_incomplete_and_unknown_status_say_what_is_missing():
    origin, identity, one, two, collection = origin_with_collection()
    shelf = Node("shelf")
    shelf.pledge_collection(collection.follow_id)
    row = shelf.pledge_status()[0]
    assert row["state"] == "unknown" and row["works"] == 0
    # Catalog arrives without chunks (budget of zero): incomplete,
    # with the missing works named.
    broke = Node("broke", max_storage_bytes=0)
    broke.pledge_collection(collection.follow_id)
    broke.sync_from(origin)
    row = broke.pledge_status()[0]
    assert row["state"] == "incomplete"
    assert row["missing"] == 2
    assert set(row["missing_work_ids"]) == {one.work_id, two.work_id}
    assert row["min_known_copies"] == 1  # origin served them


def test_pledge_target_validation():
    assert is_valid_pledge_target("cl1col-" + "a" * 64)
    assert is_valid_pledge_target("cl1ser-" + "a" * 32 + "@" + "b" * 64)
    assert not is_valid_pledge_target("cl1ser-" + "a" * 32)  # bare series
    assert not is_valid_pledge_target("cl1ser-" + "a" * 32 + "@" + "b" * 63)
    assert not is_valid_pledge_target("cl1-" + "a" * 64)  # a work, not a list
    assert not is_valid_pledge_target(None)
    shelf = Node("shelf")
    with pytest.raises(ValueError, match="bare series"):
        shelf.pledge_collection("cl1ser-" + "a" * 32)
    with pytest.raises(ValueError, match="expire before"):
        Pledge(target="cl1col-" + "a" * 64, pledged_at=100, until=100)
    with pytest.raises(ValueError, match="unknown pledge fields"):
        Pledge.from_dict({"target": "cl1col-" + "a" * 64,
                          "pledged_at": 100, "signed": True})


def test_pledges_persist_and_corrupt_file_fails_closed(tmp_path):
    origin, identity, one, two, collection = origin_with_collection()
    shelf = Node("shelf", path=tmp_path)
    shelf.pledge_collection(collection.follow_id, note="keep these")
    reloaded = Node("shelf", path=tmp_path)
    assert list(reloaded.pledges) == [collection.follow_id]
    assert reloaded.pledges[collection.follow_id].note == "keep these"
    assert reloaded.stats()["pledges_active"] == 1
    # A corrupt pledges file stops the node instead of silently
    # dropping the commitment.
    (tmp_path / "pledges.json").write_text(
        json.dumps([{"target": "nonsense", "pledged_at": 1}]),
        encoding="utf-8")
    with pytest.raises(ValueError, match="preservation pledges"):
        Node("shelf", path=tmp_path)


def test_health_marks_pledged_works(tmp_path, capsys):
    origin, identity, one, two, collection = origin_with_collection()
    shelf = Node("shelf", path=tmp_path)
    shelf.pledge_collection(collection.follow_id)
    shelf.sync_from(origin)
    rows = {row["work_id"]: row for row in shelf.replication_health()}
    assert rows[one.work_id]["pledged_here"]
    assert main(["--data", str(tmp_path), "pledge", "list"]) == 0
    out = capsys.readouterr().out
    assert "keeping: Starter" in out and "2/2 work(s) held" in out


def test_cli_pledge_add_remove_and_bad_date(tmp_path, capsys):
    target = "cl1ser-" + "a" * 32 + "@" + "b" * 64
    assert main(["--data", str(tmp_path), "pledge", "add", target,
                 "--until", "2027-01-01", "--note", "starter"]) == 0
    assert "Pledged" in capsys.readouterr().out
    assert main(["--data", str(tmp_path), "pledge", "list"]) == 0
    out = capsys.readouterr().out
    assert "unknown" in out and "until 2027-01-01" in out
    assert main(["--data", str(tmp_path), "pledge", "add", target,
                 "--until", "not-a-date"]) == 1
    assert main(["--data", str(tmp_path), "pledge", "add",
                 "cl1ser-" + "a" * 32]) == 1  # bare series refused
    assert main(["--data", str(tmp_path), "pledge", "remove", target]) == 0
    assert "Pledge removed" in capsys.readouterr().out
    assert main(["--data", str(tmp_path), "pledge", "list"]) == 0
    assert "No preservation pledges" in capsys.readouterr().out


def test_forked_series_pledge_selects_nothing_and_says_so():
    from cypherlibrary.catalog import Collection

    origin, identity, one, two, collection = origin_with_collection()
    left = Collection(name="Starter", work_ids=[one.work_id],
                      series=collection.series, version=2,
                      previous=collection.collection_id)
    left.sign_with(identity)
    right = Collection(name="Starter", work_ids=[two.work_id],
                       series=collection.series, version=2,
                       previous=collection.collection_id)
    right.sign_with(identity)
    shelf = Node("shelf", pin_policy=PinPolicy(languages=["en"]))
    shelf.pledge_collection(collection.follow_id)
    for fork in (collection, left, right):
        assert shelf.add_collection(fork)
    assert shelf.pledge_status()[0]["state"] == "forked"
    shelf.sync_from(origin)
    assert not shelf.has_work(one.work_id)


def test_pledge_never_resurrects_blocked_curator_material():
    origin, identity, one, two, collection = origin_with_collection()
    shelf = Node("shelf")
    shelf.block_curator(identity.public_key_hex)
    shelf.pledge_collection(collection.follow_id)
    shelf.sync_from(origin)
    assert not shelf.has_work(one.work_id)
    assert shelf.pledge_status()[0]["state"] == "unknown"
