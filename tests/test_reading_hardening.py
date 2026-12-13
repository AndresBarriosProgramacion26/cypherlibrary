"""Adversarial reading-state hardening.

``reading.json`` can arrive from elsewhere — a restored backup, a
copied shelf — so loading treats it as hostile input, and saving
must never follow a planted symlink. Reproduced before the fix: a
deeply nested file crashed the reader with RecursionError, an
oversized file was parsed whole, inconsistent status/percent and
far-future timestamps loaded as written, an older duplicate later
in the file rolled progress back, control characters survived in
notes, unknown fields were silently kept, and saving followed a
symlink planted at the predictable ``reading.json.tmp`` name,
overwriting its target and leaving ``reading.json`` itself a
symlink. A failed save also left memory claiming progress the
disk did not hold.
"""

import json
import os
import stat
import time

import pytest

from cypherlibrary import ReadingState
from cypherlibrary.reading import MAX_ENTRIES, MAX_FILE_BYTES

WORK = "cl1-" + "a" * 64
OTHER = "cl1-" + "b" * 64


def write(tmp_path, payload):
    (tmp_path / "reading.json").write_text(payload, encoding="utf-8")


def entry(**overrides):
    base = {"work_id": WORK, "status": "reading", "percent": 40,
            "note": "chapter 12", "updated": int(time.time())}
    base.update(overrides)
    return base


def test_deeply_nested_file_loses_bookmarks_not_the_reader(tmp_path):
    write(tmp_path, "[" * 50_000 + "]" * 50_000)
    assert ReadingState(tmp_path).entries == {}


def test_oversized_file_is_refused_unread(tmp_path):
    # Valid JSON, valid entry, padded past the cap with junk entries
    # after it: refused whole rather than parsed into memory.
    junk = ",".join(["0"] * (MAX_FILE_BYTES // 2 + 1))
    write(tmp_path, "[" + json.dumps(entry()) + "," + junk + "]")
    assert (tmp_path / "reading.json").stat().st_size > MAX_FILE_BYTES
    assert ReadingState(tmp_path).entries == {}


def test_inconsistent_status_and_percent_are_refused(tmp_path):
    for status, percent in (("finished", 3), ("reading", 100),
                            ("want", 100), ("want", 1)):
        write(tmp_path, json.dumps(
            [entry(status=status, percent=percent)]))
        assert ReadingState(tmp_path).entries == {}, (status, percent)
    for status, percent in (("finished", 100), ("want", 0),
                            ("reading", 0)):
        write(tmp_path, json.dumps(
            [entry(status=status, percent=percent)]))
        loaded = ReadingState(tmp_path).get(WORK)
        assert (loaded.status, loaded.percent) == (status, percent)


def test_far_future_timestamp_is_refused_but_skew_is_kept(tmp_path):
    write(tmp_path, json.dumps([entry(updated=99_999_999_999)]))
    assert ReadingState(tmp_path).entries == {}
    write(tmp_path, json.dumps(
        [entry(updated=int(time.time()) + 3600)]))
    assert ReadingState(tmp_path).get(WORK) is not None


def test_unknown_fields_are_refused(tmp_path):
    write(tmp_path, json.dumps([entry(synced=True)]))
    assert ReadingState(tmp_path).entries == {}


def test_newest_duplicate_wins_regardless_of_order(tmp_path):
    now = int(time.time())
    older = entry(percent=10, note="older", updated=now - 100)
    newer = entry(percent=80, note="newer", updated=now)
    for order in ([older, newer], [newer, older]):
        write(tmp_path, json.dumps(order))
        loaded = ReadingState(tmp_path).get(WORK)
        assert (loaded.percent, loaded.note) == (80, "newer")


def test_junk_entries_cannot_crowd_out_real_bookmarks(tmp_path):
    write(tmp_path, json.dumps(["junk"] * MAX_ENTRIES + [entry()]))
    assert ReadingState(tmp_path).get(WORK).percent == 40


def test_control_characters_are_cleaned_from_loaded_notes(tmp_path):
    write(tmp_path, json.dumps(
        [entry(note="page\x00 340\x1b[31m\nnext")]))
    assert ReadingState(tmp_path).get(WORK).note == "page 340 [31m next"


def test_save_never_follows_a_planted_tmp_symlink(tmp_path):
    victim = tmp_path / "victim.txt"
    victim.write_text("keep me", encoding="utf-8")
    (tmp_path / "reading.json.tmp").symlink_to(victim)
    state = ReadingState(tmp_path)
    state.set(WORK, "reading", 40, "chapter 12")
    assert victim.read_text(encoding="utf-8") == "keep me"
    saved = tmp_path / "reading.json"
    assert not saved.is_symlink()
    assert ReadingState(tmp_path).get(WORK).percent == 40
    # What someone reads is private: owner-only permissions.
    assert stat.S_IMODE(saved.stat().st_mode) == 0o600
    # No temporary files left behind.
    assert [p.name for p in tmp_path.iterdir()
            if p.name.startswith(".reading-")] == []


def test_failed_save_rolls_back_memory(tmp_path, monkeypatch):
    state = ReadingState(tmp_path)
    state.set(WORK, "reading", 40)

    def fail():
        raise OSError("disk full")

    monkeypatch.setattr(state, "_save", fail)
    with pytest.raises(OSError):
        state.set(WORK, "reading", 90)
    assert state.get(WORK).percent == 40
    with pytest.raises(OSError):
        state.set(OTHER, "reading", 10)
    assert state.get(OTHER) is None
    with pytest.raises(OSError):
        state.clear(WORK)
    assert state.get(WORK).percent == 40
    # Disk still agrees with memory.
    assert ReadingState(tmp_path).get(WORK).percent == 40


def test_non_text_note_is_a_value_error(tmp_path):
    state = ReadingState(tmp_path)
    with pytest.raises(ValueError):
        state.set(WORK, "reading", 10, note=340)  # type: ignore[arg-type]
    assert state.entries == {}


def test_round_trip_still_works(tmp_path):
    state = ReadingState(tmp_path)
    state.set(WORK, "want", 0, "  capítulo   12 ")
    state.set(OTHER, "finished", 12)
    loaded = ReadingState(tmp_path)
    assert loaded.get(WORK).note == "capítulo 12"
    assert (loaded.get(OTHER).status, loaded.get(OTHER).percent) == \
        ("finished", 100)
    assert os.path.exists(tmp_path / "reading.json")
