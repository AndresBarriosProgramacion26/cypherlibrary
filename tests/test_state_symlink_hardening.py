"""Adversarial state-file symlink hardening.

A shelf directory travels, so its state files arrive as hostile
input — but presence was judged with ``Path.exists()``, which
follows links, and ``read_state_json`` opened by path after a
following ``stat``. Reproduced before the fix: a dangling symlink
planted at ``trust.json`` (or ``key_statements.json``) looked
exactly like no file at all, so the fail-closed files failed open
and the shelf started with nobody blocked and no curator revoked;
a symlink to an empty trust list stored outside the shelf was
followed and trusted; ``doctor`` reported nothing for either; a
dangling ``relay.json`` link silently minted a fresh relay
identity; and ``chunks/`` itself as a symlink was followed both
ways — outside chunks loaded and were served as this shelf's, and
the save-time prune then deleted every 64-hex file in the target
directory that this shelf did not hold. ``reading.json`` followed
links too, and a FIFO there would have hung the load.
"""

import hashlib
import json
import os
import shutil

import pytest

from cypherlibrary import Identity, Node, ReadingState
from cypherlibrary.doctor import audit_shelf
from cypherlibrary.relay import RelayError, load_or_create_relay_identity
from cypherlibrary.statefile import read_state_json

FAIL_CLOSED = ["trust.json", "key_statements.json", "policy.json",
               "declined.json", "pledges.json"]


@pytest.mark.parametrize("filename", FAIL_CLOSED)
def test_dangling_symlink_at_fail_closed_file_refuses_start(
        tmp_path, filename):
    os.symlink(tmp_path / "nowhere.json", tmp_path / filename)
    with pytest.raises(ValueError, match="refusing to start"):
        Node(path=tmp_path)


def test_symlink_to_outside_empty_trust_list_is_not_followed(tmp_path):
    outside = tmp_path / "outside-trust.json"
    outside.write_text('{"blocked": []}', encoding="utf-8")
    shelf = tmp_path / "shelf"
    shelf.mkdir()
    os.symlink(outside, shelf / "trust.json")
    with pytest.raises(ValueError, match="symbolic link"):
        Node(path=shelf)
    assert outside.read_text(encoding="utf-8") == '{"blocked": []}'


def test_read_state_json_refuses_symlink_and_fifo(tmp_path):
    target = tmp_path / "target.json"
    target.write_text('{"a": 1}', encoding="utf-8")
    link = tmp_path / "state.json"
    os.symlink(target, link)
    with pytest.raises(ValueError, match="symbolic link"):
        read_state_json(link)
    os.symlink(tmp_path / "missing.json", tmp_path / "dangling.json")
    with pytest.raises(ValueError, match="symbolic link"):
        read_state_json(tmp_path / "dangling.json")
    if hasattr(os, "mkfifo"):
        fifo = tmp_path / "fifo.json"
        os.mkfifo(fifo)
        with pytest.raises(ValueError, match="not a regular file"):
            read_state_json(fifo)  # must refuse, never hang


def test_best_effort_state_symlink_loads_nothing(tmp_path):
    outside = tmp_path / "outside.json"
    outside.write_text("[]", encoding="utf-8")
    shelf = tmp_path / "shelf"
    shelf.mkdir()
    os.symlink(outside, shelf / "records.json")
    assert Node(path=shelf).records == {}


def test_chunks_symlink_refuses_start_and_outside_survives(tmp_path):
    evil = tmp_path / "evil"
    evil.mkdir()
    victim = evil / ("b" * 64)
    victim.write_bytes(b"not this shelf's chunk")
    data = b"hello outside"
    (evil / hashlib.sha256(data).hexdigest()).write_bytes(data)
    shelf = tmp_path / "shelf"
    shelf.mkdir()
    os.symlink(evil, shelf / "chunks", target_is_directory=True)
    with pytest.raises(ValueError, match="chunks"):
        Node(path=shelf)
    assert victim.read_bytes() == b"not this shelf's chunk"
    report = audit_shelf(shelf)
    assert any(f.severity == "problem" and "chunks" in f.message
               and "symbolic link" in f.message
               for f in report.findings)
    assert report.summary["chunk_files"] == 0


def test_chunks_plain_file_refuses_start_by_name(tmp_path):
    (tmp_path / "chunks").write_bytes(b"not a directory")
    with pytest.raises(ValueError, match="chunks"):
        Node(path=tmp_path)


def test_chunks_swapped_after_load_refuses_save(tmp_path):
    shelf = tmp_path / "shelf"
    node = Node(path=shelf)
    node.add_work(b"held work", Identity.generate(), title="Held")
    evil = tmp_path / "evil"
    evil.mkdir()
    victim = evil / ("c" * 64)
    victim.write_bytes(b"victim")
    shutil.rmtree(shelf / "chunks")
    os.symlink(evil, shelf / "chunks", target_is_directory=True)
    with pytest.raises(ValueError, match="refusing to save"):
        node._save()
    assert victim.read_bytes() == b"victim"
    assert sorted(p.name for p in evil.iterdir()) == ["c" * 64]


def test_doctor_reports_dangling_trust_symlink(tmp_path):
    os.symlink(tmp_path / "nowhere.json", tmp_path / "trust.json")
    report = audit_shelf(tmp_path)
    assert any("trust.json" in f.message for f in report.findings)


def test_dangling_relay_symlink_fails_closed(tmp_path):
    os.symlink(tmp_path / "nowhere.json", tmp_path / "relay.json")
    with pytest.raises(RelayError, match="unreadable"):
        load_or_create_relay_identity(tmp_path, "http://r.example")
    assert (tmp_path / "relay.json").is_symlink()  # nothing minted over it


def test_reading_symlink_and_fifo_are_not_followed(tmp_path):
    work_id = "cl1-" + "a" * 64
    outside = tmp_path / "outside-reading.json"
    outside.write_text(json.dumps([{
        "work_id": work_id, "status": "reading", "percent": 40,
        "note": "", "updated_at": 1,
    }]), encoding="utf-8")
    shelf = tmp_path / "shelf"
    shelf.mkdir()
    os.symlink(outside, shelf / "reading.json")
    assert ReadingState(shelf).get(work_id) is None
    if hasattr(os, "mkfifo"):
        fifo_shelf = tmp_path / "fifo-shelf"
        fifo_shelf.mkdir()
        os.mkfifo(fifo_shelf / "reading.json")
        assert ReadingState(fifo_shelf).entries == {}  # never hangs
