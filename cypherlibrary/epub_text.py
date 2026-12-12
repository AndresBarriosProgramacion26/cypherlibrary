"""EPUB text extraction: read a held EPUB in place, as plain text.

The reader could open TXT/MD in place but handed every EPUB to a
download, even though EPUB is one of the two focus formats. This
module extracts the book's reading order (the OPF spine) as chapters
of plain-text paragraphs, so the local reader can show the book
itself. It is deliberately *not* an EPUB renderer: no layout, no
images, no links, no scripts, no external resources — the chapter
markup is parsed only to recover its text, and the reader escapes
that text like any other untrusted field. A hostile book therefore
gets no more power than a hostile title: its words are displayed,
never executed. The verified download remains the way to get the
real file for a full reader app.

The file is untrusted input, so extraction is bounded at every step:
member-count, per-chapter and total decompressed-byte caps (read
streaming, never trusting the archive's own size claims), chapter
and extracted-text caps, spine hrefs that may not escape the
archive or point outside it, and DTD entity declarations refused
per chapter (a plain ``<!DOCTYPE html>``, which legitimate chapters
carry, is stripped; an internal subset is not). One bad chapter —
oversized, unparseable, escaping, missing — is skipped with a note
and the rest of the book still reads; only a file that is not an
EPUB at all, or has no reading order, fails outright. Chapters that
are HTML rather than well-formed XHTML fall back to a text-only
HTML parse. Nothing is extracted to disk and nothing is fetched.
"""

from __future__ import annotations

import html.entities
import io
import posixpath
import re
import zipfile
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import unquote
from xml.etree import ElementTree

from .metadata import (
    EPUB_MIMETYPE,
    MAX_ZIP_MEMBERS,
    MetadataError,
    _local_name,
    _package_path,
    _parse_xml,
    _read_member,
)

MAX_CHAPTERS = 500
MAX_CHAPTER_BYTES = 2 * 1024 * 1024
MAX_TOTAL_CHAPTER_BYTES = 32 * 1024 * 1024
MAX_TEXT_CHARS = 2_000_000
MAX_CHAPTER_TITLE = 500

_READABLE_MEDIA_TYPES = {
    "application/xhtml+xml",
    "text/html",
    "application/x-dtbook+xml",
}
_READABLE_EXTENSIONS = (".xhtml", ".html", ".htm")
_SKIP_TAGS = {"script", "style", "head", "nav", "noscript", "template"}
_BLOCK_TAGS = {
    "p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "blockquote",
    "pre", "dt", "dd", "figcaption", "caption", "tr", "address",
}
_HEADING_TAGS = {"h1", "h2"}


class EpubTextError(ValueError):
    """The file's text could not be read as an EPUB at all."""


@dataclass
class EpubChapter:
    """One spine document as plain text. ``note`` explains a chapter
    that was skipped (oversized, unparseable, escaping href, …);
    such a chapter has no paragraphs, and the rest of the book
    still reads."""

    title: str
    paragraphs: list[str] = field(default_factory=list)
    note: str = ""


@dataclass
class EpubText:
    chapters: list[EpubChapter] = field(default_factory=list)
    truncated: bool = False

    @property
    def skipped(self) -> int:
        return sum(1 for chapter in self.chapters if chapter.note)


def _clean_text(value: str) -> str:
    cleaned = "".join(ch if ch.isprintable() else " " for ch in value)
    return " ".join(cleaned.split())


def _resolve_href(package: str, href: str) -> str | None:
    """Resolve a manifest href against the package document, inside
    the archive only. Returns None for anything escaping, absolute,
    or pointing outside (a scheme, a network path): a spine entry
    must never make the reader fetch or read beyond the book."""
    href = unquote(href.split("#", 1)[0].strip())
    if not href or "\\" in href or href.startswith("/"):
        return None
    if re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", href):
        return None  # http:, file:, data:, … — not inside the book
    base = posixpath.dirname(package)
    resolved = posixpath.normpath(posixpath.join(base, href))
    if resolved in (".", "..") or resolved.startswith("../"):
        return None
    return resolved


def _read_chapter(archive: zipfile.ZipFile, name: str) -> bytes | None:
    """Read one chapter member under the byte cap; None if oversized.
    Streaming read: the archive's declared sizes are not trusted."""
    try:
        with archive.open(name) as handle:
            data = handle.read(MAX_CHAPTER_BYTES + 1)
    except (KeyError, zipfile.BadZipFile, RuntimeError, OSError):
        return None
    return data if len(data) <= MAX_CHAPTER_BYTES else None


_DOCTYPE = re.compile(rb"<!DOCTYPE[^>]*>", re.IGNORECASE)
_ENTITY_REF = re.compile(r"&([A-Za-z][A-Za-z0-9]+);")
_XML_ENTITIES = {"amp", "lt", "gt", "quot", "apos"}


def _prepare_xml(data: bytes) -> bytes | None:
    """Make chapter bytes safe to XML-parse, or None to refuse them.

    Entity declarations (the expansion vector) refuse the chapter.
    A plain DOCTYPE without an internal subset — common in real
    chapters — is stripped, since nothing may be fetched for it.
    Named HTML entities (``&nbsp;`` and friends, which XHTML allows
    via its DTD) are replaced by the characters they name, except
    the five XML predefined ones, so the parser needs no DTD."""
    if b"<!ENTITY" in data.upper():
        return None
    match = _DOCTYPE.search(data)
    if match:
        if b"[" in match.group(0):
            return None  # internal subset: entity declarations live here
        data = data[:match.start()] + data[match.end():]
    text = data.decode("utf-8", errors="replace")

    def replace(entity: re.Match) -> str:
        name = entity.group(1)
        if name in _XML_ENTITIES:
            return entity.group(0)
        codepoint = html.entities.name2codepoint.get(name)
        if codepoint is None:
            return " "
        char = chr(codepoint)
        return char if char.isprintable() else " "

    return _ENTITY_REF.sub(replace, text).encode("utf-8")


def _inline_text(element: ElementTree.Element) -> str:
    parts = [element.text or ""]
    for child in element:
        if _local_name(child.tag) not in _SKIP_TAGS:
            parts.append(_inline_text(child))
        parts.append(child.tail or "")
    return "".join(parts)


def _has_block_descendant(element: ElementTree.Element) -> bool:
    return any(
        _local_name(descendant.tag) in _BLOCK_TAGS
        for descendant in element.iter()
        if descendant is not element
    )


def _paragraphs_from_xml(root: ElementTree.Element) -> list[str]:
    def collect(element: ElementTree.Element) -> list[str]:
        tag = _local_name(element.tag)
        if tag in _SKIP_TAGS:
            return []
        if tag in _BLOCK_TAGS and not _has_block_descendant(element):
            text = _clean_text(_inline_text(element))
            return [text] if text else []
        paragraphs: list[str] = []
        stray = element.text or ""
        for child in element:
            child_tag = _local_name(child.tag)
            if child_tag in _SKIP_TAGS:
                pass
            elif child_tag in _BLOCK_TAGS or _has_block_descendant(child):
                text = _clean_text(stray)
                if text:
                    paragraphs.append(text)
                stray = ""
                paragraphs.extend(collect(child))
            else:
                stray += _inline_text(child)
            stray += child.tail or ""
        text = _clean_text(stray)
        if text:
            paragraphs.append(text)
        return paragraphs

    body = next(
        (el for el in root.iter() if _local_name(el.tag) == "body"), root
    )
    return collect(body)


class _TextHTMLParser(HTMLParser):
    """Text-only fallback for chapters that are HTML, not XHTML.
    Collects block text; markup, links, and images are dropped."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.paragraphs: list[str] = []
        self.title = ""
        self._buffer: list[str] = []
        self._skip_depth = 0
        self._in_title = False

    def _flush(self) -> None:
        text = _clean_text("".join(self._buffer))
        self._buffer = []
        if text:
            self.paragraphs.append(text)

    def handle_starttag(self, tag, attrs):
        if tag in _SKIP_TAGS:
            self._skip_depth += 1
        elif tag == "title":
            self._in_title = True
        elif tag in _BLOCK_TAGS or tag in ("br", "div", "section", "article"):
            self._flush()

    def handle_endtag(self, tag):
        if tag in _SKIP_TAGS:
            self._skip_depth = max(0, self._skip_depth - 1)
        elif tag == "title":
            self._in_title = False
        elif tag in _BLOCK_TAGS or tag in ("div", "section", "article"):
            self._flush()

    def handle_data(self, data):
        if self._in_title:
            self.title += data  # <title> lives inside the skipped <head>
        elif not self._skip_depth:
            self._buffer.append(data)

    def close(self):
        super().close()
        self._flush()


def _chapter_from_bytes(data: bytes, fallback_title: str) -> EpubChapter:
    prepared = _prepare_xml(data)
    if prepared is None:
        return EpubChapter(
            title=fallback_title,
            note="chapter skipped: it declares XML entities, which are "
                 "not parsed here",
        )
    try:
        root = ElementTree.fromstring(prepared)
    except ElementTree.ParseError:
        parser = _TextHTMLParser()
        parser.feed(data.decode("utf-8", errors="replace"))
        parser.close()
        title = _clean_text(parser.title)[:MAX_CHAPTER_TITLE]
        paragraphs = parser.paragraphs
        if paragraphs and title and paragraphs[0] == title:
            paragraphs = paragraphs[1:]
        return EpubChapter(title=title or fallback_title, paragraphs=paragraphs)
    title = ""
    for element in root.iter():
        if _local_name(element.tag) in _HEADING_TAGS:
            title = _clean_text(_inline_text(element))
            if title:
                break
    if not title:
        for element in root.iter():
            if _local_name(element.tag) == "title":
                title = _clean_text(_inline_text(element))
                break
    paragraphs = _paragraphs_from_xml(root)
    title = title[:MAX_CHAPTER_TITLE]
    if paragraphs and title and paragraphs[0] == title:
        paragraphs = paragraphs[1:]  # the heading becomes the title
    return EpubChapter(title=title or fallback_title, paragraphs=paragraphs)


def extract_epub_text(data: bytes) -> EpubText:
    """Extract an EPUB's reading order as plain-text chapters.

    Raises EpubTextError only when the file is not a readable EPUB
    or states no reading order; individual bad chapters are skipped
    with a note on the chapter. Extraction is capped (chapters,
    decompressed bytes, extracted characters) and the result says
    when it was truncated."""
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as error:
        raise EpubTextError("not an EPUB (not a ZIP archive)") from error
    result = EpubText()
    total_bytes = 0
    total_chars = 0
    with archive:
        names = archive.namelist()
        if len(names) > MAX_ZIP_MEMBERS:
            raise EpubTextError(f"EPUB has more than {MAX_ZIP_MEMBERS} members")
        name_set = set(names)
        try:
            if "mimetype" in name_set:
                mimetype = _read_member(archive, "mimetype").decode(
                    "ascii", errors="replace"
                ).strip()
                if mimetype != EPUB_MIMETYPE:
                    raise EpubTextError(
                        f"mimetype member says {mimetype!r}, "
                        f"not {EPUB_MIMETYPE!r}"
                    )
            package = _package_path(archive, names)
            root = _parse_xml(_read_member(archive, package), package)
        except MetadataError as error:
            raise EpubTextError(str(error)) from error

        manifest: dict[str, tuple[str, str]] = {}
        spine: list[str] = []
        for element in root.iter():
            tag = _local_name(element.tag)
            if tag == "item" and element.get("id"):
                manifest[element.get("id", "")] = (
                    element.get("href", ""),
                    (element.get("media-type") or "").strip().lower(),
                )
            elif tag == "itemref" and element.get("idref"):
                if (element.get("linear") or "yes").strip().lower() != "no":
                    spine.append(element.get("idref", ""))
        if not spine:
            raise EpubTextError("EPUB states no reading order (empty spine)")

        for index, idref in enumerate(spine):
            fallback = f"Chapter {index + 1}"
            if len(result.chapters) >= MAX_CHAPTERS:
                result.truncated = True
                break
            entry = manifest.get(idref)
            if entry is None:
                result.chapters.append(EpubChapter(
                    title=fallback,
                    note="chapter skipped: the spine names an item the "
                         "manifest does not list",
                ))
                continue
            href, media_type = entry
            if media_type and media_type not in _READABLE_MEDIA_TYPES:
                continue  # navigation, NCX, and other non-reading items
            if not media_type and not href.lower().split("#")[0].endswith(
                _READABLE_EXTENSIONS
            ):
                continue
            resolved = _resolve_href(package, href)
            if resolved is None or resolved not in name_set:
                result.chapters.append(EpubChapter(
                    title=fallback,
                    note="chapter skipped: its address does not point "
                         "inside this EPUB",
                ))
                continue
            if total_bytes > MAX_TOTAL_CHAPTER_BYTES:
                result.truncated = True
                break
            raw = _read_chapter(archive, resolved)
            if raw is None:
                result.chapters.append(EpubChapter(
                    title=fallback,
                    note="chapter skipped: unreadable or larger than "
                         f"{MAX_CHAPTER_BYTES} bytes",
                ))
                continue
            total_bytes += len(raw)
            chapter = _chapter_from_bytes(raw, fallback)
            kept: list[str] = []
            for paragraph in chapter.paragraphs:
                room = MAX_TEXT_CHARS - total_chars
                if room <= 0:
                    result.truncated = True
                    break
                if len(paragraph) > room:
                    kept.append(paragraph[:room])
                    total_chars += room
                    result.truncated = True
                    break
                kept.append(paragraph)
                total_chars += len(paragraph)
            chapter.paragraphs = kept
            result.chapters.append(chapter)
            if result.truncated:
                break
    if not result.chapters:
        raise EpubTextError("EPUB reading order lists no readable chapters")
    return result
