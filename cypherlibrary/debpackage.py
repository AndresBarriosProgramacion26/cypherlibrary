"""Deterministic, unsigned native package for Debian-style Linux systems.

This is the buildable half of the signed-native-installer milestone:
a ``.deb`` constructed in pure standard-library Python — an ``ar``
archive holding ``debian-binary``, ``control.tar.gz``, and
``data.tar.gz`` — so the same tree always builds byte-identical
output and anyone can rebuild and compare SHA-256, exactly as with
the source archive and the single-file app (``release.py``,
``scripts/build_zipapp.py``).

What installs is that same single-file app plus two launchers and a
desktop entry, so a non-technical person gets a clickable reader:
``cypherlibrary`` on the path, ``cypherlibrary-reader`` opening the
reader on a per-user shelf under the XDG data directory, and a
``.desktop`` entry pointing at it. There are deliberately no
maintainer scripts: installing runs no project code as root.

Honest limits: the package is **unsigned** — no repository or
package signature is created here, and signing (and the certificates
and accounts it needs on each platform) remains a maintainer
decision outside this code. ``python3`` (>= 3.10) is a declared
dependency, not bundled. Verification below proves structure and
integrity against the package's own ``md5sums`` and an optional
checksum file; it does not prove who built the package.
"""

from __future__ import annotations

import gzip
import hashlib
import io
import re
import tarfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from .release import _read_regular_capped, _read_version

MAX_DEB_BYTES = 64 * 1024 * 1024
MAX_MEMBER_BYTES = 16 * 1024 * 1024
MAX_TOTAL_BYTES = 64 * 1024 * 1024
MAX_MEMBERS = 64
MAX_CHECKSUM_BYTES = 4096
MAX_PROBLEMS = 100

_AR_MAGIC = b"!<arch>\n"
_DEBIAN_BINARY = b"2.0\n"
_VERSION_RE = re.compile(r"^[0-9][A-Za-z0-9.+~:-]*$")
_CHECKSUM_RE = re.compile(r"^([0-9a-f]{64})  ([A-Za-z0-9_.+-]+)$")

_ENTRY_POINT = '''\
"""CypherLibrary single-file entry point (the console script, zipped)."""

from cypherlibrary.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
'''
_SHEBANG = b"#!/usr/bin/env python3\n"
_ZIP_DATE = (1980, 1, 1, 0, 0, 0)

LAUNCHER = """\
#!/bin/sh
# CypherLibrary (LIV) command launcher: run the installed single-file
# app with the system Python. Arguments pass through unchanged.
exec /usr/bin/python3 /usr/lib/cypherlibrary/cypherlibrary.pyz "$@"
"""

READER_LAUNCHER = """\
#!/bin/sh
# CypherLibrary (LIV) reader launcher: open the local reader on a
# per-user shelf, creating it on first use. Extra arguments pass
# through after the reader options.
data_home="${XDG_DATA_HOME:-$HOME/.local/share}"
exec /usr/bin/python3 /usr/lib/cypherlibrary/cypherlibrary.pyz \\
    --data "$data_home/cypherlibrary" read --open "$@"
"""

DESKTOP_ENTRY = """\
[Desktop Entry]
Type=Application
Name=CypherLibrary (LIV)
Comment=The uncensorable library: browse and read your local shelf
Exec=/usr/bin/cypherlibrary-reader
Terminal=false
Categories=Education;Literature;
Keywords=library;books;reading;
StartupNotify=false
"""

# Installed layout: path -> mode. Directories are derived from these.
_FILE_MODES = {
    "usr/bin/cypherlibrary": 0o755,
    "usr/bin/cypherlibrary-reader": 0o755,
    "usr/lib/cypherlibrary/cypherlibrary.pyz": 0o755,
    "usr/share/applications/cypherlibrary.desktop": 0o644,
    "usr/share/doc/cypherlibrary/README.md": 0o644,
    "usr/share/doc/cypherlibrary/copyright": 0o644,
}


class DebError(ValueError):
    """The native package cannot be built as requested."""


@dataclass
class DebReport:
    package: str
    checksum_file: str
    version: str
    files: int
    package_sha256: str


@dataclass
class DebVerifyReport:
    ok: bool
    version: str = ""
    files: int = 0
    problems: list[str] = field(default_factory=list)


def _build_pyz_bytes(source: Path) -> bytes:
    """The single-file app, byte-identical to scripts/build_zipapp.py.

    Same allowlist (package ``.py`` files, generated entry point,
    ``LICENSE``), sorted entries, zip-epoch timestamps; a symlinked
    package file refuses the build.
    """
    package = source / "cypherlibrary"
    if not (package / "cli.py").is_file():
        raise DebError(f"no cypherlibrary package under {source}")
    entries: dict[str, bytes] = {"__main__.py": _ENTRY_POINT.encode("utf-8")}
    license_file = source / "LICENSE"
    if license_file.is_symlink() or not license_file.is_file():
        raise DebError("LICENSE is missing or a symlink; refusing to build")
    entries["LICENSE"] = _read_source_file(license_file, "LICENSE")
    for path in sorted(package.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        if path.is_symlink():
            raise DebError(f"symlinked package file refuses the build: {path}")
        rel = path.relative_to(source).as_posix()
        entries[rel] = _read_source_file(path, rel)
    buffer = io.BytesIO()
    buffer.write(_SHEBANG)
    with zipfile.ZipFile(
        buffer, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9
    ) as archive:
        for name, data in sorted(entries.items()):
            info = zipfile.ZipInfo(name, date_time=_ZIP_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = 0o644 << 16
            archive.writestr(info, data)
    return buffer.getvalue()


def _read_source_file(path: Path, label: str) -> bytes:
    data = _read_regular_capped(path, MAX_MEMBER_BYTES)
    if data is None:
        raise DebError(f"file unreadable or too large to package: {label}")
    return data


def _data_files(source: Path) -> dict[str, bytes]:
    readme = source / "README.md"
    if readme.is_symlink() or not readme.is_file():
        raise DebError("README.md is missing or a symlink; refusing to build")
    license_file = source / "LICENSE"
    return {
        "usr/bin/cypherlibrary": LAUNCHER.encode("utf-8"),
        "usr/bin/cypherlibrary-reader": READER_LAUNCHER.encode("utf-8"),
        "usr/lib/cypherlibrary/cypherlibrary.pyz": _build_pyz_bytes(source),
        "usr/share/applications/cypherlibrary.desktop":
            DESKTOP_ENTRY.encode("utf-8"),
        "usr/share/doc/cypherlibrary/README.md":
            _read_source_file(readme, "README.md"),
        "usr/share/doc/cypherlibrary/copyright":
            _read_source_file(license_file, "LICENSE"),
    }


def _control_text(version: str, installed_kib: int) -> str:
    return (
        "Package: cypherlibrary\n"
        f"Version: {version}\n"
        "Architecture: all\n"
        "Maintainer: CypherLibrary contributors\n"
        "Section: utils\n"
        "Priority: optional\n"
        "Depends: python3 (>= 3.10)\n"
        f"Installed-Size: {installed_kib}\n"
        "Description: CypherLibrary (LIV), the uncensorable library\n"
        " Content-addressed works, signed catalog records, and volunteer\n"
        " shelves, with a local reader that works offline. Installing\n"
        " provides the cypherlibrary command and a clickable reader;\n"
        " the shelf itself is per-user data, created on first use.\n"
    )


def _tar_gz(members: list[tuple[str, bytes, int, bool]]) -> bytes:
    """Deterministic tar.gz from (name, data, mode, is_dir) members."""
    buffer = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buffer, mtime=0,
                       compresslevel=9) as gz:
        with tarfile.open(fileobj=gz, mode="w",
                          format=tarfile.USTAR_FORMAT) as tar:
            for name, data, mode, is_dir in members:
                info = tarfile.TarInfo(name=name)
                info.mtime = 0
                info.uid = 0
                info.gid = 0
                info.uname = ""
                info.gname = ""
                info.mode = mode
                if is_dir:
                    info.type = tarfile.DIRTYPE
                    info.size = 0
                    tar.addfile(info)
                else:
                    info.size = len(data)
                    tar.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def _with_directories(files: dict[str, bytes]) -> list[tuple[str, bytes, int, bool]]:
    dirs: set[str] = set()
    for name in files:
        parts = name.split("/")[:-1]
        for depth in range(1, len(parts) + 1):
            dirs.add("/".join(parts[:depth]) + "/")
    members = [(d, b"", 0o755, True) for d in sorted(dirs)]
    members += [
        (name, files[name], _FILE_MODES[name], False) for name in sorted(files)
    ]
    members.sort(key=lambda item: item[0])
    return members


def _ar_member(name: str, data: bytes) -> bytes:
    header = (
        f"{name + '/':<16}{0:<12}{0:<6}{0:<6}{0o100644:<8o}"
        f"{len(data):<10}`\n"
    ).encode("ascii")
    assert len(header) == 60
    return header + data + (b"\n" if len(data) % 2 else b"")


def build_deb(source_dir: str | Path, out_dir: str | Path) -> DebReport:
    """Build ``cypherlibrary_<version>_all.deb`` plus its ``.sha256``.

    Deterministic and unsigned; refuses to overwrite an existing
    package or checksum file.
    """
    source = Path(source_dir)
    out = Path(out_dir)
    version = _read_version(source)
    if not _VERSION_RE.match(version):
        raise DebError(f"version is not a valid package version: {version!r}")
    files = _data_files(source)
    total = sum(len(data) for data in files.values())
    if total > MAX_TOTAL_BYTES:
        raise DebError("files to package exceed the total size cap")
    installed_kib = max(1, (total + 1023) // 1024)
    md5sums = "".join(
        f"{hashlib.md5(files[name]).hexdigest()}  {name}\n"
        for name in sorted(files)
    )
    control = _tar_gz([
        ("./control", _control_text(version, installed_kib).encode("utf-8"),
         0o644, False),
        ("./md5sums", md5sums.encode("utf-8"), 0o644, False),
    ])
    data = _tar_gz(_with_directories(files))
    package_bytes = (
        _AR_MAGIC
        + _ar_member("debian-binary", _DEBIAN_BINARY)
        + _ar_member("control.tar.gz", control)
        + _ar_member("data.tar.gz", data)
    )
    if len(package_bytes) > MAX_DEB_BYTES:
        raise DebError(
            "built package exceeds the size cap verify enforces; "
            "refusing to emit a package verify would reject"
        )
    name = f"cypherlibrary_{version}_all.deb"
    package_path = out / name
    checksum_path = out / f"{name}.sha256"
    for path in (package_path, checksum_path):
        if path.exists() or path.is_symlink():
            raise DebError(f"refusing to overwrite existing file: {path}")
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
        raise DebError(
            "refusing to overwrite existing file in the output directory"
        ) from None
    except OSError:
        for path in written:
            path.unlink(missing_ok=True)
        raise
    return DebReport(
        package=str(package_path),
        checksum_file=str(checksum_path),
        version=version,
        files=len(files),
        package_sha256=digest,
    )


def _parse_ar(raw: bytes, problems: list[str]) -> dict[str, bytes]:
    members: dict[str, bytes] = {}
    if not raw.startswith(_AR_MAGIC):
        problems.append("not an ar archive (bad magic)")
        return members
    offset = len(_AR_MAGIC)
    order: list[str] = []
    while offset < len(raw):
        if len(raw) - offset < 60:
            problems.append("truncated ar member header")
            return members
        header = raw[offset:offset + 60]
        if header[58:60] != b"`\n":
            problems.append("ar member header has a bad terminator")
            return members
        try:
            name = header[0:16].decode("ascii").strip()
            fields = [
                int(header[start:end].decode("ascii").strip() or "0", base)
                for start, end, base in (
                    (16, 28, 10), (28, 34, 10), (34, 40, 10),
                    (40, 48, 8), (48, 58, 10),
                )
            ]
        except (UnicodeDecodeError, ValueError):
            problems.append("ar member header has non-numeric fields")
            return members
        size = fields[4]
        start = offset + 60
        if size < 0 or start + size > len(raw):
            problems.append(f"ar member {name!r} overruns the file")
            return members
        if name.endswith("/"):
            name = name[:-1]
        if name in members:
            problems.append(f"duplicate ar member: {name}")
        members[name] = raw[start:start + size]
        order.append(name)
        offset = start + size + (size % 2)
        if len(order) > MAX_MEMBERS:
            problems.append("too many ar members")
            return members
    if offset != len(raw):
        problems.append("trailing bytes after the last ar member")
    if order != ["debian-binary", "control.tar.gz", "data.tar.gz"]:
        problems.append(
            "ar members are not exactly debian-binary, control.tar.gz, "
            f"data.tar.gz (found: {', '.join(order) or 'none'})"
        )
    return members


def _parse_tar_gz(raw: bytes, label: str,
                  problems: list[str]) -> dict[str, tuple[bytes, int, bool]]:
    """Members of a capped tar.gz: name -> (data, mode, is_dir)."""
    members: dict[str, tuple[bytes, int, bool]] = {}
    total = 0
    try:
        with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as tar:
            for info in tar:
                if len(members) >= MAX_MEMBERS:
                    problems.append(f"{label}: too many members")
                    break
                name = info.name
                if name.startswith("./"):
                    name = name[2:]
                if info.isdir():
                    name = name.rstrip("/") + "/"
                    members[name] = (b"", info.mode, True)
                    continue
                if not info.isfile():
                    problems.append(
                        f"{label}: member is not a regular file: {info.name!r}"
                    )
                    continue
                if info.size > MAX_MEMBER_BYTES:
                    problems.append(f"{label}: member too large: {info.name!r}")
                    continue
                total += info.size
                if total > MAX_TOTAL_BYTES:
                    problems.append(f"{label}: members exceed the total cap")
                    break
                handle = tar.extractfile(info)
                data = handle.read(MAX_MEMBER_BYTES + 1) if handle else b""
                if len(data) != info.size:
                    problems.append(f"{label}: member truncated: {info.name!r}")
                    continue
                if name in members:
                    problems.append(f"{label}: duplicate member: {name}")
                members[name] = (data, info.mode, False)
    except (tarfile.TarError, EOFError, OSError) as exc:
        problems.append(f"{label}: unreadable tar.gz ({exc.__class__.__name__})")
    return members


def _check_data_members(members: dict[str, tuple[bytes, int, bool]],
                        problems: list[str]) -> dict[str, bytes]:
    files: dict[str, bytes] = {}
    for name, (data, mode, is_dir) in members.items():
        if name.startswith("/") or ".." in name.split("/"):
            problems.append(f"data member escapes the install root: {name!r}")
            continue
        if is_dir:
            continue
        files[name] = data
        if name not in _FILE_MODES:
            problems.append(f"unexpected installed file: {name}")
        elif mode != _FILE_MODES[name]:
            problems.append(
                f"installed file {name} has mode {mode:o}, "
                f"expected {_FILE_MODES[name]:o}"
            )
    for name in sorted(_FILE_MODES):
        if name not in files:
            problems.append(f"missing installed file: {name}")
    expected = {
        "usr/bin/cypherlibrary": LAUNCHER.encode("utf-8"),
        "usr/bin/cypherlibrary-reader": READER_LAUNCHER.encode("utf-8"),
        "usr/share/applications/cypherlibrary.desktop":
            DESKTOP_ENTRY.encode("utf-8"),
    }
    for name, wanted in expected.items():
        if name in files and files[name] != wanted:
            problems.append(f"installed file differs from the template: {name}")
    pyz = files.get("usr/lib/cypherlibrary/cypherlibrary.pyz", b"")
    if pyz:
        if not pyz.startswith(_SHEBANG):
            problems.append("installed app has no python3 shebang")
        try:
            with zipfile.ZipFile(io.BytesIO(pyz)) as archive:
                names = archive.namelist()
                dates = {info.date_time for info in archive.infolist()}
            for required in ("__main__.py", "LICENSE", "cypherlibrary/cli.py"):
                if required not in names:
                    problems.append(f"installed app is missing {required}")
            if names != sorted(names):
                problems.append("installed app entries are not sorted")
            if dates != {_ZIP_DATE}:
                problems.append("installed app embeds build timestamps")
            for entry in names:
                if entry.startswith("/") or ".." in entry.split("/"):
                    problems.append(f"installed app entry escapes: {entry!r}")
        except zipfile.BadZipFile:
            problems.append("installed app is not a readable zip archive")
    return files


def _check_control(members: dict[str, tuple[bytes, int, bool]],
                   files: dict[str, bytes],
                   problems: list[str]) -> str:
    names = {name for name, (_, _, is_dir) in members.items() if not is_dir}
    if names != {"control", "md5sums"}:
        problems.append(
            "control archive must hold exactly control and md5sums "
            f"(found: {', '.join(sorted(names)) or 'none'})"
        )
        return ""
    try:
        control = members["control"][0].decode("utf-8")
        md5sums = members["md5sums"][0].decode("utf-8")
    except UnicodeDecodeError:
        problems.append("control files are not UTF-8")
        return ""
    fields: dict[str, str] = {}
    for line in control.splitlines():
        if line.startswith(" ") or not line:
            continue
        key, sep, value = line.partition(":")
        if not sep or key in fields:
            problems.append(f"malformed or duplicate control field: {line[:60]!r}")
            continue
        fields[key.strip()] = value.strip()
    expected = {
        "Package": "cypherlibrary",
        "Architecture": "all",
        "Depends": "python3 (>= 3.10)",
    }
    for key, wanted in expected.items():
        if fields.get(key) != wanted:
            problems.append(
                f"control field {key} is {fields.get(key)!r}, expected {wanted!r}"
            )
    version = fields.get("Version", "")
    if not _VERSION_RE.match(version):
        problems.append(f"control Version is not a package version: {version!r}")
        version = ""
    for forbidden in ("preinst", "postinst", "prerm", "postrm"):
        if forbidden in names:
            problems.append(f"maintainer script present: {forbidden}")
    listed: dict[str, str] = {}
    for line in md5sums.splitlines():
        digest, sep, name = line.partition("  ")
        if not sep or not re.fullmatch(r"[0-9a-f]{32}", digest):
            problems.append(f"malformed md5sums line: {line[:60]!r}")
            continue
        listed[name] = digest
    if set(listed) != set(files):
        problems.append("md5sums does not list exactly the installed files")
    for name, digest in listed.items():
        if name in files and hashlib.md5(files[name]).hexdigest() != digest:
            problems.append(f"md5 mismatch for installed file: {name}")
    return version


def verify_deb(package_path: str | Path,
               checksum_path: str | Path | None = None) -> DebVerifyReport:
    """Verify a package as hostile input; never installs anything."""
    problems: list[str] = []
    path = Path(package_path)
    raw = _read_regular_capped(path, MAX_DEB_BYTES)
    if raw is None:
        return DebVerifyReport(
            ok=False,
            problems=["package is missing, not a regular file, or too large"],
        )
    if checksum_path is not None:
        checksum_raw = _read_regular_capped(
            Path(checksum_path), MAX_CHECKSUM_BYTES
        )
        if checksum_raw is None:
            problems.append("checksum file is missing or too large")
        else:
            try:
                line = checksum_raw.decode("utf-8").strip()
            except UnicodeDecodeError:
                line = ""
            match = _CHECKSUM_RE.match(line)
            if not match:
                problems.append("checksum file is malformed")
            else:
                if match.group(2) != path.name:
                    problems.append("checksum file names a different package")
                if match.group(1) != hashlib.sha256(raw).hexdigest():
                    problems.append("package SHA-256 does not match checksum file")
    members = _parse_ar(raw, problems)
    version = ""
    files: dict[str, bytes] = {}
    if members.get("debian-binary") not in (None, _DEBIAN_BINARY):
        problems.append("debian-binary is not 2.0")
    if "control.tar.gz" in members and "data.tar.gz" in members:
        control_members = _parse_tar_gz(
            members["control.tar.gz"], "control.tar.gz", problems
        )
        data_members = _parse_tar_gz(
            members["data.tar.gz"], "data.tar.gz", problems
        )
        files = _check_data_members(data_members, problems)
        version = _check_control(control_members, files, problems)
    return DebVerifyReport(
        ok=not problems,
        version=version,
        files=len(files),
        problems=problems[:MAX_PROBLEMS],
    )
