"""Backup/restore adversarial hardening (2026-12-13 pass).

Backup/restore was hostile-input reviewed when it was built, but it
predates the checklist the later shelf-state passes developed.
Reproduced first, then fixed: a manifest ``created_at`` far in the
future restored every file and then crashed the CLI printing the
date, so the post-restore doctor never ran; ``reading.json`` —
which the shelf keeps owner-only — came back group/world-readable
and the chunks directory landed world-writable under umask 0; a
state file (or the whole ``chunks`` directory) swapped for a
symlink between inventory and read was followed, archiving outside
content under a shelf name, and a FIFO swap would have hung the
backup; the total-size cap was checked only after hashing the
whole shelf; the inventory materialised the whole directory and
reported every skipped file without bound; a target directory
that appeared during extraction was silently replaced by the
rename; and the entry-count cap was checked only after zipfile
had parsed a few hundred thousand central-directory entries into
memory. A destination name near the filesystem limit also failed
on its own temporary name.
"""

import io
import json
import os
import struct
import time
import zipfile

import pytest

from cypherlibrary import backup as backup_module
from cypherlibrary.backup import (
    MANIFEST_NAME,
    BackupError,
    create_backup,
    restore_backup,
)
from cypherlibrary.cli import main

CHUNK = "a" * 64


def make_shelf(tmp_path, name="shelf"):
    shelf = tmp_path / name
    (shelf / "chunks").mkdir(parents=True)
    (shelf / "records.json").write_text("[]")
    (shelf / "reading.json").write_text("[]")
    (shelf / "curator.key").write_text("ab" * 32 + "\n")
    (shelf / "chunks" / CHUNK).write_bytes(b"chunk-bytes")
    return shelf


def rewrite_manifest(archive, dest, edit):
    with zipfile.ZipFile(archive) as source:
        entries = [(info.filename, source.read(info.filename))
                   for info in source.infolist()]
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as out:
        for name, data in entries:
            if name == MANIFEST_NAME:
                manifest = json.loads(data)
                edit(manifest)
                data = json.dumps(manifest).encode()
            out.writestr(name, data)
    return dest


def swap_after_inventory(monkeypatch, swap):
    original = backup_module._inventory

    def wrapper(data_dir, include_keys):
        result = original(data_dir, include_keys)
        swap(data_dir)
        return result

    monkeypatch.setattr(backup_module, "_inventory", wrapper)


def test_future_created_at_refused_before_anything_lands(
        tmp_path, capsys):
    shelf = make_shelf(tmp_path)
    archive = tmp_path / "shelf.zip"
    create_backup(shelf, archive)
    hostile = rewrite_manifest(
        archive, tmp_path / "hostile.zip",
        lambda m: m.update(created_at=99_999_999_999_999))
    target = tmp_path / "restored"
    with pytest.raises(BackupError, match="far in the future"):
        restore_backup(hostile, target)
    assert not target.exists()
    # Through the CLI it is a named refusal, exit 1 — not the
    # ValueError traceback that used to skip the doctor audit.
    assert main(["--data", str(target), "restore",
                 str(hostile)]) == 1
    assert "far in the future" in capsys.readouterr().err
    assert not target.exists()
    # A stamp inside the one-day skew still restores.
    soon = rewrite_manifest(
        archive, tmp_path / "soon.zip",
        lambda m: m.update(created_at=int(time.time()) + 3600))
    restore_backup(soon, target)
    assert (target / "records.json").exists()
    # And backup refuses to write such an archive in the first
    # place.
    with pytest.raises(BackupError, match="creation time"):
        create_backup(shelf, tmp_path / "future.zip",
                      created_at=int(time.time()) + 10 * 86_400)


@pytest.mark.skipif(os.name != "posix", reason="POSIX modes")
def test_private_files_and_chunks_dir_modes_exact(tmp_path):
    shelf = make_shelf(tmp_path)
    archive = tmp_path / "shelf.zip"
    create_backup(shelf, archive, include_keys=True)
    old_umask = os.umask(0)
    try:
        restore_backup(archive, tmp_path / "restored")
    finally:
        os.umask(old_umask)
    restored = tmp_path / "restored"
    # reading.json is private state, like the keys: restore must
    # not widen it to the umask's 0644 (or 0666).
    assert (restored / "reading.json").stat().st_mode & 0o777 == 0o600
    assert (restored / "curator.key").stat().st_mode & 0o777 == 0o600
    # The chunks directory is never group/world-writable.
    assert (restored / "chunks").stat().st_mode & 0o777 == 0o755


def test_state_file_swapped_for_symlink_is_not_followed(
        tmp_path, monkeypatch):
    shelf = make_shelf(tmp_path)
    outside = tmp_path / "outside.txt"
    outside.write_text("outside content")

    def swap(data_dir):
        (data_dir / "records.json").unlink()
        (data_dir / "records.json").symlink_to(outside)

    swap_after_inventory(monkeypatch, swap)
    dest = tmp_path / "shelf.zip"
    with pytest.raises(BackupError, match="records.json"):
        create_backup(shelf, dest)
    assert not dest.exists()


def test_chunks_directory_swapped_for_symlink_is_not_followed(
        tmp_path, monkeypatch):
    shelf = make_shelf(tmp_path)
    evil = tmp_path / "evil-chunks"
    evil.mkdir()
    (evil / CHUNK).write_bytes(b"evil chunk")

    def swap(data_dir):
        (data_dir / "chunks" / CHUNK).unlink()
        (data_dir / "chunks").rmdir()
        (data_dir / "chunks").symlink_to(evil, target_is_directory=True)

    swap_after_inventory(monkeypatch, swap)
    dest = tmp_path / "shelf.zip"
    with pytest.raises(BackupError, match="chunks"):
        create_backup(shelf, dest)
    assert not dest.exists()


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs FIFO")
def test_state_file_swapped_for_fifo_refuses_not_hangs(
        tmp_path, monkeypatch):
    shelf = make_shelf(tmp_path)

    def swap(data_dir):
        (data_dir / "records.json").unlink()
        os.mkfifo(data_dir / "records.json")

    swap_after_inventory(monkeypatch, swap)
    with pytest.raises(BackupError, match="no longer a regular file"):
        create_backup(shelf, tmp_path / "shelf.zip")


def test_total_size_cap_decided_before_hashing(tmp_path, monkeypatch):
    shelf = make_shelf(tmp_path)
    with open(shelf / "chunks" / ("b" * 64), "wb") as handle:
        handle.truncate(50 * 1024**2)
    monkeypatch.setattr(backup_module, "MAX_BACKUP_TOTAL_BYTES", 1024)

    def forbidden_hash(handle):
        raise AssertionError("hashed before the size cap refused")

    monkeypatch.setattr(backup_module, "_hash_stream", forbidden_hash)
    with pytest.raises(BackupError, match="more than the 1024"):
        create_backup(shelf, tmp_path / "shelf.zip")


def test_skipped_report_is_bounded_and_counted(
        tmp_path, monkeypatch, capsys):
    shelf = make_shelf(tmp_path)
    for index in range(20):
        (shelf / f"junk{index}.txt").write_text("x")
    monkeypatch.setattr(backup_module, "MAX_SKIPPED_REPORTED", 5)
    report = create_backup(shelf, tmp_path / "shelf.zip")
    assert len(report.skipped) == 5
    # 20 junk files + the excluded key file, 5 named.
    assert report.skipped_omitted == 16
    assert main(["--data", str(shelf), "backup",
                 str(tmp_path / "cli.zip")]) == 0
    assert "16 more skipped" in capsys.readouterr().out


def test_entry_cap_refuses_during_inventory(tmp_path, monkeypatch):
    shelf = make_shelf(tmp_path)
    for index in range(10):
        (shelf / "chunks" / f"{index:064x}").write_bytes(b"x")
    monkeypatch.setattr(backup_module, "MAX_BACKUP_ENTRIES", 3)
    with pytest.raises(BackupError, match="more than the 3"):
        create_backup(shelf, tmp_path / "shelf.zip")


def plant_during_extraction(monkeypatch, plant):
    original = zipfile.ZipFile.open
    planted = []

    def wrapper(self, name, mode="r", pwd=None, *, force_zip64=False):
        if mode == "r" and not planted:
            planted.append(True)
            plant()
        return original(self, name, mode, pwd,
                        force_zip64=force_zip64)

    monkeypatch.setattr(zipfile.ZipFile, "open", wrapper)


def test_target_appearing_mid_restore_is_not_replaced(
        tmp_path, monkeypatch):
    shelf = make_shelf(tmp_path)
    archive = tmp_path / "shelf.zip"
    create_backup(shelf, archive)
    target = tmp_path / "restored"
    plant_during_extraction(monkeypatch, target.mkdir)
    with pytest.raises(BackupError, match="appeared while"):
        restore_backup(archive, target)
    # The directory that appeared is left exactly as it was, and
    # no staging directory is left behind.
    assert target.is_dir()
    assert list(target.iterdir()) == []
    assert not list(tmp_path.glob("restored.restore-*"))


def test_empty_target_filled_mid_restore_is_not_replaced(
        tmp_path, monkeypatch):
    shelf = make_shelf(tmp_path)
    archive = tmp_path / "shelf.zip"
    create_backup(shelf, archive)
    target = tmp_path / "restored"
    target.mkdir()
    plant_during_extraction(
        monkeypatch,
        lambda: (target / "someone-elses.txt").write_text("mine"))
    with pytest.raises(BackupError, match="changed while"):
        restore_backup(archive, target)
    assert (target / "someone-elses.txt").read_text() == "mine"
    assert not (target / "records.json").exists()
    assert not list(tmp_path.glob("restored.restore-*"))


def test_entry_count_capped_before_central_directory_parse(
        tmp_path, monkeypatch):
    archive = tmp_path / "many.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_STORED) as out:
        for index in range(50):
            out.writestr(f"chunks/{index:064x}", b"")
    monkeypatch.setattr(backup_module, "MAX_BACKUP_ENTRIES", 5)
    with pytest.raises(BackupError, match="before parsing"):
        restore_backup(archive, tmp_path / "restored")
    assert not (tmp_path / "restored").exists()


def test_declared_entry_count_reads_classic_and_zip64(tmp_path):
    archive = tmp_path / "shelf.zip"
    create_backup(make_shelf(tmp_path), archive)
    raw = archive.read_bytes()
    with open(archive, "rb") as handle:
        assert backup_module._declared_entry_count(handle) == 4
    # Rebuild the tail as zip64: sentinel classic fields, a zip64
    # record and locator in front of them.
    eocd_at = raw.rfind(b"PK\x05\x06")
    (_sig, _d, _cd, _here, total, cd_size, cd_offset,
     _comment) = struct.unpack_from("<IHHHHIIH", raw, eocd_at)
    zip64 = struct.pack(
        "<4sQHHIIQQQQ", b"PK\x06\x06", 44, 45, 45, 0, 0,
        total, total, cd_size, cd_offset)
    locator = struct.pack(
        "<4sIQI", b"PK\x06\x07", 0, eocd_at, 1)
    classic = struct.pack(
        "<4sHHHHIIH", b"PK\x05\x06", 0, 0, 0xFFFF, 0xFFFF,
        0xFFFFFFFF, 0xFFFFFFFF, 0)
    rebuilt = raw[:eocd_at] + zip64 + locator + classic
    assert backup_module._declared_entry_count(
        io.BytesIO(rebuilt)) == total
    # The rebuilt archive still restores through zipfile.
    rebuilt_path = tmp_path / "rebuilt.zip"
    rebuilt_path.write_bytes(rebuilt)
    restore_backup(rebuilt_path, tmp_path / "restored")
    assert (tmp_path / "restored" / "records.json").exists()
    # Not a zip at all: no opinion, zipfile judges.
    assert backup_module._declared_entry_count(
        io.BytesIO(b"not a zip")) is None


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs FIFO")
def test_fifo_archive_refused_and_symlinked_archive_restores(
        tmp_path):
    shelf = make_shelf(tmp_path)
    archive = tmp_path / "shelf.zip"
    create_backup(shelf, archive)
    fifo = tmp_path / "archive.fifo"
    os.mkfifo(fifo)
    with pytest.raises(BackupError, match="not a regular file"):
        restore_backup(fifo, tmp_path / "restored-fifo")
    link = tmp_path / "link.zip"
    link.symlink_to(archive)
    restore_backup(link, tmp_path / "restored-link")
    assert (tmp_path / "restored-link" / "records.json").exists()


def test_long_destination_name_backs_up(tmp_path):
    shelf = make_shelf(tmp_path)
    dest = tmp_path / ("x" * 250 + ".zip")
    report = create_backup(shelf, dest)
    assert report.files > 0
    assert dest.exists()
