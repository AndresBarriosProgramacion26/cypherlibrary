"""Full-text search inside works this shelf actually holds.

Catalog search finds a work by what a curator said about it. This
searches the words inside held TXT/MD/EPUB/PDF works, reusing the
same bounded plain-text extraction the reader uses — so a hostile
book contributes only inert words, never markup or actions, and
catalog-only works are never fetched to search them. Matching is
accent-insensitive and every query token must appear, as in catalog
search.

Extracted segments are cached in a persistent local index
(``fulltext_index.json`` beside the node's state) so repeat searches
do not re-parse every EPUB/PDF. The index is derived data only: it is
never signed, synced, gossiped, or bundled, deleting it loses nothing
but speed, and an entry is used only for a work this shelf still
holds whose bytes still verify — a work that leaves the shelf has
its extracted text dropped with it, not kept as a shadow copy. The
scan stays bounded (works, per-work size, total characters) and
reports when it stopped early instead of pretending it searched
everything. A work whose bytes do not parse as their claimed format,
or fail verification, is skipped and counted, never searched as
whatever they happen to be.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .catalog import CatalogRecord
from .epub_text import EpubTextError, extract_epub_text
from .pdf_text import PdfTextError, extract_pdf_text
from .search import _fold, _tokens
from .statefile import read_state_json, write_state_text
from .work import is_valid_work_id

MAX_QUERY_TOKENS = 16
MAX_WORKS_SCANNED = 500
MAX_WORK_BYTES = 64 * 1024 * 1024
MAX_TOTAL_TEXT_CHARS = 20_000_000
MAX_SNIPPET_CHARS = 240
READABLE_FORMATS = ("epub", "pdf", "txt", "md")

# Persistent index bounds. The index holds extracted text, so it gets
# its own disk budget independent of the chunk store: a shelf must not
# quietly double its footprint, and a hostile or corrupt index file
# must not be loaded unbounded. Oldest entries are evicted first.
INDEX_FILENAME = "fulltext_index.json"
INDEX_FORMAT = "cypherlibrary-fulltext-index/1"
MAX_INDEX_WORKS = 2_000
MAX_INDEX_CHARS = 20_000_000
MAX_INDEX_FILE_BYTES = 64 * 1024 * 1024
MAX_SEGMENTS_PER_WORK = 5_000
MAX_LOCATION_CHARS = 500

_WORD = re.compile(r"\S+")


@dataclass
class FullTextHit:
    record: CatalogRecord
    snippet: str
    location: str = ""  # chapter title or "page N", when known
    occurrences: int = 0


@dataclass
class FullTextReport:
    hits: list[FullTextHit] = field(default_factory=list)
    scanned: int = 0
    skipped: int = 0  # held but unparseable, oversized, or unverifiable
    truncated: bool = False  # scan caps stopped it before every held work


def _clean(value: str) -> str:
    """One printable line: a hostile work must not smuggle terminal
    escapes or layout into a snippet."""
    return " ".join(
        "".join(ch if ch.isprintable() else " " for ch in value).split()
    )


def extract_segments(fmt: str, data: bytes) -> list[tuple[str, str]]:
    """(location, text) segments for one held work. Raises ValueError
    when the bytes do not parse as the claimed format."""
    if fmt == "epub":
        try:
            book = extract_epub_text(data)
        except EpubTextError as error:
            raise ValueError(str(error)) from error
        return [
            (chapter.title, " ".join(chapter.paragraphs))
            for chapter in book.chapters if chapter.paragraphs
        ]
    if fmt == "pdf":
        try:
            book = extract_pdf_text(data)
        except PdfTextError as error:
            raise ValueError(str(error)) from error
        return [
            (f"page {page.number}", " ".join(page.lines))
            for page in book.pages if page.lines
        ]
    if fmt in ("txt", "md"):
        return [("", data.decode("utf-8", errors="replace"))]
    raise ValueError(f"format {fmt!r} has no extractable text here")


def match_segments(
    segments: list[tuple[str, str]], query: str
) -> tuple[str, str, int] | None:
    """(snippet, location, occurrences) when every query token appears
    in some word of the text, else None. The snippet is centred on
    the first matching word, in the work's own words."""
    query_tokens = _tokens(query)[:MAX_QUERY_TOKENS]
    if not query_tokens:
        return None
    found: set[str] = set()
    occurrences = 0
    first: tuple[str, str, int, int] | None = None  # location, text, start, end
    for location, text in segments:
        for word in _WORD.finditer(text):
            folded = _fold(word.group())
            matched = [t for t in query_tokens if t in folded]
            if matched:
                occurrences += 1
                found.update(matched)
                if first is None:
                    first = (location, text, word.start(), word.end())
    if len(found) < len(set(query_tokens)) or first is None:
        return None
    location, text, start, end = first
    half = MAX_SNIPPET_CHARS // 2
    begin = max(0, start - half)
    finish = min(len(text), end + half)
    snippet = _clean(text[begin:finish])
    if begin > 0:
        snippet = "…" + snippet
    if finish < len(text):
        snippet += "…"
    return snippet[: MAX_SNIPPET_CHARS + 2], _clean(location)[:200], occurrences


def _sane_segments(raw: object) -> list[tuple[str, str]] | None:
    """Validate persisted segments, or None if any part is malformed.
    One bad entry loses that entry, never the shelf or the search."""
    if not isinstance(raw, list) or len(raw) > MAX_SEGMENTS_PER_WORK:
        return None
    segments: list[tuple[str, str]] = []
    total = 0
    for item in raw:
        if not isinstance(item, list) or len(item) != 2:
            return None
        location, text = item
        if not isinstance(location, str) or not isinstance(text, str):
            return None
        if len(location) > MAX_LOCATION_CHARS:
            return None
        total += len(text)
        if total > MAX_INDEX_CHARS:
            return None
        segments.append((location, text))
    return segments


class FullTextIndex:
    """Extracted-text cache for held works, persisted beside the node.

    Keyed by work ID (the content hash, so an entry can never describe
    different bytes than the ID names) plus the claimed format it was
    extracted as. In memory when the node is. Corrupt or oversized
    files load as an empty index — the worst case is re-extracting,
    never losing books — and malformed entries are dropped one by one.
    """

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path else None
        # Insertion order is eviction order (oldest first).
        self.entries: dict[str, tuple[str, list[tuple[str, str]]]] = {}
        self._dirty = False
        if self.path:
            self._load()

    def __len__(self) -> int:
        return len(self.entries)

    @property
    def total_chars(self) -> int:
        return sum(len(text) for _, segments in self.entries.values()
                   for _, text in segments)

    def _file(self) -> Path:
        assert self.path is not None
        return self.path / INDEX_FILENAME

    def _load(self) -> None:
        try:
            data = read_state_json(self._file(), MAX_INDEX_FILE_BYTES)
        except (OSError, ValueError):
            # Absent, oversized, corrupt, or nested past the parser:
            # start empty and re-extract, books unaffected.
            return
        if not isinstance(data, dict) or data.get("format") != INDEX_FORMAT:
            return
        raw_entries = data.get("entries")
        if not isinstance(raw_entries, list):
            return
        total = 0
        for item in raw_entries[:MAX_INDEX_WORKS]:
            if not isinstance(item, dict):
                continue
            work_id, fmt = item.get("work_id"), item.get("format")
            if not is_valid_work_id(work_id) or fmt not in READABLE_FORMATS:
                continue
            if work_id in self.entries:
                continue
            segments = _sane_segments(item.get("segments"))
            if segments is None:
                continue
            chars = sum(len(text) for _, text in segments)
            if total + chars > MAX_INDEX_CHARS:
                continue
            total += chars
            self.entries[work_id] = (fmt, segments)

    def get(self, work_id: str, fmt: str) -> list[tuple[str, str]] | None:
        entry = self.entries.get(work_id)
        if entry is None or entry[0] != fmt:
            return None
        return entry[1]

    def put(self, work_id: str, fmt: str,
            segments: list[tuple[str, str]]) -> None:
        """Cache one work's segments, evicting oldest entries to stay
        inside the work/character budgets. A single work larger than
        the whole budget is searched but not cached."""
        if fmt not in READABLE_FORMATS or not is_valid_work_id(work_id):
            return
        if len(segments) > MAX_SEGMENTS_PER_WORK:
            return
        chars = sum(len(text) for _, text in segments)
        if chars > MAX_INDEX_CHARS:
            return
        self.entries.pop(work_id, None)
        self.entries[work_id] = (fmt, list(segments))
        while len(self.entries) > MAX_INDEX_WORKS or \
                self.total_chars > MAX_INDEX_CHARS:
            oldest = next(iter(self.entries))
            if oldest == work_id:
                break
            del self.entries[oldest]
        self._dirty = True

    def discard(self, work_id: str) -> None:
        if self.entries.pop(work_id, None) is not None:
            self._dirty = True

    def retain(self, held_work_ids: set[str]) -> None:
        """Drop entries for works no longer held: extracted text must
        not outlive the copy it was extracted from."""
        stale = [w for w in self.entries if w not in held_work_ids]
        for work_id in stale:
            del self.entries[work_id]
        if stale:
            self._dirty = True

    def save_if_dirty(self) -> None:
        if not self.path or not self._dirty:
            return
        self.path.mkdir(parents=True, exist_ok=True)
        payload = json.dumps({
            "format": INDEX_FORMAT,
            "entries": [
                {"work_id": work_id, "format": fmt,
                 "segments": [list(segment) for segment in segments]}
                for work_id, (fmt, segments) in self.entries.items()
            ],
        }, ensure_ascii=False)
        # Write-then-replace through an exclusively created
        # temporary file (statefile.py): a crash mid-save loses at
        # most the cache, never truncates it into nonsense a later
        # load would have to guess at, and a symlink planted at a
        # predictable temporary name is never followed.
        write_state_text(self._file(), payload)
        self._dirty = False
