"""The single-file app: ``cypherlibrary.pyz`` on a bare interpreter.

The package's one runtime dependency is a native Ed25519 library, and
native code cannot load from inside a zip archive, so the .pyz stands
or falls on the standard-library-only fallback in
``cypherlibrary/_ed25519.py``. These tests therefore run the built
file with that library actively blocked, not merely absent by luck,
and check the fallback against the native library and the RFC 8032
test vector so keys and signatures are identical either way.
"""

import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from cypherlibrary import _ed25519, __version__

ROOT = Path(__file__).resolve().parent.parent
BUILDER = ROOT / "scripts" / "build_zipapp.py"


def build(output: Path) -> subprocess.CompletedProcess:
    result = subprocess.run(
        [sys.executable, str(BUILDER), str(output)],
        capture_output=True, text=True, cwd=ROOT, timeout=120,
    )
    assert result.returncode == 0, result.stderr
    return result


@pytest.fixture(scope="module")
def pyz(tmp_path_factory) -> Path:
    output = tmp_path_factory.mktemp("zipapp") / "cypherlibrary.pyz"
    build(output)
    return output


def run_pyz(pyz: Path, args: list[str], cwd: Path,
            block_native: bool = False) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    env["PYTHONNOUSERSITE"] = "1"
    if block_native:
        # A nacl package that refuses to import, ahead of any real one:
        # the .pyz must then sign and verify with the fallback alone.
        blocker = cwd / "blocker"
        (blocker / "nacl").mkdir(parents=True, exist_ok=True)
        (blocker / "nacl" / "__init__.py").write_text(
            "raise ImportError('native library blocked for this test')\n"
        )
        env["PYTHONPATH"] = str(blocker)
    return subprocess.run(
        [sys.executable, str(pyz), *args],
        capture_output=True, text=True, cwd=cwd, env=env, timeout=120,
    )


def test_archive_contains_only_the_allowlist(pyz):
    with zipfile.ZipFile(pyz) as archive:
        names = archive.namelist()
        infos = archive.infolist()
    package_files = {
        path.relative_to(ROOT).as_posix()
        for path in (ROOT / "cypherlibrary").rglob("*.py")
        if "__pycache__" not in path.parts
    }
    assert set(names) == package_files | {"__main__.py", "LICENSE"}
    assert names == sorted(names)
    for name in names:
        assert "__pycache__" not in name
        assert not name.endswith((".pyc", ".pyo"))
        assert ".egg-info" not in name
        assert not name.startswith((".git/", "tests/", ".venv/"))
    # Fixed timestamps: a build must not embed when it was built.
    assert {info.date_time for info in infos} == {(1980, 1, 1, 0, 0, 0)}
    assert pyz.read_bytes().startswith(b"#!/usr/bin/env python3\n")


def test_build_is_deterministic(pyz, tmp_path):
    again = tmp_path / "again.pyz"
    build(again)
    assert again.read_bytes() == pyz.read_bytes()


def test_version_and_help(pyz, tmp_path):
    version = run_pyz(pyz, ["--version"], tmp_path, block_native=True)
    assert version.returncode == 0, version.stderr
    assert version.stdout.strip() == f"cypherlibrary {__version__}"
    help_result = run_pyz(pyz, ["--help"], tmp_path, block_native=True)
    assert help_result.returncode == 0, help_result.stderr
    assert "add" in help_result.stdout and "read" in help_result.stdout


def test_add_search_stats_without_the_native_library(pyz, tmp_path):
    book = tmp_path / "book.txt"
    book.write_text("A small original work about shelves that survive.\n")
    shelf = tmp_path / "shelf"
    added = run_pyz(pyz, [
        "--data", str(shelf), "add", str(book),
        "--title", "Shelves That Survive", "--author", "Demo Author",
        "--language", "en", "--license", "Original demo text, free to copy",
    ], tmp_path, block_native=True)
    assert added.returncode == 0, added.stderr
    assert "Added 'Shelves That Survive'" in added.stdout

    found = run_pyz(pyz, ["--data", str(shelf), "search", "shelves survive"],
                    tmp_path, block_native=True)
    assert found.returncode == 0, found.stderr
    assert "Shelves That Survive" in found.stdout
    assert "(held here)" in found.stdout

    stats = run_pyz(pyz, ["--data", str(shelf), "stats"],
                    tmp_path, block_native=True)
    assert stats.returncode == 0, stats.stderr
    assert "works_held: 1" in stats.stdout


def test_fallback_matches_rfc8032_vector():
    seed = bytes.fromhex(
        "9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60"
    )
    public = bytes.fromhex(
        "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a"
    )
    signature = bytes.fromhex(
        "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e06522490155"
        "5fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b"
    )
    assert _ed25519.public_key(seed) == public
    assert _ed25519.sign(seed, b"") == signature
    assert _ed25519.verify(public, b"", signature)
    assert not _ed25519.verify(public, b"tampered", signature)


def test_fallback_and_native_library_agree():
    signing = pytest.importorskip("nacl.signing")
    for seed_byte in (0, 1, 42, 255):
        seed = bytes([seed_byte]) * 32
        message = b"same keys, same signatures, either path"
        native = signing.SigningKey(seed)
        assert _ed25519.public_key(seed) == bytes(native.verify_key)
        assert _ed25519.sign(seed, message) == native.sign(message).signature
        assert _ed25519.verify(
            bytes(native.verify_key), message, native.sign(message).signature
        )
        # And the native library accepts what the fallback signed.
        signing.VerifyKey(_ed25519.public_key(seed)).verify(
            message, _ed25519.sign(seed, message)
        )


def test_fallback_refuses_malleable_signatures():
    seed = b"\x07" * 32
    public = _ed25519.public_key(seed)
    signature = _ed25519.sign(seed, b"message")
    # S pushed past the group order: the classic malleability.
    s = int.from_bytes(signature[32:], "little")
    forged = signature[:32] + (s + _ed25519._L).to_bytes(32, "little")
    assert not _ed25519.verify(public, b"message", forged)
    # Small-order public key (the identity encoding) never verifies.
    identity = (1).to_bytes(32, "little")
    assert not _ed25519.verify(identity, b"message", signature)
    # Non-canonical y (>= q) is refused, not reduced.
    assert not _ed25519.verify(
        _ed25519._Q.to_bytes(32, "little"), b"message", signature
    )
    assert not _ed25519.verify(public, b"message", signature[:63])
    assert not _ed25519.verify(public[:31], b"message", signature)
