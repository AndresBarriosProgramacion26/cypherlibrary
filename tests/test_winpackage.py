"""The unsigned Windows package (.zip): deterministic, verifiable, honest.

The Windows counterpart of the .deb/macOS tests. These pin: same
tree = identical bytes, the exact ``CypherLibrary`` folder layout
with a CRLF ``.cmd`` launcher and a manifest recording the app
hash, the bundled single-file app byte-identical to the zipapp
build, the honest unsigned wording, and verification refusing
hostile or tampered packages without extracting anything. The
launcher itself cannot run here (no Windows), so its text is pinned
instead: bundled interpreter first, then the system search whose
version check rejects the Microsoft Store stub, the per-user shelf,
the overrides, and Portuguese-first error messages. In-process
builds use a synthetic embeddable zip with the pinned hash patched
to it, so the suite needs no network; the script test uses the real
cached download when present.
"""

import hashlib
import io
import json
import os
import stat
import subprocess
import sys
import warnings
import zipfile
from pathlib import Path

import pytest

from cypherlibrary import __version__, winpackage
from cypherlibrary.winpackage import (
    WindowsPackageError,
    build_windows_package,
    verify_windows_package,
)

ROOT = Path(__file__).resolve().parent.parent


def synthetic_embed() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name in sorted(winpackage._REQUIRED_EMBED_ENTRIES):
            if name in ("python.exe", "pythonw.exe"):
                data = b"MZ" + b"\0" * 64
            elif name == "LICENSE.txt":
                data = b"PSF LICENSE (synthetic test double)\n"
            elif name == "python312._pth":
                data = b"python312.zip\r\n.\r\n"
            else:
                data = b"synthetic " + name.encode()
            archive.writestr(name, data)
    return buffer.getvalue()


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    embed = synthetic_embed()
    patch = pytest.MonkeyPatch()
    patch.setattr(winpackage, "EMBED_PYTHON_SHA256",
                  hashlib.sha256(embed).hexdigest())
    patch.setattr(winpackage, "fetch_embed_zip",
                  lambda explicit=None: embed)
    out = tmp_path_factory.mktemp("windows")
    report = build_windows_package(ROOT, out)
    yield Path(report.package), Path(report.checksum_file), report
    patch.undo()


def entries(package: Path) -> dict[str, bytes]:
    with zipfile.ZipFile(package) as archive:
        return {info.filename: archive.read(info)
                for info in archive.infolist()}


def rewrite(package: Path, tmp_path: Path, mutate) -> Path:
    items = []
    with zipfile.ZipFile(package) as archive:
        for info in archive.infolist():
            items.append([info.filename, archive.read(info),
                          info.external_attr >> 16])
    mutate(items)
    target = tmp_path / package.name
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        with zipfile.ZipFile(target, "w",
                             compression=zipfile.ZIP_DEFLATED,
                             compresslevel=9) as archive:
            for name, data, mode in items:
                info = zipfile.ZipInfo(name,
                                       date_time=(1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.create_system = 3
                info.external_attr = mode << 16
                archive.writestr(info, data)
    return target


def replace(name, data):
    def mutate(items):
        for item in items:
            if item[0] == name:
                item[1] = data
    return mutate


def test_build_is_deterministic_and_refuses_overwrite(built, tmp_path):
    package, checksum, report = built
    again = build_windows_package(ROOT, tmp_path)
    assert Path(again.package).read_bytes() == package.read_bytes()
    assert again.package_sha256 == report.package_sha256
    assert hashlib.sha256(package.read_bytes()).hexdigest() \
        == report.package_sha256
    assert checksum.read_text() == \
        f"{report.package_sha256}  {package.name}\n"
    assert package.name == f"CypherLibrary-{__version__}-windows.zip"
    with pytest.raises(WindowsPackageError,
                       match="refusing to overwrite"):
        build_windows_package(ROOT, package.parent)


def test_layout_modes_and_dates_are_exact(built):
    package, _, _ = built
    with zipfile.ZipFile(package) as archive:
        infos = archive.infolist()
    names = [info.filename for info in infos]
    assert names == sorted(names)
    assert winpackage.PYTHON_EXE_PATH in names
    assert winpackage.PYTHON_LICENSE_PATH in names
    for name in names:
        assert winpackage._entry_mode(name) is not None, name
    for info in infos:
        kind = stat.S_IFDIR if info.filename.endswith("/") \
            else stat.S_IFREG
        assert info.external_attr >> 16 \
            == kind | winpackage._entry_mode(info.filename), \
            info.filename
        assert info.date_time == (1980, 1, 1, 0, 0, 0)
        assert info.create_system == 3


def test_manifest_records_version_and_app_hash(built):
    package, _, _ = built
    found = entries(package)
    manifest = json.loads(found[winpackage.MANIFEST_PATH])
    assert manifest == {
        "app_sha256": hashlib.sha256(
            found[winpackage.PYZ_PATH]).hexdigest(),
        "format": "cypherlibrary-windows-package/2",
        "name": "CypherLibrary",
        "python": {
            "embed_zip_sha256": winpackage.EMBED_PYTHON_SHA256,
            "source": winpackage.EMBED_PYTHON_URL,
            "version": winpackage.EMBED_PYTHON_VERSION,
        },
        "version": __version__,
    }
    # Bundled interpreter present, PSF license shipped, ._pth puts
    # the app archive on sys.path under isolation.
    assert found[winpackage.PYTHON_EXE_PATH].startswith(b"MZ")
    assert b"PSF" in found[winpackage.PYTHON_LICENSE_PATH]
    assert found[winpackage.PYTHON_PTH_PATH] == \
        winpackage._PTH_CONTENT.encode("utf-8")
    assert b"..\\cypherlibrary.pyz" in \
        found[winpackage.PYTHON_PTH_PATH]


def test_bundled_app_is_the_zipapp_build(built, tmp_path):
    package, _, _ = built
    subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "build_zipapp.py"),
         str(tmp_path / "cypherlibrary.pyz")],
        check=True, capture_output=True)
    assert entries(package)[winpackage.PYZ_PATH] == \
        (tmp_path / "cypherlibrary.pyz").read_bytes()


def test_launcher_is_crlf_and_finds_python_honestly(built):
    package, _, _ = built
    raw = entries(package)[winpackage.LAUNCHER_PATH]
    assert raw == winpackage.LAUNCHER.encode("utf-8")
    assert b"\r\n" in raw
    assert raw.replace(b"\r\n", b"").find(b"\n") == -1  # no bare LF
    text = raw.decode("utf-8")
    # Shelf outside the folder, both overrides honored.
    assert "%LOCALAPPDATA%\\CypherLibrary" in text
    assert "CYPHERLIBRARY_DATA" in text
    assert "CYPHERLIBRARY_PYTHON" in text
    # Bundled interpreter first, then py, then python; each must
    # prove 3.10+ by running, which rejects the Store stub.
    assert text.index("python\\python.exe") < text.index("py -3 -c")
    assert text.index("py -3 -c") < text.index("\r\npython -c")
    assert text.count("sys.version_info >= (3, 10)") == 4
    assert "Microsoft Store" in text
    # Portuguese first in every failure message.
    assert text.index("O LIV nao conseguiu iniciar") \
        < text.index("CypherLibrary could not start")
    # Diagnostic console path runs the same windowless launcher
    # logic; arguments pass through, exit code kept.
    assert 'set "APP=%~dp0liv_launcher.pyw"' in text
    assert '"%APP%" %*' in text
    assert "read --open" not in text
    assert "exit /b %ERRORLEVEL%" in text
    assert "nao precisa instalar nada" in text


def test_readme_first_is_honest_about_unsigned(built):
    package, _, _ = built
    text = entries(package)[winpackage.README_PATH].decode("utf-8")
    assert "UNSIGNED" in text
    assert "SmartScreen" in text
    assert "Não precisa instalar Python" in text
    assert "No Python or other program needs installing" in text
    assert "python/LICENSE.txt" in text
    assert "atualização automática" in text


def test_verify_accepts_the_built_package(built):
    package, checksum, _ = built
    report = verify_windows_package(package, checksum, ROOT)
    assert report.ok, report.problems
    assert report.version == __version__
    assert report.files == 6 + len(winpackage._REQUIRED_EMBED_ENTRIES)


def test_verify_refuses_a_wrong_checksum(built, tmp_path):
    package, _, _ = built
    bad = tmp_path / f"{package.name}.sha256"
    bad.write_text(f"{'0' * 64}  {package.name}\n")
    report = verify_windows_package(package, bad)
    assert not report.ok
    assert any("does not match checksum" in p for p in report.problems)


def test_verify_refuses_a_tampered_launcher(built, tmp_path):
    package, _, _ = built
    target = rewrite(package, tmp_path, replace(
        winpackage.LAUNCHER_PATH, b"@echo off\r\nevil\r\n"))
    report = verify_windows_package(target)
    assert not report.ok
    assert any("launcher differs" in p for p in report.problems)


def test_verify_refuses_a_swapped_app(built, tmp_path):
    package, _, _ = built
    target = rewrite(package, tmp_path, replace(
        winpackage.PYZ_PATH, b"#!/usr/bin/env python3\nnot a zip"))
    report = verify_windows_package(target)
    assert not report.ok
    assert any("does not match the SHA-256 recorded" in p
               for p in report.problems)


def test_verify_refuses_extra_and_traversing_entries(built, tmp_path):
    package, _, _ = built

    def add_extra(items):
        items.append(["CypherLibrary/evil.exe", b"x",
                      stat.S_IFREG | 0o644])
        items.sort(key=lambda item: item[0])

    report = verify_windows_package(
        rewrite(package, tmp_path, add_extra))
    assert not report.ok
    assert any("unexpected entry" in p for p in report.problems)

    def add_traversal(items):
        items.append(["../evil.cmd", b"x", stat.S_IFREG | 0o644])
        items.sort(key=lambda item: item[0])

    other = tmp_path / "other"
    other.mkdir()
    report = verify_windows_package(
        rewrite(package, other, add_traversal))
    assert not report.ok
    assert any("escapes the package" in p for p in report.problems)


def test_verify_refuses_a_lying_manifest(built, tmp_path):
    package, _, _ = built
    manifest = json.loads(entries(package)[winpackage.MANIFEST_PATH])
    manifest["version"] = "9.9.9"
    target = rewrite(package, tmp_path, replace(
        winpackage.MANIFEST_PATH,
        (json.dumps(manifest, indent=2, sort_keys=True) + "\n")
        .encode("utf-8")))
    report = verify_windows_package(target, None, ROOT)
    assert not report.ok
    assert any("is not the source package version" in p
               for p in report.problems)


def test_verify_refuses_garbage_and_missing(built, tmp_path):
    package, _, _ = built
    garbage = tmp_path / package.name
    garbage.write_bytes(b"not a zip at all")
    assert not verify_windows_package(garbage).ok
    assert not verify_windows_package(tmp_path / "absent.zip").ok


def test_script_builds_and_verifies(tmp_path):
    cache = Path(os.environ.get(
        winpackage.EMBED_CACHE_ENV,
        Path.home() / ".cache" / "cypherlibrary"))
    if not (os.environ.get(winpackage.EMBED_ZIP_ENV)
            or (cache / winpackage.EMBED_PYTHON_FILENAME).is_file()):
        pytest.skip("pinned Python embeddable zip not cached; "
                    "the script build would download it")
    script = ROOT / "scripts" / "build_windows_package.py"
    built_run = subprocess.run(
        [sys.executable, str(script), "build", str(ROOT), str(tmp_path)],
        capture_output=True, text=True)
    assert built_run.returncode == 0, built_run.stderr
    assert "unsigned" in built_run.stdout
    assert "no Python install needed" in built_run.stdout
    package = tmp_path / f"CypherLibrary-{__version__}-windows.zip"
    verify_run = subprocess.run(
        [sys.executable, str(script), "verify", str(package),
         str(package) + ".sha256", str(ROOT)],
        capture_output=True, text=True)
    assert verify_run.returncode == 0, verify_run.stderr
    assert verify_run.stdout.startswith("OK:")


def test_embed_hash_mismatch_refuses_loudly(tmp_path):
    bogus = tmp_path / winpackage.EMBED_PYTHON_FILENAME
    bogus.write_bytes(b"not the pinned interpreter")
    # _check_embed_bytes is the gate every source passes through;
    # the module fixture patches fetch itself, so test the gate.
    with pytest.raises(WindowsPackageError, match="refusing to bundle"):
        winpackage._check_embed_bytes(bogus.read_bytes())


def test_verify_refuses_tampered_bundled_python(built, tmp_path):
    package, _, _ = built
    target = rewrite(package, tmp_path, replace(
        winpackage.PYTHON_PTH_PATH, b"evil\r\n"))
    report = verify_windows_package(target)
    assert not report.ok
    assert any("python312._pth differs" in p for p in report.problems)
