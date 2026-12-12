"""Full-text search inside works this shelf actually holds.

Catalog search finds a work by what a curator said about it. This
searches the words inside held TXT/MD/EPUB/PDF works, reusing the
same bounded plain-text extraction the reader uses — so a hostile
book contributes only inert words, never markup or actions, and
catalog-only works are never fetched to search them. Matching is
accent-insensitive and every query token must appear, as in catalog
search.

There is deliberately no persistent index yet: each search extracts
text again, so the scan is bounded (works, per-work size, total
extracted characters) and reports when it stopped early instead of
pretending it searched everything. A work whose bytes do not parse
as their claimed format, or fail verification, is skipped and
counted, never searched as whatever they happen to be.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .catalog import CatalogRecord
from .epub_text import EpubTextError, extract_epub_text
from .pdf_text import PdfTextError, extract_pdf_text
from .search import _fold, _tokens

MAX_QUERY_TOKENS = 16
MAX_WORKS_SCANNED = 500
MAX_WORK_BYTES = 64 * 1024 * 1024
MAX_TOTAL_TEXT_CHARS = 20_000_000
MAX_SNIPPET_CHARS = 240
READABLE_FORMATS = ("epub", "pdf", "txt", "md")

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
