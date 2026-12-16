"""Deterministic, unsigned native package for Windows.

The Windows counterpart of the Debian-style package in
``debpackage.py`` and the macOS bundle in ``macospackage.py``: a
``CypherLibrary`` folder delivered as a ``.zip``, constructed in
pure standard-library Python — sorted entries, zip-epoch timestamps,
fixed compression and modes — so the same tree always builds
byte-identical output and anyone can rebuild and compare SHA-256,
exactly as with the other packages.

The folder holds that same single-file app (byte-identical to
``scripts/build_zipapp.py``), a ``CypherLibrary.cmd`` launcher to
double-click, a ``manifest.json`` recording the version and the
app's SHA-256, the license, and a ``README-FIRST.txt``. The
launcher finds a Python 3.10+ interpreter (the ``py`` launcher
first, then ``python``), then opens the reader on a per-user shelf
under ``%LOCALAPPDATA%\\CypherLibrary`` (the ``CYPHERLIBRARY_DATA``
environment variable overrides the shelf location, mirroring the
other launchers).

Honest limits: the package is **unsigned** — Windows SmartScreen
may warn about an unrecognized app on first launch, and signing
(and the certificate it needs) is optional post-v1.0 polish, not
a gate. Python 3.10+ is required, not bundled; the launcher says
so plainly when no suitable interpreter is found, and the
interpreter check is also what keeps the Microsoft Store stub
named ``python`` (which installs nothing and runs no code) from
being mistaken for a real interpreter. There is no auto-update: a
new version is a new download, and the shelf survives replacing
the folder because it lives outside it. Verification below proves
structure and integrity against the package's own recorded app
hash and an optional checksum file; it does not prove who built
the package, and it installs or extracts nothing.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import stat
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from .debpackage import DebError, _build_pyz_bytes
from .macospackage import MacOSPackageError, _check_pyz
from .macospackage import _read_package_version as _macos_version
from .release import _read_regular_capped

MAX_PACKAGE_BYTES = 64 * 1024 * 1024
MAX_MEMBER_BYTES = 16 * 1024 * 1024
MAX_TOTAL_BYTES = 64 * 1024 * 1024
MAX_MEMBERS = 64
MAX_CHECKSUM_BYTES = 4096
MAX_PROBLEMS = 100

MANIFEST_FORMAT = "cypherlibrary-windows-package/1"
_FOLDER = "CypherLibrary"
LAUNCHER_PATH = f"{_FOLDER}/CypherLibrary.cmd"
MANIFEST_PATH = f"{_FOLDER}/manifest.json"
PYZ_PATH = f"{_FOLDER}/cypherlibrary.pyz"
README_PATH = f"{_FOLDER}/README-FIRST.txt"
LICENSE_PATH = f"{_FOLDER}/LICENSE"

_ZIP_DATE = (1980, 1, 1, 0, 0, 0)
_VERSION_RE = re.compile(r"^[0-9][A-Za-z0-9.+~-]*$")
_CHECKSUM_RE = re.compile(r"^([0-9a-f]{64})  ([A-Za-z0-9_.+-]+)$")

# Batch files need CRLF line endings for labels to parse reliably on
# every Windows version, so the launcher template is stored with
# "\\r\\n" joins and verified byte for byte in that form.
_LAUNCHER_LINES = [
    "@echo off",
    "setlocal EnableExtensions DisableDelayedExpansion",
    "rem CypherLibrary (LIV) launcher: open the local reader on a",
    "rem per-user shelf, creating it on first use. This package is",
    "rem unsigned and does not bundle an interpreter: Python 3.10",
    "rem or newer must already be installed. Extra arguments pass",
    "rem through after the reader options. Set CYPHERLIBRARY_DATA",
    "rem to keep the shelf somewhere other than",
    "rem %LOCALAPPDATA%\\CypherLibrary, and CYPHERLIBRARY_PYTHON to",
    "rem name the interpreter to use. Keep this window open while",
    "rem reading; closing it stops the local reader.",
    "",
    'set "APP=%~dp0cypherlibrary.pyz"',
    'if not exist "%APP%" goto :missing_app',
    "",
    'set "SHELF="',
    'if defined CYPHERLIBRARY_DATA set "SHELF=%CYPHERLIBRARY_DATA%"',
    'if not defined SHELF if defined LOCALAPPDATA '
    'set "SHELF=%LOCALAPPDATA%\\CypherLibrary"',
    "if not defined SHELF goto :no_home",
    "",
    "rem The first interpreter that is Python 3.10 or newer wins.",
    "rem Running the version check (instead of only looking the",
    "rem name up) is what rejects the Microsoft Store stub named",
    "rem python, which runs no code.",
    'set "PY="',
    "if defined CYPHERLIBRARY_PYTHON goto :explicit_python",
    'py -3 -c "import sys; '
    'sys.exit(0 if sys.version_info >= (3, 10) else 1)" '
    ">nul 2>&1 && set \"PY=py -3\"",
    "if defined PY goto :run",
    'python -c "import sys; '
    'sys.exit(0 if sys.version_info >= (3, 10) else 1)" '
    '>nul 2>&1 && set "PY=python"',
    "if defined PY goto :run",
    "goto :no_python",
    "",
    ":explicit_python",
    "rem An explicit choice is honored or reported, never silently",
    "rem replaced by a different interpreter.",
    '"%CYPHERLIBRARY_PYTHON%" -c "import sys; '
    'sys.exit(0 if sys.version_info >= (3, 10) else 1)" '
    ">nul 2>&1",
    "if errorlevel 1 goto :bad_explicit_python",
    "goto :run_explicit",
    "",
    ":run",
    '%PY% "%APP%" --data "%SHELF%" read --open %*',
    "exit /b %ERRORLEVEL%",
    "",
    ":run_explicit",
    '"%CYPHERLIBRARY_PYTHON%" "%APP%" --data "%SHELF%" '
    "read --open %*",
    "exit /b %ERRORLEVEL%",
    "",
    ":missing_app",
    "echo CypherLibrary: the bundled app is missing; "
    "download CypherLibrary again. 1>&2",
    "pause",
    "exit /b 1",
    "",
    ":no_home",
    "echo CypherLibrary: cannot find your local app data folder "
    "to keep the shelf in. 1>&2",
    "pause",
    "exit /b 1",
    "",
    ":no_python",
    "echo CypherLibrary: Python 3.10 or newer is required but "
    "was not found. Install Python 3.10+ and open "
    "CypherLibrary again. 1>&2",
    "pause",
    "exit /b 1",
    "",
    ":bad_explicit_python",
    "echo CypherLibrary: CYPHERLIBRARY_PYTHON does not name a "
    "Python 3.10 or newer interpreter. 1>&2",
    "pause",
    "exit /b 1",
]
LAUNCHER = "\r\n".join(_LAUNCHER_LINES) + "\r\n"

README_FIRST = """\
CypherLibrary (LIV) — read this first
=====================================

What this is
------------
A clickable copy of CypherLibrary, the uncensorable library.
Extract this folder anywhere, then double-click CypherLibrary.cmd:
it starts the local reader on your own shelf and opens it in your
browser. The shelf lives in %LOCALAPPDATA%\\CypherLibrary unless
you set the CYPHERLIBRARY_DATA environment variable, so replacing
this folder with a newer version keeps your shelf. Closing the
browser tab does not stop the local reader; close the launcher
window when you are done reading.

Honest limits
-------------
- This package is UNSIGNED. Windows SmartScreen may warn that it
  prevented an unrecognized app from starting. Only continue for
  a copy you downloaded from a source you trust, and check its
  SHA-256 against the published checksum file first.
- Python 3.10 or newer must already be installed; it is not
  bundled with this package. If no suitable Python is found, the
  launcher says so instead of starting.
- There is no auto-update. A new version is a new download.
- The reader is a local web page, not a native window.

The single-file app inside (cypherlibrary.pyz) is the same
deterministic build anyone can reproduce from the source tree and
compare by SHA-256; manifest.json records that hash.
"""

_ENTRY_MODES = {
    f"{_FOLDER}/": 0o755,
    LAUNCHER_PATH: 0o755,
    LICENSE_PATH: 0o644,
    MANIFEST_PATH: 0o644,
    README_PATH: 0o644,
    PYZ_PATH: 0o644,
}


class WindowsPackageError(ValueError):
    """The Windows package cannot be built as requested."""


@dataclass
class WindowsReport:
    package: str
    checksum_file: str
    version: str
    files: int
    package_sha256: str


@dataclass
class WindowsVerifyReport:
    ok: bool
    version: str = ""
    files: int = 0
    problems: list[str] = field(default_factory=list)


def _read_package_version(source: Path) -> str:
    try:
        return _macos_version(source)
    except MacOSPackageError as exc:
        raise WindowsPackageError(str(exc)) from None


def _manifest(version: str, pyz_sha256: str) -> dict:
    return {
        "app_sha256": pyz_sha256,
        "format": MANIFEST_FORMAT,
        "name": "CypherLibrary",
        "version": version,
    }


def _manifest_bytes(version: str, pyz_sha256: str) -> bytes:
    text = json.dumps(
        _manifest(version, pyz_sha256), indent=2, sort_keys=True
    )
    return (text + "\n").encode("utf-8")


def _package_files(source: Path, version: str) -> dict[str, bytes]:
    try:
        pyz = _build_pyz_bytes(source)
    except DebError as exc:
        raise WindowsPackageError(str(exc)) from None
    license_file = source / "LICENSE"
    if license_file.is_symlink() or not license_file.is_file():
        raise WindowsPackageError(
            "LICENSE is missing or a symlink; refusing to build"
        )
    license_bytes = _read_regular_capped(license_file, MAX_MEMBER_BYTES)
    if license_bytes is None:
        raise WindowsPackageError("LICENSE is unreadable or too large")
    files = {
        LAUNCHER_PATH: LAUNCHER.encode("utf-8"),
        LICENSE_PATH: license_bytes,
        MANIFEST_PATH: _manifest_bytes(
            version, hashlib.sha256(pyz).hexdigest()
        ),
        README_PATH: README_FIRST.encode("utf-8"),
        PYZ_PATH: pyz,
    }
    for name in _ENTRY_MODES:
        if name.endswith("/"):
            files[name] = b""
    return files


def _zip_bytes(files: dict[str, bytes]) -> bytes:
    """Deterministic zip: sorted entries, epoch dates, fixed modes."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(
        buffer, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9
    ) as archive:
        for name in sorted(files):
            info = zipfile.ZipInfo(name, date_time=_ZIP_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3  # Unix, so external_attr means mode
            kind = stat.S_IFDIR if name.endswith("/") else stat.S_IFREG
            info.external_attr = (kind | _ENTRY_MODES[name]) << 16
            archive.writestr(info, files[name])
    return buffer.getvalue()


def build_windows_package(source_dir: str | Path,
                          out_dir: str | Path) -> WindowsReport:
    """Build ``CypherLibrary-<version>-windows.zip`` plus its ``.sha256``.

    Deterministic and unsigned; refuses to overwrite an existing
    package or checksum file.
    """
    source = Path(source_dir)
    out = Path(out_dir)
    version = _read_package_version(source)
    files = _package_files(source, version)
    total = sum(len(data) for data in files.values())
    if total > MAX_TOTAL_BYTES:
        raise WindowsPackageError(
            "files to package exceed the total size cap"
        )
    package_bytes = _zip_bytes(files)
    if len(package_bytes) > MAX_PACKAGE_BYTES:
        raise WindowsPackageError(
            "built package exceeds the size cap verify enforces; "
            "refusing to emit a package verify would reject"
        )
    name = f"CypherLibrary-{version}-windows.zip"
    package_path = out / name
    checksum_path = out / f"{name}.sha256"
    for path in (package_path, checksum_path):
        if path.exists() or path.is_symlink():
            raise WindowsPackageError(
                f"refusing to overwrite existing file: {path}"
            )
    digest = hashlib.sha256(package_bytes).hexdigest()
    out.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    try:
        with open(package_path, "xb") as handle:
            written.append(package_path)
            handle.write(package_bytes)
        with open(checksum_path, "xb") as handle:
            written.append(checksum_path)
            handle.write(f"{digest}  {name}\n".encode("utf-8"))
    except FileExistsError:
        for path in written:
            path.unlink(missing_ok=True)
        raise WindowsPackageError(
            "refusing to overwrite existing file in the output directory"
        ) from None
    except OSError:
        for path in written:
            path.unlink(missing_ok=True)
        raise
    return WindowsReport(
        package=str(package_path),
        checksum_file=str(checksum_path),
        version=version,
        files=sum(1 for name in files if not name.endswith("/")),
        package_sha256=digest,
    )


def verify_windows_package(package_path: str | Path,
                           checksum_path: str | Path | None = None,
                           source_dir: str | Path | None = None,
                           ) -> WindowsVerifyReport:
    """Verify a package as hostile input; extracts and installs nothing.

    The entry set must be exactly the package layout — no extra,
    missing, duplicate, absolute, traversing, or symlinked entries —
    with the deterministic dates/modes/compression the builder
    writes, the launcher and README byte-identical to their
    templates, a ``manifest.json`` whose fields match the expected
    package (including the recorded SHA-256 of the bundled app),
    and size caps throughout. With ``source_dir`` the bundled app
    and license must additionally match that tree byte for byte and
    the package version must be its package ``__version__``.
    """
    problems: list[str] = []

    def problem(message: str) -> None:
        if len(problems) < MAX_PROBLEMS:
            problems.append(message)

    path = Path(package_path)
    raw = _read_regular_capped(path, MAX_PACKAGE_BYTES)
    if raw is None:
        return WindowsVerifyReport(
            ok=False,
            problems=[
                "package is missing, not a regular file, or too large"
            ],
        )
    if checksum_path is not None:
        checksum_raw = _read_regular_capped(
            Path(checksum_path), MAX_CHECKSUM_BYTES
        )
        if checksum_raw is None:
            problem("checksum file is missing or too large")
        else:
            try:
                line = checksum_raw.decode("utf-8").strip()
            except UnicodeDecodeError:
                line = ""
            match = _CHECKSUM_RE.match(line)
            if not match:
                problem("checksum file is malformed")
            else:
                if match.group(2) != path.name:
                    problem("checksum file names a different package")
                if match.group(1) != hashlib.sha256(raw).hexdigest():
                    problem("package SHA-256 does not match checksum file")

    entries: dict[str, bytes] = {}
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            if archive.comment:
                problem("package carries a zip archive comment")
            infos = archive.infolist()
            if len(infos) > MAX_MEMBERS:
                problem("package has too many entries")
            names = [info.filename for info in infos]
            if names != sorted(names):
                problem("package entries are not sorted")
            seen: set[str] = set()
            total = 0
            for info in infos:
                name = info.filename
                if name in seen:
                    problem(f"duplicate entry: {name}")
                    continue
                seen.add(name)
                if (name.startswith("/") or "\\" in name
                        or ".." in name.split("/")):
                    problem(f"entry escapes the package: {name!r}")
                    continue
                mode = info.external_attr >> 16
                if stat.S_ISLNK(mode):
                    problem(f"entry is a symlink: {name}")
                    continue
                if info.create_system != 3:
                    problem(f"entry has no Unix mode: {name}")
                if info.date_time != _ZIP_DATE:
                    problem(f"entry embeds a build timestamp: {name}")
                if info.compress_type != zipfile.ZIP_DEFLATED:
                    problem(f"entry is not deflate-compressed: {name}")
                if info.flag_bits & 0x1:
                    problem(f"entry is encrypted: {name}")
                    continue
                if info.extra:
                    problem(f"entry carries a zip extra field: {name}")
                if name not in _ENTRY_MODES:
                    problem(f"unexpected entry: {name}")
                    continue
                kind = stat.S_IFDIR if name.endswith("/") else stat.S_IFREG
                if mode != kind | _ENTRY_MODES[name]:
                    problem(
                        f"entry {name} has mode {mode:o}, "
                        f"expected {kind | _ENTRY_MODES[name]:o}"
                    )
                if info.file_size > MAX_MEMBER_BYTES:
                    problem(f"entry too large: {name}")
                    continue
                total += info.file_size
                if total > MAX_TOTAL_BYTES:
                    problem("entries exceed the total size cap")
                    break
                try:
                    data = archive.read(info)
                except (zipfile.BadZipFile, RuntimeError, OSError,
                        EOFError) as exc:
                    problem(
                        f"entry unreadable: {name} "
                        f"({exc.__class__.__name__})"
                    )
                    continue
                if len(data) != info.file_size:
                    problem(f"entry truncated: {name}")
                    continue
                entries[name] = data
    except zipfile.BadZipFile:
        problem("package is not a readable zip archive")
    for name in sorted(_ENTRY_MODES):
        if name not in entries:
            problem(f"missing entry: {name}")

    version = ""
    pyz = entries.get(PYZ_PATH, b"")
    manifest_raw = entries.get(MANIFEST_PATH)
    if manifest_raw is not None:
        try:
            manifest = json.loads(manifest_raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError, RecursionError):
            manifest = None
            problem("manifest.json does not parse")
        if isinstance(manifest, dict):
            candidate = manifest.get("version", "")
            if isinstance(candidate, str) and _VERSION_RE.match(candidate):
                version = candidate
            else:
                problem(
                    "manifest.json version is not a package version: "
                    f"{candidate!r}"
                )
            expected = _manifest(
                version, hashlib.sha256(pyz).hexdigest() if pyz else ""
            )
            if version and manifest != expected:
                for key in sorted(set(manifest) | set(expected)):
                    if manifest.get(key) != expected.get(key):
                        problem(
                            f"manifest.json field {key} is "
                            f"{manifest.get(key)!r}, expected "
                            f"{expected.get(key)!r}"
                        )
            recorded = manifest.get("app_sha256")
            if pyz and recorded != hashlib.sha256(pyz).hexdigest():
                problem(
                    "bundled app does not match the SHA-256 recorded "
                    "in manifest.json"
                )
        elif manifest is not None:
            problem("manifest.json is not an object")
    if entries.get(LAUNCHER_PATH) not in (None, LAUNCHER.encode("utf-8")):
        problem("launcher differs from the template")
    if entries.get(README_PATH) not in (None, README_FIRST.encode("utf-8")):
        problem("README-FIRST.txt differs from the template")
    if pyz:
        _check_pyz(pyz, problems)
    if source_dir is not None:
        source = Path(source_dir)
        try:
            source_version = _read_package_version(source)
            expected_files = _package_files(source, source_version)
        except WindowsPackageError as exc:
            problem(f"source tree cannot be packaged: {exc}")
        else:
            if version and version != source_version:
                problem(
                    f"package version {version!r} is not the source "
                    f"package version {source_version!r}"
                )
            for name in (PYZ_PATH, LICENSE_PATH, MANIFEST_PATH):
                if name in entries and entries[name] != expected_files[name]:
                    problem(f"entry differs from the source build: {name}")
    return WindowsVerifyReport(
        ok=not problems,
        version=version,
        files=sum(1 for name in entries if not name.endswith("/")),
        problems=problems[:MAX_PROBLEMS],
    )
