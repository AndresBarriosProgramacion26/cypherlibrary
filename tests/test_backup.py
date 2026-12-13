"""Full shelf backup/restore (v1.0 bad-days slice, second step).

``doctor`` could report damage and a catalog bundle could carry the
catalog, but "restore a backup" named a thing that did not exist:
no command wrote the work bytes, state, and (optionally) keys into
one archive, and none brought them back. ``backup`` writes that
archive read-only, directly on the data directory; ``restore``
treats the archive as hostile input — allowlisted paths only,
caps before extraction, every file verified against the manifest
in a staging directory — and refuses to merge into or overwrite an
existing shelf.
"""

import hashlib
import json
import os
import zipfile

import pytest

from cypherlibrary import Identity, Node
from cypherlibrary import backup as backup_module
from cypherlibrary.backup import (
    MANIFEST_NAME,
    BackupError,
    create_backup,
    restore_backup,
)
from cypherlibrary.cli import main
from cypherlibrary.policy import PinPolicy

DATA = b"a small original work for the backup tests\n" * 40


def make_shelf(tmp_path, name="shelf"):
    shelf = tmp_path / name
    node = Node("shelf", path=shelf)
    identity = Identity.generate()
    record = node.add_work(DATA, identity, title="Backup Book")
    (shelf / "curator.key").write_text(identity.private_key_hex + "\n")
    (shelf / "node.key").write_text(
        Identity.generate().private_key_hex + "\n")
    (shelf / "policy.json").write_text(
        json.dumps(PinPolicy(languages=["en"]).to_dict()))
    (shelf / "reading.json").write_text(json.dumps(
        {record.work_id: {"status": "reading", "percent": 40}}))
    return shelf, node, record


def snapshot(shelf):
    return {
        str(path.relative_to(shelf)): (
            path.stat().st_size,
            hashlib.sha256(path.read_bytes()).hexdigest(),
        )
        for path in sorted(shelf.rglob("*"))
        if path.is_file() and not path.is_symlink()
    }


def rewrite_archive(source, dest, transform):
    """Copy a zip entry by entry, letting ``transform`` alter the
    (name, bytes) list — how a tampered or hostile archive is made."""
    with zipfile.ZipFile(source) as archive:
        entries = [(info.filename, archive.read(info.filename))
                   for info in archive.infolist()]
    entries = transform(entries)
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in entries:
            if isinstance(name, zipfile.ZipInfo):
                archive.writestr(name, data)
            else:
                archive.writestr(name, data)
    return dest


def edit_manifest(entries, edit):
    out = []
    for name, data in entries:
        if name == MANIFEST_NAME:
            manifest = json.loads(data)
            edit(manifest)
            data = json.dumps(manifest).encode()
        out.append((name, data))
    return out


def test_round_trip_restores_a_working_shelf(tmp_path):
    shelf, _, record = make_shelf(tmp_path)
    archive = tmp_path / "shelf.zip"
    report = create_backup(shelf, archive)
    assert report.files > 0 and report.total_bytes > len(DATA)
    assert report.includes_keys is False
    restored = tmp_path / "restored"
    result = restore_backup(archive, restored)
    assert result.files == report.files
    assert result.total_bytes == report.total_bytes
    assert result.includes_keys is False
    node = Node("restored", path=restored)
    assert node.get_work(record.work_id) == DATA
    assert [r.title for r in node.records.values()] == ["Backup Book"]
    # Operator choices and personal state travel with the shelf.
    assert (restored / "policy.json").read_bytes() == \
        (shelf / "policy.json").read_bytes()
    assert (restored / "reading.json").read_bytes() == \
        (shelf / "reading.json").read_bytes()
    assert node.pin_policy.languages == frozenset({"en"})


def test_keys_excluded_by_default_included_on_request(tmp_path):
    shelf, _, _ = make_shelf(tmp_path)
    plain = tmp_path / "plain.zip"
    create_backup(shelf, plain)
    with zipfile.ZipFile(plain) as archive:
        assert not any(name.endswith(".key")
                       for name in archive.namelist())
    restored = tmp_path / "restored-plain"
    restore_backup(plain, restored)
    assert not (restored / "curator.key").exists()
    assert not (restored / "node.key").exists()

    with_keys = tmp_path / "with-keys.zip"
    report = create_backup(shelf, with_keys, include_keys=True)
    assert report.includes_keys is True
    restored = tmp_path / "restored-keys"
    result = restore_backup(with_keys, restored)
    assert result.includes_keys is True
    assert (restored / "curator.key").read_bytes() == \
        (shelf / "curator.key").read_bytes()
    if os.name == "posix":
        for name in ("curator.key", "node.key"):
            assert (restored / name).stat().st_mode & 0o777 == 0o600


def test_derived_index_and_unknown_files_are_skipped(tmp_path):
    shelf, _, _ = make_shelf(tmp_path)
    (shelf / "fulltext_index.json").write_text("{}")
    (shelf / "notes.txt").write_text("the operator's own file")
    (shelf / "chunks" / "not-a-chunk").write_bytes(b"stray")
    report = create_backup(shelf, tmp_path / "shelf.zip")
    skipped = {item.path: item.reason for item in report.skipped}
    assert "derived" in skipped["fulltext_index.json"]
    assert "not a file this shelf format knows" in skipped["notes.txt"]
    assert "not a chunk name" in skipped["chunks/not-a-chunk"]
    assert "key file, excluded" in skipped["curator.key"]
    with zipfile.ZipFile(tmp_path / "shelf.zip") as archive:
        names = archive.namelist()
    assert "fulltext_index.json" not in names
    assert "notes.txt" not in names
    assert names[0] == MANIFEST_NAME


def test_symlinks_are_never_followed(tmp_path):
    shelf, _, _ = make_shelf(tmp_path)
    outside = tmp_path / "outside.txt"
    outside.write_text("not part of the shelf")
    try:
        (shelf / "linked.json").symlink_to(outside)
        chunk = next((shelf / "chunks").iterdir())
        (shelf / "chunks" / ("a" * 64)).symlink_to(chunk)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks not available here")
    report = create_backup(shelf, tmp_path / "shelf.zip")
    skipped = {item.path: item.reason for item in report.skipped}
    assert "symlink" in skipped["linked.json"]
    assert "symlink" in skipped["chunks/" + "a" * 64]
    with zipfile.ZipFile(tmp_path / "shelf.zip") as archive:
        assert "chunks/" + "a" * 64 not in archive.namelist()


def test_backup_refuses_missing_shelf_and_existing_dest(tmp_path):
    with pytest.raises(BackupError, match="no shelf directory"):
        create_backup(tmp_path / "nope", tmp_path / "a.zip")
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(BackupError, match="does not look like a shelf"):
        create_backup(empty, tmp_path / "a.zip")
    shelf, _, _ = make_shelf(tmp_path)
    dest = tmp_path / "shelf.zip"
    create_backup(shelf, dest)
    before = dest.read_bytes()
    with pytest.raises(BackupError, match="already exists"):
        create_backup(shelf, dest)
    assert dest.read_bytes() == before  # never overwritten
    with pytest.raises(BackupError, match="inside the shelf"):
        create_backup(shelf, shelf / "inside.zip")


def test_backup_mutates_nothing_on_the_shelf(tmp_path):
    shelf, _, _ = make_shelf(tmp_path)
    before = snapshot(shelf)
    create_backup(shelf, tmp_path / "shelf.zip", include_keys=True)
    assert snapshot(shelf) == before


def test_restore_refuses_a_nonempty_target_and_leaves_it(tmp_path):
    shelf, _, _ = make_shelf(tmp_path)
    archive = tmp_path / "shelf.zip"
    create_backup(shelf, archive)
    before = snapshot(shelf)
    with pytest.raises(BackupError, match="not empty"):
        restore_backup(archive, shelf)
    assert snapshot(shelf) == before
    # An existing empty directory is a fine target.
    target = tmp_path / "empty-target"
    target.mkdir()
    restore_backup(archive, target)
    assert (target / "records.json").exists()


def test_tampered_bytes_abort_and_leave_no_target(tmp_path):
    shelf, _, _ = make_shelf(tmp_path)
    archive = tmp_path / "shelf.zip"
    create_backup(shelf, archive)

    def tamper(entries):
        out = []
        for name, data in entries:
            if name.startswith("chunks/"):
                data = bytes([data[0] ^ 0xFF]) + data[1:]
            out.append((name, data))
        return out

    hostile = rewrite_archive(archive, tmp_path / "hostile.zip", tamper)
    target = tmp_path / "restored"
    with pytest.raises(BackupError, match="does not match"):
        restore_backup(hostile, target)
    assert not target.exists()
    assert not list(tmp_path.glob("restored.restore-*"))


def test_extra_entry_not_in_manifest_is_refused(tmp_path):
    shelf, _, _ = make_shelf(tmp_path)
    archive = tmp_path / "shelf.zip"
    create_backup(shelf, archive)
    hostile = rewrite_archive(
        archive, tmp_path / "hostile.zip",
        lambda entries: entries + [("records.json.bak", b"{}")])
    with pytest.raises(BackupError, match="disagree"):
        restore_backup(hostile, tmp_path / "restored")
    assert not (tmp_path / "restored").exists()


def test_path_traversal_entries_are_refused(tmp_path):
    shelf, _, _ = make_shelf(tmp_path)
    archive = tmp_path / "shelf.zip"
    create_backup(shelf, archive)
    for evil in ("../evil.txt", "/tmp/evil.txt", "..\\evil.txt"):
        hostile = rewrite_archive(
            archive, tmp_path / "hostile.zip",
            lambda entries, evil=evil: entries + [(evil, b"evil")])
        with pytest.raises(BackupError):
            restore_backup(hostile, tmp_path / "restored")
        assert not (tmp_path / "restored").exists()
        assert not (tmp_path / "evil.txt").exists()
    # Also when the manifest itself lists the escaping path.
    def list_evil(manifest):
        manifest["files"].append({
            "path": "../evil.txt", "size": 4,
            "sha256": hashlib.sha256(b"evil").hexdigest(),
        })

    hostile = rewrite_archive(
        archive, tmp_path / "hostile.zip",
        lambda entries: edit_manifest(entries, list_evil)
        + [("../evil.txt", b"evil")])
    with pytest.raises(BackupError, match="escape"):
        restore_backup(hostile, tmp_path / "restored")


def test_symlink_entry_is_refused(tmp_path):
    shelf, _, _ = make_shelf(tmp_path)
    archive = tmp_path / "shelf.zip"
    create_backup(shelf, archive)
    link = zipfile.ZipInfo("chunks/" + "b" * 64)
    link.create_system = 3
    link.external_attr = 0o120777 << 16
    hostile = rewrite_archive(
        archive, tmp_path / "hostile.zip",
        lambda entries: entries + [(link, b"/etc/passwd")])
    with pytest.raises(BackupError, match="symlink"):
        restore_backup(hostile, tmp_path / "restored")
    assert not (tmp_path / "restored").exists()


def test_key_entry_hidden_from_manifest_flag_is_refused(tmp_path):
    shelf, _, _ = make_shelf(tmp_path)
    archive = tmp_path / "shelf.zip"
    create_backup(shelf, archive)  # includes_keys: false
    key_bytes = (shelf / "curator.key").read_bytes()

    def smuggle(manifest):
        manifest["files"].append({
            "path": "curator.key", "size": len(key_bytes),
            "sha256": hashlib.sha256(key_bytes).hexdigest(),
        })

    hostile = rewrite_archive(
        archive, tmp_path / "hostile.zip",
        lambda entries: edit_manifest(entries, smuggle)
        + [("curator.key", key_bytes)])
    with pytest.raises(BackupError, match="hides a key"):
        restore_backup(hostile, tmp_path / "restored")
    assert not (tmp_path / "restored").exists()


def test_duplicate_manifest_entries_are_refused(tmp_path):
    shelf, _, _ = make_shelf(tmp_path)
    archive = tmp_path / "shelf.zip"
    create_backup(shelf, archive)

    def duplicate(manifest):
        manifest["files"].append(dict(manifest["files"][0]))

    hostile = rewrite_archive(
        archive, tmp_path / "hostile.zip",
        lambda entries: edit_manifest(entries, duplicate))
    with pytest.raises(BackupError, match="twice"):
        restore_backup(hostile, tmp_path / "restored")


def test_declared_size_cap_is_checked_before_extraction(
        tmp_path, monkeypatch):
    shelf, _, _ = make_shelf(tmp_path)
    archive = tmp_path / "shelf.zip"
    create_backup(shelf, archive)
    monkeypatch.setattr(backup_module, "MAX_BACKUP_TOTAL_BYTES", 10)
    with pytest.raises(BackupError, match="more than"):
        restore_backup(archive, tmp_path / "restored")
    assert not (tmp_path / "restored").exists()
    monkeypatch.setattr(backup_module, "MAX_BACKUP_ENTRIES", 2)
    monkeypatch.setattr(
        backup_module, "MAX_BACKUP_TOTAL_BYTES", 256 * 1024**3)
    with pytest.raises(BackupError, match="entries"):
        restore_backup(archive, tmp_path / "restored")


def test_corrupt_archive_is_a_plain_error(tmp_path):
    bogus = tmp_path / "bogus.zip"
    bogus.write_bytes(b"this is not a zip archive at all")
    with pytest.raises(BackupError, match="not a readable zip"):
        restore_backup(bogus, tmp_path / "restored")
    no_manifest = tmp_path / "no-manifest.zip"
    with zipfile.ZipFile(no_manifest, "w") as archive:
        archive.writestr("records.json", "[]")
    with pytest.raises(BackupError, match="no .* manifest"):
        restore_backup(no_manifest, tmp_path / "restored")
    assert not (tmp_path / "restored").exists()


def test_cli_backup_restore_and_doctor(tmp_path, capsys):
    shelf, _, record = make_shelf(tmp_path)
    archive = tmp_path / "shelf.zip"
    assert main(["--data", str(shelf), "backup", str(archive),
                 "--include-keys"]) == 0
    out = capsys.readouterr().out
    assert "Backup written" in out
    assert "WARNING" in out and "not encrypted" in out
    # A second backup to the same file is refused, exit 1.
    assert main(["--data", str(shelf), "backup", str(archive)]) == 1

    restored = tmp_path / "restored"
    assert main(["--data", str(restored), "restore",
                 str(archive)]) == 0
    out = capsys.readouterr().out
    assert "Restored" in out
    assert "OK" in out  # the post-restore doctor audit
    assert main(["--data", str(restored), "doctor"]) == 0
    node = Node("restored", path=restored)
    assert node.get_work(record.work_id) == DATA
    # Restoring over the now-occupied shelf is refused.
    assert main(["--data", str(restored), "restore",
                 str(archive)]) == 1
    assert "not empty" in capsys.readouterr().err


def test_cli_restore_of_damaged_backup_reports_problems(
        tmp_path, capsys):
    shelf, _, _ = make_shelf(tmp_path)
    chunk = next((shelf / "chunks").iterdir())
    data = bytearray(chunk.read_bytes())
    data[0] ^= 0xFF
    chunk.write_bytes(bytes(data))  # damage faithfully backed up
    archive = tmp_path / "shelf.zip"
    assert main(["--data", str(shelf), "backup", str(archive)]) == 0
    capsys.readouterr()
    restored = tmp_path / "restored"
    # Files verify against the manifest, so they restore; doctor
    # then finds the damage and the exit code says so.
    assert main(["--data", str(restored), "restore",
                 str(archive)]) == 1
    captured = capsys.readouterr()
    assert "PROBLEM" in captured.out
    assert "stay as they are" in captured.err
    assert (restored / "records.json").exists()
