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
import os
import re
import stat
import tarfile
from dataclasses import dataclass, field
from pathlib import Path

MANIFEST_NAME = "SHA256SUMS"
MAX_ARCHIVE_BYTES = 64 * 1024 * 1024
MAX_MEMBERS = 2000
MAX_MEMBER_BYTES = 16 * 1024 * 1024
MAX_TOTAL_BYTES = 128 * 1024 * 1024
MAX_MANIFEST_BYTES = 1024 * 1024
# Decompressed-stream budget for verify: the contents cap plus room for
# tar headers and padding. Without it, a small archive of zeros makes
# verify decompress gigabytes just skipping members it already refused.
MAX_DECOMPRESSED_BYTES = MAX_TOTAL_BYTES + 16 * 1024 * 1024
MAX_CHECKSUM_BYTES = 4096
MAX_PROBLEMS = 100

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
_VERSION_VALUE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.!+_-]*$")
_SUMS_LINE_RE = re.compile(r"^([0-9a-f]{64})  ([A-Za-z0-9_./-]+)$")


class _DecompressedTooLarge(Exception):
    """The archive decompresses past the verify budget."""


class _LimitedReader(io.RawIOBase):
    """Read at most ``limit`` bytes from the wrapped stream, then refuse."""

    def __init__(self, wrapped, limit: int) -> None:
        self._wrapped = wrapped
        self._remaining = limit

    def readable(self) -> bool:
        return True

    def readinto(self, buffer) -> int:
        if self._remaining < 0:
            raise _DecompressedTooLarge
        data = self._wrapped.read(min(len(buffer), self._remaining + 1))
        if len(data) > self._remaining:
            self._remaining = -1
            raise _DecompressedTooLarge
        self._remaining -= len(data)
        buffer[: len(data)] = data
        return len(data)


def _read_regular_capped(path: Path, cap: int) -> bytes | None:
    """Bytes of a regular file no larger than ``cap``, else ``None``.

    A FIFO, device, or directory is refused without reading: its stat
    size says nothing about how much a read would produce, so trusting
    it lets ``/dev/zero`` hang or exhaust verify. The read itself is
    capped at ``cap + 1`` so a file growing after the stat cannot
    outrun the budget either.
    """
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    except OSError:
        return None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return None
        chunks: list[bytes] = []
        remaining = cap + 1
        while remaining > 0:
            chunk = os.read(fd, min(remaining, 1024 * 1024))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        data = b"".join(chunks)
        return data if len(data) <= cap else None
    except OSError:
        return None
    finally:
        os.close(fd)


def _short_repr(value: str) -> str:
    text = repr(value)
    return text if len(text) <= 200 else text[:197] + "..."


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
    raw = _read_regular_capped(pyproject, MAX_MANIFEST_BYTES)
    if raw is None:
        raise ReleaseError("pyproject.toml is unreadable or too large")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise ReleaseError("pyproject.toml is not UTF-8") from None
    match = _VERSION_RE.search(text)
    if not match:
        raise ReleaseError("no project version found in pyproject.toml")
    return match.group(1)


def _collect(source: Path) -> list[tuple[str, bytes]]:
    """Allowlisted (relative path, bytes) pairs, sorted by path.

    Paths are gathered and counted before any content is read, and each
    file's size is judged before its bytes are loaded, so a tree with
    too many or too large allowlisted files is refused without first
    pulling it all into memory.
    """
    paths: list[tuple[str, Path]] = []
    for name in _ROOT_FILES:
        path = source / name
        if path.is_symlink():
            raise ReleaseError(f"refusing to package symlinked file: {name}")
        if path.is_file():
            paths.append((name, path))
    for dirname, suffix in _DIRS:
        directory = source / dirname
        if directory.is_symlink():
            raise ReleaseError(f"refusing to package symlinked directory: {dirname}")
        if not directory.is_dir():
            continue
        for path in directory.iterdir():
            if path.suffix != suffix:
                continue
            rel = f"{dirname}/{path.name}"
            if path.is_symlink():
                raise ReleaseError(f"refusing to package symlinked file: {rel}")
            if path.is_file():
                paths.append((rel, path))
                if len(paths) > MAX_MEMBERS:
                    raise ReleaseError(
                        f"too many files to package: more than {MAX_MEMBERS}"
                    )
    if not paths:
        raise ReleaseError("nothing to package: no allowlisted files found")
    entries: list[tuple[str, bytes]] = []
    total = 0
    for rel, path in paths:
        try:
            size = path.stat().st_size
        except OSError:
            raise ReleaseError(f"cannot stat file to package: {rel}") from None
        if size > MAX_MEMBER_BYTES:
            raise ReleaseError(f"file too large to package: {rel}")
        total += size
        if total > MAX_TOTAL_BYTES:
            raise ReleaseError("files to package exceed the total size cap")
        data = _read_regular_capped(path, MAX_MEMBER_BYTES)
        if data is None or len(data) != size:
            raise ReleaseError(f"file changed or grew while packaging: {rel}")
        entries.append((rel, data))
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
    if len(archive_bytes) > MAX_ARCHIVE_BYTES:
        raise ReleaseError(
            "built archive exceeds the size cap verify enforces; "
            "refusing to emit an archive verify would reject"
        )
    digest = hashlib.sha256(archive_bytes).hexdigest()
    out.mkdir(parents=True, exist_ok=True)
    # Exclusive create: the existence check above and the write must not
    # leave a window where an existing file is silently replaced.
    written: list[Path] = []
    try:
        with open(archive_path, "xb") as handle:
            written.append(archive_path)
            handle.write(archive_bytes)
        with open(checksum_path, "xb") as handle:
            written.append(checksum_path)
            handle.write(f"{digest}  {archive_path.name}\n".encode("utf-8"))
    except FileExistsError:
        for path in written:
            path.unlink(missing_ok=True)
        raise ReleaseError(
            "refusing to overwrite existing file in the output directory"
        ) from None
    except OSError:
        for path in written:
            path.unlink(missing_ok=True)
        raise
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
    extra file is a problem, not a bonus. The caps bind the work verify
    itself does, not only what it accepts: every member header counts
    toward the member cap (refused members included), the decompressed
    stream has its own budget so skipping a refused member cannot make
    verify inflate gigabytes of zeros, the problem list is capped, and
    the archive and checksum file must be regular files read under a
    cap. Never raises on a malformed archive; problems are reported.
    """
    problems: list[str] = []
    omitted = False

    def problem(message: str, always: bool = False) -> None:
        # Terminal conditions (a cap stopped the scan) are always
        # reported: a flood of minor problems must not crowd out the
        # reason verify stopped looking.
        nonlocal omitted
        if always or len(problems) < MAX_PROBLEMS:
            problems.append(message)
        elif not omitted:
            omitted = True
            problems.append("further problems omitted")

    path = Path(archive_path)
    archive_bytes = _read_regular_capped(path, MAX_ARCHIVE_BYTES)
    if archive_bytes is None:
        return VerifyReport(
            ok=False,
            problems=[
                f"archive is missing, not a regular file, or exceeds "
                f"the size cap: {path}"
            ],
        )

    if checksum_path is not None:
        raw = _read_regular_capped(Path(checksum_path), MAX_CHECKSUM_BYTES)
        if raw is None:
            problem(
                "checksum file is missing, not a regular file, or "
                f"exceeds the size cap: {checksum_path}"
            )
            text = ""
        else:
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError:
                problem("checksum file is not UTF-8")
                text = ""
        match = _SUMS_LINE_RE.match(text.strip())
        if text and not match:
            problem("checksum file is malformed")
        elif match:
            if match.group(2) != path.name:
                problem("checksum file names a different archive")
            if match.group(1) != hashlib.sha256(archive_bytes).hexdigest():
                problem("archive does not match its checksum file")

    members: dict[str, bytes] = {}
    prefix = ""
    try:
        stream = _LimitedReader(
            gzip.GzipFile(fileobj=io.BytesIO(archive_bytes)),
            MAX_DECOMPRESSED_BYTES,
        )
        with tarfile.open(fileobj=io.BufferedReader(stream), mode="r|") as tar:
            total = 0
            examined = 0
            for info in tar:
                examined += 1
                if examined > MAX_MEMBERS + 1:  # entries plus the manifest
                    problem("archive has too many members", always=True)
                    break
                name = info.name
                if info.size < 0:
                    problem(f"member has a negative size: {_short_repr(name)}", always=True)
                    break
                if not info.isfile():
                    problem(f"not a regular file: {_short_repr(name)}")
                    continue
                parts = name.split("/")
                if (
                    name.startswith("/")
                    or ".." in parts
                    or "" in parts
                    or len(parts) < 2
                ):
                    problem(f"unsafe member name: {_short_repr(name)}")
                    continue
                if not prefix:
                    prefix = parts[0]
                elif parts[0] != prefix:
                    problem(
                        f"member outside the release prefix: {_short_repr(name)}"
                    )
                    continue
                rel = "/".join(parts[1:])
                if rel in members:
                    problem(f"duplicate member: {rel}")
                    continue
                if info.size > MAX_MEMBER_BYTES:
                    problem(f"member exceeds size cap: {rel}")
                    continue
                total += info.size
                if total > MAX_TOTAL_BYTES:
                    problem("archive contents exceed total size cap", always=True)
                    break
                extracted = tar.extractfile(info)
                if extracted is None:
                    problem(f"unreadable member: {rel}")
                    continue
                data = extracted.read(info.size + 1)
                if len(data) != info.size:
                    problem(f"member is truncated or oversized: {rel}")
                    continue
                members[rel] = data
    except _DecompressedTooLarge:
        problem("archive decompresses beyond the size cap", always=True)
    except (tarfile.TarError, OSError, EOFError):
        problem("archive is not a readable gzip tar file", always=True)

    version = ""
    if prefix.startswith("cypherlibrary-"):
        candidate = prefix[len("cypherlibrary-"):]
        if _VERSION_VALUE_RE.match(candidate):
            version = candidate
        else:
            problem(f"unexpected release prefix: {_short_repr(prefix)}")
    elif prefix:
        problem(f"unexpected release prefix: {_short_repr(prefix)}")

    manifest_raw = members.pop(MANIFEST_NAME, None)
    if manifest_raw is None:
        problem(f"{MANIFEST_NAME} manifest is missing")
        listed: dict[str, str] = {}
    elif len(manifest_raw) > MAX_MANIFEST_BYTES:
        problem(f"{MANIFEST_NAME} manifest exceeds size cap")
        listed = {}
    else:
        listed = {}
        try:
            lines = manifest_raw.decode("utf-8").splitlines()
        except UnicodeDecodeError:
            lines = []
            problem(f"{MANIFEST_NAME} manifest is not UTF-8")
        for line in lines:
            match = _SUMS_LINE_RE.match(line)
            if not match:
                problem(f"malformed manifest line: {_short_repr(line)}")
                continue
            digest, rel = match.groups()
            if rel == MANIFEST_NAME or rel.startswith("/") or ".." in rel.split("/"):
                problem(f"unsafe manifest entry: {_short_repr(rel)}")
                continue
            if rel in listed:
                problem(f"duplicate manifest entry: {rel}")
                continue
            listed[rel] = digest

    for rel, digest in listed.items():
        data = members.get(rel)
        if data is None:
            problem(f"listed file missing from archive: {rel}")
        elif hashlib.sha256(data).hexdigest() != digest:
            problem(f"hash mismatch: {rel}")
    for rel in members:
        if rel not in listed:
            problem(f"file not listed in manifest: {rel}")

    return VerifyReport(
        ok=not problems,
        version=version,
        files=len(listed),
        problems=problems,
    )
