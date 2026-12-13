"""Reproducible release archive: build determinism and hostile verify."""

from __future__ import annotations

import hashlib
import io
import os
import tarfile
import time
from pathlib import Path

import pytest

from cypherlibrary.release import ReleaseError, build_release, verify_release


def make_tree(root: Path) -> Path:
    (root / "cypherlibrary").mkdir(parents=True)
    (root / "docs").mkdir()
    (root / "pyproject.toml").write_text(
        '[project]\nname = "cypherlibrary"\nversion = "9.9.9"\n',
        encoding="utf-8",
    )
    (root / "README.md").write_text("# CypherLibrary\n", encoding="utf-8")
    (root / "LICENSE").write_text("MIT\n", encoding="utf-8")
    (root / "cypherlibrary" / "__init__.py").write_text(
        '__version__ = "9.9.9"\n', encoding="utf-8"
    )
    (root / "docs" / "SPEC.md").write_text("# Spec\n", encoding="utf-8")
    # Not on the allowlist: must never enter the archive.
    (root / "shelf.key").write_text("secret\n", encoding="utf-8")
    (root / "cypherlibrary" / "state.json").write_text("{}\n", encoding="utf-8")
    return root


def test_build_is_deterministic_and_allowlisted(tmp_path):
    source = make_tree(tmp_path / "src")
    first = build_release(source, tmp_path / "out1")
    # Touching mtimes must not change the bytes.
    later = time.time() + 3600
    for path in source.rglob("*"):
        if path.is_file():
            os.utime(path, (later, later))
    second = build_release(source, tmp_path / "out2")
    assert Path(first.archive).read_bytes() == Path(second.archive).read_bytes()
    assert first.archive_sha256 == second.archive_sha256
    assert first.version == "9.9.9"
    with tarfile.open(first.archive, "r:gz") as tar:
        names = tar.getnames()
    assert "cypherlibrary-9.9.9/SHA256SUMS" in names
    assert not any("shelf.key" in name for name in names)
    assert not any("state.json" in name for name in names)


def test_verify_accepts_built_archive_and_checksum(tmp_path):
    source = make_tree(tmp_path / "src")
    report = build_release(source, tmp_path / "out")
    result = verify_release(report.archive, report.checksum_file)
    assert result.ok, result.problems
    assert result.version == "9.9.9"
    assert result.files == report.files


def test_build_refuses_overwrite_and_symlinks(tmp_path):
    source = make_tree(tmp_path / "src")
    build_release(source, tmp_path / "out")
    with pytest.raises(ReleaseError):
        build_release(source, tmp_path / "out")
    outside = tmp_path / "outside.py"
    outside.write_text("x = 1\n", encoding="utf-8")
    (source / "cypherlibrary" / "evil.py").symlink_to(outside)
    with pytest.raises(ReleaseError):
        build_release(source, tmp_path / "out2")


def _repack(tmp_path: Path, members: dict[str, bytes]) -> Path:
    archive = tmp_path / "cypherlibrary-9.9.9.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        for name, data in members.items():
            info = tarfile.TarInfo(name=name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return archive


def _built_members(tmp_path: Path) -> dict[str, bytes]:
    source = make_tree(tmp_path / "src")
    report = build_release(source, tmp_path / "out")
    members = {}
    with tarfile.open(report.archive, "r:gz") as tar:
        for info in tar:
            members[info.name] = tar.extractfile(info).read()
    return members


def test_verify_detects_tampered_and_extra_files(tmp_path):
    members = _built_members(tmp_path)
    members["cypherlibrary-9.9.9/README.md"] = b"# tampered\n"
    result = verify_release(_repack(tmp_path, members))
    assert not result.ok
    assert any("hash mismatch" in p for p in result.problems)

    members = _built_members(tmp_path / "again")
    members["cypherlibrary-9.9.9/cypherlibrary/backdoor.py"] = b"x = 1\n"
    result = verify_release(_repack(tmp_path / "again", members))
    assert not result.ok
    assert any("not listed" in p for p in result.problems)


def test_verify_refuses_traversal_and_missing_manifest(tmp_path):
    members = _built_members(tmp_path)
    members["cypherlibrary-9.9.9/../../evil.py"] = b"x = 1\n"
    result = verify_release(_repack(tmp_path, members))
    assert not result.ok
    assert any("unsafe" in p for p in result.problems)

    members = _built_members(tmp_path / "again")
    del members["cypherlibrary-9.9.9/SHA256SUMS"]
    result = verify_release(_repack(tmp_path / "again", members))
    assert not result.ok
    assert any("manifest is missing" in p for p in result.problems)


def test_verify_detects_checksum_mismatch_and_garbage(tmp_path):
    source = make_tree(tmp_path / "src")
    report = build_release(source, tmp_path / "out")
    wrong = tmp_path / "wrong.sha256"
    wrong.write_text(
        f"{hashlib.sha256(b'other').hexdigest()}  "
        f"{Path(report.archive).name}\n",
        encoding="utf-8",
    )
    result = verify_release(report.archive, wrong)
    assert not result.ok
    assert any("checksum" in p for p in result.problems)

    garbage = tmp_path / "cypherlibrary-9.9.9.tar.gz"
    garbage.write_bytes(b"not a tarball at all")
    result = verify_release(garbage)
    assert not result.ok
    assert verify_release(tmp_path / "missing.tar.gz").ok is False
