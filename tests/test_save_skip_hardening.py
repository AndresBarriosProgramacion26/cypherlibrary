"""Save-skip hardening: an unchanged save rewrites nothing.

Reproduced before the fix: on a shelf of 20,000 records and
20,000 chunks, one ``_save()`` with nothing changed cost ~1.2 s,
re-serialized and rewrote every state file (a 15 MB
``records.json`` included, inode changed) and lstat-ed every
chunk file -- so a round that changed only reputation or
holdings paid the whole shelf again, every round.

Fix: ``_save`` remembers what it wrote (on-disk stamp, and the
mutation version of the catalog/collections/manifest dicts or
the serialized text of the smaller sections) and skips a file
only while its stamp is exactly the one that write left; the
chunk directory is scanned only when the chunk set or the
directory's own stamp changed. These tests pin both halves:
nothing unchanged is rewritten, and anything deleted, edited,
or swapped for a symlink since the write is repaired exactly
as the old always-rewrite save repaired it.
"""

import copy
import hashlib
import os
import time

from cypherlibrary.identity import Identity
from cypherlibrary.node import Node


def stamps(shelf):
    return {p.name: (p.stat().st_ino, p.stat().st_mtime_ns)
            for p in shelf.glob("*.json")}


def make_shelf(tmp_path):
    shelf = tmp_path / "shelf"
    node = Node(path=shelf)
    record = node.add_work(b"hello shelf", Identity.generate(),
                           title="Hello")
    return node, shelf, record


def test_unchanged_save_rewrites_nothing(tmp_path):
    node, shelf, _record = make_shelf(tmp_path)
    before = stamps(shelf)
    node._save()
    node._save()
    assert stamps(shelf) == before


def test_only_the_changed_section_is_rewritten(tmp_path):
    node, shelf, _record = make_shelf(tmp_path)
    before = stamps(shelf)
    node.pinned.add("a" * 64)
    node._save()
    after = stamps(shelf)
    changed = {name for name in before if before[name] != after[name]}
    assert changed == {"pinned.json"}
    assert "a" * 64 in (shelf / "pinned.json").read_text()


def test_new_record_is_persisted_after_skips(tmp_path):
    node, shelf, _record = make_shelf(tmp_path)
    node._save()  # everything now skippable
    node.add_work(b"second work", Identity.generate(), title="Second")
    reloaded = Node(path=shelf)
    assert len(reloaded.records) == 2
    assert len(reloaded.manifests) == 2


def test_deleted_state_file_is_recreated(tmp_path):
    node, shelf, _record = make_shelf(tmp_path)
    (shelf / "records.json").unlink()
    node._save()
    assert len(Node(path=shelf).records) == 1


def test_edited_state_file_is_restored(tmp_path):
    node, shelf, _record = make_shelf(tmp_path)
    (shelf / "pinned.json").write_text("[]", encoding="utf-8")
    node._save()
    assert Node(path=shelf).pinned == node.pinned


def test_planted_state_symlink_is_replaced_not_followed(tmp_path):
    node, shelf, _record = make_shelf(tmp_path)
    victim = tmp_path / "victim.txt"
    victim.write_text("IMPORTANT", encoding="utf-8")
    (shelf / "records.json").unlink()
    os.symlink(victim, shelf / "records.json")
    node._save()
    assert victim.read_text(encoding="utf-8") == "IMPORTANT"
    assert not (shelf / "records.json").is_symlink()
    assert len(Node(path=shelf).records) == 1


def test_absent_file_stays_absent_and_planted_one_is_removed(tmp_path):
    node, shelf, _record = make_shelf(tmp_path)
    assert not (shelf / "trust.json").exists()
    node._save()
    assert not (shelf / "trust.json").exists()
    # A trust.json planted while nobody is blocked is removed by
    # the next save, as the old always-rewrite save removed it.
    (shelf / "trust.json").write_text("{}", encoding="utf-8")
    node._save()
    assert not (shelf / "trust.json").exists()


def test_chunk_symlink_and_deletion_are_repaired(tmp_path):
    node, shelf, record = make_shelf(tmp_path)
    cid = next(iter(node.chunks))
    chunk_file = shelf / "chunks" / cid
    victim = tmp_path / "victim.txt"  # dangling target
    chunk_file.unlink()
    os.symlink(victim, chunk_file)
    node._save()
    assert not victim.exists()
    assert not chunk_file.is_symlink()
    assert Node(path=shelf).get_work(record.work_id) == b"hello shelf"
    chunk_file.unlink()
    node._save()
    assert chunk_file.is_file()
    assert Node(path=shelf).get_work(record.work_id) == b"hello shelf"


def test_planted_orphan_chunk_is_pruned(tmp_path):
    node, shelf, _record = make_shelf(tmp_path)
    orphan = shelf / "chunks" / ("b" * 64)
    orphan.write_bytes(b"orphan")
    node._save()
    assert not orphan.exists()


def test_dropped_chunk_is_pruned_from_disk(tmp_path):
    node, shelf, _record = make_shelf(tmp_path)
    cid = next(iter(node.chunks))
    del node.chunks[cid]
    node._save()
    assert not (shelf / "chunks" / cid).exists()


def test_plain_dict_swap_still_saves(tmp_path):
    node, shelf, _record = make_shelf(tmp_path)
    node.records = dict(node.records)  # no version counter
    node._save()
    node._save()
    assert len(Node(path=shelf).records) == 1


def test_unchanged_save_on_a_large_shelf_is_cheap(tmp_path):
    node, shelf, record = make_shelf(tmp_path)
    for index in range(5000):
        clone = copy.copy(record)
        clone.title = f"Hello {index}"
        node.records[clone.record_id] = clone
    for index in range(5000):
        data = f"chunk-{index}".encode()
        node.chunks[hashlib.sha256(data).hexdigest()] = data
    node._save()
    before = stamps(shelf)
    started = time.perf_counter()
    for _ in range(5):
        node._save()
    elapsed = time.perf_counter() - started
    assert stamps(shelf) == before
    # Before the fix each unchanged save re-serialized ~4 MB of
    # records and lstat-ed 5,000 chunk files (~0.3 s each here,
    # ~1.2 s at 20,000). Five skips are milliseconds.
    assert elapsed < 1.0
