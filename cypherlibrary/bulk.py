"""Bulk import: turn a folder of books into a signed starter shelf.

Adding works one by one is fine for one book and fatal for a starter
collection: a folder of public-domain EPUBs/PDFs a curator already
has should become catalog records in one reviewed pass, not fifty
``add`` commands. ``add-many <folder>`` plans first and signs
nothing: the plan lists every file it would add (title, author,
rights, and where the title came from) and every file it would skip
and why. Only ``--apply`` signs records and pins works, so the
curator checks the list before their key vouches for it.

Honest limits, by design:

- This imports files already on the curator's disk. It downloads
  nothing and knows no collection's catalogue; fetching from an
  existing public-domain/open-access collection is still roadmap.
- EPUB/PDF fields come from each file's own metadata (see
  ``metadata.py``); rights text is copied verbatim, not verified.
  A PDF/EPUB stating no title is skipped, never guessed from the
  filename — add it individually with ``add --title``. TXT/MD carry
  no metadata container, so their title is the filename, and the
  plan says so.
- Shared ``--language``/``--license``/``--provenance`` fill gaps
  only: a file's own stated rights/language win over the shared
  value, so one flag cannot silently relabel every book. Shared
  tags are added to each file's own.
- Symlinks are never followed, hidden files/directories are
  skipped, and counts/sizes are capped: a folder is untrusted input
  too, and bulk must not become a way to pin a disk-full by accident.
- Duplicates (already held here, or the same bytes twice in the
  folder) are skipped, so re-running ``--apply`` is idempotent.
  A file that changes between planning and applying is skipped:
  the curator approved the plan, not whatever replaced the file.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .identity import Identity
from .metadata import MetadataError, extract_epub_metadata, extract_pdf_metadata
from .work import work_id_for

SUPPORTED_FORMATS = {".epub", ".pdf", ".txt", ".md"}
MAX_BULK_FILES = 500
MAX_BULK_FILE_BYTES = 512 * 1024**2  # per work; add larger ones singly


class BulkError(ValueError):
    """The folder cannot be planned at all (missing, not a directory)."""


@dataclass
class BulkItem:
    path: Path
    ready: bool
    reason: str = ""  # why skipped; empty when ready
    title: str = ""
    title_source: str = ""  # "EPUB metadata" / "PDF metadata" / "filename"
    author: str = ""
    year: int | None = None
    language: str = ""
    isbn: str = ""
    doi: str = ""
    license: str = ""
    provenance: str = ""
    tags: list[str] = field(default_factory=list)
    format: str = ""
    size: int = 0
    work_id: str = ""


@dataclass
class BulkPlan:
    folder: Path
    items: list[BulkItem] = field(default_factory=list)

    @property
    def ready(self) -> list[BulkItem]:
        return [item for item in self.items if item.ready]

    @property
    def skipped(self) -> list[BulkItem]:
        return [item for item in self.items if not item.ready]

    @property
    def ready_bytes(self) -> int:
        return sum(item.size for item in self.ready)


@dataclass
class BulkReport:
    added: list[str] = field(default_factory=list)  # work IDs
    skipped: list[tuple[Path, str]] = field(default_factory=list)

    def __str__(self) -> str:
        return f"{len(self.added)} added, {len(self.skipped)} skipped"


def _filename_title(path: Path) -> str:
    title = re.sub(r"[_-]+", " ", path.stem)
    return " ".join(title.split())[:300].strip()


def _merge_tags(own: list[str], shared: list[str]) -> list[str]:
    merged: list[str] = []
    seen: set[str] = set()
    for tag in [*own, *shared]:
        key = tag.strip().lower()
        if key and key not in seen:
            seen.add(key)
            merged.append(tag.strip())
    return merged[:32]


def _candidates(folder: Path, recursive: bool) -> list[Path]:
    found: list[Path] = []

    def walk(directory: Path) -> None:
        for entry in sorted(directory.iterdir(), key=lambda p: p.name.lower()):
            if entry.name.startswith("."):
                found.append(entry)  # reported as skipped, not silent
                continue
            if entry.is_dir() and not entry.is_symlink():
                if recursive:
                    walk(entry)
                continue
            found.append(entry)

    walk(folder)
    return found


def plan_bulk_import(
    folder: str | Path,
    *,
    held_work_ids: set[str] | None = None,
    recursive: bool = False,
    language: str = "",
    license: str = "",
    provenance: str = "",
    tags: list[str] | None = None,
    max_files: int = MAX_BULK_FILES,
    max_file_bytes: int = MAX_BULK_FILE_BYTES,
) -> BulkPlan:
    """Plan a bulk import. Reads files, signs and stores nothing."""
    root = Path(folder)
    if root.is_symlink() or not root.is_dir():
        raise BulkError(f"{root} is not a folder")
    plan = BulkPlan(folder=root)
    seen_work_ids: set[str] = set()
    held = held_work_ids or set()
    shared_tags = list(tags or [])

    for path in _candidates(root, recursive):
        if len(plan.items) >= max_files:
            plan.items.append(BulkItem(
                path=path, ready=False,
                reason=f"bulk cap of {max_files} files reached; "
                       "import the rest in another pass"))
            break
        item = BulkItem(path=path, ready=False, format=path.suffix.lower().lstrip("."))
        plan.items.append(item)
        if path.name.startswith("."):
            item.reason = "hidden file/directory"
            continue
        if path.is_symlink():
            item.reason = "symlink (never followed)"
            continue
        if not path.is_file():
            item.reason = "not a regular file"
            continue
        if path.suffix.lower() not in SUPPORTED_FORMATS:
            item.reason = f"unsupported format {path.suffix or '(none)'}"
            continue
        try:
            item.size = path.stat().st_size
        except OSError as error:
            item.reason = f"cannot stat: {error}"
            continue
        if item.size == 0:
            item.reason = "empty file"
            continue
        if item.size > max_file_bytes:
            item.reason = (f"{item.size} bytes exceeds the bulk per-file "
                           f"cap of {max_file_bytes}; add it singly")
            continue
        try:
            data = path.read_bytes()
        except OSError as error:
            item.reason = f"cannot read: {error}"
            continue
        item.work_id = work_id_for(data)
        if item.work_id in held:
            item.reason = "already held on this shelf"
            continue
        if item.work_id in seen_work_ids:
            item.reason = "duplicate bytes earlier in this folder"
            continue

        suffix = path.suffix.lower()
        if suffix in (".epub", ".pdf"):
            extract = extract_epub_metadata if suffix == ".epub" else extract_pdf_metadata
            try:
                found = extract(data)
            except MetadataError as error:
                item.reason = f"metadata refused: {error}"
                continue
            if not found.title.strip():
                item.reason = ("states no title in its metadata; "
                               "add it singly with add --title")
                continue
            item.title = found.title
            item.title_source = f"{suffix[1:].upper()} metadata"
            item.author, item.year = found.author, found.year
            item.language = found.language or language
            item.isbn, item.doi = found.isbn, found.doi
            item.license = found.rights or license
            item.tags = _merge_tags(found.tags, shared_tags)
        else:  # .txt / .md: no metadata container to read
            item.title = _filename_title(path)
            if not item.title:
                item.reason = "filename yields no title"
                continue
            item.title_source = "filename"
            item.language = language
            item.license = license
            item.tags = _merge_tags([], shared_tags)
        item.provenance = provenance
        item.ready = True
        seen_work_ids.add(item.work_id)
    return plan


def apply_bulk_import(node, identity: Identity, plan: BulkPlan) -> BulkReport:
    """Sign and pin every ready item whose bytes still match the plan."""
    if node.key_statement_for(identity.public_key_hex) is not None:
        raise BulkError(
            f"curator key {identity.pseudonym} is revoked or rotated "
            "away on this shelf; sign with the successor key instead")
    report = BulkReport()
    for item in plan.ready:
        try:
            data = item.path.read_bytes()
        except OSError as error:
            report.skipped.append((item.path, f"cannot read: {error}"))
            continue
        if work_id_for(data) != item.work_id:
            report.skipped.append(
                (item.path, "changed since the plan; re-plan before signing"))
            continue
        try:
            record = node.add_work(
                data, identity, title=item.title, author=item.author,
                year=item.year, language=item.language, isbn=item.isbn,
                doi=item.doi, license=item.license,
                provenance=item.provenance, tags=item.tags,
                format=item.format, save=False,
            )
        except ValueError as error:
            # e.g. a filename carrying terminal controls became the
            # title: skip this file, keep importing the rest.
            report.skipped.append((item.path, str(error)))
            continue
        report.added.append(record.work_id)
    if report.added:
        node._save()
    return report
