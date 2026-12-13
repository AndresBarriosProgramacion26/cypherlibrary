"""EPUB text extraction: read a held EPUB in place, as plain text.

The reader could open TXT/MD in place but handed every EPUB to a
download, even though EPUB is one of the two focus formats. This
module extracts the book's reading order (the OPF spine) as chapters
of plain-text paragraphs, so the local reader can show the book
itself, plus references to the images its chapters embed,
kept in the chapter flow where the markup places them
(PNG/JPEG/GIF/WebP members of the archive, and SVG — a member or
drawn inline in a chapter — only after strict allowlist sanitizing — script, event handlers,
foreign content, animation, and every external reference are
stripped and the document is rebuilt from vetted elements, since
raw SVG can carry script; never anything outside the book), and the
book's internal links (footnotes, cross-references) resolved to
the chapter they point at. It is
deliberately *not* an EPUB renderer: no layout, no scripts, no
external resources — a link that points outside the book, or at a
file the reading order does not include, is kept as plain text and
never becomes clickable. The chapter markup is parsed only
to recover its text, image references, and internal link targets,
the reader escapes that
text like any other untrusted field, raster image bytes are served
only after their magic bytes match the type the book claims, and
an SVG is served only as the sanitized rebuild, never as the
book's own bytes. A
hostile book therefore gets no more power than a hostile title:
its words and pictures are displayed, never executed. The verified
download remains the way to get the real file for a full reader app.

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

import copy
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
MAX_IMAGES = 200
MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_IMAGE_ALT = 500
MAX_LINKS = 5_000
MAX_LINK_HREF = 2_048

# Image types the reader will show. For raster types, extension,
# manifest media type, and the bytes' own magic must all agree
# before serving. SVG is XML that can carry script and external
# references, so it is served only after ``_sanitize_svg`` rebuilds
# it from an allowlist of drawing elements and attributes.
_IMAGE_MEDIA_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".svg": "image/svg+xml",
}
MAX_SVG_BYTES = 2 * 1024 * 1024
MAX_SVG_ELEMENTS = 10_000
MAX_SVG_DEPTH = 64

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
class EpubImage:
    """One image a chapter embeds, resolved inside the
    archive. ``index`` is its position in the book (the reader's
    ``/image/<work>/<index>`` address — an index, never a path, so
    a request cannot name an arbitrary archive member). ``alt`` is
    the book's own alternative text, untrusted like its title."""

    index: int
    path: str
    alt: str = ""
    media_type: str = ""
    # An SVG drawn inline in a chapter has no archive member: its
    # already-sanitized rebuild rides here and ``path`` is empty.
    # The book's own inline markup is never kept.
    inline_svg: bytes | None = None


@dataclass
class EpubLink:
    """One run of link text inside a paragraph. ``chapter`` is the
    index of the chapter the link points at, resolved and vetted by
    ``extract_epub_text`` — the only target the reader may render
    as clickable. It is None when the link points outside the book
    (an external address, a scheme, an escaping path) or at a file
    the reading order does not include; such a link reads as plain
    text. ``href`` is the raw reference during parsing and is
    cleared once vetted, so nothing downstream can render it."""

    text: str
    href: str = ""
    chapter: int | None = None


_PARAGRAPH_KINDS = {
    "p", "h1", "h2", "h3", "h4", "h5", "h6",
    "li", "blockquote", "pre",
}


class EpubParagraph(str):
    """A paragraph's plain text — a real ``str``, so search, the
    text cap, and equality with plain text work as before — carrying
    ``segments``: the same text split into plain runs and
    :class:`EpubLink` runs, in order, for the reader to render
    internal links where the book places them, and ``kind``: the
    block the book placed it in (``p``, a heading level, ``li``,
    ``blockquote``, ``pre``), so the reader can show the book's own
    structure — headings, lists, quotations — instead of flattening
    every block into the same paragraph. The kind is one of a fixed
    allowlist, never markup copied from the book."""

    segments: list
    kind: str

    def __new__(cls, text: str, segments: list | None = None,
                kind: str = "p"):
        paragraph = super().__new__(cls, text)
        paragraph.segments = segments if segments is not None else [text]
        paragraph.kind = kind if kind in _PARAGRAPH_KINDS else "p"
        return paragraph


@dataclass
class EpubChapter:
    """One spine document as plain text. ``note`` explains a chapter
    that was skipped (oversized, unparseable, escaping href, …);
    such a chapter has no paragraphs, and the rest of the book
    still reads.

    ``blocks`` is the chapter in reading order: paragraph strings
    and :class:`EpubImage` objects interleaved where the chapter
    markup places them (an image inside a paragraph splits that
    paragraph at that point). ``paragraphs`` and ``images`` are the
    same content split by kind, for full-text search and image
    addressing; the images in ``blocks`` are the very objects in
    ``images``, with the same indexes. Only images placed in the
    reading flow are listed — one inside skipped markup (a script,
    a nav, the head) is neither shown nor counted."""

    title: str
    paragraphs: list[str] = field(default_factory=list)
    note: str = ""
    images: list[EpubImage] = field(default_factory=list)
    blocks: list[str | EpubImage] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.blocks and (self.paragraphs or self.images):
            # Constructed by hand from the split fields: the flow
            # is the paragraphs, then the images, as chapters read
            # before blocks existed.
            self.blocks = [*self.paragraphs, *self.images]


@dataclass
class EpubText:
    chapters: list[EpubChapter] = field(default_factory=list)
    truncated: bool = False

    @property
    def images(self) -> list[EpubImage]:
        return [image for chapter in self.chapters
                for image in chapter.images]

    @property
    def skipped(self) -> int:
        return sum(1 for chapter in self.chapters if chapter.note)


def _clean_text(value: str) -> str:
    cleaned = "".join(ch if ch.isprintable() else " " for ch in value)
    return " ".join(cleaned.split())


def _resolve_relative(base_dir: str, href: str) -> str | None:
    """Resolve ``href`` against a directory inside the archive.
    Returns None for anything escaping, absolute, or pointing
    outside (a scheme, a network path): a spine entry or an image
    reference must never make the reader fetch or read beyond the
    book."""
    href = unquote(href.split("#", 1)[0].strip())
    if not href or "\\" in href or href.startswith("/"):
        return None
    if re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", href):
        return None  # http:, file:, data:, … — not inside the book
    resolved = posixpath.normpath(posixpath.join(base_dir, href))
    if resolved in (".", "..") or resolved.startswith("../"):
        return None
    return resolved


def _resolve_href(package: str, href: str) -> str | None:
    """Resolve a manifest href against the package document."""
    return _resolve_relative(posixpath.dirname(package), href)


def _read_chapter(archive: zipfile.ZipFile, name: str) -> bytes | None:
    """Read one chapter member under the byte cap; None if oversized.
    Streaming read: the archive's declared sizes are not trusted."""
    try:
        with archive.open(name) as handle:
            data = handle.read(MAX_CHAPTER_BYTES + 1)
    except (KeyError, zipfile.BadZipFile, zipfile.LargeZipFile,
                RuntimeError, OSError, EOFError, NotImplementedError):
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


def _raw_image(element: ElementTree.Element) -> EpubImage | None:
    """The unvetted image reference an ``img``/SVG ``image`` element
    carries, or None when it names nothing. An SVG ``image`` pointing
    at a raster member (the usual cover shape) counts; the SVG
    document itself never does. ``extract_epub_text`` resolves and
    vets the reference against the archive and manifest."""
    tag = _local_name(element.tag)
    if tag == "img":
        src = element.get("src") or ""
    elif tag == "image":
        src = (element.get("href")
               or element.get("{http://www.w3.org/1999/xlink}href")
               or "")
    else:
        return None
    if not src:
        return None
    alt = element.get("alt") or element.get("title") or ""
    return EpubImage(-1, src, _clean_text(alt)[:MAX_IMAGE_ALT])


_SVG_DRAWING = {
    "path", "rect", "circle", "ellipse", "line", "polyline",
    "polygon", "text", "use", "symbol",
}


def _raw_inline_svg(element: ElementTree.Element) -> EpubImage | None:
    """An inline ``<svg>`` drawing in a chapter as an image in the
    flow, or None when it is not one. An ``<svg>`` wrapping an
    ``<image>`` is the cover shape — the raster it points at is the
    picture, handled by the ordinary image flow — so it is not
    inlined (the sanitizer would drop the raster and serve a blank).
    A drawing with no drawing element, or one the sanitizer refuses
    whole (past its caps), shows nothing rather than its words as a
    paragraph. Only the sanitized rebuild is kept."""
    tags = {_svg_local(descendant.tag) for descendant in element.iter()}
    if "image" in tags or not tags & _SVG_DRAWING:
        return None
    detached = copy.deepcopy(element)
    detached.tail = None  # the words after the drawing are the chapter's
    try:
        raw = ElementTree.tostring(detached, encoding="utf-8")
    except (ValueError, TypeError):
        return None
    if len(raw) > MAX_SVG_BYTES:
        return None
    clean = _sanitize_svg(raw)
    if clean is None:
        return None
    alt = element.get("aria-label") or element.get("title") or ""
    if not alt:
        for child in element:
            if _svg_local(child.tag) in ("title", "desc"):
                alt = _inline_text(child)
                break
    return EpubImage(-1, "", _clean_text(alt)[:MAX_IMAGE_ALT],
                     "image/svg+xml", clean)


# A chapter flow under construction: raw (uncleaned) text runs, raw
# link runs, and raw image references, in document order. Adjacent
# runs of the same kind merge so inline markup (<em>, <span>, …)
# never splits a paragraph; only an image, a link boundary, or a
# block boundary does.
_FlowBuffer = list  # list[str | EpubLink | EpubImage], text uncleaned


def _append_text(
    buffer: _FlowBuffer, raw: str, href: str | None = None
) -> None:
    if not raw:
        return
    if href is None:
        if buffer and isinstance(buffer[-1], str):
            buffer[-1] += raw
        else:
            buffer.append(raw)
    elif (buffer and isinstance(buffer[-1], EpubLink)
          and buffer[-1].href == href):
        buffer[-1].text += raw
    else:
        buffer.append(EpubLink(raw, href))


def _paragraph_from_runs(runs: list, kind: str = "p") -> EpubParagraph | None:
    """One paragraph from raw (text, href-or-None) runs, or None
    when the runs hold no words. The paragraph's plain text is the
    runs cleaned together, exactly as before links existed; the
    segments are the same words split at link boundaries, with the
    separating space as its own plain run (so a link's own text
    never carries the spaces around it)."""
    text = _clean_text("".join(raw for raw, _ in runs))
    if not text:
        return None
    segments: list = []
    previous_raw = ""
    for raw, href in runs:
        cleaned = _clean_text(raw)
        if not cleaned:
            previous_raw = raw or previous_raw
            continue
        if segments and (raw[:1].isspace()
                         or previous_raw[-1:].isspace()):
            last = segments[-1]
            last_text = last.text if isinstance(last, EpubLink) else last
            if not last_text.endswith(" "):
                segments.append(" ")
        if href is None:
            if segments and isinstance(segments[-1], str):
                segments[-1] += cleaned
            else:
                segments.append(cleaned)
        else:
            segments.append(EpubLink(cleaned, href))
        previous_raw = raw
    return EpubParagraph(text, segments, kind)


def _resolve_kind(tag: str, context: str) -> str:
    """The block kind a block element's words carry. A plain
    paragraph inside a list item or quotation is that item or
    quotation; a heading, item, quotation, or preformatted block
    keeps its own kind wherever it sits; every other block tag
    (caption, definition, table row, …) reads as a paragraph."""
    if tag in _PARAGRAPH_KINDS and tag != "p":
        return tag
    return context if context in ("li", "blockquote") else "p"


def _flush_flow(buffer: _FlowBuffer, out: list, kind: str = "p") -> None:
    runs: list = []

    def flush_runs() -> None:
        paragraph = _paragraph_from_runs(runs, kind)
        if paragraph is not None:
            out.append(paragraph)
        runs.clear()

    for item in buffer:
        if isinstance(item, str):
            runs.append((item, None))
        elif isinstance(item, EpubLink):
            runs.append((item.text, item.href))
        else:
            flush_runs()
            out.append(item)
    flush_runs()
    buffer.clear()


def _link_href(element: ElementTree.Element) -> str | None:
    """The raw reference an ``a`` element carries, or None. Length
    is capped here; where it points is vetted later, against the
    whole reading order, in ``extract_epub_text``."""
    href = (element.get("href") or "").strip()
    if not href or len(href) > MAX_LINK_HREF:
        return None
    return href


def _inline_flow(
    element: ElementTree.Element,
    buffer: _FlowBuffer,
    href: str | None = None,
) -> None:
    """Append an inline element's text, links, and images to
    ``buffer`` in document order. The element has no block
    descendant (the caller checked), so everything inside is
    inline: words, emphasis, links, and images wherever they sit —
    directly, in a link, in a figure/div, or in an SVG cover
    wrapper. Text inside an ``a`` element is recorded as a link
    run; an image inside a link stays an image, splitting the
    paragraph there as any image does."""
    if _local_name(element.tag) == "a":
        href = _link_href(element) or href
    _append_text(buffer, element.text or "", href)
    for child in element:
        tag = _local_name(child.tag)
        if tag in _SKIP_TAGS:
            pass
        elif tag in ("img", "image"):
            image = _raw_image(child)
            if image is not None:
                buffer.append(image)
        elif tag == "svg":
            image = _raw_inline_svg(child)
            if image is not None:
                buffer.append(image)
            elif any(_local_name(d.tag) == "image"
                     for d in child.iter()):
                _inline_flow(child, buffer, href)  # cover wrapper
            # else: a refused/empty drawing shows nothing
        else:
            _inline_flow(child, buffer, href)
        _append_text(buffer, child.tail or "", href)


def _blocks_from_xml(root: ElementTree.Element) -> list:
    def collect(element: ElementTree.Element, context: str = "p") -> list:
        tag = _local_name(element.tag)
        if tag in _SKIP_TAGS:
            return []
        if tag in _BLOCK_TAGS and not _has_block_descendant(element):
            buffer: _FlowBuffer = []
            _inline_flow(element, buffer)
            blocks: list = []
            _flush_flow(buffer, blocks, _resolve_kind(tag, context))
            return blocks
        # A container that is itself a list item or quotation lends
        # its kind to the paragraphs and loose words inside it.
        context = _resolve_kind(tag, context)
        blocks = []
        buffer = []
        _append_text(buffer, element.text or "")
        for child in element:
            child_tag = _local_name(child.tag)
            if child_tag in _SKIP_TAGS:
                pass
            elif child_tag in _BLOCK_TAGS or _has_block_descendant(child):
                _flush_flow(buffer, blocks, context)
                blocks.extend(collect(child, context))
            elif child_tag in ("img", "image"):
                image = _raw_image(child)
                if image is not None:
                    buffer.append(image)
            elif child_tag == "svg":
                image = _raw_inline_svg(child)
                if image is not None:
                    buffer.append(image)
                elif any(_local_name(d.tag) == "image"
                         for d in child.iter()):
                    _inline_flow(child, buffer)  # cover wrapper
            else:
                _inline_flow(child, buffer)
            _append_text(buffer, child.tail or "")
        _flush_flow(buffer, blocks, context)
        return blocks

    body = next(
        (el for el in root.iter() if _local_name(el.tag) == "body"), root
    )
    return collect(body)


def _drop_title_heading(
    title: str, blocks: list
) -> list:
    """The heading that became the chapter title is not repeated as
    the first paragraph: drop the first text block when it is the
    title. An image placed before or inside that heading stays."""
    if not title:
        return blocks
    for position, block in enumerate(blocks):
        if isinstance(block, str):
            if block == title:
                return blocks[:position] + blocks[position + 1:]
            return blocks
    return blocks


# HTML parsing lowercases tag and attribute names; SVG names are
# camelCase and the sanitizer's allowlist is case-sensitive, so an
# inline drawing captured from an HTML chapter gets its names back.
_HTML_SVG_TAGS = {
    "lineargradient": "linearGradient",
    "radialgradient": "radialGradient",
    "clippath": "clipPath",
    "textpath": "textPath",
    "foreignobject": "foreignObject",
}
_HTML_SVG_ATTRS = {
    "viewbox": "viewBox",
    "preserveaspectratio": "preserveAspectRatio",
    "gradientunits": "gradientUnits",
    "gradienttransform": "gradientTransform",
    "patternunits": "patternUnits",
    "patterntransform": "patternTransform",
    "patterncontentunits": "patternContentUnits",
    "markerunits": "markerUnits",
    "markerwidth": "markerWidth",
    "markerheight": "markerHeight",
    "refx": "refX", "refy": "refY",
    "clippathunits": "clipPathUnits",
    "maskunits": "maskUnits",
    "maskcontentunits": "maskContentUnits",
    "pathlength": "pathLength",
    "textlength": "textLength",
    "basefrequency": "baseFrequency",
    "numoctaves": "numOctaves",
    "kernelmatrix": "kernelMatrix",
    "kernelunitlength": "kernelUnitLength",
    "preservealpha": "preserveAlpha",
    "surfacescale": "surfaceScale",
    "diffuseconstant": "diffuseConstant",
    "specularconstant": "specularConstant",
    "specularexponent": "specularExponent",
    "limitingconeangle": "limitingConeAngle",
    "pointsatx": "pointsAtX", "pointsaty": "pointsAtY",
    "pointsatz": "pointsAtZ",
    "stddeviation": "stdDeviation",
    "stitchtiles": "stitchTiles",
    "xchannelselector": "xChannelSelector",
    "ychannelselector": "yChannelSelector",
}


class _TextHTMLParser(HTMLParser):
    """Text fallback for chapters that are HTML, not XHTML.
    Collects block text, link runs, and raw image references in
    document order (``blocks``: an image inside a paragraph splits
    it there, as in the XML path); other markup is dropped. An
    inline ``<svg>`` drawing is captured as a tree and handed to
    the same sanitized-rebuild path as the XML chapters, so a
    sloppy-HTML chapter shows its diagrams too — and the drawing's
    words never leak into the paragraphs."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.paragraphs: list[str] = []
        self.images: list[EpubImage] = []
        self.blocks: list = []
        self.title = ""
        self._buffer: list = []  # raw (text, href-or-None) runs
        self._link_stack: list = []
        self._skip_depth = 0
        self._in_title = False
        self._svg_stack: list = []  # elements of the drawing being read
        self._svg_root = None
        self._svg_discard = False  # drawing inside skipped markup
        self._svg_refused = False  # past the element cap: show nothing
        self._svg_count = 0
        self._block_stack: list = []  # open block tags, outermost first

    def _effective_kind(self) -> str:
        kind = "p"
        for tag in self._block_stack:
            kind = _resolve_kind(tag, kind)
        return kind

    def _flush(self) -> None:
        paragraph = _paragraph_from_runs(
            self._buffer, self._effective_kind())
        self._buffer = []
        if paragraph is not None:
            self.paragraphs.append(paragraph)
            self.blocks.append(paragraph)

    def _svg_element(self, tag, attrs):
        element = ElementTree.Element(_HTML_SVG_TAGS.get(tag, tag))
        for name, value in attrs:
            if name == "xlink:href":
                name = "{http://www.w3.org/1999/xlink}href"
            elif ":" in name or not name.replace("-", "").isalnum():
                continue  # a name the rebuild could not carry safely
            else:
                name = _HTML_SVG_ATTRS.get(name, name)
            element.set(name, value or "")
        return element

    def _finish_svg(self) -> None:
        root, self._svg_stack, self._svg_root = self._svg_root, [], None
        discard, refused = self._svg_discard, self._svg_refused
        self._svg_discard = self._svg_refused = False
        if discard or refused:
            return
        image = _raw_inline_svg(root)
        if image is not None:
            self._flush()
            self.images.append(image)
            self.blocks.append(image)
            return
        # Cover shape (<svg><image .../></svg>): the raster it
        # points at is the picture, as in the XML path.
        for descendant in root.iter():
            if _svg_local(descendant.tag) == "image":
                raster = _raw_image(descendant)
                if raster is not None:
                    self._flush()
                    self.images.append(raster)
                    self.blocks.append(raster)

    def handle_starttag(self, tag, attrs):
        if self._svg_stack:
            if len(self._svg_stack) > MAX_SVG_DEPTH:
                self._svg_refused = True
            self._svg_count += 1
            if self._svg_count > MAX_SVG_ELEMENTS:
                self._svg_refused = True
            element = self._svg_element(tag, attrs)
            if not self._svg_refused:
                self._svg_stack[-1].append(element)
            self._svg_stack.append(element)
            return
        if tag == "svg":
            self._svg_discard = bool(self._skip_depth)
            self._svg_refused = False
            self._svg_count = 1
            self._svg_root = self._svg_element(tag, attrs)
            self._svg_stack = [self._svg_root]
        elif tag == "a" and not self._skip_depth:
            href = (dict(attrs).get("href") or "").strip()
            self._link_stack.append(
                href if href and len(href) <= MAX_LINK_HREF else None)
        elif tag in ("img", "image") and not self._skip_depth:
            values = dict(attrs)
            src = (values.get("src") or values.get("href")
                   or values.get("xlink:href") or "")
            if src:
                self._flush()
                alt = values.get("alt") or values.get("title") or ""
                image = EpubImage(
                    -1, src, _clean_text(alt)[:MAX_IMAGE_ALT])
                self.images.append(image)
                self.blocks.append(image)
        elif tag in _SKIP_TAGS:
            self._skip_depth += 1
        elif tag == "title":
            self._in_title = True
        elif tag in _BLOCK_TAGS and not self._skip_depth:
            # A new item or paragraph closes an unclosed one of the
            # same kind, as browsers read sloppy HTML lists.
            if (tag in ("li", "p") and self._block_stack
                    and self._block_stack[-1] == tag):
                self._flush()
                self._block_stack.pop()
            self._flush()
            self._block_stack.append(tag)
        elif tag in ("br", "div", "section", "article", "ul", "ol"):
            self._flush()

    def handle_endtag(self, tag):
        if self._svg_stack:
            wanted = _HTML_SVG_TAGS.get(tag, tag)
            for position in range(len(self._svg_stack) - 1, -1, -1):
                if self._svg_stack[position].tag == wanted:
                    del self._svg_stack[position:]
                    break
            if not self._svg_stack:
                self._finish_svg()
            return
        if tag == "a":
            if self._link_stack:
                self._link_stack.pop()
        elif tag in _SKIP_TAGS:
            self._skip_depth = max(0, self._skip_depth - 1)
        elif tag == "title":
            self._in_title = False
        elif tag in _BLOCK_TAGS and not self._skip_depth:
            self._flush()
            for position in range(len(self._block_stack) - 1, -1, -1):
                if self._block_stack[position] == tag:
                    del self._block_stack[position:]
                    break
        elif tag in ("ul", "ol") and not self._skip_depth:
            # The list ends any item it left unclosed.
            self._flush()
            for position in range(len(self._block_stack) - 1, -1, -1):
                if self._block_stack[position] == "li":
                    del self._block_stack[position:]
                    break
        elif tag in ("div", "section", "article"):
            self._flush()

    def handle_data(self, data):
        if self._svg_stack:
            if not self._svg_refused:
                current = self._svg_stack[-1]
                if len(current):
                    last = current[-1]
                    last.tail = (last.tail or "") + data
                else:
                    current.text = (current.text or "") + data
        elif self._in_title:
            self.title += data  # <title> lives inside the skipped <head>
        elif not self._skip_depth:
            href = self._link_stack[-1] if self._link_stack else None
            self._buffer.append((data, href))

    def close(self):
        super().close()
        if self._svg_stack:  # a drawing the chapter never closed
            self._svg_stack = []
            self._finish_svg()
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
        blocks = _drop_title_heading(title, parser.blocks)
        return EpubChapter(
            title=title or fallback_title,
            paragraphs=[b for b in blocks if isinstance(b, str)],
            images=[b for b in blocks if isinstance(b, EpubImage)],
            blocks=blocks,
        )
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
    title = title[:MAX_CHAPTER_TITLE]
    # The heading becomes the title, so it leaves the flow too.
    # Image references in the flow are still raw here;
    # extract_epub_text resolves and vets them against the archive
    # and manifest, and a dropped one vanishes from the flow.
    blocks = _drop_title_heading(title, _blocks_from_xml(root))
    return EpubChapter(
        title=title or fallback_title,
        paragraphs=[b for b in blocks if isinstance(b, str)],
        images=[b for b in blocks if isinstance(b, EpubImage)],
        blocks=blocks)


def extract_epub_text(data: bytes) -> EpubText:
    """Extract an EPUB's reading order as plain-text chapters.

    Raises EpubTextError only when the file is not a readable EPUB
    or states no reading order; individual bad chapters are skipped
    with a note on the chapter. Extraction is capped (chapters,
    decompressed bytes, extracted characters) and the result says
    when it was truncated."""
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except (zipfile.BadZipFile, zipfile.LargeZipFile,
                EOFError, NotImplementedError) as error:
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

        # Archive path -> manifest media type, for vetting the images
        # chapters embed: the manifest must not call a member one
        # type while its name claims another.
        manifest_media: dict[str, str] = {}
        for href, media_type in manifest.values():
            resolved = _resolve_href(package, href)
            if resolved is not None:
                manifest_media.setdefault(resolved, media_type)
        image_count = 0
        chapter_paths: list = []  # archive path per chapter, or None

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
                chapter_paths.append(None)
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
                chapter_paths.append(None)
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
                chapter_paths.append(resolved)
                continue
            total_bytes += len(raw)
            chapter = _chapter_from_bytes(raw, fallback)
            # The text cap cuts the flow, not just the paragraph
            # list: no text beyond the cap stays, and an image
            # placed after the first text that does not fit goes
            # with it (it belongs to the part of the book that was
            # cut). An image before that text is kept even when the
            # cap is already exactly full — images cost no
            # characters, and it sits inside the part that reads.
            kept: list = []
            for block in chapter.blocks:
                if not isinstance(block, str):
                    kept.append(block)
                    continue
                room = MAX_TEXT_CHARS - total_chars
                if room <= 0:
                    result.truncated = True
                    break
                if len(block) > room:
                    kept.append(block[:room])
                    total_chars += room
                    result.truncated = True
                    break
                kept.append(block)
                total_chars += len(block)
            chapter.blocks = kept
            chapter.paragraphs = [
                b for b in kept if isinstance(b, str)]
            # Vet the flow's raw image references: inside the
            # archive, a member that exists, an image extension the
            # manifest does not contradict. Anything else — external
            # address, escaping path, missing member, or past
            # the image cap — is dropped from the flow and the image
            # list alike, never fetched and never shown; the text
            # around it keeps its order. A vetted image in the flow
            # is the same object, with the same index, as in
            # ``chapter.images``.
            vetted: list[EpubImage] = []
            vetted_by_raw: dict[int, EpubImage] = {}
            chapter_dir = posixpath.dirname(resolved)
            for image in (b for b in kept if isinstance(b, EpubImage)):
                if image_count >= MAX_IMAGES:
                    result.truncated = True
                    break
                if image.inline_svg is not None:
                    vetted_image = EpubImage(
                        image_count, "", image.alt, "image/svg+xml",
                        image.inline_svg)
                    vetted.append(vetted_image)
                    vetted_by_raw[id(image)] = vetted_image
                    image_count += 1
                    continue
                target = _resolve_relative(chapter_dir, image.path)
                if target is None or target not in name_set:
                    continue
                media_type = _IMAGE_MEDIA_TYPES.get(
                    posixpath.splitext(target)[1].lower())
                if media_type is None:
                    continue
                declared = manifest_media.get(target, "")
                if declared and declared != media_type:
                    continue
                vetted_image = EpubImage(
                    image_count, target, image.alt, media_type)
                vetted.append(vetted_image)
                vetted_by_raw[id(image)] = vetted_image
                image_count += 1
            chapter.images = vetted
            chapter.blocks = [
                b if isinstance(b, str) else vetted_by_raw[id(b)]
                for b in kept
                if isinstance(b, str) or id(b) in vetted_by_raw
            ]
            result.chapters.append(chapter)
            chapter_paths.append(resolved)
            if result.truncated:
                break
    # Vet the chapters' raw link references against the whole
    # reading order, now that every chapter's place in it is known
    # (a footnote in chapter 1 may point at chapter 9). A link
    # becomes clickable only when it resolves, inside the archive,
    # to a file that is itself a chapter here — a fragment-only
    # reference points at its own chapter. Anything else (external
    # address, scheme, escaping path, a file outside the reading
    # order, past the link cap) keeps its words and loses its
    # click. The raw href is cleared either way.
    chapter_by_path: dict = {}
    for position, path in enumerate(chapter_paths):
        if path is not None:
            chapter_by_path.setdefault(path, position)
    link_count = 0
    for position, chapter in enumerate(result.chapters):
        path = chapter_paths[position]
        for block in chapter.blocks:
            if not isinstance(block, EpubParagraph):
                continue
            for segment in block.segments:
                if not isinstance(segment, EpubLink):
                    continue
                href, segment.href = segment.href, ""
                if link_count >= MAX_LINKS:
                    result.truncated = True
                    continue
                link_count += 1
                if href.startswith("#"):
                    segment.chapter = position
                elif path is not None:
                    target = _resolve_relative(
                        posixpath.dirname(path), href)
                    if target is not None:
                        segment.chapter = chapter_by_path.get(target)
    if not result.chapters:
        raise EpubTextError("EPUB reading order lists no readable chapters")
    return result


# --- SVG sanitizing -------------------------------------------------
# An SVG cover or diagram is common in real EPUBs, but raw SVG is a
# document: script, event handlers, <foreignObject> HTML, SMIL
# animation, and external references (images, stylesheets, fonts)
# all ride along. The reader therefore never serves a book's SVG
# bytes. It rebuilds the picture from an allowlist of drawing
# elements and presentation attributes, drops everything else
# (links are unwrapped, keeping their drawing), and refuses the
# image outright when the member is not a bounded SVG document.
# References survive only as same-document fragments (``url(#id)``,
# ``<use href="#id">``), so the rebuilt picture can fetch nothing.

_SVG_NS = "http://www.w3.org/2000/svg"
_SVG_ELEMENTS = {
    "svg", "g", "defs", "symbol", "use", "path", "rect", "circle",
    "ellipse", "line", "polyline", "polygon", "text", "tspan",
    "title", "desc", "style", "marker", "clipPath", "mask",
    "pattern", "linearGradient", "radialGradient", "stop",
}
_SVG_ATTRIBUTES = {
    "id", "class", "style", "transform", "opacity", "display",
    "visibility", "overflow", "color", "fill", "fill-opacity",
    "fill-rule", "stroke", "stroke-width", "stroke-opacity",
    "stroke-linecap", "stroke-linejoin", "stroke-miterlimit",
    "stroke-dasharray", "stroke-dashoffset", "clip-rule",
    "clip-path", "mask", "marker", "marker-start", "marker-mid",
    "marker-end", "shape-rendering", "text-rendering",
    "paint-order", "vector-effect", "x", "y", "dx", "dy", "rotate",
    "width", "height", "viewBox", "preserveAspectRatio", "cx", "cy",
    "r", "rx", "ry", "x1", "y1", "x2", "y2", "points", "d",
    "pathLength", "font-family", "font-size", "font-weight",
    "font-style", "text-anchor", "letter-spacing", "word-spacing",
    "dominant-baseline", "alignment-baseline", "baseline-shift",
    "text-decoration", "offset", "stop-color", "stop-opacity",
    "gradientUnits", "gradientTransform", "spreadMethod", "fx",
    "fy", "fr", "patternUnits", "patternTransform",
    "patternContentUnits", "markerUnits", "markerWidth",
    "markerHeight", "refX", "refY", "orient", "clipPathUnits",
    "maskUnits", "maskContentUnits", "mask-type",
}
_FRAGMENT_URL = re.compile(r"url\(\s*['\"]?#[^)'\"\s]+['\"]?\s*\)")
_CSS_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)


def _svg_local(tag: object) -> str:
    """Case-preserving local name (SVG names are camelCase, unlike
    the lowercased names chapter parsing compares)."""
    if not isinstance(tag, str):
        return ""
    return tag.rsplit("}", 1)[-1]


def _css_is_inert(css: str) -> bool:
    """True when CSS can neither fetch nor script: no at-rules
    (``@import``/``@font-face`` fetch), no legacy script vectors,
    and every ``url(...)`` a same-document fragment."""
    lowered = css.lower()
    if "@" in css or "expression(" in lowered \
            or "javascript:" in lowered or "behavior" in lowered \
            or "-moz-binding" in lowered or "</" in css:
        return False
    return lowered.count("url(") == len(_FRAGMENT_URL.findall(css))


def _svg_attribute_ok(name: str, value: str) -> bool:
    if len(value) > 262_144 or any(
            ord(ch) < 0x20 and ch not in "\t\n\r" for ch in value):
        return False
    if name == "style":
        return _css_is_inert(_CSS_COMMENT.sub("", value))
    lowered = value.lower()
    if "javascript:" in lowered or "expression(" in lowered:
        return False
    return lowered.count("url(") == len(_FRAGMENT_URL.findall(value))


def _sanitize_svg(data: bytes) -> bytes | None:
    """The book's SVG rebuilt from vetted drawing markup, or None
    when the member is not a bounded SVG document at all."""
    if not data or len(data) > MAX_SVG_BYTES:
        return None
    prepared = _prepare_xml(data)
    if prepared is None:
        return None
    try:
        root = ElementTree.fromstring(prepared)
    except ElementTree.ParseError:
        return None
    if _svg_local(root.tag) != "svg":
        return None
    count = [0]

    class _TooBig(Exception):
        pass

    def rebuild(element, depth: int):
        """A vetted copy of ``element``, a list of vetted children
        for an unwrapped link, or None when dropped whole. Past
        the element/depth caps the whole image is refused rather
        than silently truncated."""
        count[0] += 1
        if count[0] > MAX_SVG_ELEMENTS or depth > MAX_SVG_DEPTH:
            raise _TooBig
        tag = _svg_local(element.tag)
        if tag == "a":
            children = []
            for child in element:
                kept = rebuild(child, depth + 1)
                if isinstance(kept, list):
                    children.extend(kept)
                elif kept is not None:
                    children.append(kept)
            return children
        if tag not in _SVG_ELEMENTS:
            return None
        clean = ElementTree.Element(f"{{{_SVG_NS}}}{tag}")
        for raw_name, value in element.attrib.items():
            name = _svg_local(raw_name)
            if name == "href":
                # Only <use> may reference, and only inside this
                # document; an external use would fetch a file.
                if tag == "use" and re.fullmatch(r"#[^\s\"'<>]+", value):
                    clean.set("href", value)
                continue
            if name == "style":
                # Keep the inert declarations, drop only the ones
                # that would fetch or script.
                kept = [decl.strip() for decl in
                        _CSS_COMMENT.sub("", value).split(";")
                        if decl.strip() and _css_is_inert(decl)]
                if kept:
                    clean.set(name, "; ".join(kept))
                continue
            if name in _SVG_ATTRIBUTES and _svg_attribute_ok(name, value):
                clean.set(name, value)
        if tag == "style":
            css = _CSS_COMMENT.sub("", element.text or "")
            if not _css_is_inert(css):
                return None
            clean.text = css
            return clean
        clean.text = element.text
        for child in element:
            kept = rebuild(child, depth + 1)
            if isinstance(kept, list):
                for node in kept:
                    clean.append(node)
            elif kept is not None:
                clean.append(kept)
            # A dropped child's tail text belongs to the parent
            # flow (words after a dropped element still read).
            if child.tail and len(clean):
                last = clean[-1]
                last.tail = (last.tail or "") + child.tail
            elif child.tail:
                clean.text = (clean.text or "") + child.tail
        return clean

    try:
        clean_root = rebuild(root, 0)
    except _TooBig:
        return None
    if not isinstance(clean_root, ElementTree.Element):
        return None
    ElementTree.register_namespace("", _SVG_NS)
    return ElementTree.tostring(
        clean_root, encoding="utf-8", xml_declaration=True)


def _sniff_image(data: bytes) -> str:
    """The raster type ``data``'s magic bytes prove, or "". The book
    claims a type three ways (extension, manifest, chapter); the
    bytes get the deciding vote before anything is served."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return ""


def extract_epub_image(
    data: bytes, index: int
) -> tuple[bytes, str] | None:
    """The book's ``index``-th embedded image as
    ``(bytes, media_type)``, or None. The index names an image the
    chapters actually embed (``extract_epub_text`` vetted it inside
    the archive), never an arbitrary member; the member is read
    under ``MAX_IMAGE_BYTES`` streaming. A raster image is served
    only when its magic bytes match the claimed type — a member
    named ``.png`` holding HTML or script is refused, not
    relabelled. An SVG is served only as ``_sanitize_svg``'s
    rebuilt drawing, never as the book's own bytes."""
    if not isinstance(index, int) or isinstance(index, bool) or index < 0:
        return None
    try:
        book = extract_epub_text(data)
    except EpubTextError:
        return None
    image = next((i for i in book.images if i.index == index), None)
    if image is None:
        return None
    if image.inline_svg is not None:
        # Already the sanitizer's rebuild, made during extraction;
        # the book's own inline markup was never kept.
        return image.inline_svg, "image/svg+xml"
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            with archive.open(image.path) as handle:
                raw = handle.read(MAX_IMAGE_BYTES + 1)
    except (KeyError, zipfile.BadZipFile, zipfile.LargeZipFile,
                RuntimeError, OSError, EOFError, NotImplementedError):
        return None
    if len(raw) > MAX_IMAGE_BYTES:
        return None
    if image.media_type == "image/svg+xml":
        clean = _sanitize_svg(raw)
        return (clean, image.media_type) if clean is not None else None
    if _sniff_image(raw) != image.media_type:
        return None
    return raw, image.media_type
