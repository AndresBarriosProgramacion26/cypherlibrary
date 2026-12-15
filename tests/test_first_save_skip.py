"""First-save skip: loading seeds the save-skip memory.

Reproduced before the fix: a shelf written by ``_save`` and
loaded back unchanged rewrote every state file on its first
``_save()`` (all eight present files, inodes changed), because
``_saved_state`` started empty and only a write populated it --
so every CLI command that loaded a shelf and saved anything
paid the whole shelf again, exactly the cost the save-skip
round removed for later saves.

Fix: ``_load`` seeds ``_saved_state`` for files it read cleanly
and completely. The versioned dicts (records, collections,
manifests, pending) are seeded with their mutation version
only when every entry was kept exactly once, in order,
round-tripping exactly; the smaller sections are seeded with
the digest of the bytes read, and ``_save`` skips one only
when its serialization hashes to that digest under an
unchanged stamp. These tests pin both halves: an unchanged
first save rewrites nothing, and anything loading cleaned --
or anything deleted, edited, or swapped for a symlink after
the load -- is still written exactly as before.
"""

import json
import os
import time

from cypherlibrary.identity import Identity
from cypherlibrary.keystatements import revoke_statement
from cypherlibrary.node import Node
from cypherlibrary.peers import PeerAnnouncement, announce
from cypherlibrary.policy import PinPolicy
from cypherlibrary.trust import TrustList
from cypherlibrary.work import split_work


def stamps(shelf):
    return {p.name: (p.stat().st_ino, p.stat().st_mtime_ns)
            for p in shelf.glob("*.json")}


def changed(before, after):
    return {name for name in before if before[name] != after.get(name)}


def make_shelf(tmp_path):
    shelf = tmp_path / "shelf"
    node = Node(path=shelf)
    record = node.add_work(b"hello shelf", Identity.generate(),
                           title="Hello")
    return node, shelf, record


def rewrite(shelf, filename, mutate):
    path = shelf / filename
    data = json.loads(path.read_text(encoding="utf-8"))
    mutate(data)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1),
                    encoding="utf-8")


def test_load_then_unchanged_save_rewrites_nothing(tmp_path):
    _node, shelf, _record = make_shelf(tmp_path)
    before = stamps(shelf)
    loaded = Node(path=shelf)
    loaded._save()
    loaded._save()
    assert stamps(shelf) == before
    # Absent optional files stay absent, as an unchanged save
    # in the writing process already left them.
    for name in ("trust.json", "policy.json", "key_statements.json",
                 "pledges.json", "holder_statements.json",
                 "reputation.json"):
        assert not (shelf / name).exists()


def test_rich_shelf_load_then_unchanged_save_rewrites_nothing(tmp_path):
    shelf = tmp_path / "shelf"
    node = Node(path=shelf)
    identity = Identity.generate()
    record = node.add_work(b"hello shelf", identity, title="Hello")
    collection = node.publish_collection(
        identity, "Shelf picks", [record.work_id])
    node.pledge_collection(collection.follow_id, note="keep it")
    node.set_pin_policy(PinPolicy(languages={"en"}))
    node.trust_list.block(Identity.generate().public_key_hex)
    node.declined.add("cl1-" + "a" * 64)
    pending_manifest, _chunks = split_work(b"not held yet")
    node.pending[pending_manifest.work_id] = pending_manifest
    announcement = announce(
        Identity.generate(), "other shelf", ["http://127.0.0.1:9"])
    node.peers[announcement.node_key] = announcement
    node.publish_holder_statement(Identity.generate())
    statement = revoke_statement(Identity.generate(),
                                 issued_at=int(time.time()))
    node.key_statements[statement.curator] = statement
    node.holdings = {record.work_id: {"other shelf": {
        "served_at": int(time.time()), "claimed_at": None}}}
    node.reputation.record_catalog_ok(
        "http://127.0.0.1:9", int(time.time()))
    node._save()
    before = stamps(shelf)
    # Every state file _save manages is present in this shelf.
    assert set(before) == {
        "records.json", "collections.json", "manifests.json",
        "pending.json", "pinned.json", "declined.json",
        "policy.json", "trust.json", "key_statements.json",
        "pledges.json", "peers.json", "holder_statements.json",
        "holdings.json", "reputation.json",
    }
    loaded = Node(path=shelf)
    loaded._save()
    assert stamps(shelf) == before


def test_edited_file_after_load_is_restored(tmp_path):
    _node, shelf, _record = make_shelf(tmp_path)
    loaded = Node(path=shelf)
    (shelf / "records.json").write_text("[]", encoding="utf-8")
    (shelf / "pinned.json").write_text("[]", encoding="utf-8")
    loaded._save()
    assert len(Node(path=shelf).records) == 1
    assert Node(path=shelf).pinned == loaded.pinned


def test_deleted_file_after_load_is_recreated(tmp_path):
    _node, shelf, _record = make_shelf(tmp_path)
    loaded = Node(path=shelf)
    (shelf / "manifests.json").unlink()
    (shelf / "holdings.json").unlink()
    loaded._save()
    assert len(Node(path=shelf).manifests) == 1
    assert (shelf / "holdings.json").exists()


def test_symlink_swapped_after_load_is_replaced_not_followed(tmp_path):
    _node, shelf, _record = make_shelf(tmp_path)
    loaded = Node(path=shelf)
    victim = tmp_path / "victim.txt"
    victim.write_text("IMPORTANT", encoding="utf-8")
    (shelf / "records.json").unlink()
    os.symlink(victim, shelf / "records.json")
    (shelf / "pinned.json").unlink()
    os.symlink(victim, shelf / "pinned.json")
    loaded._save()
    assert victim.read_text(encoding="utf-8") == "IMPORTANT"
    assert not (shelf / "records.json").is_symlink()
    assert not (shelf / "pinned.json").is_symlink()
    assert len(Node(path=shelf).records) == 1


def test_planted_optional_file_after_load_is_removed(tmp_path):
    _node, shelf, _record = make_shelf(tmp_path)
    loaded = Node(path=shelf)
    # Nobody is blocked and no policy is set: files planted at
    # those names after the load are removed by the next save,
    # as the always-rewriting save removed them.
    (shelf / "trust.json").write_text("{}", encoding="utf-8")
    (shelf / "policy.json").write_text("{}", encoding="utf-8")
    loaded._save()
    assert not (shelf / "trust.json").exists()
    assert not (shelf / "policy.json").exists()


def test_dropped_and_duplicate_records_are_persisted_cleaned(tmp_path):
    _node, shelf, _record = make_shelf(tmp_path)
    rewrite(shelf, "records.json",
            lambda data: data.extend([data[0], {"junk": 1}]))
    before = stamps(shelf)
    loaded = Node(path=shelf)
    assert len(loaded.records) == 1
    loaded._save()
    # Only the cleaned section is rewritten, with the duplicate
    # and the junk entry gone.
    assert changed(before, stamps(shelf)) == {"records.json"}
    assert len(json.loads(
        (shelf / "records.json").read_text(encoding="utf-8"))) == 1


def test_repaired_record_entry_is_persisted_cleaned(tmp_path):
    _node, shelf, _record = make_shelf(tmp_path)
    # An extra field loading drops, and a defaulted field it
    # repairs: the record loads and verifies either way, but
    # the file does not round-trip, so the first save rewrites
    # it in the shape _save writes.
    def mutate(data):
        data[0]["extra"] = 1
        del data[0]["author"]
    rewrite(shelf, "records.json", mutate)
    before = stamps(shelf)
    loaded = Node(path=shelf)
    assert len(loaded.records) == 1
    loaded._save()
    assert changed(before, stamps(shelf)) == {"records.json"}
    entry = json.loads(
        (shelf / "records.json").read_text(encoding="utf-8"))[0]
    assert "extra" not in entry
    assert entry["author"] == ""


def test_duplicate_manifest_and_pending_in_manifests_are_cleaned(
        tmp_path):
    _node, shelf, record = make_shelf(tmp_path)
    rewrite(shelf, "manifests.json", lambda data: data.append(data[0]))
    # A pending entry for a work already held is dropped at load.
    held = json.loads(
        (shelf / "manifests.json").read_text(encoding="utf-8"))[0]
    (shelf / "pending.json").write_text(
        json.dumps([held], indent=1), encoding="utf-8")
    before = stamps(shelf)
    loaded = Node(path=shelf)
    assert loaded.pending == {}
    loaded._save()
    assert changed(before, stamps(shelf)) == {
        "manifests.json", "pending.json"}
    assert len(json.loads(
        (shelf / "manifests.json").read_text(encoding="utf-8"))) == 1
    assert json.loads(
        (shelf / "pending.json").read_text(encoding="utf-8")) == []
    assert record.work_id in loaded.manifests


def test_cleaned_smaller_sections_are_persisted(tmp_path):
    node, shelf, record = make_shelf(tmp_path)
    # pinned: an invalid entry and a duplicate; holdings: an
    # expired sighting; peers: an expired announcement. Each
    # loads cleaned, so each file -- and only those -- is
    # rewritten by the first save.
    rewrite(shelf, "pinned.json",
            lambda data: data.extend(["junk", data[0]]))
    (shelf / "holdings.json").write_text(json.dumps(
        {record.work_id: {"old shelf": {
            "served_at": int(time.time()) - 40 * 86_400,
            "claimed_at": None}}}, indent=1), encoding="utf-8")
    now = int(time.time())
    expired = PeerAnnouncement(
        name="gone", addresses=["http://127.0.0.1:9"],
        created_at=now - 8 * 86_400, expires_at=now - 86_400,
    ).sign_with(Identity.generate())
    (shelf / "peers.json").write_text(
        json.dumps([expired.to_dict()], ensure_ascii=False, indent=1),
        encoding="utf-8")
    before = stamps(shelf)
    loaded = Node(path=shelf)
    assert loaded.pinned == node.pinned
    assert loaded.holdings == {}
    assert loaded.peers == {}
    loaded._save()
    assert changed(before, stamps(shelf)) == {
        "pinned.json", "holdings.json", "peers.json"}
    assert json.loads(
        (shelf / "pinned.json").read_text(encoding="utf-8")) == \
        sorted(node.pinned)
    assert json.loads(
        (shelf / "peers.json").read_text(encoding="utf-8")) == []


def test_superseded_key_statement_is_persisted_cleaned(tmp_path):
    _node, shelf, _record = make_shelf(tmp_path)
    curator = Identity.generate()
    now = int(time.time())
    older = revoke_statement(curator, reason="first", issued_at=now - 60)
    newer = revoke_statement(curator, reason="corrected", issued_at=now)
    (shelf / "key_statements.json").write_text(json.dumps(
        [older.to_dict(), newer.to_dict()],
        ensure_ascii=False, indent=1), encoding="utf-8")
    before = stamps(shelf)
    loaded = Node(path=shelf)
    assert loaded.key_statements[curator.public_key_hex].reason == \
        "corrected"
    loaded._save()
    assert changed(before, stamps(shelf)) == {"key_statements.json"}
    entries = json.loads(
        (shelf / "key_statements.json").read_text(encoding="utf-8"))
    assert [entry["reason"] for entry in entries] == ["corrected"]


def test_empty_optional_files_at_load_are_removed(tmp_path):
    _node, shelf, _record = make_shelf(tmp_path)
    # Present but empty optional sections: loading keeps nobody
    # blocked and no policy, and the first save removes the
    # files exactly as the always-rewriting save did -- the
    # digest seed must not turn remove into a skip.
    (shelf / "trust.json").write_text(
        json.dumps({"blocked": []}, indent=1), encoding="utf-8")
    (shelf / "policy.json").write_text("{}", encoding="utf-8")
    before = stamps(shelf)
    loaded = Node(path=shelf)
    loaded._save()
    assert not (shelf / "trust.json").exists()
    assert not (shelf / "policy.json").exists()
    after = stamps(shelf)
    assert changed(
        {name: stamp for name, stamp in before.items()
         if name in after}, after) == set()


def test_corrupt_and_symlinked_files_at_load_are_rewritten(tmp_path):
    _node, shelf, _record = make_shelf(tmp_path)
    (shelf / "records.json").write_text("{not json", encoding="utf-8")
    victim = tmp_path / "victim.txt"
    victim.write_text("IMPORTANT", encoding="utf-8")
    (shelf / "peers.json").unlink()
    os.symlink(victim, shelf / "peers.json")
    loaded = Node(path=shelf)
    assert loaded.records == {}
    loaded._save()
    assert json.loads(
        (shelf / "records.json").read_text(encoding="utf-8")) == []
    assert victim.read_text(encoding="utf-8") == "IMPORTANT"
    assert not (shelf / "peers.json").is_symlink()
    assert json.loads(
        (shelf / "peers.json").read_text(encoding="utf-8")) == []


def test_mutation_after_load_writes_only_the_changed_section(tmp_path):
    _node, shelf, _record = make_shelf(tmp_path)
    loaded = Node(path=shelf)
    before = stamps(shelf)
    loaded.pinned.add("cl1-" + "b" * 64)
    loaded._save()
    assert changed(before, stamps(shelf)) == {"pinned.json"}
    before = stamps(shelf)
    loaded.add_work(b"second work", Identity.generate(),
                    title="Second")
    assert changed(before, stamps(shelf)) == {
        "records.json", "manifests.json", "pinned.json"}
    assert len(Node(path=shelf).records) == 2


def test_operator_supplied_trust_and_policy_are_not_seeded(tmp_path):
    node, shelf, _record = make_shelf(tmp_path)
    node.trust_list.block(Identity.generate().public_key_hex)
    node.set_pin_policy(PinPolicy(languages={"en"}))
    node._save()
    assert (shelf / "trust.json").exists()
    assert (shelf / "policy.json").exists()
    # A trust list and policy supplied by the caller were not
    # read from disk, so nothing about those files is seeded:
    # the save persists the caller's choices over them.
    loaded = Node(path=shelf, trust_list=TrustList(),
                  pin_policy=PinPolicy())
    loaded._save()
    assert not (shelf / "trust.json").exists()
    assert not (shelf / "policy.json").exists()


def test_plain_dict_swap_after_load_still_saves(tmp_path):
    _node, shelf, _record = make_shelf(tmp_path)
    loaded = Node(path=shelf)
    loaded.records = dict(loaded.records)  # no version counter
    before = stamps(shelf)
    loaded._save()
    assert stamps(shelf) == before
    loaded.records.clear()
    loaded._save()
    assert json.loads(
        (shelf / "records.json").read_text(encoding="utf-8")) == []
