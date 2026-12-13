"""Release verify/build hardening: the caps bind verify's own work.

Reproduced before the fix: 300,000 directory members produced 300,001
problems (the member cap counted only accepted members and the problem
list had no cap), a 2 GiB member of zeros was decompressed in full
while being skipped for exceeding the size cap, duplicate members at
the size cap were decompressed without counting toward the total, and
``/dev/zero`` as the archive or the checksum file hung verify forever
(its stat size is 0, so it passed the size cap, then the read never
ended). A legit archive at the member cap also failed verify, because
the manifest itself pushed the accepted count past the cap.
"""

from __future__ import annotations

import gzip
import io
import os
import tarfile
from pathlib import Path

import pytest

from cypherlibrary import release
from cypherlibrary.release import ReleaseError, build_release, verify_release


def _archive(tmp_path: Path, members) -> Path:
    """members: list of (name, type, data-or-size) triples."""
    path = tmp_path / "cypherlibrary-9.9.9.tar.gz"
    with gzip.GzipFile(filename="", mode="wb", fileobj=open(path, "wb"),
                       mtime=0, compresslevel=9) as gz:
        with tarfile.open(fileobj=gz, mode="w") as tar:
            for name, kind, payload in members:
                info = tarfile.TarInfo(name=name)
                info.type = kind
                if isinstance(payload, int):
                    info.size = payload
                    tar.addfile(info, _Zeros(payload))
                else:
                    info.size = len(payload)
                    tar.addfile(info, io.BytesIO(payload))
    return path


class _Zeros(io.RawIOBase):
    def __init__(self, n: int) -> None:
        self.n = n

    def readable(self) -> bool:
        return True

    def readinto(self, buffer) -> int:
        count = min(len(buffer), self.n)
        buffer[:count] = b"\0" * count
        self.n -= count
        return count


def test_refused_members_count_toward_the_member_cap(tmp_path):
    members = [
        (f"cypherlibrary-9.9.9/d{i}", tarfile.DIRTYPE, b"") for i in range(5000)
    ]
    result = verify_release(_archive(tmp_path, members))
    assert not result.ok
    assert any("too many members" in p for p in result.problems)
    assert len(result.problems) <= release.MAX_PROBLEMS + 5


def test_oversized_member_is_not_decompressed_without_bound(tmp_path, monkeypatch):
    monkeypatch.setattr(release, "MAX_DECOMPRESSED_BYTES", 1024 * 1024)
    members = [
        ("cypherlibrary-9.9.9/big.py", tarfile.REGTYPE, 64 * 1024 * 1024),
        ("cypherlibrary-9.9.9/SHA256SUMS", tarfile.REGTYPE, b""),
    ]
    result = verify_release(_archive(tmp_path, members))
    assert not result.ok
    assert any("member exceeds size cap" in p for p in result.problems)
    assert any("decompresses beyond" in p for p in result.problems)


def test_duplicate_members_are_not_decompressed_without_bound(tmp_path, monkeypatch):
    monkeypatch.setattr(release, "MAX_DECOMPRESSED_BYTES", 1024 * 1024)
    members = [
        ("cypherlibrary-9.9.9/same.py", tarfile.REGTYPE, 512 * 1024)
    ] * 10
    result = verify_release(_archive(tmp_path, members))
    assert not result.ok
    assert any("duplicate member" in p for p in result.problems)
    assert any("decompresses beyond" in p for p in result.problems)


def test_non_regular_archive_and_checksum_are_refused(tmp_path):
    fifo = tmp_path / "fifo.tar.gz"
    os.mkfifo(fifo)
    result = verify_release(fifo)
    assert not result.ok
    assert any("not a regular file" in p for p in result.problems)

    archive = _archive(
        tmp_path, [("cypherlibrary-9.9.9/SHA256SUMS", tarfile.REGTYPE, b"")]
    )
    checksum_fifo = tmp_path / "fifo.sha256"
    os.mkfifo(checksum_fifo)
    result = verify_release(archive, checksum_fifo)
    assert not result.ok
    assert any("checksum file" in p for p in result.problems)

    huge_checksum = tmp_path / "huge.sha256"
    huge_checksum.write_bytes(b"x" * (release.MAX_CHECKSUM_BYTES + 1))
    result = verify_release(archive, huge_checksum)
    assert not result.ok
    assert any("checksum file" in p for p in result.problems)


def test_problem_list_is_capped(tmp_path):
    manifest = b"x\n" * 50_000
    members = [("cypherlibrary-9.9.9/SHA256SUMS", tarfile.REGTYPE, manifest)]
    result = verify_release(_archive(tmp_path, members))
    assert not result.ok
    assert len(result.problems) <= release.MAX_PROBLEMS + 5
    assert any("further problems omitted" in p for p in result.problems)


def test_version_with_terminal_controls_is_not_reported(tmp_path):
    members = [
        ("cypherlibrary-\x1b[2J9.9/SHA256SUMS", tarfile.REGTYPE, b""),
    ]
    result = verify_release(_archive(tmp_path, members))
    assert not result.ok
    assert result.version == ""
    assert any("unexpected release prefix" in p for p in result.problems)
    assert all("\x1b" not in p for p in result.problems)


def _tree(root: Path, files: int) -> Path:
    (root / "cypherlibrary").mkdir(parents=True)
    (root / "pyproject.toml").write_text(
        '[project]\nname = "cypherlibrary"\nversion = "9.9.9"\n',
        encoding="utf-8",
    )
    for i in range(files):
        (root / "cypherlibrary" / f"m{i}.py").write_text("x = 1\n", encoding="utf-8")
    return root


def test_archive_at_the_member_cap_still_verifies(tmp_path, monkeypatch):
    # pyproject.toml + 4 modules = 5 entries = the cap; the manifest is
    # the 6th member and must not trip the cap by itself.
    monkeypatch.setattr(release, "MAX_MEMBERS", 5)
    report = build_release(_tree(tmp_path / "src", 4), tmp_path / "out")
    result = verify_release(report.archive, report.checksum_file)
    assert result.ok, result.problems


def test_build_refuses_what_verify_would_reject(tmp_path, monkeypatch):
    source = _tree(tmp_path / "src", 4)
    monkeypatch.setattr(release, "MAX_TOTAL_BYTES", 10)
    with pytest.raises(ReleaseError):
        build_release(source, tmp_path / "out1")
    monkeypatch.setattr(release, "MAX_TOTAL_BYTES", 128 * 1024 * 1024)
    monkeypatch.setattr(release, "MAX_ARCHIVE_BYTES", 10)
    with pytest.raises(ReleaseError):
        build_release(source, tmp_path / "out2")
    monkeypatch.setattr(release, "MAX_ARCHIVE_BYTES", 64 * 1024 * 1024)
    monkeypatch.setattr(release, "MAX_MEMBERS", 3)
    with pytest.raises(ReleaseError):
        build_release(source, tmp_path / "out3")
