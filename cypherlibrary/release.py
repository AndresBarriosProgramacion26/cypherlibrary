"""Reproducible release archives.

There is no signed installer or package-index release yet. What this
module provides is the step before signing: a source archive that is
byte-for-byte reproducible from the same tree, with a SHA-256 manifest
inside it and a checksum file beside it, so anyone can rebuild the
archive from a checkout, compare hashes, and check that a downloaded
copy contains exactly the files the manifest lists — nothing added,
nothing altered. Signing the checksum file is an operator step done
outside this code; no signing key ever lives in the repository, and an
unsigned checksum proves integrity against the manifest, not who built
the archive.

The archive is built from an allowlist (project documents, the package,
scripts, tests, packaging metadata). Anything else in the tree — a
virtualenv, caches, shelf data, keys — is left out by construction, and
a symlinked allowlisted file refuses the build rather than smuggling
content from outside the tree into the release.
"""

from __future__ import annotations

import gzip
import hashlib
import io
import re
import tarfile
from dataclasses import dataclass, field
from pathlib import Path

MANIFEST_NAME = "SHA256SUMS"
MAX_ARCHIVE_BYTES = 64 * 1024 * 1024
MAX_MEMBERS = 2000
MAX_MEMBER_BYTES = 16 * 1024 * 1024
MAX_TOTAL_BYTES = 128 * 1024 * 1024
MAX_MANIFEST_BYTES = 1024 * 1024

_ROOT_FILES = (
    "LICENSE",
    "README.md",
    "README.pt-BR.md",
    "ROADMAP.md",
    "SECURITY.md",
    "CONTRIBUTING.md",
    "GOOD_FIRST_ISSUES.md",
    "pyproject.toml",
    "requirements.txt",
)
_DIRS = (
    ("cypherlibrary", ".py"),
    ("docs", ".md"),
    ("scripts", ".py"),
    ("tests", ".py"),
)
_VERSION_RE = re.compile(r'^version\s*=\s*"([A-Za-z0-9][A-Za-z0-9.!+_-]*)"', re.M)
_SUMS_LINE_RE = re.compile(r"^([0-9a-f]{64})  ([A-Za-z0-9_./-]+)$")


class ReleaseError(ValueError):
    """The release archive cannot be built as requested."""


@dataclass
class ReleaseReport:
    archive: str
    checksum_file: str
    version: str
    files: int
    archive_sha256: str


@dataclass
class VerifyReport:
    ok: bool
    version: str = ""
    files: int = 0
    problems: list[str] = field(default_factory=list)


def _read_version(source: Path) -> str:
    pyproject = source / "pyproject.toml"
    if pyproject.is_symlink() or not pyproject.is_file():
        raise ReleaseError("pyproject.toml is missing from the source tree")
    match = _VERSION_RE.search(pyproject.read_text(encoding="utf-8"))
    if not match:
        raise ReleaseError("no project version found in pyproject.toml")
    return match.group(1)


def _collect(source: Path) -> list[tuple[str, bytes]]:
    """Allowlisted (relative path, bytes) pairs, sorted by path."""
    entries: list[tuple[str, bytes]] = []
    for name in _ROOT_FILES:
        path = source / name
        if path.is_symlink():
            raise ReleaseError(f"refusing to package symlinked file: {name}")
        if path.is_file():
            entries.append((name, path.read_bytes()))
    for dirname, suffix in _DIRS:
        directory = source / dirname
        if directory.is_symlink():
            raise ReleaseError(f"refusing to package symlinked directory: {dirname}")
        if not directory.is_dir():
            continue
        for path in sorted(directory.iterdir()):
            if path.suffix != suffix:
                continue
            rel = f"{dirname}/{path.name}"
            if path.is_symlink():
                raise ReleaseError(f"refusing to package symlinked file: {rel}")
            if path.is_file():
                entries.append((rel, path.read_bytes()))
    if not entries:
        raise ReleaseError("nothing to package: no allowlisted files found")
    if len(entries) > MAX_MEMBERS:
        raise ReleaseError(f"too many files to package: {len(entries)}")
    for rel, data in entries:
        if len(data) > MAX_MEMBER_BYTES:
            raise ReleaseError(f"file too large to package: {rel}")
    entries.sort(key=lambda item: item[0])
    return entries


def _manifest_text(entries: list[tuple[str, bytes]]) -> str:
    lines = [
        f"{hashlib.sha256(data).hexdigest()}  {rel}" for rel, data in entries
    ]
    return "\n".join(lines) + "\n"


def build_release(source_dir: str | Path, out_dir: str | Path) -> ReleaseReport:
    """Build ``cypherlibrary-<version>.tar.gz`` plus its ``.sha256`` file.

    Deterministic: sorted entries, zeroed timestamps and ownership, a
    fixed gzip header, so rebuilding the same tree gives identical
    bytes. Refuses to overwrite an existing archive or checksum file.
    """
    source = Path(source_dir)
    out = Path(out_dir)
    version = _read_version(source)
    entries = _collect(source)
    prefix = f"cypherlibrary-{version}"
    archive_path = out / f"{prefix}.tar.gz"
    checksum_path = out / f"{prefix}.tar.gz.sha256"
    for path in (archive_path, checksum_path):
        if path.exists() or path.is_symlink():
            raise ReleaseError(f"refusing to overwrite existing file: {path}")
    members = entries + [(MANIFEST_NAME, _manifest_text(entries).encode("utf-8"))]
    members.sort(key=lambda item: item[0])
    buffer = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buffer, mtime=0,
                       compresslevel=9) as gz:
        with tarfile.open(fileobj=gz, mode="w",
                          format=tarfile.USTAR_FORMAT) as tar:
            for rel, data in members:
                info = tarfile.TarInfo(name=f"{prefix}/{rel}")
                info.size = len(data)
                info.mtime = 0
                info.uid = 0
                info.gid = 0
                info.uname = ""
                info.gname = ""
                info.mode = 0o644
                tar.addfile(info, io.BytesIO(data))
    archive_bytes = buffer.getvalue()
    digest = hashlib.sha256(archive_bytes).hexdigest()
    out.mkdir(parents=True, exist_ok=True)
    archive_path.write_bytes(archive_bytes)
    checksum_path.write_text(
        f"{digest}  {archive_path.name}\n", encoding="utf-8"
    )
    return ReleaseReport(
        archive=str(archive_path),
        checksum_file=str(checksum_path),
        version=version,
        files=len(entries),
        archive_sha256=digest,
    )


def verify_release(
    archive_path: str | Path, checksum_path: str | Path | None = None
) -> VerifyReport:
    """Check a release archive against its manifest (and checksum file).

    The archive is hostile input: size/member caps are enforced before
    contents are trusted, only regular files under one
    ``cypherlibrary-<version>/`` prefix are accepted, and every file
    must be listed in ``SHA256SUMS`` with a matching hash — an unlisted
    extra file is a problem, not a bonus. Never raises on a malformed
    archive; problems are reported.
    """
    problems: list[str] = []
    path = Path(archive_path)
    try:
        size = path.stat().st_size
    except OSError:
        return VerifyReport(ok=False, problems=[f"archive not found: {path}"])
    if size > MAX_ARCHIVE_BYTES:
        return VerifyReport(ok=False, problems=["archive exceeds size cap"])
    archive_bytes = path.read_bytes()

    if checksum_path is not None:
        try:
            text = Path(checksum_path).read_text(encoding="utf-8")
        except OSError:
            problems.append(f"checksum file not found: {checksum_path}")
            text = ""
        match = _SUMS_LINE_RE.match(text.strip())
        if text and not match:
            problems.append("checksum file is malformed")
        elif match:
            if match.group(2) != path.name:
                problems.append("checksum file names a different archive")
            if match.group(1) != hashlib.sha256(archive_bytes).hexdigest():
                problems.append("archive does not match its checksum file")

    members: dict[str, bytes] = {}
    prefix = ""
    try:
        with tarfile.open(fileobj=io.BytesIO(archive_bytes), mode="r:gz") as tar:
            total = 0
            for info in tar:
                if len(members) >= MAX_MEMBERS:
                    problems.append("archive has too many members")
                    break
                name = info.name
                if not info.isfile():
                    problems.append(f"not a regular file: {name!r}")
                    continue
                parts = name.split("/")
                if (
                    name.startswith("/")
                    or ".." in parts
                    or "" in parts
                    or len(parts) < 2
                ):
                    problems.append(f"unsafe member name: {name!r}")
                    continue
                if not prefix:
                    prefix = parts[0]
                elif parts[0] != prefix:
                    problems.append(f"member outside the release prefix: {name!r}")
                    continue
                rel = "/".join(parts[1:])
                if rel in members:
                    problems.append(f"duplicate member: {rel}")
                    continue
                if info.size > MAX_MEMBER_BYTES:
                    problems.append(f"member exceeds size cap: {rel}")
                    continue
                total += info.size
                if total > MAX_TOTAL_BYTES:
                    problems.append("archive contents exceed total size cap")
                    break
                extracted = tar.extractfile(info)
                if extracted is None:
                    problems.append(f"unreadable member: {rel}")
                    continue
                members[rel] = extracted.read()
    except (tarfile.TarError, OSError, EOFError):
        problems.append("archive is not a readable gzip tar file")

    version = ""
    if prefix.startswith("cypherlibrary-"):
        version = prefix[len("cypherlibrary-"):]
    elif prefix:
        problems.append(f"unexpected release prefix: {prefix!r}")

    manifest_raw = members.pop(MANIFEST_NAME, None)
    if manifest_raw is None:
        problems.append(f"{MANIFEST_NAME} manifest is missing")
        listed: dict[str, str] = {}
    elif len(manifest_raw) > MAX_MANIFEST_BYTES:
        problems.append(f"{MANIFEST_NAME} manifest exceeds size cap")
        listed = {}
    else:
        listed = {}
        try:
            lines = manifest_raw.decode("utf-8").splitlines()
        except UnicodeDecodeError:
            lines = []
            problems.append(f"{MANIFEST_NAME} manifest is not UTF-8")
        for line in lines:
            match = _SUMS_LINE_RE.match(line)
            if not match:
                problems.append(f"malformed manifest line: {line!r}")
                continue
            digest, rel = match.groups()
            if rel == MANIFEST_NAME or rel.startswith("/") or ".." in rel.split("/"):
                problems.append(f"unsafe manifest entry: {rel!r}")
                continue
            if rel in listed:
                problems.append(f"duplicate manifest entry: {rel}")
                continue
            listed[rel] = digest

    for rel, digest in listed.items():
        data = members.get(rel)
        if data is None:
            problems.append(f"listed file missing from archive: {rel}")
        elif hashlib.sha256(data).hexdigest() != digest:
            problems.append(f"hash mismatch: {rel}")
    for rel in members:
        if rel not in listed:
            problems.append(f"file not listed in manifest: {rel}")

    return VerifyReport(
        ok=not problems,
        version=version,
        files=len(listed),
        problems=problems,
    )
