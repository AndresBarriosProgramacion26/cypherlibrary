"""Adversarial shelf-state hardening.

A shelf directory travels — backups restored, folders copied, a
starter shelf handed over — so its JSON state files and chunk files
arrive as hostile input. Reproduced before the fix: deeply nested
JSON in any state file crashed startup with RecursionError (the
fail-closed files included, instead of their named refusal), an
oversized state file was parsed whole into memory, saving followed
a symlink planted at ``records.json`` and overwrote its target
leaving the state file itself a link, an oversized chunk file was
read whole before being rejected, a chunk symlink to a file outside
the shelf loaded and served, a dangling chunk symlink would have
been written through on save, an older peer announcement later in
``peers.json`` rolled a peer back to a stale address, the
known-peer cap gossip enforces did not apply to a loaded file, and
doctor/repair/full-text-index crashed the same nested-JSON way
(the index also saved through a predictable temporary name).
"""

import hashlib
import json
import os
import time

import pytest

from cypherlibrary import Identity, Node, announce
from cypherlibrary.doctor import audit_shelf
from cypherlibrary.fulltext import FullTextIndex
from cypherlibrary.node import MAX_KNOWN_PEERS
from cypherlibrary.repair import repair_shelf
from cypherlibrary.statefile import (
    MAX_STATE_FILE_BYTES,
    read_state_json,
    write_state_text,
)
from cypherlibrary.work import MAX_CHUNK_SIZE

NESTED = "[" * 50_000 + "]" * 50_000
BEST_EFFORT = ["records.json", "collections.json", "manifests.json",
               "pending.json", "pinned.json", "peers.json",
               "holder_statements.json", "holdings.json",
               "reputation.json"]
FAIL_CLOSED = ["trust.json", "policy.json", "declined.json",
               "pledges.json", "key_statements.json"]


@pytest.mark.parametrize("filename", BEST_EFFORT)
def test_nested_best_effort_state_loses_entries_not_the_shelf(
        tmp_path, filename):
    (tmp_path / filename).write_text(NESTED, encoding="utf-8")
    node = Node(path=tmp_path)  # must not raise RecursionError
    assert node.records == {} and node.peers == {}


@pytest.mark.parametrize("filename", FAIL_CLOSED)
def test_nested_fail_closed_state_is_a_named_refusal(tmp_path, filename):
    (tmp_path / filename).write_text(NESTED, encoding="utf-8")
    with pytest.raises(ValueError, match="refusing to start"):
        Node(path=tmp_path)


def test_oversized_state_file_is_refused_unread(tmp_path):
    # A sparse file past the cap: refused by size, never parsed.
    with open(tmp_path / "records.json", "wb") as handle:
        handle.truncate(MAX_STATE_FILE_BYTES + 1)
    assert Node(path=tmp_path).records == {}
    with open(tmp_path / "trust.json", "wb") as handle:
        handle.truncate(MAX_STATE_FILE_BYTES + 1)
    with pytest.raises(ValueError, match="refusing to start"):
        Node(path=tmp_path)


def test_read_state_json_bounds_and_kinds(tmp_path):
    good = tmp_path / "good.json"
    good.write_text('{"a": 1}', encoding="utf-8")
    assert read_state_json(good) == {"a": 1}
    with pytest.raises(ValueError, match="larger than"):
        read_state_json(good, max_bytes=2)
    nested = tmp_path / "nested.json"
    nested.write_text(NESTED, encoding="utf-8")
    with pytest.raises(ValueError, match="nested too deeply"):
        read_state_json(nested)
    with pytest.raises(ValueError, match="not a regular file"):
        read_state_json(tmp_path)  # a directory is not state
    binary = tmp_path / "binary.json"
    binary.write_bytes(b"\xff\xfe{}")
    with pytest.raises(ValueError, match="not UTF-8"):
        read_state_json(binary)


def test_save_replaces_a_planted_symlink_instead_of_following_it(tmp_path):
    victim = tmp_path / "victim.txt"
    victim.write_text("IMPORTANT", encoding="utf-8")
    shelf = tmp_path / "shelf"
    shelf.mkdir()
    os.symlink(victim, shelf / "records.json")
    node = Node(path=shelf)
    node.add_work(b"hello shelf", Identity.generate(), title="Hello")
    assert victim.read_text(encoding="utf-8") == "IMPORTANT"
    assert not (shelf / "records.json").is_symlink()
    # And the saved shelf reloads with the work intact.
    reloaded = Node(path=shelf)
    assert len(reloaded.records) == 1
    work_id = next(iter(reloaded.records.values())).work_id
    assert reloaded.get_work(work_id) == b"hello shelf"
    # No temporary files are left behind.
    assert not [p for p in shelf.iterdir() if p.name.endswith(".tmp")]


def test_write_state_text_keeps_existing_permissions(tmp_path):
    target = tmp_path / "state.json"
    target.write_text("old", encoding="utf-8")
    target.chmod(0o640)
    write_state_text(target, "new")
    assert target.read_text(encoding="utf-8") == "new"
    assert target.stat().st_mode & 0o777 == 0o640


def test_oversized_chunk_file_is_refused_unread(tmp_path):
    chunks = tmp_path / "chunks"
    chunks.mkdir()
    with open(chunks / ("a" * 64), "wb") as handle:
        handle.truncate(MAX_CHUNK_SIZE + 1)
    assert Node(path=tmp_path).chunks == {}


def test_chunk_symlink_to_outside_file_is_not_loaded_or_served(tmp_path):
    data = b"hello"
    cid = hashlib.sha256(data).hexdigest()
    outside = tmp_path / "outside"
    outside.write_bytes(data)
    shelf = tmp_path / "shelf"
    (shelf / "chunks").mkdir(parents=True)
    os.symlink(outside, shelf / "chunks" / cid)
    node = Node(path=shelf)
    assert cid not in node.chunks


def test_save_writes_chunk_over_a_dangling_symlink_not_through_it(tmp_path):
    victim = tmp_path / "victim.txt"  # does not exist yet: dangling
    shelf = tmp_path / "shelf"
    node = Node(path=shelf)
    record = node.add_work(b"chunk bytes", Identity.generate(),
                           title="Chunks")
    cid = next(iter(node.chunks))
    chunk_file = shelf / "chunks" / cid
    chunk_file.unlink()
    os.symlink(victim, chunk_file)
    node._save()
    assert not victim.exists()  # never written through the link
    assert not chunk_file.is_symlink()
    assert Node(path=shelf).get_work(record.work_id) == b"chunk bytes"


def test_older_peer_announcement_in_file_does_not_roll_back(tmp_path):
    identity = Identity.generate()
    newer = announce(identity, "shelf", ["http://203.0.113.10:8788"])
    older = announce(identity, "shelf", ["http://203.0.113.99:8788"])
    older.created_at = newer.created_at - 3600
    older.expires_at = newer.expires_at
    older.sign_with(identity)  # re-sign the backdated claim
    # Newest first, stale copy later: file order must not win.
    (tmp_path / "peers.json").write_text(
        json.dumps([newer.to_dict(), older.to_dict()]), encoding="utf-8")
    node = Node(path=tmp_path)
    assert node.peers[identity.public_key_hex].addresses == \
        ["http://203.0.113.10:8788"]


def test_loaded_peers_obey_the_known_peer_cap(tmp_path):
    now = int(time.time())
    announcements = []
    for index in range(MAX_KNOWN_PEERS + 5):
        identity = Identity.generate()
        announcement = announce(
            identity, f"shelf-{index}", ["http://203.0.113.10:8788"])
        announcement.created_at = now - (MAX_KNOWN_PEERS + 5 - index)
        announcement.expires_at = now + 86400
        announcement.sign_with(identity)  # re-sign the stated dates
        announcements.append(announcement)
    (tmp_path / "peers.json").write_text(
        json.dumps([a.to_dict() for a in announcements]),
        encoding="utf-8")
    node = Node(path=tmp_path)
    assert len(node.peers) == MAX_KNOWN_PEERS
    # The five oldest were dropped, the newest kept.
    assert announcements[-1].node_key in node.peers
    assert announcements[0].node_key not in node.peers


def test_doctor_and_repair_report_nested_state_not_crash(tmp_path):
    (tmp_path / "records.json").write_text(NESTED, encoding="utf-8")
    report = audit_shelf(tmp_path)
    assert any("records.json" in finding.message
               for finding in report.findings)
    repair = repair_shelf(tmp_path)
    assert any("records.json" in issue.message
               for issue in repair.unrepairable)
    # Repair left the unreadable file exactly as it was.
    assert (tmp_path / "records.json").read_text(
        encoding="utf-8") == NESTED


def test_fulltext_index_nested_file_and_planted_tmp_symlink(tmp_path):
    (tmp_path / "fulltext_index.json").write_text(NESTED, encoding="utf-8")
    index = FullTextIndex(tmp_path)  # must not raise RecursionError
    assert len(index) == 0
    victim = tmp_path / "victim.txt"
    victim.write_text("IMPORTANT", encoding="utf-8")
    os.symlink(victim, tmp_path / "fulltext_index.json.tmp")
    work = "cl1-" + "a" * 64
    index.put(work, "txt", [("", "some extracted words")])
    index.save_if_dirty()
    assert victim.read_text(encoding="utf-8") == "IMPORTANT"
    assert not (tmp_path / "fulltext_index.json").is_symlink()
    assert FullTextIndex(tmp_path).get(work, "txt") is not None
