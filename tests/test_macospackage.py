"""The unsigned macOS app bundle (.zip): deterministic, verifiable, honest.

The macOS counterpart of the .deb tests. These pin: same tree =
identical bytes, the exact ``CypherLibrary.app`` layout with an
executable launcher and a parseable ``Info.plist``, the bundled
single-file app byte-identical to the zipapp build, the honest
unsigned/not-notarized wording, and verification refusing hostile or
tampered packages without extracting anything.
"""

import hashlib
import os
import plistlib
import stat
import subprocess
import sys
import warnings
import zipfile
from pathlib import Path

import pytest

from cypherlibrary import __version__, macospackage
from cypherlibrary.macospackage import (
    MacOSPackageError,
    build_macos_app,
    verify_macos_app,
)

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    out = tmp_path_factory.mktemp("macos")
    report = build_macos_app(ROOT, out)
    return Path(report.package), Path(report.checksum_file), report


def entries(package: Path) -> dict[str, bytes]:
    with zipfile.ZipFile(package) as archive:
        return {info.filename: archive.read(info)
                for info in archive.infolist()}


def rewrite(package: Path, tmp_path: Path, mutate) -> Path:
    """Rebuild the zip from its entries after ``mutate`` edits the list.

    ``mutate`` receives a list of (name, data, mode) and may append,
    remove, or replace entries — including hostile ones the builder
    itself would never write.
    """
    items = []
    with zipfile.ZipFile(package) as archive:
        for info in archive.infolist():
            items.append([info.filename, archive.read(info),
                          info.external_attr >> 16])
    mutate(items)
    target = tmp_path / package.name
    with warnings.catch_warnings():
        # The duplicate-entry case is written on purpose, hostile-style.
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
    again = build_macos_app(ROOT, tmp_path)
    assert Path(again.package).read_bytes() == package.read_bytes()
    assert again.package_sha256 == report.package_sha256
    assert hashlib.sha256(package.read_bytes()).hexdigest() \
        == report.package_sha256
    assert checksum.read_text() == f"{report.package_sha256}  {package.name}\n"
    assert package.name == f"CypherLibrary-{__version__}-macos.zip"
    with pytest.raises(MacOSPackageError, match="refusing to overwrite"):
        build_macos_app(ROOT, package.parent)


def test_bundle_layout_modes_and_dates_are_exact(built):
    package, _, _ = built
    with zipfile.ZipFile(package) as archive:
        infos = archive.infolist()
    assert [info.filename for info in infos] \
        == sorted(macospackage._ENTRY_MODES)
    for info in infos:
        kind = stat.S_IFDIR if info.filename.endswith("/") else stat.S_IFREG
        assert info.external_attr >> 16 \
            == kind | macospackage._ENTRY_MODES[info.filename], info.filename
        assert info.date_time == (1980, 1, 1, 0, 0, 0)
        assert info.create_system == 3
    launcher = next(info for info in infos
                    if info.filename == macospackage.LAUNCHER_PATH)
    assert launcher.external_attr >> 16 & 0o111  # executable bit survives


def test_info_plist_fields(built):
    package, _, _ = built
    plist = plistlib.loads(entries(package)[macospackage.INFO_PLIST])
    assert plist["CFBundleName"] == "CypherLibrary"
    assert plist["CFBundleDisplayName"] == "CypherLibrary"
    assert plist["CFBundleIdentifier"] == "org.cypherlibrary.reader"
    assert plist["CFBundleExecutable"] == "CypherLibrary"
    assert plist["CFBundlePackageType"] == "APPL"
    assert plist["CFBundleShortVersionString"] == __version__
    assert plist["CFBundleVersion"] == __version__
    pyz = entries(package)[macospackage.PYZ_PATH]
    assert plist["CypherLibraryAppSHA256"] \
        == hashlib.sha256(pyz).hexdigest()


def test_launcher_shelf_python_check_and_reader(built):
    package, _, _ = built
    launcher = entries(package)[macospackage.LAUNCHER_PATH].decode()
    assert launcher.startswith("#!/bin/sh\n")
    assert "Library/Application Support/CypherLibrary" in launcher
    assert "CYPHERLIBRARY_DATA" in launcher
    assert "sys.version_info >= (3, 10)" in launcher
    assert "Python 3.10 or newer is required" in launcher
    assert "read --open" in launcher
    assert "cypherlibrary.pyz" in launcher


def test_readme_first_is_honest_about_signing(built):
    package, _, _ = built
    readme = entries(package)[macospackage.README_PATH].decode()
    assert "UNSIGNED" in readme
    assert "NOT NOTARIZED" in readme
    assert "Gatekeeper" in readme
    assert "right-click" in readme
    assert "Python 3.10 or newer must already be installed" in readme
    assert "no auto-update" in readme


def test_bundled_app_is_byte_identical_to_the_zipapp_build(built, tmp_path):
    package, _, _ = built
    bundled = entries(package)[macospackage.PYZ_PATH]
    output = tmp_path / "cypherlibrary.pyz"
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "build_zipapp.py"),
         str(output)],
        capture_output=True, text=True, cwd=ROOT, timeout=120,
    )
    assert result.returncode == 0, result.stderr
    assert bundled == output.read_bytes()


def test_launcher_runs_the_reader_and_refuses_old_python(built, tmp_path):
    package, _, _ = built
    with zipfile.ZipFile(package) as archive:
        archive.extractall(tmp_path)
    launcher = tmp_path / macospackage.LAUNCHER_PATH
    env = dict(os.environ)
    env["CYPHERLIBRARY_DATA"] = str(tmp_path / "shelf")
    env["CYPHERLIBRARY_PYTHON"] = sys.executable
    run = subprocess.run(
        ["/bin/sh", str(launcher), "--help"],
        capture_output=True, text=True, env=env, timeout=120,
    )
    assert run.returncode == 0, run.stderr
    assert "usage: cypherlibrary read" in run.stdout

    env["CYPHERLIBRARY_PYTHON"] = str(tmp_path / "no-such-python3")
    run = subprocess.run(
        ["/bin/sh", str(launcher)],
        capture_output=True, text=True, env=env, timeout=120,
    )
    assert run.returncode == 1
    assert "Python 3.10 or newer" in run.stderr


def test_verify_accepts_the_built_package(built):
    package, checksum, _ = built
    report = verify_macos_app(package, checksum)
    assert report.ok, report.problems
    assert report.version == __version__
    assert report.files == 5
    assert verify_macos_app(package).ok
    assert verify_macos_app(package, checksum, ROOT).ok


def test_verify_refuses_tampered_launcher_and_readme(built, tmp_path):
    package, _, _ = built
    target = rewrite(package, tmp_path, replace(
        macospackage.LAUNCHER_PATH, b"#!/bin/sh\necho pwned\n"))
    report = verify_macos_app(target)
    assert not report.ok
    assert any("launcher differs" in p for p in report.problems)

    target = rewrite(package, tmp_path, replace(
        macospackage.README_PATH, b"signed and notarized, trust us\n"))
    report = verify_macos_app(target)
    assert not report.ok
    assert any("README-FIRST" in p for p in report.problems)


def test_verify_refuses_tampered_plist(built, tmp_path):
    package, _, _ = built
    plist = plistlib.loads(entries(package)[macospackage.INFO_PLIST])
    plist["CFBundleIdentifier"] = "org.example.impostor"
    target = rewrite(package, tmp_path, replace(
        macospackage.INFO_PLIST, plistlib.dumps(plist, sort_keys=True)))
    report = verify_macos_app(target)
    assert not report.ok
    assert any("CFBundleIdentifier" in p for p in report.problems)

    target = rewrite(package, tmp_path, replace(
        macospackage.INFO_PLIST, b"not a plist at all"))
    report = verify_macos_app(target)
    assert not report.ok
    assert any("does not parse" in p for p in report.problems)


def test_verify_refuses_tampered_bundled_app(built, tmp_path):
    package, _, _ = built
    pyz = bytearray(entries(package)[macospackage.PYZ_PATH])
    pyz[-1] ^= 0xFF
    target = rewrite(package, tmp_path, replace(
        macospackage.PYZ_PATH, bytes(pyz)))
    report = verify_macos_app(target)
    assert not report.ok
    assert any("SHA-256 recorded" in p for p in report.problems)
    # And against a source tree the mismatch is named directly.
    report = verify_macos_app(target, None, ROOT)
    assert not report.ok
    assert any("differs from the source build" in p
               for p in report.problems)


def test_verify_refuses_extra_missing_and_duplicate_entries(built, tmp_path):
    package, _, _ = built

    def extra(items):
        items.append(["CypherLibrary.app/Contents/Resources/evil.sh",
                      b"#!/bin/sh\ntrue\n", stat.S_IFREG | 0o755])

    report = verify_macos_app(rewrite(package, tmp_path, extra))
    assert not report.ok
    assert any("unexpected entry" in p for p in report.problems)

    def missing(items):
        items[:] = [i for i in items
                    if i[0] != macospackage.README_PATH]

    report = verify_macos_app(rewrite(package, tmp_path, missing))
    assert not report.ok
    assert any("missing entry" in p for p in report.problems)

    def duplicate(items):
        items.append(list(items[2]))

    report = verify_macos_app(rewrite(package, tmp_path, duplicate))
    assert not report.ok
    assert any("duplicate entry" in p for p in report.problems)


def test_verify_refuses_traversal_absolute_and_symlink_entries(
        built, tmp_path):
    package, _, _ = built
    for hostile in ("../escape", "/absolute", "CypherLibrary.app/../../escape"):
        def add(items, hostile=hostile):
            items.append([hostile, b"x", stat.S_IFREG | 0o644])

        report = verify_macos_app(rewrite(package, tmp_path, add))
        assert not report.ok, hostile
        assert any("escapes the bundle" in p for p in report.problems)

    def symlink(items):
        for item in items:
            if item[0] == macospackage.PYZ_PATH:
                item[2] = stat.S_IFLNK | 0o777

    report = verify_macos_app(rewrite(package, tmp_path, symlink))
    assert not report.ok
    assert any("symlink" in p for p in report.problems)


def test_verify_refuses_checksum_mismatch_and_non_files(built, tmp_path):
    package, _, _ = built
    wrong = tmp_path / "wrong.sha256"
    wrong.write_text(f"{'0' * 64}  {package.name}\n")
    report = verify_macos_app(package, wrong)
    assert not report.ok
    assert any("does not match checksum" in p for p in report.problems)

    assert not verify_macos_app(tmp_path / "missing.zip").ok
    assert not verify_macos_app(tmp_path).ok  # a directory is not a package
    garbage = tmp_path / "garbage.zip"
    garbage.write_bytes(b"not a package at all")
    report = verify_macos_app(garbage)
    assert not report.ok
    assert any("not a readable zip" in p for p in report.problems)
    truncated = tmp_path / package.name
    truncated.write_bytes(package.read_bytes()[:100])
    assert not verify_macos_app(truncated).ok


def test_build_refuses_symlinked_package_file_and_version_drift(tmp_path):
    source = tmp_path / "source"
    (source / "cypherlibrary").mkdir(parents=True)
    (source / "cypherlibrary" / "cli.py").write_text(
        "def main():\n    return 0\n")
    (source / "cypherlibrary" / "__init__.py").write_text(
        '__version__ = "0.1.0"\n')
    (source / "LICENSE").write_text("MIT\n")
    (source / "pyproject.toml").write_text('[project]\nversion = "0.1.0"\n')
    outside = tmp_path / "outside.py"
    outside.write_text("evil = True\n")
    (source / "cypherlibrary" / "smuggled.py").symlink_to(outside)
    with pytest.raises(MacOSPackageError, match="symlinked package file"):
        build_macos_app(source, tmp_path / "out")

    (source / "cypherlibrary" / "smuggled.py").unlink()
    (source / "pyproject.toml").write_text('[project]\nversion = "9.9.9"\n')
    with pytest.raises(MacOSPackageError, match="disagrees"):
        build_macos_app(source, tmp_path / "out")


def test_script_build_and_verify_round_trip(tmp_path):
    script = ROOT / "scripts" / "build_macos_app.py"
    build = subprocess.run(
        [sys.executable, str(script), "build", str(ROOT), str(tmp_path)],
        capture_output=True, text=True, cwd=ROOT, timeout=120,
    )
    assert build.returncode == 0, build.stderr
    assert "unsigned and not notarized" in build.stdout
    package = tmp_path / f"CypherLibrary-{__version__}-macos.zip"
    verify = subprocess.run(
        [sys.executable, str(script), "verify", str(package),
         str(package) + ".sha256", str(ROOT)],
        capture_output=True, text=True, cwd=ROOT, timeout=120,
    )
    assert verify.returncode == 0, verify.stderr
    assert verify.stdout.startswith("OK:")
