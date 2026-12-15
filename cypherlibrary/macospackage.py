"""Deterministic, unsigned native package for macOS.

The macOS counterpart of the Debian-style package in
``debpackage.py``: a ``CypherLibrary.app`` bundle delivered as a
``.zip``, constructed in pure standard-library Python — sorted
entries, zip-epoch timestamps, fixed compression and modes — so the
same tree always builds byte-identical output and anyone can rebuild
and compare SHA-256, exactly as with the source archive, the
single-file app, and the ``.deb``.

The bundle holds that same single-file app (byte-identical to
``scripts/build_zipapp.py``), an ``Info.plist``, a POSIX shell
launcher as the bundle executable, and a ``README-FIRST.txt``. The
launcher finds a Python 3.10+ interpreter, then opens the reader on a
per-user shelf under ``~/Library/Application Support/CypherLibrary``
(the ``CYPHERLIBRARY_DATA`` environment variable overrides the shelf
location, mirroring the XDG override in the Linux reader launcher).

Honest limits: the bundle is **unsigned and not notarized** — the
operating system's first-launch check will warn about it, and the
reader must be opened with a right-click (Control-click) the first
time. Signing and notarization (and the developer account and
certificates they need) remain a maintainer decision outside this
code. Python 3.10+ is required, not bundled; the launcher says so
plainly when no suitable interpreter is found. There is no
auto-update: a new version is a new download. Verification below
proves structure and integrity against the bundle's own recorded
app hash and an optional checksum file; it does not prove who built
the package, and it installs or extracts nothing.
"""

from __future__ import annotations

import hashlib
import io
import plistlib
import re
import stat
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from .debpackage import DebError, _build_pyz_bytes
from .release import ReleaseError, _read_regular_capped, _read_version

MAX_PACKAGE_BYTES = 64 * 1024 * 1024
MAX_MEMBER_BYTES = 16 * 1024 * 1024
MAX_TOTAL_BYTES = 64 * 1024 * 1024
MAX_MEMBERS = 64
MAX_CHECKSUM_BYTES = 4096
MAX_PROBLEMS = 100

BUNDLE_IDENTIFIER = "org.cypherlibrary.reader"
_APP = "CypherLibrary.app"
_CONTENTS = f"{_APP}/Contents"
INFO_PLIST = f"{_CONTENTS}/Info.plist"
LAUNCHER_PATH = f"{_CONTENTS}/MacOS/CypherLibrary"
PYZ_PATH = f"{_CONTENTS}/Resources/cypherlibrary.pyz"
README_PATH = f"{_CONTENTS}/Resources/README-FIRST.txt"
LICENSE_PATH = f"{_CONTENTS}/Resources/LICENSE"

_ZIP_DATE = (1980, 1, 1, 0, 0, 0)
_VERSION_RE = re.compile(r"^[0-9][A-Za-z0-9.+~-]*$")
_PACKAGE_VERSION_RE = re.compile(
    r'^__version__\s*=\s*"([A-Za-z0-9][A-Za-z0-9.!+_-]*)"', re.M
)
_CHECKSUM_RE = re.compile(r"^([0-9a-f]{64})  ([A-Za-z0-9_.+-]+)$")
_SHEBANG = b"#!/usr/bin/env python3\n"

LAUNCHER = """\
#!/bin/sh
# CypherLibrary (LIV) launcher: open the local reader on a per-user
# shelf, creating it on first use. This bundle is unsigned and not
# notarized, and it does not bundle an interpreter: Python 3.10 or
# newer must already be installed. Extra arguments pass through
# after the reader options. Set CYPHERLIBRARY_DATA to keep the shelf
# somewhere other than ~/Library/Application Support/CypherLibrary,
# and CYPHERLIBRARY_PYTHON to name the interpreter to use.

fail() {
    echo "CypherLibrary: $1" >&2
    # A double-clicked app has no visible terminal, so also show the
    # message as a dialog when the system dialog tool is present.
    if [ -x /usr/bin/osascript ]; then
        /usr/bin/osascript -e "display dialog \\"CypherLibrary: $1\\" \\
            buttons {\\"OK\\"} default button \\"OK\\"" >/dev/null 2>&1
    fi
    exit 1
}

script_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd) \\
    || fail "cannot locate the app bundle."
app="$script_dir/../Resources/cypherlibrary.pyz"
[ -f "$app" ] || fail "the bundled app is missing; download CypherLibrary again."

# A double-clicked app inherits a minimal PATH, so check the usual
# install locations as well as PATH. The first interpreter that is
# Python 3.10 or newer wins.
python=""
check_python() {
    resolved=$(command -v "$1" 2>/dev/null) || return 1
    "$resolved" -c \\
        'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' \\
        >/dev/null 2>&1 || return 1
    python="$resolved"
}
if [ -n "${CYPHERLIBRARY_PYTHON:-}" ]; then
    # An explicit choice is honored or reported, never silently
    # replaced by a different interpreter.
    check_python "$CYPHERLIBRARY_PYTHON" || fail "CYPHERLIBRARY_PYTHON does not name a Python 3.10 or newer interpreter."
else
    check_python /opt/homebrew/bin/python3 || \\
    check_python /usr/local/bin/python3 || \\
    check_python /Library/Frameworks/Python.framework/Versions/Current/bin/python3 || \\
    check_python python3 || \\
    check_python /usr/bin/python3 || \\
    fail "Python 3.10 or newer is required but was not found. Install Python 3.10+ and open CypherLibrary again."
fi

if [ -n "${CYPHERLIBRARY_DATA:-}" ]; then
    shelf="$CYPHERLIBRARY_DATA"
elif [ -n "${HOME:-}" ]; then
    shelf="$HOME/Library/Application Support/CypherLibrary"
else
    fail "cannot find your home folder to keep the shelf in."
fi

exec "$python" "$app" --data "$shelf" read --open "$@"
"""

README_FIRST = """\
CypherLibrary (LIV) — read this first
=====================================

What this is
------------
A clickable copy of CypherLibrary, the uncensorable library.
Opening it starts the local reader on your own shelf and opens it
in your browser. The shelf lives in
~/Library/Application Support/CypherLibrary unless you set the
CYPHERLIBRARY_DATA environment variable. Closing the browser tab
does not stop the local reader; quit CypherLibrary from the Dock
(right-click its icon, then Quit) when you are done reading.

Honest limits
-------------
- This app is UNSIGNED and NOT NOTARIZED. On first launch the
  operating system's Gatekeeper check will warn that the developer
  cannot be verified. To open it anyway, right-click (or
  Control-click) CypherLibrary.app and choose Open, then confirm.
  Only do that for a copy you downloaded from a source you trust,
  and check its SHA-256 against the published checksum file first.
- Python 3.10 or newer must already be installed; it is not
  bundled with this app. If no suitable Python is found, the app
  says so instead of starting.
- There is no auto-update. A new version is a new download.
- The reader is a local web page, not a native window.

The single-file app inside (Contents/Resources/cypherlibrary.pyz)
is the same deterministic build anyone can reproduce from the
source tree and compare by SHA-256.
"""

# Bundle layout: path -> mode (permission bits; file type is added
# when writing). Directories are entries of their own so extraction
# recreates the bundle shape with the modes below.
_ENTRY_MODES = {
    f"{_APP}/": 0o755,
    f"{_CONTENTS}/": 0o755,
    INFO_PLIST: 0o644,
    f"{_CONTENTS}/MacOS/": 0o755,
    LAUNCHER_PATH: 0o755,
    f"{_CONTENTS}/Resources/": 0o755,
    LICENSE_PATH: 0o644,
    README_PATH: 0o644,
    PYZ_PATH: 0o644,
}


class MacOSPackageError(ValueError):
    """The macOS package cannot be built as requested."""


@dataclass
class MacOSReport:
    package: str
    checksum_file: str
    version: str
    files: int
    package_sha256: str


@dataclass
class MacOSVerifyReport:
    ok: bool
    version: str = ""
    files: int = 0
    problems: list[str] = field(default_factory=list)


def _read_package_version(source: Path) -> str:
    """The package ``__version__`` of the source tree, cross-checked.

    The bundle version comes from ``cypherlibrary/__init__.py`` (the
    package's own ``__version__``); a ``pyproject.toml`` version that
    disagrees refuses the build instead of shipping a bundle whose
    stated version matches neither.
    """
    init = source / "cypherlibrary" / "__init__.py"
    if init.is_symlink() or not init.is_file():
        raise MacOSPackageError("cypherlibrary/__init__.py is missing")
    raw = _read_regular_capped(init, MAX_MEMBER_BYTES)
    if raw is None:
        raise MacOSPackageError("cypherlibrary/__init__.py is unreadable")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise MacOSPackageError(
            "cypherlibrary/__init__.py is not UTF-8"
        ) from None
    match = _PACKAGE_VERSION_RE.search(text)
    if not match:
        raise MacOSPackageError(
            "no __version__ found in cypherlibrary/__init__.py"
        )
    version = match.group(1)
    if not _VERSION_RE.match(version):
        raise MacOSPackageError(
            f"version is not a valid package version: {version!r}"
        )
    try:
        declared = _read_version(source)
    except ReleaseError as exc:
        raise MacOSPackageError(str(exc)) from None
    if declared != version:
        raise MacOSPackageError(
            f"package __version__ {version!r} disagrees with "
            f"pyproject.toml version {declared!r}; refusing to build"
        )
    return version


def _info_plist(version: str, pyz_sha256: str) -> dict:
    return {
        "CFBundleDisplayName": "CypherLibrary",
        "CFBundleExecutable": "CypherLibrary",
        "CFBundleIdentifier": BUNDLE_IDENTIFIER,
        "CFBundleInfoDictionaryVersion": "6.0",
        "CFBundleName": "CypherLibrary",
        "CFBundlePackageType": "APPL",
        "CFBundleShortVersionString": version,
        "CFBundleVersion": version,
        # Integrity anchor for verify: the bundled app's hash, so a
        # swapped .pyz is caught without a source tree to rebuild
        # from. It proves integrity, not who built the bundle.
        "CypherLibraryAppSHA256": pyz_sha256,
    }


def _bundle_files(source: Path, version: str) -> dict[str, bytes]:
    try:
        pyz = _build_pyz_bytes(source)
    except DebError as exc:
        raise MacOSPackageError(str(exc)) from None
    license_file = source / "LICENSE"
    if license_file.is_symlink() or not license_file.is_file():
        raise MacOSPackageError("LICENSE is missing or a symlink; "
                                "refusing to build")
    license_bytes = _read_regular_capped(license_file, MAX_MEMBER_BYTES)
    if license_bytes is None:
        raise MacOSPackageError("LICENSE is unreadable or too large")
    plist = plistlib.dumps(
        _info_plist(version, hashlib.sha256(pyz).hexdigest()),
        fmt=plistlib.FMT_XML,
        sort_keys=True,
    )
    files = {
        INFO_PLIST: plist,
        LAUNCHER_PATH: LAUNCHER.encode("utf-8"),
        LICENSE_PATH: license_bytes,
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


def build_macos_app(source_dir: str | Path,
                    out_dir: str | Path) -> MacOSReport:
    """Build ``CypherLibrary-<version>-macos.zip`` plus its ``.sha256``.

    Deterministic and unsigned (not notarized); refuses to overwrite
    an existing package or checksum file.
    """
    source = Path(source_dir)
    out = Path(out_dir)
    version = _read_package_version(source)
    files = _bundle_files(source, version)
    total = sum(len(data) for data in files.values())
    if total > MAX_TOTAL_BYTES:
        raise MacOSPackageError("files to package exceed the total size cap")
    package_bytes = _zip_bytes(files)
    if len(package_bytes) > MAX_PACKAGE_BYTES:
        raise MacOSPackageError(
            "built package exceeds the size cap verify enforces; "
            "refusing to emit a package verify would reject"
        )
    name = f"CypherLibrary-{version}-macos.zip"
    package_path = out / name
    checksum_path = out / f"{name}.sha256"
    for path in (package_path, checksum_path):
        if path.exists() or path.is_symlink():
            raise MacOSPackageError(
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
        raise MacOSPackageError(
            "refusing to overwrite existing file in the output directory"
        ) from None
    except OSError:
        for path in written:
            path.unlink(missing_ok=True)
        raise
    return MacOSReport(
        package=str(package_path),
        checksum_file=str(checksum_path),
        version=version,
        files=sum(1 for name in files if not name.endswith("/")),
        package_sha256=digest,
    )


def _check_pyz(pyz: bytes, problems: list[str]) -> None:
    if not pyz.startswith(_SHEBANG):
        problems.append("bundled app has no python3 shebang")
    try:
        with zipfile.ZipFile(io.BytesIO(pyz)) as archive:
            names = archive.namelist()
            dates = {info.date_time for info in archive.infolist()}
    except zipfile.BadZipFile:
        problems.append("bundled app is not a readable zip archive")
        return
    for required in ("__main__.py", "LICENSE", "cypherlibrary/cli.py"):
        if required not in names:
            problems.append(f"bundled app is missing {required}")
    if names != sorted(names):
        problems.append("bundled app entries are not sorted")
    if len(names) != len(set(names)):
        problems.append("bundled app has duplicate entries")
    if dates != {_ZIP_DATE}:
        problems.append("bundled app embeds build timestamps")
    for entry in names:
        if entry.startswith("/") or ".." in entry.split("/"):
            problems.append(f"bundled app entry escapes: {entry!r}")


def verify_macos_app(package_path: str | Path,
                     checksum_path: str | Path | None = None,
                     source_dir: str | Path | None = None,
                     ) -> MacOSVerifyReport:
    """Verify a package as hostile input; extracts and installs nothing.

    The entry set must be exactly the bundle layout — no extra,
    missing, duplicate, absolute, traversing, or symlinked entries —
    with the deterministic dates/modes/compression the builder
    writes, the launcher and README byte-identical to their
    templates, a parseable ``Info.plist`` whose fields match the
    expected bundle (including the recorded SHA-256 of the bundled
    app), and size caps throughout. With ``source_dir`` the bundled
    app and license must additionally match that tree byte for byte
    and the bundle version must be its package ``__version__``.
    """
    problems: list[str] = []

    def problem(message: str) -> None:
        if len(problems) < MAX_PROBLEMS:
            problems.append(message)

    path = Path(package_path)
    raw = _read_regular_capped(path, MAX_PACKAGE_BYTES)
    if raw is None:
        return MacOSVerifyReport(
            ok=False,
            problems=["package is missing, not a regular file, or too large"],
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
                    problem(f"entry escapes the bundle: {name!r}")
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
    plist_raw = entries.get(INFO_PLIST)
    if plist_raw is not None:
        try:
            plist = plistlib.loads(plist_raw)
        except Exception:  # plistlib raises several shapes of bad input
            plist = None
            problem("Info.plist does not parse")
        if isinstance(plist, dict):
            candidate = plist.get("CFBundleShortVersionString", "")
            if isinstance(candidate, str) and _VERSION_RE.match(candidate):
                version = candidate
            else:
                problem(
                    "Info.plist CFBundleShortVersionString is not a "
                    f"package version: {candidate!r}"
                )
            expected = _info_plist(
                version, hashlib.sha256(pyz).hexdigest() if pyz else ""
            )
            if version and plist != expected:
                for key in sorted(set(plist) | set(expected)):
                    if plist.get(key) != expected.get(key):
                        problem(
                            f"Info.plist field {key} is "
                            f"{plist.get(key)!r}, expected "
                            f"{expected.get(key)!r}"
                        )
            recorded = plist.get("CypherLibraryAppSHA256")
            if pyz and recorded != hashlib.sha256(pyz).hexdigest():
                problem(
                    "bundled app does not match the SHA-256 recorded "
                    "in Info.plist"
                )
        elif plist is not None:
            problem("Info.plist is not a dictionary")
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
            expected_files = _bundle_files(source, source_version)
        except MacOSPackageError as exc:
            problem(f"source tree cannot be packaged: {exc}")
        else:
            if version and version != source_version:
                problem(
                    f"bundle version {version!r} is not the source "
                    f"package version {source_version!r}"
                )
            for name in (PYZ_PATH, LICENSE_PATH, INFO_PLIST):
                if name in entries and entries[name] != expected_files[name]:
                    problem(f"entry differs from the source build: {name}")
    return MacOSVerifyReport(
        ok=not problems,
        version=version,
        files=sum(1 for name in entries if not name.endswith("/")),
        problems=problems[:MAX_PROBLEMS],
    )
