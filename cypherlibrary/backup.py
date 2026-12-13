"""Full shelf backup and restore (``backup`` / ``restore``).

``doctor`` can tell an operator their shelf is damaged, and a
catalog bundle can carry the catalog by file — but neither brings a
shelf back: a bundle holds no work bytes and no keys, so the advice
"restore a backup" was empty until the backup itself existed. This
module is that backup: one zip archive holding the shelf's state
files and chunk files exactly as they are on disk, with a manifest
naming every file's size and SHA-256, restorable into a fresh
directory without loading a node.

Both directions work directly on the data directory, like
:mod:`cypherlibrary.doctor`, and never construct a
:class:`~cypherlibrary.node.Node`: loading a node creates
directories, rewrites derived state, and refuses to start on some
corrupt files, and a backup of a damaged shelf must still be
possible — it faithfully backs up the damage, which is why the
operator guide says to run ``doctor`` before backing up and after
restoring. Backup changes nothing on the shelf; restore writes only
into a target that does not exist yet or is an empty directory
(move the old shelf aside yourself; there is no overwrite and no
merging), extracting into a staging directory and renaming it into
place only after every file has verified against the manifest.

What goes in is an allowlist, not a directory sweep: the known
state files, ``chunks/<64-hex>`` files, and — only when the operator
asks with ``include_keys`` — ``curator.key`` / ``node.key``. The
derived ``fulltext_index.json`` is left out (it is rebuilt from the
works; carrying it would only carry a stale shadow of them).
Unknown files and symlinks are skipped and reported, never silently
included or followed.

Honest limits. The archive is **not encrypted**: with
``include_keys`` it is as sensitive as the keys themselves — anyone
holding the file can sign as you — so store it like a key;
encrypting it is the operator's job for now. The manifest hashes
prove internal consistency: they catch corruption and truncation,
and a file altered without its manifest entry. They do not prove
authenticity against someone who rewrites both a file and the
manifest to match — nothing in the archive is signed. Restore
therefore treats the archive as hostile input (path allowlist, no
traversal, no symlinks, entry/size caps, verify-while-streaming),
but a backup from an untrusted source can still restore a shelf
full of someone else's catalog; ``doctor`` after restore checks
signatures and hashes, not whose shelf it was. A backup on the same
disk as the shelf protects against neither disk failure nor theft;
keep a copy somewhere else.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import tempfile
import time
import zipfile
import zlib
from dataclasses import dataclass, field
from pathlib import Path

from .statefile import loads_bounded_json
from .work import is_hex

BACKUP_FORMAT = "cypherlibrary-backup/1"
MANIFEST_NAME = "cypherlibrary-backup.json"

# The shelf's own files, by name. Anything else in the data
# directory is not part of the format and is reported as skipped
# rather than swept into the archive.
STATE_FILES = (
    "records.json",
    "collections.json",
    "manifests.json",
    "pinned.json",
    "pending.json",
    "peers.json",
    "holdings.json",
    "holder_statements.json",
    "trust.json",
    "policy.json",
    "declined.json",
    "pledges.json",
    "key_statements.json",
    "reading.json",
)
KEY_FILES = ("curator.key", "node.key")
# Derived data: rebuilt from the held works, so a backup neither
# needs it nor should carry a stale copy of it.
DERIVED_FILES = ("fulltext_index.json", "fulltext_index.key",
                 "reputation.json")
# Local network state: a PCP mapping nonce names a lease on one
# gateway from one address; after a restore it is stale, and the
# nonce itself is kept owner-only on disk, so a plain backup
# archive does not carry it. Re-running map-port makes a fresh
# mapping; an old one expires with its lease.
# relay.json likewise: it holds the secret that claims this
# shelf's relay address, so a plain backup does not carry it;
# a restored shelf registers a fresh relay identity.
LOCAL_FILES = ("pcp-mapping.json", "relay.json")

# Restore caps, checked against declared sizes before anything is
# extracted and against actual bytes while streaming. Generous —
# a real shelf is the point — but bounded, so a hostile archive
# cannot fill the disk before anyone looks at it. Module constants
# so tests can shrink them.
MAX_BACKUP_ENTRIES = 200_000
MAX_BACKUP_TOTAL_BYTES = 256 * 1024**3
MAX_MANIFEST_BYTES = 64 * 1024**2
_BLOCK = 1024 * 1024
_SUPPORTED_COMPRESSION = frozenset({
    zipfile.ZIP_STORED,
    zipfile.ZIP_DEFLATED,
    zipfile.ZIP_BZIP2,
    zipfile.ZIP_LZMA,
})


class BackupError(ValueError):
    """The backup cannot be written, or the archive is not a
    readable, trustworthy-enough shelf backup to restore.

    Every failure — missing shelf, existing destination, corrupt
    zip, hostile entry, hash mismatch — arrives as this error with
    a plain message, never a traceback, and a failed restore leaves
    the target untouched or absent.
    """


@dataclass(frozen=True)
class SkippedFile:
    """One thing in the data directory the backup left out, and why."""

    path: str
    reason: str


@dataclass
class BackupReport:
    files: int
    total_bytes: int
    includes_keys: bool  # key files actually in the archive
    skipped: list[SkippedFile] = field(default_factory=list)


@dataclass
class RestoreReport:
    files: int
    total_bytes: int
    includes_keys: bool  # key files actually restored
    created_at: int = 0


def _is_chunk_path(path: str) -> bool:
    return path.startswith("chunks/") and is_hex(path[len("chunks/"):], 64)


def _hash_file(path: Path) -> tuple[int, str]:
    hasher = hashlib.sha256()
    size = 0
    with open(path, "rb") as handle:
        while True:
            block = handle.read(_BLOCK)
            if not block:
                break
            size += len(block)
            hasher.update(block)
    return size, hasher.hexdigest()


# ------------------------------------------------------------------
# Creating a backup
# ------------------------------------------------------------------

def _inventory(data_dir: Path, include_keys: bool,
               ) -> tuple[list[tuple[str, Path]], list[SkippedFile]]:
    """(relative path, source) pairs to archive, and what was left
    out. Allowlist only; symlinks are never followed."""
    included: list[tuple[str, Path]] = []
    skipped: list[SkippedFile] = []

    def consider(name: str, entry: Path) -> None:
        if entry.is_symlink():
            skipped.append(SkippedFile(
                name, "symlink — never followed into a backup"))
        elif not entry.is_file():
            skipped.append(SkippedFile(name, "not a regular file"))
        else:
            included.append((name, entry))

    try:
        entries = sorted(data_dir.iterdir(), key=lambda p: p.name)
    except OSError as error:
        raise BackupError(
            f"cannot list the shelf directory {data_dir}: {error}"
        ) from error
    for entry in entries:
        name = entry.name
        if name == "chunks" and not entry.is_symlink():
            if not entry.is_dir():
                skipped.append(SkippedFile(
                    name, "not a directory, so it holds no chunks"))
                continue
            try:
                chunk_entries = sorted(entry.iterdir(),
                                       key=lambda p: p.name)
            except OSError as error:
                raise BackupError(
                    f"cannot list {entry}: {error}") from error
            for chunk in chunk_entries:
                relative = f"chunks/{chunk.name}"
                if chunk.is_symlink():
                    skipped.append(SkippedFile(
                        relative, "symlink — never followed into "
                                  "a backup"))
                elif not chunk.is_file():
                    skipped.append(SkippedFile(
                        relative, "not a regular file"))
                elif not is_hex(chunk.name, 64):
                    skipped.append(SkippedFile(
                        relative, "not a chunk name (64 hex "
                                  "characters), so the shelf "
                                  "ignores it too"))
                else:
                    included.append((relative, chunk))
        elif name in STATE_FILES:
            consider(name, entry)
        elif name in KEY_FILES:
            if include_keys:
                consider(name, entry)
            else:
                skipped.append(SkippedFile(
                    name, "key file, excluded — pass --include-keys "
                          "to carry it (and then guard the archive "
                          "like the key itself)"))
        elif name in DERIVED_FILES:
            skipped.append(SkippedFile(
                name, "derived index, excluded — it is rebuilt "
                      "from the held works after a restore"))
        elif name in LOCAL_FILES:
            skipped.append(SkippedFile(
                name, "local network state, excluded — a PCP "
                      "mapping nonce is stale after a restore and "
                      "is kept owner-only; re-run map-port, and "
                      "any old mapping expires with its lease"))
        elif entry.is_symlink():
            skipped.append(SkippedFile(
                name, "symlink — never followed into a backup"))
        else:
            skipped.append(SkippedFile(
                name, "not a file this shelf format knows; left "
                      "out rather than swept in silently"))
    included.sort(key=lambda pair: pair[0])
    skipped.sort(key=lambda item: item.path)
    return included, skipped


def create_backup(data_dir: str | Path, dest_path: str | Path, *,
                  include_keys: bool = False,
                  created_at: int | None = None) -> BackupReport:
    """Write a backup archive of the shelf at ``data_dir``.

    Read-only on the shelf and never loads a node, so a damaged
    shelf can still be backed up (damage included — run ``doctor``
    first). Refuses a missing/non-shelf directory and any existing
    destination: a backup must never quietly overwrite the previous
    one. The archive is written to a temporary file beside the
    destination and moved into place only when complete, so a
    failure leaves no half-written archive behind.
    """
    data_dir = Path(data_dir)
    dest_path = Path(dest_path)
    if not data_dir.is_dir():
        raise BackupError(
            f"no shelf directory at {data_dir}; backup reads an "
            f"existing shelf and never creates one (check --data)")
    if not dest_path.name:
        raise BackupError("the backup destination needs a file name")
    if os.path.lexists(dest_path):
        raise BackupError(
            f"{dest_path} already exists; refusing to overwrite a "
            f"backup — choose a new name or move the old one aside")
    parent = dest_path.parent if str(dest_path.parent) else Path(".")
    if not parent.is_dir():
        raise BackupError(
            f"the backup destination directory {parent} does not "
            f"exist; create it or choose another destination")
    # An archive inside the shelf would be an unknown file in the
    # very directory being inventoried, and restoring it would be
    # restoring the shelf into itself.
    try:
        dest_inside = dest_path.resolve().is_relative_to(
            data_dir.resolve())
    except (OSError, RuntimeError):  # symlink loop and friends
        dest_inside = False
    if dest_inside:
        raise BackupError(
            "the backup destination is inside the shelf directory; "
            "put the archive somewhere else — a backup on the same "
            "disk as the shelf is weak protection anyway")

    included, skipped = _inventory(data_dir, include_keys)
    if not any(name in STATE_FILES for name, _ in included):
        raise BackupError(
            f"{data_dir} holds no shelf state files "
            f"({', '.join(STATE_FILES[:3])}, ...), so it does not "
            f"look like a shelf; refusing to back up an empty or "
            f"unrelated directory")
    if len(included) + 1 > MAX_BACKUP_ENTRIES:
        raise BackupError(
            f"this shelf has {len(included)} files to back up, "
            f"more than the {MAX_BACKUP_ENTRIES} a restore accepts; "
            f"refusing to write an archive that cannot be restored")

    # Hash first, streaming: the manifest is the archive's first
    # entry and must name every file before its bytes follow.
    manifest_files = []
    total_bytes = 0
    try:
        for relative, source in included:
            size, digest = _hash_file(source)
            total_bytes += size
            manifest_files.append({
                "path": relative, "size": size, "sha256": digest,
            })
    except OSError as error:
        raise BackupError(
            f"cannot read a shelf file to back it up: {error}"
        ) from error
    if total_bytes > MAX_BACKUP_TOTAL_BYTES:
        raise BackupError(
            f"this shelf is {total_bytes} bytes, more than the "
            f"{MAX_BACKUP_TOTAL_BYTES} a restore accepts; refusing "
            f"to write an archive that cannot be restored")
    includes_keys = any(name in KEY_FILES for name, _ in included)
    when = int(time.time()) if created_at is None else int(created_at)
    manifest = {
        "format": BACKUP_FORMAT,
        "created_at": when,
        "includes_keys": includes_keys,
        "files": manifest_files,
    }
    manifest_bytes = (
        json.dumps(manifest, ensure_ascii=False, indent=1) + "\n"
    ).encode("utf-8")
    if len(manifest_bytes) > MAX_MANIFEST_BYTES:
        raise BackupError(
            "the backup manifest alone would exceed the size a "
            "restore accepts; refusing to write the archive")

    date_time = time.gmtime(max(when, 315532800))[:6]  # zip epoch floor
    temp_name: str | None = None
    try:
        # mkstemp files are 0600: the archive may hold keys and
        # always holds personal state (reading progress, policy),
        # so it stays owner-only until the operator says otherwise.
        handle, temp_name = tempfile.mkstemp(
            dir=parent, prefix=dest_path.name + ".", suffix=".tmp")
        with os.fdopen(handle, "wb") as raw:
            with zipfile.ZipFile(raw, "w",
                                 zipfile.ZIP_DEFLATED) as archive:
                info = zipfile.ZipInfo(MANIFEST_NAME, date_time)
                info.create_system = 3
                info.external_attr = (stat.S_IFREG | 0o644) << 16
                info.compress_type = zipfile.ZIP_DEFLATED
                archive.writestr(info, manifest_bytes)
                for (relative, source), entry in zip(
                        included, manifest_files):
                    info = zipfile.ZipInfo(relative, date_time)
                    info.create_system = 3
                    mode = 0o600 if relative in KEY_FILES else 0o644
                    info.external_attr = (stat.S_IFREG | mode) << 16
                    info.compress_type = zipfile.ZIP_DEFLATED
                    # Stream and re-hash: a shelf file that changes
                    # under the backup must abort it, not produce
                    # an archive whose bytes disagree with its
                    # manifest.
                    hasher = hashlib.sha256()
                    written = 0
                    with open(source, "rb") as source_handle, \
                            archive.open(info, "w",
                                         force_zip64=True) as out:
                        while True:
                            block = source_handle.read(_BLOCK)
                            if not block:
                                break
                            written += len(block)
                            hasher.update(block)
                            out.write(block)
                    if written != entry["size"] or \
                            hasher.hexdigest() != entry["sha256"]:
                        raise BackupError(
                            f"{relative} changed while it was being "
                            f"backed up; stop the shelf and try "
                            f"again so the archive is one moment, "
                            f"not a blend")
            raw.flush()
            os.fsync(raw.fileno())
        # Move into place without ever overwriting: link fails if
        # the destination appeared meanwhile. Filesystems without
        # hard links fall back to a checked rename.
        try:
            os.link(temp_name, dest_path)
        except FileExistsError as error:
            raise BackupError(
                f"{dest_path} already exists; refusing to "
                f"overwrite a backup") from error
        except OSError:
            if os.path.lexists(dest_path):
                raise BackupError(
                    f"{dest_path} already exists; refusing to "
                    f"overwrite a backup")
            os.rename(temp_name, dest_path)
            temp_name = None
        else:
            os.unlink(temp_name)
            temp_name = None
    except BackupError:
        raise
    except (OSError, zipfile.BadZipFile, RuntimeError) as error:
        raise BackupError(
            f"cannot write the backup archive {dest_path}: {error}"
        ) from error
    finally:
        if temp_name is not None:
            try:
                os.unlink(temp_name)
            except OSError:
                pass
    return BackupReport(
        files=len(included), total_bytes=total_bytes,
        includes_keys=includes_keys, skipped=skipped)


# ------------------------------------------------------------------
# Restoring a backup
# ------------------------------------------------------------------

def _check_entry_name(name: str) -> None:
    """Refuse names that could escape the target directory, before
    the allowlist even gets a say — the message should name the
    actual trick being attempted."""
    if not name:
        raise BackupError("the archive holds an entry with no name")
    if "\\" in name:
        raise BackupError(
            f"archive entry {name!r} uses backslashes; backup "
            f"paths use forward slashes only")
    if name.startswith("/") or (
            len(name) >= 2 and name[1] == ":"
            and name[0].isascii() and name[0].isalpha()):
        raise BackupError(
            f"archive entry {name!r} is an absolute path; a "
            f"backup only ever restores inside the target directory")
    parts = name.rstrip("/").split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise BackupError(
            f"archive entry {name!r} tries to escape the target "
            f"directory; refusing the whole archive")


def _allowed_path(path: str, includes_keys: bool) -> bool:
    if path in STATE_FILES or _is_chunk_path(path):
        return True
    return includes_keys and path in KEY_FILES


def _read_manifest(archive: zipfile.ZipFile,
                   info: zipfile.ZipInfo) -> dict:
    if info.file_size > MAX_MANIFEST_BYTES:
        raise BackupError(
            f"the backup manifest declares {info.file_size} bytes, "
            f"more than the {MAX_MANIFEST_BYTES} a manifest may "
            f"be; refusing before parsing it")
    chunks = []
    read = 0
    try:
        with archive.open(info, "r") as handle:
            while True:
                block = handle.read(_BLOCK)
                if not block:
                    break
                read += len(block)
                if read > MAX_MANIFEST_BYTES:
                    raise BackupError(
                        "the backup manifest is larger than it "
                        "declares; refusing to parse it")
                chunks.append(block)
    except BackupError:
        raise
    except (OSError, EOFError, RuntimeError, NotImplementedError,
            zipfile.BadZipFile, zlib.error) as error:
        raise BackupError(
            f"the backup manifest cannot be read: {error}"
        ) from error
    try:
        manifest = loads_bounded_json(b"".join(chunks))
    except (ValueError, UnicodeDecodeError) as error:
        raise BackupError(
            f"the backup manifest is not readable JSON: {error}"
        ) from error
    if not isinstance(manifest, dict) or set(manifest) != {
            "format", "created_at", "includes_keys", "files"}:
        raise BackupError(
            "the backup manifest does not have the expected shape "
            "(format, created_at, includes_keys, files)")
    if manifest["format"] != BACKUP_FORMAT:
        raise BackupError(
            f"this is not a {BACKUP_FORMAT} archive "
            f"(manifest format is {manifest['format']!r})")
    if not isinstance(manifest["created_at"], int) or \
            isinstance(manifest["created_at"], bool) or \
            manifest["created_at"] < 0:
        raise BackupError("the backup manifest's created_at is "
                          "not a valid timestamp")
    if not isinstance(manifest["includes_keys"], bool):
        raise BackupError("the backup manifest's includes_keys is "
                          "not true or false")
    if not isinstance(manifest["files"], list):
        raise BackupError("the backup manifest's file list is not "
                          "a list")
    return manifest


def _validate_manifest_files(manifest: dict) -> list[dict]:
    includes_keys = manifest["includes_keys"]
    files = manifest["files"]
    if len(files) > MAX_BACKUP_ENTRIES:
        raise BackupError(
            f"the backup manifest lists {len(files)} files, more "
            f"than the {MAX_BACKUP_ENTRIES} a restore accepts")
    seen: set[str] = set()
    total = 0
    for entry in files:
        if not isinstance(entry, dict) or set(entry) != {
                "path", "size", "sha256"}:
            raise BackupError(
                "a backup manifest entry does not have the "
                "expected shape (path, size, sha256)")
        path, size, digest = entry["path"], entry["size"], \
            entry["sha256"]
        if not isinstance(path, str):
            raise BackupError("a backup manifest path is not text")
        _check_entry_name(path)
        if path in seen:
            raise BackupError(
                f"the backup manifest lists {path!r} twice; "
                f"refusing an archive that disagrees with itself")
        seen.add(path)
        if path in KEY_FILES and not includes_keys:
            raise BackupError(
                f"the archive carries the key file {path!r} while "
                f"its manifest says keys are not included; "
                f"refusing an archive that hides a key")
        if not _allowed_path(path, includes_keys):
            raise BackupError(
                f"the backup manifest lists {path!r}, which is "
                f"not a shelf state file, key file, or chunk; a "
                f"restore only ever writes those")
        if not isinstance(size, int) or isinstance(size, bool) \
                or size < 0:
            raise BackupError(
                f"the backup manifest's size for {path!r} is not "
                f"a valid byte count")
        if not is_hex(digest, 64):
            raise BackupError(
                f"the backup manifest's sha256 for {path!r} is "
                f"not a SHA-256 hash")
        total += size
    if total > MAX_BACKUP_TOTAL_BYTES:
        raise BackupError(
            f"the backup declares {total} bytes of shelf, more "
            f"than the {MAX_BACKUP_TOTAL_BYTES} a restore accepts; "
            f"refusing before extracting anything")
    if not any(entry["path"] in STATE_FILES for entry in files):
        raise BackupError(
            "the backup holds no shelf state files, so it does "
            "not look like a shelf backup; refusing to restore it")
    return files


def restore_backup(archive_path: str | Path,
                   data_dir: str | Path) -> RestoreReport:
    """Restore the backup at ``archive_path`` into ``data_dir``.

    The archive is hostile input: entry and size caps are checked
    before extraction, every path must be on the shelf allowlist
    (state files, key files only when the manifest admits them,
    ``chunks/<64-hex>``), traversal/symlink/encrypted entries refuse
    the whole archive, and each file streams into a staging
    directory while its size and SHA-256 are verified against the
    manifest. Only when every file verifies is the staging
    directory renamed into place, so a failed restore leaves the
    target absent or untouched. The target must not exist or be an
    empty directory — restoring over a shelf is the operator's
    explicit move-aside decision, never a merge.
    """
    archive_path = Path(archive_path)
    data_dir = Path(data_dir)
    if data_dir.name in ("", ".", ".."):
        raise BackupError(
            "choose a directory name for the restored shelf "
            "(--data), not the current or parent directory")
    target_existed = os.path.lexists(data_dir)
    if target_existed:
        if data_dir.is_symlink() or not data_dir.is_dir():
            raise BackupError(
                f"{data_dir} already exists and is not a plain "
                f"directory; move it aside and restore into a "
                f"fresh directory")
        try:
            occupied = next(data_dir.iterdir(), None) is not None
        except OSError as error:
            raise BackupError(
                f"cannot examine the restore target {data_dir}: "
                f"{error}") from error
        if occupied:
            raise BackupError(
                f"{data_dir} is not empty; restore never merges "
                f"into or overwrites a shelf — move the old shelf "
                f"aside and restore into a fresh directory")
    if not archive_path.is_file():
        raise BackupError(f"no backup archive at {archive_path}")

    try:
        archive = zipfile.ZipFile(archive_path, "r")
    except (OSError, EOFError, zipfile.BadZipFile,
            zipfile.LargeZipFile) as error:
        raise BackupError(
            f"{archive_path} is not a readable zip archive: "
            f"{error}") from error

    with archive:
        infos = archive.infolist()
        if len(infos) > MAX_BACKUP_ENTRIES:
            raise BackupError(
                f"the archive holds {len(infos)} entries, more "
                f"than the {MAX_BACKUP_ENTRIES} a restore accepts; "
                f"refusing before extracting anything")
        declared_total = 0
        by_name: dict[str, zipfile.ZipInfo] = {}
        for info in infos:
            _check_entry_name(info.filename)
            if info.filename in by_name:
                raise BackupError(
                    f"the archive holds {info.filename!r} twice; "
                    f"refusing an archive that disagrees with "
                    f"itself")
            by_name[info.filename] = info
            if info.flag_bits & 0x1:
                raise BackupError(
                    f"archive entry {info.filename!r} is "
                    f"encrypted; backups are plain archives the "
                    f"operator may encrypt as a whole file, not "
                    f"entry by entry")
            if info.compress_type not in _SUPPORTED_COMPRESSION:
                raise BackupError(
                    f"archive entry {info.filename!r} uses a "
                    f"compression method this restore does not "
                    f"read")
            mode = info.external_attr >> 16
            if info.create_system == 3 and mode:
                # Some writers store permission bits only, with no
                # file-type bits; those entries are regular files.
                if stat.S_ISLNK(mode):
                    raise BackupError(
                        f"archive entry {info.filename!r} is a "
                        f"symlink; a restore never creates "
                        f"symlinks inside a shelf")
                if stat.S_IFMT(mode) and not (
                        stat.S_ISREG(mode) or stat.S_ISDIR(mode)):
                    raise BackupError(
                        f"archive entry {info.filename!r} is not "
                        f"a regular file; refusing it")
            if info.is_dir() and info.filename != "chunks/":
                raise BackupError(
                    f"archive entry {info.filename!r} is a "
                    f"directory; a shelf backup holds files and "
                    f"at most the chunks/ directory")
            if info.file_size < 0:
                raise BackupError(
                    f"archive entry {info.filename!r} declares a "
                    f"negative size")
            declared_total += info.file_size
        if declared_total > MAX_BACKUP_TOTAL_BYTES + MAX_MANIFEST_BYTES:
            raise BackupError(
                f"the archive declares {declared_total} bytes "
                f"uncompressed, more than a restore accepts; "
                f"refusing before extracting anything")

        manifest_info = by_name.get(MANIFEST_NAME)
        if manifest_info is None or manifest_info.is_dir():
            raise BackupError(
                f"the archive has no {MANIFEST_NAME} manifest, so "
                f"it is not a shelf backup this restore can "
                f"verify")
        manifest = _read_manifest(archive, manifest_info)
        files = _validate_manifest_files(manifest)

        listed = {entry["path"] for entry in files}
        present = {name for name, info in by_name.items()
                   if name != MANIFEST_NAME and not info.is_dir()}
        if present != listed:
            extra = sorted(present - listed)
            missing = sorted(listed - present)
            detail = []
            if extra:
                detail.append(
                    f"entries the manifest does not list "
                    f"(e.g. {extra[0]!r})")
            if missing:
                detail.append(
                    f"files the manifest lists but the archive "
                    f"lacks (e.g. {missing[0]!r})")
            raise BackupError(
                "the archive and its manifest disagree: "
                + "; ".join(detail)
                + "; refusing the whole archive")
        for entry in files:
            declared = by_name[entry["path"]].file_size
            if declared != entry["size"]:
                raise BackupError(
                    f"archive entry {entry['path']!r} declares "
                    f"{declared} bytes but the manifest says "
                    f"{entry['size']}; refusing an archive that "
                    f"disagrees with itself")

        # Everything structural checks out; only now touch the
        # filesystem, and only a staging directory beside the
        # target until every byte verifies.
        parent = data_dir.parent if str(data_dir.parent) else Path(".")
        try:
            parent.mkdir(parents=True, exist_ok=True)
            staging = Path(tempfile.mkdtemp(
                dir=parent, prefix=data_dir.name + ".restore-"))
        except OSError as error:
            raise BackupError(
                f"cannot prepare a staging directory beside "
                f"{data_dir}: {error}") from error
        total_bytes = 0
        try:
            (staging / "chunks").mkdir()
            for entry in files:
                relative = entry["path"]
                destination = staging / relative
                mode = 0o600 if relative in KEY_FILES else 0o644
                descriptor = os.open(
                    destination,
                    os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
                hasher = hashlib.sha256()
                written = 0
                try:
                    with os.fdopen(descriptor, "wb") as out, \
                            archive.open(by_name[relative],
                                         "r") as source:
                        while True:
                            block = source.read(_BLOCK)
                            if not block:
                                break
                            written += len(block)
                            if written > entry["size"]:
                                raise BackupError(
                                    f"{relative!r} holds more "
                                    f"bytes than its manifest "
                                    f"entry; aborting the restore")
                            hasher.update(block)
                            out.write(block)
                except BackupError:
                    raise
                except (OSError, EOFError, RuntimeError,
                        NotImplementedError, zipfile.BadZipFile,
                        zlib.error) as error:
                    raise BackupError(
                        f"cannot extract {relative!r} from the "
                        f"archive: {error}") from error
                if written != entry["size"] or \
                        hasher.hexdigest() != entry["sha256"]:
                    raise BackupError(
                        f"{relative!r} does not match its "
                        f"manifest size and SHA-256 — the archive "
                        f"is corrupt or was altered after the "
                        f"backup was made; aborting, nothing was "
                        f"restored")
                if relative in KEY_FILES and os.name == "posix":
                    # Exact, whatever the umask did: a restored
                    # key is never group/world-readable.
                    destination.chmod(0o600)
                total_bytes += written
            if os.name == "posix":
                staging.chmod(0o755)
            # Verified. Move into place; an empty target directory
            # is removed first, and put back if the rename fails.
            removed_empty = False
            try:
                if target_existed:
                    data_dir.rmdir()
                    removed_empty = True
                os.rename(staging, data_dir)
            except OSError as error:
                if removed_empty and not os.path.lexists(data_dir):
                    try:
                        data_dir.mkdir()
                    except OSError:
                        pass
                raise BackupError(
                    f"the backup verified but cannot be moved "
                    f"into place at {data_dir}: {error}") from error
            staging = None
        finally:
            if staging is not None:
                shutil.rmtree(staging, ignore_errors=True)

    return RestoreReport(
        files=len(files), total_bytes=total_bytes,
        includes_keys=any(entry["path"] in KEY_FILES
                          for entry in files),
        created_at=manifest["created_at"])
