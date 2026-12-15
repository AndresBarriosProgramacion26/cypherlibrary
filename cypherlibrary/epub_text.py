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
the chapter they point at, its scene breaks (``<hr>``) kept
as their own block between the scenes they separate, and its
ruby annotations (``<ruby>``/``<rt>`` — furigana, pinyin, a
gloss over a word) kept as base text with its annotation, so
the reader can show the annotation over the base while the
plain text reads ``base(annotation)``, and collapsible
sections (``<details>``/``<summary>`` — a spoiler, an answer
key, an aside) kept as a labelled group whose summary stays
visible and whose content the reader can fold away, the
plain text reading summary then content so search agrees,
and figures (``<figure>``/``<figcaption>`` — a picture, a
listing, a table with its caption) kept as one group with
the caption attached where the book places it, so the
reader shows the book's own caption instead of inventing
one from an image's alternative text, and the language
the book states for its words (``lang``/``xml:lang`` on a
chapter, a block, or a foreign passage inside one) kept
per block and per run as one short normalized tag, so
hyphenation and screen readers use the passage's own
language instead of the work's catalog language.
It is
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
from itertools import permutations as _permutations
from math import gcd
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
MAX_CELLS_PER_ROW = 64
MAX_COLSPAN = 64
MAX_ROWSPAN = 1000
# Collapsible sections nest at most this deep as disclosure
# widgets; deeper ones flatten into the section holding them
# (their summary reads as an ordinary paragraph, their words
# kept), so a hostile chapter of nested <details> cannot
# flood the page with widgets or the extraction with depth.
MAX_DETAILS_DEPTH = 8
# Captioned figures nest at most this deep as figure groups;
# deeper ones flatten into the flow holding them (their
# caption reads as an ordinary paragraph, their words kept),
# so a hostile chapter of nested <figure> cannot flood the
# page with figure boxes or the extraction with depth.
MAX_FIGURE_DEPTH = 8
# Stylesheets are read only to recover stated text alignment and
# raised/lowered position (see _parse_css_rules): bounded in
# count, per-sheet and total bytes, and rules kept, like every
# other hostile input here.
MAX_STYLESHEETS_PER_CHAPTER = 16
MAX_STYLESHEET_BYTES = 512 * 1024
MAX_TOTAL_STYLESHEET_BYTES = 4 * 1024 * 1024
MAX_CSS_RULES = 2_000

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
# ``rp`` is the ruby fallback punctuation a book states for
# readers without ruby support (the parentheses around an
# annotation): this reader has ruby, and the plain text states
# its own parentheses, so the book's fallback is never read —
# keeping it would double them in one showing or the other.
_SKIP_TAGS = {"script", "style", "head", "nav", "noscript",
              "template", "rp"}
_BLOCK_TAGS = {
    "p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "blockquote",
    "pre", "dt", "dd", "figcaption", "caption", "tr", "address",
}
_HEADING_TAGS = {"h1", "h2"}
# A ``<br>`` in a run, before the paragraph is built: the
# author's own line break (verse, an address, a signature),
# which must survive as a break in the extracted text while a
# source-formatting newline in the same run still collapses to
# a space, as in a browser. U+2028 LINE SEPARATOR carries it —
# a book stating that character itself states a line break
# too, so the two readings agree. ``_paragraph_from_runs``
# turns it into ``\n`` between cleaned lines; it never reaches
# the page as itself.
_LINE_BREAK = "\u2028"
# An ``<hr>`` in a run, before the blocks are built: the
# author's scene break, which splits the block it sits in
# and stands between the parts as its own ``hr`` block
# (see ``_scene_break``). A sentinel object, never text, so
# no words a book states can be mistaken for one.
_SCENE_BREAK = object()

# A stated language (``lang``/``xml:lang``) rides a run the
# way a stated direction does — as one entry in its emphasis
# set, ``lang:<tag>`` — so it inherits, nests, and restores
# through every walk exactly as ``rtl``/``ltr`` do, and the
# block/cell language is read back out of it the way
# ``_stated_direction`` reads direction. Only the normalized
# tag ever rides there: free text, a hostile or overlong
# value, or one bearing quotes states nothing, and the
# reader re-validates the tag before emitting it, so no
# attribute text from the book reaches the page.
_LANG_TAG = re.compile(r"[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*")


def normalize_language_tag(value: object) -> str | None:
    """A stated language as a browser-usable tag, or None.

    The claim is free text whoever wrote it typed — a
    catalog record's language field ("pt", "pt-BR",
    "Portuguese", or hostile markup) or a book's
    ``lang``/``xml:lang`` attribute. Only a short
    well-formed tag (primary subtag plus alphanumeric
    subtags) is ever stated on a page, normalized the
    usual way (``PT-br`` -> ``pt-BR``, ``zh-hans`` ->
    ``zh-Hans``); anything else states nothing, so no
    claimed text can ride into an attribute. The reader
    shares this for the catalog language, so a work and
    its passages are judged by the one rule.
    """
    if not isinstance(value, str):
        return None
    value = value.strip()
    if len(value) > 35 or not _LANG_TAG.fullmatch(value):
        return None
    parts = value.split("-")
    out = [parts[0].lower()]
    for part in parts[1:]:
        if len(part) == 4 and part.isalpha():
            out.append(part.title())  # script subtag
        elif len(part) == 2 and part.isalpha():
            out.append(part.upper())  # region subtag
        else:
            out.append(part.lower())
    return "-".join(out)


def _stated_language(emphasis: frozenset) -> str:
    """The language an emphasis set carries, or "" — the
    normalized tag of its one ``lang:`` entry, re-checked
    here so a hand-built set states only a usable tag."""
    tags = sorted(
        tag for entry in emphasis
        if isinstance(entry, str) and entry.startswith("lang:")
        for tag in [normalize_language_tag(entry[5:])]
        if tag)
    return tags[0] if tags else ""


def _with_language(emphasis: frozenset, language: str) -> frozenset:
    """``emphasis`` with its language replaced by a stated
    one ("" keeps the inherited language, as language
    inherits in a browser until a nested element states
    its own; an unusable claim states nothing the same
    way an invalid ``dir`` does)."""
    tag = normalize_language_tag(language)
    if tag:
        return frozenset(
            entry for entry in emphasis
            if not (isinstance(entry, str)
                    and entry.startswith("lang:"))) | {f"lang:{tag}"}
    return emphasis


def _element_language(element) -> str:
    """An XML element's stated language, normalized, or "".
    ``xml:lang`` (the namespaced attribute an XHTML chapter
    carries) wins over ``lang``; the first usable claim
    counts, so a hostile ``xml:lang`` beside a usable
    ``lang`` still states the usable one."""
    for value in (
            element.get("{http://www.w3.org/XML/1998/namespace}lang"),
            element.get("xml:lang"), element.get("lang")):
        tag = normalize_language_tag(value)
        if tag:
            return tag
    return ""


def _attrs_language(values: dict) -> str:
    """An HTML element's stated language from its attribute
    dict, normalized, or "" — ``xml:lang`` first, as in the
    XML path."""
    for value in (values.get("xml:lang"), values.get("lang")):
        tag = normalize_language_tag(value)
        if tag:
            return tag
    return ""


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
    # One of _COLUMN_KINDS or "": the multi-column layout
    # of the container the image sits in, stamped on it
    # as on the blocks around it so it flows in their
    # columns instead of splitting them.
    columns: str = ""
    # The book's stated CSS ``image-rendering`` for
    # this image — its own stated value, or the one
    # inherited from the container, link, cell, or
    # list item around it — reduced to one
    # allowlisted keyword (see
    # ``normalize_image_rendering``), or "" when
    # none was stated. ``auto``, the initial value
    # a stated ``initial`` also states, rides as
    # stated, so an image stated back to ``auto``
    # inside a container stated ``pixelated`` keeps
    # its own scaling.
    image_rendering: str = ""
    # The book's stated CSS ``object-fit`` for
    # this image — its own stated value, or the one
    # carried from the container, link, cell, or
    # list item around it — reduced to one
    # allowlisted keyword (see
    # ``normalize_object_fit``), or "" when
    # none was stated. ``fill``, the initial value
    # a stated ``initial`` also states, rides as
    # stated, so an image stated back to ``fill``
    # inside a container stated ``cover`` keeps
    # its own fitting.
    object_fit: str = ""
    # The book's stated CSS
    # ``object-position`` for this image
    # — its own stated value, or the one
    # carried from the container, link,
    # cell, or list item around it —
    # reduced to its canonical form (see
    # ``normalize_object_position``), or
    # "" when none was stated. ``50% 50%``,
    # the initial value a stated
    # ``initial`` also states, rides as
    # stated, so an image stated back to
    # it inside a container stated
    # ``left top`` keeps its own placing.
    object_position: str = ""
    # The book's stated CSS
    # ``aspect-ratio`` for this image
    # — its own stated value, or the one
    # carried from the container, link,
    # cell, or list item around it —
    # reduced to its canonical form (see
    # ``normalize_aspect_ratio``), or ""
    # when none was stated. ``auto``, the
    # initial value a stated ``initial``
    # also states, rides as stated, so an
    # image stated back to it inside a
    # container stated ``4 / 3`` keeps
    # its own shape.
    aspect_ratio: str = ""
    # The book's stated CSS
    # ``image-orientation`` for this
    # image — its own stated value, or
    # the one carried from the
    # container, link, cell, or list
    # item around it — reduced to one
    # allowlisted keyword (see
    # ``normalize_image_orientation``),
    # or "" when none was stated.
    # ``from-image``, the initial value
    # a stated ``initial`` also states,
    # rides as stated, so an image
    # stated back to it inside a
    # container stated ``none`` keeps
    # its own orientation handling.
    image_orientation: str = ""
    # The book's stated CSS
    # ``box-sizing`` for this image —
    # its own stated value, or the one
    # carried from the container, link,
    # cell, or list item around it —
    # reduced to one allowlisted
    # keyword (see
    # ``normalize_box_sizing``), or ""
    # when none was stated.
    # ``content-box``, the initial
    # value a stated ``initial`` also
    # states, rides as stated, so an
    # image stated back to it inside a
    # container stated ``border-box``
    # keeps its own sizing.
    box_sizing: str = ""

    def __post_init__(self) -> None:
        if self.columns not in _COLUMN_KINDS:
            self.columns = ""
        self.image_rendering = normalize_image_rendering(
            self.image_rendering)
        self.object_fit = normalize_object_fit(
            self.object_fit)
        self.object_position = (
            normalize_object_position(
                self.object_position))
        self.aspect_ratio = normalize_aspect_ratio(
            self.aspect_ratio)
        self.image_orientation = (
            normalize_image_orientation(
                self.image_orientation))
        self.box_sizing = normalize_box_sizing(
            self.box_sizing)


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
    # Emphasis/position the book states around the link text: a
    # subset of {"em", "strong", "sub", "sup", "code", "small", "s",
    # "mark", "q", "abbr", "dfn", "cite", "kbd", "var"},
    # never markup
    # copied from the book.
    emphasis: frozenset = frozenset()

    def __post_init__(self) -> None:
        self.emphasis = _clean_emphasis(self.emphasis)


@dataclass
class EpubEmphasis:
    """One run of emphasized or raised/lowered words inside a
    paragraph: ``em`` for ``<em>``/``<i>``, ``strong`` for
    ``<strong>``/``<b>``, ``sub``/``sup`` for ``<sub>``/``<sup>``
    (a footnote marker, a formula's exponent), ``code``/``small``/
    ``s``/``mark``/``q``/``abbr``/``dfn``/``cite``/``kbd``/``var``/
    ``ins``/``samp``/``u`` for their tags, ``overline`` for a
    stated CSS ``text-decoration: overline``,
    ``decoration-double``/``decoration-dotted``/
    ``decoration-dashed``/``decoration-wavy`` for a stated CSS
    ``text-decoration-style`` (how the book draws its lines;
    a stated ``solid`` is the plain line again and rides as
    no word), ``decoration-thickness-<hundredths>`` /
    ``decoration-thickness-from-font`` for a stated CSS
    ``text-decoration-thickness`` (how heavy the book draws
    its lines, bucketed to one of a few fixed steps; a
    stated ``auto`` is the usual weight again and rides as
    no word), one ``decoration-color:<colour>`` entry for a
    stated CSS ``text-decoration-color`` (the colour the
    book draws its lines in, kept only as a canonical
    allowlisted named colour, ``transparent``, or a
    ``#rrggbb`` hex value; a stated ``currentcolor`` is the
    usual colour again and rides as no word),
    ``decoration-skip-ink-none`` for a stated CSS
    ``text-decoration-skip-ink: none`` (the line drawn
    through descenders instead of breaking around them; a
    stated ``auto`` is the usual breaking again and rides
    as no word), one
    ``decoration-underline-offset:<offset>`` entry for a
    stated CSS ``text-underline-offset`` (how far below
    the words the book sets its underline, kept only as
    a canonical bounded em value; a stated ``auto`` is
    the usual distance again and rides as no word), one
    ``decoration-underline-position:<position>`` entry
    for a stated CSS ``text-underline-position`` (which
    side of the words the book sets its underline on —
    under them, or to their left or right in vertical
    text — kept only as an allowlisted keyword or
    keyword pair; a stated ``auto`` is the usual side
    again and rides as no word), one
    ``emphasis-style:<style>`` entry for a stated CSS
    ``text-emphasis-style`` (the emphasis marks the
    book sets beside its words — a dot, circle,
    triangle, or sesame mark, filled or open, as CJK
    emphasis states it — kept only as an allowlisted
    keyword or keyword pair in canonical form; a
    stated ``none`` is no marks again and rides as no
    word), one ``emphasis-color:<colour>`` entry for a
    stated CSS ``text-emphasis-color`` (the colour the
    book draws its emphasis marks in, kept only as a
    canonical allowlisted named colour,
    ``transparent``, or a ``#rrggbb`` hex value; a
    stated ``currentcolor`` is the usual colour again
    and rides as no word), one
    ``emphasis-position:<position>`` entry for a
    stated CSS ``text-emphasis-position`` (which side
    of the words the book sets its emphasis marks on
    — over or under them in horizontal text, to
    their right or left in vertical text — kept only
    as an allowlisted keyword or keyword pair in
    canonical form, a bare ``over``/``under`` kept as
    stated), one ``text-color:<colour>`` entry for a
    stated CSS ``color`` (the colour the book sets its
    words in — the red-letter passage, the blue heading
    — kept only as a canonical allowlisted named colour
    or a ``#rrggbb`` hex value; ``transparent`` is never
    kept, so stated words cannot be made invisible, and
    a stated ``initial`` is the usual colour again and
    rides as no word),
    ``upper``/``lower``/
    ``capitalize`` for a stated CSS ``text-transform``, and
    ``small-caps``/``all-small-caps`` for a stated CSS
    ``font-variant``/``font-variant-caps``, one
    ``numeric:<setting>`` entry for a stated CSS
    ``font-variant-numeric`` (how the book sets its
    numbers — lining or oldstyle figures, proportional
    or tabular digits, diagonal or stacked fractions,
    ordinal letters, a slashed zero — kept only as
    allowlisted keywords in canonical form, at most
    one from each pair; a stated ``normal`` is the
    usual figures again and rides as no word), one
    ``ligatures:<setting>`` entry for a stated CSS
    ``font-variant-ligatures`` (which ligatures the
    book joins its letters with — common,
    discretionary, and historical ligatures and
    contextual alternates, each stated on or off —
    kept only as allowlisted keywords in canonical
    form, at most one from each pair; a stated
    ``none`` is every ligature off and rides as
    stated, a stated ``normal`` is the usual
    joining again and rides as no word), one
    ``variant-position:<position>`` entry for a
    stated CSS ``font-variant-position`` (the
    footnote marker or formula index the book sets
    with the font's own subscript or superscript
    forms — ``sub`` or ``super`` — kept only as
    that one allowlisted keyword; a stated
    ``normal`` is the usual baseline again and
    rides as no word), one
    ``east-asian:<setting>`` entry for a stated CSS
    ``font-variant-east-asian`` (the East Asian
    glyph forms the book asks for — a JIS or
    simplified/traditional variant, full or
    proportional width, ruby forms — kept only as
    allowlisted keywords in canonical form, at most
    one variant and one width beside ``ruby``; a
    stated ``normal`` is the usual forms again and
    rides as no word), one
    ``alternates:<setting>`` entry for a stated CSS
    ``font-variant-alternates`` (the alternate glyph
    forms the book asks for — ``historical-forms``,
    or a stylistic, styleset, character-variant,
    swash, ornaments, or annotation form the book
    names — kept only as that keyword or those
    allowlisted functions in canonical form, their
    names strictly bounded identifiers; a stated
    ``normal`` is the usual forms again and rides
    as no word), one
    ``kerning:<setting>`` entry for a stated CSS
    ``font-kerning`` (whether the book sets its
    words with the font's own letter-pair spacing
    — ``normal`` stated on or ``none`` stated off
    — kept only as that one allowlisted keyword;
    a stated ``auto`` is the usual setting again
    and rides as no word), one
    ``text-justify:<setting>`` entry for a stated
    CSS ``text-justify`` (how the book spreads a
    justified line's extra space — between words,
    between characters, or not at all — kept only
    as that one allowlisted keyword; a stated
    ``auto``, the initial setting, is the usual
    spreading again and rides as no word), one
    ``line-break:<setting>`` entry for a stated
    CSS ``line-break`` (how strictly the book
    breaks its CJK lines — loosely, by the usual
    rules, strictly, or around any character —
    kept only as that one allowlisted keyword; a
    stated ``auto``, the initial setting, is the
    usual breaking again and rides as no word), one
    ``hanging-punctuation:<tokens>`` entry for a
    stated CSS ``hanging-punctuation`` (whether the
    book lets punctuation hang outside the margin —
    an opening mark at a line's start, a closing
    mark at its end, a stop or comma at its end
    when it fits or always — kept only as those
    allowlisted keywords in canonical order; a
    stated ``none``, the initial setting, is the
    usual margins again and rides as no word), one
    ``font-synthesis:<tokens>`` entry for a stated
    CSS ``font-synthesis`` (whether the browser may
    fake a missing bold, italic, or small-caps face
    — ``none`` forbidding every fake, or the
    allowlisted ``weight``/``style``/``small-caps``
    keywords naming which fakes are allowed — kept
    only as those keywords in canonical order; a
    stated ``weight style``, the initial setting,
    is the usual faking again and rides as no
    word), one ``text-wrap:<setting>`` entry for a
    stated CSS ``text-wrap`` or its
    ``text-wrap-mode``/``text-wrap-style``
    longhands (how the book breaks its lines —
    ``nowrap`` keeping a heading or label on one
    line, ``balance`` evening a heading's lines
    out, ``pretty`` choosing kinder breaks in a
    paragraph, ``stable`` keeping the breaks put
    as content changes, and ``nowrap-balance``/
    ``nowrap-pretty``/``nowrap-stable`` for a
    no-wrap mode carrying a stated style under it
    — kept only as that one allowlisted setting;
    a stated ``wrap`` mode with an ``auto`` style,
    the initial pair, is the usual wrapping again
    and rides as no word), one
    ``font-optical-sizing:<setting>`` entry for a
    stated CSS ``font-optical-sizing`` (whether
    the browser may adjust the glyph shapes for
    the size they are set at — ``auto`` stated on
    or ``none`` stated off, for display type the
    adjustment would distort — kept only as that
    one allowlisted keyword; a stated ``initial``
    is ``auto``, the initial setting, again), one
    ``font-variant-emoji:<setting>`` entry for a
    stated CSS ``font-variant-emoji`` (which
    presentation the book asks for characters that
    have both a text and an emoji form — ``text``
    stated for the text form, ``emoji`` for the
    emoji form, ``unicode`` for the form the
    character's own Unicode data prefers — kept
    only as that one allowlisted keyword; a stated
    ``initial`` is ``normal``, the initial setting,
    again), one
    ``text-rendering:<setting>`` entry for a
    stated CSS ``text-rendering`` (how the book
    asks the browser to trade speed against
    legibility or geometric precision when it
    sets the words — ``optimizeSpeed``,
    ``optimizeLegibility``, or
    ``geometricPrecision`` stated, ``auto``
    stated back to the browser's own choice —
    kept only as that one allowlisted keyword in
    its canonical camelCase form, however the
    book cased it), one
    ``ruby-position:<position>`` entry for a
    stated CSS ``ruby-position`` (where the book
    sets a ruby annotation against its base —
    ``under`` below it, ``inter-character``
    between its characters, or ``over``/``under``
    with a ``left``/``right`` side — kept only as
    that one allowlisted keyword or keyword pair
    in canonical order; ``over`` alone is the
    initial position and rides unstated, stating
    it only resetting an inherited position), one
    ``ruby-align:<alignment>`` entry for a
    stated CSS ``ruby-align`` (how the book
    spreads a ruby annotation against its base
    when their lengths differ — ``start`` flush
    with the base's start, ``center`` centred,
    ``space-between`` spread to its edges, or
    ``space-around`` with space around it —
    kept only as that one allowlisted keyword;
    ``space-around`` is the initial alignment
    and rides unstated, stating it only
    resetting an inherited alignment; there is
    no ``normal`` alignment), one
    ``tab-size:<size>`` entry for a stated CSS
    ``tab-size`` (how wide the book sets a tab
    character — in a ``pre``/code block, say —
    as a plain number of spaces or a length,
    kept only as that one canonical bounded
    number/length; ``8`` — the initial size, a
    stated ``normal``/``initial`` stating the
    same — rides unstated, stating it only
    resetting an inherited size), one
    ``caption-side:<side>`` entry for a stated
    CSS ``caption-side`` (which side of its
    table the book places the table caption
    on — ``bottom`` below it, ``top`` above —
    kept only as that one allowlisted keyword;
    ``top`` is the initial side and rides
    unstated, stating it only resetting an
    inherited side; the older ``left``/``right``
    sides are not read), one
    ``empty-cells:<value>`` entry for a stated
    CSS ``empty-cells`` (whether the borders
    and backgrounds of the book's empty table
    cells are shown — ``hide`` not shown,
    ``show`` shown — kept only as that one
    allowlisted keyword; ``show`` is the
    initial value and rides unstated, stating
    it only resetting an inherited value), one
    ``border-collapse:<value>`` entry for a
    stated CSS ``border-collapse`` (whether
    adjoining table cell borders are merged
    into one — ``collapse`` merged,
    ``separate`` kept apart — kept only as
    that one allowlisted keyword; ``separate``
    is the initial value and rides unstated,
    stating it only resetting an inherited
    value), one
    ``table-layout:<value>`` entry for a
    stated CSS ``table-layout`` (how the
    book's table column widths are sized —
    ``fixed`` by the table and its first row,
    ``auto`` by the cells' contents — kept
    only as that one allowlisted keyword;
    ``auto`` is the initial value and rides
    unstated, stating it only resetting a
    carried value), one
    ``border-spacing:<value>`` entry for a
    stated CSS ``border-spacing`` (how far
    apart adjoining table cell borders sit
    when they are kept separate — one
    length, or a horizontal and a vertical
    length — kept only as those one or two
    canonical bounded lengths; ``0`` is the
    initial value and rides unstated,
    stating it only resetting an inherited
    value), one
    ``list-style-position:<value>`` entry for
    a stated CSS ``list-style-position``
    (where the book places a list item's
    marker — ``inside`` flowing with the
    item's text, ``outside`` hanging beside
    it — kept only as that one allowlisted
    keyword; ``outside`` is the initial
    value and rides unstated, stating it
    only resetting an inherited value; the
    ``list-style`` shorthand states it
    together with the marker style it
    resets, expanded to the two longhands
    in declaration order), one
    ``text-overflow:<value>`` entry for a
    stated CSS ``text-overflow`` (how the
    book marks text cut off where it
    overflows its box — ``ellipsis`` with
    an ellipsis, ``clip`` cut plain — kept
    only as that one allowlisted keyword;
    ``clip`` is the initial value and rides
    unstated, stating it only resetting a
    carried value; the two-value and
    string forms are not read), one
    ``font-size-adjust:<value>`` entry for a
    stated CSS ``font-size-adjust`` (the
    x-height ratio the book asks a fallback
    font to be scaled to, so the text stays
    legible when the first-choice font is
    missing — kept only as that one canonical
    bounded number from 0 to 2, or
    ``from-font`` for the first-choice font's
    own ratio; ``none`` is the initial value
    and rides unstated, stating it only
    resetting an inherited value; the
    metric-named forms are not read), one
    ``text-spacing-trim:<value>`` entry for
    a stated CSS ``text-spacing-trim`` (how
    much of the built-in spacing around CJK
    fullwidth punctuation the book asks the
    browser to trim — kept only as that one
    allowlisted keyword, ``normal``,
    ``space-all``, ``space-first``,
    ``trim-start``, ``trim-both``, or
    ``trim-all``; ``normal`` is the initial
    value and rides as stated, ``initial``
    stating that same ``normal`` again, so
    a passage stated back to ``normal``
    inside one stated ``trim-all`` keeps
    its own showing), one
    ``text-autospace:<value>`` entry for a
    stated CSS ``text-autospace`` (whether
    the browser puts a small automatic
    space between CJK ideographs and
    neighbouring Latin letters, digits, or
    punctuation — kept only as
    ``no-autospace``, or the allowlisted
    tokens ``ideograph-alpha``,
    ``ideograph-numeric``, and
    ``punctuation`` in that canonical
    order, each at most once, however the
    book ordered or cased them; ``normal``
    is the initial value and rides
    unstated, stating it — or ``initial``
    — only resetting an inherited value), one
    ``unicode-bidi:<value>`` entry for a
    stated CSS ``unicode-bidi`` (how the
    passage takes part in the bidirectional
    ordering of mixed-direction text —
    kept only as that one allowlisted
    keyword, ``embed``, ``isolate``,
    ``bidi-override``, ``isolate-override``,
    or ``plaintext``; ``normal`` is the
    initial value and rides unstated,
    stating it — or ``initial``/``unset``
    — only resetting a carried value, as
    the property does not inherit), one
    ``image-rendering:<value>`` entry for a
    stated CSS ``image-rendering`` (how the
    browser scales the book's images when it
    shows them larger or smaller than their
    own size — pixel art kept crisp, a
    photograph smoothed — kept only as that
    one allowlisted keyword, ``auto``,
    ``smooth``, ``high-quality``,
    ``crisp-edges``, or ``pixelated``; the
    entry rides the runs as the inherited
    value an image inside the passage is
    stamped with, and ``auto`` is the
    initial value and rides as stated,
    ``initial`` stating that same ``auto``
    again, so an image stated back to
    ``auto`` inside a     container stated
    ``pixelated`` keeps its own scaling), one
    ``object-fit:<value>`` entry for a
    stated CSS ``object-fit`` (how the
    browser fits the book's images into
    their box — stretched to fill it,
    kept whole inside it, or filling it
    with the overflow cropped — kept only
    as that one allowlisted keyword,
    ``fill``, ``contain``, ``cover``,
    ``none``, or ``scale-down``; the
    entry rides the runs inside the
    element stating it, as the property
    does not inherit, and an image inside
    the passage is stamped with it, and
    ``fill`` is the initial value and
    rides as stated, ``initial`` stating
    that same ``fill`` again, so an image
    stated back to ``fill`` inside a
    container stated ``cover`` keeps its
    own fitting), one
    ``object-position:<value>`` entry for
    a stated CSS ``object-position``
    (where inside its box the browser
    places the book's images — which
    part shows when ``object-fit``
    crops, where the whole image sits
    when it letterboxes — kept only in
    canonical form: one or two tokens,
    each ``left``/``center``/``right``/
    ``top``/``bottom`` or a percentage
    from ``0%`` to ``100%``, a keyword
    pair written horizontal first
    however the book ordered it, a
    single token carried as stated; the
    entry rides the runs inside the
    element stating it, as the property
    does not inherit, and an image
    inside the passage is stamped with
    it, and ``50% 50%`` is the initial
    value and rides as stated,
    ``initial`` stating that same
    ``50% 50%`` again, so an image
    stated back to it inside a
    container stated ``left top`` keeps
    its own placing), one
    ``aspect-ratio:<value>`` entry for a
    stated CSS ``aspect-ratio`` (the
    shape the browser gives the box of
    the book's images and containers —
    ``auto``, a bounded ratio such as
    ``4 / 3``, or ``auto`` beside that
    ratio — kept only in canonical
    form; the entry rides the runs
    inside the element stating it, as
    the property does not inherit, and
    an image inside the passage is
    stamped with it, and ``auto`` is
    the initial value and rides as
    stated, ``initial`` stating that
    same ``auto`` again, so an image
    stated back to it inside a
    container stated ``4 / 3`` keeps
    its own shape), one
    ``image-orientation:<value>``
    entry for a stated CSS
    ``image-orientation`` (whether
    the browser applies the EXIF
    orientation metadata of the
    book's images when it shows them
    — kept only as that one
    allowlisted keyword, ``none`` or
    ``from-image``; the entry rides
    the runs inside the element
    stating it, as the property does
    not inherit, and an image inside
    the passage is stamped with it,
    and ``from-image`` is the initial
    value and rides as stated,
    ``initial`` stating that same
    ``from-image`` again, so an image
    stated back to it inside a
    container stated ``none`` keeps
    its own orientation handling), one
    ``box-sizing:<value>`` entry for a
    stated CSS ``box-sizing`` (whether
    a stated width or height covers
    the content alone or the padding
    and border too — kept only as
    that one allowlisted keyword,
    ``content-box`` or ``border-box``;
    the entry rides the runs inside
    the element stating it, as the
    property does not inherit, and an
    image inside the passage is
    stamped with it, and
    ``content-box`` is the initial
    value and rides as stated,
    ``initial`` stating that same
    ``content-box`` again, so an
    image stated back to it inside a
    container stated ``border-box``
    keeps its own sizing), one
    ``text-size-adjust:<value>`` entry
    for a stated CSS
    ``text-size-adjust`` (how much the
    book asks a mobile browser to
    inflate its text when it
    autosizes it for a small screen —
    kept only as ``none`` (never
    inflate), ``auto`` (the browser's
    own autosizing), or one canonical
    bounded percentage from 0% to
    1000%; ``auto`` is the initial
    value and rides as stated,
    ``initial`` stating that same
    ``auto`` again, so a passage
    stated back to ``auto`` inside one
    stated ``none`` keeps its own
    showing), ``spaced`` for a
    stated positive CSS ``letter-spacing``, ``word-spaced``
    for a stated positive CSS ``word-spacing``, ``large`` for
    a stated relative CSS ``font-size`` above the surrounding
    text (a stated smaller size is ``small``, as ``<small>``
    states), ``mono`` for a stated CSS ``font-family`` whose
    first generic family is ``monospace`` (a typewriter letter
    or terminal transcript set by class),
    ``float-left``/``float-right`` for a stated CSS ``float``
    (the drop cap, the pull quote set beside the prose), and
    ``rtl``/``ltr`` for a stated text direction (the ``dir``
    attribute or CSS ``direction``), and
    ``writing-vertical-rl``/``writing-vertical-lr``/
    ``writing-horizontal-tb`` for a stated CSS
    ``writing-mode`` (a vertical Japanese/CJK chapter, a
    Mongolian one, a horizontal passage nested in either),
    ``orientation-upright``/``orientation-mixed``/
    ``orientation-sideways`` for a stated CSS
    ``text-orientation`` (how the glyphs sit in a vertical
    column: upright, mixed, or turned sideways),
    ``combine-all``/``combine-none``/
    ``combine-digits-2``/``combine-digits-3``/
    ``combine-digits-4`` for a stated CSS
    ``text-combine-upright`` (a short run — a year, a
    number — set horizontally inside a vertical column,
    tate-chu-yoko), and one
    ``lang:<tag>``
    entry for a stated language (``lang``/``xml:lang``),
    combined when nested. Only the allowlisted words, the
    one normalized language tag, the one canonical
    decoration colour, the one canonical text colour,
    the one canonical underline
    offset, the one allowlisted underline position,
    the one allowlisted numeric setting, the
    one allowlisted ligature setting, the
    one allowlisted variant position, the
    one allowlisted east-asian setting, the
    one allowlisted alternates setting, the
    one allowlisted kerning setting, the
    one allowlisted text-justify setting, the
    one allowlisted line-break setting, the
    one allowlisted hanging-punctuation setting,
    the one allowlisted font-synthesis setting,
    the one allowlisted text-wrap setting, the
    one allowlisted font-optical-sizing setting,
    the one allowlisted font-variant-emoji
    setting, the one allowlisted
    text-rendering setting, the one
    allowlisted ruby-position setting, the one
    allowlisted ruby-align setting, the one
    canonical bounded tab-size setting, the one
    allowlisted caption-side setting, the one
    allowlisted empty-cells setting, the one
    allowlisted border-collapse setting, the
    one allowlisted table-layout setting, the
    one canonical bounded border-spacing
    setting, the one allowlisted
    list-style-position setting, the one
    allowlisted text-overflow setting, the
    one canonical bounded
    font-size-adjust setting, the one
    allowlisted text-spacing-trim setting,
    the one allowlisted
    text-autospace setting, and the one
    allowlisted unicode-bidi setting,
    the one allowlisted
    image-rendering setting, the one
    allowlisted object-fit setting, the
    one canonical object-position
    setting, the one canonical
    aspect-ratio setting, the one
    allowlisted image-orientation
    setting, the one allowlisted
    box-sizing setting, and the one
    canonical bounded text-size-adjust
    setting can ride here — the book's
    markup itself never reaches the reader, which rebuilds them
    from this allowlist around escaped text."""

    text: str
    emphasis: frozenset = frozenset()

    def __post_init__(self) -> None:
        self.emphasis = _clean_emphasis(self.emphasis)


@dataclass
class EpubRuby:
    """One ruby annotation group inside a paragraph: ``parts``
    is a list of ``(role, segment)`` pairs in document order,
    role ``"base"`` for the words being annotated (the text
    directly in ``<ruby>``, or in ``<rb>``) and
    ``"annotation"`` for the pronunciation or gloss over them
    (``<rt>``, including one grouped in ``<rtc>``), each segment
    a plain run, an :class:`EpubEmphasis`, or an
    :class:`EpubLink` exactly as elsewhere in a paragraph — so
    emphasis and a vetted internal link inside or around the
    base or the annotation survive. Flattened onto the line,
    base and annotation run together indistinguishably (a
    furigana reading becomes part of the word), so the plain
    ``text`` states the annotation in parentheses after its
    base — ``base(annotation)`` per pair, consecutive
    annotation parts sharing one pair of parentheses — and
    full-text search reads that; the reader instead rebuilds
    a bare ``<ruby>``/``<rt>`` around the escaped parts and
    the browser sets the annotation over the base, so the
    parentheses show only where no ruby rendering exists.
    The book's own ``<rp>`` fallback parentheses are never
    read (see ``_SKIP_TAGS``), and no attribute or style of
    the ruby markup is kept. A stray ``<rt>`` with no base is
    an annotation-only group — ``(annotation)`` in plain
    text — rather than a crash or a silent flattening."""

    parts: list = field(default_factory=list)

    def __post_init__(self) -> None:
        cleaned = []
        if isinstance(self.parts, (list, tuple)):
            for part in self.parts:
                if (isinstance(part, (list, tuple))
                        and len(part) == 2):
                    role, segment = part
                    cleaned.append((
                        role if role in ("base", "annotation")
                        else "base", segment))
        self.parts = cleaned

    @property
    def text(self) -> str:
        pieces: list = []
        annotating = False
        for role, segment in self.parts:
            if role == "annotation" and not annotating:
                pieces.append("(")
                annotating = True
            elif role != "annotation" and annotating:
                pieces.append(")")
                annotating = False
            pieces.append(_segment_text(segment))
        if annotating:
            pieces.append(")")
        return "".join(pieces)


def _segment_text(segment) -> str:
    """One segment's plain text: a link/emphasis/ruby run's own
    ``text`` (a ruby's already states its parentheses), a plain
    run itself."""
    if isinstance(segment, (EpubLink, EpubEmphasis, EpubRuby)):
        return segment.text
    return segment if isinstance(segment, str) else str(segment)


# The only emphasis/position a run may carry into the reader,
# and the tags that state it. Italics carry meaning in a book — a
# title, a thought, a foreign word — and a raised footnote marker
# or a lowered formula index is not the same text flattened onto
# the line, so losing them loses information a screen reader also
# announces; a marker raised by CSS ``vertical-align`` instead of
# a ``<sup>`` tag states the same position and is read the same
# way (see _vertical_align), and emphasis stated by CSS
# ``font-style``/``font-weight`` instead of ``<em>``/``<strong>``
# tags — the ``.italic``/``.bold`` classes many books use — is
# read the same way (see _font_emphasis); ``<code>`` (a command or
# literal the reader must copy exactly), ``<small>`` (fine print),
# and ``<s>``/``<del>``/``<strike>`` (text struck through — a price
# crossed out is not the price) state meaning the same way, as
# does CSS ``text-decoration: line-through``; ``<mark>``
# (highlighted/relevant text) and ``<q>`` (an inline quotation —
# the browser shows the quotation marks, so the extracted plain
# text gains none; a ``cite`` attribute is never read) do too, as
# do ``<abbr>`` (an abbreviation — its ``title`` expansion is an
# attribute and never read), ``<dfn>`` (the term being defined),
# ``<cite>`` (the title of a cited work), ``<kbd>`` (a key or
# input to press exactly), ``<var>`` (a variable), ``<ins>``
# (text inserted into the work — the other half of an edit
# whose ``<del>`` half already reads as struck through; its
# ``cite``/``datetime`` attributes are never read), and
# ``<samp>`` (sample output from a program, not words the
# author wrote); a stated CSS ``text-transform`` (the chapter
# heading set in capitals by class) states how the words are
# shown the same way, as ``upper``/``lower``/``capitalize``, and
# a stated CSS ``font-variant: small-caps`` (the chapter-opening
# line set in small caps by class) as ``small-caps``/
# ``all-small-caps`` — shown, not rewritten: the extracted
# plain text keeps the author's own casing for search; and a
# stated CSS ``font-variant-numeric`` (the table set in
# tabular figures by class, the running text in oldstyle
# ones) as one ``numeric:<setting>`` entry carrying only
# the allowlisted keywords it names in canonical form
# (see ``normalize_font_variant_numeric``), and a
# stated CSS ``font-variant-ligatures`` (the passage
# set without ligatures, the display line with
# discretionary ones) as one ``ligatures:<setting>``
# entry carrying only the allowlisted keywords it
# names in canonical form (see
# ``normalize_font_variant_ligatures``), and a
# stated CSS ``font-variant-position`` (the
# footnote marker set with the font's own
# superscript forms, the formula index with its
# subscript ones) as one
# ``variant-position:<position>`` entry carrying
# only ``sub`` or ``super`` (see
# ``normalize_font_variant_position``), and a
# stated CSS ``font-variant-east-asian`` (the
# passage set in traditional forms at full width,
# the ruby text in its own forms) as one
# ``east-asian:<setting>`` entry carrying only the
# allowlisted keywords it names in canonical form
# (see ``normalize_font_variant_east_asian``), and a
# stated CSS ``font-variant-alternates`` (the
# passage set in historical forms, the display
# line with a named swash or styleset) as one
# ``alternates:<setting>`` entry carrying only
# ``historical-forms`` or the allowlisted
# functions it names, with strictly bounded
# identifier names, in canonical form (see
# ``normalize_font_variant_alternates``), the
# shorthand resetting the caps, the numeric
# setting, the ligature setting, the position, the
# east-asian setting, and the alternates setting
# together, and a stated CSS ``font-kerning`` (the
# display line set with the font's own letter-pair
# spacing stated on, the passage with it stated
# off) as one ``kerning:<setting>`` entry carrying
# only ``normal`` or ``none`` (see
# ``normalize_font_kerning``) — kerning is no part
# of the ``font-variant`` shorthand, so that
# shorthand neither states nor resets it, and the
# ``font`` shorthand is not read at all, so its
# resetting of kerning is not modelled either,
# and a stated CSS ``text-justify`` (the justified
# passage spreading its extra space between words
# or between characters, the passage with that
# spreading stated off) as one
# ``text-justify:<setting>`` entry carrying only
# ``inter-word``, ``inter-character``, or ``none``
# (see ``normalize_text_justify``) — ``auto`` is
# the initial setting, so a stated ``auto`` (or
# ``initial``) returns the words to the usual
# spreading and rides as no word, while
# ``inherit``/``unset`` state nothing and keep the
# enclosing setting, as ``text-justify`` inherits,
# and a stated CSS ``line-break`` (the CJK passage
# breaking its lines loosely or strictly, the
# passage a break may fall around any character
# of) as one ``line-break:<setting>`` entry
# carrying only ``loose``, ``normal``, ``strict``,
# or ``anywhere`` (see ``normalize_line_break``) —
# ``auto`` is the initial setting, so a stated
# ``auto`` (or ``initial``) returns the words to
# the usual breaking and rides as no word, while
# ``inherit``/``unset`` state nothing and keep the
# enclosing setting, as ``line-break`` inherits,
# and a stated CSS ``hanging-punctuation`` (the
# passage whose opening quote hangs outside the
# margin, whose closing stop hangs at the line's
# end) as one ``hanging-punctuation:<tokens>``
# entry carrying only ``first``, ``allow-end`` or
# ``force-end``, and ``last`` in that canonical
# order, in whatever combination the book stated
# (see ``normalize_hanging_punctuation``) —
# ``none`` is the initial setting, so a stated
# ``none`` (or ``initial``) returns the words to
# the usual margins and rides as no word, while
# ``inherit``/``unset`` state nothing and keep the
# enclosing setting, as ``hanging-punctuation``
# inherits, and a stated CSS ``font-synthesis``
# (the passage forbidding faked bold/italic faces,
# the heading allowing only a faked weight) as one
# ``font-synthesis:<tokens>`` entry carrying only
# ``none`` or a combination of ``weight``,
# ``style``, and ``small-caps`` in that canonical
# order (see ``normalize_font_synthesis``) —
# ``weight style`` is the initial setting, so a
# stated ``weight style`` (or ``initial``) returns
# the words to the usual faking and rides as no
# word, while ``inherit``/``unset`` state nothing
# and keep the enclosing setting, as
# ``font-synthesis`` inherits; the ``font``
# shorthand is not read, so its resetting of
# synthesis is not modelled, and a stated CSS
# ``text-wrap`` (the heading whose lines are
# balanced, the label kept on one line, the
# paragraph broken prettily) as one
# ``text-wrap:<setting>`` entry carrying only
# ``nowrap``, ``balance``, ``pretty``, ``stable``,
# or ``nowrap-balance``/``nowrap-pretty``/
# ``nowrap-stable`` (see ``normalize_text_wrap``)
# — the shorthand and the ``text-wrap-mode``/
# ``text-wrap-style`` longhands state the mode
# and style together or one at a time, in
# declaration order, the shorthand resetting the
# component it omits; ``wrap`` with ``auto`` is
# the initial pair, so stating it (or
# ``initial``) returns the words to the usual
# wrapping and rides as no word, while
# ``inherit``/``unset`` state nothing and keep
# the enclosing component, as both longhands
# inherit; a combined two-keyword shorthand
# statement is not read, and the
# ``white-space`` shorthand's resetting of the
# wrap mode is not modelled, and a stated CSS
# ``font-optical-sizing`` (the display line set
# with the font's size-adjusted glyph shapes
# stated off, the passage with them stated on)
# as one ``font-optical-sizing:<setting>`` entry
# carrying only ``auto`` or ``none`` (see
# ``normalize_font_optical_sizing``) — ``auto``
# is the initial setting, so a stated ``initial``
# states that same ``auto`` again, while
# ``inherit``/``unset`` state nothing and keep
# the enclosing setting, as
# ``font-optical-sizing`` inherits; the ``font``
# shorthand is not read, so its resetting of
# optical sizing is not modelled, and a stated
# variation axis is not read either, and a
# stated CSS ``font-variant-emoji`` (the passage
# whose hearts or copyright signs are set as
# text, the one whose are set as emoji) as one
# ``font-variant-emoji:<setting>`` entry carrying
# only ``normal``, ``text``, ``emoji``, or
# ``unicode`` (see
# ``normalize_font_variant_emoji``) — ``normal``
# is the initial setting, so a stated ``initial``
# states that same ``normal`` again, while
# ``inherit``/``unset`` state nothing and keep
# the enclosing setting, as
# ``font-variant-emoji`` inherits; the
# ``font-variant`` shorthand's own emoji keywords
# and its resetting of this setting are not
# modelled, and neither is the ``font``
# shorthand's resetting of it; the setting only
# governs characters with both a text and an
# emoji presentation, so elsewhere — and in a
# browser without support for the property — it
# changes nothing shown, and a
# stated CSS ``text-rendering`` (the display
# heading set for geometric precision, the
# dense passage set for legibility, the label
# set for speed) as one
# ``text-rendering:<setting>`` entry carrying
# only ``auto``, ``optimizeSpeed``,
# ``optimizeLegibility``, or
# ``geometricPrecision`` in canonical camelCase
# however the book cased it (see
# ``normalize_text_rendering``) — ``auto`` is
# the explicit reset, riding as stated so a
# passage stated back to ``auto`` inside one
# stated ``optimizeLegibility`` keeps its own
# showing, while ``inherit``/``initial``/
# ``unset`` state nothing and keep the
# enclosing setting, as ``text-rendering``
# inherits; a keyword beside another, a keyword
# twice, ``revert``, quoted or functional values
# (``var()``, ``calc()``, ``url()``), and
# vendor-prefixed spellings are not read: an
# unread value states nothing, so the words
# beside it still show with the setting already
# carried. The setting only hints how the
# browser sets the words, so where it has no
# such trade-off to make — and in a browser
# without support for the property — it
# changes nothing shown; and a stated CSS
# ``ruby-position`` (the annotation set below
# its base, as some books state furigana or a
# gloss, or between the base's characters, or
# over/under with a stated side in vertical
# text) as one ``ruby-position:<position>``
# entry carrying only ``under``,
# ``inter-character``, ``over left``,
# ``over right``, ``under left``, or
# ``under right`` in canonical order however
# the book ordered or cased them (see
# ``normalize_ruby_position``) — ``over``
# alone is the initial position, so it rides
# as no entry at all and is read only as the
# reset that takes an enclosing position away,
# a stated ``initial`` stating that same
# ``over`` again, as ``ruby-position``
# inherits; ``inherit``/``unset`` state
# nothing and keep the enclosing position, and
# a keyword beside an unallowed one, a keyword
# twice, a lone ``left``/``right``,
# ``inter-character`` beside a side, ``revert``,
# quoted or functional values (``var()``,
# ``calc()``, ``url()``), and vendor-prefixed
# spellings are not read: an unread value
# states nothing, so the words beside it still
# show with the position already carried. The
# position only places a ruby annotation the
# book itself states — no annotation is
# invented — so elsewhere, and in a browser
# without ruby layout support for it, it
# changes nothing shown; and a stated CSS
# ``ruby-align`` (the annotation spread
# against its base as the book states it when
# their lengths differ — flush with the start,
# centred, or spread to the edges) as one
# ``ruby-align:<alignment>`` entry carrying
# only ``start``, ``center``, or
# ``space-between`` however the book cased it
# (see ``normalize_ruby_align``) —
# ``space-around`` is the initial alignment,
# so it rides as no entry at all and is read
# only as the reset that takes an enclosing
# alignment away, a stated ``initial``
# stating that same ``space-around`` again,
# as ``ruby-align`` inherits; there is no
# ``normal`` alignment, and ``inherit``/
# ``unset`` state nothing and keep the
# enclosing alignment, and a keyword beside
# another, a keyword twice, ``revert``,
# quoted or functional values (``var()``,
# ``calc()``, ``url()``), and vendor-prefixed
# spellings are not read: an unread value
# states nothing, so the words beside it
# still show with the alignment already
# carried. The alignment only spreads a ruby
# annotation the book itself states — no
# annotation is invented — so elsewhere, and
# in a browser without ruby layout support
# for it, it changes nothing shown;
# and a stated CSS ``tab-size`` (how wide a tab
# character is set, as a code block states it)
# as one ``tab-size:<size>`` entry carrying only
# the canonical bounded size — a plain
# non-negative number up to 64, or a length in
# px (up to 512), em/rem (up to 32), or ch (up
# to 64), leading ``+``/zeros and trailing
# fraction zeros stripped and the unit
# lowercased however the book cased it (see
# ``normalize_tab_size``) — ``8`` is the initial
# size, so it rides as no entry at all and is
# read only as the reset that takes an
# enclosing size away, a stated ``normal`` or
# ``initial`` stating that same ``8`` again, as
# ``tab-size`` inherits; ``inherit``/``unset``
# state nothing and keep the enclosing size,
# and a negative or over-bound size, a size
# beside another, a size twice, ``revert``,
# quoted or functional values (``var()``,
# ``calc()``, ``url()``), other units, and
# vendor-prefixed spellings are not read: an
# unread value states nothing, so the words
# beside it still show with the size already
# carried. The size only widens or narrows tab
# characters the book itself states — no tab is
# invented — so where a passage has none, as in
# most prose, it changes nothing shown;
# and a stated CSS ``caption-side`` (which side
# of its table the book places the table
# caption on) as one ``caption-side:<side>``
# entry carrying only the allowlisted keyword
# ``bottom`` — ``top`` is the initial side, so
# it rides as no entry at all and is read only
# as the reset that takes an enclosing side
# away, a stated ``initial`` stating that same
# ``top`` again, as ``caption-side`` inherits;
# ``inherit``/``unset`` state nothing and keep
# the enclosing side, and the older
# ``left``/``right`` sides (not in the current
# table model), a keyword beside another, a
# keyword twice, ``revert``, quoted or
# functional values (``var()``, ``calc()``,
# ``url()``), and vendor-prefixed spellings are
# not read: an unread value states nothing, so
# the words beside it still show with the side
# already carried. The side only places a
# table caption the book itself states — no
# caption is invented — and this reader
# rebuilds a caption as a paragraph of its own
# outside the table grid, so the carried side
# does not move it in the current layout;
# elsewhere it changes nothing shown;
# and a stated CSS ``empty-cells`` (whether
# the borders and backgrounds of the book's
# empty table cells are shown) as one
# ``empty-cells:<value>`` entry carrying only
# the allowlisted keyword ``hide`` — ``show``
# is the initial value, so it rides as no
# entry at all and is read only as the reset
# that takes an enclosing value away, a
# stated ``initial`` stating that same
# ``show`` again, as ``empty-cells`` inherits;
# ``inherit``/``unset`` state nothing and keep
# the enclosing value, and a keyword beside
# another, a keyword twice, ``revert``, quoted
# or functional values (``var()``, ``calc()``,
# ``url()``), and vendor-prefixed spellings are
# not read: an unread value states nothing, so
# the words beside it still show with the
# value already carried. The value only
# governs empty table cells the book itself
# states — no cell is invented — and an empty
# cell carries no run of words for it to ride
# on, so the carried value does not hide any
# cell's borders or background in the current
# layout; elsewhere it changes nothing shown;
# and a stated CSS ``border-collapse``
# (whether adjoining table cell borders are
# merged into one) as one
# ``border-collapse:<value>`` entry carrying
# only the allowlisted keyword ``collapse`` —
# ``separate`` is the initial value, so it
# rides as no entry at all and is read only
# as the reset that takes an enclosing value
# away, a stated ``initial`` stating that
# same ``separate`` again, as
# ``border-collapse`` inherits;
# ``inherit``/``unset`` state nothing and
# keep the enclosing value, and a keyword
# beside another, a keyword twice,
# ``revert``, quoted or functional values
# (``var()``, ``calc()``, ``url()``), and
# vendor-prefixed spellings are not read: an
# unread value states nothing, so the words
# beside it still show with the value already
# carried. The value only governs table cell
# borders the book itself states — no border
# is invented — and this reader's own table
# layout collapses borders by default, the
# carried value riding on the run's span, so
# a stated ``separate`` does not separate the
# table's borders in the current layout;
# elsewhere it changes nothing shown;
# and a stated CSS ``table-layout`` (how the
# book's table column widths are sized) as
# one ``table-layout:<value>`` entry carrying
# only the allowlisted keyword ``fixed`` —
# ``auto`` is the initial value, so it rides
# as no entry at all and is read only as the
# reset that takes a carried value away, a
# stated ``initial`` stating that same
# ``auto`` again. ``table-layout`` does not
# inherit, so — as with ``float`` — the value
# rides the runs inside the element stating
# it (the table's cells, the container's
# words) until that element closes and the
# enclosing value resumes, a nested stated
# value replacing it for its own passage;
# ``inherit``/``unset`` state nothing and
# keep the value already carried, and a
# keyword beside another, a keyword twice,
# ``revert``, quoted or functional values
# (``var()``, ``calc()``, ``url()``), and
# vendor-prefixed spellings are not read: an
# unread value states nothing, so the words
# beside it still show with the value already
# carried. This reader rebuilds tables in
# its own grid and the carried value rides
# on the run's span, so a stated ``fixed``
# only governs column sizing where the
# browser applies it to the rebuilt table,
# and does not by itself size that table's
# columns in the current layout; elsewhere
# it changes nothing shown;
# and a stated CSS ``border-spacing`` (how
# far apart adjoining table cell borders
# sit when they are kept separate) as one
# ``border-spacing:<value>`` entry carrying
# only one canonical bounded length, or a
# horizontal and a vertical one — a length
# in px (up to 512), em/rem (up to 32), or
# ch (up to 64), or a unitless ``0``, a
# leading ``+``/zeros and trailing fraction
# zeros stripped and the unit lowercased
# however the book cased it, the stated
# arity kept (see
# ``normalize_border_spacing``) — ``0`` is
# the initial value, so it rides as no
# entry at all and is read only as the
# reset that takes an enclosing value away,
# a stated ``initial`` stating that same
# ``0`` again, as ``border-spacing``
# inherits; ``inherit``/``unset`` state
# nothing and keep the enclosing value, and
# a negative or over-bound length, a
# unitless nonzero length, a percentage,
# more than two lengths, ``revert``, quoted
# or functional values (``var()``,
# ``calc()``, ``url()``), other units, and
# vendor-prefixed spellings are not read:
# an unread value states nothing, so the
# words beside it still show with the value
# already carried. The value only spaces
# table cell borders the book itself states
# — no spacing is invented — and this
# reader rebuilds tables with
# ``border-collapse: collapse`` by default,
# where spacing has no effect, the carried
# value riding on the run's span, so it
# does not space the rebuilt table's cells
# in the current layout; elsewhere it
# changes nothing shown;
# and a stated CSS ``list-style-position``
# (where a list item's marker sits) as one
# ``list-style-position:<value>`` entry
# carrying only the allowlisted keyword
# ``inside`` — the marker flowing with the
# item's text — ``outside``, the hanging
# marker, being the initial value, so it
# rides as no entry at all and is read only
# as the reset that takes an enclosing value
# away, a stated ``initial`` stating that
# same ``outside`` again, as
# ``list-style-position`` inherits;
# ``inherit``/``unset`` state nothing and
# keep the enclosing value, and a keyword
# beside another, a keyword twice,
# ``revert``, quoted or functional values
# (``var()``, ``calc()``, ``url()``), and
# vendor-prefixed spellings are not read: an
# unread value states nothing, so the words
# beside it still show with the value already
# carried. The ``list-style`` shorthand
# states this value together with the marker
# style, expanded to the two longhands in
# declaration order and resetting whichever
# it omits (``disc``/``outside``), as CSS
# states it; a shorthand naming an image
# other than ``none`` — a ``url()`` this
# reader never fetches or emits — or an
# unread marker style states nothing at all.
# The value only positions a marker
# the book itself states — no marker is
# invented — and this reader rebuilds lists
# in its own markup, the carried value riding
# on the run's span, so it may not move the
# rebuilt marker in the current layout;
# elsewhere it changes nothing shown;
# and a stated CSS ``text-overflow`` (how
# text cut off where it overflows its box
# is marked) as one
# ``text-overflow:<value>`` entry carrying
# only the allowlisted keyword
# ``ellipsis`` — ``clip`` is the initial
# value, so it rides as no entry at all
# and is read only as the reset that takes
# a carried value away, a stated
# ``initial`` stating that same ``clip``
# again. ``text-overflow`` does not
# inherit, so — as with ``float`` — the
# value rides the runs inside the element
# stating it (the container's words, the
# cell's) until that element closes and
# the enclosing value resumes, a nested
# stated value replacing it for its own
# passage; ``inherit``/``unset`` state
# nothing and keep the value already
# carried, and a keyword beside another
# (the two-value form included), a keyword
# twice, a quoted string value (the book's
# own truncation string is never emitted),
# ``revert``, functional values
# (``var()``, ``calc()``, ``url()``), and
# vendor-prefixed spellings are not read:
# an unread value states nothing, so the
# words beside it still show with the
# value already carried. The value only
# has visual effect when content
# overflows a non-wrapping box, which
# this reader's rebuilt wrapping layout
# generally does not produce, so the
# carried value may not visibly truncate
# anything; no truncation is invented;
# and a stated CSS ``font-size-adjust``
# (the x-height ratio the book asks a
# fallback font to be scaled to, so the
# text stays legible when the first-choice
# font is missing) as one
# ``font-size-adjust:<value>`` entry
# carrying only the canonical bounded
# number — a plain non-negative number
# from 0 to 2, a leading ``+``/zeros and
# trailing fraction zeros stripped (see
# ``normalize_font_size_adjust``) — or
# ``from-font``, the first-choice font's
# own ratio. ``none`` is the initial value,
# so it rides as no entry at all and is
# read only as the reset that takes an
# enclosing value away, a stated
# ``initial`` stating that same ``none``
# again, as ``font-size-adjust`` inherits;
# ``inherit``/``unset`` state nothing and
# keep the enclosing value, and a negative
# or over-bound number, a percentage, a
# unit, an exponent form, a metric-named
# form (``ex-height``/``cap-height``/
# ``ch-width``/``ic-width``/``ic-height``
# before the number or ``from-font``), a
# value beside another, a value twice,
# ``revert``, quoted or functional values
# (``var()``, ``calc()``, ``url()``), and
# vendor-prefixed spellings are not read:
# an unread value states nothing, so the
# words beside it still show with the
# value already carried. The ``font``
# shorthand is not read, so its resetting
# of this value is not modelled. The value
# only scales a fallback font the browser
# substitutes — no font is invented or
# kept — so where the browser lacks
# support for it (``from-font`` is the
# newer value) or the stated ratio already
# matches the font in use, it changes
# nothing shown;
# and a stated CSS ``text-spacing-trim``
# (how much of the built-in spacing
# around CJK fullwidth punctuation the
# book asks the browser to trim) as one
# ``text-spacing-trim:<value>`` entry
# carrying only the one allowlisted
# keyword — ``normal``, ``space-all``,
# ``space-first``, ``trim-start``,
# ``trim-both``, or ``trim-all``,
# lowercase however the book cased it
# (see ``normalize_text_spacing_trim``).
# ``normal`` is the initial value and
# rides as stated, a stated ``initial``
# stating that same ``normal`` again, as
# ``text-spacing-trim`` inherits, so a
# passage stated back to ``normal``
# inside one stated ``trim-all`` keeps
# its own showing; ``inherit``/``unset``
# state nothing and keep the enclosing
# value, and a keyword beside another, a
# keyword twice, ``revert``, quoted or
# functional values (``var()``,
# ``calc()``, ``url()``), and
# vendor-prefixed spellings are not
# read: an unread value states nothing,
# so the words beside it still show with
# the value already carried. No
# shorthand is read as resetting it. The
# value only governs the spacing around
# CJK fullwidth punctuation, so
# elsewhere — and in a browser without
# support for the property — it changes
# nothing shown;
# and a stated CSS ``text-autospace``
# (whether the browser puts a small
# automatic space between CJK ideographs
# and neighbouring Latin letters, digits,
# or punctuation) as one
# ``text-autospace:<value>`` entry
# carrying only ``no-autospace``, or the
# allowlisted tokens
# ``ideograph-alpha``,
# ``ideograph-numeric``, and
# ``punctuation`` in that canonical
# order, each at most once, however the
# book ordered or cased them (see
# ``normalize_text_autospace``).
# ``normal`` is the initial value and
# rides unstated, a stated ``initial``
# stating that same ``normal`` again, as
# ``text-autospace`` inherits, so a
# passage stated back to ``normal``
# inside one stated ``no-autospace``
# keeps its own showing by stating
# nothing; ``inherit``/``unset`` state
# nothing and keep the enclosing value,
# and a token twice, ``normal`` or
# ``no-autospace`` beside another token,
# ``revert``, quoted or functional
# values (``var()``, ``calc()``,
# ``url()``), and vendor-prefixed
# spellings are not read: an unread
# value states nothing, so the words
# beside it still show with the value
# already carried. No shorthand is read
# as resetting it. The value only
# governs the spacing between CJK
# ideographs and neighbouring Latin
# letters, digits, or punctuation, so
# elsewhere — and in a browser without
# support for the property — it changes
# nothing shown;
# and a stated CSS ``unicode-bidi``
# (how the passage takes part in the
# bidirectional ordering of
# mixed-direction text) as one
# ``unicode-bidi:<value>`` entry
# carrying only that one allowlisted
# keyword, ``embed``, ``isolate``,
# ``bidi-override``,
# ``isolate-override``, or
# ``plaintext``, lowercase however the
# book cased it (see
# ``normalize_unicode_bidi``).
# ``normal`` is the initial value and
# rides unstated, a stated ``initial``
# stating that same ``normal`` again;
# ``unicode-bidi`` does not inherit,
# so the value rides the runs inside
# the element stating it until that
# element closes, as with ``float``,
# and ``unset`` — which for a
# property that does not inherit
# states the initial value — resets
# it the same way, while ``inherit``
# states nothing and keeps the
# carried (enclosing) value, and a
# keyword beside another, a keyword
# twice, ``revert``, quoted or
# functional values (``var()``,
# ``calc()``, ``url()``), and
# vendor-prefixed spellings are not
# read: an unread value states
# nothing, so the words beside it
# still show with the value already
# carried. No shorthand is read as
# resetting it. The value only
# governs the bidirectional ordering
# of mixed-direction text, so in
# single-direction text — and where
# no direction is stated for the
# values that act on one — it
# changes nothing shown; the
# ``<bdi>``/``<bdo>`` elements are
# still not read (documented limit);
# and a stated CSS ``image-rendering``
# (how the browser scales the book's
# images when it shows them larger or
# smaller than their own size) as one
# ``image-rendering:<value>`` entry
# carrying only that one allowlisted
# keyword, ``auto``, ``smooth``,
# ``high-quality``, ``crisp-edges``, or
# ``pixelated``, lowercase however the
# book cased it (see
# ``normalize_image_rendering``).
# ``auto`` is the initial value and
# rides as stated, a stated ``initial``
# stating that same ``auto`` again, as
# ``image-rendering`` inherits, so an
# image stated back to ``auto`` inside
# a container stated ``pixelated``
# keeps its own scaling; the entry
# rides the runs as the inherited value
# and is stamped on each image inside
# the passage, the image's own stated
# value winning, so the reader can emit
# it on the ``<img>`` it already shows.
# ``inherit``/``unset`` state nothing
# and keep the enclosing value, and a
# keyword beside another, a keyword
# twice, ``revert``, quoted or
# functional values (``var()``,
# ``calc()``, ``url()``), and
# vendor-prefixed spellings are not
# read: an unread value states nothing,
# so the images beside it still show
# with the value already carried. No
# shorthand is read as resetting it.
# The value only governs how the
# browser scales images the reader
# already renders — no image is
# invented or upscaled by the reader —
# so at an image's own size, and in a
# browser without support for the
# property, it changes nothing shown;
# and a stated CSS ``object-fit``
# (how the browser fits the book's
# images into their box) as one
# ``object-fit:<value>`` entry
# carrying only that one allowlisted
# keyword, ``fill``, ``contain``,
# ``cover``, ``none``, or
# ``scale-down``, lowercase however the
# book cased it (see
# ``normalize_object_fit``).
# ``fill`` is the initial value and
# rides as stated, a stated ``initial``
# stating that same ``fill`` again, so
# an image stated back to ``fill``
# inside a container stated ``cover``
# keeps its own fitting; the entry
# rides the runs inside the element
# stating it — ``object-fit`` does not
# inherit, so, as with ``float``, the
# carried value rides only inside that
# element — and is stamped on each
# image inside the passage, the
# image's own stated value winning, so
# the reader can emit it on the
# ``<img>`` it already shows.
# ``inherit``/``unset`` state nothing
# and keep the enclosing value, and a
# keyword beside another, a keyword
# twice, ``revert``, quoted or
# functional values (``var()``,
# ``calc()``, ``url()``), and
# vendor-prefixed spellings are not
# read: an unread value states nothing,
# so the images beside it still show
# with the value already carried. No
# shorthand is read as resetting it.
# The value only governs how the
# browser fits images the reader
# already renders into their box — no
# image is invented or cropped by the
# reader — so where the box follows
# the image's own size and shape, and
# in a browser without support for the
# property, it changes nothing shown;
# and a stated CSS ``object-position``
# (where inside its box the browser
# places the book's images) as one
# ``object-position:<value>`` entry
# carrying only its canonical form:
# one or two tokens, each
# ``left``/``center``/``right``/
# ``top``/``bottom`` or a percentage
# from ``0%`` to ``100%`` (bounded
# decimals, canonicalized), lowercase
# however the book cased it, a keyword
# pair written horizontal first
# however the book ordered it
# (``top left`` read as ``left top``),
# a single token carried as stated
# (``left`` alone, as CSS reads it,
# placing the image at the left and
# centred vertically), and a
# percentage pair keeping its stated
# order, the first across and the
# second down (see
# ``normalize_object_position``).
# ``50% 50%`` is the initial value and
# rides as stated, a stated
# ``initial`` stating that same
# ``50% 50%`` again, so an image
# stated back to it inside a
# container stated ``left top`` keeps
# its own placing; the entry rides
# the runs inside the element stating
# it — ``object-position`` does not
# inherit, so, as with ``float``, the
# carried value rides only inside
# that element — and is stamped on
# each image inside the passage, the
# image's own stated value winning,
# so the reader can emit it on the
# ``<img>`` it already shows.
# ``inherit``/``unset`` state nothing
# and keep the enclosing value, and
# lengths, the three- and four-token
# offset forms, a keyword twice or
# beside its opposite on the same
# axis, ``revert``, quoted or
# functional values (``var()``,
# ``calc()``, ``url()``), and
# vendor-prefixed spellings are not
# read: an unread value states
# nothing, so the images beside it
# still show with the value already
# carried. No shorthand is read as
# resetting it. The value only
# governs where the browser places
# images the reader already renders
# inside their box — it matters when
# ``object-fit`` crops or
# letterboxes, and no image is
# invented or cropped by the reader
# — so at an image's natural size,
# where the box follows the image's
# own size and shape, and in a
# browser without support for the
# property, it may change nothing
# shown;
# and a stated CSS ``aspect-ratio``
# (the shape the browser gives the
# box of the book's images and
# containers) as one
# ``aspect-ratio:<value>`` entry
# carrying only its canonical form:
# ``auto``, a bounded ratio such as
# ``4 / 3`` (each side a bounded
# positive number, the quotient
# itself bounded, padding dropped
# and a whole-number ratio reduced),
# or ``auto`` beside that ratio,
# written ``auto`` first however the
# book ordered it (see
# ``normalize_aspect_ratio``).
# ``auto`` is the initial value and
# rides as stated, a stated
# ``initial`` stating that same
# ``auto`` again, so an image stated
# back to it inside a container
# stated ``4 / 3`` keeps its own
# shape; the entry rides the runs
# inside the element stating it —
# ``aspect-ratio`` does not inherit,
# so, as with ``float``, the carried
# value rides only inside that
# element — and is stamped on each
# image inside the passage, the
# image's own stated value winning,
# so the reader can emit it on the
# ``<img>`` it already shows.
# ``inherit``/``unset`` state nothing
# and keep the enclosing value, and
# a ratio stated twice, ``auto``
# twice or beside anything but one
# ratio, a zero, negative, or
# out-of-bounds side or quotient,
# ``revert``, quoted or functional
# values (``var()``, ``calc()``,
# ``url()``), and vendor-prefixed
# spellings are not read: an unread
# value states nothing, so the
# images beside it still show with
# the value already carried. No
# shorthand is read as resetting it.
# The value only governs the shape
# of the box of images and passages
# the reader already renders — no
# image is invented or resized by
# the reader, and the container box
# itself is not recreated — so
# where the box follows the image's
# own size and shape, and in a
# browser without support for the
# property, it may change nothing
# shown;
# and a stated CSS
# ``image-orientation`` (whether the
# browser applies the EXIF
# orientation metadata of the book's
# images when it shows them) as one
# ``image-orientation:<value>``
# entry carrying only that one
# allowlisted keyword, ``none`` or
# ``from-image``, lowercase however
# the book cased it (see
# ``normalize_image_orientation``).
# ``from-image`` is the initial
# value and rides as stated, a
# stated ``initial`` stating that
# same ``from-image`` again, so an
# image stated back to it inside a
# container stated ``none`` keeps
# its own orientation handling; the
# entry rides the runs inside the
# element stating it —
# ``image-orientation`` does not
# inherit, so, as with ``float``,
# the carried value rides only
# inside that element — and is
# stamped on each image inside the
# passage, the image's own stated
# value winning, so the reader can
# emit it on the ``<img>`` it
# already shows. ``inherit``/
# ``unset`` state nothing and keep
# the enclosing value, and the
# deprecated angle and flip forms, a
# keyword beside another, a keyword
# twice, ``revert``, quoted or
# functional values (``var()``,
# ``calc()``, ``url()``), and
# vendor-prefixed spellings are not
# read: an unread value states
# nothing, so the images beside it
# still show with the value already
# carried. No shorthand is read as
# resetting it. The value only
# governs whether the browser
# applies EXIF orientation to
# images the reader already renders
# — no image is invented or rotated
# by the reader — so an image
# without EXIF orientation
# metadata, and a browser without
# support for the property, is
# unaffected;
# and a stated CSS ``box-sizing``
# (whether a stated width or height
# covers the content alone or the
# padding and border too — the
# universal-selector reset many
# books state for every box) as one
# ``box-sizing:<value>`` entry
# carrying only that one
# allowlisted keyword,
# ``content-box`` or ``border-box``,
# lowercase however the book cased
# it (see ``normalize_box_sizing``).
# ``content-box`` is the initial
# value and rides as stated, a
# stated ``initial`` stating that
# same ``content-box`` again, so an
# image stated back to it inside a
# container stated ``border-box``
# keeps its own sizing; the entry
# rides the runs inside the element
# stating it — ``box-sizing`` does
# not inherit, so, as with
# ``float``, the carried value
# rides only inside that element —
# and is stamped on each image
# inside the passage, the image's
# own stated value winning, so the
# reader can emit it on the
# ``<img>`` it already shows.
# ``inherit``/``unset`` state
# nothing and keep the enclosing
# value, and a keyword beside
# another, a keyword twice,
# ``revert``, quoted or functional
# values (``var()``, ``calc()``,
# ``url()``), and vendor-prefixed
# spellings are not read: an unread
# value states nothing, so the
# images beside it still show with
# the value already carried. No
# shorthand is read as resetting
# it. The value only governs how a
# stated width or height is counted
# for boxes the reader already
# renders with width, border, or
# padding — no box, width, border,
# or padding is invented by the
# reader, and the container box
# itself is not recreated — so
# where a box states no width or
# height, or has no padding or
# border to count, and in a browser
# without support for the property,
# it may change nothing shown;
# and a stated CSS
# ``text-size-adjust`` (how much the
# book asks a mobile browser to
# inflate its text when it
# autosizes it for a small screen —
# the ``100%`` many books state so
# their text is not inflated past
# the size they set, or ``none`` to
# forbid the inflation outright) as
# one ``text-size-adjust:<value>``
# entry carrying only ``none``,
# ``auto``, or the canonical bounded
# percentage — a plain non-negative
# percentage from 0% to 1000%, a
# leading ``+``/zeros and trailing
# fraction zeros stripped (see
# ``normalize_text_size_adjust``).
# ``auto`` is the initial value and
# rides as stated, a stated
# ``initial`` stating that same
# ``auto`` again, as
# ``text-size-adjust`` inherits, so
# a passage stated back to ``auto``
# inside one stated ``none`` keeps
# its own showing; ``inherit``/
# ``unset`` state nothing and keep
# the enclosing value, and a
# negative or over-bound
# percentage, a unit other than
# ``%``, a bare number, an exponent
# form, a value beside another, a
# value twice, ``revert``, quoted
# or functional values (``var()``,
# ``calc()``, ``url()``), and
# vendor-prefixed spellings are not
# read: an unread value states
# nothing, so the words beside it
# still show with the value already
# carried. No shorthand is read as
# resetting it. The value only
# governs mobile text autosizing —
# no size is invented by the
# reader — so on a desktop
# browser, which may ignore the
# property, and where no autosizing
# happens, it changes nothing
# shown;
# and a
# stated positive CSS ``letter-spacing`` (the chapter heading
# tracked out by class) as ``spaced`` and a stated positive CSS
# ``word-spacing`` (the wide-set title) as ``word-spaced`` —
# the stated length itself is not kept, only that the words
# are spaced; and a stated relative CSS ``font-size`` (the
# chapter number set large by class, the footnote set small)
# as ``large``/``small`` — the stated size itself is not kept,
# only that the words are larger or smaller than the text
# around them, shown at one fixed step each way; and a stated
# CSS ``font-family`` whose first
# generic family is ``monospace``/``ui-monospace`` (the
# typewriter letter, the terminal transcript set by class) as
# ``mono`` — only the generic word is read, never a named
# family, so no font name from the book reaches the page, and
# a stated family whose first generic is another kind (or
# ``initial``) switches monospace off over inheritance and
# over a ``<code>``/``<kbd>``/``<samp>`` tag, as in a browser;
# and a stated CSS ``float`` (the drop cap opening a chapter,
# the pull quote or sidebar set beside the prose with the
# following text wrapping around it) as
# ``float-left``/``float-right`` — only the side is read,
# never the stated width or margins, shown at one fixed
# width, and ``none`` returns words an enclosing element
# floated to the flow (see _FLOATS); and a stated text
# direction — ``dir="rtl"`` on
# an Arabic/Hebrew/Persian/Urdu chapter or quotation, or CSS
# ``direction: rtl`` by class, and ``ltr`` where a nested
# passage switches back — as ``rtl``/``ltr``, so the reader
# can set the run (and its block) in the direction the book
# states instead of flattening it left-to-right; and a
# stated CSS ``writing-mode`` — ``vertical-rl`` on a
# Japanese/CJK chapter (columns running top-to-bottom,
# right to left), ``vertical-lr`` on a Mongolian one, and
# ``horizontal-tb`` where a nested passage switches back —
# as ``writing-vertical-rl``/``writing-vertical-lr``/
# ``writing-horizontal-tb``, so the reader can set the run
# (and its block) in the mode the book states instead of
# flattening it horizontal; the ``sideways-rl``/
# ``sideways-lr`` values are not read (documented
# limit); and a stated CSS ``text-orientation`` —
# ``upright`` where a vertical passage sets its Latin
# words and digits upright instead of turned, ``mixed``
# where a nested passage returns to the usual mixed
# setting, ``sideways`` where the words turn with the
# column — as ``orientation-upright``/
# ``orientation-mixed``/``orientation-sideways``, so a
# vertical column keeps the glyph setting the book
# states instead of the browser's mixed default; the
# ``sideways-left`` value is not read (documented
# limit); and a stated CSS ``text-combine-upright`` —
# ``all`` where a short run (a year, a number) is set
# horizontally inside a vertical column
# (tate-chu-yoko), ``digits 2``/``digits 3``/
# ``digits 4`` where only a run of that many digits
# combines, ``none`` where a nested passage returns to
# the column's usual setting — as ``combine-all``/
# ``combine-digits-2``/``combine-digits-3``/
# ``combine-digits-4``/``combine-none``, so the combined
# run stays combined instead of stacking digit over
# digit; the vendor-prefixed ``-webkit-text-combine``/
# ``-epub-text-combine`` spellings are not read
# (documented limit); and a stated CSS
# ``overflow-wrap`` — ``break-word``/``anywhere`` where a
# long URL or identifier must break rather than overflow
# a narrow screen — as
# ``overflow-wrap-break-word``/``overflow-wrap-anywhere``
# (the legacy ``word-wrap`` name is the same property
# and is read as it), and a stated CSS ``word-break`` —
# ``break-all`` where CJK or identifier text may break
# between any characters, ``keep-all`` where it must
# not — as ``word-break-all``/``word-break-keep-all``;
# the initial ``normal`` of either rides unstated but
# stating it resets an inherited breaking, as both
# properties inherit, and the deprecated
# ``word-break: break-word`` is read as the setting it
# names in a browser — ``word-break: normal`` with
# ``overflow-wrap: anywhere``; and a
# stated language — ``lang``/``xml:lang`` on the chapter, a
# block, or a foreign passage inside one — as one
# ``lang:<tag>`` entry carrying only the normalized tag
# (see ``normalize_language_tag``), so hyphenation and
# screen readers use the passage's own language; and ruby —
# ``ruby`` for words inside ``<ruby>``/``<rb>`` (the base) and
# ``rt`` for words inside ``<rt>``/``<rtc>`` (the annotation
# over it) — rides the same run machinery only until the
# paragraph is built, where consecutive ruby runs coalesce
# into one :class:`EpubRuby` and the two words are stripped
# from its parts' emphasis, so they never render as emphasis
# of their own; everything
# and a stated CSS ``color`` — the red-letter passage
# set by class — as one ``text-color:<colour>`` entry
# carrying only the canonical colour it names (see
# ``normalize_text_color``); everything else about the
# book's inline markup (named font families) stays
# unread.
_EMPHASIS_KINDS = frozenset(
    {"em", "strong", "sub", "sup", "code", "small", "s",
     "mark", "q", "abbr", "dfn", "cite", "kbd", "var",
     "ins", "samp", "u", "overline", "upper", "lower",
     "capitalize", "small-caps", "all-small-caps", "spaced",
     "word-spaced", "large", "mono", "rtl", "ltr", "ruby", "rt",
     "float-left", "float-right", "condensed", "expanded",
     "hyphens-auto", "hyphens-none",
     "overflow-wrap-break-word", "overflow-wrap-anywhere",
     "word-break-all", "word-break-keep-all",
     "decoration-double",
     "decoration-dotted", "decoration-dashed",
     "decoration-wavy", "decoration-thickness-004",
     "decoration-thickness-006", "decoration-thickness-009",
     "decoration-thickness-013", "decoration-thickness-019",
     "decoration-thickness-028",
     "decoration-thickness-from-font",
     "decoration-skip-ink-none", "writing-vertical-rl",
     "writing-vertical-lr", "writing-horizontal-tb",
     "orientation-upright", "orientation-mixed",
     "orientation-sideways", "combine-all", "combine-none",
     "combine-digits-2", "combine-digits-3",
     "combine-digits-4"})

# The only word-breaking settings a run may carry. A book
# states ``overflow-wrap: break-word``/``anywhere`` (the
# legacy ``word-wrap`` name is the same property) where a
# long URL or identifier must break instead of overflowing
# the line, and ``word-break: break-all``/``keep-all``
# where CJK or identifier text may or must not break
# between characters, inline or by class, on the chapter,
# a container, a paragraph, or an inline span; either way
# only these words survive, so nothing of the book's CSS
# text itself reaches the page. The initial ``normal`` of
# either property rides as no word at all — it is read
# only as the reset that takes an enclosing breaking
# away, as both properties inherit. The deprecated
# ``word-break: break-word`` states the pair a browser
# computes for it: ``word-break: normal`` with
# ``overflow-wrap: anywhere``.
_OVERFLOW_WRAP_VALUES = {"normal", "break-word", "anywhere"}
_WORD_BREAK_VALUES = {"normal", "break-all", "keep-all"}
_OVERFLOW_WRAP_KINDS = frozenset(
    {"overflow-wrap-break-word", "overflow-wrap-anywhere"})
_WORD_BREAK_KINDS = frozenset(
    {"word-break-all", "word-break-keep-all"})


def _with_word_breaking(emphasis: frozenset,
                        overflow_wrap: str = "",
                        word_break: str = "") -> frozenset:
    """``emphasis`` with its word breaking replaced by a
    stated one ("" keeps the carried setting, as both
    properties inherit until a nested element states its
    own — ``normal`` the stated reset back to the usual
    breaking, riding as no word)."""
    if overflow_wrap in _OVERFLOW_WRAP_VALUES:
        emphasis = emphasis - _OVERFLOW_WRAP_KINDS
        if overflow_wrap != "normal":
            emphasis = emphasis | {
                f"overflow-wrap-{overflow_wrap}"}
    if word_break in _WORD_BREAK_VALUES:
        emphasis = emphasis - _WORD_BREAK_KINDS
        if word_break != "normal":
            emphasis = emphasis | {
                {"break-all": "word-break-all",
                 "keep-all": "word-break-keep-all"}[
                     word_break]}
    return emphasis


# The only writing modes a block, cell, or run may carry.
# A vertical book states ``writing-mode: vertical-rl``
# (Japanese/CJK) or ``vertical-lr`` (Mongolian) inline or
# by class, on the chapter, a container, a paragraph, or
# an inline span, and a nested horizontal passage states
# ``horizontal-tb`` the same way; either way only one of
# these three words survives, so nothing of the book's CSS
# text itself reaches the page. ``sideways-rl``/
# ``sideways-lr`` and vendor-prefixed spellings state
# nothing this reader honours.
_WRITING_MODES = {"vertical-rl", "vertical-lr",
                  "horizontal-tb"}
_WRITING_KINDS = frozenset(
    f"writing-{mode}" for mode in _WRITING_MODES)

# The only text orientations a block, cell, or run may
# carry. Inside a vertical writing mode a book states
# ``text-orientation: upright`` (Latin words and digits
# set upright in the column), ``mixed`` (the usual
# setting a nested passage returns to), or ``sideways``
# (the words turned with the column) inline or by
# class, on the chapter, a container, a paragraph, or
# an inline span; ``sideways-right`` is the same
# setting as ``sideways`` and is read as it. Either way
# only one of these three words survives, so nothing of
# the book's CSS text itself reaches the page.
# ``sideways-left`` and vendor-prefixed spellings state
# nothing this reader honours. The orientation only
# shows inside a vertical writing mode, but it is
# carried wherever stated, as it inherits into any
# vertical passage nested inside.
_TEXT_ORIENTATIONS = {"upright", "mixed", "sideways"}
_TEXT_ORIENTATION_VALUES = _TEXT_ORIENTATIONS | {
    "sideways-right"}
_ORIENTATION_KINDS = frozenset(
    f"orientation-{value}" for value in _TEXT_ORIENTATIONS)

# The only text combines a block, cell, or run may
# carry. Inside a vertical writing mode a book states
# ``text-combine-upright: all`` on a short run — a
# year, a number, a short Latin word — to set it
# horizontally inside the column (tate-chu-yoko),
# ``digits 2``/``digits 3``/``digits 4`` to combine
# only a run of that many digits, and ``none`` where
# a nested passage returns to the column's usual
# setting, inline or by class, on the chapter, a
# container, a paragraph, or an inline span. Either
# way only one of these five values survives, so
# nothing of the book's CSS text itself reaches the
# page. The vendor-prefixed ``-webkit-text-combine``/
# ``-epub-text-combine`` spellings state nothing this
# reader honours. The combine only shows inside a
# vertical writing mode, but it is carried wherever
# stated, as it is carried into any vertical passage
# nested inside.
_TEXT_COMBINES = {"all", "none", "digits 2", "digits 3",
                  "digits 4"}
_TEXT_COMBINE_ORDER = ("all", "none", "digits 2",
                       "digits 3", "digits 4")
_COMBINE_KIND_BY_VALUE = {
    "all": "combine-all", "none": "combine-none",
    "digits 2": "combine-digits-2",
    "digits 3": "combine-digits-3",
    "digits 4": "combine-digits-4"}
_COMBINE_KINDS = frozenset(_COMBINE_KIND_BY_VALUE.values())


def _stated_writing_mode(emphasis: frozenset) -> str:
    """The writing mode an emphasis set carries, or "".
    Extraction states at most one; a hand-built set
    carrying several gets the first in this fixed order."""
    for mode in ("vertical-rl", "vertical-lr",
                 "horizontal-tb"):
        if f"writing-{mode}" in emphasis:
            return mode
    return ""


def _with_writing_mode(emphasis: frozenset,
                       writing_mode: str) -> frozenset:
    """``emphasis`` with its writing mode replaced by a
    stated one ("" keeps the inherited mode, as
    ``writing-mode`` inherits in a browser until a nested
    element states its own)."""
    if writing_mode in _WRITING_MODES:
        return (emphasis - _WRITING_KINDS) | {
            f"writing-{writing_mode}"}
    return emphasis


def _stated_text_orientation(emphasis: frozenset) -> str:
    """The text orientation an emphasis set carries, or
    "". Extraction states at most one; a hand-built set
    carrying several gets the first in this fixed
    order."""
    for value in ("upright", "mixed", "sideways"):
        if f"orientation-{value}" in emphasis:
            return value
    return ""


def _with_text_orientation(emphasis: frozenset,
                           text_orientation: str) -> frozenset:
    """``emphasis`` with its text orientation replaced by
    a stated one ("" keeps the inherited orientation,
    as ``text-orientation`` inherits in a browser until
    a nested element states its own)."""
    if text_orientation in _TEXT_ORIENTATIONS:
        return (emphasis - _ORIENTATION_KINDS) | {
            f"orientation-{text_orientation}"}
    return emphasis


def _stated_text_combine(emphasis: frozenset) -> str:
    """The text combine an emphasis set carries, or
    "". Extraction states at most one; a hand-built set
    carrying several gets the first in this fixed
    order."""
    for value in _TEXT_COMBINE_ORDER:
        if _COMBINE_KIND_BY_VALUE[value] in emphasis:
            return value
    return ""


def _with_text_combine(emphasis: frozenset,
                       text_combine: str) -> frozenset:
    """``emphasis`` with its text combine replaced by
    a stated one ("" keeps the carried combine, until
    a nested element states its own — ``none`` the
    stated reset back to the column's usual
    setting)."""
    if text_combine in _TEXT_COMBINES:
        return (emphasis - _COMBINE_KINDS) | {
            _COMBINE_KIND_BY_VALUE[text_combine]}
    return emphasis


# The only decoration styles a run may carry. A book states
# ``text-decoration-style: wavy`` (the spelling-error squiggle,
# a name set apart) or ``double``/``dotted``/``dashed`` beside
# its underline/strike/overline, inline or by class, on a
# container, a paragraph, or an inline span, and a nested
# passage states its own the same way; either way only one of
# these words survives, so nothing of the book's CSS text
# itself reaches the page. ``solid`` is the plain line every
# decoration starts as, so it rides as no word at all — it is
# read only as the reset that takes an enclosing style away,
# as ``hyphens: manual`` resets hyphenation. The style only
# shows where a line is drawn, but it is carried wherever
# stated, as a line stated on a nested element is drawn in
# the style stated around it.
_DECORATION_STYLES = {"solid", "double", "dotted", "dashed",
                      "wavy"}
_DECORATION_STYLE_ORDER = ("double", "dotted", "dashed",
                           "wavy")
_DECORATION_STYLE_KINDS = frozenset(
    f"decoration-{style}" for style in _DECORATION_STYLE_ORDER)


def _stated_decoration_style(emphasis: frozenset) -> str:
    """The decoration style an emphasis set carries, or "".
    Extraction states at most one; a hand-built set
    carrying several gets the first in this fixed order."""
    for style in _DECORATION_STYLE_ORDER:
        if f"decoration-{style}" in emphasis:
            return style
    return ""


def _with_decoration_style(emphasis: frozenset,
                           decoration_style: str) -> frozenset:
    """``emphasis`` with its decoration style replaced by a
    stated one ("" keeps the carried style, until a nested
    element states its own — ``solid`` the stated reset back
    to the plain line, riding as no word)."""
    if decoration_style in _DECORATION_STYLES:
        result = emphasis - _DECORATION_STYLE_KINDS
        if decoration_style != "solid":
            result = result | {f"decoration-{decoration_style}"}
        return result
    return emphasis


# The only decoration thicknesses a run may carry. A book
# states ``text-decoration-thickness: 3px`` (the heavy rule
# under a heading, the fine one under a footnote marker) or
# ``from-font`` beside its underline/strike/overline, inline
# or by class, on a container, a paragraph, or an inline
# span, and a nested passage states its own the same way.
# A stated length or percentage is converted approximately
# to em (px against a 16px base, pt at 4/3 px, a percentage
# of the font size), clamped to a sane range, and bucketed
# to the nearest of these fixed steps — the kind names the
# step in hundredths of an em — so only one of these words
# survives and no number from the book's CSS itself reaches
# the page. ``auto`` is the usual weight every decoration
# starts at, so it rides as no word at all — it is read
# only as the reset that takes an enclosing thickness away,
# as ``solid`` resets the style. A zero, negative, unitless,
# non-finite, or vendor-prefixed value states nothing. The
# thickness only shows where a line is drawn, but it is
# carried wherever stated, as the style is.
_DECORATION_THICKNESS_STEPS = (
    ("004", 0.04), ("006", 0.06), ("009", 0.09),
    ("013", 0.13), ("019", 0.19), ("028", 0.28))
_DECORATION_THICKNESS_ORDER = tuple(
    code for code, _em in _DECORATION_THICKNESS_STEPS
) + ("from-font",)
_DECORATION_THICKNESS_KINDS = frozenset(
    f"decoration-thickness-{code}"
    for code in _DECORATION_THICKNESS_ORDER)
_DECORATION_THICKNESS_LENGTH = re.compile(
    r"^\+?(\d+(?:\.\d+)?|\.\d+)(px|em|rem|pt|%)$")


def _decoration_thickness_value(value: str) -> str:
    """One ``text-decoration-thickness`` value reduced to
    "auto", "from-font", a fixed step's code ("004".."028",
    hundredths of an em), or "" when it states nothing this
    reader honours."""
    if value in ("auto", "from-font"):
        return value
    match = _DECORATION_THICKNESS_LENGTH.match(value)
    if match is None:
        return ""
    amount = float(match.group(1))
    if amount == 0 or amount == float("inf"):
        return ""
    unit = match.group(2)
    if unit == "px":
        em = amount / 16
    elif unit == "pt":
        em = amount * 4 / 3 / 16
    elif unit == "%":
        em = amount / 100
    else:
        em = amount
    em = min(max(em, 0.02), 0.40)
    return min(_DECORATION_THICKNESS_STEPS,
               key=lambda step: abs(step[1] - em))[0]


def _stated_decoration_thickness(emphasis: frozenset) -> str:
    """The decoration thickness an emphasis set carries, or
    "". Extraction states at most one; a hand-built set
    carrying several gets the first in this fixed order."""
    for code in _DECORATION_THICKNESS_ORDER:
        if f"decoration-thickness-{code}" in emphasis:
            return code
    return ""


def _with_decoration_thickness(emphasis: frozenset,
                               thickness: str) -> frozenset:
    """``emphasis`` with its decoration thickness replaced
    by a stated one ("" keeps the carried thickness, until
    a nested element states its own — ``auto`` the stated
    reset back to the usual weight, riding as no word)."""
    if thickness == "auto":
        return emphasis - _DECORATION_THICKNESS_KINDS
    if thickness in _DECORATION_THICKNESS_ORDER:
        return (emphasis - _DECORATION_THICKNESS_KINDS) | {
            f"decoration-thickness-{thickness}"}
    return emphasis


# The only decoration colour a run may carry. A book states
# ``text-decoration-color: red`` (the red underline marking
# a correction, the blue rule under a heading) or names the
# colour in the ``text-decoration`` shorthand
# (``underline dotted red``), inline or by class, on a
# container, a paragraph, or an inline span, and a nested
# passage states its own the same way. Only a bounded safe
# subset is read, reduced to one canonical form: a named
# colour from the fixed allowlist the shading reader
# already uses (``_NAMED_COLORS``), ``transparent`` (a line
# the book states but does not show), or a ``#rgb`` /
# ``#rrggbb`` hex value re-emitted as lowercase
# ``#rrggbb`` — so no CSS text from the book itself reaches
# the page, only the canonical colour it names.
# ``currentcolor`` is the colour every decoration starts
# in (and ``initial`` states the same), so it rides as no
# word at all — it is read only as the reset that takes an
# enclosing colour away, as ``solid`` resets the style and
# ``auto`` the thickness. Functional colours (``rgb()``,
# ``hsl()``, ``var()``, ``url()``, and the rest), alpha hex
# forms, system colours, and ``inherit``/``unset`` are not
# read: an unread longhand value states nothing, so the
# line beside it still shows in the colour already
# carried. The colour only shows where a line is drawn,
# but it is carried wherever stated, as the style and
# thickness are.
_DECORATION_COLOR_PREFIX = "decoration-color:"
_DECORATION_HEX_COLOR = re.compile(
    r"#([0-9a-f]{3}|[0-9a-f]{6})")


def normalize_decoration_color(value: object) -> str:
    """One stated decoration colour reduced to its canonical
    form — an allowlisted named colour, ``transparent``,
    ``currentcolor`` (the reset, also stated as
    ``initial``), or lowercase ``#rrggbb`` — or "" when it
    states nothing this reader honours. The reader shares
    this re-check before emitting a colour, so a hand-built
    run can only ever produce a canonical colour."""
    if not isinstance(value, str):
        return ""
    value = value.strip().lower()
    if value in ("currentcolor", "initial"):
        return "currentcolor"
    if value == "transparent" or value in _NAMED_COLORS:
        return value
    match = _DECORATION_HEX_COLOR.fullmatch(value)
    if match is not None:
        digits = match.group(1)
        if len(digits) == 3:
            digits = "".join(c * 2 for c in digits)
        return f"#{digits}"
    return ""


def _stated_decoration_color(emphasis: frozenset) -> str:
    """The decoration colour an emphasis set carries, or "".
    Extraction states at most one; a hand-built set
    carrying several or an unusable colour keeps only the
    first usable one in sorted order, re-checked here so
    only a canonical colour can ride."""
    colors = sorted(
        color for entry in emphasis
        if isinstance(entry, str)
        and entry.startswith(_DECORATION_COLOR_PREFIX)
        for color in [normalize_decoration_color(
            entry[len(_DECORATION_COLOR_PREFIX):])]
        if color and color != "currentcolor")
    return colors[0] if colors else ""


def _with_decoration_color(emphasis: frozenset,
                           color: str) -> frozenset:
    """``emphasis`` with its decoration colour replaced by
    a stated one ("" keeps the carried colour, until a
    nested element states its own — ``currentcolor`` the
    stated reset back to the usual colour, riding as no
    word)."""
    reduced = normalize_decoration_color(color)
    if not reduced:
        return emphasis
    result = frozenset(
        entry for entry in emphasis
        if not (isinstance(entry, str)
                and entry.startswith(
                    _DECORATION_COLOR_PREFIX)))
    if reduced != "currentcolor":
        result = result | {
            f"{_DECORATION_COLOR_PREFIX}{reduced}"}
    return result


# The only text colour a run may carry. A book states
# ``color: red`` (the red-letter passage, the coloured
# heading, the warning set apart by class), inline or
# by class, on a container, a paragraph, or an inline
# span, and a nested passage states its own the same
# way. Only a bounded safe subset is read, reduced to
# one canonical form: a named colour from the fixed
# allowlist the shading reader already uses
# (``_NAMED_COLORS``) or a ``#rgb`` / ``#rrggbb`` hex
# value re-emitted as lowercase ``#rrggbb`` — so no CSS
# text from the book itself reaches the page, only the
# canonical colour it names, shown as the one fixed
# ``color:<colour>`` declaration. ``transparent`` is
# never read: stated words must not be made invisible,
# so it states nothing and the colour already carried
# (or the reader's usual colour) stands.
# ``currentcolor``, ``inherit``, and ``unset`` state
# nothing either — for ``color`` each of them computes
# to the enclosing colour in a browser, which is the
# colour already carried here. ``initial`` is the one
# reset: it returns the words to the reader's usual
# colour, riding as no word, as ``currentcolor``
# resets the decoration colour. Functional colours
# (``rgb()``, ``hsl()``, ``var()``, ``url()``, and the
# rest), alpha hex forms, and system colours are not
# read: an unread value states nothing, so the words
# still show in the colour already carried. A colour
# stated on the chapter's html/body element is the
# page's own colour, the reader theme's to choose, and
# is not read (see ``_text_color``); a colour stated
# anywhere inside it is the book's and is kept as
# stated, even where it may contrast poorly with the
# reader's theme — display settings are unchanged, and
# printing still puts the work on paper in black.
_TEXT_COLOR_PREFIX = "text-color:"


def normalize_text_color(value: object) -> str:
    """One stated text colour reduced to its canonical
    form — an allowlisted named colour, lowercase
    ``#rrggbb``, or ``initial`` (the reset back to the
    reader's usual colour) — or "" when it states
    nothing this reader honours (``transparent``,
    ``currentcolor``, ``inherit``, ``unset``, a
    functional or system colour, an alpha hex form).
    The reader shares this re-check before emitting a
    colour, so a hand-built run can only ever produce
    a canonical colour."""
    if not isinstance(value, str):
        return ""
    value = value.strip().lower()
    if value == "initial":
        return "initial"
    if value in ("transparent", "currentcolor",
                 "inherit", "unset"):
        return ""
    return normalize_decoration_color(value)


def _stated_text_color(emphasis: frozenset) -> str:
    """The text colour an emphasis set carries, or "".
    Extraction states at most one; a hand-built set
    carrying several or an unusable colour keeps only
    the first usable one in sorted order, re-checked
    here so only a canonical colour can ride."""
    colors = sorted(
        color for entry in emphasis
        if isinstance(entry, str)
        and entry.startswith(_TEXT_COLOR_PREFIX)
        for color in [normalize_text_color(
            entry[len(_TEXT_COLOR_PREFIX):])]
        if color and color != "initial")
    return colors[0] if colors else ""


def _with_text_color(emphasis: frozenset,
                     color: str) -> frozenset:
    """``emphasis`` with its text colour replaced by a
    stated one ("" keeps the carried colour, until a
    nested element states its own — ``initial`` the
    stated reset back to the usual colour, riding as
    no word)."""
    reduced = normalize_text_color(color)
    if not reduced:
        return emphasis
    result = frozenset(
        entry for entry in emphasis
        if not (isinstance(entry, str)
                and entry.startswith(
                    _TEXT_COLOR_PREFIX)))
    if reduced != "initial":
        result = result | {
            f"{_TEXT_COLOR_PREFIX}{reduced}"}
    return result


# The only decoration skip-ink choice a run may carry. A
# book states ``text-decoration-skip-ink: none`` (the
# underline drawn through descenders — a name, a link
# set solid — instead of breaking around them), inline
# or by class, on a container, a paragraph, or an inline
# span, and a nested passage states its own the same
# way; either way only this one word survives, so
# nothing of the book's CSS text itself reaches the
# page. ``auto`` is the breaking every decoration
# starts with, so it rides as no word at all — it is
# read only as the reset that takes an enclosing
# ``none`` away, as ``solid`` resets the style and
# ``currentcolor`` the colour. ``all`` (the stronger
# breaking some books state), ``inherit``/``unset``,
# functional values (``var()``, ``calc()``, ``url()``),
# and vendor-prefixed spellings are not read: an unread
# value states nothing, so the line beside it still
# shows with the choice already carried. The
# ``text-decoration`` shorthand names no skip-ink
# choice, so it states nothing about it either. The
# choice only shows where a line is drawn, but it is
# carried wherever stated, as the style, thickness,
# and colour are.
_DECORATION_SKIP_INK_VALUES = {"none", "auto"}


def _with_decoration_skip_ink(emphasis: frozenset,
                              skip_ink: str) -> frozenset:
    """``emphasis`` with its decoration skip-ink choice
    replaced by a stated one ("" keeps the carried
    choice, until a nested element states its own —
    ``auto`` the stated reset back to the usual
    breaking, riding as no word)."""
    if skip_ink == "auto":
        return emphasis - {"decoration-skip-ink-none"}
    if skip_ink == "none":
        return emphasis | {"decoration-skip-ink-none"}
    return emphasis


# The only underline offset a run may carry. A book
# states ``text-underline-offset: 0.2em`` (the underline
# set clear of descenders, or drawn closer with a small
# negative offset) beside its underline, inline or by
# class, on a container, a paragraph, or an inline span,
# and a nested passage states its own the same way.
# Only a bounded safe subset is read, reduced to one
# canonical em value: a length in em/rem/px/pt or a
# percentage (of the font size, as CSS states it),
# converted approximately to em (px against a 16px
# base, pt at 4/3 px), rounded to the nearest
# hundredth, and kept only between -0.5em and 1em
# inclusive — CSS allows a negative offset, so one is
# honoured within that bound, while a stated offset
# beyond either bound states nothing rather than
# moving the line across the neighbouring text. A
# unitless value is read only for zero, as CSS allows.
# ``auto`` is the distance every underline starts at,
# so it rides as no word at all — it is read only as
# the reset that takes an enclosing offset away, as
# ``auto`` resets the thickness and the skip-ink
# choice. Functional values (``calc()``, ``var()``,
# ``url()``), ``from-font`` (a thickness/position
# value, not an offset), ``inherit``/``unset``/
# ``initial``, non-finite amounts, and vendor-prefixed
# spellings are not read: an unread value states
# nothing, so the line beside it still shows at the
# offset already carried. The ``text-decoration``
# shorthand names no offset, so it states nothing
# about it either. The offset only shows where an
# underline is drawn, but it is carried wherever
# stated, as the style, thickness, colour, and
# skip-ink choice are.
_UNDERLINE_OFFSET_PREFIX = "decoration-underline-offset:"
_UNDERLINE_OFFSET_LENGTH = re.compile(
    r"^([+-]?(?:\d+(?:\.\d+)?|\.\d+))(px|em|rem|pt|%)?$")
_UNDERLINE_OFFSET_MIN_EM = -0.5
_UNDERLINE_OFFSET_MAX_EM = 1.0


def normalize_underline_offset(value: object) -> str:
    """One stated underline offset reduced to its
    canonical form — ``auto`` (the reset) or a bounded
    em value rounded to the nearest hundredth
    (``0.2em``, ``-0.1em``, ``0em``) — or "" when it
    states nothing this reader honours. The reader
    shares this re-check before emitting an offset, so
    a hand-built run can only ever produce a canonical
    bounded offset."""
    if not isinstance(value, str):
        return ""
    value = value.strip().lower()
    if value == "auto":
        return "auto"
    match = _UNDERLINE_OFFSET_LENGTH.fullmatch(value)
    if match is None:
        return ""
    amount = float(match.group(1))
    if amount in (float("inf"), float("-inf")):
        return ""
    unit = match.group(2)
    if unit is None:
        if amount != 0:
            return ""
        em = 0.0
    elif unit == "px":
        em = amount / 16
    elif unit == "pt":
        em = amount * 4 / 3 / 16
    elif unit == "%":
        em = amount / 100
    else:
        em = amount
    if not (_UNDERLINE_OFFSET_MIN_EM - 1e-9 <= em
            <= _UNDERLINE_OFFSET_MAX_EM + 1e-9):
        return ""
    hundredths = int(abs(em) * 100 + 0.5)
    if hundredths == 0:
        return "0em"
    sign = "-" if em < 0 else ""
    whole, fraction = divmod(hundredths, 100)
    if fraction == 0:
        return f"{sign}{whole}em"
    if fraction % 10 == 0:
        return f"{sign}{whole}.{fraction // 10}em"
    return f"{sign}{whole}.{fraction:02d}em"


def _stated_underline_offset(emphasis: frozenset) -> str:
    """The underline offset an emphasis set carries, or
    "". Extraction states at most one; a hand-built set
    carrying several or an unusable offset keeps only
    the first usable one in sorted order, re-checked
    here so only a canonical offset can ride."""
    offsets = sorted(
        offset for entry in emphasis
        if isinstance(entry, str)
        and entry.startswith(_UNDERLINE_OFFSET_PREFIX)
        for offset in [normalize_underline_offset(
            entry[len(_UNDERLINE_OFFSET_PREFIX):])]
        if offset and offset != "auto")
    return offsets[0] if offsets else ""


def _with_underline_offset(emphasis: frozenset,
                           offset: str) -> frozenset:
    """``emphasis`` with its underline offset replaced
    by a stated one ("" keeps the carried offset,
    until a nested element states its own — ``auto``
    the stated reset back to the usual distance,
    riding as no word)."""
    reduced = normalize_underline_offset(offset)
    if not reduced:
        return emphasis
    result = frozenset(
        entry for entry in emphasis
        if not (isinstance(entry, str)
                and entry.startswith(
                    _UNDERLINE_OFFSET_PREFIX)))
    if reduced != "auto":
        result = result | {
            f"{_UNDERLINE_OFFSET_PREFIX}{reduced}"}
    return result


# The only underline position a run may carry. A book
# states ``text-underline-position: under`` (the
# underline set below the words, clear of descenders,
# as CJK and dictionary entries state it) or ``left``/
# ``right`` (the side the line sits on in vertical
# text), alone or as the pair ``under left``/
# ``under right``, beside its underline, inline or by
# class, on a container, a paragraph, or an inline
# span, and a nested passage states its own the same
# way. Only those allowlisted keywords survive, in
# canonical single-spaced lowercase form, so nothing
# of the book's CSS text itself reaches the page.
# ``auto`` is the side every underline starts on, so
# it rides as no word at all — it is read only as the
# reset that takes an enclosing position away, as
# ``auto`` resets the skip-ink choice and the offset.
# ``from-font`` (the font's own preferred position),
# ``inherit``/``unset``/``initial``, functional values
# (``var()``, ``calc()``, ``url()``), a keyword named
# twice (``under under``), a pair the property does
# not allow (``left right``, ``left under``), and
# vendor-prefixed spellings are not read: an unread
# value states nothing, so the line beside it still
# shows at the position already carried. The
# ``text-decoration`` shorthand names no position, so
# it states nothing about it either. The position
# only shows where an underline is drawn, but it is
# carried wherever stated, as the style, thickness,
# colour, skip-ink choice, and offset are.
_UNDERLINE_POSITION_PREFIX = (
    "decoration-underline-position:")
_UNDERLINE_POSITION_VALUES = {
    "auto", "under", "left", "right",
    "under left", "under right"}


def normalize_underline_position(value: object) -> str:
    """One stated underline position reduced to its
    canonical form — ``auto`` (the reset) or an
    allowlisted keyword or keyword pair, single-spaced
    and lowercase — or "" when it states nothing this
    reader honours. The reader shares this re-check
    before emitting a position, so a hand-built run
    can only ever produce an allowlisted position."""
    if not isinstance(value, str):
        return ""
    canonical = " ".join(value.strip().lower().split())
    if canonical in _UNDERLINE_POSITION_VALUES:
        return canonical
    return ""


def _stated_underline_position(emphasis: frozenset) -> str:
    """The underline position an emphasis set carries,
    or "". Extraction states at most one; a hand-built
    set carrying several or an unusable position keeps
    only the first usable one in sorted order,
    re-checked here so only an allowlisted position
    can ride."""
    positions = sorted(
        position for entry in emphasis
        if isinstance(entry, str)
        and entry.startswith(_UNDERLINE_POSITION_PREFIX)
        for position in [normalize_underline_position(
            entry[len(_UNDERLINE_POSITION_PREFIX):])]
        if position and position != "auto")
    return positions[0] if positions else ""


def _with_underline_position(emphasis: frozenset,
                             position: str) -> frozenset:
    """``emphasis`` with its underline position
    replaced by a stated one ("" keeps the carried
    position, until a nested element states its own —
    ``auto`` the stated reset back to the usual side,
    riding as no word)."""
    reduced = normalize_underline_position(position)
    if not reduced:
        return emphasis
    result = frozenset(
        entry for entry in emphasis
        if not (isinstance(entry, str)
                and entry.startswith(
                    _UNDERLINE_POSITION_PREFIX)))
    if reduced != "auto":
        result = result | {
            f"{_UNDERLINE_POSITION_PREFIX}{reduced}"}
    return result


# The only emphasis-mark style a run may carry. A book
# states ``text-emphasis-style: filled dot`` (the
# emphasis marks set beside the words, as CJK books
# mark a term or a name) or ``open circle`` /
# ``sesame``, inline or by class, on a container, a
# paragraph, or an inline span, and a nested passage
# states its own the same way. Only the allowlisted
# keywords survive, in canonical single-spaced
# lowercase form with the fill before the shape
# however the book ordered them, so nothing of the
# book's CSS text itself reaches the page. A bare
# shape (``dot``) and a bare fill (``filled`` /
# ``open``) are each kept as stated: CSS allows
# either alone, the omitted half taking its usual
# value (filled, and the dot shape) in the browser
# that draws the marks, so neither half is invented
# here. ``none`` is no marks, the style every run
# starts in, so it rides as no word at all — it is
# read only as the reset that takes enclosing marks
# away, as ``auto`` resets the underline position.
# The string form (``text-emphasis-style: "x"``, a
# mark of the book's own choosing),
# ``inherit``/``unset``/``initial``, functional
# values (``var()``, ``calc()``, ``url()``), a fill
# or shape named twice, ``none`` beside another
# keyword, and vendor-prefixed spellings are not
# read: an unread value states nothing, so the words
# beside it still show with the marks already
# carried. The ``text-emphasis`` shorthand names the
# style beside an optional colour
# (``text-emphasis: open circle red``); both are
# read, and a shorthand naming an unread form — a
# string, a functional colour, a keyword twice —
# states nothing, as a ``text-decoration``
# shorthand naming an unread colour does. The
# shorthand resets the two longhands together, as
# CSS states it: a shorthand naming only a colour
# states ``none`` for the style, and one naming
# only a style states ``currentcolor`` for the
# colour, so a later shorthand overrides an earlier
# longhand and a later longhand overrides the
# shorthand's component beside it (see
# ``_emphasis_declarations``). The shorthand names
# no position, so it states nothing about where
# the marks sit either.
#
# The marks' colour is the companion longhand: a
# book states ``text-emphasis-color: red`` beside
# its marks, inline or by class, on a container, a
# paragraph, or an inline span, and a nested
# passage states its own the same way. It is read
# in the same bounded subset as the decoration
# colour — an allowlisted named colour,
# ``transparent``, or a ``#rgb`` / ``#rrggbb`` hex
# value re-emitted as lowercase ``#rrggbb`` — so no
# CSS text from the book itself reaches the page,
# only the canonical colour it names.
# ``currentcolor`` is the colour every mark starts
# in (and ``initial`` states the same), so it rides
# as no word at all — it is read only as the reset
# that takes an enclosing colour away, as with the
# decoration colour. Functional colours (``rgb()``,
# ``hsl()``, ``var()``, ``url()``, and the rest),
# alpha hex forms, system colours, and
# ``inherit``/``unset`` are not read: an unread
# longhand value states nothing, so the marks
# beside it still show in the colour already
# carried, and a shorthand naming one states
# nothing at all. The colour only shows where
# marks are drawn, but it is carried wherever
# stated, as the style is.
#
# Where the marks sit is the third longhand: a
# book states ``text-emphasis-position: under``
# (the marks below the words, as Japanese emphasis
# often states it) or ``over right`` / ``under
# left``, inline or by class, on a container, a
# paragraph, or an inline span, and a nested
# passage states its own the same way. Only the
# allowlisted keywords survive, in canonical
# single-spaced lowercase form with the vertical
# keyword before the horizontal one however the
# book ordered them, so nothing of the book's CSS
# text itself reaches the page. A bare ``over`` or
# ``under`` is kept as stated: CSS allows either
# alone, the omitted half taking its usual value
# in the browser that draws the marks, so neither
# half is invented here — and a stated ``over``
# rides as a word like any other position, since
# it is what takes an enclosing ``under`` away. A
# bare ``right``/``left`` (no vertical keyword),
# ``none``, the string form,
# ``inherit``/``unset``/``initial``, functional
# values (``var()``, ``calc()``, ``url()``), a
# keyword named twice, a pair the property does
# not allow (``over under``, ``right left``), an
# extra keyword, and vendor-prefixed spellings are
# not read: an unread value states nothing, so the
# marks beside it still show at the position
# already carried. The ``text-emphasis`` shorthand
# names no position, so it neither states nor
# resets it. The position only shows where marks
# are drawn, but it is carried wherever stated, as
# the style and colour are.
_EMPHASIS_STYLE_PREFIX = "emphasis-style:"
_EMPHASIS_COLOR_PREFIX = "emphasis-color:"
_EMPHASIS_POSITION_PREFIX = "emphasis-position:"
_EMPHASIS_POSITION_VERTICAL = {"over", "under"}
_EMPHASIS_POSITION_HORIZONTAL = {"right", "left"}
_EMPHASIS_STYLE_FILLS = {"filled", "open"}
_EMPHASIS_STYLE_SHAPES = {
    "dot", "circle", "double-circle", "triangle",
    "sesame"}


def normalize_emphasis_style(value: object) -> str:
    """One stated emphasis-mark style reduced to its
    canonical form — ``none`` (the reset), an
    allowlisted fill and/or shape keyword, the fill
    before the shape, single-spaced and lowercase —
    or "" when it states nothing this reader honours.
    The reader shares this re-check before emitting a
    style, so a hand-built run can only ever produce
    an allowlisted style."""
    if not isinstance(value, str):
        return ""
    words = value.strip().lower().split()
    if words == ["none"]:
        return "none"
    fills = [word for word in words
             if word in _EMPHASIS_STYLE_FILLS]
    shapes = [word for word in words
              if word in _EMPHASIS_STYLE_SHAPES]
    if (not words or len(words) > 2
            or len(fills) + len(shapes) != len(words)
            or len(fills) > 1 or len(shapes) > 1):
        return ""
    return " ".join(fills + shapes)


def normalize_emphasis_color(value: object) -> str:
    """One stated emphasis-mark colour reduced to its
    canonical form — an allowlisted named colour,
    ``transparent``, ``currentcolor`` (the reset,
    also stated as ``initial``), or lowercase
    ``#rrggbb`` — or "" when it states nothing this
    reader honours, in the same bounded subset as
    the decoration colour. The reader shares this
    re-check before emitting a colour, so a
    hand-built run can only ever produce a canonical
    colour."""
    return normalize_decoration_color(value)


def normalize_emphasis_position(value: object) -> str:
    """One stated emphasis-mark position reduced to
    its canonical form — an allowlisted vertical
    keyword (``over``/``under``) alone or before a
    horizontal one (``right``/``left``), single-spaced
    and lowercase however the book ordered them — or
    "" when it states nothing this reader honours. A
    bare ``over``/``under`` is kept as stated, the
    omitted half left to the browser. The reader
    shares this re-check before emitting a position,
    so a hand-built run can only ever produce an
    allowlisted position."""
    if not isinstance(value, str):
        return ""
    words = value.strip().lower().split()
    vertical = [word for word in words
                if word in _EMPHASIS_POSITION_VERTICAL]
    horizontal = [
        word for word in words
        if word in _EMPHASIS_POSITION_HORIZONTAL]
    if (not vertical or len(words) > 2
            or len(vertical) + len(horizontal) != len(words)
            or len(vertical) > 1 or len(horizontal) > 1):
        return ""
    return " ".join(vertical + horizontal)


def _text_emphasis_shorthand_pair(value: str) -> tuple:
    """One ``text-emphasis`` shorthand value reduced to
    the (style, colour) pair it states, or ("", "")
    when it states nothing this reader honours. The
    shorthand resets the two longhands together, so
    an omitted style states ``none`` and an omitted
    colour states ``currentcolor``; a shorthand
    naming an unread colour, a string, or a keyword
    twice states nothing at all. ``inherit``/
    ``unset``/``initial`` as the whole shorthand are
    not read either, as with the style longhand."""
    style_words = []
    color = ""
    for word in value.split():
        if word in _EMPHASIS_STYLE_FILLS \
                or word in _EMPHASIS_STYLE_SHAPES \
                or word == "none":
            style_words.append(word)
            continue
        if word == "initial":
            return ("", "")
        reduced = normalize_emphasis_color(word)
        if not reduced or color:
            return ("", "")
        color = reduced
    if not style_words and not color:
        return ("", "")
    style = (normalize_emphasis_style(
        " ".join(style_words)) if style_words else "none")
    if not style:
        return ("", "")
    return (style, color or "currentcolor")


def _emphasis_declarations(declarations: str) -> list:
    """The emphasis-mark declarations one declaration
    block states, as [(longhand, value, important)]
    with at most one entry per longhand — the
    ``text-emphasis`` shorthand expanded to the two
    longhands it resets together and the
    ``text-emphasis-position`` longhand beside them,
    which the shorthand does not name and so neither
    states nor resets, read in declaration order, so
    a later shorthand overrides an earlier style or
    colour longhand and a later longhand overrides
    the shorthand's component beside it, an
    ``!important`` declaration winning wherever it
    sits and an unread value stating nothing. The
    same reading serves an inline style and a
    stylesheet rule's block, so the cascade between
    shorthand and longhands is the browser's in
    both."""
    winners: dict = {}
    for position, declaration in enumerate(
            declarations[:8192].split(";")):
        name, sep, value = declaration.partition(":")
        if not sep:
            continue
        name = name.strip().lower()
        if name not in ("text-emphasis",
                        "text-emphasis-style",
                        "text-emphasis-color",
                        "text-emphasis-position"):
            continue
        value = value.strip().lower()
        important = value.endswith("!important")
        if important:
            value = value[:-len("!important")].strip()
        if name == "text-emphasis":
            style, color = _text_emphasis_shorthand_pair(
                value)
            stated = (("text-emphasis-style", style),
                      ("text-emphasis-color", color)) \
                if style else ()
        elif name == "text-emphasis-style":
            stated = ((name, normalize_emphasis_style(
                value)),)
        elif name == "text-emphasis-color":
            stated = ((name, normalize_emphasis_color(
                value)),)
        else:
            stated = ((name, normalize_emphasis_position(
                value)),)
        for prop, reduced in stated:
            if not reduced:
                continue
            held = winners.get(prop)
            if held is None or (important, position) > \
                    (held[1], held[2]):
                winners[prop] = (reduced, important,
                                 position)
    return [(prop, value, important)
            for prop, (value, important, _position) in
            sorted(winners.items(),
                   key=lambda item: item[1][2])]


def _stated_emphasis_style(emphasis: frozenset) -> str:
    """The emphasis-mark style an emphasis set carries,
    or "". Extraction states at most one; a hand-built
    set carrying several or an unusable style keeps
    only the first usable one in sorted order,
    re-checked here so only an allowlisted style can
    ride."""
    styles = sorted(
        style for entry in emphasis
        if isinstance(entry, str)
        and entry.startswith(_EMPHASIS_STYLE_PREFIX)
        for style in [normalize_emphasis_style(
            entry[len(_EMPHASIS_STYLE_PREFIX):])]
        if style and style != "none")
    return styles[0] if styles else ""


def _with_emphasis_style(emphasis: frozenset,
                         style: str) -> frozenset:
    """``emphasis`` with its emphasis-mark style
    replaced by a stated one ("" keeps the carried
    style, until a nested element states its own —
    ``none`` the stated reset back to no marks,
    riding as no word)."""
    reduced = normalize_emphasis_style(style)
    if not reduced:
        return emphasis
    result = frozenset(
        entry for entry in emphasis
        if not (isinstance(entry, str)
                and entry.startswith(
                    _EMPHASIS_STYLE_PREFIX)))
    if reduced != "none":
        result = result | {
            f"{_EMPHASIS_STYLE_PREFIX}{reduced}"}
    return result


def _stated_emphasis_color(emphasis: frozenset) -> str:
    """The emphasis-mark colour an emphasis set
    carries, or "". Extraction states at most one;
    a hand-built set carrying several or an unusable
    colour keeps only the first usable one in sorted
    order, re-checked here so only a canonical
    colour can ride."""
    colors = sorted(
        color for entry in emphasis
        if isinstance(entry, str)
        and entry.startswith(_EMPHASIS_COLOR_PREFIX)
        for color in [normalize_emphasis_color(
            entry[len(_EMPHASIS_COLOR_PREFIX):])]
        if color and color != "currentcolor")
    return colors[0] if colors else ""


def _with_emphasis_color(emphasis: frozenset,
                         color: str) -> frozenset:
    """``emphasis`` with its emphasis-mark colour
    replaced by a stated one ("" keeps the carried
    colour, until a nested element states its own —
    ``currentcolor`` the stated reset back to the
    usual colour, riding as no word)."""
    reduced = normalize_emphasis_color(color)
    if not reduced:
        return emphasis
    result = frozenset(
        entry for entry in emphasis
        if not (isinstance(entry, str)
                and entry.startswith(
                    _EMPHASIS_COLOR_PREFIX)))
    if reduced != "currentcolor":
        result = result | {
            f"{_EMPHASIS_COLOR_PREFIX}{reduced}"}
    return result


def _stated_emphasis_position(emphasis: frozenset) -> str:
    """The emphasis-mark position an emphasis set
    carries, or "". Extraction states at most one;
    a hand-built set carrying several or an unusable
    position keeps only the first usable one in
    sorted order, re-checked here so only an
    allowlisted position can ride."""
    positions = sorted(
        position for entry in emphasis
        if isinstance(entry, str)
        and entry.startswith(_EMPHASIS_POSITION_PREFIX)
        for position in [normalize_emphasis_position(
            entry[len(_EMPHASIS_POSITION_PREFIX):])]
        if position)
    return positions[0] if positions else ""


def _with_emphasis_position(emphasis: frozenset,
                            position: str) -> frozenset:
    """``emphasis`` with its emphasis-mark position
    replaced by a stated one ("" keeps the carried
    position, until a nested element states its own
    — a stated ``over`` rides as a word like any
    other position, since it is what takes an
    enclosing ``under`` away)."""
    reduced = normalize_emphasis_position(position)
    if not reduced:
        return emphasis
    result = frozenset(
        entry for entry in emphasis
        if not (isinstance(entry, str)
                and entry.startswith(
                    _EMPHASIS_POSITION_PREFIX)))
    return result | {
        f"{_EMPHASIS_POSITION_PREFIX}{reduced}"}


_EMPHASIS_TAGS = {
    "em": "em", "i": "em", "strong": "strong", "b": "strong",
    "sub": "sub", "sup": "sup", "code": "code", "small": "small",
    "s": "s", "del": "s", "strike": "s", "mark": "mark", "q": "q",
    "abbr": "abbr", "dfn": "dfn", "cite": "cite", "kbd": "kbd",
    "var": "var", "ins": "ins", "samp": "samp", "u": "u",
    "ruby": "ruby", "rb": "ruby", "rt": "rt", "rtc": "rt",
}


def _clean_emphasis(emphasis) -> frozenset:
    if isinstance(emphasis, str) or emphasis is None:
        return frozenset()
    cleaned = frozenset(emphasis) & _EMPHASIS_KINDS
    # At most one stated language rides a run, as its
    # normalized ``lang:<tag>`` entry; a hand-built set
    # carrying several or an unusable tag keeps only the
    # first usable one, so nothing else can ride along.
    language = _stated_language(frozenset(emphasis))
    if language:
        cleaned = cleaned | {f"lang:{language}"}
    # At most one stated writing mode rides a run, as
    # extraction states it; a hand-built set carrying
    # several keeps only the first in the fixed order.
    writing_mode = _stated_writing_mode(cleaned)
    if writing_mode:
        cleaned = (cleaned - _WRITING_KINDS) | {
            f"writing-{writing_mode}"}
    # At most one stated text orientation rides a run,
    # the same way.
    text_orientation = _stated_text_orientation(cleaned)
    if text_orientation:
        cleaned = (cleaned - _ORIENTATION_KINDS) | {
            f"orientation-{text_orientation}"}
    # At most one stated text combine rides a run,
    # the same way.
    text_combine = _stated_text_combine(cleaned)
    if text_combine:
        cleaned = (cleaned - _COMBINE_KINDS) | {
            _COMBINE_KIND_BY_VALUE[text_combine]}
    # At most one stated overflow wrap and one stated
    # word break ride a run, the same way.
    for kinds, order in (
            (_OVERFLOW_WRAP_KINDS,
             ("overflow-wrap-break-word",
              "overflow-wrap-anywhere")),
            (_WORD_BREAK_KINDS,
             ("word-break-all", "word-break-keep-all"))):
        stated = [kind for kind in order if kind in cleaned]
        if stated:
            cleaned = (cleaned - kinds) | {stated[0]}
    # At most one stated decoration style rides a run,
    # the same way.
    decoration_style = _stated_decoration_style(cleaned)
    if decoration_style:
        cleaned = _with_decoration_style(
            cleaned, decoration_style)
    # At most one stated decoration thickness rides a run,
    # the same way.
    thickness = _stated_decoration_thickness(cleaned)
    if thickness:
        cleaned = _with_decoration_thickness(cleaned, thickness)
    # At most one stated decoration colour rides a run, as
    # its canonical ``decoration-color:<colour>`` entry; a
    # hand-built set carrying several or an unusable colour
    # keeps only the first usable one, so nothing else can
    # ride along.
    color = _stated_decoration_color(frozenset(emphasis))
    if color:
        cleaned = cleaned | {
            f"{_DECORATION_COLOR_PREFIX}{color}"}
    # At most one stated underline offset rides a run,
    # as its canonical
    # ``decoration-underline-offset:<offset>`` entry; a
    # hand-built set carrying several or an unusable
    # offset keeps only the first usable one, so
    # nothing else can ride along.
    offset = _stated_underline_offset(frozenset(emphasis))
    if offset:
        cleaned = cleaned | {
            f"{_UNDERLINE_OFFSET_PREFIX}{offset}"}
    # At most one stated underline position rides a
    # run, as its canonical
    # ``decoration-underline-position:<position>``
    # entry; a hand-built set carrying several or an
    # unusable position keeps only the first usable
    # one, so nothing else can ride along.
    position = _stated_underline_position(
        frozenset(emphasis))
    if position:
        cleaned = cleaned | {
            f"{_UNDERLINE_POSITION_PREFIX}{position}"}
    # At most one stated emphasis-mark style rides a
    # run, as its canonical ``emphasis-style:<style>``
    # entry; a hand-built set carrying several or an
    # unusable style keeps only the first usable one,
    # so nothing else can ride along.
    emphasis_style = _stated_emphasis_style(
        frozenset(emphasis))
    if emphasis_style:
        cleaned = cleaned | {
            f"{_EMPHASIS_STYLE_PREFIX}{emphasis_style}"}
    # At most one stated emphasis-mark colour rides
    # a run, the same way.
    emphasis_color = _stated_emphasis_color(
        frozenset(emphasis))
    if emphasis_color:
        cleaned = cleaned | {
            f"{_EMPHASIS_COLOR_PREFIX}{emphasis_color}"}
    # At most one stated emphasis-mark position
    # rides a run, the same way.
    emphasis_position = _stated_emphasis_position(
        frozenset(emphasis))
    if emphasis_position:
        cleaned = cleaned | {
            f"{_EMPHASIS_POSITION_PREFIX}"
            f"{emphasis_position}"}
    # At most one stated text colour rides a run, the
    # same way.
    text_color = _stated_text_color(frozenset(emphasis))
    if text_color:
        cleaned = cleaned | {
            f"{_TEXT_COLOR_PREFIX}{text_color}"}
    # At most one stated numeric setting rides a run,
    # as its canonical ``numeric:<setting>`` entry; a
    # hand-built set carrying several or an unusable
    # setting keeps only the first usable one, so
    # nothing else can ride along.
    numeric = _stated_font_variant_numeric(
        frozenset(emphasis))
    if numeric:
        cleaned = cleaned | {
            f"{_NUMERIC_PREFIX}{numeric}"}
    # At most one stated ligature setting rides a
    # run, as its canonical ``ligatures:<setting>``
    # entry; a hand-built set carrying several or an
    # unusable setting keeps only the first usable
    # one, so nothing else can ride along.
    ligatures = _stated_font_variant_ligatures(
        frozenset(emphasis))
    if ligatures:
        cleaned = cleaned | {
            f"{_LIGATURES_PREFIX}{ligatures}"}
    # At most one stated variant position rides a
    # run, as its canonical
    # ``variant-position:<position>`` entry; a
    # hand-built set carrying several or an unusable
    # position keeps only the first usable one, so
    # nothing else can ride along.
    variant_position = _stated_font_variant_position(
        frozenset(emphasis))
    if variant_position:
        cleaned = cleaned | {
            f"{_VARIANT_POSITION_PREFIX}"
            f"{variant_position}"}
    # At most one stated east-asian setting rides a
    # run, as its canonical
    # ``east-asian:<setting>`` entry; a hand-built
    # set carrying several or an unusable setting
    # keeps only the first usable one, so nothing
    # else can ride along.
    east_asian = _stated_font_variant_east_asian(
        frozenset(emphasis))
    if east_asian:
        cleaned = cleaned | {
            f"{_EAST_ASIAN_PREFIX}{east_asian}"}
    # At most one stated alternates setting rides a
    # run, as its canonical
    # ``alternates:<setting>`` entry; a hand-built
    # set carrying several or an unusable setting
    # keeps only the first usable one, so nothing
    # else can ride along.
    alternates = _stated_font_variant_alternates(
        frozenset(emphasis))
    if alternates:
        cleaned = cleaned | {
            f"{_ALTERNATES_PREFIX}{alternates}"}
    # At most one stated kerning setting rides a
    # run, as its canonical ``kerning:<setting>``
    # entry; a hand-built set carrying several or an
    # unusable setting keeps only the first usable
    # one, so nothing else can ride along.
    kerning = _stated_font_kerning(frozenset(emphasis))
    if kerning:
        cleaned = cleaned | {
            f"{_KERNING_PREFIX}{kerning}"}
    # At most one stated text-justify setting rides
    # a run, as its canonical
    # ``text-justify:<setting>`` entry; a hand-built
    # set carrying several or an unusable setting
    # keeps only the first usable one, so nothing
    # else can ride along.
    justify = _stated_text_justify(frozenset(emphasis))
    if justify:
        cleaned = cleaned | {
            f"{_TEXT_JUSTIFY_PREFIX}{justify}"}
    # At most one stated line-break setting rides
    # a run, as its canonical
    # ``line-break:<setting>`` entry; a hand-built
    # set carrying several or an unusable setting
    # keeps only the first usable one, so nothing
    # else can ride along.
    breaking = _stated_line_break(frozenset(emphasis))
    if breaking:
        cleaned = cleaned | {
            f"{_LINE_BREAK_PREFIX}{breaking}"}
    # At most one stated hanging-punctuation
    # setting rides a run, as its canonical
    # ``hanging-punctuation:<tokens>`` entry; a
    # hand-built set carrying several or an
    # unusable setting keeps only the first usable
    # one, so nothing else can ride along.
    hanging = _stated_hanging_punctuation(
        frozenset(emphasis))
    if hanging:
        cleaned = cleaned | {
            f"{_HANGING_PUNCTUATION_PREFIX}{hanging}"}
    # At most one stated font-synthesis setting
    # rides a run, as its canonical
    # ``font-synthesis:<tokens>`` entry; a
    # hand-built set carrying several or an
    # unusable setting keeps only the first usable
    # one, so nothing else can ride along.
    synthesis = _stated_font_synthesis(
        frozenset(emphasis))
    if synthesis:
        cleaned = cleaned | {
            f"{_FONT_SYNTHESIS_PREFIX}{synthesis}"}
    # At most one stated text-wrap setting rides
    # a run, as its canonical
    # ``text-wrap:<setting>`` entry; a hand-built
    # set carrying several or an unusable setting
    # keeps only the first usable one, so nothing
    # else can ride along.
    wrapping = _stated_text_wrap(frozenset(emphasis))
    if wrapping:
        cleaned = cleaned | {
            f"{_TEXT_WRAP_PREFIX}{wrapping}"}
    # At most one stated font-optical-sizing
    # setting rides a run, as its canonical
    # ``font-optical-sizing:<setting>`` entry; a
    # hand-built set carrying several or an
    # unusable setting keeps only the first usable
    # one, so nothing else can ride along.
    optical = _stated_font_optical_sizing(
        frozenset(emphasis))
    if optical:
        cleaned = cleaned | {
            f"{_FONT_OPTICAL_SIZING_PREFIX}{optical}"}
    # At most one stated font-variant-emoji
    # setting rides a run, as its canonical
    # ``font-variant-emoji:<setting>`` entry; a
    # hand-built set carrying several or an
    # unusable setting keeps only the first usable
    # one, so nothing else can ride along.
    emoji = _stated_font_variant_emoji(
        frozenset(emphasis))
    if emoji:
        cleaned = cleaned | {
            f"{_FONT_VARIANT_EMOJI_PREFIX}{emoji}"}
    # At most one stated text-rendering setting
    # rides a run, as its canonical
    # ``text-rendering:<setting>`` entry; a
    # hand-built set carrying several or an
    # unusable setting keeps only the first usable
    # one, so nothing else can ride along.
    rendering = _stated_text_rendering(
        frozenset(emphasis))
    if rendering:
        cleaned = cleaned | {
            f"{_TEXT_RENDERING_PREFIX}{rendering}"}
    # At most one stated ruby-position setting
    # rides a run, as its canonical
    # ``ruby-position:<position>`` entry; a
    # hand-built set carrying several or an
    # unusable setting keeps only the first usable
    # one, so nothing else can ride along. The
    # initial ``over`` rides as no entry at all.
    ruby_position = _stated_ruby_position(
        frozenset(emphasis))
    if ruby_position:
        cleaned = cleaned | {
            f"{_RUBY_POSITION_PREFIX}{ruby_position}"}
    # At most one stated ruby-align setting
    # rides a run, as its canonical
    # ``ruby-align:<alignment>`` entry; a
    # hand-built set carrying several or an
    # unusable setting keeps only the first usable
    # one, so nothing else can ride along. The
    # initial ``space-around`` rides as no entry
    # at all.
    ruby_align = _stated_ruby_align(
        frozenset(emphasis))
    if ruby_align:
        cleaned = cleaned | {
            f"{_RUBY_ALIGN_PREFIX}{ruby_align}"}
    # At most one stated tab-size setting rides
    # a run, as its canonical ``tab-size:<size>``
    # entry; a hand-built set carrying several or
    # an unusable setting keeps only the first
    # usable one, so nothing else can ride along.
    # The initial ``8`` rides as no entry at all.
    tab_size = _stated_tab_size(
        frozenset(emphasis))
    if tab_size:
        cleaned = cleaned | {
            f"{_TAB_SIZE_PREFIX}{tab_size}"}
    # At most one stated caption-side setting
    # rides a run, as its canonical
    # ``caption-side:<side>`` entry; a hand-built
    # set carrying several or an unusable setting
    # keeps only the first usable one, so nothing
    # else can ride along. The initial ``top``
    # rides as no entry at all.
    caption_side = _stated_caption_side(
        frozenset(emphasis))
    if caption_side:
        cleaned = cleaned | {
            f"{_CAPTION_SIDE_PREFIX}{caption_side}"}
    # At most one stated empty-cells setting
    # rides a run, as its canonical
    # ``empty-cells:<value>`` entry; a hand-built
    # set carrying several or an unusable setting
    # keeps only the first usable one, so nothing
    # else can ride along. The initial ``show``
    # rides as no entry at all.
    empty_cells = _stated_empty_cells(
        frozenset(emphasis))
    if empty_cells:
        cleaned = cleaned | {
            f"{_EMPTY_CELLS_PREFIX}{empty_cells}"}
    # At most one stated border-collapse
    # setting rides a run, as its canonical
    # ``border-collapse:<value>`` entry; a
    # hand-built set carrying several or an
    # unusable setting keeps only the first
    # usable one, so nothing else can ride
    # along. The initial ``separate`` rides as
    # no entry at all.
    border_collapse = _stated_border_collapse(
        frozenset(emphasis))
    if border_collapse:
        cleaned = cleaned | {
            f"{_BORDER_COLLAPSE_PREFIX}"
            f"{border_collapse}"}
    # At most one stated table-layout setting
    # rides a run, as its canonical
    # ``table-layout:<value>`` entry; a
    # hand-built set carrying several or an
    # unusable setting keeps only the first
    # usable one, so nothing else can ride
    # along. The initial ``auto`` rides as no
    # entry at all.
    table_layout = _stated_table_layout(
        frozenset(emphasis))
    if table_layout:
        cleaned = cleaned | {
            f"{_TABLE_LAYOUT_PREFIX}"
            f"{table_layout}"}
    # At most one stated border-spacing
    # setting rides a run, as its canonical
    # ``border-spacing:<value>`` entry; a
    # hand-built set carrying several or an
    # unusable setting keeps only the first
    # usable one, so nothing else can ride
    # along. The initial ``0`` rides as no
    # entry at all.
    border_spacing = _stated_border_spacing(
        frozenset(emphasis))
    if border_spacing:
        cleaned = cleaned | {
            f"{_BORDER_SPACING_PREFIX}"
            f"{border_spacing}"}
    # At most one stated list-style-position
    # setting rides a run, as its canonical
    # ``list-style-position:<value>`` entry; a
    # hand-built set carrying several or an
    # unusable setting keeps only the first
    # usable one, so nothing else can ride
    # along. The initial ``outside`` rides as
    # no entry at all.
    list_style_position = (
        _stated_list_style_position(
            frozenset(emphasis)))
    if list_style_position:
        cleaned = cleaned | {
            f"{_LIST_STYLE_POSITION_PREFIX}"
            f"{list_style_position}"}
    # At most one stated text-overflow
    # setting rides a run, as its canonical
    # ``text-overflow:<value>`` entry; a
    # hand-built set carrying several or an
    # unusable setting keeps only the first
    # usable one, so nothing else can ride
    # along. The initial ``clip`` rides as
    # no entry at all.
    text_overflow = _stated_text_overflow(
        frozenset(emphasis))
    if text_overflow:
        cleaned = cleaned | {
            f"{_TEXT_OVERFLOW_PREFIX}"
            f"{text_overflow}"}
    # At most one stated font-size-adjust
    # setting rides a run, as its canonical
    # ``font-size-adjust:<value>`` entry; a
    # hand-built set carrying several or an
    # unusable setting keeps only the first
    # usable one, so nothing else can ride
    # along. The initial ``none`` rides as
    # no entry at all.
    font_size_adjust = _stated_font_size_adjust(
        frozenset(emphasis))
    if font_size_adjust:
        cleaned = cleaned | {
            f"{_FONT_SIZE_ADJUST_PREFIX}"
            f"{font_size_adjust}"}
    # At most one stated text-spacing-trim
    # setting rides a run, as its canonical
    # ``text-spacing-trim:<value>`` entry; a
    # hand-built set carrying several or an
    # unusable setting keeps only the first
    # usable one, so nothing else can ride
    # along. The initial ``normal`` rides
    # as stated, like every other value.
    text_spacing_trim = (
        _stated_text_spacing_trim(
            frozenset(emphasis)))
    if text_spacing_trim:
        cleaned = cleaned | {
            f"{_TEXT_SPACING_TRIM_PREFIX}"
            f"{text_spacing_trim}"}
    # At most one stated text-autospace
    # setting rides a run, as its canonical
    # ``text-autospace:<value>`` entry; a
    # hand-built set carrying several or an
    # unusable setting keeps only the first
    # usable one, so nothing else can ride
    # along. The initial ``normal`` rides
    # as no entry at all.
    text_autospace = (
        _stated_text_autospace(
            frozenset(emphasis)))
    if text_autospace:
        cleaned = cleaned | {
            f"{_TEXT_AUTOSPACE_PREFIX}"
            f"{text_autospace}"}
    # At most one stated unicode-bidi
    # setting rides a run, as its canonical
    # ``unicode-bidi:<value>`` entry; a
    # hand-built set carrying several or an
    # unusable setting keeps only the first
    # usable one, so nothing else can ride
    # along. The initial ``normal`` rides
    # as no entry at all.
    unicode_bidi = (
        _stated_unicode_bidi(
            frozenset(emphasis)))
    if unicode_bidi:
        cleaned = cleaned | {
            f"{_UNICODE_BIDI_PREFIX}"
            f"{unicode_bidi}"}
    # At most one stated image-rendering
    # setting rides a run, as its canonical
    # ``image-rendering:<value>`` entry; a
    # hand-built set carrying several or an
    # unusable setting keeps only the first
    # usable one, so nothing else can ride
    # along. The initial ``auto`` rides as
    # stated, like every other value.
    image_rendering = (
        _stated_image_rendering(
            frozenset(emphasis)))
    if image_rendering:
        cleaned = cleaned | {
            f"{_IMAGE_RENDERING_PREFIX}"
            f"{image_rendering}"}
    # At most one stated object-fit
    # setting rides a run, as its canonical
    # ``object-fit:<value>`` entry; a
    # hand-built set carrying several or an
    # unusable setting keeps only the first
    # usable one, so nothing else can ride
    # along. The initial ``fill`` rides as
    # stated, like every other value.
    object_fit = (
        _stated_object_fit(
            frozenset(emphasis)))
    if object_fit:
        cleaned = cleaned | {
            f"{_OBJECT_FIT_PREFIX}"
            f"{object_fit}"}
    # At most one stated object-position
    # setting rides a run, as its
    # canonical ``object-position:<value>``
    # entry; a hand-built set carrying
    # several or an unusable setting
    # keeps only the first usable one,
    # so nothing else can ride along.
    # The initial ``50% 50%`` rides as
    # stated, like every other value.
    object_position = (
        _stated_object_position(
            frozenset(emphasis)))
    if object_position:
        cleaned = cleaned | {
            f"{_OBJECT_POSITION_PREFIX}"
            f"{object_position}"}
    # At most one stated aspect-ratio
    # setting rides a run, as its
    # canonical ``aspect-ratio:<value>``
    # entry; a hand-built set carrying
    # several or an unusable setting
    # keeps only the first usable one,
    # so nothing else can ride along.
    # The initial ``auto`` rides as
    # stated, like every other value.
    aspect_ratio = (
        _stated_aspect_ratio(
            frozenset(emphasis)))
    if aspect_ratio:
        cleaned = cleaned | {
            f"{_ASPECT_RATIO_PREFIX}"
            f"{aspect_ratio}"}
    # At most one stated
    # image-orientation setting rides a
    # run, as its canonical
    # ``image-orientation:<value>``
    # entry; a hand-built set carrying
    # several or an unusable setting
    # keeps only the first usable one,
    # so nothing else can ride along.
    # The initial ``from-image`` rides
    # as stated, like every other
    # value.
    image_orientation = (
        _stated_image_orientation(
            frozenset(emphasis)))
    if image_orientation:
        cleaned = cleaned | {
            f"{_IMAGE_ORIENTATION_PREFIX}"
            f"{image_orientation}"}
    # At most one stated box-sizing
    # setting rides a run, as its
    # canonical ``box-sizing:<value>``
    # entry; a hand-built set carrying
    # several or an unusable setting
    # keeps only the first usable one,
    # so nothing else can ride along.
    # The initial ``content-box``
    # rides as stated, like every
    # other value.
    box_sizing = (
        _stated_box_sizing(
            frozenset(emphasis)))
    if box_sizing:
        cleaned = cleaned | {
            f"{_BOX_SIZING_PREFIX}"
            f"{box_sizing}"}
    # At most one stated text-size-adjust
    # setting rides a run, as its
    # canonical
    # ``text-size-adjust:<value>``
    # entry; a hand-built set carrying
    # several or an unusable setting
    # keeps only the first usable one,
    # so nothing else can ride along.
    # The initial ``auto`` rides as
    # stated, like every other value.
    text_size_adjust = (
        _stated_text_size_adjust(
            frozenset(emphasis)))
    if text_size_adjust:
        cleaned = cleaned | {
            f"{_TEXT_SIZE_ADJUST_PREFIX}"
            f"{text_size_adjust}"}
    return cleaned


def _emphasis_for(tag: str, current: frozenset,
                  vertical: str = "",
                  font: tuple = ("", "", "", "", ""),
                  transform: str = "",
                  caps: str = "",
                  spacing: str = "",
                  word_spacing: str = "",
                  direction: str = "",
                  font_size: str = "",
                  font_family: str = "",
                  float_side: str = "",
                  font_stretch: str = "",
                  hyphens: str = "",
                  overflow_wrap: str = "",
                  word_break: str = "",
                  decoration_style: str = "",
                  decoration_thickness: str = "",
                  decoration_color: str = "",
                  decoration_skip_ink: str = "",
                  underline_offset: str = "",
                  underline_position: str = "",
                  emphasis_style: str = "",
                  emphasis_color: str = "",
                  emphasis_position: str = "",
                  text_color: str = "",
                  numeric: str = "",
                  ligatures: str = "",
                  variant_position: str = "",
                  east_asian: str = "",
                  alternates: str = "",
                  kerning: str = "",
                  text_justify: str = "",
                  line_break: str = "",
                  hanging_punctuation: str = "",
                  font_synthesis: str = "",
                  text_wrap: tuple = ("", ""),
                  font_optical_sizing: str = "",
                  font_variant_emoji: str = "",
                  text_rendering: str = "",
                  ruby_position: str = "",
                  ruby_align: str = "",
                  tab_size: str = "",
                  caption_side: str = "",
                  empty_cells: str = "",
                  border_collapse: str = "",
                  table_layout: str = "",
                  border_spacing: str = "",
                  list_style_position: str = "",
                  text_overflow: str = "",
                  font_size_adjust: str = "",
                  text_spacing_trim: str = "",
                  text_autospace: str = "",
                  unicode_bidi: str = "",
                  image_rendering: str = "",
                  object_fit: str = "",
                  object_position: str = "",
                  aspect_ratio: str = "",
                  image_orientation: str = "",
                  box_sizing: str = "",
                  text_size_adjust: str = "",
                  writing_mode: str = "",
                  text_orientation: str = "",
                  text_combine: str = "",
                  language: str = "") -> frozenset:
    """The emphasis/position inside one element: its tag's kind,
    with a stated CSS ``vertical-align`` winning over both the
    tag's default position and any inherited one, as in a
    browser (``<sup style="vertical-align: baseline">`` sits on
    the line; a ``super`` span inside a ``<sub>`` is raised, not
    both), and stated CSS ``font-style``/``font-weight`` winning
    the same way over the tag and inheritance (``<em
    style="font-style: normal">`` is not italic; a ``.bold`` span
    inside plain text is strong, a ``font-weight: normal`` span
    inside ``<strong>`` is not), and stated CSS
    ``text-decoration`` switches its lines the same way,
    and a stated CSS ``text-transform`` replaces any inherited
    one (``none`` returns the words to their own casing), and a
    stated CSS ``font-variant`` small caps replaces any
    inherited one the same way (``normal`` switches it off),
    and a stated CSS ``font-variant-numeric`` the same way
    (an allowlisted figure/spacing/fraction setting, beside
    ``ordinal``/``slashed-zero``, sets the run's numbers as
    stated, replacing any enclosing setting; ``normal``
    returns them to the usual figures — the shorthand
    stating both, resetting the one it omits), and a
    stated CSS ``font-variant-ligatures`` the same way
    (an allowlisted common/discretionary/historical/
    contextual setting, each stated on or off, sets
    the run's letter joining as stated, replacing any
    enclosing setting; ``none`` switches every
    ligature off and ``normal`` returns the words to
    the usual joining — the shorthand stating all
    six, resetting the ones it omits), and a
    stated CSS ``font-variant-position`` the same
    way (``sub``/``super`` set the run with the
    font's own subscript or superscript forms,
    replacing any enclosing position; ``normal``
    returns the words to the usual baseline — the
    shorthand stating all six, resetting the ones
    it omits), and a
    stated CSS ``font-variant-east-asian`` the same
    way (an allowlisted variant/width/ruby setting
    sets the run's East Asian glyph forms as
    stated, replacing any enclosing setting;
    ``normal`` returns the words to the usual
    forms — the shorthand stating all six,
    resetting the ones it omits), and a
    stated CSS ``font-variant-alternates`` the same
    way (``historical-forms`` or an allowlisted
    named alternate setting sets the run's
    alternate glyph forms as stated, replacing any
    enclosing setting; ``normal`` returns the
    words to the usual forms — the shorthand
    stating all six, resetting the ones it
    omits), and a stated CSS ``font-kerning`` the
    same way (``normal``/``none`` set the run with
    the font's own letter-pair spacing stated on
    or off, replacing any enclosing setting;
    ``auto`` returns the words to the usual
    setting), and a stated CSS ``text-justify``
    the same way (``inter-word``/``inter-character``/
    ``none`` spread a justified line's extra space
    as stated, replacing any enclosing setting;
    ``auto`` — the initial setting, ``initial``
    stating the same — returns the words to the
    usual spreading), and a stated CSS
    ``line-break`` the same way (``loose``/
    ``normal``/``strict``/``anywhere`` break the
    run's CJK lines as stated, replacing any
    enclosing setting; ``auto`` — the initial
    setting, ``initial`` stating the same —
    returns the words to the usual breaking), and a
    stated CSS ``hanging-punctuation`` the same way
    (``first``/``allow-end``/``force-end``/``last``
    in canonical combination let the run's
    punctuation hang outside the margin as stated,
    replacing any enclosing setting; ``none`` —
    the initial setting, ``initial`` stating the
    same — returns the words to the usual
    margins), and a stated CSS ``font-synthesis``
    the same way (``none`` or a canonical
    combination of ``weight``/``style``/
    ``small-caps`` allow only those faked faces,
    replacing any enclosing setting; ``weight
    style`` — the initial setting, ``initial``
    stating the same — returns the words to the
    usual faking), and a stated CSS ``text-wrap``
    the same way (its
    mode and style — ``wrap``/``nowrap`` and
    ``auto``/``balance``/``pretty``/``stable`` —
    break the lines as stated, each stated
    component replacing the enclosing one and an
    unstated one kept, as both longhands
    inherit; ``wrap`` with ``auto`` — the initial
    pair, ``initial`` stating the same — returns
    the words to the usual wrapping), and a
    stated CSS ``font-optical-sizing`` the same
    way (``auto``/``none`` set the run with the
    font's size-adjusted glyph shapes stated on
    or off, replacing any enclosing setting;
    ``initial`` states ``auto``, the initial
    setting, again), and a stated CSS
    ``font-variant-emoji`` the same way
    (``normal``/``text``/``emoji``/``unicode`` set
    the run's characters that have both a text
    and an emoji presentation as stated,
    replacing any enclosing setting; ``initial``
    states ``normal``, the initial setting,
    again), and a stated CSS ``text-rendering``
    the same way (``optimizeSpeed``/
    ``optimizeLegibility``/
    ``geometricPrecision`` set the run's words
    as stated, replacing any enclosing setting;
    ``auto`` is the explicit reset back to the
    browser's own choice), and a stated CSS
    ``ruby-position`` the same way (``under``/
    ``inter-character``, or ``over``/``under``
    with a ``left``/``right`` side, set a ruby
    annotation as stated, replacing any
    enclosing position; ``over`` alone — the
    initial position, ``initial`` stating the
    same — returns the annotation to over its
    base), and a stated CSS ``ruby-align``
    the same way (``start``/``center``/
    ``space-between`` spread a ruby annotation
    against its base as stated, replacing any
    enclosing alignment; ``space-around`` —
    the initial alignment, ``initial`` stating
    the same — returns the annotation to the
    usual spacing around it), and a stated CSS
    ``tab-size`` the same way (a canonical
    bounded number/length sets how wide a tab
    character shows, replacing any enclosing
    size; ``8`` — the initial size, ``normal``/
    ``initial`` stating the same — returns tabs
    to the usual width), and a stated CSS
    ``caption-side`` the same way (``bottom``
    places a table caption below its table as
    stated, replacing any enclosing side;
    ``top`` — the initial side, ``initial``
    stating the same — returns the caption to
    above its table), and a stated CSS
    ``empty-cells`` the same way (``hide``
    leaves an empty table cell's borders and
    background unshown as stated, replacing
    any enclosing value; ``show`` — the initial
    value, ``initial`` stating the same —
    returns them to shown), and a stated CSS
    ``border-collapse`` the same way
    (``collapse`` merges adjoining table cell
    borders into one as stated, replacing any
    enclosing value; ``separate`` — the
    initial value, ``initial`` stating the
    same — keeps them apart again), and a
    stated CSS ``table-layout`` the same way
    (``fixed`` sizes the table's columns by
    the table and its first row as stated,
    replacing any carried value; ``auto`` —
    the initial value, ``initial`` stating
    the same — sizes them by the cells'
    contents again; the property does not
    inherit, so the value rides only inside
    the element stating it, as ``float``
    does), and a stated CSS
    ``border-spacing`` the same way (one or
    two canonical bounded lengths space
    adjoining table cell borders as stated,
    replacing any enclosing value; ``0`` —
    the initial value, ``initial`` stating
    the same — takes the spacing away again,
    as ``border-spacing`` inherits), and a
    stated CSS ``list-style-position`` the
    same way (``inside`` sets a list item's
    marker flowing with its text as stated,
    replacing any enclosing value;
    ``outside`` — the initial value,
    ``initial`` stating the same — hangs the
    marker beside the text again, as
    ``list-style-position`` inherits), and a
    stated CSS ``text-overflow`` the same
    way (``ellipsis`` marks text cut off
    where it overflows its box with an
    ellipsis as stated, replacing any
    carried value; ``clip`` — the initial
    value, ``initial`` stating the same —
    cuts it plain again; the property does
    not inherit, so the value rides only
    inside the element stating it, as
    ``float`` does), and a stated CSS
    ``font-size-adjust`` the same way (a
    canonical bounded number from 0 to 2, or
    ``from-font``, asks a fallback font to
    be scaled to that x-height ratio as
    stated, replacing any enclosing value;
    ``none`` — the initial value,
    ``initial`` stating the same — asks for
    no scaling again, as
    ``font-size-adjust`` inherits), and a
    stated CSS ``text-spacing-trim`` the
    same way (an allowlisted keyword asks
    for that much trimming of the spacing
    around CJK fullwidth punctuation as
    stated, replacing any enclosing value;
    ``normal`` — the initial value,
    ``initial`` stating the same — rides
    as stated, the explicit reset back to
    the browser's own trimming, as
    ``text-spacing-trim`` inherits), and a
    stated CSS ``text-autospace`` the
    same way (``no-autospace``, or the
    allowlisted tokens in canonical
    order, asks for that automatic
    spacing between CJK ideographs and
    neighbouring Latin letters, digits,
    or punctuation as stated, replacing
    any enclosing value; ``normal`` —
    the initial value, ``initial``
    stating the same — asks for the
    browser's own spacing again, riding
    as no entry, as ``text-autospace``
    inherits), and a
    stated CSS ``unicode-bidi`` the
    same way (an allowlisted keyword
    asks for that part in the
    bidirectional ordering of
    mixed-direction text as stated,
    replacing any carried value;
    ``normal`` — the initial value,
    ``initial``/``unset`` stating the
    same — asks for the ordinary
    ordering again, riding as no
    entry, as ``unicode-bidi`` does
    not inherit and rides only inside
    the element stating it), and a
    stated CSS ``image-rendering`` the
    same way (an allowlisted keyword
    asks for that scaling of the book's
    images as stated, replacing any
    enclosing value; ``auto`` — the
    initial value, ``initial`` stating
    the same — rides as stated, the
    explicit reset back to the
    browser's own scaling, as
    ``image-rendering`` inherits), and a
    stated CSS ``object-fit`` the
    same way (an allowlisted keyword
    asks for that fitting of the book's
    images into their box as stated,
    replacing any enclosing value;
    ``fill`` — the initial value,
    ``initial`` stating the same —
    rides as stated, the explicit reset
    back to the browser's own fitting,
    though ``object-fit`` does not
    inherit and rides only inside the
    element stating it), and a
    stated CSS ``object-position`` the
    same way (a canonical placing asks
    for that position of the book's
    images inside their box as stated,
    replacing any enclosing value;
    ``50% 50%`` — the initial value,
    ``initial`` stating the same —
    rides as stated, the explicit
    reset back to the browser's own
    placing, though
    ``object-position`` does not
    inherit and rides only inside the
    element stating it), and a
    stated CSS ``aspect-ratio`` the
    same way (a canonical ``auto``, a
    bounded ratio, or ``auto`` beside
    that ratio asks for that shape of
    the book's image and container
    boxes as stated, replacing any
    enclosing value; ``auto`` — the
    initial value, ``initial`` stating
    the same — rides as stated, the
    explicit reset back to the
    browser's own shape, though
    ``aspect-ratio`` does not inherit
    and rides only inside the element
    stating it), and a
    stated CSS ``image-orientation``
    the same way (an allowlisted
    keyword asks for that handling
    of the book's images' EXIF
    orientation as stated, replacing
    any enclosing value;
    ``from-image`` — the initial
    value, ``initial`` stating the
    same — rides as stated, the
    explicit reset back to the
    browser's own handling, though
    ``image-orientation`` does not
    inherit and rides only inside
    the element stating it), and a
    stated CSS ``box-sizing`` the
    same way (an allowlisted keyword
    asks for that counting of a
    stated width or height — the
    content alone, or the padding
    and border too — as stated,
    replacing any enclosing value;
    ``content-box`` — the initial
    value, ``initial`` stating the
    same — rides as stated, the
    explicit reset back to the
    browser's own counting, though
    ``box-sizing`` does not inherit
    and rides only inside the
    element stating it), and a
    stated CSS ``text-size-adjust``
    the same way (``none``, ``auto``,
    or a canonical bounded percentage
    from 0% to 1000% asks for that
    much mobile text autosizing as
    stated, replacing any enclosing
    value; ``auto`` — the initial
    value, ``initial`` stating the
    same — rides as stated, the
    explicit reset back to the
    browser's own autosizing, as
    ``text-size-adjust`` inherits),
    and a
    stated CSS ``letter-spacing`` does the same
    (``normal`` or a non-positive length switches spacing
    off), as does a stated CSS ``word-spacing`` for the gaps
    between words, and a stated direction (``dir`` attribute
    or CSS ``direction``, already cascaded by ``_direction``)
    replaces any inherited one the same way, so a nested
    ``ltr`` passage inside an ``rtl`` chapter reads
    left-to-right and the words after it return to ``rtl``,
    and a stated relative CSS ``font-size`` replaces any
    inherited size the same way (``medium`` returns the words
    to the surrounding size, over a ``<small>`` tag too, as in
    a browser), and a stated CSS ``font-family`` the same way
    (``mono`` sets the words monospaced; ``other`` — a stated
    family whose first generic is not monospace, or
    ``initial`` — takes monospace away over inheritance and
    over a ``<code>``/``<kbd>``/``<samp>`` tag), and a stated
    CSS ``float`` the same way (the side replaces any
    enclosing float; ``none`` returns the words to the
    flow), and a stated CSS ``hyphens`` the same way
    (``auto``/``none`` replace any inherited hyphenation;
    ``manual`` returns the words to the default, breaking
    only where the text itself offers a break), and a
    stated CSS ``overflow-wrap``/``word-break`` the same
    way (``break-word``/``anywhere`` let a long unbroken
    word break rather than overflow, ``break-all`` lets
    text break between any characters and ``keep-all``
    forbids it; ``normal`` returns either to the usual
    breaking), and a
    stated CSS ``text-decoration-style`` the same way
    (``double``/``dotted``/``dashed``/``wavy`` draw the
    run's lines as stated, replacing any enclosing style;
    ``solid`` returns them to the plain line), and a
    stated CSS ``text-decoration-thickness`` the same way
    (a bucketed step or ``from-font`` draws the run's lines
    at that weight, replacing any enclosing thickness;
    ``auto`` returns them to the usual weight), and a
    stated CSS ``text-decoration-color`` the same way
    (a canonical named/hex colour draws the run's lines
    in that colour, replacing any enclosing colour;
    ``currentcolor`` returns them to the usual colour), and a
    stated CSS ``text-decoration-skip-ink`` the same way
    (``none`` draws the run's lines through descenders,
    replacing any enclosing choice; ``auto`` returns
    them to the usual breaking around descenders), and a
    stated CSS ``text-underline-offset`` the same way
    (a canonical bounded em value sets the run's
    underline that far from the words, replacing any
    enclosing offset; ``auto`` returns it to the usual
    distance), and a
    stated CSS ``text-underline-position`` the same way
    (an allowlisted keyword or keyword pair sets the
    run's underline on that side of the words,
    replacing any enclosing position; ``auto`` returns
    it to the usual side), and a
    stated CSS ``text-emphasis-style`` the same way
    (an allowlisted fill and/or shape keyword sets
    the run's emphasis marks as stated, replacing any
    enclosing marks; ``none`` returns the words to no
    marks), and a stated CSS ``text-emphasis-color``
    the same way (a canonical named/hex colour draws
    the run's marks in that colour, replacing any
    enclosing colour; ``currentcolor`` returns them
    to the usual colour), and a stated CSS
    ``text-emphasis-position`` the same way (an
    allowlisted keyword or keyword pair sets the
    run's marks on that side of the words, replacing
    any enclosing position; a stated ``over`` takes
    an enclosing ``under`` away), and a stated CSS
    ``color`` the same way (a canonical named/hex
    colour sets the words in that colour, replacing
    any enclosing colour; ``initial`` returns them to
    the usual colour), and a
    stated CSS ``writing-mode`` the same way
    (``vertical-rl``/``vertical-lr`` set the words in
    vertical columns; ``horizontal-tb`` returns words an
    enclosing vertical element set upright to horizontal
    lines, as ``writing-mode`` inherits), and a
    stated CSS ``text-orientation`` the same way
    (``upright``/``sideways`` set the glyphs in a
    vertical column as stated; ``mixed`` returns words
    an enclosing element set upright or sideways to the
    usual mixed setting, as ``text-orientation``
    inherits), and a stated CSS
    ``text-combine-upright`` the same way (``all`` and
    ``digits 2``/``digits 3``/``digits 4`` set a short
    run horizontally inside a vertical column;
    ``none`` returns words an enclosing element
    combined to the column's usual setting), and a
    stated language (``lang``/``xml:lang``, already
    normalized by ``_element_language``) replaces any
    inherited one the same way, so a foreign passage
    inside a chapter hyphenates and is pronounced as its
    own language and the words after it return to the
    enclosing one.
    ``vertical`` is "", "sup", "sub", or "baseline", ``font``
    is (em, strong, s, u, overline) states of "", "on", or "off",
    ``transform`` is "", "upper", "lower", "capitalize", or
    "none", ``caps`` is "", "small-caps", "all-small-caps",
    or "normal", ``numeric`` is "", "normal", or a canonical
    allowlisted numeric setting, ``ligatures`` is "",
    "normal", "none", or a canonical allowlisted
    ligature setting, ``variant_position`` is "",
    "normal", "sub", or "super", ``east_asian`` is "",
    "normal", or a canonical allowlisted east-asian
    setting, ``alternates`` is "", "normal", or a
    canonical allowlisted alternates setting,
    ``kerning`` is "", "auto", "normal", or
    "none", ``text_justify`` is "", "auto",
    "initial", "inter-word", "inter-character", or
    "none", ``line_break`` is "", "auto",
    "initial", "loose", "normal", "strict", or
    "anywhere", ``hanging_punctuation`` is "",
    "none", "initial", or a canonical allowlisted
    hanging-punctuation combination,
    ``font_synthesis`` is "", "initial", or a
    canonical allowlisted font-synthesis
    combination, ``text_wrap`` is a (mode, style)
    pair, each
    "" (unstated) or an allowlisted longhand
    value (``wrap``/``nowrap``;
    ``auto``/``balance``/``pretty``/``stable``),
    ``font_optical_sizing`` is "", "auto",
    "initial", or "none", ``font_variant_emoji``
    is "", "normal", "initial", "text", "emoji",
    or "unicode", ``text_rendering`` is "",
    "auto", "optimizespeed",
    "optimizelegibility", or
    "geometricprecision" (the stated keyword
    lowercased by the cascade, canonicalised
    when it rides), ``ruby_position`` is "",
    "over", "under", "inter-character", or a
    canonical ``over``/``under`` plus
    ``left``/``right`` pair (``over`` the stated
    reset, riding as no entry), ``ruby_align``
    is "", "start", "center", "space-between",
    or "space-around" (``space-around`` the
    stated reset, riding as no entry),
    ``tab_size`` is "" or a canonical bounded
    number/length (``8`` the stated reset,
    riding as no entry), ``caption_side`` is
    "", "top", or "bottom" (``top`` the stated
    reset, riding as no entry), ``empty_cells``
    is "", "show", or "hide" (``show`` the
    stated reset, riding as no entry),
    ``border_collapse`` is "", "separate", or
    "collapse" (``separate`` the stated reset,
    riding as no entry), ``table_layout`` is
    "", "auto", or "fixed" (``auto`` the
    stated reset, riding as no entry),
    ``border_spacing`` is "" or one or two
    canonical bounded lengths (``0`` the
    stated reset, riding as no entry),
    ``list_style_position`` is "", "outside",
    or "inside" (``outside`` the stated
    reset, riding as no entry),
    ``text_overflow`` is "", "clip", or
    "ellipsis" (``clip`` the stated reset,
    riding as no entry),
    ``font_size_adjust`` is "", "none",
    "from-font", or a canonical bounded
    number from 0 to 2 (``none`` the stated
    reset, riding as no entry),
    ``text_spacing_trim`` is "" or one
    allowlisted keyword (``normal`` the
    stated reset, riding as stated),
    ``text_autospace`` is "",
    ``normal``, ``no-autospace``, or the
    allowlisted tokens in canonical
    order (``normal`` the stated reset,
    riding as no entry),
    ``unicode_bidi`` is "", ``normal``,
    or one allowlisted keyword
    (``normal`` the stated reset,
    riding as no entry),
    ``image_rendering`` is "" or one
    allowlisted keyword (``auto`` the
    stated reset, riding as stated),
    ``object_fit`` is "" or one
    allowlisted keyword (``fill`` the
    stated reset, riding as stated),
    ``object_position`` is "" or one
    canonical placing (``50% 50%`` the
    stated reset, riding as stated),
    ``aspect_ratio`` is "" or one
    canonical shape (``auto`` the
    stated reset, riding as stated),
    ``image_orientation`` is "" or
    one allowlisted keyword
    (``from-image`` the stated
    reset, riding as stated),
    ``box_sizing`` is "" or one
    allowlisted keyword
    (``content-box`` the stated
    reset, riding as stated),
    ``text_size_adjust`` is "",
    ``none``, ``auto``, or a
    canonical bounded percentage
    from 0% to 1000% (``auto`` the
    stated reset, riding as stated),
    ``spacing``/``word_spacing``
    are "",
    "spaced", or "normal", ``direction`` is "", "rtl", or
    "ltr", ``font_size`` is "", "large", "small", or
    "medium", and ``font_family`` is "", "mono", or "other"
    — already reduced from the book's markup/CSS
    by ``_vertical_align``/``_font_emphasis``/
    ``_text_transform``/``_font_variant``/
    ``_stated_spacing``/``_direction``/``_font_size``/
    ``_font_family``."""
    kind = _EMPHASIS_TAGS.get(tag)
    result = current | {kind} if kind else current
    if vertical == "baseline":
        result = result - {"sub", "sup"}
    elif vertical in ("sub", "sup"):
        result = (result - {"sub", "sup"}) | {vertical}
    for state, word in zip(
            font, ("em", "strong", "s", "u", "overline")):
        if state == "on":
            result = result | {word}
        elif state == "off":
            result = result - {word}
    if transform:
        result = result - {"upper", "lower", "capitalize"}
        if transform != "none":
            result = result | {transform}
    if (caps or numeric or ligatures
            or variant_position or east_asian
            or alternates):
        result = _with_font_variant(
            result, caps, numeric, ligatures,
            variant_position, east_asian, alternates)
    if spacing:
        result = result - {"spaced"}
        if spacing == "spaced":
            result = result | {"spaced"}
    if word_spacing:
        result = result - {"word-spaced"}
        if word_spacing == "spaced":
            result = result | {"word-spaced"}
    if direction in ("rtl", "ltr"):
        result = (result - {"rtl", "ltr"}) | {direction}
    if font_size:
        result = result - {"large", "small"}
        if font_size in ("large", "small"):
            result = result | {font_size}
    if font_family == "mono":
        result = result | {"mono"}
    elif font_family == "other":
        result = result - {"mono", "code", "kbd", "samp"}
    if font_stretch:
        result = result - {"condensed", "expanded"}
        if font_stretch in ("condensed", "expanded"):
            result = result | {font_stretch}
    if hyphens:
        result = result - {"hyphens-auto", "hyphens-none"}
        if hyphens in ("auto", "none"):
            result = result | {f"hyphens-{hyphens}"}
    if overflow_wrap or word_break:
        result = _with_word_breaking(
            result, overflow_wrap, word_break)
    if decoration_style:
        result = _with_decoration_style(
            result, decoration_style)
    if decoration_thickness:
        result = _with_decoration_thickness(
            result, decoration_thickness)
    if decoration_color:
        result = _with_decoration_color(
            result, decoration_color)
    if decoration_skip_ink:
        result = _with_decoration_skip_ink(
            result, decoration_skip_ink)
    if underline_offset:
        result = _with_underline_offset(
            result, underline_offset)
    if underline_position:
        result = _with_underline_position(
            result, underline_position)
    if emphasis_style:
        result = _with_emphasis_style(
            result, emphasis_style)
    if emphasis_color:
        result = _with_emphasis_color(
            result, emphasis_color)
    if emphasis_position:
        result = _with_emphasis_position(
            result, emphasis_position)
    if text_color:
        result = _with_text_color(result, text_color)
    if kerning:
        result = _with_font_kerning(result, kerning)
    if text_justify:
        result = _with_text_justify(result, text_justify)
    if line_break:
        result = _with_line_break(result, line_break)
    if hanging_punctuation:
        result = _with_hanging_punctuation(
            result, hanging_punctuation)
    if font_synthesis:
        result = _with_font_synthesis(
            result, font_synthesis)
    if any(text_wrap):
        result = _with_text_wrap(result, *text_wrap)
    if font_optical_sizing:
        result = _with_font_optical_sizing(
            result, font_optical_sizing)
    if font_variant_emoji:
        result = _with_font_variant_emoji(
            result, font_variant_emoji)
    if text_rendering:
        result = _with_text_rendering(
            result, text_rendering)
    if ruby_position:
        result = _with_ruby_position(
            result, ruby_position)
    if ruby_align:
        result = _with_ruby_align(
            result, ruby_align)
    if tab_size:
        result = _with_tab_size(
            result, tab_size)
    if caption_side:
        result = _with_caption_side(
            result, caption_side)
    if empty_cells:
        result = _with_empty_cells(
            result, empty_cells)
    if border_collapse:
        result = _with_border_collapse(
            result, border_collapse)
    if table_layout:
        result = _with_table_layout(
            result, table_layout)
    if border_spacing:
        result = _with_border_spacing(
            result, border_spacing)
    if list_style_position:
        result = _with_list_style_position(
            result, list_style_position)
    if text_overflow:
        result = _with_text_overflow(
            result, text_overflow)
    if font_size_adjust:
        result = _with_font_size_adjust(
            result, font_size_adjust)
    if text_spacing_trim:
        result = _with_text_spacing_trim(
            result, text_spacing_trim)
    if text_autospace:
        result = _with_text_autospace(
            result, text_autospace)
    if unicode_bidi:
        result = _with_unicode_bidi(
            result, unicode_bidi)
    if image_rendering:
        result = _with_image_rendering(
            result, image_rendering)
    if object_fit:
        result = _with_object_fit(
            result, object_fit)
    if object_position:
        result = _with_object_position(
            result, object_position)
    if aspect_ratio:
        result = _with_aspect_ratio(
            result, aspect_ratio)
    if image_orientation:
        result = _with_image_orientation(
            result, image_orientation)
    if box_sizing:
        result = _with_box_sizing(
            result, box_sizing)
    if text_size_adjust:
        result = _with_text_size_adjust(
            result, text_size_adjust)
    if writing_mode in _WRITING_MODES:
        result = _with_writing_mode(result, writing_mode)
    if text_orientation in _TEXT_ORIENTATIONS:
        result = _with_text_orientation(
            result, text_orientation)
    if text_combine in _TEXT_COMBINES:
        result = _with_text_combine(result, text_combine)
    if float_side:
        # A stated float replaces any enclosing one (a floated
        # drop cap inside a floated aside floats its own way);
        # ``none`` puts the words back in the flow. Float does
        # not inherit in a browser, but the words inside a
        # floated element are the floated box's words, so the
        # side rides the runs until the element closes.
        result = result - {"float-left", "float-right"}
        if float_side in ("float-left", "float-right"):
            result = result | {float_side}
    if language:
        result = _with_language(result, language)
    return result


_PARAGRAPH_KINDS = {
    "p", "h1", "h2", "h3", "h4", "h5", "h6",
    "li", "blockquote", "pre", "tr", "dt", "dd", "hr",
}

# The only alignments a block may carry into the reader. The book
# states alignment in an inline ``style`` (``text-align: center``,
# the title-page and epigraph shape), in a stylesheet rule for its
# element/class/id (where most books actually state it — a centred
# title page is usually ``.title { text-align: center }``), or in
# the older ``align`` attribute; either way only one of these six
# words survives, so nothing of the book's CSS text itself reaches
# the page. ``start``/``end`` are the logical alignments modern
# books state (``.end { text-align: end }`` for a signature or a
# date): they are kept as stated, not resolved to left/right at
# extraction, so the reader's browser sets them against the
# block's own stated direction — ``end`` is the right in a
# left-to-right passage and the left in a right-to-left one.
# ``match-parent`` and ``justify-all`` are not read.
_ALIGNMENTS = {"left", "right", "center", "justify",
               "start", "end"}

# The only last-line alignments a block, cell, or group may
# carry: a stated CSS ``text-align-last`` — the justified
# paragraph whose last line the book centres, the signature
# block whose last line it sets at the end — reduced to the
# same six words alignment carries, whether stated inline or
# by class, so nothing of the book's CSS text itself reaches
# the page. The property inherits, and its initial value is
# ``auto`` (the last line follows ``text-align``, or the
# start when that justifies), so a stated ``auto``/``initial``
# resets an inherited last-line alignment and stamps nothing,
# while a stated ``inherit``/``unset`` keeps the inherited
# one. ``match-parent`` is not read, as with ``text-align``.
_ALIGN_LAST_VALUES = _ALIGNMENTS
_ALIGN_LAST_STATED = _ALIGN_LAST_VALUES | {
    "auto", "initial", "inherit", "unset"}


def _list_int(value) -> int | None:
    """An ``ol start`` / ``li value`` attribute as a bounded
    integer, or None. Only a plain signed run of digits counts;
    anything else — words, markup, a number long enough to be a
    payload — is not a marker the book gets to state."""
    if value is None:
        return None
    text = str(value).strip()
    digits = text[1:] if text[:1] in ("+", "-") else text
    if not digits.isdigit() or len(digits) > 7:
        return None
    number = int(text)
    return number if -1_000_000 <= number <= 1_000_000 else None


# The only list markers a list may carry into the reader. A book
# that letters its sub-points (a, b, c) or numbers them in roman
# numerals is saying something a plain 1, 2, 3 does not — references
# in the text point at "point (b)" — so the marker style survives,
# reduced to one of these words whether stated by the older
# ``type`` attribute or by CSS ``list-style-type`` (inline or
# stylesheet), the ``list-style`` shorthand stating it
# together with the position it resets, expanded to the
# two longhands in declaration order (see
# ``_list_style_declarations``). Marker images other than
# ``none`` and custom counter styles are not read — a
# shorthand naming one states nothing at all; a stated
# ``list-style-position`` rides the run instead (see
# ``_LIST_STYLE_POSITION_VALUES``).
_LIST_STYLES = {
    "decimal", "decimal-leading-zero", "lower-alpha", "upper-alpha",
    "lower-roman", "upper-roman", "disc", "circle", "square", "none",
}
# The ``type`` attribute's one-letter codes are case-sensitive:
# ``a`` and ``A`` are different markers.
_LIST_TYPE_STYLES = {
    "1": "decimal", "a": "lower-alpha", "A": "upper-alpha",
    "i": "lower-roman", "I": "upper-roman",
    "disc": "disc", "circle": "circle", "square": "square",
}


def _css_declaration(declarations: str, prop: str,
                     allowed) -> tuple[str, bool]:
    """The ``prop`` a declaration block states, as (value,
    important), or ("", False), keeping only values in
    ``allowed``. An ``!important`` declaration beats a normal one
    wherever it sits; within one importance the last valid
    declaration wins and invalid ones are ignored, as in a
    browser. Every other property is dropped — only the few
    properties this reader honours are read from a book's CSS,
    and only as allowlisted words."""
    found = ("", False)
    for declaration in declarations[:8192].split(";"):
        name, sep, value = declaration.partition(":")
        if not sep or name.strip().lower() != prop:
            continue
        value = value.strip().lower()
        important = value.endswith("!important")
        if important:
            value = value[:-len("!important")].strip()
        if value in allowed and (important or not found[1]):
            found = (value, important)
    return found


def _text_align_declaration(declarations: str) -> tuple[str, bool]:
    return _css_declaration(declarations, "text-align", _ALIGNMENTS)


# The only vertical positions a run may carry: ``super`` and
# ``sub`` raise/lower it like ``<sup>``/``<sub>``; ``baseline``
# puts a raised/lowered run back on the line. Lengths,
# percentages, and the table-cell values (top/middle/bottom/…)
# state layout this reader does not render and are not read.
_VERTICAL_ALIGNMENTS = {"super": "sup", "sub": "sub",
                        "baseline": "baseline"}

# The only font styles/weights a run may carry: ``italic``/
# ``oblique`` state the emphasis ``<em>`` states and ``normal``
# takes it away; ``bold``/``bolder`` and the numeric weights a
# browser renders bold (600 and up) state ``<strong>``'s
# emphasis and ``normal``/lighter numeric weights take it away.
# ``lighter`` is relative to the inherited weight and an
# ``oblique`` angle or a variable-font weight (350) states a
# degree this reader does not render, so none of those is read.
_FONT_STYLES = {"italic", "oblique", "normal"}
_FONT_WEIGHTS = {"bold", "bolder", "normal",
                 "100", "200", "300", "400", "500",
                 "600", "700", "800", "900"}

# The only text decorations a run may carry: ``underline``
# states the underline ``<u>`` states (a name or term set apart
# in the book; the reader's own links are anchors in its link
# colour, so an underlined run is not one), ``overline`` the
# rule above the words, and ``line-through`` the strikethrough
# ``<s>`` states — alone or combined in any order — and ``none``
# takes every line away. A stated decoration names lines to add:
# a run stating only ``underline`` inside struck text keeps the
# inherited strike, as in a browser, where an ancestor's line
# propagates; only ``none`` switches all three off over
# inheritance, as it already did for the strike. The
# shorthand may also name the style its lines are drawn in
# (``underline wavy``, in any order, or the style alone for
# a line stated around it), read as ``text-decoration-style``
# is, and the thickness they are drawn at (``underline
# 0.13em``, ``wavy from-font``), read as
# ``text-decoration-thickness`` is and kept only as the
# bucketed step it reduces to, and the colour they are
# drawn in (``underline dotted red``, ``#c00 overline``),
# read as ``text-decoration-color`` is and kept only as
# the canonical colour it reduces to; blink is not read,
# so a value naming it (or a functional colour such as
# ``rgb(255, 0, 0)``) states nothing, as does one naming
# a line, style, thickness, or colour twice. The
# ``text-decoration-line`` longhand names lines only, so
# a style, thickness, or colour word there states nothing
# either.
_TEXT_DECORATION_LINES = ("underline", "overline", "line-through")
_TEXT_DECORATION_LINE_VALUES = {"none"} | {
    " ".join(combo)
    for count in (1, 2, 3)
    for combo in _permutations(_TEXT_DECORATION_LINES, count)}


def _text_decoration_value(value: str) -> str:
    """One ``text-decoration`` shorthand value reduced to
    its stated lines, style word, ``thickness-<code>``
    marker, and ``color-<colour>`` marker in that fixed
    order, or "" when it states nothing this reader
    honours. The stated thickness itself is never kept,
    only the bucketed step (or ``auto``/``from-font``) it
    reduces to, and the stated colour only as the
    canonical colour it reduces to."""
    lines: list = []
    style = ""
    thickness = ""
    color = ""
    for word in value.split():
        if word in _TEXT_DECORATION_LINES or word == "none":
            if word in lines or (
                    "none" in lines
                    or (word == "none" and lines)):
                return ""
            lines.append(word)
        elif word in _DECORATION_STYLES:
            if style:
                return ""
            style = word
        else:
            reduced = _decoration_thickness_value(word)
            if reduced:
                if thickness:
                    return ""
                thickness = reduced
                continue
            reduced = normalize_decoration_color(word)
            if not reduced or color:
                return ""
            color = reduced
    if not lines and not style and not thickness \
            and not color:
        return ""
    parts = list(lines)
    if style:
        parts.append(style)
    if thickness:
        parts.append(f"thickness-{thickness}")
    if color:
        parts.append(f"color-{color}")
    return " ".join(parts)


def _decoration_declaration(declarations: str, prop: str,
                            reducer) -> tuple[str, bool]:
    """The ``prop`` a declaration block states, as (value,
    important) with the value already reduced by
    ``reducer``, or ("", False) — the same
    ``!important``/last-valid-wins reading as
    ``_css_declaration``, for the decoration properties
    whose values are not allowlisted words."""
    found = ("", False)
    for declaration in declarations[:8192].split(";"):
        name, sep, value = declaration.partition(":")
        if not sep or name.strip().lower() != prop:
            continue
        value = value.strip().lower()
        important = value.endswith("!important")
        if important:
            value = value[:-len("!important")].strip()
        reduced = reducer(value)
        if reduced and (important or not found[1]):
            found = (reduced, important)
    return found

# The only text transforms a run may carry: ``uppercase``/
# ``lowercase``/``capitalize`` state how the words are shown (a
# heading set in capitals by class) and ``none`` returns them to
# their own casing. ``full-width``/``full-size-kana`` state a
# glyph substitution this reader does not render and are not
# read. The extracted plain text is never rewritten — search
# keeps the author's casing; only the showing changes.
_TEXT_TRANSFORMS = {"uppercase": "upper", "lowercase": "lower",
                    "capitalize": "capitalize", "none": "none"}

# The only floats a run may carry: ``left``/``right`` set the
# words apart at that side with the following text wrapping
# around them — the drop cap opening a chapter, the pull quote
# or sidebar set beside the prose — and ``none`` returns words
# an enclosing element floated to the flow. Only the side is
# kept, never the stated width or margins: the reader shows a
# float at one fixed width. The logical ``inline-start``/
# ``inline-end`` values are not read (they resolve against a
# direction this reduction does not carry), and a float inside
# a table is not read either: a cell is one place in the grid,
# and floating its words would break the columns the table
# states (see _cell_runs).
_FLOATS = {"left": "float-left", "right": "float-right",
           "none": "none"}
_FLOAT_KINDS = frozenset({"float-left", "float-right"})

# The only clears a block may carry: ``left``/``right``/``both``
# state that the block starts below floats on that side — the
# heading after a pull quote, the section after a floated
# sidebar, the empty ``.clear { clear: both; }`` spacer books
# put between them — and ``none`` states no clearing, so it
# overrides a stylesheet clear on the same element under the
# cascade. Only the side is kept; no CSS text reaches the
# page. The logical ``inline-start``/``inline-end`` values are
# not read, as with ``float``. Clear does not inherit, and the
# reader has no container box to clear with, so a container's
# clear is carried to the first text block inside it (the
# block a browser would start below the float because the
# container's own box starts there) and consumed there; an
# empty cleared spacer likewise lends its clear to the next
# text block instead of standing as an empty paragraph, so
# search and the text cap never see it. A clear with no text
# block after it in the chapter — a trailing spacer, or one
# before only an image, a table, or a scene break — is
# carried past those to the next text block, and states
# nothing when none follows. A clear stated inside a table
# is not read: a cell is one place in the grid, as with
# ``float``; a clear on the table, a scene break, or a
# container is carried to the next text block the same way,
# so the words after it still start below the float even
# though the table or rule itself is shown where it sits.
_CLEARS = {"left": "left", "right": "right", "both": "both",
           "none": "none"}
_CLEAR_VALUES = {"left", "right", "both"}
# The elements whose stated clear is read: block and container
# elements. A clear on an inline element states nothing in a
# browser either, and one inside a table is not read (above).
_CLEAR_TAGS = _BLOCK_TAGS | {
    "div", "section", "article", "aside", "nav", "header",
    "footer", "main", "ul", "ol", "dl", "details", "summary",
    "figure", "table", "hr", "body",
}

# The only page breaks a block may carry: a stated CSS
# ``break-before``/``break-after`` (or the legacy
# ``page-break-before``/``page-break-after`` aliases) of
# ``page``/``always`` — the part title or chapter section a
# book starts on a fresh page, the end of a part after which
# the next starts fresh — reduced to one bit on the first
# text block after the break. The page-side values
# ``left``/``right``/``recto``/``verso`` state a fresh page
# too, so they map to the same bit; which side of a spread
# it would land on is not kept, as this reader is one
# continuous column with no facing pages. ``auto``,
# ``avoid``, ``avoid-page``, and ``none`` state no forced
# break, so they override a stylesheet break on the same
# element under the cascade; they do not undo a break an
# enclosing container or a preceding block already stated,
# any more than ``clear: none`` undoes a cleared container.
# The column/region values state a break this reader has no
# columns to honour, so they are not read. No CSS text
# reaches the
# page. A break does not inherit and the reader has no
# container box, so — as with ``clear`` — a container's
# ``break-before`` is carried to the first text block
# inside it and an empty spacer's to the next text block,
# consumed there; a ``break-after`` is carried to the first
# text block after the element stating it, however many
# blocks it held. A break stated before only an image, a
# table, or a scene break is carried past those to the
# next text block, and a break with no text block after it
# in the chapter — a trailing ``break-after``, an empty
# spacer at the end — states nothing, as does one before
# the chapter's first block: the chapter already starts
# fresh, and no empty paragraph stands in the text for
# search or the cap to see. Consecutive stated breaks are
# one break. A break stated inside a table is not read: a
# cell is one place in the grid, as with ``float``/``clear``;
# one on the table itself is carried as above. A break on
# an inline element is not read.
_PAGE_BREAKS = {"page": "page", "always": "page",
                "left": "page", "right": "page",
                "recto": "page", "verso": "page",
                "auto": "none", "avoid": "none",
                "avoid-page": "none", "none": "none"}
# The elements whose stated page break is read: block and
# container elements, as with ``clear`` — except a row or
# caption, which sit inside a table's grid.
_PAGE_BREAK_TAGS = _CLEAR_TAGS - {"tr", "caption"}

# The only keep-together values a block, cell, or group may
# carry: a stated CSS ``break-inside`` of ``avoid`` (the
# poem stanza, figure, or blockquote a book asks not to
# split across pages or columns when the reader is paged
# or printed), ``avoid-page``/``avoid-column`` (the same
# ask for one kind of break), and the legacy
# ``page-break-inside`` alias of ``avoid`` — reduced to
# the one allowlisted word, so no CSS text reaches the
# page. ``auto`` states no keep-together, so it overrides
# a stylesheet value on the same element under the
# cascade; ``avoid-region`` states a break this reader
# has no regions to honour and is not read. Break-inside
# does not inherit, and the reader has no container box
# for a stanza/quotation/list/table, so — as with a
# container's shading or border — a container's stated
# value is carried to each text block, row, or group
# inside it and shown on each, so each block is kept
# whole even though a break between two blocks of a
# multi-block container can still fall there (documented
# limit); a stated ``auto`` inside such a container does
# not undo the container's ask, any more than a stated
# transparent background unshades it. A row's own value
# rides the row and a cell's the cell; a value stated on
# a block inside a cell, on an inline element, or on the
# chapter's html/body is not read.
_BREAK_INSIDE_VALUES = {"avoid", "avoid-page", "avoid-column"}
_BREAK_INSIDE_STATED = _BREAK_INSIDE_VALUES | {"auto"}
# The elements whose stated break-inside is read: block,
# container, table-part, and group elements.
_BREAK_INSIDE_TAGS = (_CLEAR_TAGS | {
    "td", "th", "thead", "tbody", "tfoot", "figcaption",
}) - {"hr", "body"}


def _union_break_inside(first: str, second: str) -> str:
    """Two keep-together values combined: ``avoid`` asks
    for no break of any kind, so it absorbs the narrower
    asks, and ``avoid-page`` with ``avoid-column`` asks
    for both, which is ``avoid``. "" and a stated
    ``auto`` ask for nothing and add nothing."""
    values = {value for value in (first, second)
              if value in _BREAK_INSIDE_VALUES}
    if "avoid" in values or len(values) > 1:
        return "avoid"
    return values.pop() if values else ""


# The only ``orphans``/``widows`` counts a block, cell,
# or group may carry: a stated CSS ``orphans: 3`` (the
# fewest lines of a paragraph a book asks to leave at
# the foot of a page or column before a break) or
# ``widows: 3`` (the fewest to carry to the top of the
# next), as one allowlisted count from 1 to 10, so no
# CSS text reaches the page. Both properties inherit
# and their initial value is 2, so a stated or
# inherited 2 is the reader's own default and is not
# stamped (a stated ``initial`` or ``2`` inside a
# container stating 3 resets the block to that default
# by stamping nothing); a stated ``inherit``/``unset``
# keeps the inherited count. A count past 10, zero, a
# negative or fractional count, or a non-integer states
# nothing, as an invalid declaration does in a browser:
# no book means a paragraph to hold ten lines from a
# break here, and an unbounded count could strand a
# block whole. The reader has no container box, so —
# as with ``break-inside`` — each block, row, cell, or
# group inside a container is stamped with the count
# it inherits or states, and the reader shows the one
# fixed declaration it names. A value on an inline
# element or on a block inside a cell is not read; a
# value on the chapter's html/body is, as both
# properties inherit from there.
_ORPHANS_WIDOWS_VALUES = (
    {str(count) for count in range(1, 11)} - {"2"})
_ORPHANS_WIDOWS_STATED = _ORPHANS_WIDOWS_VALUES | {"2", "inherit"}
# The elements whose stated orphans/widows are read:
# block, container, table-part, and group elements,
# and the chapter's html/body they inherit from.
_ORPHANS_WIDOWS_TAGS = _BREAK_INSIDE_TAGS | {"html", "body"}
# The elements whose stated ``text-align-last`` is read: the
# same block, container, table-part, and group elements, and
# the chapter's html/body it inherits from. A value on an
# inline element states nothing, as the property applies to
# block containers; a value on a block inside a cell is not
# read either — the cell is one place in the grid.
_ALIGN_LAST_TAGS = _ORPHANS_WIDOWS_TAGS


def _merge_orphans_widows(inherited: tuple,
                          stated: tuple) -> tuple:
    """An element's effective (orphans, widows): its own
    stated count where it states one, the inherited
    count where it states none or ``inherit`` — each
    property on its own, as both inherit in a browser."""
    return tuple(
        own if own in _ORPHANS_WIDOWS_STATED
        and own != "inherit" else kept
        for own, kept in zip(stated, inherited))


def _stamped_orphans_widows(pair: tuple) -> tuple:
    """An effective (orphans, widows) pair as stamped on
    a block: each count kept only when it is one this
    reader shows — a stated or inherited 2, the initial
    value, stamps nothing."""
    if not isinstance(pair, (tuple, list)) or len(pair) != 2:
        return ("", "")
    return tuple(
        value if value in _ORPHANS_WIDOWS_VALUES else ""
        for value in pair)


# The only multi-column layout a block, cell, or group may
# carry: a stated CSS ``column-count`` of 2, 3, or 4 (the
# reference work, newspaper, or index a book sets in
# columns; a stated 5-12 is clamped to 4, the most this
# reader's column can hold, and anything larger states
# nothing), a stated ``column-width`` bucketed to one of
# a few fixed em steps, or both — reduced to one
# allowlisted kind ("2", "3w18", "w14", …), so no CSS
# text reaches the page. ``1``/``auto`` states a single
# column, so it resets a stylesheet value on the same
# element under the cascade. Column properties do not
# inherit: they apply to the block container, and the
# reader has no container box, so a container's kind is
# stamped on each block it holds and the reader shows
# consecutive blocks of one kind inside one fixed
# multi-column box, where they balance across the
# columns as the book set them. The innermost stated
# container wins for the blocks inside it; a nested
# ``1``/``auto`` does not undo an enclosing container's
# columns, as in a browser that block still sits in one
# of the outer columns. A figure's or section's own kind
# is stamped on the blocks inside it (its content flows
# in columns), while a container around it stamps the
# group itself. A cell's own kind rides the cell. A
# value on an inline element, on a row or row group, on
# a block inside a cell, or on the chapter's html/body
# is not read, and neither are vendor-prefixed
# spellings.
#
# The gap between the columns rides in the same kind:
# a stated ``column-gap`` (or the column component of
# the ``gap`` shorthand) on the element stating the
# columns adds ``~g<step>`` to the kind ("2~g4",
# "2:dotted-thick~g0"), so the gap stamps, groups, and
# resets with the columns it belongs to. The stated
# length (or percentage, reckoned against a nominal
# container width) is bucketed to one of a few fixed
# em steps and clamped, never kept; ``normal`` is the
# one-em step a browser gives it in multi-column
# layout, and the reader's own two-em default step
# rides unstated, as the default width step does. A
# gap stated without columns on the same element
# shows nothing and does not undo an enclosing
# container's gap, as with the rule.
#
# A stated ``column-span: all`` — the heading or
# figure a book sets across every column — is the
# kind ``span`` when the element states no columns of
# its own: stamped on the block (or on each block a
# spanning container holds, or on the figure/section
# group itself), it keeps an enclosing container's
# kind off it, so the reader closes the multi-column
# box, shows the block at the full width, and resumes
# the columns after it. ``none`` is stated, not
# absent: it resets a stylesheet ``all`` on the same
# element under the cascade. An element stating both
# its own columns and ``all`` carries its own kind,
# which already stands it apart from the enclosing
# columns (a figure/section group so stated carries
# ``span`` itself while its blocks carry its kind).
# A span on a cell is not read: a cell is no child of
# a multi-column box.
#
# How the columns fill rides in the same kind: a
# stated ``column-fill: auto`` (fill each column in
# turn) or ``balance-all`` (balance even across a
# spanner) on the element stating the columns adds
# ``=auto``/``=balance-all`` after any gap, so the
# fill stamps, groups, and resets with the columns it
# belongs to. ``balance`` is the initial value and
# the reader's own default, so it rides unstated, as
# the default gap step does, but stating it resets a
# stylesheet ``auto`` on the same element under the
# cascade. A fill stated without columns on the same
# element shows nothing and does not undo an
# enclosing container's fill, as with the rule.
#
# The rule between the columns rides in the same kind:
# a stated ``column-rule`` (or its width/style/color
# longhands) on the element stating the columns adds
# ``:<style>-<width>`` to the kind ("2:dotted-thick"),
# so the rule stamps, groups, and resets with the
# columns it belongs to and consecutive blocks under a
# different rule sit in a different box. Only a visible
# style at a bucketed width (``thin``/``medium``/
# ``thick``; a stated length bucketed, never kept)
# rides: ``none``/``hidden``, a zero width, or a
# transparent color states no rule, as in a browser,
# and the shorthand resets the longhands it omits
# (``column-rule: thick`` alone states style ``none``
# and shows nothing). The stated color is never kept —
# only whether it would show — and the reader draws
# the rule in its own text color. A rule stated
# without columns on the same element shows nothing
# and does not undo an enclosing container's rule,
# as in a browser it belongs to a multi-column box
# that element does not state.
_COLUMN_WIDTH_STEPS = (10, 14, 18, 24)
_COLUMN_RULE_STYLES = (
    "solid", "dotted", "dashed", "double", "groove",
    "ridge", "inset", "outset")
_COLUMN_RULE_WIDTHS = ("thin", "medium", "thick")
_COLUMN_BASE_KINDS = (
    {str(count) for count in (2, 3, 4)}
    | {f"w{step}" for step in _COLUMN_WIDTH_STEPS}
    | {f"{count}w{step}" for count in (2, 3, 4)
       for step in _COLUMN_WIDTH_STEPS})
# The bucketed gap steps a kind may carry after
# ``~``; ``g2`` is the reader's default and never
# rides in a kind, but is a stated value in the
# cascade, so stating it resets a stylesheet gap.
_COLUMN_GAP_STEPS = ("g0", "g05", "g1", "g3", "g4")
_COLUMN_RULED_KINDS = _COLUMN_BASE_KINDS | {
    f"{base}:{style}-{width}"
    for base in _COLUMN_BASE_KINDS
    for style in _COLUMN_RULE_STYLES
    for width in _COLUMN_RULE_WIDTHS}
_COLUMN_FILLS = ("auto", "balance-all")
_COLUMN_GAPPED_KINDS = (_COLUMN_RULED_KINDS
                        | {f"{kind}~{step}"
                           for kind in _COLUMN_RULED_KINDS
                           for step in _COLUMN_GAP_STEPS})
_COLUMN_KINDS = (_COLUMN_GAPPED_KINDS
                 | {f"{kind}={fill}"
                    for kind in _COLUMN_GAPPED_KINDS
                    for fill in _COLUMN_FILLS}
                 | {"span"})
# The elements whose stated columns are read: block,
# container, table, caption, cell, and group elements.
_COLUMN_TAGS = (_BREAK_INSIDE_TAGS | {"caption"}) - {
    "tr", "thead", "tbody", "tfoot"}

# The only font-variant caps a run may carry: ``small-caps``/
# ``all-small-caps`` state how the words are shown (the
# chapter-opening line set in small caps by class) and
# ``normal`` switches an inherited small caps off. The other
# caps values (``petite-caps``, ``all-petite-caps``,
# ``unicase``, ``titling-caps``) state showings this reader
# does not render and are not read. Shown, not rewritten,
# like ``text-transform``: the extracted plain text keeps
# the author's own casing.
#
# The only font-variant numeric setting a run may carry:
# the figure, spacing, and fraction choices a book states
# for its numbers — ``lining-nums``/``oldstyle-nums`` (the
# figures in a table or a running text), ``proportional-
# nums``/``tabular-nums`` (whether the digits line up in
# columns), ``diagonal-fractions``/``stacked-fractions``
# (how a fraction is set) — beside ``ordinal`` (the raised
# letters of 1st/2nd) and ``slashed-zero`` (the zero a
# reference number must not be mistaken for an O), inline
# or by class, on a container, a paragraph, or an inline
# span, a nested passage stating its own the same way.
# Only the allowlisted keywords survive, at most one from
# each of the figure/spacing/fraction pairs, ``ordinal``
# and ``slashed-zero`` combining with any of them, in the
# canonical order the pairs are listed here however the
# book ordered them, so nothing of the book's CSS text
# itself reaches the page. ``normal`` alone is no numeric
# setting, the one every run starts in, so it rides as no
# word at all — it is read only as the reset that takes
# an enclosing setting away, as ``normal`` resets the
# caps beside it. A keyword named twice, both halves of
# a pair, ``normal`` beside another keyword,
# ``inherit``/``unset``/``initial``, functional values
# (``var()``, ``calc()``, ``url()``), and vendor-prefixed
# spellings are not read: an unread value states nothing,
# so the numbers beside it still show with the setting
# already carried.
#
# The only font-variant ligature setting a run may
# carry: which letter joinings the book states —
# ``common-ligatures``/``no-common-ligatures`` (the
# fi/fl joins of ordinary text, or a passage set
# without them), ``discretionary-ligatures``/``no-
# discretionary-ligatures`` (the rarer joins a
# display line asks for), ``historical-ligatures``/
# ``no-historical-ligatures``, and ``contextual``/
# ``no-contextual`` (contextual alternates) — inline
# or by class, on a container, a paragraph, or an
# inline span, a nested passage stating its own the
# same way. Only the allowlisted keywords survive, at
# most one from each pair, in the canonical order the
# pairs are listed here however the book ordered
# them, so nothing of the book's CSS text itself
# reaches the page. ``normal`` alone is the usual
# joining every run starts in, so it rides as no word
# at all — it is read only as the reset that takes
# an enclosing setting away, as ``normal`` resets the
# caps and the numeric setting beside it. ``none``
# alone is every ligature off, a showing of its own
# rather than the usual one, so it rides as stated.
# A keyword named twice, both halves of a pair,
# ``normal`` or ``none`` beside another keyword,
# ``inherit``/``unset``/``initial``, functional values
# (``var()``, ``calc()``, ``url()``), and vendor-
# prefixed spellings are not read: an unread value
# states nothing, so the words beside it still show
# with the setting already carried.
#
# The only font-variant position a run may carry:
# ``sub``/``super`` — the footnote marker or formula
# index the book sets with the font's own subscript
# or superscript forms instead of a ``<sub>``/``<sup>``
# tag or a ``vertical-align`` — inline or by class,
# on a container, a paragraph, or an inline span, a
# nested passage stating its own the same way. Only
# the one allowlisted keyword survives, so nothing
# of the book's CSS text itself reaches the page.
# ``normal`` alone is the usual baseline every run
# starts in, so it rides as no word at all — it is
# read only as the reset that takes an enclosing
# position away, as ``normal`` resets the caps, the
# numeric setting, and the ligature setting beside
# it. ``sub`` and ``super`` together, a keyword
# twice, ``normal`` beside another keyword,
# ``inherit``/``unset``/``initial``, functional
# values (``var()``, ``calc()``, ``url()``), and
# vendor-prefixed spellings are not read: an unread
# value states nothing, so the words beside it
# still show with the position already carried.
#
# The only font-variant east-asian setting a run
# may carry: the East Asian glyph forms a book
# states — ``jis78``/``jis83``/``jis90``/``jis04``
# or ``simplified``/``traditional`` (which
# character forms), ``full-width``/
# ``proportional-width`` (how wide they sit), and
# ``ruby`` (the forms for ruby annotation text) —
# inline or by class, on a container, a paragraph,
# or an inline span, a nested passage stating its
# own the same way. Only the allowlisted keywords
# survive, at most one variant and one width
# beside ``ruby``, in the canonical order variant,
# width, ruby however the book ordered them, so
# nothing of the book's CSS text itself reaches
# the page. ``normal`` alone is the usual forms
# every run starts in, so it rides as no word at
# all — it is read only as the reset that takes
# an enclosing setting away, as ``normal`` resets
# the caps, the numeric and ligature settings,
# and the position beside it. Two variants, two
# widths, a keyword twice, ``normal`` beside
# another keyword, ``inherit``/``unset``/
# ``initial``, functional values (``var()``,
# ``calc()``, ``url()``), and vendor-prefixed
# spellings are not read: an unread value states
# nothing, so the words beside it still show with
# the setting already carried.
#
# The only font-variant alternates setting a run
# may carry: the alternate glyph forms a book
# states — ``historical-forms`` alone, or the
# named forms ``stylistic(<name>)``,
# ``styleset(<name>, ...)``,
# ``character-variant(<name>, ...)``,
# ``swash(<name>)``, ``ornaments(<name>)``, and
# ``annotation(<name>)``, at most one of each
# function — inline or by class, on a container, a
# paragraph, or an inline span, a nested passage
# stating its own the same way. Only
# ``historical-forms`` or those allowlisted
# functions survive, in the canonical function
# order stylistic, styleset, character-variant,
# swash, ornaments, annotation however the book
# ordered them, and a name survives only as a
# strictly bounded identifier — ASCII letters,
# digits, hyphen, and underscore, not starting
# with a digit, at most 32 characters, at most
# eight names in a styleset/character-variant
# list — rebuilt here, so nothing of the book's
# CSS text itself reaches the page; a name keeps
# its stated case, as a feature-value name is
# case-sensitive. ``normal`` alone is the usual
# forms every run starts in, so it rides as no
# word at all — it is read only as the reset that
# takes an enclosing setting away, as ``normal``
# resets the caps, the numeric and ligature
# settings, the position, and the east-asian
# setting beside it. ``historical-forms`` or
# ``normal`` beside another value, a function
# twice, a name twice in one list, an overlong or
# overfull name list, ``inherit``/``unset``/
# ``initial``/``revert``, other functional values
# (``var()``, ``calc()``, ``url()``), quoted or
# escaped names, and vendor-prefixed spellings
# are not read: an unread value states nothing,
# so the words beside it still show with the
# setting already carried.
#
# The ``font-variant`` shorthand names the caps, the
# numeric setting, the ligature setting, the
# position, the east-asian setting, and the
# alternates setting together (``small-caps
# tabular-nums no-common-ligatures super
# traditional full-width historical-forms``); all
# six are read, and the shorthand resets the six
# longhands together, as CSS states it: a
# shorthand naming only caps states ``normal``
# for the numeric, ligature, east-asian, and
# alternates settings and the position, and
# likewise for one naming only a numeric setting,
# only ligatures, only a position, only
# east-asian keywords, or only
# ``historical-forms``, so a later shorthand
# overrides an earlier longhand and a later
# longhand overrides the shorthand's component
# beside it (see ``_font_variant_declarations``).
# ``normal`` alone in the shorthand states
# ``normal`` for all six, and ``none`` alone
# states ``none`` for the ligatures with ``normal``
# for the other five, as CSS states them; either
# beside another keyword is not a shorthand value
# and states nothing. Only ``historical-forms``
# of the alternates values may ride the
# shorthand, as CSS states it: a shorthand naming
# a functional alternates value
# (``stylistic(...)`` and its kin), a showing this
# reader does not render — the other caps values
# — or a keyword twice, or both halves of a pair
# states nothing at all, as a ``text-emphasis``
# shorthand naming an unread form does, and the
# shorthand's resetting of those other
# sub-properties is not modelled.
_FONT_VARIANT_CAPS = {"small-caps": "small-caps",
                      "all-small-caps": "all-small-caps",
                      "normal": "normal"}
_FONT_VARIANT_NUMERIC_GROUPS = (
    ("lining-nums", "oldstyle-nums"),
    ("proportional-nums", "tabular-nums"),
    ("diagonal-fractions", "stacked-fractions"),
    ("ordinal",),
    ("slashed-zero",))
_FONT_VARIANT_NUMERIC_TOKENS = frozenset(
    token for group in _FONT_VARIANT_NUMERIC_GROUPS
    for token in group)
_NUMERIC_PREFIX = "numeric:"
_FONT_VARIANT_LIGATURE_GROUPS = (
    ("common-ligatures", "no-common-ligatures"),
    ("discretionary-ligatures",
     "no-discretionary-ligatures"),
    ("historical-ligatures", "no-historical-ligatures"),
    ("contextual", "no-contextual"))
_FONT_VARIANT_LIGATURE_TOKENS = frozenset(
    token for group in _FONT_VARIANT_LIGATURE_GROUPS
    for token in group)
_LIGATURES_PREFIX = "ligatures:"
_FONT_VARIANT_POSITIONS = {"sub": "sub",
                           "super": "super",
                           "normal": "normal"}
_VARIANT_POSITION_PREFIX = "variant-position:"
_FONT_VARIANT_EAST_ASIAN_VARIANTS = (
    "jis78", "jis83", "jis90", "jis04",
    "simplified", "traditional")
_FONT_VARIANT_EAST_ASIAN_WIDTHS = (
    "full-width", "proportional-width")
_FONT_VARIANT_EAST_ASIAN_TOKENS = frozenset(
    _FONT_VARIANT_EAST_ASIAN_VARIANTS
    + _FONT_VARIANT_EAST_ASIAN_WIDTHS + ("ruby",))
_EAST_ASIAN_PREFIX = "east-asian:"
# The alternates functions in canonical order, with
# whether each names a comma-separated list of
# feature-value names (``styleset``/
# ``character-variant``) or one name only.
_FONT_VARIANT_ALTERNATES_FUNCTIONS = (
    ("stylistic", False),
    ("styleset", True),
    ("character-variant", True),
    ("swash", False),
    ("ornaments", False),
    ("annotation", False))
_ALTERNATES_PREFIX = "alternates:"
# The only kerning setting a run may carry:
# ``normal``/``none`` — the font's own letter-pair
# spacing stated on or off — inline or by class, on
# a container, a paragraph, or an inline span, a
# nested passage stating its own the same way, as
# ``font-kerning`` inherits. Only the one
# allowlisted keyword survives, so nothing of the
# book's CSS text itself reaches the page.
# ``auto`` alone is the usual setting every run
# starts in, so it rides as no word at all — it is
# read only as the reset that takes an enclosing
# setting away. A keyword beside another, a
# keyword twice, ``inherit``/``unset``/``initial``/
# ``revert``, quoted or functional values
# (``var()``, ``calc()``, ``url()``), and
# vendor-prefixed spellings are not read: an unread
# value states nothing, so the words beside it
# still show with the setting already carried.
# Kerning is no part of the ``font-variant``
# shorthand, so that shorthand neither states nor
# resets it; the ``font`` shorthand is not read at
# all in this reader, so its resetting of kerning
# is not modelled either (documented limit).
_FONT_KERNING_VALUES = {"auto", "normal", "none"}
_KERNING_PREFIX = "kerning:"
# The only text-justify setting a run may carry:
# ``inter-word``/``inter-character``/``none`` — how
# a justified line's extra space is spread, between
# words, between characters, or not at all — inline
# or by class, on a container, a paragraph, or an
# inline span, a nested passage stating its own the
# same way, as ``text-justify`` inherits. Only the
# one allowlisted keyword survives, so nothing of
# the book's CSS text itself reaches the page.
# ``auto`` is the initial setting every run starts
# in, so it rides as no word at all — it is read
# only as the reset that takes an enclosing setting
# away, and ``initial`` states that same reset.
# ``inherit``/``unset`` state nothing (the enclosing
# setting is kept, as the property inherits), and a
# keyword beside another, a keyword twice,
# ``revert``, quoted or functional values (``var()``,
# ``calc()``, ``url()``), and vendor-prefixed
# spellings are not read: an unread value states
# nothing, so the words beside it still show with
# the setting already carried. The setting only
# spreads space a justified line already has, so on
# a run the reader does not justify it changes
# nothing shown (documented limit).
_TEXT_JUSTIFY_VALUES = {"auto", "inter-word",
                        "inter-character", "none",
                        "initial"}
_TEXT_JUSTIFY_PREFIX = "text-justify:"
# The only line-break setting a run may carry:
# ``loose``/``normal``/``strict``/``anywhere`` — how
# strictly a CJK line may break, loosely, by the
# usual rules, strictly, or around any character —
# inline or by class, on a container, a paragraph,
# or an inline span, a nested passage stating its
# own the same way, as ``line-break`` inherits.
# Only the one allowlisted keyword survives, so
# nothing of the book's CSS text itself reaches the
# page. ``auto`` is the initial setting every run
# starts in, so it rides as no word at all — it is
# read only as the reset that takes an enclosing
# setting away, and ``initial`` states that same
# reset. ``inherit``/``unset`` state nothing (the
# enclosing setting is kept, as the property
# inherits), and a keyword beside another, a
# keyword twice, ``revert``, quoted or functional
# values (``var()``, ``calc()``, ``url()``), and
# vendor-prefixed spellings are not read: an unread
# value states nothing, so the words beside it
# still show with the setting already carried. The
# setting only governs where a line may break, so
# on a run the browser does not break by CJK rules
# it may change nothing shown (documented limit).
_LINE_BREAK_VALUES = {"auto", "loose", "normal",
                      "strict", "anywhere",
                      "initial"}
_LINE_BREAK_PREFIX = "line-break:"
# The only hanging-punctuation setting a run may
# carry: a combination of ``first`` (an opening
# bracket or quote at a line's start hangs outside
# the margin), at most one of ``allow-end`` (a stop
# or comma at a line's end hangs when it fits) and
# ``force-end`` (it hangs always), and ``last`` (a
# closing bracket or quote at a line's end hangs) —
# inline or by class, on a container, a paragraph,
# or an inline span, a nested passage stating its
# own the same way, as ``hanging-punctuation``
# inherits. Only those allowlisted keywords survive,
# kept in the grammar's canonical order (``first``,
# ``allow-end``/``force-end``, ``last``) however
# the book ordered them, so nothing of the book's
# CSS text itself reaches the page. ``none`` is the
# initial setting every run starts in, so it rides
# as no word at all — it is read only as the reset
# that takes an enclosing setting away, and
# ``initial`` states that same reset.
# ``inherit``/``unset`` state nothing (the
# enclosing setting is kept, as the property
# inherits), and ``none`` beside another keyword, a
# keyword twice, ``allow-end`` beside
# ``force-end``, ``revert``, quoted or functional
# values (``var()``, ``calc()``, ``url()``), and
# vendor-prefixed spellings are not read: an unread
# value states nothing, so the words beside it
# still show with the setting already carried. The
# setting only moves punctuation at a line's edge,
# so in a browser without support for it the words
# keep the usual margins (documented limit).
_HANGING_PUNCTUATION_TOKENS = ("first", "allow-end",
                               "force-end", "last")
_HANGING_PUNCTUATION_PREFIX = "hanging-punctuation:"
# The only font-synthesis setting a run may carry:
# ``none`` (no faked face at all) or a combination
# of ``weight``/``style``/``small-caps`` naming
# which missing faces the browser may fake — bold,
# italic/oblique, small caps — inline or by class,
# on a container, a paragraph, or an inline span, a
# nested passage stating its own the same way, as
# ``font-synthesis`` inherits. Only those
# allowlisted keywords survive, kept in canonical
# order however the book ordered them, so nothing
# of the book's CSS text itself reaches the page.
# ``weight style`` is the initial setting every run
# starts in, so it rides as no word at all — it is
# read only as the reset that takes an enclosing
# setting away, and ``initial`` states that same
# reset. ``inherit``/``unset`` state nothing (the
# enclosing setting is kept, as the property
# inherits), and ``none`` beside another keyword, a
# keyword twice, ``revert``, quoted or functional
# values (``var()``, ``calc()``, ``url()``), and
# vendor-prefixed spellings are not read: an unread
# value states nothing, so the words beside it
# still show with the setting already carried. The
# setting only governs faces the reader's font
# lacks, so where the real face exists it changes
# nothing shown (documented limit).
_FONT_SYNTHESIS_TOKENS = ("weight", "style",
                          "small-caps")
_FONT_SYNTHESIS_PREFIX = "font-synthesis:"
# The only text-wrap setting a run may carry:
# ``nowrap`` (the heading or label kept on one
# line), ``balance`` (a heading's lines evened
# out), ``pretty`` (kinder breaks in a paragraph,
# no lone short last line), ``stable`` (the
# breaks kept put as content changes), or
# ``nowrap-balance``/``nowrap-pretty``/
# ``nowrap-stable`` (a no-wrap mode carrying a
# stated style under it, so a nested passage
# stating the mode back to ``wrap`` alone finds
# the style still there) — inline or by class,
# on a container, a paragraph, or an inline
# span, a nested passage stating its own the
# same way, as both longhands inherit. The
# ``text-wrap`` shorthand states the mode and
# the style together, resetting the component
# it omits (``nowrap`` is mode ``nowrap`` with
# style ``auto``; ``balance``/``pretty``/
# ``stable`` are mode ``wrap`` with that style;
# ``wrap`` is ``wrap`` with ``auto``), and the
# ``text-wrap-mode`` (``wrap``/``nowrap``) and
# ``text-wrap-style`` (``auto``/``balance``/
# ``pretty``/``stable``) longhands state one
# component at a time, so declaration order
# decides between a shorthand and a longhand
# beside it, inline and in a stylesheet block
# alike (see ``_text_wrap_declarations``), and
# each longhand cascades on its own across the
# inline style and the sheets. Only the one
# allowlisted setting survives, so nothing of
# the book's CSS text itself reaches the page.
# ``wrap`` with ``auto`` is the initial pair
# every run starts in, so it rides as no word
# at all — it is read only as the reset that
# takes an enclosing setting away, and
# ``initial`` states that same reset, for the
# shorthand both components at once and for a
# longhand its own component (mode ``wrap``,
# style ``auto``). ``inherit``/``unset`` state
# nothing (the enclosing component is kept, as
# both longhands inherit), and a keyword beside
# another (a combined mode-and-style shorthand
# statement such as ``wrap balance``), a keyword
# twice, ``revert``, quoted or functional values
# (``var()``, ``calc()``, ``url()``), and
# vendor-prefixed spellings are not read: an
# unread value states nothing, so the words
# beside it still show with the setting already
# carried. The ``white-space`` shorthand's
# resetting of the wrap mode is not modelled.
# The setting only chooses where lines break, so
# ``balance``/``pretty``/``stable`` change
# nothing shown in a browser without support for
# them (documented limit).
_TEXT_WRAP_VALUES = {"wrap", "nowrap", "balance",
                     "pretty", "stable", "initial"}
_TEXT_WRAP_MODE_VALUES = {"wrap", "nowrap", "initial"}
_TEXT_WRAP_STYLE_VALUES = {"auto", "balance",
                           "pretty", "stable",
                           "initial"}
_TEXT_WRAP_SETTINGS = {"wrap", "nowrap", "balance",
                       "pretty", "stable",
                       "nowrap-balance",
                       "nowrap-pretty",
                       "nowrap-stable", "initial"}
_TEXT_WRAP_PREFIX = "text-wrap:"
# The only font-optical-sizing setting a run may
# carry: ``auto`` (the browser may adjust the
# glyph shapes for the size they are set at) or
# ``none`` (it may not — display type the
# adjustment would distort) — inline or by class,
# on a container, a paragraph, or an inline span,
# a nested passage stating its own the same way,
# as ``font-optical-sizing`` inherits. Only the
# one allowlisted keyword survives, so nothing of
# the book's CSS text itself reaches the page.
# ``auto`` is the initial setting, and a stated
# ``initial`` states that same ``auto`` again;
# both ride as stated, so a passage stated back
# to ``auto`` inside one stated ``none`` keeps
# its own showing. ``inherit``/``unset`` state
# nothing (the enclosing setting is kept, as the
# property inherits), and a keyword beside
# another, a keyword twice, ``revert``, quoted or
# functional values (``var()``, ``calc()``,
# ``url()``), and vendor-prefixed spellings are
# not read: an unread value states nothing, so
# the words beside it still show with the
# setting already carried. The ``font`` shorthand
# is not read, so its resetting of optical sizing
# is not modelled, and a stated variation axis
# is not read either. The setting only governs
# glyph shapes a font can adjust for size, so
# where the reader's font has no such adjustment
# it changes nothing shown (documented limit).
_FONT_OPTICAL_SIZING_VALUES = {"auto", "none",
                               "initial"}
_FONT_OPTICAL_SIZING_PREFIX = "font-optical-sizing:"
# The only font-variant-emoji setting a run may
# carry: ``normal`` (each character shown as its
# own data and the surrounding font leave it),
# ``text`` (the text presentation of a character
# that has both forms — the heart or copyright
# sign set as text), ``emoji`` (the emoji
# presentation), or ``unicode`` (the presentation
# the character's own Unicode data prefers) —
# inline or by class, on a container, a
# paragraph, or an inline span, a nested passage
# stating its own the same way, as
# ``font-variant-emoji`` inherits. Only the one
# allowlisted keyword survives, so nothing of
# the book's CSS text itself reaches the page.
# ``normal`` is the initial setting, and a stated
# ``initial`` states that same ``normal`` again;
# both ride as stated, so a passage stated back
# to ``normal`` inside one stated ``text`` keeps
# its own showing. ``inherit``/``unset`` state
# nothing (the enclosing setting is kept, as the
# property inherits), and a keyword beside
# another, a keyword twice, ``revert``, quoted or
# functional values (``var()``, ``calc()``,
# ``url()``), and vendor-prefixed spellings are
# not read: an unread value states nothing, so
# the words beside it still show with the
# setting already carried. The ``font-variant``
# shorthand's own emoji keywords and its
# resetting of this setting are not modelled,
# and neither is the ``font`` shorthand's
# resetting of it. The setting only governs
# characters with both a text and an emoji
# presentation, so elsewhere — and in a browser
# without support for the property — it changes
# nothing shown (documented limit).
_FONT_VARIANT_EMOJI_VALUES = {"normal", "text",
                              "emoji", "unicode",
                              "initial"}
_FONT_VARIANT_EMOJI_PREFIX = "font-variant-emoji:"
# The only text-rendering setting a run may
# carry: ``auto`` (the browser's own choice, the
# explicit reset), ``optimizeSpeed`` (set for
# speed), ``optimizeLegibility`` (set for
# legibility — kerning and ligatures where the
# browser offers them), or
# ``geometricPrecision`` (set for geometric
# precision) — inline or by class, on a
# container, a paragraph, or an inline span, a
# nested passage stating its own the same way,
# as ``text-rendering`` inherits. The cascade
# lowercases a stated value before checking it,
# so the values below are the lowercased forms
# it matches; only the one allowlisted keyword
# survives, carried and shown in its canonical
# camelCase form however the book cased it, so
# nothing of the book's CSS text itself reaches
# the page. ``auto`` rides as stated, so a
# passage stated back to ``auto`` inside one
# stated ``optimizeLegibility`` keeps its own
# showing. ``inherit``/``initial``/``unset``
# state nothing (the enclosing setting is kept,
# as the property inherits), and a keyword
# beside another, a keyword twice, ``revert``,
# quoted or functional values (``var()``,
# ``calc()``, ``url()``), and vendor-prefixed
# spellings are not read: an unread value states
# nothing, so the words beside it still show
# with the setting already carried. The setting
# only hints how the browser sets the words, so
# where it has no such trade-off to make — and
# in a browser without support for the
# property — it changes nothing shown
# (documented limit).
_TEXT_RENDERING_VALUES = {"auto", "optimizespeed",
                          "optimizelegibility",
                          "geometricprecision"}
_TEXT_RENDERING_CANONICAL = {
    "auto": "auto",
    "optimizespeed": "optimizeSpeed",
    "optimizelegibility": "optimizeLegibility",
    "geometricprecision": "geometricPrecision"}
_TEXT_RENDERING_PREFIX = "text-rendering:"
# The only ruby position a run may carry:
# ``under`` (the annotation below its base),
# ``inter-character`` (between the base's
# characters), or ``over``/``under`` with a
# ``left``/``right`` side, in canonical order
# however the book ordered or cased them —
# inline or by class, on a container, a
# paragraph, the ruby element itself, or an
# inline span, a nested passage stating its own
# the same way, as ``ruby-position`` inherits.
# Only the allowlisted keyword or keyword pair
# survives, so nothing of the book's CSS text
# itself reaches the page. ``over`` alone is
# the initial position, so it rides as no entry
# at all — it is read only as the reset that
# takes an enclosing position away, a stated
# ``initial`` stating that same ``over`` again.
# ``inherit``/``unset`` state nothing (the
# enclosing position is kept, as the property
# inherits), and a keyword beside an unallowed
# one, a keyword twice, a lone
# ``left``/``right``, ``inter-character``
# beside a side, ``revert``, quoted or
# functional values (``var()``, ``calc()``,
# ``url()``), and vendor-prefixed spellings are
# not read: an unread value states nothing, so
# the words beside it still show with the
# position already carried. The position only
# places a ruby annotation the book itself
# states — no annotation is invented — so
# elsewhere, and in a browser without ruby
# layout support for it, it changes nothing
# shown (documented limit).
_RUBY_POSITION_VALUES = {
    "over", "under", "inter-character",
    "over left", "over right",
    "under left", "under right"}
_RUBY_POSITION_PREFIX = "ruby-position:"
# The only ruby alignment a run may carry:
# ``start`` (the annotation flush with the
# base's start), ``center`` (centred on it), or
# ``space-between`` (spread to its edges),
# however the book cased it — inline or by
# class, on a container, a paragraph, the ruby
# element itself, or an inline span, a nested
# passage stating its own the same way, as
# ``ruby-align`` inherits. Only the allowlisted
# keyword survives, so nothing of the book's
# CSS text itself reaches the page.
# ``space-around`` is the initial alignment,
# so it rides as no entry at all — it is read
# only as the reset that takes an enclosing
# alignment away, a stated ``initial`` stating
# that same ``space-around`` again. There is
# no ``normal`` alignment. ``inherit``/
# ``unset`` state nothing (the enclosing
# alignment is kept, as the property
# inherits), and a keyword beside another, a
# keyword twice, ``revert``, quoted or
# functional values (``var()``, ``calc()``,
# ``url()``), and vendor-prefixed spellings are
# not read: an unread value states nothing, so
# the words beside it still show with the
# alignment already carried. The alignment
# only spreads a ruby annotation the book
# itself states — no annotation is invented —
# so elsewhere, and in a browser without ruby
# layout support for it, it changes nothing
# shown (documented limit).
_RUBY_ALIGN_VALUES = {
    "start", "center", "space-between",
    "space-around"}
_RUBY_ALIGN_PREFIX = "ruby-align:"
# The only tab size a run may carry: how wide
# the book sets a tab character — in a
# ``pre``/code block, say — inline or by class,
# on a container, a paragraph, or an inline
# span, a nested passage stating its own the
# same way, as ``tab-size`` inherits. Only a
# bounded safe subset is read, reduced to one
# canonical size: a plain non-negative number
# (integer or decimal) up to 64, or a length in
# px up to 512, em/rem up to 32, or ch up to
# 64 — stated-value bounds, so a wider stated
# size states nothing rather than pushing tab
# stops across the column. The canonical form
# strips a leading ``+``/zeros and trailing
# fraction zeros and lowercases the unit, so
# nothing of the book's CSS text itself reaches
# the page. ``8`` is the initial size, so it
# rides as no entry at all — it is read only as
# the reset that takes an enclosing size away,
# a stated ``normal`` or ``initial`` stating
# that same ``8`` again. ``inherit``/``unset``
# state nothing (the enclosing size is kept, as
# the property inherits), and a negative size,
# a size beside another, a size twice,
# ``revert``, quoted or functional values
# (``var()``, ``calc()``, ``url()``), other
# units, and vendor-prefixed spellings are not
# read: an unread value states nothing, so the
# words beside it still show with the size
# already carried. The size only widens or
# narrows tab characters the book itself
# states — no tab is invented — so where a
# passage has none it changes nothing shown
# (documented limit).
_TAB_SIZE_PREFIX = "tab-size:"
_TAB_SIZE_VALUE = re.compile(
    r"^(\+?(?:\d+(?:\.\d+)?|\.\d+))"
    r"(px|em|rem|ch)?$")
_TAB_SIZE_BOUNDS = {
    None: 64.0, "px": 512.0, "em": 32.0,
    "rem": 32.0, "ch": 64.0}
# The only caption side a run may carry: which
# side of its table the book places the table
# caption on, inline or by class, on the table,
# the caption, a container, or an inline span, a
# nested passage stating its own the same way,
# as ``caption-side`` inherits. Only ``top`` and
# ``bottom`` are read — the sides the current
# CSS table model states; the older
# ``left``/``right`` sides are not read, as this
# reader's caption is a paragraph of its own,
# never a box beside the grid. ``top`` is the
# initial side, so it rides as no entry at all
# — it is read only as the reset that takes an
# enclosing side away, a stated ``initial``
# stating that same ``top`` again.
# ``inherit``/``unset`` state nothing (the
# enclosing side is kept, as the property
# inherits), and a keyword beside another, a
# keyword twice, ``revert``, quoted or
# functional values (``var()``, ``calc()``,
# ``url()``), and vendor-prefixed spellings are
# not read: an unread value states nothing, so
# the words beside it still show with the side
# already carried. The side only places a table
# caption the book itself states — no caption
# is invented — and this reader rebuilds a
# caption as a paragraph outside the table
# grid, so the carried side does not move it
# in the current layout (documented limit).
_CAPTION_SIDE_VALUES = {"top", "bottom"}
_CAPTION_SIDE_PREFIX = "caption-side:"
# The only empty-cells value a run may carry:
# whether the borders and backgrounds of the
# book's empty table cells are shown, inline
# or by class, on the table, a cell, a
# container, or an inline span, a nested
# passage stating its own the same way, as
# ``empty-cells`` inherits. Only ``show`` and
# ``hide`` are read — the values the CSS table
# model states. ``show`` is the initial value,
# so it rides as no entry at all — it is read
# only as the reset that takes an enclosing
# value away, a stated ``initial`` stating
# that same ``show`` again. ``inherit``/
# ``unset`` state nothing (the enclosing value
# is kept, as the property inherits), and a
# keyword beside another, a keyword twice,
# ``revert``, quoted or functional values
# (``var()``, ``calc()``, ``url()``), and
# vendor-prefixed spellings are not read: an
# unread value states nothing, so the words
# beside it still show with the value already
# carried. The value only governs empty table
# cells the book itself states — no cell is
# invented — and an empty cell carries no run
# of words for it to ride on, so the carried
# value does not hide any cell's borders or
# background in the current layout (documented
# limit).
_EMPTY_CELLS_VALUES = {"show", "hide"}
_EMPTY_CELLS_PREFIX = "empty-cells:"
# The only border-collapse value a run may
# carry: whether adjoining table cell borders
# are merged into one, inline or by class, on
# the table, a cell, a container, or an inline
# span, a nested passage stating its own the
# same way, as ``border-collapse`` inherits.
# Only ``separate`` and ``collapse`` are read
# — the values the CSS table model states.
# ``separate`` is the initial value, so it
# rides as no entry at all — it is read only
# as the reset that takes an enclosing value
# away, a stated ``initial`` stating that
# same ``separate`` again. ``inherit``/
# ``unset`` state nothing (the enclosing
# value is kept, as the property inherits),
# and a keyword beside another, a keyword
# twice, ``revert``, quoted or functional
# values (``var()``, ``calc()``, ``url()``),
# and vendor-prefixed spellings are not read:
# an unread value states nothing, so the
# words beside it still show with the value
# already carried. The value only governs
# table cell borders the book itself states
# — no border is invented — and this reader's
# own table layout collapses borders by
# default, the carried value riding on the
# run's span, so a stated ``separate`` does
# not separate the table's borders in the
# current layout (documented limit).
_BORDER_COLLAPSE_VALUES = {"separate", "collapse"}
_BORDER_COLLAPSE_PREFIX = "border-collapse:"
# The only table-layout value a run may
# carry: how the book's table column widths
# are sized, inline or by class, on the
# table, a cell, a container, or an inline
# span, a nested passage stating its own the
# same way. Only ``auto`` and ``fixed`` are
# read — the values the CSS table model
# states. ``auto`` is the initial value, so
# it rides as no entry at all — it is read
# only as the reset that takes a carried
# value away, a stated ``initial`` stating
# that same ``auto`` again.
# ``table-layout`` does not inherit, so — as
# with ``float`` — the value rides the runs
# inside the element stating it until that
# element closes; ``inherit``/``unset``
# state nothing (the value already carried
# is kept), and a keyword beside another, a
# keyword twice, ``revert``, quoted or
# functional values (``var()``, ``calc()``,
# ``url()``), and vendor-prefixed spellings
# are not read: an unread value states
# nothing, so the words beside it still show
# with the value already carried. This
# reader rebuilds tables in its own grid and
# the carried value rides on the run's span,
# so a stated ``fixed`` only governs column
# sizing where the browser applies it to the
# rebuilt table, and does not by itself size
# that table's columns in the current layout
# (documented limit).
_TABLE_LAYOUT_VALUES = {"auto", "fixed"}
_TABLE_LAYOUT_PREFIX = "table-layout:"
# The only border spacing a run may carry:
# how far apart adjoining table cell
# borders sit when they are kept separate,
# inline or by class, on the table, a cell,
# a container, or an inline span, a nested
# passage stating its own the same way, as
# ``border-spacing`` inherits. Only a
# bounded safe subset is read, reduced to
# one canonical length (horizontal and
# vertical alike) or two (horizontal then
# vertical), the stated arity kept even
# when both lengths are equal: a length in
# px up to 512, em/rem up to 32, or ch up
# to 64, or a unitless ``0`` — stated-value
# bounds, so a wider stated spacing states
# nothing rather than pushing cells across
# the column. The canonical form strips a
# leading ``+``/zeros and trailing fraction
# zeros, lowercases the unit, and states a
# zero length as plain ``0`` whatever unit
# it carried, so nothing of the book's CSS
# text itself reaches the page. ``0`` is
# the initial value, so it rides as no
# entry at all — it is read only as the
# reset that takes an enclosing value away,
# a stated ``initial`` stating that same
# ``0`` again. ``inherit``/``unset`` state
# nothing (the enclosing value is kept, as
# the property inherits), and a negative or
# over-bound length, a unitless nonzero
# length, a percentage, more than two
# lengths, ``revert``, quoted or functional
# values (``var()``, ``calc()``,
# ``url()``), other units, and
# vendor-prefixed spellings are not read:
# an unread value states nothing, so the
# words beside it still show with the value
# already carried. The value only spaces
# table cell borders the book itself states
# — no spacing is invented — and this
# reader rebuilds tables with
# ``border-collapse: collapse`` by default,
# where spacing has no effect, the carried
# value riding on the run's span, so it
# does not space the rebuilt table's cells
# in the current layout (documented limit).
_BORDER_SPACING_PREFIX = "border-spacing:"
_BORDER_SPACING_VALUE = re.compile(
    r"^(\+?(?:\d+(?:\.\d+)?|\.\d+))"
    r"(px|em|rem|ch)?$")
_BORDER_SPACING_BOUNDS = {
    None: 0.0, "px": 512.0, "em": 32.0,
    "rem": 32.0, "ch": 64.0}
# The only list-style-position value a run
# may carry: where a list item's marker sits,
# inline or by class, on the list, an item, a
# container, or an inline span, a nested
# passage stating its own the same way, as
# ``list-style-position`` inherits. Only
# ``inside`` and ``outside`` are read — the
# values the CSS list model states.
# ``outside`` is the initial value, so it
# rides as no entry at all — it is read only
# as the reset that takes an enclosing value
# away, a stated ``initial`` stating that
# same ``outside`` again. ``inherit``/
# ``unset`` state nothing (the enclosing
# value is kept, as the property inherits),
# and a keyword beside another, a keyword
# twice, ``revert``, quoted or functional
# values (``var()``, ``calc()``, ``url()``),
# and vendor-prefixed spellings are not read:
# an unread value states nothing, so the
# words beside it still show with the value
# already carried. The ``list-style``
# shorthand states this value together with
# the marker style it resets (see
# ``_list_style_declarations``). The value
# only positions
# a marker the book itself states — no
# marker is invented — and this reader
# rebuilds lists in its own markup, the
# carried value riding on the run's span, so
# it may not move the rebuilt marker in the
# current layout (documented limit).
_LIST_STYLE_POSITION_VALUES = {"outside", "inside"}
_LIST_STYLE_POSITION_PREFIX = "list-style-position:"
# The only text-overflow value a run may
# carry: how text cut off where it
# overflows its box is marked, inline or
# by class, on a container, a cell, or an
# inline span, a nested passage stating
# its own the same way. Only ``clip`` and
# ``ellipsis`` are read — the single
# keywords the CSS overflow model states;
# the two-value form and a quoted string
# value (the book's own truncation string,
# never emitted) are not read. ``clip``
# is the initial value, so it rides as no
# entry at all — it is read only as the
# reset that takes a carried value away,
# a stated ``initial`` stating that same
# ``clip`` again. ``text-overflow`` does
# not inherit, so — as with ``float`` —
# the value rides the runs inside the
# element stating it until that element
# closes; ``inherit``/``unset`` state
# nothing (the value already carried is
# kept), and a keyword beside another, a
# keyword twice, ``revert``, quoted or
# functional values (``var()``,
# ``calc()``, ``url()``), and
# vendor-prefixed spellings are not read:
# an unread value states nothing, so the
# words beside it still show with the
# value already carried. The value only
# has visual effect when content
# overflows a non-wrapping box, which
# this reader's rebuilt wrapping layout
# generally does not produce, so the
# carried value may not visibly truncate
# anything; no truncation is invented
# (documented limit).
_TEXT_OVERFLOW_VALUES = {"clip", "ellipsis"}
_TEXT_OVERFLOW_PREFIX = "text-overflow:"
# The only font-size-adjust value a run may
# carry: the x-height ratio the book asks a
# fallback font to be scaled to, inline or
# by class, on a container, a cell, or an
# inline span, a nested passage stating its
# own the same way, as ``font-size-adjust``
# inherits. Only a bounded safe subset is
# read, reduced to one canonical value: a
# plain non-negative number from 0 to 2 —
# stated-value bounds, so a wider stated
# ratio states nothing rather than scaling
# a fallback font past recognition — or
# ``from-font``, the first-choice font's
# own ratio. The canonical form strips a
# leading ``+``/zeros and trailing
# fraction zeros, so nothing of the book's
# CSS text itself reaches the page.
# ``none`` is the initial value, so it
# rides as no entry at all — it is read
# only as the reset that takes an
# enclosing value away, a stated
# ``initial`` stating that same ``none``
# again. ``inherit``/``unset`` state
# nothing (the enclosing value is kept, as
# the property inherits), and a negative
# or over-bound number, a percentage, a
# unit, an exponent form, a metric-named
# form (``ex-height`` and its kin before
# the number or ``from-font``), a value
# beside another, a value twice,
# ``revert``, quoted or functional values
# (``var()``, ``calc()``, ``url()``), and
# vendor-prefixed spellings are not read:
# an unread value states nothing, so the
# words beside it still show with the
# value already carried. The ``font``
# shorthand is not read, so its resetting
# of this value is not modelled. The value
# only scales a fallback font the browser
# substitutes — no font is invented or
# kept — so where the browser lacks
# support for it (``from-font`` is the
# newer value) or the stated ratio already
# matches the font in use, it changes
# nothing shown (documented limit).
_FONT_SIZE_ADJUST_PREFIX = "font-size-adjust:"
_FONT_SIZE_ADJUST_VALUE = re.compile(
    r"^(\+?(?:\d+(?:\.\d+)?|\.\d+))$")
_FONT_SIZE_ADJUST_MAX = 2.0
# The only text-spacing-trim value a run may
# carry: how much of the built-in spacing
# around CJK fullwidth punctuation the book
# asks the browser to trim, inline or by
# class, on a container, a cell, or an
# inline span, a nested passage stating its
# own the same way, as ``text-spacing-trim``
# inherits. Only the one allowlisted keyword
# survives — ``normal`` (the browser's own
# trimming), ``space-all``, ``space-first``,
# ``trim-start``, ``trim-both``, or
# ``trim-all`` — lowercase however the book
# cased it, so nothing of the book's CSS
# text itself reaches the page. ``normal``
# is the initial value and rides as stated,
# a stated ``initial`` stating that same
# ``normal`` again, so a passage stated
# back to ``normal`` inside one stated
# ``trim-all`` keeps its own showing.
# ``inherit``/``unset`` state nothing (the
# enclosing value is kept, as the property
# inherits), and a keyword beside another,
# a keyword twice, ``revert``, quoted or
# functional values (``var()``, ``calc()``,
# ``url()``), and vendor-prefixed spellings
# are not read: an unread value states
# nothing, so the words beside it still
# show with the value already carried. No
# shorthand is read as resetting it. The
# value only governs the spacing around
# CJK fullwidth punctuation, so elsewhere
# — and in a browser without support for
# the property — it changes nothing shown
# (documented limit).
_TEXT_SPACING_TRIM_VALUES = {
    "normal", "space-all", "space-first",
    "trim-start", "trim-both", "trim-all"}
_TEXT_SPACING_TRIM_PREFIX = "text-spacing-trim:"
# The only text-autospace value a run may
# carry: whether the browser puts a small
# automatic space between CJK ideographs
# and neighbouring Latin letters, digits,
# or punctuation, inline or by class, on
# a container, a cell, or an inline span,
# a nested passage stating its own the
# same way, as ``text-autospace``
# inherits. Only ``no-autospace`` alone,
# or the allowlisted tokens
# ``ideograph-alpha``,
# ``ideograph-numeric``, and
# ``punctuation`` — each at most once, in
# that canonical order however the book
# ordered them, lowercase however the
# book cased them — survives, so nothing
# of the book's CSS text itself reaches
# the page. ``normal`` is the initial
# value and rides unstated, a stated
# ``initial`` stating that same
# ``normal`` again, so a passage stated
# back to ``normal`` inside one stated
# ``no-autospace`` keeps its own showing
# by stating nothing. ``inherit``/
# ``unset`` state nothing (the enclosing
# value is kept, as the property
# inherits), and a token twice,
# ``normal`` or ``no-autospace`` beside
# another token, ``revert``, quoted or
# functional values (``var()``,
# ``calc()``, ``url()``), and
# vendor-prefixed spellings are not
# read: an unread value states nothing,
# so the words beside it still show with
# the value already carried. No
# shorthand is read as resetting it. The
# value only governs the spacing between
# CJK ideographs and neighbouring Latin
# letters, digits, or punctuation, so
# elsewhere — and in a browser without
# support for the property — it changes
# nothing shown (documented limit).
_TEXT_AUTOSPACE_TOKENS = (
    "ideograph-alpha", "ideograph-numeric",
    "punctuation")
_TEXT_AUTOSPACE_PREFIX = "text-autospace:"
# The only unicode-bidi value a run may
# carry: how the passage takes part in
# the bidirectional ordering of
# mixed-direction text, inline or by
# class, on a container, a cell, or an
# inline span, a nested passage stating
# its own the same way. Only ``embed``,
# ``isolate``, ``bidi-override``,
# ``isolate-override``, and
# ``plaintext`` are read — the values
# the CSS writing-modes model states
# beside the initial ``normal`` —
# lowercase however the book cased
# them, so nothing of the book's CSS
# text itself reaches the page.
# ``normal`` is the initial value and
# rides unstated, a stated ``initial``
# stating that same ``normal`` again,
# so a passage stated back to
# ``normal`` inside one stated
# ``isolate`` keeps its own ordering
# by stating nothing.
# ``unicode-bidi`` does not inherit,
# so — as with ``float`` — the value
# rides the runs inside the element
# stating it until that element
# closes; ``unset`` states the
# initial ``normal`` again, as it
# does for any property that does
# not inherit, ``inherit`` states
# nothing (the carried enclosing
# value is kept), and a keyword
# beside another, a keyword twice,
# ``revert``, quoted or functional
# values (``var()``, ``calc()``,
# ``url()``), and vendor-prefixed
# spellings are not read: an unread
# value states nothing, so the words
# beside it still show with the value
# already carried. No shorthand is
# read as resetting it. The value
# only governs the bidirectional
# ordering of mixed-direction text,
# so in single-direction text — and
# where no direction is stated for
# the values that act on one — it
# changes nothing shown, and the
# ``<bdi>``/``<bdo>`` elements, whose
# isolation/override a browser would
# state for them, are still not read
# (documented limit).
_UNICODE_BIDI_VALUES = {
    "normal", "embed", "isolate",
    "bidi-override", "isolate-override",
    "plaintext"}
_UNICODE_BIDI_PREFIX = "unicode-bidi:"
# The only image-rendering value a run may
# carry: how the browser scales the book's
# images when it shows them larger or
# smaller than their own size, inline or
# by class, on the image itself, a
# container, a cell, or an inline span, a
# nested passage stating its own the same
# way, as ``image-rendering`` inherits.
# Only ``auto``, ``smooth``,
# ``high-quality``, ``crisp-edges``, and
# ``pixelated`` are read — the values the
# CSS images model states — lowercase
# however the book cased them, so nothing
# of the book's CSS text itself reaches
# the page. ``auto`` is the initial value
# and rides as stated, a stated
# ``initial`` stating that same ``auto``
# again, so an image stated back to
# ``auto`` inside a container stated
# ``pixelated`` keeps its own scaling.
# The entry rides the runs as the
# inherited value and is stamped on each
# image inside the passage, the image's
# own stated value winning. ``inherit``/
# ``unset`` state nothing (the enclosing
# value is kept, as the property
# inherits), and a keyword beside
# another, a keyword twice, ``revert``,
# quoted or functional values (``var()``,
# ``calc()``, ``url()``), and
# vendor-prefixed spellings are not
# read: an unread value states nothing,
# so the images beside it still show
# with the value already carried. No
# shorthand is read as resetting it. The
# value only governs how the browser
# scales images the reader already
# renders — no image is invented or
# upscaled by the reader — so at an
# image's own size, and in a browser
# without support for the property, it
# changes nothing shown (documented
# limit).
_IMAGE_RENDERING_VALUES = {
    "auto", "smooth", "high-quality",
    "crisp-edges", "pixelated"}
_IMAGE_RENDERING_PREFIX = "image-rendering:"
# The only object-fit value a run may
# carry: how the browser fits the book's
# images into their box, inline or by
# class, on the image itself, a
# container, a cell, or an inline span, a
# nested passage stating its own the same
# way. ``object-fit`` does not inherit,
# so — as with ``float`` — the value
# rides the runs inside the element
# stating it until that element closes.
# Only ``fill``, ``contain``, ``cover``,
# ``none``, and ``scale-down`` are read —
# the values the CSS images model states
# — lowercase however the book cased
# them, so nothing of the book's CSS text
# itself reaches the page. ``fill`` is
# the initial value and rides as stated,
# a stated ``initial`` stating that same
# ``fill`` again, so an image stated back
# to ``fill`` inside a container stated
# ``cover`` keeps its own fitting. The
# entry rides the runs as the carried
# value and is stamped on each image
# inside the passage, the image's own
# stated value winning. ``inherit``/
# ``unset`` state nothing (the enclosing
# value is kept), and a keyword beside
# another, a keyword twice, ``revert``,
# quoted or functional values (``var()``,
# ``calc()``, ``url()``), and
# vendor-prefixed spellings are not
# read: an unread value states nothing,
# so the images beside it still show
# with the value already carried. No
# shorthand is read as resetting it. The
# value only governs how the browser
# fits images the reader already renders
# into their box — no image is invented
# or cropped by the reader — so where
# the box follows the image's own size
# and shape, and in a browser without
# support for the property, it changes
# nothing shown (documented limit).
_OBJECT_FIT_VALUES = {
    "fill", "contain", "cover",
    "none", "scale-down"}
_OBJECT_FIT_PREFIX = "object-fit:"
# The only object-position value a run
# may carry: where inside its box the
# browser places the book's images,
# inline or by class, on the image
# itself, a container, a cell, or an
# inline span, a nested passage
# stating its own the same way.
# ``object-position`` does not
# inherit, so — as with ``float`` —
# the value rides the runs inside the
# element stating it until that
# element closes. Only the canonical
# form is kept (see
# ``normalize_object_position``): one
# or two tokens, each
# ``left``/``center``/``right``/
# ``top``/``bottom`` or a percentage
# from ``0%`` to ``100%``, lowercase
# however the book cased them, a
# keyword pair written horizontal
# first however the book ordered it,
# a single token carried as stated,
# and a percentage pair keeping its
# stated order, so nothing of the
# book's CSS text itself reaches the
# page. ``50% 50%`` is the initial
# value and rides as stated, a stated
# ``initial`` stating that same
# ``50% 50%`` again, so an image
# stated back to it inside a
# container stated ``left top`` keeps
# its own placing. The entry rides
# the runs as the carried value and
# is stamped on each image inside the
# passage, the image's own stated
# value winning. ``inherit``/
# ``unset`` state nothing (the
# enclosing value is kept), and
# lengths, the three- and four-token
# offset forms, a keyword twice or
# beside its opposite on the same
# axis, ``revert``, quoted or
# functional values (``var()``,
# ``calc()``, ``url()``), and
# vendor-prefixed spellings are not
# read: an unread value states
# nothing, so the images beside it
# still show with the value already
# carried. No shorthand is read as
# resetting it. The value only
# governs where the browser places
# images the reader already renders
# inside their box — it matters when
# ``object-fit`` crops or
# letterboxes, and no image is
# invented or cropped by the reader
# — so at an image's natural size,
# where the box follows the image's
# own size and shape, and in a
# browser without support for the
# property, it may change nothing
# shown (documented limit).
_OBJECT_POSITION_HORIZONTAL = {"left", "right"}
_OBJECT_POSITION_VERTICAL = {"top", "bottom"}
_OBJECT_POSITION_KEYWORDS = (
    _OBJECT_POSITION_HORIZONTAL
    | _OBJECT_POSITION_VERTICAL | {"center"})
_OBJECT_POSITION_PERCENT = re.compile(
    r"^(?:(\d{1,3})(?:\.(\d{1,4}))?"
    r"|\.(\d{1,4}))%$")
_OBJECT_POSITION_PREFIX = "object-position:"
# The only aspect-ratio value a run
# may carry: the shape the browser
# gives the box of the book's images
# and containers, inline or by
# class, on the image itself, a
# container, a cell, or an inline
# span, a nested passage stating its
# own the same way. ``aspect-ratio``
# does not inherit, so — as with
# ``float`` — the value rides the
# runs inside the element stating it
# until that element closes. Only
# the canonical form is kept (see
# ``normalize_aspect_ratio``):
# ``auto``, a bounded ratio such as
# ``4 / 3``, or ``auto`` beside that
# ratio, written ``auto`` first
# however the book ordered it, so
# nothing of the book's CSS text
# itself reaches the page. ``auto``
# is the initial value and rides as
# stated, a stated ``initial``
# stating that same ``auto`` again,
# so an image stated back to it
# inside a container stated
# ``4 / 3`` keeps its own shape. The
# entry rides the runs as the
# carried value and is stamped on
# each image inside the passage, the
# image's own stated value winning.
# ``inherit``/``unset`` state
# nothing (the enclosing value is
# kept), and a ratio stated twice,
# ``auto`` twice or beside anything
# but one ratio, a zero, negative,
# or out-of-bounds side or quotient,
# ``revert``, quoted or functional
# values (``var()``, ``calc()``,
# ``url()``), and vendor-prefixed
# spellings are not read: an unread
# value states nothing, so the
# images beside it still show with
# the value already carried. No
# shorthand is read as resetting it.
# The value only governs the shape
# of the box of images and passages
# the reader already renders — no
# image is invented or resized by
# the reader, and the container box
# itself is not recreated — so
# where the box follows the image's
# own size and shape, and in a
# browser without support for the
# property, it may change nothing
# shown (documented limit).
_ASPECT_RATIO_NUMBER = re.compile(
    r"^(?:(\d{1,5})(?:\.(\d{1,4}))?"
    r"|\.(\d{1,4}))$")
_ASPECT_RATIO_PREFIX = "aspect-ratio:"
# The only image-orientation value a
# run may carry: whether the browser
# applies the EXIF orientation
# metadata of the book's images when
# it shows them, inline or by class,
# on the image itself, a container,
# a cell, or an inline span, a
# nested passage stating its own the
# same way. ``image-orientation``
# does not inherit, so — as with
# ``float`` — the value rides the
# runs inside the element stating it
# until that element closes. Only
# ``none`` and ``from-image`` are
# read — the values the CSS images
# model states; the deprecated angle
# and flip forms are not — lowercase
# however the book cased them, so
# nothing of the book's CSS text
# itself reaches the page.
# ``from-image`` is the initial
# value and rides as stated, a
# stated ``initial`` stating that
# same ``from-image`` again, so an
# image stated back to it inside a
# container stated ``none`` keeps
# its own orientation handling. The
# entry rides the runs as the
# carried value and is stamped on
# each image inside the passage, the
# image's own stated value winning.
# ``inherit``/``unset`` state
# nothing (the enclosing value is
# kept), and the deprecated angle
# and flip forms, a keyword beside
# another, a keyword twice,
# ``revert``, quoted or functional
# values (``var()``, ``calc()``,
# ``url()``), and vendor-prefixed
# spellings are not read: an unread
# value states nothing, so the
# images beside it still show with
# the value already carried. No
# shorthand is read as resetting it.
# The value only governs whether
# the browser applies EXIF
# orientation to images the reader
# already renders — no image is
# invented or rotated by the reader
# — so an image without EXIF
# orientation metadata, and a
# browser without support for the
# property, is unaffected
# (documented limit).
_IMAGE_ORIENTATION_VALUES = {
    "none", "from-image"}
_IMAGE_ORIENTATION_PREFIX = "image-orientation:"
# The only box-sizing value a run may
# carry: whether a stated width or
# height covers the content alone or
# the padding and border too, inline
# or by class — the universal-
# selector reset many books state
# for every box — on the image
# itself, a container, a cell, or an
# inline span, a nested passage
# stating its own the same way.
# ``box-sizing`` does not inherit,
# so — as with ``float`` — the value
# rides the runs inside the element
# stating it until that element
# closes. Only ``content-box`` and
# ``border-box`` are read, lowercase
# however the book cased them, so
# nothing of the book's CSS text
# itself reaches the page.
# ``content-box`` is the initial
# value and rides as stated, a
# stated ``initial`` stating that
# same ``content-box`` again, so an
# image stated back to it inside a
# container stated ``border-box``
# keeps its own sizing. The entry
# rides the runs as the carried
# value and is stamped on each
# image inside the passage, the
# image's own stated value winning.
# ``inherit``/``unset`` state
# nothing (the enclosing value is
# kept), and a keyword beside
# another, a keyword twice,
# ``revert``, quoted or functional
# values (``var()``, ``calc()``,
# ``url()``), and vendor-prefixed
# spellings are not read: an unread
# value states nothing, so the
# images beside it still show with
# the value already carried. No
# shorthand is read as resetting
# it. The value only governs how a
# stated width or height is counted
# for boxes the reader already
# renders with width, border, or
# padding — no box, width, border,
# or padding is invented by the
# reader, and the container box
# itself is not recreated — so
# where a box states no width or
# height, or has no padding or
# border to count, and in a browser
# without support for the property,
# it may change nothing shown
# (documented limit).
_BOX_SIZING_VALUES = {
    "content-box", "border-box"}
_BOX_SIZING_PREFIX = "box-sizing:"
# The only text-size-adjust value a run
# may carry: how much the book asks a
# mobile browser to inflate its text
# when it autosizes it for a small
# screen, inline or by class, on a
# container, a cell, or an inline
# span, a nested passage stating its
# own the same way, as
# ``text-size-adjust`` inherits. Only
# a bounded safe subset is read,
# reduced to one canonical value:
# ``none`` (never inflate), ``auto``
# (the browser's own autosizing), or
# a plain non-negative percentage
# from 0% to 1000% — a stated-value
# bound, so a wider stated inflation
# states nothing rather than asking
# for text past recognition. The
# canonical form strips a leading
# ``+``/zeros and trailing fraction
# zeros, so nothing of the book's
# CSS text itself reaches the page.
# ``auto`` is the initial value and
# rides as stated, a stated
# ``initial`` stating that same
# ``auto`` again, so a passage
# stated back to ``auto`` inside
# one stated ``none`` keeps its own
# showing. ``inherit``/``unset``
# state nothing (the enclosing
# value is kept, as the property
# inherits), and a negative or
# over-bound percentage, a unit
# other than ``%``, a bare number,
# an exponent form, a value beside
# another, a value twice,
# ``revert``, quoted or functional
# values (``var()``, ``calc()``,
# ``url()``), and vendor-prefixed
# spellings are not read: an unread
# value states nothing, so the
# words beside it still show with
# the value already carried. No
# shorthand is read as resetting
# it. The value only governs mobile
# text autosizing — no size is
# invented or kept — so on a
# desktop browser, which may ignore
# the property, and where no
# autosizing happens, it changes
# nothing shown (documented
# limit).
_TEXT_SIZE_ADJUST_VALUES = {
    "none", "auto"}
_TEXT_SIZE_ADJUST_PREFIX = "text-size-adjust:"
_TEXT_SIZE_ADJUST_VALUE = re.compile(
    r"^(\+?(?:\d+(?:\.\d+)?|\.\d+))%$")
_TEXT_SIZE_ADJUST_MAX = 1000.0

# A feature-value name as this reader honours it: a
# strictly bounded ASCII identifier — an optional
# leading hyphen, then a letter or underscore, then
# letters, digits, hyphens, and underscores, 32
# characters at most — never a digit first, never
# quoted, escaped, or a CSS-wide keyword.
_ALTERNATES_NAME = re.compile(
    r"^-?[A-Za-z_][A-Za-z0-9_-]*$")
_ALTERNATES_RESERVED = frozenset({
    "normal", "none", "inherit", "unset", "initial",
    "revert", "revert-layer", "default"})
_ALTERNATES_FUNCTION = re.compile(
    r"(stylistic|styleset|character-variant|swash|"
    r"ornaments|annotation)\(\s*([^()]*?)\s*\)",
    re.IGNORECASE)


def normalize_font_variant_numeric(value: object) -> str:
    """One stated numeric setting reduced to its
    canonical form — ``normal`` (the reset) or the
    allowlisted keywords, at most one from each
    figure/spacing/fraction pair beside ``ordinal``
    and ``slashed-zero``, in canonical order,
    single-spaced and lowercase however the book
    ordered them — or "" when it states nothing this
    reader honours. The reader shares this re-check
    before emitting a setting, so a hand-built run
    can only ever produce an allowlisted one."""
    if not isinstance(value, str):
        return ""
    words = value.strip().lower().split()
    if words == ["normal"]:
        return "normal"
    if (not words or len(words) > 5
            or len(set(words)) != len(words)):
        return ""
    chosen = []
    for group in _FONT_VARIANT_NUMERIC_GROUPS:
        hits = [word for word in words if word in group]
        if len(hits) > 1:
            return ""
        chosen.extend(hits)
    if len(chosen) != len(words):
        return ""
    return " ".join(chosen)


def normalize_font_variant_ligatures(value: object) -> str:
    """One stated ligature setting reduced to its
    canonical form — ``normal`` (the reset), ``none``
    (every ligature off, carried as stated), or the
    allowlisted keywords, at most one from each
    common/discretionary/historical/contextual pair,
    in canonical order, single-spaced and lowercase
    however the book ordered them — or "" when it
    states nothing this reader honours. The reader
    shares this re-check before emitting a setting,
    so a hand-built run can only ever produce an
    allowlisted one."""
    if not isinstance(value, str):
        return ""
    words = value.strip().lower().split()
    if words == ["normal"]:
        return "normal"
    if words == ["none"]:
        return "none"
    if (not words or len(words) > 4
            or len(set(words)) != len(words)):
        return ""
    chosen = []
    for group in _FONT_VARIANT_LIGATURE_GROUPS:
        hits = [word for word in words if word in group]
        if len(hits) > 1:
            return ""
        chosen.extend(hits)
    if len(chosen) != len(words):
        return ""
    return " ".join(chosen)


def normalize_font_variant_position(value: object) -> str:
    """One stated variant position reduced to its
    canonical form — ``normal`` (the reset), ``sub``,
    or ``super``, single-spaced and lowercase however
    the book stated it — or "" when it states nothing
    this reader honours. The reader shares this
    re-check before emitting a position, so a
    hand-built run can only ever produce an
    allowlisted one."""
    if not isinstance(value, str):
        return ""
    words = value.strip().lower().split()
    if len(words) != 1:
        return ""
    return _FONT_VARIANT_POSITIONS.get(words[0], "")


def normalize_font_variant_east_asian(
        value: object) -> str:
    """One stated east-asian setting reduced to its
    canonical form — ``normal`` (the reset) or the
    allowlisted keywords, at most one variant
    (``jis78``/``jis83``/``jis90``/``jis04``/
    ``simplified``/``traditional``) and at most one
    width (``full-width``/``proportional-width``)
    beside ``ruby``, in canonical variant, width,
    ruby order, single-spaced and lowercase however
    the book ordered them — or "" when it states
    nothing this reader honours. The reader shares
    this re-check before emitting a setting, so a
    hand-built run can only ever produce an
    allowlisted one."""
    if not isinstance(value, str):
        return ""
    words = value.strip().lower().split()
    if words == ["normal"]:
        return "normal"
    if (not words or len(words) > 3
            or len(set(words)) != len(words)):
        return ""
    variants = [word for word in words
                if word
                in _FONT_VARIANT_EAST_ASIAN_VARIANTS]
    widths = [word for word in words
              if word
              in _FONT_VARIANT_EAST_ASIAN_WIDTHS]
    ruby = [word for word in words if word == "ruby"]
    if (len(variants) > 1 or len(widths) > 1
            or len(variants) + len(widths)
            + len(ruby) != len(words)):
        return ""
    return " ".join(variants + widths + ruby)


def normalize_font_variant_alternates(
        value: object) -> str:
    """One stated alternates setting reduced to its
    canonical form — ``normal`` (the reset),
    ``historical-forms``, or the allowlisted
    functions (``stylistic``/``styleset``/
    ``character-variant``/``swash``/``ornaments``/
    ``annotation``, at most one of each) in
    canonical function order, single-spaced, the
    function names lowercase however the book
    stated them and each feature-value name a
    strictly bounded identifier (ASCII letters,
    digits, hyphen, underscore; not starting with
    a digit; 32 characters at most; at most eight
    names in a list) keeping its stated case — or
    "" when it states nothing this reader honours.
    The reader shares this re-check before emitting
    a setting, so a hand-built run can only ever
    produce an allowlisted one."""
    if not isinstance(value, str):
        return ""
    text = value.strip()
    if not text or len(text) > 512:
        return ""
    lowered = text.lower()
    if lowered in ("normal", "historical-forms"):
        return lowered
    stated: dict = {}
    position = 0
    while position < len(text):
        match = _ALTERNATES_FUNCTION.match(
            text, position)
        if match is None:
            return ""
        function = match.group(1).lower()
        if function in stated:
            return ""
        names = [name.strip()
                 for name in match.group(2).split(",")]
        listed = dict(
            _FONT_VARIANT_ALTERNATES_FUNCTIONS)[function]
        if (not listed and len(names) != 1
                or len(names) > 8
                or len(set(names)) != len(names)
                or any(len(name) > 32
                       or not _ALTERNATES_NAME.match(name)
                       or name.lower()
                       in _ALTERNATES_RESERVED
                       for name in names)):
            return ""
        stated[function] = names
        position = match.end()
        while (position < len(text)
               and text[position].isspace()):
            position += 1
    if not stated:
        return ""
    return " ".join(
        f"{function}({', '.join(stated[function])})"
        for function, _listed
        in _FONT_VARIANT_ALTERNATES_FUNCTIONS
        if function in stated)


def normalize_font_kerning(value: object) -> str:
    """One stated kerning setting reduced to its
    canonical form — ``auto`` (the reset),
    ``normal``, or ``none``, lowercase however the
    book stated it — or "" when it states nothing
    this reader honours. The reader shares this
    re-check before emitting a setting, so a
    hand-built run can only ever produce an
    allowlisted one."""
    if not isinstance(value, str):
        return ""
    words = value.strip().lower().split()
    if len(words) != 1:
        return ""
    return words[0] if words[0] in _FONT_KERNING_VALUES else ""


def normalize_text_justify(value: object) -> str:
    """One stated text-justify setting reduced to
    its canonical form — ``auto`` (the reset, which
    a stated ``initial`` also states, ``auto`` being
    the initial setting), ``inter-word``,
    ``inter-character``, or ``none``, lowercase
    however the book stated it — or "" when it
    states nothing this reader honours. The reader
    shares this re-check before emitting a setting,
    so a hand-built run can only ever produce an
    allowlisted one."""
    if not isinstance(value, str):
        return ""
    words = value.strip().lower().split()
    if len(words) != 1:
        return ""
    if words[0] == "initial":
        return "auto"
    return words[0] if words[0] in _TEXT_JUSTIFY_VALUES else ""


def normalize_line_break(value: object) -> str:
    """One stated line-break setting reduced to
    its canonical form — ``auto`` (the reset, which
    a stated ``initial`` also states, ``auto`` being
    the initial setting), ``loose``, ``normal``,
    ``strict``, or ``anywhere``, lowercase however
    the book stated it — or "" when it states
    nothing this reader honours. The reader shares
    this re-check before emitting a setting, so a
    hand-built run can only ever produce an
    allowlisted one."""
    if not isinstance(value, str):
        return ""
    words = value.strip().lower().split()
    if len(words) != 1:
        return ""
    if words[0] == "initial":
        return "auto"
    return words[0] if words[0] in _LINE_BREAK_VALUES else ""


def normalize_hanging_punctuation(value: object) -> str:
    """One stated hanging-punctuation setting
    reduced to its canonical form — ``none`` (the
    reset, which a stated ``initial`` also states,
    ``none`` being the initial setting), or a
    combination of ``first``, at most one of
    ``allow-end``/``force-end``, and ``last``, in
    that canonical order and lowercase however the
    book stated it — or "" when it states nothing
    this reader honours: ``none`` beside another
    keyword, a keyword twice, ``allow-end`` beside
    ``force-end``, and any unknown, quoted, or
    functional token state nothing. The reader
    shares this re-check before emitting a setting,
    so a hand-built run can only ever produce an
    allowlisted one."""
    if not isinstance(value, str):
        return ""
    words = value.strip().lower().split()
    if words in (["none"], ["initial"]):
        return "none"
    if not words or len(set(words)) != len(words):
        return ""
    if any(word not in _HANGING_PUNCTUATION_TOKENS
           for word in words):
        return ""
    if "allow-end" in words and "force-end" in words:
        return ""
    return " ".join(
        word for word in _HANGING_PUNCTUATION_TOKENS
        if word in words)


def normalize_font_synthesis(value: object) -> str:
    """One stated font-synthesis setting reduced
    to its canonical form — ``weight style`` (the
    reset, which a stated ``initial`` also states,
    ``weight style`` being the initial setting),
    ``none``, or a combination of ``weight``,
    ``style``, and ``small-caps``, in that canonical
    order and lowercase however the book stated it
    — or "" when it states nothing this reader
    honours: ``none`` beside another keyword, a
    keyword twice, and any unknown, quoted, or
    functional token state nothing. The reader
    shares this re-check before emitting a setting,
    so a hand-built run can only ever produce an
    allowlisted one."""
    if not isinstance(value, str):
        return ""
    words = value.strip().lower().split()
    if words == ["initial"]:
        return "weight style"
    if words == ["none"]:
        return "none"
    if not words or len(set(words)) != len(words):
        return ""
    if any(word not in _FONT_SYNTHESIS_TOKENS
           for word in words):
        return ""
    return " ".join(
        word for word in _FONT_SYNTHESIS_TOKENS
        if word in words)


def normalize_text_wrap(value: object) -> str:
    """One stated text-wrap setting reduced to
    its canonical form — ``wrap`` (the reset,
    which a stated ``initial`` also states,
    ``wrap`` with an ``auto`` style being the
    initial pair), ``nowrap``, ``balance``,
    ``pretty``, ``stable``, or
    ``nowrap-balance``/``nowrap-pretty``/
    ``nowrap-stable`` (a no-wrap mode carrying a
    stated style under it), lowercase however
    the book stated it — or "" when it states
    nothing this reader honours. The reader
    shares this re-check before emitting a
    setting, so a hand-built run can only ever
    produce an allowlisted one."""
    if not isinstance(value, str):
        return ""
    words = value.strip().lower().split()
    if len(words) != 1:
        return ""
    if words[0] == "initial":
        return "wrap"
    return (words[0] if words[0] in _TEXT_WRAP_SETTINGS
            else "")


def normalize_font_optical_sizing(value: object) -> str:
    """One stated font-optical-sizing setting
    reduced to its canonical form — ``auto``
    (which a stated ``initial`` also states,
    ``auto`` being the initial setting) or
    ``none``, lowercase however the book stated
    it — or "" when it states nothing this
    reader honours. The reader shares this
    re-check before emitting a setting, so a
    hand-built run can only ever produce an
    allowlisted one."""
    if not isinstance(value, str):
        return ""
    words = value.strip().lower().split()
    if len(words) != 1:
        return ""
    if words[0] == "initial":
        return "auto"
    return (words[0]
            if words[0] in _FONT_OPTICAL_SIZING_VALUES
            else "")


def normalize_font_variant_emoji(value: object) -> str:
    """One stated font-variant-emoji setting
    reduced to its canonical form — ``normal``
    (which a stated ``initial`` also states,
    ``normal`` being the initial setting),
    ``text``, ``emoji``, or ``unicode``,
    lowercase however the book stated it — or ""
    when it states nothing this reader honours.
    The reader shares this re-check before
    emitting a setting, so a hand-built run can
    only ever produce an allowlisted one."""
    if not isinstance(value, str):
        return ""
    words = value.strip().lower().split()
    if len(words) != 1:
        return ""
    if words[0] == "initial":
        return "normal"
    return (words[0]
            if words[0] in _FONT_VARIANT_EMOJI_VALUES
            else "")


def normalize_text_rendering(value: object) -> str:
    """One stated text-rendering setting reduced
    to its canonical form — ``auto`` (the
    explicit reset), ``optimizeSpeed``,
    ``optimizeLegibility``, or
    ``geometricPrecision``, in canonical
    camelCase however the book cased it — or ""
    when it states nothing this reader honours
    (``inherit``/``initial``/``unset`` included).
    The reader shares this re-check before
    emitting a setting, so a hand-built run can
    only ever produce an allowlisted one."""
    if not isinstance(value, str):
        return ""
    words = value.strip().lower().split()
    if len(words) != 1:
        return ""
    return _TEXT_RENDERING_CANONICAL.get(words[0], "")


def normalize_ruby_position(value: object) -> str:
    """One stated ruby position reduced to its
    canonical form — ``over`` (the initial
    position, which a stated ``initial`` also
    states), ``under``, ``inter-character``, or
    an ``over``/``under`` plus ``left``/``right``
    pair in that order, single-spaced and
    lowercase however the book ordered or cased
    it — or "" when it states nothing this
    reader honours (``inherit``/``unset``
    included). The reader shares this re-check
    before emitting a position, so a hand-built
    run can only ever produce an allowlisted
    one."""
    if not isinstance(value, str):
        return ""
    words = value.strip().lower().split()
    if words == ["initial"]:
        return "over"
    if len(words) == 1:
        return (words[0]
                if words[0] in _RUBY_POSITION_VALUES
                else "")
    if len(words) == 2:
        sides = [word for word in words
                 if word in ("over", "under")]
        edges = [word for word in words
                 if word in ("left", "right")]
        if len(sides) == 1 and len(edges) == 1:
            pair = f"{sides[0]} {edges[0]}"
            if pair in _RUBY_POSITION_VALUES:
                return pair
    return ""


def normalize_ruby_align(value: object) -> str:
    """One stated ruby alignment reduced to its
    canonical form — ``start``, ``center``,
    ``space-between``, or ``space-around`` (the
    initial alignment, which a stated
    ``initial`` also states), lowercase however
    the book cased it — or "" when it states
    nothing this reader honours (``normal``,
    which is not a ruby alignment, and
    ``inherit``/``unset`` included). The reader
    shares this re-check before emitting an
    alignment, so a hand-built run can only
    ever produce an allowlisted one."""
    if not isinstance(value, str):
        return ""
    words = value.strip().lower().split()
    if words == ["initial"]:
        return "space-around"
    if len(words) == 1:
        return (words[0]
                if words[0] in _RUBY_ALIGN_VALUES
                else "")
    return ""


def normalize_tab_size(value: object) -> str:
    """One stated tab size reduced to its
    canonical form — a bounded plain number
    (``4``, ``2.5``, ``0``) or length
    (``32px``, ``2em``, ``4ch``), a leading
    ``+``/zeros and trailing fraction zeros
    stripped and the unit lowercase however the
    book cased it, or ``8`` (the initial size,
    which a stated ``normal``/``initial`` also
    states) — or "" when it states nothing this
    reader honours (a negative or over-bound
    size, another unit, and ``inherit``/
    ``unset`` included). The reader shares this
    re-check before emitting a size, so a
    hand-built run can only ever produce a
    canonical bounded one."""
    if not isinstance(value, str):
        return ""
    words = value.strip().lower().split()
    if words in (["normal"], ["initial"]):
        return "8"
    if len(words) != 1:
        return ""
    match = _TAB_SIZE_VALUE.fullmatch(words[0])
    if match is None:
        return ""
    amount = float(match.group(1))
    unit = match.group(2)
    if not amount <= _TAB_SIZE_BOUNDS[unit]:
        return ""
    whole, _, fraction = (
        match.group(1).lstrip("+").partition("."))
    whole = whole.lstrip("0") or "0"
    fraction = fraction.rstrip("0")
    number = (f"{whole}.{fraction}"
              if fraction else whole)
    return f"{number}{unit or ''}"


def normalize_caption_side(value: object) -> str:
    """One stated caption side reduced to its
    canonical form — ``top`` (the initial side,
    which a stated ``initial`` also states) or
    ``bottom``, lowercase however the book cased
    it — or "" when it states nothing this
    reader honours (the older ``left``/``right``
    sides, and ``inherit``/``unset`` included).
    The reader shares this re-check before
    emitting a side, so a hand-built run can
    only ever produce an allowlisted one."""
    if not isinstance(value, str):
        return ""
    words = value.strip().lower().split()
    if words == ["initial"]:
        return "top"
    if len(words) == 1:
        return (words[0]
                if words[0] in _CAPTION_SIDE_VALUES
                else "")
    return ""


def normalize_empty_cells(value: object) -> str:
    """One stated empty-cells value reduced to
    its canonical form — ``show`` (the initial
    value, which a stated ``initial`` also
    states) or ``hide``, lowercase however the
    book cased it — or "" when it states
    nothing this reader honours (``inherit``/
    ``unset`` included). The reader shares this
    re-check before emitting a value, so a
    hand-built run can only ever produce an
    allowlisted one."""
    if not isinstance(value, str):
        return ""
    words = value.strip().lower().split()
    if words == ["initial"]:
        return "show"
    if len(words) == 1:
        return (words[0]
                if words[0] in _EMPTY_CELLS_VALUES
                else "")
    return ""


def normalize_border_collapse(value: object) -> str:
    """One stated border-collapse value
    reduced to its canonical form —
    ``separate`` (the initial value, which a
    stated ``initial`` also states) or
    ``collapse``, lowercase however the book
    cased it — or "" when it states nothing
    this reader honours (``inherit``/
    ``unset`` included). The reader shares
    this re-check before emitting a value, so
    a hand-built run can only ever produce an
    allowlisted one."""
    if not isinstance(value, str):
        return ""
    words = value.strip().lower().split()
    if words == ["initial"]:
        return "separate"
    if len(words) == 1:
        return (words[0]
                if words[0] in _BORDER_COLLAPSE_VALUES
                else "")
    return ""


def normalize_table_layout(value: object) -> str:
    """One stated table-layout value reduced
    to its canonical form — ``auto`` (the
    initial value, which a stated ``initial``
    also states) or ``fixed``, lowercase
    however the book cased it — or "" when it
    states nothing this reader honours
    (``inherit``/``unset`` included). The
    reader shares this re-check before
    emitting a value, so a hand-built run can
    only ever produce an allowlisted one."""
    if not isinstance(value, str):
        return ""
    words = value.strip().lower().split()
    if words == ["initial"]:
        return "auto"
    if len(words) == 1:
        return (words[0]
                if words[0] in _TABLE_LAYOUT_VALUES
                else "")
    return ""

def normalize_border_spacing(value: object) -> str:
    """One stated border spacing reduced to
    its canonical form — one bounded length
    (``8px``, ``0.5em``, ``4ch``) or a
    horizontal and a vertical one
    (``8px 4px``), the stated arity kept
    even when both are equal, a leading
    ``+``/zeros and trailing fraction zeros
    stripped and the unit lowercase however
    the book cased it, a zero length stated
    as plain ``0`` whatever unit it carried,
    or ``0`` (the initial value, which a
    stated ``initial`` also states, and an
    all-zero pair stating the same) — or ""
    when it states nothing this reader
    honours (a negative or over-bound
    length, a unitless nonzero length, a
    percentage, another unit, more than two
    lengths, and ``inherit``/``unset``
    included). The reader shares this
    re-check before emitting a spacing, so a
    hand-built run can only ever produce a
    canonical bounded one."""
    if not isinstance(value, str):
        return ""
    words = value.strip().lower().split()
    if words == ["initial"]:
        return "0"
    if not words or len(words) > 2:
        return ""
    lengths = []
    for word in words:
        match = _BORDER_SPACING_VALUE.fullmatch(word)
        if match is None:
            return ""
        amount = float(match.group(1))
        unit = match.group(2)
        if not amount <= _BORDER_SPACING_BOUNDS[unit]:
            return ""
        if amount == 0:
            lengths.append("0")
            continue
        whole, _, fraction = (
            match.group(1).lstrip("+").partition("."))
        whole = whole.lstrip("0") or "0"
        fraction = fraction.rstrip("0")
        number = (f"{whole}.{fraction}"
                  if fraction else whole)
        lengths.append(f"{number}{unit}")
    if all(length == "0" for length in lengths):
        return "0"
    return " ".join(lengths)


def normalize_list_style_position(value: object) -> str:
    """One stated list-style-position value
    reduced to its canonical form —
    ``outside`` (the initial value, which a
    stated ``initial`` also states) or
    ``inside``, lowercase however the book
    cased it — or "" when it states nothing
    this reader honours (``inherit``/
    ``unset`` included). The reader shares
    this re-check before emitting a value, so
    a hand-built run can only ever produce an
    allowlisted one."""
    if not isinstance(value, str):
        return ""
    words = value.strip().lower().split()
    if words == ["initial"]:
        return "outside"
    if len(words) == 1:
        return (words[0]
                if words[0]
                in _LIST_STYLE_POSITION_VALUES
                else "")
    return ""


def normalize_text_overflow(value: object) -> str:
    """One stated text-overflow value
    reduced to its canonical form —
    ``clip`` (the initial value, which a
    stated ``initial`` also states) or
    ``ellipsis``, lowercase however the
    book cased it — or "" when it states
    nothing this reader honours
    (``inherit``/``unset`` included, and
    the two-value and quoted string forms,
    so the book's own truncation string is
    never emitted). The reader shares this
    re-check before emitting a value, so a
    hand-built run can only ever produce
    an allowlisted one."""
    if not isinstance(value, str):
        return ""
    words = value.strip().lower().split()
    if words == ["initial"]:
        return "clip"
    if len(words) == 1:
        return (words[0]
                if words[0]
                in _TEXT_OVERFLOW_VALUES
                else "")
    return ""


def normalize_font_size_adjust(value: object) -> str:
    """One stated font-size-adjust value
    reduced to its canonical form — a
    bounded plain number from 0 to 2
    (``0.5``, ``1``, ``0``), a leading
    ``+``/zeros and trailing fraction zeros
    stripped however the book cased or
    padded it, ``from-font`` (the
    first-choice font's own ratio), or
    ``none`` (the initial value, which a
    stated ``initial`` also states) — or ""
    when it states nothing this reader
    honours (a negative or over-bound
    number, a percentage, a unit, an
    exponent form, a metric-named form, and
    ``inherit``/``unset`` included). The
    reader shares this re-check before
    emitting a value, so a hand-built run
    can only ever produce a canonical
    bounded one."""
    if not isinstance(value, str):
        return ""
    words = value.strip().lower().split()
    if words == ["initial"]:
        return "none"
    if len(words) != 1:
        return ""
    if words[0] in ("none", "from-font"):
        return words[0]
    match = _FONT_SIZE_ADJUST_VALUE.fullmatch(words[0])
    if match is None:
        return ""
    amount = float(match.group(1))
    if not amount <= _FONT_SIZE_ADJUST_MAX:
        return ""
    whole, _, fraction = (
        match.group(1).lstrip("+").partition("."))
    whole = whole.lstrip("0") or "0"
    fraction = fraction.rstrip("0")
    return (f"{whole}.{fraction}"
            if fraction else whole)


def normalize_text_spacing_trim(
        value: object) -> str:
    """One stated text-spacing-trim value
    reduced to its canonical form — one
    allowlisted keyword, ``normal`` (the
    initial value, which a stated
    ``initial`` also states),
    ``space-all``, ``space-first``,
    ``trim-start``, ``trim-both``, or
    ``trim-all``, lowercase however the
    book cased or padded it — or "" when
    it states nothing this reader honours
    (a keyword beside another, a keyword
    twice, and ``inherit``/``unset``
    included). The reader shares this
    re-check before emitting a value, so
    a hand-built run can only ever
    produce an allowlisted one."""
    if not isinstance(value, str):
        return ""
    words = value.strip().lower().split()
    if words == ["initial"]:
        return "normal"
    if len(words) != 1:
        return ""
    return (words[0]
            if words[0]
            in _TEXT_SPACING_TRIM_VALUES
            else "")


def normalize_text_autospace(
        value: object) -> str:
    """One stated text-autospace value
    reduced to its canonical form —
    ``normal`` (the initial value, which
    a stated ``initial`` also states),
    ``no-autospace``, or the allowlisted
    tokens ``ideograph-alpha``,
    ``ideograph-numeric``, and
    ``punctuation`` in that canonical
    order, each at most once, however
    the book ordered, cased, or padded
    them — or "" when it states nothing
    this reader honours (a token twice,
    ``normal`` or ``no-autospace``
    beside another token, and
    ``inherit``/``unset`` included).
    The reader shares this re-check
    before emitting a value, so a
    hand-built run can only ever
    produce an allowlisted one."""
    if not isinstance(value, str):
        return ""
    words = value.strip().lower().split()
    if words in (["normal"], ["initial"]):
        return "normal"
    if words == ["no-autospace"]:
        return "no-autospace"
    if (not words
            or len(set(words)) != len(words)
            or any(word not in
                   _TEXT_AUTOSPACE_TOKENS
                   for word in words)):
        return ""
    return " ".join(
        token for token in _TEXT_AUTOSPACE_TOKENS
        if token in words)


def normalize_unicode_bidi(
        value: object) -> str:
    """One stated unicode-bidi value
    reduced to its canonical form —
    ``normal`` (the initial value, which
    a stated ``initial`` also states,
    and a stated ``unset`` too, as the
    property does not inherit),
    ``embed``, ``isolate``,
    ``bidi-override``,
    ``isolate-override``, or
    ``plaintext``, lowercase however
    the book cased it — or "" when it
    states nothing this reader honours
    (a keyword beside another, a
    keyword twice, and ``inherit``
    included). The reader shares this
    re-check before emitting a value,
    so a hand-built run can only ever
    produce an allowlisted one."""
    if not isinstance(value, str):
        return ""
    words = value.strip().lower().split()
    if words in (["initial"], ["unset"]):
        return "normal"
    if len(words) == 1:
        return (words[0]
                if words[0]
                in _UNICODE_BIDI_VALUES
                else "")
    return ""


def normalize_image_rendering(
        value: object) -> str:
    """One stated image-rendering value
    reduced to its canonical form —
    ``auto`` (the initial value, which
    a stated ``initial`` also states),
    ``smooth``, ``high-quality``,
    ``crisp-edges``, or ``pixelated``,
    lowercase however the book cased
    it — or "" when it states nothing
    this reader honours (a keyword
    beside another, a keyword twice,
    and ``inherit``/``unset`` included).
    The reader shares this re-check
    before emitting a value, so a
    hand-built run or image can only
    ever produce an allowlisted one."""
    if not isinstance(value, str):
        return ""
    words = value.strip().lower().split()
    if words == ["initial"]:
        return "auto"
    if len(words) == 1:
        return (words[0]
                if words[0]
                in _IMAGE_RENDERING_VALUES
                else "")
    return ""


def normalize_object_fit(
        value: object) -> str:
    """One stated object-fit value
    reduced to its canonical form —
    ``fill`` (the initial value, which
    a stated ``initial`` also states),
    ``contain``, ``cover``, ``none``,
    or ``scale-down``, lowercase however
    the book cased it — or "" when it
    states nothing this reader honours
    (a keyword beside another, a keyword
    twice, and ``inherit``/``unset``
    included). The reader shares this
    re-check before emitting a value, so
    a hand-built run or image can only
    ever produce an allowlisted one."""
    if not isinstance(value, str):
        return ""
    words = value.strip().lower().split()
    if words == ["initial"]:
        return "fill"
    if len(words) == 1:
        return (words[0]
                if words[0]
                in _OBJECT_FIT_VALUES
                else "")
    return ""


def _canonical_object_position_percent(
        token: str) -> str:
    """One stated percentage token in
    canonical form — ``25%``, ``12.5%``
    — or "" when it is not a bounded
    percentage from ``0%`` to ``100%``
    (at most four decimal places, no
    sign, no length unit). Leading and
    trailing zeros are dropped, so the
    same placing always rides the same
    way however the book padded it."""
    match = _OBJECT_POSITION_PERCENT.match(token)
    if not match:
        return ""
    whole = int(match.group(1) or "0")
    fraction = (match.group(2)
                or match.group(3) or "")
    if whole > 100 or (whole == 100
                       and fraction.strip("0")):
        return ""
    fraction = fraction.rstrip("0")
    if fraction:
        return f"{whole}.{fraction}%"
    return f"{whole}%"


def normalize_object_position(
        value: object) -> str:
    """One stated object-position value
    reduced to its canonical form, or
    "" when it states nothing this
    reader honours. One or two tokens
    are read, each a keyword
    (``left``/``center``/``right``/
    ``top``/``bottom``, lowercase
    however the book cased it) or a
    percentage from ``0%`` to ``100%``
    with bounded decimals,
    canonicalized. A keyword pair is
    written horizontal first however
    the book ordered it (``top left``
    read as ``left top``, ``top
    center`` as ``center top``); a
    single token rides as stated
    (``left`` alone placing the image
    at the left and centred
    vertically, as CSS reads it, and
    ``center`` as stated); a percentage
    pair keeps its stated order, the
    first across and the second down,
    and a percentage beside an axis
    keyword keeps the place that
    states its axis (``left 25%``,
    ``25% top`` — the reversed forms
    state nothing). ``50% 50%`` is the
    initial value, which a stated
    ``initial`` also states, and rides
    as stated. Lengths, the three- and
    four-token offset forms, a keyword
    twice or beside its opposite on
    the same axis, and
    ``inherit``/``unset`` state
    nothing. The reader shares this
    re-check before emitting a value,
    so a hand-built run or image can
    only ever produce a canonical
    one."""
    if not isinstance(value, str):
        return ""
    words = value.strip().lower().split()
    if words == ["initial"]:
        return "50% 50%"
    if not 1 <= len(words) <= 2:
        return ""
    tokens = []
    for word in words:
        if word in _OBJECT_POSITION_KEYWORDS:
            tokens.append(word)
            continue
        percent = (
            _canonical_object_position_percent(
                word))
        if not percent:
            return ""
        tokens.append(percent)
    if len(tokens) == 1:
        return tokens[0]
    first, second = tokens
    def axis(token: str) -> str:
        if token in _OBJECT_POSITION_HORIZONTAL:
            return "horizontal"
        if token in _OBJECT_POSITION_VERTICAL:
            return "vertical"
        if token == "center":
            return "center"
        return "percent"
    first_axis, second_axis = axis(first), axis(second)
    if first_axis == second_axis == "horizontal":
        return ""
    if first_axis == second_axis == "vertical":
        return ""
    if {first_axis, second_axis} == {
            "horizontal", "vertical"}:
        return (f"{first} {second}"
                if first_axis == "horizontal"
                else f"{second} {first}")
    if {first_axis, second_axis} == {
            "horizontal", "center"}:
        horizontal = (first
                      if first_axis == "horizontal"
                      else second)
        return f"{horizontal} center"
    if {first_axis, second_axis} == {
            "vertical", "center"}:
        vertical = (first
                    if first_axis == "vertical"
                    else second)
        return f"center {vertical}"
    if first_axis == "percent" and second_axis in (
            "horizontal", "vertical"):
        # ``25% top`` states the percentage
        # across; ``25% left`` would put
        # both on the same axis and states
        # nothing.
        return (f"{first} {second}"
                if second_axis == "vertical"
                else "")
    if second_axis == "percent" and first_axis in (
            "horizontal", "vertical"):
        # ``left 25%`` states the
        # percentage down; ``top 25%``
        # would put both on the same axis
        # and states nothing.
        return (f"{first} {second}"
                if first_axis == "horizontal"
                else "")
    # ``center center``, a percentage
    # beside ``center`` either way
    # round, and a percentage pair: the
    # stated order already states which
    # token is across and which is down.
    return f"{first} {second}"



def _canonical_aspect_ratio_side(
        token: str) -> tuple[str, float] | None:
    """One stated ratio side in canonical
    form with its value — ``4``, ``1.5``,
    ``0.5`` — or None when it is not a
    bounded positive number (at most
    five whole digits and four decimal
    places, no sign, no exponent, no
    unit, and no more than 10000).
    Leading and trailing zeros are
    dropped, so the same shape always
    rides the same way however the
    book padded it."""
    match = _ASPECT_RATIO_NUMBER.match(token)
    if not match:
        return None
    whole = int(match.group(1) or "0")
    fraction = (match.group(2)
                or match.group(3) or "")
    value = whole + (
        int(fraction) / 10 ** len(fraction)
        if fraction else 0.0)
    if not 0 < value <= 10000:
        return None
    fraction = fraction.rstrip("0")
    if fraction:
        return f"{whole}.{fraction}", value
    return str(whole), value


def normalize_aspect_ratio(
        value: object) -> str:
    """One stated aspect-ratio value
    reduced to its canonical form, or
    "" when it states nothing this
    reader honours. ``auto`` alone, a
    bounded ratio (``4 / 3``: each side
    a positive number no more than
    10000 with bounded decimals,
    padding dropped, a whole-number
    ratio reduced to its simplest
    terms, and the quotient itself
    between 1/100 and 100), or
    ``auto`` beside that ratio in
    either order, written ``auto``
    first, are read, lowercase however
    the book cased ``auto``. ``auto``
    is the initial value, which a
    stated ``initial`` also states, and
    rides as stated. A ratio stated
    twice, ``auto`` twice or beside
    anything but one ratio, a zero,
    negative, or out-of-bounds side or
    quotient, and ``inherit``/``unset``
    state nothing. The reader shares
    this re-check before emitting a
    value, so a hand-built run or
    image can only ever produce a
    canonical one."""
    if not isinstance(value, str):
        return ""
    words = value.strip().lower().replace(
        "/", " / ").split()
    if words in (["initial"], ["auto"]):
        return "auto"
    auto = False
    if words[:1] == ["auto"]:
        auto, words = True, words[1:]
    elif words[-1:] == ["auto"]:
        auto, words = True, words[:-1]
    if len(words) != 3 or words[1] != "/":
        return ""
    first = _canonical_aspect_ratio_side(words[0])
    second = _canonical_aspect_ratio_side(words[2])
    if first is None or second is None:
        return ""
    (first_text, first_value), (
        second_text, second_value) = first, second
    if not 0.01 <= first_value / second_value <= 100:
        return ""
    if "." not in first_text and "." not in second_text:
        divisor = gcd(int(first_text), int(second_text))
        first_text = str(int(first_text) // divisor)
        second_text = str(int(second_text) // divisor)
    ratio = f"{first_text} / {second_text}"
    return f"auto {ratio}" if auto else ratio


def normalize_image_orientation(
        value: object) -> str:
    """One stated image-orientation
    value reduced to its canonical
    form — ``from-image`` (the
    initial value, which a stated
    ``initial`` also states) or
    ``none``, lowercase however the
    book cased it — or "" when it
    states nothing this reader
    honours (the deprecated angle
    and flip forms, a keyword beside
    another, a keyword twice, and
    ``inherit``/``unset`` included).
    The reader shares this re-check
    before emitting a value, so a
    hand-built run or image can only
    ever produce an allowlisted
    one."""
    if not isinstance(value, str):
        return ""
    words = value.strip().lower().split()
    if words == ["initial"]:
        return "from-image"
    if len(words) == 1:
        return (words[0]
                if words[0]
                in _IMAGE_ORIENTATION_VALUES
                else "")
    return ""


def normalize_box_sizing(
        value: object) -> str:
    """One stated box-sizing value
    reduced to its canonical form —
    ``content-box`` (the initial
    value, which a stated ``initial``
    also states) or ``border-box``,
    lowercase however the book cased
    it — or "" when it states nothing
    this reader honours (a keyword
    beside another, a keyword twice,
    and ``inherit``/``unset``
    included). The reader shares this
    re-check before emitting a value,
    so a hand-built run or image can
    only ever produce an allowlisted
    one."""
    if not isinstance(value, str):
        return ""
    words = value.strip().lower().split()
    if words == ["initial"]:
        return "content-box"
    if len(words) == 1:
        return (words[0]
                if words[0]
                in _BOX_SIZING_VALUES
                else "")
    return ""


def normalize_text_size_adjust(
        value: object) -> str:
    """One stated text-size-adjust
    value reduced to its canonical
    form — ``none``, ``auto`` (the
    initial value, which a stated
    ``initial`` also states), or a
    bounded plain percentage from 0%
    to 1000% (``100%``, ``150%``,
    ``0%``), a leading ``+``/zeros
    and trailing fraction zeros
    stripped however the book cased
    or padded it — or "" when it
    states nothing this reader
    honours (a negative or
    over-bound percentage, a unit
    other than ``%``, a bare number,
    an exponent form, a value beside
    another, and ``inherit``/
    ``unset`` included). The reader
    shares this re-check before
    emitting a value, so a
    hand-built run can only ever
    produce a canonical bounded
    one."""
    if not isinstance(value, str):
        return ""
    words = value.strip().lower().split()
    if words == ["initial"]:
        return "auto"
    if len(words) != 1:
        return ""
    if words[0] in _TEXT_SIZE_ADJUST_VALUES:
        return words[0]
    match = _TEXT_SIZE_ADJUST_VALUE.fullmatch(
        words[0])
    if match is None:
        return ""
    amount = float(match.group(1))
    if not amount <= _TEXT_SIZE_ADJUST_MAX:
        return ""
    whole, _, fraction = (
        match.group(1).lstrip("+").partition("."))
    whole = whole.lstrip("0") or "0"
    fraction = fraction.rstrip("0")
    return (f"{whole}.{fraction}%"
            if fraction else f"{whole}%")


def _text_size_adjust_value(
        value: object) -> str:
    """One stated ``text-size-adjust``
    declaration reduced for the
    cascade: ``normalize_text_size_adjust``
    for a stated value (``initial``
    stating ``auto`` again, so a
    passage stated back to it inside
    a container stated ``none``
    keeps its own showing), the
    marker ``inherit`` for a stated
    ``inherit``/``unset`` — the
    property inherits, so both keep
    the enclosing value, and the
    marker lets that stated choice
    win the cascade over a competing
    declaration it beats while still
    stating no value of its own — or
    "" for ``revert``, a value beside
    another or twice, quoted or
    functional values (``var()``,
    ``calc()``, ``url()``),
    vendor-prefixed spellings, and
    every other unread value, which
    state nothing at all."""
    reduced = normalize_text_size_adjust(value)
    if reduced:
        return reduced
    if isinstance(value, str) and (
            value.strip().lower()
            in ("inherit", "unset")):
        return "inherit"
    return ""


def normalize_direction(value: object) -> str:
    """One stated direction value
    reduced to its canonical form —
    ``ltr`` (the initial value, which
    a stated ``initial`` also states)
    or ``rtl``, lowercase however the
    book cased it — or "" when it
    states nothing this reader
    honours (a keyword beside
    another, a keyword twice, and
    ``inherit``/``unset`` included:
    ``direction`` inherits, so those
    keep the enclosing value and
    state no value of their own).
    The reader shares this re-check
    before emitting a direction, so
    a hand-built run or block can
    only ever produce an allowlisted
    one."""
    if not isinstance(value, str):
        return ""
    words = value.strip().lower().split()
    if words == ["initial"]:
        return "ltr"
    if len(words) == 1:
        return (words[0]
                if words[0] in _DIRECTIONS
                else "")
    return ""


def _direction_value(value: object) -> str:
    """One stated ``direction``
    declaration reduced for the
    cascade: ``normalize_direction``
    for a stated value (``initial``
    stating ``ltr`` again, so a
    passage stated back to it inside
    a container stated ``rtl`` keeps
    its own direction), the marker
    ``inherit`` for a stated
    ``inherit``/``unset`` — the
    property inherits, so both keep
    the enclosing value, and the
    marker lets that stated choice
    win the cascade (over a ``dir``
    attribute hint and over a
    competing declaration it beats)
    while still stating no value of
    its own — or "" for ``revert``,
    a keyword beside another or
    twice, quoted or functional
    values (``var()``, ``calc()``,
    ``url()``), vendor-prefixed
    spellings, and every other
    unread value, which state
    nothing at all."""
    reduced = normalize_direction(value)
    if reduced:
        return reduced
    if isinstance(value, str) and (
            value.strip().lower()
            in ("inherit", "unset")):
        return "inherit"
    return ""


def _list_style_shorthand_pair(value: str) -> tuple:
    """One ``list-style`` shorthand value reduced
    to the (type, position) pair it states, or
    ("", "") when it states nothing this reader
    honours. The components may come in any
    order, and the shorthand resets the two
    longhands together, so an omitted type
    states ``disc`` and an omitted position
    states ``outside`` — the initial values —
    and ``initial`` alone states that same
    pair. A ``none`` sets whichever of the type
    and the image is not otherwise stated to
    ``none``, as CSS states it: alone (or
    beside a position) it is the type, beside
    a stated type it is the image, and twice
    it is both; a third ``none``, a type or a
    position twice, an image other than
    ``none`` (a ``url()`` or any other image
    value — never fetched, never emitted), a
    marker style outside the allowlist (a
    custom counter style, a quoted string),
    and every other unread word state nothing
    at all. ``inherit``/``unset``/``revert``
    as the whole shorthand state nothing
    either, as with the longhands."""
    words = value.split()
    if words == ["initial"]:
        return ("disc", "outside")
    style = ""
    position = ""
    nones = 0
    for word in words:
        if word == "none":
            nones += 1
        elif word in _LIST_STYLE_POSITION_VALUES:
            if position:
                return ("", "")
            position = word
        elif word in _LIST_STYLES:
            if style:
                return ("", "")
            style = word
        else:
            return ("", "")
    if not words or nones > 2:
        return ("", "")
    if nones == 2 and style:
        # Both the type and the image are
        # otherwise stated, so a ``none`` has
        # nothing left to set: the declaration
        # is in error and states nothing.
        return ("", "")
    if not style:
        style = "none" if nones else "disc"
    return (style, position or "outside")


def _list_style_declarations(declarations: str) -> list:
    """The list-style declarations one declaration
    block states, as [(longhand, value,
    important)] with at most one entry per
    longhand — the ``list-style`` shorthand
    expanded to the type and position
    longhands it resets together, read in
    declaration order, so a later shorthand
    overrides an earlier longhand and a later
    longhand overrides the shorthand's
    component beside it, an ``!important``
    declaration winning wherever it sits and
    an unread value stating nothing. A stated
    ``initial`` type states ``disc``, the
    initial marker, as ``initial`` position
    states ``outside``. The same reading
    serves an inline style and a stylesheet
    rule's block, so the cascade between
    shorthand and longhands is the browser's
    in both."""
    winners: dict = {}
    for position, declaration in enumerate(
            declarations[:8192].split(";")):
        name, sep, value = declaration.partition(":")
        if not sep:
            continue
        name = name.strip().lower()
        if name not in ("list-style", "list-style-type",
                        "list-style-position"):
            continue
        value = value.strip().lower()
        important = value.endswith("!important")
        if important:
            value = value[:-len("!important")].strip()
        if name == "list-style":
            style, marker_position = (
                _list_style_shorthand_pair(value))
            stated = (("list-style-type", style),
                      ("list-style-position",
                       marker_position)) if style else ()
        elif name == "list-style-type":
            stated = ((name, "disc" if value == "initial"
                       else value
                       if value in _LIST_STYLES
                       else ""),)
        else:
            stated = ((name,
                       normalize_list_style_position(
                           value)),)
        for prop, reduced in stated:
            if not reduced:
                continue
            held = winners.get(prop)
            if held is None or (important, position) > \
                    (held[1], held[2]):
                winners[prop] = (reduced, important,
                                 position)
    return [(prop, value, important)
            for prop, (value, important, _position) in
            sorted(winners.items(),
                   key=lambda item: item[1][2])]


def _text_wrap_shorthand_pair(value: str) -> tuple:
    """One ``text-wrap`` shorthand value reduced
    to the (mode, style) pair it states, or
    ("", "") when it states nothing this reader
    honours. The shorthand resets the two
    longhands together, so ``nowrap`` states
    style ``auto`` beside it, ``balance``/
    ``pretty``/``stable`` state mode ``wrap``
    beside them, ``wrap`` states the initial
    pair, and ``initial`` states that same pair.
    A combined two-keyword statement, a keyword
    twice, and every other unread value state
    nothing at all; ``inherit``/``unset`` as the
    whole shorthand state nothing either, as
    with the longhands."""
    if value not in _TEXT_WRAP_VALUES:
        return ("", "")
    if value in ("wrap", "initial"):
        return ("wrap", "auto")
    if value == "nowrap":
        return ("nowrap", "auto")
    return ("wrap", value)


def _text_wrap_declarations(declarations: str) -> list:
    """The text-wrap declarations one declaration
    block states, as [(longhand, value,
    important)] with at most one entry per
    longhand — the ``text-wrap`` shorthand
    expanded to the mode and style longhands it
    resets together, read in declaration order,
    so a later shorthand overrides an earlier
    longhand and a later longhand overrides the
    shorthand's component beside it, an
    ``!important`` declaration winning wherever
    it sits and an unread value stating nothing.
    The same reading serves an inline style and
    a stylesheet rule's block, so the cascade
    between shorthand and longhands is the
    browser's in both."""
    winners: dict = {}
    for position, declaration in enumerate(
            declarations[:8192].split(";")):
        name, sep, value = declaration.partition(":")
        if not sep:
            continue
        name = name.strip().lower()
        if name not in ("text-wrap", "text-wrap-mode",
                        "text-wrap-style"):
            continue
        value = value.strip().lower()
        important = value.endswith("!important")
        if important:
            value = value[:-len("!important")].strip()
        if name == "text-wrap":
            mode, style = _text_wrap_shorthand_pair(
                value)
            stated = (("text-wrap-mode", mode),
                      ("text-wrap-style", style)) \
                if mode else ()
        elif name == "text-wrap-mode":
            stated = ((name, "wrap" if value == "initial"
                       else value
                       if value in _TEXT_WRAP_MODE_VALUES
                       else ""),)
        else:
            stated = ((name, "auto" if value == "initial"
                       else value
                       if value in _TEXT_WRAP_STYLE_VALUES
                       else ""),)
        for prop, reduced in stated:
            if not reduced:
                continue
            held = winners.get(prop)
            if held is None or (important, position) > \
                    (held[1], held[2]):
                winners[prop] = (reduced, important,
                                 position)
    return [(prop, value, important)
            for prop, (value, important, _position) in
            sorted(winners.items(),
                   key=lambda item: item[1][2])]


def _font_variant_shorthand_sextuple(value: str) -> tuple:
    """One ``font-variant`` shorthand value reduced to
    the (caps, numeric, ligatures, position,
    east-asian, alternates) sextuple it states, or
    ("", "", "", "", "", "") when it states nothing
    this reader honours. The shorthand resets the
    six longhands together, so an omitted caps,
    numeric setting, ligature setting, position,
    east-asian setting, or alternates setting
    states ``normal``; ``normal`` alone states
    ``normal`` for all six and ``none`` alone states
    ``none`` for the ligatures with ``normal`` for
    the other five, as CSS states them, and
    ``historical-forms`` is the one alternates
    value the shorthand may name — a functional
    alternates value there states nothing at all.
    A shorthand naming an unread showing, a keyword
    twice, both halves of a pair, or
    ``normal``/``none`` beside another keyword states
    nothing at all.
    ``inherit``/``unset``/``initial`` as the whole
    shorthand are not read either, as with the
    longhands."""
    words = value.split()
    empty = ("", "", "", "", "", "")
    if words == ["normal"]:
        return ("normal", "normal", "normal", "normal",
                "normal", "normal")
    if words == ["none"]:
        return ("normal", "normal", "none", "normal",
                "normal", "normal")
    caps = ""
    position = ""
    alternates = ""
    numeric_words = []
    ligature_words = []
    east_asian_words = []
    for word in words:
        if word in ("small-caps", "all-small-caps"):
            if caps:
                return empty
            caps = word
        elif word in ("sub", "super"):
            if position:
                return empty
            position = word
        elif word == "historical-forms":
            if alternates:
                return empty
            alternates = word
        elif word in _FONT_VARIANT_NUMERIC_TOKENS:
            numeric_words.append(word)
        elif word in _FONT_VARIANT_LIGATURE_TOKENS:
            ligature_words.append(word)
        elif word in _FONT_VARIANT_EAST_ASIAN_TOKENS:
            east_asian_words.append(word)
        else:
            # A functional alternates value, the other
            # caps values, and every other unread word
            # state nothing at all here.
            return empty
    if (not caps and not numeric_words
            and not ligature_words and not position
            and not east_asian_words and not alternates):
        return empty
    numeric = (normalize_font_variant_numeric(
        " ".join(numeric_words)) if numeric_words
        else "normal")
    ligatures = (normalize_font_variant_ligatures(
        " ".join(ligature_words)) if ligature_words
        else "normal")
    east_asian = (normalize_font_variant_east_asian(
        " ".join(east_asian_words)) if east_asian_words
        else "normal")
    if not numeric or not ligatures or not east_asian:
        return empty
    return (caps or "normal", numeric, ligatures,
            position or "normal", east_asian,
            alternates or "normal")


def _font_variant_declarations(declarations: str) -> list:
    """The font-variant declarations one declaration
    block states, as [(longhand, value, important)]
    with at most one entry per longhand — the
    ``font-variant`` shorthand expanded to the caps,
    numeric, ligature, position, east-asian, and
    alternates longhands it resets together, read
    in declaration order, so a later shorthand
    overrides an earlier longhand and a later
    longhand overrides the shorthand's component
    beside it, an ``!important`` declaration winning
    wherever it sits and an unread value stating
    nothing. The same reading serves an inline style
    and a stylesheet rule's block, so the cascade
    between shorthand and longhands is the browser's
    in both."""
    winners: dict = {}
    for position, declaration in enumerate(
            declarations[:8192].split(";")):
        name, sep, value = declaration.partition(":")
        if not sep:
            continue
        name = name.strip().lower()
        if name not in ("font-variant",
                        "font-variant-caps",
                        "font-variant-numeric",
                        "font-variant-ligatures",
                        "font-variant-position",
                        "font-variant-east-asian",
                        "font-variant-alternates"):
            continue
        value = value.strip()
        important = value.lower().endswith("!important")
        if important:
            value = value[:-len("!important")].strip()
        if name != "font-variant-alternates":
            # The alternates names keep their stated
            # case (a feature-value name is
            # case-sensitive); every other value here
            # is keywords only, read lowercase.
            value = value.lower()
        if name == "font-variant":
            (caps, numeric, ligatures, variant_position,
             east_asian, alternates) = \
                _font_variant_shorthand_sextuple(value)
            stated = (("font-variant-caps", caps),
                      ("font-variant-numeric", numeric),
                      ("font-variant-ligatures",
                       ligatures),
                      ("font-variant-position",
                       variant_position),
                      ("font-variant-east-asian",
                       east_asian),
                      ("font-variant-alternates",
                       alternates)) if caps else ()
        elif name == "font-variant-caps":
            stated = ((name, _FONT_VARIANT_CAPS.get(
                value, "")),)
        elif name == "font-variant-numeric":
            stated = ((name, normalize_font_variant_numeric(
                value)),)
        elif name == "font-variant-ligatures":
            stated = ((name,
                       normalize_font_variant_ligatures(
                           value)),)
        elif name == "font-variant-position":
            stated = ((name,
                       normalize_font_variant_position(
                           value)),)
        elif name == "font-variant-east-asian":
            stated = ((name,
                       normalize_font_variant_east_asian(
                           value)),)
        else:
            stated = ((name,
                       normalize_font_variant_alternates(
                           value)),)
        for prop, reduced in stated:
            if not reduced:
                continue
            held = winners.get(prop)
            if held is None or (important, position) > \
                    (held[1], held[2]):
                winners[prop] = (reduced, important,
                                 position)
    return [(prop, value, important)
            for prop, (value, important, _position) in
            sorted(winners.items(),
                   key=lambda item: item[1][2])]


def _stated_font_variant_numeric(emphasis: frozenset) -> str:
    """The numeric setting an emphasis set carries, or
    "". Extraction states at most one; a hand-built
    set carrying several or an unusable setting keeps
    only the first usable one in sorted order,
    re-checked here so only an allowlisted setting
    can ride."""
    settings = sorted(
        setting for entry in emphasis
        if isinstance(entry, str)
        and entry.startswith(_NUMERIC_PREFIX)
        for setting in [normalize_font_variant_numeric(
            entry[len(_NUMERIC_PREFIX):])]
        if setting and setting != "normal")
    return settings[0] if settings else ""


def _with_font_variant_numeric(emphasis: frozenset,
                               numeric: str) -> frozenset:
    """``emphasis`` with its numeric setting replaced
    by a stated one ("" keeps the carried setting,
    until a nested element states its own —
    ``normal`` the stated reset back to the usual
    figures, riding as no word)."""
    reduced = normalize_font_variant_numeric(numeric)
    if not reduced:
        return emphasis
    result = frozenset(
        entry for entry in emphasis
        if not (isinstance(entry, str)
                and entry.startswith(_NUMERIC_PREFIX)))
    if reduced != "normal":
        result = result | {f"{_NUMERIC_PREFIX}{reduced}"}
    return result


def _stated_font_variant_ligatures(
        emphasis: frozenset) -> str:
    """The ligature setting an emphasis set carries,
    or "". Extraction states at most one; a
    hand-built set carrying several or an unusable
    setting keeps only the first usable one in sorted
    order, re-checked here so only an allowlisted
    setting can ride — ``none`` among them, since
    every ligature off is a showing of its own."""
    settings = sorted(
        setting for entry in emphasis
        if isinstance(entry, str)
        and entry.startswith(_LIGATURES_PREFIX)
        for setting in [normalize_font_variant_ligatures(
            entry[len(_LIGATURES_PREFIX):])]
        if setting and setting != "normal")
    return settings[0] if settings else ""


def _with_font_variant_ligatures(emphasis: frozenset,
                                 ligatures: str) -> frozenset:
    """``emphasis`` with its ligature setting replaced
    by a stated one ("" keeps the carried setting,
    until a nested element states its own —
    ``normal`` the stated reset back to the usual
    joining, riding as no word; ``none`` every
    ligature off, riding as stated)."""
    reduced = normalize_font_variant_ligatures(ligatures)
    if not reduced:
        return emphasis
    result = frozenset(
        entry for entry in emphasis
        if not (isinstance(entry, str)
                and entry.startswith(_LIGATURES_PREFIX)))
    if reduced != "normal":
        result = result | {f"{_LIGATURES_PREFIX}{reduced}"}
    return result


def _stated_font_variant_position(
        emphasis: frozenset) -> str:
    """The variant position an emphasis set carries,
    or "". Extraction states at most one; a
    hand-built set carrying several or an unusable
    position keeps only the first usable one in
    sorted order, re-checked here so only an
    allowlisted position can ride."""
    positions = sorted(
        position for entry in emphasis
        if isinstance(entry, str)
        and entry.startswith(_VARIANT_POSITION_PREFIX)
        for position in [normalize_font_variant_position(
            entry[len(_VARIANT_POSITION_PREFIX):])]
        if position and position != "normal")
    return positions[0] if positions else ""


def _with_font_variant_position(emphasis: frozenset,
                                position: str) -> frozenset:
    """``emphasis`` with its variant position replaced
    by a stated one ("" keeps the carried position,
    until a nested element states its own —
    ``normal`` the stated reset back to the usual
    baseline, riding as no word)."""
    reduced = normalize_font_variant_position(position)
    if not reduced:
        return emphasis
    result = frozenset(
        entry for entry in emphasis
        if not (isinstance(entry, str)
                and entry.startswith(
                    _VARIANT_POSITION_PREFIX)))
    if reduced != "normal":
        result = result | {
            f"{_VARIANT_POSITION_PREFIX}{reduced}"}
    return result


def _stated_font_variant_east_asian(
        emphasis: frozenset) -> str:
    """The east-asian setting an emphasis set carries,
    or "". Extraction states at most one; a
    hand-built set carrying several or an unusable
    setting keeps only the first usable one in
    sorted order, re-checked here so only an
    allowlisted setting can ride."""
    settings = sorted(
        setting for entry in emphasis
        if isinstance(entry, str)
        and entry.startswith(_EAST_ASIAN_PREFIX)
        for setting in [
            normalize_font_variant_east_asian(
                entry[len(_EAST_ASIAN_PREFIX):])]
        if setting and setting != "normal")
    return settings[0] if settings else ""


def _with_font_variant_east_asian(emphasis: frozenset,
                                  east_asian: str
                                  ) -> frozenset:
    """``emphasis`` with its east-asian setting
    replaced by a stated one ("" keeps the carried
    setting, until a nested element states its own
    — ``normal`` the stated reset back to the usual
    forms, riding as no word)."""
    reduced = normalize_font_variant_east_asian(east_asian)
    if not reduced:
        return emphasis
    result = frozenset(
        entry for entry in emphasis
        if not (isinstance(entry, str)
                and entry.startswith(
                    _EAST_ASIAN_PREFIX)))
    if reduced != "normal":
        result = result | {
            f"{_EAST_ASIAN_PREFIX}{reduced}"}
    return result


def _stated_font_variant_alternates(
        emphasis: frozenset) -> str:
    """The alternates setting an emphasis set
    carries, or "". Extraction states at most one;
    a hand-built set carrying several or an
    unusable setting keeps only the first usable
    one in sorted order, re-checked here so only
    an allowlisted setting can ride."""
    settings = sorted(
        setting for entry in emphasis
        if isinstance(entry, str)
        and entry.startswith(_ALTERNATES_PREFIX)
        for setting in [
            normalize_font_variant_alternates(
                entry[len(_ALTERNATES_PREFIX):])]
        if setting and setting != "normal")
    return settings[0] if settings else ""


def _with_font_variant_alternates(emphasis: frozenset,
                                  alternates: str
                                  ) -> frozenset:
    """``emphasis`` with its alternates setting
    replaced by a stated one ("" keeps the carried
    setting, until a nested element states its own
    — ``normal`` the stated reset back to the usual
    forms, riding as no word)."""
    reduced = normalize_font_variant_alternates(
        alternates)
    if not reduced:
        return emphasis
    result = frozenset(
        entry for entry in emphasis
        if not (isinstance(entry, str)
                and entry.startswith(
                    _ALTERNATES_PREFIX)))
    if reduced != "normal":
        result = result | {
            f"{_ALTERNATES_PREFIX}{reduced}"}
    return result


def _stated_font_kerning(emphasis: frozenset) -> str:
    """The kerning setting an emphasis set carries,
    or "". Extraction states at most one; a
    hand-built set carrying several or an unusable
    setting keeps only the first usable one in
    sorted order, re-checked here so only an
    allowlisted setting can ride — ``none`` among
    them, since kerning stated off is a showing of
    its own."""
    settings = sorted(
        setting for entry in emphasis
        if isinstance(entry, str)
        and entry.startswith(_KERNING_PREFIX)
        for setting in [normalize_font_kerning(
            entry[len(_KERNING_PREFIX):])]
        if setting and setting != "auto")
    return settings[0] if settings else ""


def _with_font_kerning(emphasis: frozenset,
                       kerning: str) -> frozenset:
    """``emphasis`` with its kerning setting replaced
    by a stated one ("" keeps the carried setting,
    until a nested element states its own —
    ``auto`` the stated reset back to the usual
    setting, riding as no word; ``normal``/``none``
    riding as stated)."""
    reduced = normalize_font_kerning(kerning)
    if not reduced:
        return emphasis
    result = frozenset(
        entry for entry in emphasis
        if not (isinstance(entry, str)
                and entry.startswith(_KERNING_PREFIX)))
    if reduced != "auto":
        result = result | {f"{_KERNING_PREFIX}{reduced}"}
    return result


def _stated_text_justify(emphasis: frozenset) -> str:
    """The text-justify setting an emphasis set
    carries, or "". Extraction states at most one;
    a hand-built set carrying several or an
    unusable setting keeps only the first usable
    one in sorted order, re-checked here so only an
    allowlisted setting can ride — ``none`` among
    them, since spreading stated off is a showing
    of its own."""
    settings = sorted(
        setting for entry in emphasis
        if isinstance(entry, str)
        and entry.startswith(_TEXT_JUSTIFY_PREFIX)
        for setting in [normalize_text_justify(
            entry[len(_TEXT_JUSTIFY_PREFIX):])]
        if setting and setting != "auto")
    return settings[0] if settings else ""


def _with_text_justify(emphasis: frozenset,
                       justify: str) -> frozenset:
    """``emphasis`` with its text-justify setting
    replaced by a stated one ("" keeps the carried
    setting, until a nested element states its own
    — ``auto`` (or ``initial``) the stated reset
    back to the usual spreading, riding as no word;
    ``inter-word``/``inter-character``/``none``
    riding as stated)."""
    reduced = normalize_text_justify(justify)
    if not reduced:
        return emphasis
    result = frozenset(
        entry for entry in emphasis
        if not (isinstance(entry, str)
                and entry.startswith(
                    _TEXT_JUSTIFY_PREFIX)))
    if reduced != "auto":
        result = result | {
            f"{_TEXT_JUSTIFY_PREFIX}{reduced}"}
    return result


def _stated_line_break(emphasis: frozenset) -> str:
    """The line-break setting an emphasis set
    carries, or "". Extraction states at most one;
    a hand-built set carrying several or an
    unusable setting keeps only the first usable
    one in sorted order, re-checked here so only an
    allowlisted setting can ride — ``normal`` among
    them, since the usual rules stated against an
    enclosing loose or strict passage are a showing
    of their own."""
    settings = sorted(
        setting for entry in emphasis
        if isinstance(entry, str)
        and entry.startswith(_LINE_BREAK_PREFIX)
        for setting in [normalize_line_break(
            entry[len(_LINE_BREAK_PREFIX):])]
        if setting and setting != "auto")
    return settings[0] if settings else ""


def _with_line_break(emphasis: frozenset,
                     breaking: str) -> frozenset:
    """``emphasis`` with its line-break setting
    replaced by a stated one ("" keeps the carried
    setting, until a nested element states its own
    — ``auto`` (or ``initial``) the stated reset
    back to the usual breaking, riding as no word;
    ``loose``/``normal``/``strict``/``anywhere``
    riding as stated)."""
    reduced = normalize_line_break(breaking)
    if not reduced:
        return emphasis
    result = frozenset(
        entry for entry in emphasis
        if not (isinstance(entry, str)
                and entry.startswith(
                    _LINE_BREAK_PREFIX)))
    if reduced != "auto":
        result = result | {
            f"{_LINE_BREAK_PREFIX}{reduced}"}
    return result


def _stated_hanging_punctuation(
        emphasis: frozenset) -> str:
    """The hanging-punctuation setting an emphasis
    set carries, or "". Extraction states at most
    one; a hand-built set carrying several or an
    unusable setting keeps only the first usable
    one in sorted order, re-checked here so only an
    allowlisted combination can ride."""
    settings = sorted(
        setting for entry in emphasis
        if isinstance(entry, str)
        and entry.startswith(
            _HANGING_PUNCTUATION_PREFIX)
        for setting in [normalize_hanging_punctuation(
            entry[len(_HANGING_PUNCTUATION_PREFIX):])]
        if setting and setting != "none")
    return settings[0] if settings else ""


def _with_hanging_punctuation(
        emphasis: frozenset, hanging: str) -> frozenset:
    """``emphasis`` with its hanging-punctuation
    setting replaced by a stated one ("" keeps the
    carried setting, until a nested element states
    its own — ``none`` (or ``initial``) the stated
    reset back to the usual margins, riding as no
    word; a canonical combination of ``first``,
    ``allow-end``/``force-end``, and ``last`` riding
    as stated)."""
    reduced = normalize_hanging_punctuation(hanging)
    if not reduced:
        return emphasis
    result = frozenset(
        entry for entry in emphasis
        if not (isinstance(entry, str)
                and entry.startswith(
                    _HANGING_PUNCTUATION_PREFIX)))
    if reduced != "none":
        result = result | {
            f"{_HANGING_PUNCTUATION_PREFIX}{reduced}"}
    return result


def _stated_font_synthesis(
        emphasis: frozenset) -> str:
    """The font-synthesis setting an emphasis set
    carries, or "". Extraction states at most one;
    a hand-built set carrying several or an
    unusable setting keeps only the first usable
    one in sorted order, re-checked here so only an
    allowlisted combination can ride."""
    settings = sorted(
        setting for entry in emphasis
        if isinstance(entry, str)
        and entry.startswith(_FONT_SYNTHESIS_PREFIX)
        for setting in [normalize_font_synthesis(
            entry[len(_FONT_SYNTHESIS_PREFIX):])]
        if setting and setting != "weight style")
    return settings[0] if settings else ""


def _with_font_synthesis(
        emphasis: frozenset, synthesis: str) -> frozenset:
    """``emphasis`` with its font-synthesis
    setting replaced by a stated one ("" keeps the
    carried setting, until a nested element states
    its own — ``weight style`` (or ``initial``) the
    stated reset back to the usual faking, riding
    as no word; ``none`` or a canonical combination
    of ``weight``/``style``/``small-caps`` riding
    as stated)."""
    reduced = normalize_font_synthesis(synthesis)
    if not reduced:
        return emphasis
    result = frozenset(
        entry for entry in emphasis
        if not (isinstance(entry, str)
                and entry.startswith(
                    _FONT_SYNTHESIS_PREFIX)))
    if reduced != "weight style":
        result = result | {
            f"{_FONT_SYNTHESIS_PREFIX}{reduced}"}
    return result


def _stated_text_wrap(emphasis: frozenset) -> str:
    """The text-wrap setting an emphasis set
    carries, or "". Extraction states at most
    one; a hand-built set carrying several or an
    unusable setting keeps only the first usable
    one in sorted order, re-checked here so only
    an allowlisted setting can ride."""
    settings = sorted(
        setting for entry in emphasis
        if isinstance(entry, str)
        and entry.startswith(_TEXT_WRAP_PREFIX)
        for setting in [normalize_text_wrap(
            entry[len(_TEXT_WRAP_PREFIX):])]
        if setting and setting != "wrap")
    return settings[0] if settings else ""


def _text_wrap_pair(setting: str) -> tuple:
    """The (mode, style) pair one canonical
    setting names; no setting is the initial
    pair, ``wrap`` with ``auto``."""
    if setting == "nowrap":
        return ("nowrap", "auto")
    if setting in ("balance", "pretty", "stable"):
        return ("wrap", setting)
    if setting.startswith("nowrap-"):
        return ("nowrap", setting[len("nowrap-"):])
    return ("wrap", "auto")


def _with_text_wrap(
        emphasis: frozenset, mode: str = "",
        style: str = "") -> frozenset:
    """``emphasis`` with its text-wrap mode
    and/or style replaced by stated ones ("" for
    a component keeps the carried one, until a
    nested element states its own — ``wrap``
    with ``auto`` the stated reset back to the
    usual wrapping, riding as no word;
    ``nowrap``/``balance``/``pretty``/``stable``
    and a no-wrap mode carrying a stated style
    riding as stated)."""
    if mode not in ("wrap", "nowrap"):
        mode = ""
    if style not in ("auto", "balance", "pretty",
                     "stable"):
        style = ""
    if not mode and not style:
        return emphasis
    carried_mode, carried_style = _text_wrap_pair(
        _stated_text_wrap(emphasis))
    mode = mode or carried_mode
    style = style or carried_style
    if mode == "wrap" and style == "auto":
        setting = ""
    elif style == "auto":
        setting = "nowrap"
    elif mode == "wrap":
        setting = style
    else:
        setting = f"nowrap-{style}"
    result = frozenset(
        entry for entry in emphasis
        if not (isinstance(entry, str)
                and entry.startswith(
                    _TEXT_WRAP_PREFIX)))
    if setting:
        result = result | {
            f"{_TEXT_WRAP_PREFIX}{setting}"}
    return result


def _stated_font_optical_sizing(
        emphasis: frozenset) -> str:
    """The font-optical-sizing setting an
    emphasis set carries, or "". Extraction
    states at most one; a hand-built set carrying
    several or an unusable setting keeps only the
    first usable one in sorted order, re-checked
    here so only an allowlisted setting can
    ride."""
    settings = sorted(
        setting for entry in emphasis
        if isinstance(entry, str)
        and entry.startswith(
            _FONT_OPTICAL_SIZING_PREFIX)
        for setting in [
            normalize_font_optical_sizing(
                entry[len(
                    _FONT_OPTICAL_SIZING_PREFIX):])]
        if setting)
    return settings[0] if settings else ""


def _with_font_optical_sizing(
        emphasis: frozenset,
        optical_sizing: str) -> frozenset:
    """``emphasis`` with its font-optical-sizing
    setting replaced by a stated one ("" keeps
    the carried setting, until a nested element
    states its own — ``auto`` (or ``initial``,
    the same setting) and ``none`` each riding
    as stated, so a passage stated back to
    ``auto`` inside one stated ``none`` keeps
    its own showing)."""
    reduced = normalize_font_optical_sizing(
        optical_sizing)
    if not reduced:
        return emphasis
    result = frozenset(
        entry for entry in emphasis
        if not (isinstance(entry, str)
                and entry.startswith(
                    _FONT_OPTICAL_SIZING_PREFIX)))
    return result | {
        f"{_FONT_OPTICAL_SIZING_PREFIX}{reduced}"}


def _stated_font_variant_emoji(
        emphasis: frozenset) -> str:
    """The font-variant-emoji setting an emphasis
    set carries, or "". Extraction states at most
    one; a hand-built set carrying several or an
    unusable setting keeps only the first usable
    one in sorted order, re-checked here so only
    an allowlisted setting can ride."""
    settings = sorted(
        setting for entry in emphasis
        if isinstance(entry, str)
        and entry.startswith(
            _FONT_VARIANT_EMOJI_PREFIX)
        for setting in [
            normalize_font_variant_emoji(
                entry[len(
                    _FONT_VARIANT_EMOJI_PREFIX):])]
        if setting)
    return settings[0] if settings else ""


def _with_font_variant_emoji(
        emphasis: frozenset, emoji: str) -> frozenset:
    """``emphasis`` with its font-variant-emoji
    setting replaced by a stated one ("" keeps
    the carried setting, until a nested element
    states its own — ``normal`` (or ``initial``,
    the same setting), ``text``, ``emoji``, and
    ``unicode`` each riding as stated, so a
    passage stated back to ``normal`` inside one
    stated ``text`` keeps its own showing)."""
    reduced = normalize_font_variant_emoji(emoji)
    if not reduced:
        return emphasis
    result = frozenset(
        entry for entry in emphasis
        if not (isinstance(entry, str)
                and entry.startswith(
                    _FONT_VARIANT_EMOJI_PREFIX)))
    return result | {
        f"{_FONT_VARIANT_EMOJI_PREFIX}{reduced}"}


def _stated_text_rendering(
        emphasis: frozenset) -> str:
    """The text-rendering setting an emphasis
    set carries, or "". Extraction states at most
    one; a hand-built set carrying several or an
    unusable setting keeps only the first usable
    one in sorted order, re-checked here so only
    an allowlisted setting, in canonical
    camelCase, can ride."""
    settings = sorted(
        setting for entry in emphasis
        if isinstance(entry, str)
        and entry.startswith(
            _TEXT_RENDERING_PREFIX)
        for setting in [
            normalize_text_rendering(
                entry[len(
                    _TEXT_RENDERING_PREFIX):])]
        if setting)
    return settings[0] if settings else ""


def _with_text_rendering(
        emphasis: frozenset, rendering: str) -> frozenset:
    """``emphasis`` with its text-rendering
    setting replaced by a stated one ("" keeps
    the carried setting, until a nested element
    states its own — ``auto``, the explicit
    reset, and each other setting riding as
    stated in canonical camelCase, so a passage
    stated back to ``auto`` inside one stated
    ``optimizeLegibility`` keeps its own
    showing)."""
    reduced = normalize_text_rendering(rendering)
    if not reduced:
        return emphasis
    result = frozenset(
        entry for entry in emphasis
        if not (isinstance(entry, str)
                and entry.startswith(
                    _TEXT_RENDERING_PREFIX)))
    return result | {
        f"{_TEXT_RENDERING_PREFIX}{reduced}"}


def _stated_ruby_position(
        emphasis: frozenset) -> str:
    """The ruby position an emphasis set carries,
    or "". Extraction states at most one; a
    hand-built set carrying several or an
    unusable position keeps only the first usable
    one in sorted order, re-checked here so only
    an allowlisted position can ride. The initial
    ``over`` is no position at all here: it rides
    unstated."""
    positions = sorted(
        position for entry in emphasis
        if isinstance(entry, str)
        and entry.startswith(_RUBY_POSITION_PREFIX)
        for position in [normalize_ruby_position(
            entry[len(_RUBY_POSITION_PREFIX):])]
        if position and position != "over")
    return positions[0] if positions else ""


def _with_ruby_position(
        emphasis: frozenset, position: str) -> frozenset:
    """``emphasis`` with its ruby position
    replaced by a stated one ("" keeps the
    carried position, until a nested element
    states its own — ``over`` alone, the initial
    position a stated ``initial`` also states,
    the stated reset back over the base, riding
    as no entry, and each other position riding
    as stated in canonical order, so an
    annotation stated back over its base inside
    one stated ``under`` keeps its own
    showing)."""
    reduced = normalize_ruby_position(position)
    if not reduced:
        return emphasis
    result = frozenset(
        entry for entry in emphasis
        if not (isinstance(entry, str)
                and entry.startswith(
                    _RUBY_POSITION_PREFIX)))
    if reduced != "over":
        result = result | {
            f"{_RUBY_POSITION_PREFIX}{reduced}"}
    return result


def _stated_ruby_align(
        emphasis: frozenset) -> str:
    """The ruby alignment an emphasis set
    carries, or "". Extraction states at most
    one; a hand-built set carrying several or an
    unusable alignment keeps only the first
    usable one in sorted order, re-checked here
    so only an allowlisted alignment can ride.
    The initial ``space-around`` is no alignment
    at all here: it rides unstated."""
    alignments = sorted(
        alignment for entry in emphasis
        if isinstance(entry, str)
        and entry.startswith(_RUBY_ALIGN_PREFIX)
        for alignment in [normalize_ruby_align(
            entry[len(_RUBY_ALIGN_PREFIX):])]
        if alignment and alignment != "space-around")
    return alignments[0] if alignments else ""


def _with_ruby_align(
        emphasis: frozenset, alignment: str) -> frozenset:
    """``emphasis`` with its ruby alignment
    replaced by a stated one ("" keeps the
    carried alignment, until a nested element
    states its own — ``space-around``, the
    initial alignment a stated ``initial`` also
    states, the stated reset back to the usual
    spacing around the annotation, riding as
    no entry, and each other alignment riding
    as stated, so an annotation stated back to
    ``space-around`` inside one stated
    ``center`` keeps its own showing)."""
    reduced = normalize_ruby_align(alignment)
    if not reduced:
        return emphasis
    result = frozenset(
        entry for entry in emphasis
        if not (isinstance(entry, str)
                and entry.startswith(
                    _RUBY_ALIGN_PREFIX)))
    if reduced != "space-around":
        result = result | {
            f"{_RUBY_ALIGN_PREFIX}{reduced}"}
    return result


def _stated_tab_size(
        emphasis: frozenset) -> str:
    """The tab size an emphasis set carries, or
    "". Extraction states at most one; a
    hand-built set carrying several or an
    unusable size keeps only the first usable
    one in sorted order, re-checked here so
    only a canonical bounded size can ride. The
    initial ``8`` is no size at all here: it
    rides unstated."""
    sizes = sorted(
        size for entry in emphasis
        if isinstance(entry, str)
        and entry.startswith(_TAB_SIZE_PREFIX)
        for size in [normalize_tab_size(
            entry[len(_TAB_SIZE_PREFIX):])]
        if size and size != "8")
    return sizes[0] if sizes else ""


def _with_tab_size(
        emphasis: frozenset, size: str) -> frozenset:
    """``emphasis`` with its tab size replaced
    by a stated one ("" keeps the carried size,
    until a nested element states its own —
    ``8``, the initial size a stated ``normal``/
    ``initial`` also states, the stated reset
    back to the usual tab width, riding as no
    entry, and each other size riding as
    stated, so a passage stated back to ``8``
    inside one stated ``4`` keeps its own
    showing)."""
    reduced = normalize_tab_size(size)
    if not reduced:
        return emphasis
    result = frozenset(
        entry for entry in emphasis
        if not (isinstance(entry, str)
                and entry.startswith(
                    _TAB_SIZE_PREFIX)))
    if reduced != "8":
        result = result | {
            f"{_TAB_SIZE_PREFIX}{reduced}"}
    return result


def _stated_caption_side(
        emphasis: frozenset) -> str:
    """The caption side an emphasis set carries,
    or "". Extraction states at most one; a
    hand-built set carrying several or an
    unusable side keeps only the first usable
    one in sorted order, re-checked here so
    only an allowlisted side can ride. The
    initial ``top`` is no side at all here: it
    rides unstated."""
    sides = sorted(
        side for entry in emphasis
        if isinstance(entry, str)
        and entry.startswith(_CAPTION_SIDE_PREFIX)
        for side in [normalize_caption_side(
            entry[len(_CAPTION_SIDE_PREFIX):])]
        if side and side != "top")
    return sides[0] if sides else ""


def _with_caption_side(
        emphasis: frozenset, side: str) -> frozenset:
    """``emphasis`` with its caption side
    replaced by a stated one ("" keeps the
    carried side, until a nested element states
    its own — ``top``, the initial side a stated
    ``initial`` also states, the stated reset
    back above the table, riding as no entry,
    and ``bottom`` riding as stated, so a
    caption stated back to ``top`` inside a
    table stated ``bottom`` keeps its own
    showing)."""
    reduced = normalize_caption_side(side)
    if not reduced:
        return emphasis
    result = frozenset(
        entry for entry in emphasis
        if not (isinstance(entry, str)
                and entry.startswith(
                    _CAPTION_SIDE_PREFIX)))
    if reduced != "top":
        result = result | {
            f"{_CAPTION_SIDE_PREFIX}{reduced}"}
    return result


def _stated_empty_cells(
        emphasis: frozenset) -> str:
    """The empty-cells value an emphasis set
    carries, or "". Extraction states at most
    one; a hand-built set carrying several or
    an unusable value keeps only the first
    usable one in sorted order, re-checked
    here so only an allowlisted value can
    ride. The initial ``show`` is no value at
    all here: it rides unstated."""
    values = sorted(
        value for entry in emphasis
        if isinstance(entry, str)
        and entry.startswith(_EMPTY_CELLS_PREFIX)
        for value in [normalize_empty_cells(
            entry[len(_EMPTY_CELLS_PREFIX):])]
        if value and value != "show")
    return values[0] if values else ""


def _with_empty_cells(
        emphasis: frozenset, value: str) -> frozenset:
    """``emphasis`` with its empty-cells value
    replaced by a stated one ("" keeps the
    carried value, until a nested element
    states its own — ``show``, the initial
    value a stated ``initial`` also states, the
    stated reset back to shown, riding as no
    entry, and ``hide`` riding as stated, so a
    cell stated back to ``show`` inside a table
    stated ``hide`` keeps its own showing)."""
    reduced = normalize_empty_cells(value)
    if not reduced:
        return emphasis
    result = frozenset(
        entry for entry in emphasis
        if not (isinstance(entry, str)
                and entry.startswith(
                    _EMPTY_CELLS_PREFIX)))
    if reduced != "show":
        result = result | {
            f"{_EMPTY_CELLS_PREFIX}{reduced}"}
    return result


def _stated_border_collapse(
        emphasis: frozenset) -> str:
    """The border-collapse value an emphasis
    set carries, or "". Extraction states at
    most one; a hand-built set carrying
    several or an unusable value keeps only
    the first usable one in sorted order,
    re-checked here so only an allowlisted
    value can ride. The initial ``separate``
    is no value at all here: it rides
    unstated."""
    values = sorted(
        value for entry in emphasis
        if isinstance(entry, str)
        and entry.startswith(
            _BORDER_COLLAPSE_PREFIX)
        for value in [normalize_border_collapse(
            entry[len(_BORDER_COLLAPSE_PREFIX):])]
        if value and value != "separate")
    return values[0] if values else ""


def _with_border_collapse(
        emphasis: frozenset, value: str) -> frozenset:
    """``emphasis`` with its border-collapse
    value replaced by a stated one (""
    keeps the carried value, until a nested
    element states its own — ``separate``,
    the initial value a stated ``initial``
    also states, the stated reset back to
    kept apart, riding as no entry, and
    ``collapse`` riding as stated, so a cell
    stated back to ``separate`` inside a
    table stated ``collapse`` keeps its own
    apartness)."""
    reduced = normalize_border_collapse(value)
    if not reduced:
        return emphasis
    result = frozenset(
        entry for entry in emphasis
        if not (isinstance(entry, str)
                and entry.startswith(
                    _BORDER_COLLAPSE_PREFIX)))
    if reduced != "separate":
        result = result | {
            f"{_BORDER_COLLAPSE_PREFIX}{reduced}"}
    return result


def _stated_table_layout(
        emphasis: frozenset) -> str:
    """The table-layout value an emphasis set
    carries, or "". Extraction states at most
    one; a hand-built set carrying several or
    an unusable value keeps only the first
    usable one in sorted order, re-checked
    here so only an allowlisted value can
    ride. The initial ``auto`` is no value at
    all here: it rides unstated."""
    values = sorted(
        value for entry in emphasis
        if isinstance(entry, str)
        and entry.startswith(
            _TABLE_LAYOUT_PREFIX)
        for value in [normalize_table_layout(
            entry[len(_TABLE_LAYOUT_PREFIX):])]
        if value and value != "auto")
    return values[0] if values else ""


def _with_table_layout(
        emphasis: frozenset, value: str) -> frozenset:
    """``emphasis`` with its table-layout
    value replaced by a stated one (""
    keeps the carried value, until a nested
    element states its own — ``auto``, the
    initial value a stated ``initial`` also
    states, the stated reset back to sizing
    by the cells' contents, riding as no
    entry, and ``fixed`` riding as stated, so
    a passage stated back to ``auto`` inside
    a table stated ``fixed`` keeps its own
    sizing)."""
    reduced = normalize_table_layout(value)
    if not reduced:
        return emphasis
    result = frozenset(
        entry for entry in emphasis
        if not (isinstance(entry, str)
                and entry.startswith(
                    _TABLE_LAYOUT_PREFIX)))
    if reduced != "auto":
        result = result | {
            f"{_TABLE_LAYOUT_PREFIX}{reduced}"}
    return result


def _stated_border_spacing(
        emphasis: frozenset) -> str:
    """The border spacing an emphasis set
    carries, or "". Extraction states at
    most one; a hand-built set carrying
    several or an unusable value keeps only
    the first usable one in sorted order,
    re-checked here so only a canonical
    bounded spacing can ride. The initial
    ``0`` is no value at all here: it rides
    unstated."""
    values = sorted(
        value for entry in emphasis
        if isinstance(entry, str)
        and entry.startswith(
            _BORDER_SPACING_PREFIX)
        for value in [normalize_border_spacing(
            entry[len(_BORDER_SPACING_PREFIX):])]
        if value and value != "0")
    return values[0] if values else ""


def _with_border_spacing(
        emphasis: frozenset, value: str) -> frozenset:
    """``emphasis`` with its border spacing
    replaced by a stated one ("" keeps the
    carried value, until a nested element
    states its own — ``0``, the initial
    value a stated ``initial`` also states,
    the stated reset back to no spacing,
    riding as no entry, and a stated spacing
    riding as stated, so a cell stated back
    to ``0`` inside a table stated with
    spacing keeps its own closeness)."""
    reduced = normalize_border_spacing(value)
    if not reduced:
        return emphasis
    result = frozenset(
        entry for entry in emphasis
        if not (isinstance(entry, str)
                and entry.startswith(
                    _BORDER_SPACING_PREFIX)))
    if reduced != "0":
        result = result | {
            f"{_BORDER_SPACING_PREFIX}{reduced}"}
    return result


def _stated_list_style_position(
        emphasis: frozenset) -> str:
    """The list-style-position value an
    emphasis set carries, or "". Extraction
    states at most one; a hand-built set
    carrying several or an unusable value
    keeps only the first usable one in sorted
    order, re-checked here so only an
    allowlisted value can ride. The initial
    ``outside`` is no value at all here: it
    rides unstated."""
    values = sorted(
        value for entry in emphasis
        if isinstance(entry, str)
        and entry.startswith(
            _LIST_STYLE_POSITION_PREFIX)
        for value in [
            normalize_list_style_position(
                entry[
                    len(_LIST_STYLE_POSITION_PREFIX):])]
        if value and value != "outside")
    return values[0] if values else ""


def _with_list_style_position(
        emphasis: frozenset, value: str) -> frozenset:
    """``emphasis`` with its
    list-style-position value replaced by a
    stated one ("" keeps the carried value,
    until a nested element states its own —
    ``outside``, the initial value a stated
    ``initial`` also states, the stated reset
    back to the hanging marker, riding as no
    entry, and ``inside`` riding as stated,
    so an item stated back to ``outside``
    inside a list stated ``inside`` keeps its
    own hanging marker)."""
    reduced = normalize_list_style_position(value)
    if not reduced:
        return emphasis
    result = frozenset(
        entry for entry in emphasis
        if not (isinstance(entry, str)
                and entry.startswith(
                    _LIST_STYLE_POSITION_PREFIX)))
    if reduced != "outside":
        result = result | {
            f"{_LIST_STYLE_POSITION_PREFIX}{reduced}"}
    return result

def _stated_text_overflow(
        emphasis: frozenset) -> str:
    """The text-overflow value an emphasis
    set carries, or "". Extraction states
    at most one; a hand-built set carrying
    several or an unusable value keeps
    only the first usable one in sorted
    order, re-checked here so only an
    allowlisted value can ride. The
    initial ``clip`` is no value at all
    here: it rides unstated."""
    values = sorted(
        value for entry in emphasis
        if isinstance(entry, str)
        and entry.startswith(
            _TEXT_OVERFLOW_PREFIX)
        for value in [
            normalize_text_overflow(
                entry[len(_TEXT_OVERFLOW_PREFIX):])]
        if value and value != "clip")
    return values[0] if values else ""


def _with_text_overflow(
        emphasis: frozenset, value: str) -> frozenset:
    """``emphasis`` with its text-overflow
    value replaced by a stated one (""
    keeps the carried value, until a
    nested element states its own —
    ``clip``, the initial value a stated
    ``initial`` also states, the stated
    reset back to cutting overflowing text
    plain, riding as no entry, and
    ``ellipsis`` riding as stated, so a
    passage stated back to ``clip`` inside
    a container stated ``ellipsis`` keeps
    its own plain cut)."""
    reduced = normalize_text_overflow(value)
    if not reduced:
        return emphasis
    result = frozenset(
        entry for entry in emphasis
        if not (isinstance(entry, str)
                and entry.startswith(
                    _TEXT_OVERFLOW_PREFIX)))
    if reduced != "clip":
        result = result | {
            f"{_TEXT_OVERFLOW_PREFIX}{reduced}"}
    return result


def _stated_font_size_adjust(
        emphasis: frozenset) -> str:
    """The font-size-adjust value an
    emphasis set carries, or "". Extraction
    states at most one; a hand-built set
    carrying several or an unusable value
    keeps only the first usable one in
    sorted order, re-checked here so only a
    canonical bounded value can ride. The
    initial ``none`` is no value at all
    here: it rides unstated."""
    values = sorted(
        value for entry in emphasis
        if isinstance(entry, str)
        and entry.startswith(
            _FONT_SIZE_ADJUST_PREFIX)
        for value in [
            normalize_font_size_adjust(
                entry[len(_FONT_SIZE_ADJUST_PREFIX):])]
        if value and value != "none")
    return values[0] if values else ""


def _with_font_size_adjust(
        emphasis: frozenset, value: str) -> frozenset:
    """``emphasis`` with its
    font-size-adjust value replaced by a
    stated one ("" keeps the enclosing
    value, until a nested element states
    its own — ``none``, the initial value a
    stated ``initial`` also states, the
    stated reset back to no scaling, riding
    as no entry, and a canonical bounded
    number or ``from-font`` riding as
    stated, so a passage stated back to
    ``none`` inside a container stated
    ``0.5`` keeps its own unscaled
    showing)."""
    reduced = normalize_font_size_adjust(value)
    if not reduced:
        return emphasis
    result = frozenset(
        entry for entry in emphasis
        if not (isinstance(entry, str)
                and entry.startswith(
                    _FONT_SIZE_ADJUST_PREFIX)))
    if reduced != "none":
        result = result | {
            f"{_FONT_SIZE_ADJUST_PREFIX}{reduced}"}
    return result

def _stated_text_spacing_trim(
        emphasis: frozenset) -> str:
    """The text-spacing-trim value an
    emphasis set carries, or "".
    Extraction states at most one; a
    hand-built set carrying several or an
    unusable value keeps only the first
    usable one in sorted order, re-checked
    here so only an allowlisted value can
    ride. The initial ``normal`` rides as
    stated, like every other value."""
    values = sorted(
        value for entry in emphasis
        if isinstance(entry, str)
        and entry.startswith(
            _TEXT_SPACING_TRIM_PREFIX)
        for value in [
            normalize_text_spacing_trim(
                entry[len(
                    _TEXT_SPACING_TRIM_PREFIX):])]
        if value)
    return values[0] if values else ""


def _with_text_spacing_trim(
        emphasis: frozenset, value: str) -> frozenset:
    """``emphasis`` with its
    text-spacing-trim value replaced by a
    stated one ("" keeps the enclosing
    value, until a nested element states
    its own — ``normal``, the initial
    value a stated ``initial`` also
    states, and each other allowlisted
    keyword riding as stated, so a
    passage stated back to ``normal``
    inside a container stated ``trim-all``
    keeps its own showing)."""
    reduced = normalize_text_spacing_trim(value)
    if not reduced:
        return emphasis
    result = frozenset(
        entry for entry in emphasis
        if not (isinstance(entry, str)
                and entry.startswith(
                    _TEXT_SPACING_TRIM_PREFIX)))
    return result | {
        f"{_TEXT_SPACING_TRIM_PREFIX}{reduced}"}


def _stated_text_autospace(
        emphasis: frozenset) -> str:
    """The text-autospace value an
    emphasis set carries, or "".
    Extraction states at most one; a
    hand-built set carrying several or an
    unusable value keeps only the first
    usable one in sorted order, re-checked
    here so only an allowlisted value can
    ride. The initial ``normal`` rides as
    no entry at all."""
    values = sorted(
        value for entry in emphasis
        if isinstance(entry, str)
        and entry.startswith(
            _TEXT_AUTOSPACE_PREFIX)
        for value in [
            normalize_text_autospace(
                entry[len(
                    _TEXT_AUTOSPACE_PREFIX):])]
        if value and value != "normal")
    return values[0] if values else ""


def _with_text_autospace(
        emphasis: frozenset, value: str) -> frozenset:
    """``emphasis`` with its
    text-autospace value replaced by a
    stated one ("" keeps the enclosing
    value, until a nested element states
    its own — ``normal``, the initial
    value a stated ``initial`` also
    states, riding as no entry, so a
    passage stated back to ``normal``
    inside a container stated
    ``no-autospace`` keeps its own
    showing by stating nothing)."""
    reduced = normalize_text_autospace(value)
    if not reduced:
        return emphasis
    result = frozenset(
        entry for entry in emphasis
        if not (isinstance(entry, str)
                and entry.startswith(
                    _TEXT_AUTOSPACE_PREFIX)))
    if reduced != "normal":
        result = result | {
            f"{_TEXT_AUTOSPACE_PREFIX}{reduced}"}
    return result


def _stated_unicode_bidi(
        emphasis: frozenset) -> str:
    """The unicode-bidi value an
    emphasis set carries, or "".
    Extraction states at most one; a
    hand-built set carrying several or an
    unusable value keeps only the first
    usable one in sorted order, re-checked
    here so only an allowlisted value can
    ride. The initial ``normal`` rides as
    no entry at all."""
    values = sorted(
        value for entry in emphasis
        if isinstance(entry, str)
        and entry.startswith(
            _UNICODE_BIDI_PREFIX)
        for value in [
            normalize_unicode_bidi(
                entry[len(
                    _UNICODE_BIDI_PREFIX):])]
        if value and value != "normal")
    return values[0] if values else ""


def _with_unicode_bidi(
        emphasis: frozenset, value: str) -> frozenset:
    """``emphasis`` with its
    unicode-bidi value replaced by a
    stated one ("" keeps the carried
    value, until a nested element states
    its own — ``normal``, the initial
    value a stated ``initial``/``unset``
    also states, riding as no entry, so a
    passage stated back to ``normal``
    inside a container stated
    ``isolate`` keeps its own ordering
    by stating nothing)."""
    reduced = normalize_unicode_bidi(value)
    if not reduced:
        return emphasis
    result = frozenset(
        entry for entry in emphasis
        if not (isinstance(entry, str)
                and entry.startswith(
                    _UNICODE_BIDI_PREFIX)))
    if reduced != "normal":
        result = result | {
            f"{_UNICODE_BIDI_PREFIX}{reduced}"}
    return result


def _stated_image_rendering(
        emphasis: frozenset) -> str:
    """The image-rendering value an
    emphasis set carries, or "".
    Extraction states at most one; a
    hand-built set carrying several or an
    unusable value keeps only the first
    usable one in sorted order, re-checked
    here so only an allowlisted value can
    ride. The initial ``auto`` rides as
    stated, like every other value."""
    values = sorted(
        value for entry in emphasis
        if isinstance(entry, str)
        and entry.startswith(
            _IMAGE_RENDERING_PREFIX)
        for value in [
            normalize_image_rendering(
                entry[len(
                    _IMAGE_RENDERING_PREFIX):])]
        if value)
    return values[0] if values else ""


def _with_image_rendering(
        emphasis: frozenset, value: str) -> frozenset:
    """``emphasis`` with its
    image-rendering value replaced by a
    stated one ("" keeps the enclosing
    value, until a nested element states
    its own — ``auto``, the initial
    value a stated ``initial`` also
    states, and each other allowlisted
    keyword riding as stated, so an
    image stated back to ``auto``
    inside a container stated
    ``pixelated`` keeps its own
    scaling)."""
    reduced = normalize_image_rendering(value)
    if not reduced:
        return emphasis
    result = frozenset(
        entry for entry in emphasis
        if not (isinstance(entry, str)
                and entry.startswith(
                    _IMAGE_RENDERING_PREFIX)))
    return result | {
        f"{_IMAGE_RENDERING_PREFIX}{reduced}"}


def _stamp_image_rendering(image, emphasis: frozenset,
                           own: str = ""):
    """``image`` stamped with the
    image-rendering value it shows with:
    its own stated value when it states
    one, else the value inherited from
    the passage around it (the entry the
    runs carry), else "". None passes
    through, so a refused image stays
    refused. The stamp is re-checked by
    ``EpubImage`` itself and again by
    the reader before it is emitted."""
    if image is not None:
        image.image_rendering = (
            normalize_image_rendering(own)
            or _stated_image_rendering(emphasis))
    return image


def _stated_object_fit(
        emphasis: frozenset) -> str:
    """The object-fit value an emphasis
    set carries, or "". Extraction states
    at most one; a hand-built set carrying
    several or an unusable value keeps
    only the first usable one in sorted
    order, re-checked here so only an
    allowlisted value can ride. The
    initial ``fill`` rides as stated, like
    every other value."""
    values = sorted(
        value for entry in emphasis
        if isinstance(entry, str)
        and entry.startswith(
            _OBJECT_FIT_PREFIX)
        for value in [
            normalize_object_fit(
                entry[len(
                    _OBJECT_FIT_PREFIX):])]
        if value)
    return values[0] if values else ""


def _with_object_fit(
        emphasis: frozenset, value: str) -> frozenset:
    """``emphasis`` with its object-fit
    value replaced by a stated one (""
    keeps the enclosing value, until a
    nested element states its own —
    ``fill``, the initial value a stated
    ``initial`` also states, and each
    other allowlisted keyword riding as
    stated, so an image stated back to
    ``fill`` inside a container stated
    ``cover`` keeps its own fitting)."""
    reduced = normalize_object_fit(value)
    if not reduced:
        return emphasis
    result = frozenset(
        entry for entry in emphasis
        if not (isinstance(entry, str)
                and entry.startswith(
                    _OBJECT_FIT_PREFIX)))
    return result | {
        f"{_OBJECT_FIT_PREFIX}{reduced}"}


def _stamp_object_fit(image, emphasis: frozenset,
                      own: str = ""):
    """``image`` stamped with the
    object-fit value it shows with: its
    own stated value when it states one,
    else the value carried from the
    passage around it (the entry the runs
    carry), else "". None passes through,
    so a refused image stays refused. The
    stamp is re-checked by ``EpubImage``
    itself and again by the reader before
    it is emitted."""
    if image is not None:
        image.object_fit = (
            normalize_object_fit(own)
            or _stated_object_fit(emphasis))
    return image


def _stated_object_position(
        emphasis: frozenset) -> str:
    """The object-position value an
    emphasis set carries, or "".
    Extraction states at most one; a
    hand-built set carrying several or
    an unusable value keeps only the
    first usable one in sorted order,
    re-checked here so only a
    canonical value can ride. The
    initial ``50% 50%`` rides as
    stated, like every other value."""
    values = sorted(
        value for entry in emphasis
        if isinstance(entry, str)
        and entry.startswith(
            _OBJECT_POSITION_PREFIX)
        for value in [
            normalize_object_position(
                entry[len(
                    _OBJECT_POSITION_PREFIX):])]
        if value)
    return values[0] if values else ""


def _with_object_position(
        emphasis: frozenset, value: str) -> frozenset:
    """``emphasis`` with its
    object-position value replaced by
    a stated one ("" keeps the
    enclosing value, until a nested
    element states its own — ``50%
    50%``, the initial value a stated
    ``initial`` also states, and each
    other canonical placing riding as
    stated, so an image stated back
    to it inside a container stated
    ``left top`` keeps its own
    placing)."""
    reduced = normalize_object_position(value)
    if not reduced:
        return emphasis
    result = frozenset(
        entry for entry in emphasis
        if not (isinstance(entry, str)
                and entry.startswith(
                    _OBJECT_POSITION_PREFIX)))
    return result | {
        f"{_OBJECT_POSITION_PREFIX}{reduced}"}


def _stamp_object_position(image, emphasis: frozenset,
                           own: str = ""):
    """``image`` stamped with the
    object-position value it shows
    with: its own stated value when it
    states one, else the value carried
    from the passage around it (the
    entry the runs carry), else "".
    None passes through, so a refused
    image stays refused. The stamp is
    re-checked by ``EpubImage`` itself
    and again by the reader before it
    is emitted."""
    if image is not None:
        image.object_position = (
            normalize_object_position(own)
            or _stated_object_position(emphasis))
    return image



def _stated_aspect_ratio(
        emphasis: frozenset) -> str:
    """The aspect-ratio value an
    emphasis set carries, or "".
    Extraction states at most one; a
    hand-built set carrying several or
    an unusable value keeps only the
    first usable one in sorted order,
    re-checked here so only a
    canonical value can ride. The
    initial ``auto`` rides as stated,
    like every other value."""
    values = sorted(
        value for entry in emphasis
        if isinstance(entry, str)
        and entry.startswith(
            _ASPECT_RATIO_PREFIX)
        for value in [
            normalize_aspect_ratio(
                entry[len(
                    _ASPECT_RATIO_PREFIX):])]
        if value)
    return values[0] if values else ""


def _with_aspect_ratio(
        emphasis: frozenset, value: str) -> frozenset:
    """``emphasis`` with its
    aspect-ratio value replaced by a
    stated one ("" keeps the enclosing
    value, until a nested element
    states its own — ``auto``, the
    initial value a stated ``initial``
    also states, and each other
    canonical shape riding as stated,
    so an image stated back to it
    inside a container stated
    ``4 / 3`` keeps its own shape)."""
    reduced = normalize_aspect_ratio(value)
    if not reduced:
        return emphasis
    result = frozenset(
        entry for entry in emphasis
        if not (isinstance(entry, str)
                and entry.startswith(
                    _ASPECT_RATIO_PREFIX)))
    return result | {
        f"{_ASPECT_RATIO_PREFIX}{reduced}"}


def _stamp_aspect_ratio(image, emphasis: frozenset,
                        own: str = ""):
    """``image`` stamped with the
    aspect-ratio value it shows with:
    its own stated value when it
    states one, else the value carried
    from the passage around it (the
    entry the runs carry), else "".
    None passes through, so a refused
    image stays refused. The stamp is
    re-checked by ``EpubImage`` itself
    and again by the reader before it
    is emitted."""
    if image is not None:
        image.aspect_ratio = (
            normalize_aspect_ratio(own)
            or _stated_aspect_ratio(emphasis))
    return image


def _stated_image_orientation(
        emphasis: frozenset) -> str:
    """The image-orientation value an
    emphasis set carries, or "".
    Extraction states at most one; a
    hand-built set carrying several
    or an unusable value keeps only
    the first usable one in sorted
    order, re-checked here so only
    an allowlisted value can ride.
    The initial ``from-image`` rides
    as stated, like every other
    value."""
    values = sorted(
        value for entry in emphasis
        if isinstance(entry, str)
        and entry.startswith(
            _IMAGE_ORIENTATION_PREFIX)
        for value in [
            normalize_image_orientation(
                entry[len(
                    _IMAGE_ORIENTATION_PREFIX):])]
        if value)
    return values[0] if values else ""


def _with_image_orientation(
        emphasis: frozenset, value: str) -> frozenset:
    """``emphasis`` with its
    image-orientation value replaced
    by a stated one ("" keeps the
    enclosing value, until a nested
    element states its own —
    ``from-image``, the initial
    value a stated ``initial`` also
    states, and ``none`` riding as
    stated, so an image stated back
    to ``from-image`` inside a
    container stated ``none`` keeps
    its own orientation
    handling)."""
    reduced = normalize_image_orientation(value)
    if not reduced:
        return emphasis
    result = frozenset(
        entry for entry in emphasis
        if not (isinstance(entry, str)
                and entry.startswith(
                    _IMAGE_ORIENTATION_PREFIX)))
    return result | {
        f"{_IMAGE_ORIENTATION_PREFIX}{reduced}"}


def _stamp_image_orientation(image, emphasis: frozenset,
                             own: str = ""):
    """``image`` stamped with the
    image-orientation value it shows
    with: its own stated value when
    it states one, else the value
    carried from the passage around
    it (the entry the runs carry),
    else "". None passes through, so
    a refused image stays refused.
    The stamp is re-checked by
    ``EpubImage`` itself and again by
    the reader before it is
    emitted."""
    if image is not None:
        image.image_orientation = (
            normalize_image_orientation(own)
            or _stated_image_orientation(emphasis))
    return image


def _stated_box_sizing(
        emphasis: frozenset) -> str:
    """The box-sizing value an
    emphasis set carries, or "".
    Extraction states at most one; a
    hand-built set carrying several
    or an unusable value keeps only
    the first usable one in sorted
    order, re-checked here so only
    an allowlisted value can ride.
    The initial ``content-box``
    rides as stated, like every
    other value."""
    values = sorted(
        value for entry in emphasis
        if isinstance(entry, str)
        and entry.startswith(
            _BOX_SIZING_PREFIX)
        for value in [
            normalize_box_sizing(
                entry[len(
                    _BOX_SIZING_PREFIX):])]
        if value)
    return values[0] if values else ""


def _with_box_sizing(
        emphasis: frozenset, value: str) -> frozenset:
    """``emphasis`` with its
    box-sizing value replaced by a
    stated one ("" keeps the
    enclosing value, until a nested
    element states its own —
    ``content-box``, the initial
    value a stated ``initial`` also
    states, and ``border-box``
    riding as stated, so an image
    stated back to ``content-box``
    inside a container stated
    ``border-box`` keeps its own
    sizing)."""
    reduced = normalize_box_sizing(value)
    if not reduced:
        return emphasis
    result = frozenset(
        entry for entry in emphasis
        if not (isinstance(entry, str)
                and entry.startswith(
                    _BOX_SIZING_PREFIX)))
    return result | {
        f"{_BOX_SIZING_PREFIX}{reduced}"}


def _stamp_box_sizing(image, emphasis: frozenset,
                      own: str = ""):
    """``image`` stamped with the
    box-sizing value it shows with:
    its own stated value when it
    states one, else the value
    carried from the passage around
    it (the entry the runs carry),
    else "". None passes through, so
    a refused image stays refused.
    The stamp is re-checked by
    ``EpubImage`` itself and again by
    the reader before it is
    emitted."""
    if image is not None:
        image.box_sizing = (
            normalize_box_sizing(own)
            or _stated_box_sizing(emphasis))
    return image


def _stated_text_size_adjust(
        emphasis: frozenset) -> str:
    """The text-size-adjust value an
    emphasis set carries, or "".
    Extraction states at most one; a
    hand-built set carrying several
    or an unusable value keeps only
    the first usable one in sorted
    order, re-checked here so only a
    canonical bounded value can
    ride. The initial ``auto`` rides
    as stated, like every other
    value."""
    values = sorted(
        value for entry in emphasis
        if isinstance(entry, str)
        and entry.startswith(
            _TEXT_SIZE_ADJUST_PREFIX)
        for value in [
            normalize_text_size_adjust(
                entry[len(
                    _TEXT_SIZE_ADJUST_PREFIX):])]
        if value)
    return values[0] if values else ""


def _with_text_size_adjust(
        emphasis: frozenset, value: str) -> frozenset:
    """``emphasis`` with its
    text-size-adjust value replaced
    by a stated one ("" keeps the
    enclosing value, until a nested
    element states its own —
    ``auto``, the initial value a
    stated ``initial`` also states,
    ``none``, and each canonical
    bounded percentage riding as
    stated, so a passage stated back
    to ``auto`` inside a container
    stated ``none`` keeps its own
    showing)."""
    reduced = normalize_text_size_adjust(value)
    if not reduced:
        return emphasis
    result = frozenset(
        entry for entry in emphasis
        if not (isinstance(entry, str)
                and entry.startswith(
                    _TEXT_SIZE_ADJUST_PREFIX)))
    return result | {
        f"{_TEXT_SIZE_ADJUST_PREFIX}{reduced}"}


def _with_font_variant(emphasis: frozenset, caps: str,
                       numeric: str,
                       ligatures: str = "",
                       position: str = "",
                       east_asian: str = "",
                       alternates: str = "") -> frozenset:
    """``emphasis`` with its small caps, numeric
    setting, ligature setting, variant position,
    east-asian setting, and alternates setting
    replaced by stated ones ("" keeps the carried
    one of any, until a nested element states its
    own — ``normal`` the stated reset back to the
    usual casing, figures, joining, baseline, or
    forms, riding as no word)."""
    result = emphasis
    if caps in _FONT_VARIANT_CAPS:
        result = result - {"small-caps", "all-small-caps"}
        if caps != "normal":
            result = result | {caps}
    result = _with_font_variant_numeric(result, numeric)
    result = _with_font_variant_ligatures(result, ligatures)
    result = _with_font_variant_position(result, position)
    result = _with_font_variant_east_asian(
        result, east_asian)
    return _with_font_variant_alternates(
        result, alternates)


# The only letter/word spacing a run may carry: a stated
# positive length (the chapter heading tracked out by class,
# ``letter-spacing: .2em``; the wide-set title,
# ``word-spacing: .3em``) states spaced words and ``normal``
# or a non-positive length switches spacing off. The stated
# length itself is never kept — only that the words are spaced,
# shown at one fixed spacing — so no number from the book's CSS
# reaches the page. A unitless nonzero value is not a CSS
# length and states nothing, as in a browser.
_SPACING_LENGTH = re.compile(
    r"^([+-]?(?:\d+(?:\.\d+)?|\.\d+))"
    r"(em|rem|px|pt|pc|in|cm|mm|q|ex|ch|vw|vh|vmin|vmax|%)?$")


def _spacing_value(value: str) -> str:
    """One ``letter-spacing``/``word-spacing`` value reduced to
    "spaced", "normal", or "" when it states nothing this
    reader honours."""
    if value == "normal":
        return "normal"
    match = _SPACING_LENGTH.match(value)
    if match is None:
        return ""
    amount = float(match.group(1))
    if amount != 0 and not match.group(2):
        return ""
    return "spaced" if amount > 0 else "normal"


def _spacing_declaration(
        declarations: str, prop: str) -> tuple[str, bool]:
    """The ``prop`` (``letter-spacing`` or ``word-spacing``) a
    declaration block states, as (value, important) with the
    value already reduced by ``_spacing_value``, or
    ("", False) — the same ``!important``/last-valid-wins
    reading as ``_css_declaration``, for the honoured
    properties whose values are lengths rather than allowlisted
    words."""
    found = ("", False)
    for declaration in declarations[:8192].split(";"):
        name, sep, value = declaration.partition(":")
        if not sep or name.strip().lower() != prop:
            continue
        value = value.strip().lower()
        important = value.endswith("!important")
        if important:
            value = value[:-len("!important")].strip()
        reduced = _spacing_value(value)
        if reduced and (important or not found[1]):
            found = (reduced, important)
    return found


# The only font sizes a run may carry: a stated relative size
# above the surrounding text (``larger``, ``large`` and up, or
# an em/rem/percentage above it — the chapter number set large
# by class) is "large", one below it (``smaller``, ``small``
# and down, the footnote set small) is "small", the same
# ``small`` a ``<small>`` tag states, and ``medium`` (or a
# relative size at the surrounding size) is "medium" — stated,
# not absent, so it switches off a size an enclosing element
# stated, as ``font-size`` inherits in a browser. The stated
# size itself is never kept, only which side of the
# surrounding text it falls, shown at one fixed step each way.
# Absolute lengths (px/pt/…) are not read: they state a size
# against a base this reader does not share with the book, so
# honouring one would invent the comparison. A unitless or
# negative value is not a CSS font size and states nothing,
# and neither does a stated zero, which would hide the words;
# the ``font`` shorthand is not read either.
_FONT_SIZE_KEYWORDS = {
    "xx-small": "small", "x-small": "small", "small": "small",
    "smaller": "small", "medium": "medium", "large": "large",
    "x-large": "large", "xx-large": "large", "larger": "large",
}
_FONT_SIZE_RELATIVE = re.compile(
    r"^([+]?(?:\d+(?:\.\d+)?|\.\d+))(em|rem|%)$")


def _font_size_value(value: str) -> str:
    """One ``font-size`` value reduced to "large", "small",
    "medium", or "" when it states nothing this reader
    honours. A relative length within a twentieth of the
    surrounding size states that size, not a step away."""
    if value in _FONT_SIZE_KEYWORDS:
        return _FONT_SIZE_KEYWORDS[value]
    match = _FONT_SIZE_RELATIVE.match(value)
    if match is None:
        return ""
    amount = float(match.group(1))
    if amount == 0:
        return ""
    ratio = amount / 100 if match.group(2) == "%" else amount
    if ratio > 1.05:
        return "large"
    return "small" if ratio < 0.95 else "medium"


def _font_size_declaration(
        declarations: str) -> tuple[str, bool]:
    """The ``font-size`` a declaration block states, as
    (value, important) with the value already reduced by
    ``_font_size_value``, or ("", False) — the same
    ``!important``/last-valid-wins reading as
    ``_spacing_declaration``."""
    found = ("", False)
    for declaration in declarations[:8192].split(";"):
        name, sep, value = declaration.partition(":")
        if not sep or name.strip().lower() != "font-size":
            continue
        value = value.strip().lower()
        important = value.endswith("!important")
        if important:
            value = value[:-len("!important")].strip()
        reduced = _font_size_value(value)
        if reduced and (important or not found[1]):
            found = (reduced, important)
    return found


# The only font families a run may carry: a stated
# ``font-family`` whose first generic family is
# ``monospace``/``ui-monospace`` (the typewriter letter or
# terminal transcript set by class,
# ``.typewriter { font-family: "My Typewriter", monospace; }``)
# is "mono", and one whose first generic is another kind
# (``serif``, ``sans-serif``, ``cursive``, ``fantasy``,
# ``system-ui``, the ``ui-*`` kinds, ``math``, ``emoji``,
# ``fangsong``) — or ``initial``, the browser's own default
# family — is "other": stated, not absent, so it switches
# monospace off over inheritance and over a
# ``<code>``/``<kbd>``/``<samp>`` tag, as ``font-family``
# inherits in a browser. Only the generic word is read: a
# named family alone states nothing here (whether that font
# is monospaced, or even present, is the reading machine's
# business, and no font name from the book reaches the
# page), a quoted ``"monospace"`` is a named family, not the
# generic, and ``inherit``/``unset`` state the inheritance
# already in effect. The ``font`` shorthand is not read.
_GENERIC_FAMILIES = {
    "monospace": "mono", "ui-monospace": "mono",
    "serif": "other", "sans-serif": "other",
    "cursive": "other", "fantasy": "other",
    "system-ui": "other", "ui-serif": "other",
    "ui-sans-serif": "other", "ui-rounded": "other",
    "math": "other", "emoji": "other", "fangsong": "other",
}
_FAMILY_NAME = re.compile(
    r"""^(?:'[^'\\]{1,64}'|"[^"\\]{1,64}"|"""
    r"""-?[a-z_][a-z0-9_-]*(?:\s+-?[a-z_][a-z0-9_-]*)*)$""")


def _font_family_value(value: str) -> str:
    """One ``font-family`` value reduced to "mono", "other",
    or "" when it states nothing this reader honours. The
    first generic family in the list decides: a stack ending
    in ``monospace`` states monospaced words whatever named
    fonts precede it, and one whose first generic is another
    kind states those words instead, even if ``monospace``
    trails it as a last resort."""
    if value == "initial":
        return "other"
    if value in ("inherit", "unset"):
        return ""
    if not value or len(value) > 256:
        return ""
    for family in value.split(","):
        family = family.strip()
        if _FAMILY_NAME.match(family) is None:
            return ""
        if family in _GENERIC_FAMILIES:
            return _GENERIC_FAMILIES[family]
    return ""


def _font_family_declaration(
        declarations: str) -> tuple[str, bool]:
    """The ``font-family`` a declaration block states, as
    (value, important) with the value already reduced by
    ``_font_family_value``, or ("", False) — the same
    ``!important``/last-valid-wins reading as
    ``_spacing_declaration``."""
    found = ("", False)
    for declaration in declarations[:8192].split(";"):
        name, sep, value = declaration.partition(":")
        if not sep or name.strip().lower() != "font-family":
            continue
        value = value.strip().lower()
        important = value.endswith("!important")
        if important:
            value = value[:-len("!important")].strip()
        reduced = _font_family_value(value)
        if reduced and (important or not found[1]):
            found = (reduced, important)
    return found


# The only line heights a block may carry: a stated tight
# leading (verse or a title block set ``line-height: 1.1``) is
# "tight", a stated spacious one (large-print or a children's
# book set ``line-height: 2``) is "loose", and a stated
# ``normal`` or an ordinary leading between them is "normal" —
# stated, not absent, so it switches off a tight/loose leading
# an enclosing element stated, as ``line-height`` inherits in a
# browser. The stated value itself is never kept, only which
# side of ordinary leading it falls, shown at one fixed
# leading each way. A unitless number, a percentage, and an
# em/rem length all state a multiple of the font size and are
# read; an absolute length (px/pt/…) states a leading against
# a base this reader does not share and is not read, and
# neither is a zero or negative value, which would crush the
# lines over each other; the ``font`` shorthand is not read.
_LINE_HEIGHTS = {"tight", "loose"}
_LINE_HEIGHT_RELATIVE = re.compile(
    r"^([+]?(?:\d+(?:\.\d+)?|\.\d+))(em|rem|%)?$")


def _line_height_value(value: str) -> str:
    """One ``line-height`` value reduced to "tight", "loose",
    "normal", or "" when it states nothing this reader
    honours."""
    if value == "normal":
        return "normal"
    match = _LINE_HEIGHT_RELATIVE.match(value)
    if match is None:
        return ""
    amount = float(match.group(1))
    if amount == 0:
        return ""
    ratio = amount / 100 if match.group(2) == "%" else amount
    if ratio <= 1.3:
        return "tight"
    return "loose" if ratio >= 1.8 else "normal"


def _line_height_declaration(
        declarations: str) -> tuple[str, bool]:
    """The ``line-height`` a declaration block states, as
    (value, important) with the value already reduced by
    ``_line_height_value``, or ("", False) — the same
    ``!important``/last-valid-wins reading as
    ``_font_size_declaration``."""
    found = ("", False)
    for declaration in declarations[:8192].split(";"):
        name, sep, value = declaration.partition(":")
        if not sep or name.strip().lower() != "line-height":
            continue
        value = value.strip().lower()
        important = value.endswith("!important")
        if important:
            value = value[:-len("!important")].strip()
        reduced = _line_height_value(value)
        if reduced and (important or not found[1]):
            found = (reduced, important)
    return found


# The only first-line indents a block may carry: a stated
# positive length/percentage (the classic book paragraph,
# ``p { text-indent: 1.5em }``) is "indent", a stated negative
# one (the hanging indent of a bibliography entry, first line
# out, the rest in) is "hanging", and a stated zero is "none" —
# stated, not absent, so it switches off an indent an enclosing
# element stated, as ``text-indent`` inherits in a browser. The
# stated length itself is never kept, only its sign, shown at
# one fixed indent. A unitless nonzero value is not a CSS
# length and states nothing; the ``hanging``/``each-line``
# keywords (which change which lines indent, a showing this
# reader does not render) are not read, alone or combined.
_INDENTS = {"indent", "hanging"}


def _indent_value(value: str) -> str:
    """One ``text-indent`` value reduced to "indent", "hanging",
    "none", or "" when it states nothing this reader honours."""
    match = _SPACING_LENGTH.match(value)
    if match is None:
        return ""
    amount = float(match.group(1))
    if amount != 0 and not match.group(2):
        return ""
    if amount > 0:
        return "indent"
    return "hanging" if amount < 0 else "none"


def _indent_declaration(
        declarations: str) -> tuple[str, bool]:
    """The ``text-indent`` a declaration block states, as
    (value, important) with the value already reduced by
    ``_indent_value``, or ("", False) — the same
    ``!important``/last-valid-wins reading as
    ``_spacing_declaration``."""
    found = ("", False)
    for declaration in declarations[:8192].split(";"):
        name, sep, value = declaration.partition(":")
        if not sep or name.strip().lower() != "text-indent":
            continue
        value = value.strip().lower()
        important = value.endswith("!important")
        if important:
            value = value[:-len("!important")].strip()
        reduced = _indent_value(value)
        if reduced and (important or not found[1]):
            found = (reduced, important)
    return found


# The only block insets a block may carry: a stated positive
# ``margin-left``/``margin-right`` (or the logical
# ``margin-inline-start``/``margin-inline-end``, resolved to the
# physical side against the block's stated direction), and the
# same for ``padding``, set a quotation, a letter, or a verse
# stanza in from the margin by class
# (``.quote { margin-left: 2em; margin-right: 2em; }``) — the
# shape most books state instead of a ``<blockquote>`` tag, and
# flattening it to the margin loses where the words sit. The
# stated length itself is never kept, only which side is inset,
# shown at one fixed inset each way. The ``margin``/``padding``
# and ``margin-inline``/``padding-inline`` shorthands state the
# same sides and are expanded in declaration order, so a
# longhand after a shorthand wins its side and a shorthand
# after a longhand resets it, as in a browser; every component
# must be a length (``auto`` for a margin) or the whole
# declaration states nothing. A stated zero or negative margin
# is "none" for its side — stated, not absent, so it overrides
# a stylesheet inset under the cascade — while a negative
# padding is not a CSS value and states nothing, and ``auto``
# (centering against a width this reader does not read) states
# nothing either. An inset does not inherit, but a container's
# margin shifts everything inside it, so blocks carry the
# union of their own and their containers' insets; a stated
# zero on a block inside an inset container therefore does not
# pull it back to the margin, as in a browser. Vertical
# margins/padding, a stated ``width``/``max-width``, and an
# inset stated on an inline element, a table, or a table cell
# are not read.
_INSETS = {"left", "right", "both"}
_INSET_LONGHANDS = {
    "margin-left", "margin-right", "margin-inline-start",
    "margin-inline-end", "padding-left", "padding-right",
    "padding-inline-start", "padding-inline-end",
}


def _inset_component(value: str, family: str) -> str | None:
    """One margin/padding component reduced to "inset" (a stated
    positive length or percentage), "none" (a stated zero, or a
    negative margin), "" when it states nothing this reader
    honours (``auto``), or None when it is not a component this
    family carries and the whole declaration is invalid."""
    if value == "auto":
        return "" if family == "margin" else None
    match = _SPACING_LENGTH.match(value)
    if match is None:
        return None
    amount = float(match.group(1))
    if amount != 0 and not match.group(2):
        return None
    if amount > 0:
        return "inset"
    if amount < 0 and family == "padding":
        return None
    return "none"


def _inset_declarations(declarations: str) -> dict:
    """The inset longhands one declaration block states, as
    {prop: (value, important)} with each value reduced to
    "inset"/"none" by ``_inset_component``. Declarations are
    read in order and the shorthands expand to their longhands
    where they sit, so within one importance the last statement
    of a side wins and an ``!important`` statement beats a
    normal one wherever it sits, as in a browser."""
    found: dict = {}

    def state(prop: str, value: str, important: bool) -> None:
        if not value:
            return
        current = found.get(prop)
        if current is None or important or not current[1]:
            found[prop] = (value, important)

    for declaration in declarations[:8192].split(";"):
        name, sep, value = declaration.partition(":")
        if not sep:
            continue
        name = name.strip().lower()
        family = name.split("-", 1)[0]
        if family not in ("margin", "padding"):
            continue
        value = value.strip().lower()
        important = value.endswith("!important")
        if important:
            value = value[:-len("!important")].strip()
        parts = value.split()
        if name in _INSET_LONGHANDS:
            if len(parts) != 1:
                continue
            reduced = _inset_component(parts[0], family)
            if reduced is not None:
                state(name, reduced, important)
        elif name in ("margin", "padding"):
            if not 1 <= len(parts) <= 4:
                continue
            reduced = [_inset_component(part, family)
                       for part in parts]
            if None in reduced:
                continue
            # top, right, bottom, left — only the sides ride.
            if len(reduced) == 1:
                right = left = reduced[0]
            elif len(reduced) == 2:
                right = left = reduced[1]
            elif len(reduced) == 3:
                right = left = reduced[1]
            else:
                right, left = reduced[1], reduced[3]
            state(f"{family}-left", left, important)
            state(f"{family}-right", right, important)
        elif name in ("margin-inline", "padding-inline"):
            if not 1 <= len(parts) <= 2:
                continue
            reduced = [_inset_component(part, family)
                       for part in parts]
            if None in reduced:
                continue
            state(f"{family}-inline-start", reduced[0],
                  important)
            state(f"{family}-inline-end",
                  reduced[-1], important)
    return found


def _union_inset(first: str, second: str) -> str:
    """Two insets combined: a container inset from the left and
    a block inset from the right sit inset from both."""
    sides = set()
    for inset in (first, second):
        if inset == "both":
            sides.update(("left", "right"))
        elif inset in ("left", "right"):
            sides.add(inset)
    if sides == {"left", "right"}:
        return "both"
    return sides.pop() if sides else ""


# The only block shading a block may carry: a stated
# ``background-color`` (or a color stated in the ``background``
# shorthand) that would actually show against the page — a
# sidebar, pull quote, warning box, or code block set apart by
# a wash of color by class (``.sidebar { background: #eee; }``)
# is the shape most books state, and flattening it loses that
# the words are set apart. The stated color itself is never
# kept, only whether a visible wash is stated, shown at one
# fixed shading. A transparent or near-white wash (the page
# color most books state on blocks that sit on it) is "plain"
# — stated, not absent, so it overrides a stylesheet shading
# under the cascade — as is a shorthand stating no color,
# which resets the color to transparent in a browser. A wash
# stated with almost no alpha shows nothing and is plain too.
# A gradient in the shorthand is a wash and counts; an image
# (``url(...)``) is not read — nothing is fetched — and a
# shorthand stating only an image resets the color like any
# other. ``var()``, ``inherit``, and an unrecognized color
# word state nothing. Shading does not inherit, but a
# container's background shows behind everything inside it,
# so blocks carry their containers' shading as well as their
# own, and a stated transparent on a block inside a shaded
# container does not unshade it, as in a browser. A shading
# stated on the html/body element (the page's own color, the
# reader's to choose), on an inline element, a table, or a
# table cell is not read, and neither is ``background-image``
# on its own.
_NAMED_COLORS = frozenset(
    "aliceblue antiquewhite aqua aquamarine azure beige bisque "
    "black blanchedalmond blue blueviolet brown burlywood "
    "cadetblue chartreuse chocolate coral cornflowerblue "
    "cornsilk crimson cyan darkblue darkcyan darkgoldenrod "
    "darkgray darkgreen darkgrey darkkhaki darkmagenta "
    "darkolivegreen darkorange darkorchid darkred darksalmon "
    "darkseagreen darkslateblue darkslategray darkslategrey "
    "darkturquoise darkviolet deeppink deepskyblue dimgray "
    "dimgrey dodgerblue firebrick floralwhite forestgreen "
    "fuchsia gainsboro ghostwhite gold goldenrod gray green "
    "greenyellow grey honeydew hotpink indianred indigo ivory "
    "khaki lavender lavenderblush lawngreen lemonchiffon "
    "lightblue lightcoral lightcyan lightgoldenrodyellow "
    "lightgray lightgreen lightgrey lightpink lightsalmon "
    "lightseagreen lightskyblue lightslategray lightslategrey "
    "lightsteelblue lightyellow lime limegreen linen magenta "
    "maroon mediumaquamarine mediumblue mediumorchid "
    "mediumpurple mediumseagreen mediumslateblue "
    "mediumspringgreen mediumturquoise mediumvioletred "
    "midnightblue mintcream mistyrose moccasin navajowhite "
    "navy oldlace olive olivedrab orange orangered orchid "
    "palegoldenrod palegreen paleturquoise palevioletred "
    "papayawhip peachpuff peru pink plum powderblue purple "
    "rebeccapurple red rosybrown royalblue saddlebrown salmon "
    "sandybrown seagreen seashell sienna silver skyblue "
    "slateblue slategray slategrey snow springgreen steelblue "
    "tan teal thistle tomato turquoise violet wheat white "
    "whitesmoke yellow yellowgreen".split())
# Named washes too close to the page to set a block apart.
_NEAR_WHITE = frozenset(
    "aliceblue azure floralwhite ghostwhite honeydew ivory "
    "linen mintcream oldlace seashell snow white "
    "whitesmoke".split())
_HEX_COLOR = re.compile(r"#([0-9a-f]{3,8})")
_RGB_COLOR = re.compile(
    r"rgba?\(\s*([0-9.]+%?)[\s,]+([0-9.]+%?)[\s,]+"
    r"([0-9.]+%?)(?:\s*[,/]\s*([0-9.]+%?))?\s*\)")
_HSL_COLOR = re.compile(
    r"hsla?\(\s*[-0-9.]+(?:deg|rad|grad|turn)?[\s,]+"
    r"([0-9.]+)%[\s,]+([0-9.]+)%"
    r"(?:\s*[,/]\s*([0-9.]+%?))?\s*\)")


def _alpha_shows(value: str | None) -> bool:
    """Whether a stated alpha is enough of a wash to show: an
    unstated alpha is opaque, and a wash at a tenth opacity
    or less is the page showing through, not shading."""
    if value is None:
        return True
    try:
        amount = float(value.rstrip("%"))
    except ValueError:
        return False
    if value.endswith("%"):
        amount /= 100
    return amount > 0.1


def _color_value(value: str) -> str:
    """One stated color reduced to "shaded" (a wash that
    would show against the page), "plain" (transparent,
    near-white, or almost no alpha — stated, not absent), or
    "" when it is not a color this reader honours."""
    value = value.strip().lower()
    if value in ("transparent", "initial"):
        return "plain"
    if value == "currentcolor":
        return "shaded"
    if value in _NAMED_COLORS:
        return "plain" if value in _NEAR_WHITE else "shaded"
    match = _HEX_COLOR.fullmatch(value)
    if match is not None:
        digits = match.group(1)
        if len(digits) in (3, 4):
            channels = [int(c * 2, 16) for c in digits[:3]]
            alpha = int(digits[3] * 2, 16) if len(digits) == 4 \
                else 255
        elif len(digits) in (6, 8):
            channels = [int(digits[i:i + 2], 16)
                        for i in (0, 2, 4)]
            alpha = int(digits[6:8], 16) if len(digits) == 8 \
                else 255
        else:
            return ""
        if alpha <= 25 or min(channels) >= 242:
            return "plain"
        return "shaded"
    match = _RGB_COLOR.fullmatch(value)
    if match is not None:
        if not _alpha_shows(match.group(4)):
            return "plain"
        channels = []
        for part in match.groups()[:3]:
            try:
                amount = float(part.rstrip("%"))
            except ValueError:
                return ""
            channels.append(amount * 2.55
                            if part.endswith("%") else amount)
        return "plain" if min(channels) >= 242 else "shaded"
    match = _HSL_COLOR.fullmatch(value)
    if match is not None:
        if not _alpha_shows(match.group(3)):
            return "plain"
        # A wash at 95% lightness or more is near-white
        # whatever its hue; saturation is not read.
        return ("plain" if float(match.group(2)) >= 95
                else "shaded")
    return ""


def _background_declaration(declarations: str) -> tuple[str, bool]:
    """The block shading one declaration block states, as
    ("shaded"/"plain"/"", important). ``background-color``
    and the ``background`` shorthand are read in declaration
    order — the shorthand resets the color, to the color it
    states or to transparent when it states none (a gradient
    counts as a wash, an image does not) — so within one
    importance the last statement wins and an ``!important``
    statement beats a normal one wherever it sits, as in a
    browser."""
    found = ("", False)
    for declaration in declarations[:8192].split(";"):
        name, sep, value = declaration.partition(":")
        if not sep:
            continue
        name = name.strip().lower()
        if name not in ("background", "background-color"):
            continue
        value = value.strip().lower()
        important = value.endswith("!important")
        if important:
            value = value[:-len("!important")].strip()
        if name == "background-color":
            reduced = _color_value(value)
        elif "gradient(" in value:
            reduced = "shaded"
        else:
            # The shorthand's color, if it states one, is a
            # token of its own; everything else in it (image,
            # position, repeat) is not read. No color token
            # resets the wash to transparent.
            reduced = "plain"
            for token in re.split(r"[\s,]+", value):
                token = token.strip()
                if not token or token.startswith("url("):
                    continue
                stated = _color_value(token)
                if stated:
                    reduced = stated
                    break
                if "(" in token:
                    # A functional color the token split cut
                    # apart (``rgb(238, 238, 238)``): read it
                    # whole from where it starts.
                    stated = _color_value(
                        value[value.index(token):].split(")")[0]
                        + ")")
                    if stated:
                        reduced = stated
                        break
        if not reduced:
            continue
        if not found[0] or important or not found[1]:
            found = (reduced, important)
    return found


# The only white-space handlings a block may carry: verse or
# code set by class (``.verse { white-space: pre-wrap; }``)
# states that its line breaks are the author's, not the
# column's, and flattening them into flowing prose loses the
# lines themselves. ``pre``/``pre-wrap``/``break-spaces``
# preserve breaks and runs of spaces, ``pre-line`` preserves
# breaks while space runs still collapse, and
# ``normal``/``nowrap`` are stated, not absent, so they switch
# off preservation an enclosing element stated, as
# ``white-space`` inherits in a browser (``nowrap``'s own
# no-wrap showing is not rendered — the reader wraps to its
# column; it is read only as the switch-off it also states).
# The reader shows every preserved block at one fixed
# ``white-space:pre-wrap``, so a stated ``pre`` wraps long
# lines instead of overflowing the column and
# ``break-spaces`` shows as ``pre-wrap``. Only the allowlisted
# word survives, on the block; a ``white-space`` stated on an
# inline element or a table cell is not read, and neither is
# the ``white-space-collapse`` longhand. A
# ``<pre>`` block preserves its breaks the same way even when
# no CSS states it, as a browser's own stylesheet states
# ``pre`` for it; a stated ``normal``/``nowrap`` on the block
# or a container switches that off too.
_WHITE_SPACES = {"pre", "pre-wrap", "pre-line", "break-spaces",
                 "normal", "nowrap"}
_PRESERVED_WHITE_SPACES = {"pre", "pre-wrap", "pre-line",
                           "break-spaces"}


@dataclass(frozen=True)
class _CssAlignRule:
    """One stylesheet rule reduced to what alignment/position
    needs: a simple selector (element, classes, id — no
    combinators, pseudo-classes, or attribute selectors; a rule
    using those is not read), the property it states
    (``text-align``, ``text-align-last``,
    ``vertical-align``,
    ``list-style-type``/``list-style-position``
    (the ``list-style`` shorthand expanded to
    the two longhands it resets together),
    ``font-style``, ``font-weight``, ``text-decoration``,
    ``text-decoration-line``, ``text-decoration-style``,
    ``text-decoration-thickness``,
    ``text-decoration-color``,
    ``text-decoration-skip-ink``,
    ``text-underline-offset``,
    ``text-underline-position``,
    ``text-emphasis-style``/``text-emphasis-color``/
    ``text-emphasis-position`` (the ``text-emphasis``
    shorthand expanded to the style and colour
    longhands it resets together; it names no
    position), ``color``,
    ``text-transform``,
    ``font-variant-caps``/``font-variant-numeric``/
    ``font-variant-ligatures``/
    ``font-variant-position``/
    ``font-variant-east-asian``/
    ``font-variant-alternates``
    (the ``font-variant`` shorthand expanded to the
    six longhands it resets together),
    ``font-kerning``, ``text-justify``,
    ``line-break``, ``hanging-punctuation``,
    ``font-synthesis``,
    ``text-wrap-mode``/``text-wrap-style``
    (the ``text-wrap`` shorthand expanded to the
    two longhands it resets together),
    ``font-optical-sizing``,
    ``font-variant-emoji``, ``text-rendering``,
    ``ruby-position``, ``ruby-align``,
    ``tab-size``, ``caption-side``,
    ``empty-cells``, ``border-collapse``,
    ``table-layout``, ``border-spacing``,
    ``text-overflow``, ``font-size-adjust``,
    ``text-spacing-trim``,
    ``text-autospace``, ``unicode-bidi``,
    ``image-rendering``, ``object-fit``,
    ``object-position``, ``aspect-ratio``,
    ``image-orientation``, ``box-sizing``,
    ``text-size-adjust``,
    ``letter-spacing``,
    ``word-spacing``, ``direction``, ``text-indent``,
    ``white-space``, ``font-size``, ``font-family``, ``font-stretch``,
    ``hyphens``, ``overflow-wrap`` (the legacy
    ``word-wrap`` name read as the same property),
    ``word-break`` (its deprecated ``break-word`` value
    read as ``word-break: normal`` with
    ``overflow-wrap: anywhere``), ``writing-mode``,
    ``text-orientation``,
    ``text-combine-upright``, ``line-height``,
    ``background-color``, ``border``, ``float``,
    ``clear``, ``break-before``, ``break-after``,
    ``break-inside`` (the legacy ``page-break-*`` aliases
    read as the same properties), ``orphans``, ``widows``,
    ``column-count``,
    ``column-width`` (the ``columns`` shorthand read as
    the two longhands), ``column-rule-width``,
    ``column-rule-style``, ``column-rule-color`` (the
    ``column-rule`` shorthand read as the three
    longhands), ``column-gap`` (the ``gap`` shorthand
    read as its column component), ``column-span``,
    ``column-fill``,
    or a
    margin/padding longhand) and its
    allowlisted
    value, and its place in the cascade. Nothing else of the
    stylesheet is kept."""

    tag: str  # element name, "*" or "" for any element
    classes: frozenset
    element_id: str
    value: str
    important: bool
    order: int
    prop: str = "text-align"

    @property
    def specificity(self) -> tuple[int, int, int]:
        return (1 if self.element_id else 0, len(self.classes),
                1 if self.tag not in ("", "*") else 0)


_CSS_SELECTOR = re.compile(
    r"^(\*|[A-Za-z][A-Za-z0-9-]*)?((?:[.#][A-Za-z0-9_-]+)*)$")
_CSS_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)


def _parse_css_rules(text: str, order: int) -> list:
    """The alignment/position rules in one stylesheet, in source
    order starting at ``order`` (so later sheets cascade after
    earlier ones). At-rules (``@media``, ``@import``, …) are
    skipped whole — nothing is fetched and no conditional layout
    is evaluated — as is any rule whose selector is not a simple
    element/class/id selector or which states no valid value
    of a property this reader honours. Bounded at
    ``MAX_CSS_RULES`` rules across all of them."""
    text = _CSS_COMMENT.sub("", text[:MAX_STYLESHEET_BYTES])
    rules: list = []
    position = 0
    while len(rules) < MAX_CSS_RULES:
        opening = text.find("{", position)
        if opening < 0:
            break
        selector_text = text[position:opening]
        # A stray close or a statement at-rule (@import …;) before
        # the brace ends whatever preceded it.
        selector_text = selector_text.rsplit("}", 1)[-1]
        selector_text = selector_text.rsplit(";", 1)[-1].strip()
        if selector_text.startswith("@"):
            # Skip the at-rule's whole balanced block.
            depth = 0
            cursor = opening
            while cursor < len(text):
                if text[cursor] == "{":
                    depth += 1
                elif text[cursor] == "}":
                    depth -= 1
                    if depth == 0:
                        break
                cursor += 1
            position = cursor + 1
            continue
        closing = text.find("}", opening)
        if closing < 0:
            break
        declarations = text[opening + 1:closing]
        stated = []
        for prop, allowed in (("text-align", _ALIGNMENTS),
                              ("text-align-last",
                               _ALIGN_LAST_STATED),
                              ("vertical-align",
                               _VERTICAL_ALIGNMENTS),
                              ("font-style", _FONT_STYLES),
                              ("font-weight", _FONT_WEIGHTS),
                              ("text-decoration-line",
                               _TEXT_DECORATION_LINE_VALUES),
                              ("text-decoration-style",
                               _DECORATION_STYLES),
                              ("text-decoration-skip-ink",
                               _DECORATION_SKIP_INK_VALUES),
                              ("text-transform",
                               _TEXT_TRANSFORMS),
                              ("writing-mode", _WRITING_MODES),
                              ("text-orientation",
                               _TEXT_ORIENTATION_VALUES),
                              ("text-combine-upright",
                               _TEXT_COMBINES),
                              ("white-space", _WHITE_SPACES),
                              ("font-kerning",
                               _FONT_KERNING_VALUES),
                              ("text-justify",
                               _TEXT_JUSTIFY_VALUES),
                              ("line-break",
                               _LINE_BREAK_VALUES),
                              ("font-optical-sizing",
                               _FONT_OPTICAL_SIZING_VALUES),
                              ("font-variant-emoji",
                               _FONT_VARIANT_EMOJI_VALUES),
                              ("text-rendering",
                               _TEXT_RENDERING_VALUES),
                              ("float", _FLOATS),
                              ("clear", _CLEARS),
                              ("display", _DISPLAYS),
                              ("visibility", _VISIBILITIES)):
            value, important = _css_declaration(
                declarations, prop, allowed)
            if value:
                stated.append((prop, value, important))
        # Page breaks likewise: the modern and legacy names
        # are aliases of one property, read in declaration
        # order under either name and stored under the
        # modern one.
        for side in ("before", "after"):
            value, important = _page_break_declaration(
                declarations, side)
            if value:
                stated.append((f"break-{side}", value, important))
        # Break-inside likewise: the legacy
        # ``page-break-inside`` name is an alias of the
        # same property, read in declaration order.
        value, important = _break_inside_declaration(declarations)
        if value:
            stated.append(("break-inside", value, important))
        # Orphans/widows likewise: the rule keeps only the
        # reduced count (or the ``inherit`` marker).
        for prop in ("orphans", "widows"):
            value, important = _orphans_widows_declaration(
                declarations, prop)
            if value:
                stated.append((prop, value, important))
        # Columns likewise: the ``columns`` shorthand
        # states both longhands, read in declaration
        # order and stored under the longhand names; the
        # rule keeps only the reduced count or width step.
        for prop, (value, important) in (
                _columns_declaration(declarations).items()):
            stated.append((prop, value, important))
        # The column rule likewise: the ``column-rule``
        # shorthand states all three longhands, read in
        # declaration order and stored under the longhand
        # names; the rule keeps only the reduced style,
        # width bucket, or whether the color would show.
        for prop, (value, important) in (
                _column_rule_declaration(
                    declarations).items()):
            stated.append((prop, value, important))
        # The column gap, span, and fill likewise: the ``gap``
        # shorthand states the gap's column component,
        # read in declaration order and stored under
        # the longhand name; the rule keeps only the
        # bucketed gap step or the span/fill word.
        for reducer in (_column_gap_declaration,
                        _column_span_declaration,
                        _column_fill_declaration):
            for prop, (value, important) in (
                    reducer(declarations).items()):
                stated.append((prop, value, important))
        # The text-decoration shorthand and the thickness,
        # colour, underline-offset, underline-position,
        # ruby-position, ruby-align, tab-size,
        # caption-side, empty-cells,
        # border-collapse, table-layout,
        # border-spacing, text-overflow,
        # font-size-adjust,
        # text-spacing-trim,
        # text-autospace,
        # unicode-bidi,
        # image-rendering, object-fit,
        # object-position, aspect-ratio,
        # image-orientation,
        # box-sizing, text-size-adjust,
        # and direction
        # longhands
        # likewise:
        # their values are not single
        # allowlisted words (``initial`` states
        # the initial position, alignment, size,
        # side, or value
        # again), so they are read beside the loop
        # above; the rule keeps only the reduced
        # lines/style/thickness/colour markers, the
        # bucketed thickness step, the canonical colour,
        # the canonical offset, the canonical position,
        # the canonical alignment, the canonical
        # bounded tab size, the canonical side,
        # the canonical value, or the canonical
        # bounded border spacing.
        # The emphasis-mark longhands and shorthand are
        # read in declaration order below, the shorthand
        # expanded to the style and colour longhands it
        # resets together (it names no position), so a
        # later shorthand overrides an earlier style or
        # colour longhand in the same block and a later
        # longhand overrides the shorthand beside it.
        for prop, reducer in (
                ("text-decoration", _text_decoration_value),
                ("text-decoration-thickness",
                 _decoration_thickness_value),
                ("text-decoration-color",
                 normalize_decoration_color),
                ("color", normalize_text_color),
                ("text-underline-offset",
                 normalize_underline_offset),
                ("text-underline-position",
                 normalize_underline_position),
                ("ruby-position",
                 normalize_ruby_position),
                ("ruby-align",
                 normalize_ruby_align),
                ("tab-size",
                 normalize_tab_size),
                ("caption-side",
                 normalize_caption_side),
                ("empty-cells",
                 normalize_empty_cells),
                ("border-collapse",
                 normalize_border_collapse),
                ("table-layout",
                 normalize_table_layout),
                ("border-spacing",
                 normalize_border_spacing),
                ("text-overflow",
                 normalize_text_overflow),
                ("font-size-adjust",
                 normalize_font_size_adjust),
                ("text-spacing-trim",
                 normalize_text_spacing_trim),
                ("text-autospace",
                 normalize_text_autospace),
                ("unicode-bidi",
                 normalize_unicode_bidi),
                ("image-rendering",
                 normalize_image_rendering),
                ("object-fit",
                 normalize_object_fit),
                ("object-position",
                 normalize_object_position),
                ("aspect-ratio",
                 normalize_aspect_ratio),
                ("image-orientation",
                 normalize_image_orientation),
                ("box-sizing",
                 normalize_box_sizing),
                ("text-size-adjust",
                 _text_size_adjust_value),
                ("direction",
                 _direction_value)):
            value, important = _decoration_declaration(
                declarations, prop, reducer)
            if value:
                stated.append((prop, value, important))
        stated.extend(_emphasis_declarations(declarations))
        # The font-variant longhands and shorthand are
        # read in declaration order the same way, the
        # shorthand expanded to the caps, numeric,
        # ligature, position, east-asian, and
        # alternates longhands it resets together, so
        # a later shorthand overrides an earlier
        # longhand in the same block and a later
        # longhand overrides the shorthand beside it;
        # the rule keeps only the reduced caps word,
        # canonical numeric/ligature/east-asian
        # keywords, the reduced position word, or the
        # canonical alternates setting.
        stated.extend(
            _font_variant_declarations(declarations))
        # The text-wrap longhands and shorthand are
        # read in declaration order the same way,
        # the shorthand expanded to the mode and
        # style longhands it resets together, so a
        # later shorthand overrides an earlier
        # longhand in the same block and a later
        # longhand overrides the shorthand beside
        # it; the rule keeps only the reduced mode
        # or style word.
        stated.extend(
            _text_wrap_declarations(declarations))
        # The list-style longhands and shorthand
        # are read in declaration order the same
        # way, the shorthand expanded to the type
        # and position longhands it resets
        # together, so a later shorthand overrides
        # an earlier longhand in the same block and
        # a later longhand overrides the
        # shorthand's component beside it; the rule
        # keeps only the allowlisted marker word
        # or position keyword.
        stated.extend(
            _list_style_declarations(declarations))
        # hanging-punctuation likewise: its value is a
        # combination of keywords, not one allowlisted
        # word, so it is read beside the loop above
        # through its reducer; the rule keeps only the
        # canonical combination, or ``none`` — the
        # reset a stated ``initial`` also states.
        value, important = _decoration_declaration(
            declarations, "hanging-punctuation",
            normalize_hanging_punctuation)
        if value:
            stated.append(("hanging-punctuation", value,
                           important))
        # font-synthesis likewise: its value is a
        # combination of keywords, not one
        # allowlisted word, so it is read beside the
        # loop above through its reducer; the rule
        # keeps only the canonical combination, or
        # ``weight style`` — the reset a stated
        # ``initial`` also states.
        value, important = _decoration_declaration(
            declarations, "font-synthesis",
            normalize_font_synthesis)
        if value:
            stated.append(("font-synthesis", value,
                           important))
        # letter-spacing/word-spacing values are lengths, not
        # allowlisted words, so they are read beside the loop
        # above; the rule keeps only the reduced
        # "spaced"/"normal".
        for prop in ("letter-spacing", "word-spacing"):
            value, important = _spacing_declaration(
                declarations, prop)
            if value:
                stated.append((prop, value, important))
        # text-indent likewise: the rule keeps only the reduced
        # "indent"/"hanging"/"none".
        value, important = _indent_declaration(declarations)
        if value:
            stated.append(("text-indent", value, important))
        # font-size likewise: the rule keeps only the reduced
        # "large"/"small"/"medium".
        value, important = _font_size_declaration(declarations)
        if value:
            stated.append(("font-size", value, important))
        # line-height likewise: the rule keeps only the reduced
        # "tight"/"loose"/"normal".
        value, important = _line_height_declaration(declarations)
        if value:
            stated.append(("line-height", value, important))
        # font-family likewise: the rule keeps only the reduced
        # "mono"/"other".
        value, important = _font_family_declaration(declarations)
        if value:
            stated.append(("font-family", value, important))
        # font-stretch likewise: the rule keeps only the
        # reduced "condensed"/"expanded"/"normal".
        value, important = _font_stretch_declaration(declarations)
        if value:
            stated.append(("font-stretch", value, important))
        # hyphens likewise: the rule keeps only the reduced
        # "auto"/"none"/"manual".
        value, important = _hyphens_declaration(declarations)
        if value:
            stated.append(("hyphens", value, important))
        # Word breaking likewise: the ``word-wrap`` alias
        # and the deprecated ``word-break: break-word``
        # pair are read in declaration order and stored
        # under the modern longhand names; the rule keeps
        # only the reduced words.
        for prop, (value, important) in (
                _word_breaking_declaration(
                    declarations).items()):
            stated.append((prop, value, important))
        # opacity likewise: the rule keeps only the reduced
        # "gone"/"shown".
        value, important = _opacity_declaration(declarations)
        if value:
            stated.append(("opacity", value, important))
        # Block shading likewise: the rule keeps only the
        # reduced "shaded"/"plain".
        value, important = _background_declaration(declarations)
        if value:
            stated.append(("background-color", value, important))
        # Block border likewise: the rule keeps only the
        # reduced "bordered"/"plain".
        value, important = _border_declaration(declarations)
        if value:
            stated.append(("border", value, important))
        # Block inset likewise: the rule keeps only the
        # reduced "inset"/"none" per margin/padding longhand,
        # shorthands already expanded in declaration order.
        for prop, (value, important) in (
                _inset_declarations(declarations).items()):
            stated.append((prop, value, important))
        position = closing + 1
        if not stated:
            continue
        for selector in selector_text.split(",")[:32]:
            match = _CSS_SELECTOR.match(selector.strip())
            if match is None or not match.group(0):
                continue
            classes = frozenset(
                part[1:] for part in re.findall(
                    r"\.[A-Za-z0-9_-]+", match.group(2)))
            ids = [part[1:] for part in re.findall(
                r"#[A-Za-z0-9_-]+", match.group(2))]
            if len(ids) > 1:
                continue
            for prop, value, important in stated:
                rules.append(_CssAlignRule(
                    tag=(match.group(1) or "").lower(),
                    classes=classes,
                    element_id=ids[0] if ids else "", value=value,
                    important=important, order=order, prop=prop))
                order += 1
                if len(rules) >= MAX_CSS_RULES:
                    break
            if len(rules) >= MAX_CSS_RULES:
                break
    return rules


class _CssRuleIndex:
    """A chapter's rules indexed for cascade lookups.

    Looking a property up used to scan every rule (up to
    ``MAX_CSS_RULES``) for every element and every property, so a
    hostile book inside every stated cap — 2,000 class rules and
    a 2 MiB chapter of small paragraphs — cost minutes of CPU to
    open in the reader. The index is built once per rule list:
    rules stating the same property for the same selector are
    collapsed to their cascade winner, the rest are bucketed by
    property and then by id, by their rarest class, or as plain
    element rules whose winner per tag is precomputed, and each
    lookup is memoised on the part of the element's signature
    some rule for that property can actually see (junk classes,
    an unlisted id, or an unlisted tag cannot change the answer
    and do not defeat the memo). The cascade itself is
    unchanged: ``!important`` first, then specificity (id over
    class over element), then source order, earliest rule
    winning an exact tie, as the plain scan did."""

    _MEMO_CAP = 4096

    def __init__(self, rules: list) -> None:
        self._source = rules
        self._length = len(rules)
        # prop -> {"plain_any": entry|None, "plain_tag": {tag:
        # entry}, "by_id": {id: [entry]}, "by_class": {class:
        # [entry]}, "classes": frozenset, "tags": frozenset}
        # An entry is (cascade key, rule); the key ends with the
        # negated position so an exact tie keeps the earliest.
        self._props: dict = {}
        self._memo: dict = {}
        collapsed: dict = {}
        for position, rule in enumerate(rules):
            key = (rule.important, rule.specificity, rule.order,
                   -position)
            selector = (rule.prop, rule.tag, rule.classes,
                        rule.element_id)
            held = collapsed.get(selector)
            if held is None or key > held[0]:
                collapsed[selector] = (key, rule)
        entries = list(collapsed.values())
        class_counts: dict = {}
        for _key, rule in entries:
            for name in rule.classes:
                class_counts[(rule.prop, name)] = (
                    class_counts.get((rule.prop, name), 0) + 1)
        for entry in entries:
            _key, rule = entry
            bucket = self._props.setdefault(rule.prop, {
                "plain_any": None, "plain_tag": {}, "by_id": {},
                "by_class": {}, "classes": set(), "tags": set()})
            bucket["classes"].update(rule.classes)
            if rule.tag not in ("", "*"):
                bucket["tags"].add(rule.tag)
            if rule.element_id:
                bucket["by_id"].setdefault(
                    rule.element_id, []).append(entry)
            elif rule.classes:
                rarest = min(
                    rule.classes,
                    key=lambda name: (
                        class_counts[(rule.prop, name)], name))
                bucket["by_class"].setdefault(
                    rarest, []).append(entry)
            elif rule.tag in ("", "*"):
                held = bucket["plain_any"]
                if held is None or entry[0] > held[0]:
                    bucket["plain_any"] = entry
            else:
                held = bucket["plain_tag"].get(rule.tag)
                if held is None or entry[0] > held[0]:
                    bucket["plain_tag"][rule.tag] = entry
        for bucket in self._props.values():
            bucket["classes"] = frozenset(bucket["classes"])
            bucket["tags"] = frozenset(bucket["tags"])

    def matches(self, rules: list) -> bool:
        return rules is self._source and len(rules) == self._length

    def value(self, prop: str, tag: str,
              class_attr: str | None,
              element_id: str | None) -> tuple[str, bool]:
        bucket = self._props.get(prop)
        if bucket is None:
            return ("", False)
        classes = frozenset((class_attr or "").split()[:64])
        relevant = classes & bucket["classes"]
        seen_id = element_id if element_id in bucket["by_id"] \
            else None
        seen_tag = tag if tag in bucket["tags"] else ""
        memo_key = (prop, seen_tag, relevant, seen_id)
        found = self._memo.get(memo_key)
        if found is not None:
            return found
        candidates = []
        if bucket["plain_any"] is not None:
            candidates.append(bucket["plain_any"])
        plain_tag = bucket["plain_tag"].get(tag)
        if plain_tag is not None:
            candidates.append(plain_tag)
        if seen_id is not None:
            candidates.extend(bucket["by_id"][seen_id])
        for name in relevant:
            candidates.extend(bucket["by_class"].get(name, ()))
        best: tuple | None = None
        found = ("", False)
        for key, rule in candidates:
            if rule.tag not in ("", "*") and rule.tag != tag:
                continue
            if not rule.classes <= classes:
                continue
            if best is None or key > best:
                best = key
                found = (rule.value, rule.important)
        if len(self._memo) < self._MEMO_CAP:
            self._memo[memo_key] = found
        return found


# One chapter is read at a time, so one cached index is enough;
# holding the source list keeps its identity unambiguous, and a
# list that grows (an embedded sheet mid-chapter) is re-indexed
# by length. Alternating between two rule lists rebuilds each
# time — slower, never wrong.
_css_index_cache: _CssRuleIndex | None = None


def _sheet_value(rules: list, prop: str, tag: str,
                 class_attr: str | None,
                 element_id: str | None) -> tuple[str, bool]:
    """The ``prop`` value the chapter's stylesheets state for one
    element: ``!important`` first, then specificity (id over class
    over element), then source order, as in a browser."""
    global _css_index_cache
    if not rules:
        return ("", False)
    index = _css_index_cache
    if index is None or not index.matches(rules):
        index = _CssRuleIndex(rules)
        _css_index_cache = index
    return index.value(prop, tag, class_attr, element_id)


def _alignment(style: str | None, align_attr: str | None,
               rules: list | None = None, tag: str = "",
               class_attr: str | None = None,
               element_id: str | None = None) -> str:
    """A block's stated alignment, or "" when it states none this
    reader honours, following the browser cascade: the ``align``
    attribute is a presentational hint any stylesheet rule beats;
    a normal inline style beats normal rules; a stylesheet
    ``!important`` beats a normal inline style; an inline
    ``!important`` beats everything."""
    inline, inline_important = _text_align_declaration(style or "")
    sheet, sheet_important = _sheet_value(
        rules or [], "text-align", tag, class_attr, element_id)
    if inline and inline_important:
        return inline
    if sheet and sheet_important:
        return sheet
    if inline:
        return inline
    if sheet:
        return sheet
    # The older ``align`` attribute only ever stated the four
    # physical alignments; ``align="start"`` is not a value it
    # carries, so the logical words arrive by CSS only.
    attr = (align_attr or "").strip().lower()
    return attr if attr in ("left", "right", "center",
                            "justify") else ""


def _resolve_align_last(inherited: str, stated: str) -> str:
    """An element's effective last-line alignment: its own
    stated word where it states one, nothing where it states
    ``auto``/``initial`` (the initial value, resetting an
    inherited alignment to the reader's own last line), and
    the ``inherited`` alignment where it states none or
    ``inherit``/``unset`` — the property inherits, so
    ``unset`` inherits too."""
    if stated in _ALIGN_LAST_VALUES:
        return stated
    if stated in ("auto", "initial"):
        return ""
    return inherited if inherited in _ALIGN_LAST_VALUES else ""


def _stated_align_last(style: str | None,
                       rules: list | None = None,
                       tag: str = "",
                       class_attr: str | None = None,
                       element_id: str | None = None) -> str:
    """An element's own stated CSS ``text-align-last``,
    reduced to one of the six alignment words or a keyword
    (``auto``/``initial``/``inherit``/``unset``), or "" when
    it states none this reader honours, under the same
    cascade as alignment. Any other value — an expression, a
    vendor-prefixed spelling, ``match-parent`` — states
    nothing and resets nothing."""
    inline, inline_important = _css_declaration(
        style or "", "text-align-last", _ALIGN_LAST_STATED)
    sheet, sheet_important = _sheet_value(
        rules or [], "text-align-last", tag, class_attr,
        element_id)
    if inline and inline_important:
        return inline
    if sheet and sheet_important:
        return sheet
    return inline or sheet


def _text_align_last(style: str | None,
                     rules: list | None = None,
                     tag: str = "",
                     class_attr: str | None = None,
                     element_id: str | None = None,
                     inherited: str = "") -> str:
    """An element's effective CSS ``text-align-last``, as
    the one alignment word it stamps or "" for the initial
    ``auto``: its own stated word under the same cascade as
    alignment, or the ``inherited`` alignment where it
    states none or ``inherit``/``unset``, as the property
    inherits — a container's or the chapter's last-line
    alignment holds for the blocks inside it until a nearer
    element states its own, and a stated ``auto``/``initial``
    there resets it."""
    return _resolve_align_last(
        inherited,
        _stated_align_last(style, rules, tag, class_attr,
                           element_id))


def _vertical_align(style: str | None,
                    rules: list | None = None, tag: str = "",
                    class_attr: str | None = None,
                    element_id: str | None = None) -> str:
    """An element's stated CSS ``vertical-align``, reduced to
    "sup", "sub", "baseline", or "" when it states none this
    reader honours, under the same cascade as alignment: a
    normal inline style beats normal rules, a stylesheet
    ``!important`` beats a normal inline style, an inline
    ``!important`` beats everything."""
    inline, inline_important = _css_declaration(
        style or "", "vertical-align", _VERTICAL_ALIGNMENTS)
    sheet, sheet_important = _sheet_value(
        rules or [], "vertical-align", tag, class_attr, element_id)
    if inline and inline_important:
        value = inline
    elif sheet and sheet_important:
        value = sheet
    elif inline:
        value = inline
    else:
        value = sheet
    return _VERTICAL_ALIGNMENTS.get(value, "")


def _cascaded(style: str | None, prop: str, allowed,
              rules: list | None, tag: str,
              class_attr: str | None,
              element_id: str | None) -> str:
    """One CSS property's stated value for an element under the
    browser cascade (inline ``!important`` > sheet ``!important``
    > inline > sheet), or "" when nothing states a value this
    reader honours."""
    inline, inline_important = _css_declaration(
        style or "", prop, allowed)
    sheet, sheet_important = _sheet_value(
        rules or [], prop, tag, class_attr, element_id)
    if inline and inline_important:
        return inline
    if sheet and sheet_important:
        return sheet
    return inline or sheet


def _cascaded_decoration(style: str | None, prop: str,
                         reducer, rules: list | None,
                         tag: str, class_attr: str | None,
                         element_id: str | None) -> str:
    """One reduced decoration property's stated value for
    an element under the same cascade as ``_cascaded`` —
    the shorthand and the thickness longhand, whose inline
    values reduce through ``reducer`` and whose stylesheet
    rules already keep only the reduced value."""
    inline, inline_important = _decoration_declaration(
        style or "", prop, reducer)
    sheet, sheet_important = _sheet_value(
        rules or [], prop, tag, class_attr, element_id)
    if inline and inline_important:
        return inline
    if sheet and sheet_important:
        return sheet
    return inline or sheet


def _font_emphasis(style: str | None,
                   rules: list | None = None, tag: str = "",
                   class_attr: str | None = None,
                   element_id: str | None = None) -> tuple:
    """An element's stated CSS emphasis as (em, strong, s, u,
    overline) states, each "", "on", or "off": ``font-style:
    italic``/``oblique`` is "on" and ``normal`` is "off";
    ``font-weight: bold``/``bolder``/600-900 is "on" and
    ``normal``/100-500 is "off"; a stated ``text-decoration``
    switches each named line (``line-through``/``underline``/
    ``overline``) "on" and ``none`` switches all three "off"
    (the ``text-decoration-line`` longhand, when stated, wins
    over the shorthand), all under the same cascade as
    alignment. "" states nothing, so the tag and inheritance
    hold — a stated line adds to an inherited one, as in a
    browser."""
    font_style = _cascaded(style, "font-style", _FONT_STYLES,
                           rules, tag, class_attr, element_id)
    font_weight = _cascaded(style, "font-weight", _FONT_WEIGHTS,
                            rules, tag, class_attr, element_id)
    em = ("on" if font_style in ("italic", "oblique")
          else "off" if font_style == "normal" else "")
    strong = ("on" if font_weight in ("bold", "bolder", "600",
                                      "700", "800", "900")
              else "off" if font_weight else "")
    decoration = _cascaded(
        style, "text-decoration-line",
        _TEXT_DECORATION_LINE_VALUES, rules, tag,
        class_attr, element_id) or _cascaded_decoration(
        style, "text-decoration", _text_decoration_value,
        rules, tag, class_attr, element_id)
    lines = tuple(
        "on" if line in decoration.split()
        else "off" if "none" in decoration.split() else ""
        for line in ("line-through", "underline", "overline"))
    return (em, strong) + lines


def _text_transform(style: str | None,
                    rules: list | None = None, tag: str = "",
                    class_attr: str | None = None,
                    element_id: str | None = None) -> str:
    """An element's stated CSS ``text-transform``, reduced to
    "upper", "lower", "capitalize", "none", or "" when it
    states none this reader honours, under the same cascade as
    alignment. ``none`` is stated, not absent: it returns words
    an enclosing element transformed to their own casing."""
    value = _cascaded(style, "text-transform", _TEXT_TRANSFORMS,
                      rules, tag, class_attr, element_id)
    return _TEXT_TRANSFORMS.get(value, "")


def _float(style: str | None,
           rules: list | None = None, tag: str = "",
           class_attr: str | None = None,
           element_id: str | None = None) -> str:
    """An element's stated CSS ``float``, reduced to
    "float-left", "float-right", "none", or "" when it states
    none this reader honours, under the same cascade as
    alignment. "none" is stated, not absent: it returns words
    an enclosing element floated to the flow."""
    value = _cascaded(style, "float", _FLOATS,
                      rules, tag, class_attr, element_id)
    return _FLOATS.get(value, "")


def _clear(style: str | None,
           rules: list | None = None, tag: str = "",
           class_attr: str | None = None,
           element_id: str | None = None) -> str:
    """An element's stated CSS ``clear``, reduced to "left",
    "right", "both", "none", or "" when it states none this
    reader honours, under the same cascade as alignment.
    "none" is stated, not absent: it overrides a stylesheet
    clear on the same element, though it does not undo a
    cleared container around it — that container's box has
    already started below the float, as in a browser."""
    value = _cascaded(style, "clear", _CLEARS,
                      rules, tag, class_attr, element_id)
    return _CLEARS.get(value, "")


def _union_clear(first: str, second: str) -> str:
    """Two clears combined: a container clearing the left and
    its first block clearing the right starts below floats on
    both sides. "none" and "" clear nothing and add nothing."""
    sides = set()
    for clear in (first, second):
        if clear == "both":
            sides.update(("left", "right"))
        elif clear in ("left", "right"):
            sides.add(clear)
    if sides == {"left", "right"}:
        return "both"
    return sides.pop() if sides else ""


def _page_break_declaration(
        declarations: str, side: str) -> tuple[str, bool]:
    """The ``break-<side>`` a declaration block states, as
    (value, important), or ("", False). The legacy
    ``page-break-<side>`` name is an alias of the same
    property, so both names are read in declaration order
    and the last valid one wins within one importance, as
    in a browser; only allowlisted values are kept."""
    names = (f"break-{side}", f"page-break-{side}")
    found = ("", False)
    for declaration in declarations[:8192].split(";"):
        name, sep, value = declaration.partition(":")
        if not sep or name.strip().lower() not in names:
            continue
        value = value.strip().lower()
        important = value.endswith("!important")
        if important:
            value = value[:-len("!important")].strip()
        if value in _PAGE_BREAKS and (important or not found[1]):
            found = (value, important)
    return found


def _page_break(style: str | None,
                rules: list | None = None, tag: str = "",
                class_attr: str | None = None,
                element_id: str | None = None,
                side: str = "before") -> str:
    """An element's stated CSS ``break-before`` or
    ``break-after`` (``side``), reduced to "page", "none",
    or "" when it states none this reader honours, under
    the same cascade as alignment. "none" is stated, not
    absent: ``auto``/``avoid``/``none`` override a
    stylesheet break on the same element, though they do
    not undo a break an enclosing container or a preceding
    block already stated (see _PAGE_BREAKS)."""
    inline, inline_important = _page_break_declaration(
        style or "", side)
    sheet, sheet_important = _sheet_value(
        rules or [], f"break-{side}", tag, class_attr, element_id)
    if inline and inline_important:
        value = inline
    elif sheet and sheet_important:
        value = sheet
    else:
        value = inline or sheet
    return _PAGE_BREAKS.get(value, "")


def _break_inside_declaration(
        declarations: str) -> tuple[str, bool]:
    """The ``break-inside`` a declaration block states,
    as (value, important), or ("", False). The legacy
    ``page-break-inside`` name is an alias of the same
    property, so both names are read in declaration
    order and the last valid one wins within one
    importance, as in a browser; the legacy name states
    only ``auto``/``avoid``, the modern one also
    ``avoid-page``/``avoid-column``. Only allowlisted
    values are kept."""
    found = ("", False)
    for declaration in declarations[:8192].split(";"):
        name, sep, value = declaration.partition(":")
        if not sep:
            continue
        name = name.strip().lower()
        if name == "break-inside":
            allowed = _BREAK_INSIDE_STATED
        elif name == "page-break-inside":
            allowed = {"auto", "avoid"}
        else:
            continue
        value = value.strip().lower()
        important = value.endswith("!important")
        if important:
            value = value[:-len("!important")].strip()
        if value in allowed and (important or not found[1]):
            found = (value, important)
    return found


def _break_inside(style: str | None,
                  rules: list | None = None, tag: str = "",
                  class_attr: str | None = None,
                  element_id: str | None = None) -> str:
    """An element's stated CSS ``break-inside`` (or the
    legacy ``page-break-inside``), reduced to "avoid",
    "avoid-page", "avoid-column", or "" when it states
    none this reader honours, under the same cascade as
    alignment. A stated ``auto`` is the reset on that
    element — it overrides a stylesheet value there —
    and states nothing further (see _BREAK_INSIDE_VALUES
    for how a container's ask is carried)."""
    inline, inline_important = _break_inside_declaration(
        style or "")
    sheet, sheet_important = _sheet_value(
        rules or [], "break-inside", tag, class_attr, element_id)
    if inline and inline_important:
        value = inline
    elif sheet and sheet_important:
        value = sheet
    else:
        value = inline or sheet
    return value if value in _BREAK_INSIDE_VALUES else ""


def _orphans_widows_declaration(
        declarations: str, prop: str) -> tuple[str, bool]:
    """The ``orphans`` or ``widows`` a declaration block
    states, as (value, important), or ("", False). Only
    a positive integer count from 1 to 10 is kept,
    ``initial`` as the initial 2, and ``inherit``/
    ``unset`` as the ``inherit`` marker (both properties
    inherit, so ``unset`` inherits too); zero, a
    negative, fractional, huge, or non-integer count
    states nothing and resets nothing, as an invalid
    declaration does in a browser. The last valid
    declaration wins within one importance."""
    found = ("", False)
    for declaration in declarations[:8192].split(";"):
        name, sep, value = declaration.partition(":")
        if not sep or name.strip().lower() != prop:
            continue
        value = value.strip().lower()
        important = value.endswith("!important")
        if important:
            value = value[:-len("!important")].strip()
        if value == "initial":
            reduced = "2"
        elif value in ("inherit", "unset"):
            reduced = "inherit"
        else:
            digits = value[1:] if value[:1] in ("+", "-") \
                else value
            digits = digits.lstrip("0")
            if not digits.isdigit() or len(digits) > 2:
                continue
            count = int(digits)
            if value.startswith("-") or not 1 <= count <= 10:
                continue
            reduced = str(count)
        if important or not found[1]:
            found = (reduced, important)
    return found


def _orphans_widows(style: str | None,
                    rules: list | None = None, tag: str = "",
                    class_attr: str | None = None,
                    element_id: str | None = None,
                    inherited: tuple = ("", "")) -> tuple:
    """An element's effective CSS (orphans, widows):
    its own stated count for each property under the
    same cascade as alignment, or the ``inherited``
    count where it states none or ``inherit`` — both
    properties inherit, so a container's or the
    chapter's count holds for the blocks inside it
    until a nearer element states its own. A stated
    2 (or ``initial``) is kept here as the reset it
    is; stamping suppresses it, as 2 is the initial
    value the reader already shows."""
    stated = []
    for prop in ("orphans", "widows"):
        inline, inline_important = \
            _orphans_widows_declaration(style or "", prop)
        sheet, sheet_important = _sheet_value(
            rules or [], prop, tag, class_attr, element_id)
        if inline and inline_important:
            stated.append(inline)
        elif sheet and sheet_important:
            stated.append(sheet)
        else:
            stated.append(inline or sheet)
    return _merge_orphans_widows(inherited, tuple(stated))


_COLUMN_COUNT_TOKEN = re.compile(r"^\+?(\d{1,3})$")
_COLUMN_WIDTH_TOKEN = re.compile(
    r"^(\d+(?:\.\d+)?|\.\d+)(px|em|rem|pt|pc|in|cm|mm|ch|ex)$")
# Approximate em per unit, as the thickness conversion
# reckons: px against a 16px base, pt at 4/3px.
_COLUMN_WIDTH_EM = {"px": 1 / 16, "em": 1.0, "rem": 1.0,
                    "pt": 1 / 12, "pc": 1.0, "in": 6.0,
                    "cm": 96 / 2.54 / 16, "mm": 96 / 25.4 / 16,
                    "ch": 0.5, "ex": 0.5, "q": 96 / 101.6 / 16}
_COLUMN_RULE_WIDTH_TOKEN = re.compile(
    r"^(\d+(?:\.\d+)?|\.\d+)"
    r"(px|em|rem|pt|pc|in|cm|mm|ch|ex|q)?$")


def _column_count_token(token: str) -> str | None:
    """One ``column-count`` token reduced: "auto", "1" to
    "4" (a stated 5-12 clamped to "4"), or None when the
    token states no count this reader honours — zero, a
    negative or fractional count, or a huge one is not a
    column count a book can mean here, and an invalid
    declaration states nothing, as in a browser."""
    if token == "auto":
        return "auto"
    match = _COLUMN_COUNT_TOKEN.match(token)
    if match is None:
        return None
    count = int(match.group(1))
    if count < 1 or count > 12:
        return None
    return str(min(count, 4))


def _column_width_token(token: str) -> str | None:
    """One ``column-width`` token reduced: "auto", a
    bucketed "w10"/"w14"/"w18"/"w24" step, or None. The
    stated length is converted approximately to em and
    bucketed, never kept; zero, a negative, a percentage
    (not a length here), or a unitless value states
    nothing, as in a browser."""
    if token == "auto":
        return "auto"
    match = _COLUMN_WIDTH_TOKEN.match(token)
    if match is None:
        return None
    em = float(match.group(1)) * _COLUMN_WIDTH_EM[match.group(2)]
    if em <= 0:
        return None
    for step, ceiling in ((10, 12), (14, 16), (18, 21)):
        if em < ceiling:
            return f"w{step}"
    return "w24"


def _columns_declaration(declarations: str) -> dict:
    """The column longhands a declaration block states,
    as {property: (value, important)}: ``column-count``,
    ``column-width``, and the ``columns`` shorthand
    (which states both longhands, resetting the one it
    omits to ``auto``) read in declaration order, the
    last valid declaration winning within one importance,
    as in a browser. Only reduced values are kept; an
    invalid declaration — a huge count, a url, an
    expression, two counts in the shorthand — states
    nothing and resets nothing."""
    found: dict = {}
    for declaration in declarations[:8192].split(";"):
        name, sep, value = declaration.partition(":")
        if not sep:
            continue
        name = name.strip().lower()
        if name not in ("column-count", "column-width",
                        "columns"):
            continue
        value = value.strip().lower()
        important = value.endswith("!important")
        if important:
            value = value[:-len("!important")].strip()
        stated: dict = {}
        if name == "column-count":
            count = _column_count_token(value)
            if count is not None:
                stated["column-count"] = count
        elif name == "column-width":
            width = _column_width_token(value)
            if width is not None:
                stated["column-width"] = width
        else:
            tokens = value.split()
            if not 1 <= len(tokens) <= 2:
                continue
            count = width = None
            valid = True
            for token in tokens:
                as_count = _column_count_token(token)
                as_width = _column_width_token(token)
                if token == "auto":
                    continue  # fills whichever is omitted
                if as_count is not None and count is None:
                    count = as_count
                elif as_width is not None and width is None:
                    width = as_width
                else:
                    valid = False
                    break
            if not valid:
                continue
            stated["column-count"] = count or "auto"
            stated["column-width"] = width or "auto"
        for prop, reduced in stated.items():
            if important or not found.get(prop, ("", False))[1]:
                found[prop] = (reduced, important)
    return found


def _column_rule_width_token(token: str) -> str | None:
    """One ``column-rule-width`` token reduced: "thin",
    "medium", "thick", "zero", or None. A stated length
    is converted approximately to em and bucketed
    (about a pixel is thin, a few pixels medium, more
    thick), never kept; a negative, a percentage (not a
    length here), or a unitless nonzero value states
    nothing, as in a browser."""
    if token in _COLUMN_RULE_WIDTHS:
        return token
    match = _COLUMN_RULE_WIDTH_TOKEN.match(token)
    if match is None:
        return None
    amount = float(match.group(1))
    if amount == 0:
        return "zero"
    if not match.group(2):
        return None
    em = amount * _COLUMN_WIDTH_EM[match.group(2)]
    if em <= 0.09:
        return "thin"
    if em <= 0.28:
        return "medium"
    return "thick"


def _column_rule_color_token(token: str) -> str | None:
    """One ``column-rule-color`` token reduced to "some"
    (a color that would show), "clear" (transparent, or
    almost no alpha — stated, not absent), or None when
    it is not a color this reader honours. The color
    itself is never kept: the reader draws the rule in
    its own text color."""
    if token == "transparent":
        return "clear"
    if token == "currentcolor" or token in _NAMED_COLORS:
        return "some"
    match = _HEX_COLOR.fullmatch(token)
    if match is not None:
        digits = match.group(1)
        if len(digits) == 4:
            alpha = int(digits[3] * 2, 16)
        elif len(digits) == 8:
            alpha = int(digits[6:8], 16)
        elif len(digits) in (3, 6):
            alpha = 255
        else:
            return None
        return "clear" if alpha <= 25 else "some"
    match = _RGB_COLOR.fullmatch(token)
    if match is not None:
        return ("some" if _alpha_shows(match.group(4))
                else "clear")
    match = _HSL_COLOR.fullmatch(token)
    if match is not None:
        return ("some" if _alpha_shows(match.group(3))
                else "clear")
    return None


def _column_rule_component(token: str) -> tuple[str, str]:
    """One ``column-rule`` shorthand token as (longhand,
    reduced value), or ("", "") when it is not a token
    this reader honours."""
    if token in _COLUMN_RULE_STYLES or token in (
            "none", "hidden"):
        return ("column-rule-style", token)
    width = _column_rule_width_token(token)
    if width is not None:
        return ("column-rule-width", width)
    color = _column_rule_color_token(token)
    if color is not None:
        return ("column-rule-color", color)
    return ("", "")


def _column_rule_declaration(declarations: str) -> dict:
    """The column-rule longhands a declaration block
    states, as {property: (value, important)}:
    ``column-rule-width``, ``column-rule-style``,
    ``column-rule-color``, and the ``column-rule``
    shorthand (which states all three longhands,
    resetting the ones it omits to their initial
    medium/none/currentcolor) read in declaration
    order, the last valid declaration winning within
    one importance, as in a browser. Only reduced
    values are kept; an invalid declaration — a url,
    an expression, a component stated twice in the
    shorthand, a vendor-prefixed spelling — states
    nothing and resets nothing."""
    found: dict = {}
    for declaration in declarations[:8192].split(";"):
        name, sep, value = declaration.partition(":")
        if not sep:
            continue
        name = name.strip().lower()
        if name not in ("column-rule", "column-rule-width",
                        "column-rule-style",
                        "column-rule-color"):
            continue
        value = value.strip().lower()
        important = value.endswith("!important")
        if important:
            value = value[:-len("!important")].strip()
        stated: dict = {}
        if name == "column-rule":
            tokens = _border_tokens(value)
            if not 1 <= len(tokens) <= 3:
                continue
            for token in tokens:
                prop, reduced = _column_rule_component(token)
                if not prop or prop in stated:
                    stated = {}
                    break
                stated[prop] = reduced
            if not stated:
                continue
            stated.setdefault("column-rule-width", "medium")
            stated.setdefault("column-rule-style", "none")
            stated.setdefault("column-rule-color", "some")
        elif name == "column-rule-width":
            width = _column_rule_width_token(value)
            if width is None:
                continue
            stated[name] = width
        elif name == "column-rule-style":
            if value not in _COLUMN_RULE_STYLES and value not in (
                    "none", "hidden"):
                continue
            stated[name] = value
        else:
            color = _column_rule_color_token(value)
            if color is None:
                continue
            stated[name] = color
        for prop, reduced in stated.items():
            if important or not found.get(prop, ("", False))[1]:
                found[prop] = (reduced, important)
    return found


def _column_rule(style: str | None,
                 rules: list | None = None, tag: str = "",
                 class_attr: str | None = None,
                 element_id: str | None = None) -> str:
    """An element's stated rule between its columns,
    reduced to "<style>-<width>" or "" when it states
    none that would show, under the same cascade as
    the columns themselves, each longhand cascading on
    its own (the shorthand having stated all three).
    A stated ``none``/``hidden`` style, a zero width,
    or a transparent color shows no rule, as in a
    browser; the stated color is never kept."""
    inline = _column_rule_declaration(style or "")
    stated = {}
    for prop in ("column-rule-width", "column-rule-style",
                 "column-rule-color"):
        inline_value, inline_important = inline.get(
            prop, ("", False))
        sheet, sheet_important = _sheet_value(
            rules or [], prop, tag, class_attr, element_id)
        if inline_value and inline_important:
            stated[prop] = inline_value
        elif sheet and sheet_important:
            stated[prop] = sheet
        else:
            stated[prop] = inline_value or sheet
    rule_style = stated["column-rule-style"]
    width = stated["column-rule-width"] or "medium"
    if (rule_style in _COLUMN_RULE_STYLES
            and width in _COLUMN_RULE_WIDTHS
            and stated["column-rule-color"] != "clear"):
        return f"{rule_style}-{width}"
    return ""


_COLUMN_GAP_TOKEN = re.compile(
    r"^(\d+(?:\.\d+)?|\.\d+)"
    r"(px|em|rem|pt|pc|in|cm|mm|ch|ex|q|%)?$")


def _column_gap_token(token: str) -> str | None:
    """One ``column-gap`` token reduced: a bucketed
    "g0"/"g05"/"g1"/"g2"/"g3"/"g4" step, or None.
    ``normal`` is the one-em step; a stated length is
    converted approximately to em and bucketed, a
    stated percentage reckoned against a nominal
    forty-em container, and a wider gap clamped to
    the widest step — the stated value itself is
    never kept. A negative, a unitless nonzero value,
    or a viewport unit (whose size this reader does
    not know) states nothing, as in a browser."""
    if token == "normal":
        return "g1"
    match = _COLUMN_GAP_TOKEN.match(token)
    if match is None:
        return None
    amount = float(match.group(1))
    if amount == 0:
        return "g0"
    if not match.group(2):
        return None
    if match.group(2) == "%":
        em = amount * 0.4
    else:
        em = amount * _COLUMN_WIDTH_EM[match.group(2)]
    for step, ceiling in (("g05", 0.75), ("g1", 1.5),
                          ("g2", 2.5), ("g3", 3.5)):
        if em < ceiling:
            return step
    return "g4"


def _column_gap_declaration(declarations: str) -> dict:
    """The column gap a declaration block states, as
    {"column-gap": (value, important)}: the longhand
    and the ``gap`` shorthand (one value stating both
    gaps, two stating row then column; only the
    column component is kept) read in declaration
    order, the last valid declaration winning within
    one importance, as in a browser. Only the
    bucketed step is kept; an invalid declaration —
    a url, an expression, a negative or unitless
    length, an invalid row component in the
    shorthand — states nothing and resets nothing."""
    found: dict = {}
    for declaration in declarations[:8192].split(";"):
        name, sep, value = declaration.partition(":")
        if not sep:
            continue
        name = name.strip().lower()
        if name not in ("column-gap", "gap"):
            continue
        value = value.strip().lower()
        important = value.endswith("!important")
        if important:
            value = value[:-len("!important")].strip()
        tokens = value.split()
        if name == "column-gap":
            if len(tokens) != 1:
                continue
            reduced = _column_gap_token(tokens[0])
        else:
            if not 1 <= len(tokens) <= 2:
                continue
            parts = [_column_gap_token(token)
                     for token in tokens]
            if any(part is None for part in parts):
                continue
            reduced = parts[-1]
        if reduced is None:
            continue
        if important or not found.get(
                "column-gap", ("", False))[1]:
            found["column-gap"] = (reduced, important)
    return found


def _column_span_declaration(declarations: str) -> dict:
    """The column span a declaration block states, as
    {"column-span": (value, important)}: only
    ``all``/``none``, read in declaration order, the
    last valid declaration winning within one
    importance, as in a browser. Any other value —
    an expression, a vendor-prefixed spelling —
    states nothing and resets nothing."""
    found: dict = {}
    for declaration in declarations[:8192].split(";"):
        name, sep, value = declaration.partition(":")
        if not sep:
            continue
        if name.strip().lower() != "column-span":
            continue
        value = value.strip().lower()
        important = value.endswith("!important")
        if important:
            value = value[:-len("!important")].strip()
        if value not in ("all", "none"):
            continue
        if important or not found.get(
                "column-span", ("", False))[1]:
            found["column-span"] = (value, important)
    return found


def _column_fill_declaration(declarations: str) -> dict:
    """The column fill a declaration block states, as
    {"column-fill": (value, important)}: only
    ``balance``/``auto``/``balance-all``, read in
    declaration order, the last valid declaration
    winning within one importance, as in a browser.
    Any other value — an expression, a vendor-prefixed
    spelling — states nothing and resets nothing."""
    found: dict = {}
    for declaration in declarations[:8192].split(";"):
        name, sep, value = declaration.partition(":")
        if not sep:
            continue
        if name.strip().lower() != "column-fill":
            continue
        value = value.strip().lower()
        important = value.endswith("!important")
        if important:
            value = value[:-len("!important")].strip()
        if value not in ("balance",) + _COLUMN_FILLS:
            continue
        if important or not found.get(
                "column-fill", ("", False))[1]:
            found["column-fill"] = (value, important)
    return found


def _cascaded_reduced(prop: str, inline: dict,
                      rules: list | None, tag: str,
                      class_attr: str | None,
                      element_id: str | None) -> str:
    """One reduced property under the same cascade as
    the columns themselves: inline ``!important``
    over sheet ``!important`` over inline over sheet."""
    inline_value, inline_important = inline.get(
        prop, ("", False))
    sheet, sheet_important = _sheet_value(
        rules or [], prop, tag, class_attr, element_id)
    if inline_value and inline_important:
        return inline_value
    if sheet and sheet_important:
        return sheet
    return inline_value or sheet


def _column_gap(style: str | None,
                rules: list | None = None, tag: str = "",
                class_attr: str | None = None,
                element_id: str | None = None) -> str:
    """An element's stated gap between its columns,
    reduced to a bucketed step or "" when it states
    none this reader honours, under the same cascade
    as the columns themselves."""
    return _cascaded_reduced(
        "column-gap",
        _column_gap_declaration(style or ""),
        rules, tag, class_attr, element_id)


def _column_span(style: str | None,
                 rules: list | None = None, tag: str = "",
                 class_attr: str | None = None,
                 element_id: str | None = None) -> bool:
    """Whether an element states ``column-span: all``
    under the same cascade as the columns
    themselves; a stated ``none`` resets a
    stylesheet ``all`` on the same element."""
    return _cascaded_reduced(
        "column-span",
        _column_span_declaration(style or ""),
        rules, tag, class_attr, element_id) == "all"


def _column_fill(style: str | None,
                 rules: list | None = None, tag: str = "",
                 class_attr: str | None = None,
                 element_id: str | None = None) -> str:
    """An element's stated column fill, reduced to
    "auto"/"balance-all" or "" when it states none
    this reader honours beyond the initial
    ``balance``, under the same cascade as the
    columns themselves; a stated ``balance`` resets
    a stylesheet ``auto`` on the same element."""
    fill = _cascaded_reduced(
        "column-fill",
        _column_fill_declaration(style or ""),
        rules, tag, class_attr, element_id)
    return fill if fill in _COLUMN_FILLS else ""


def _columns(style: str | None,
             rules: list | None = None, tag: str = "",
             class_attr: str | None = None,
             element_id: str | None = None) -> str:
    """An element's stated multi-column layout, reduced
    to one of _COLUMN_KINDS or "" when it states none
    this reader honours, under the same cascade as
    alignment, each longhand cascading on its own (the
    shorthand having stated both). A stated count of 1
    is a single column whatever width is also stated,
    as in a browser; ``auto``/``auto`` likewise. A
    width alone states as many columns of about that
    width as fit. A visible stated ``column-rule`` on
    the same element rides in the kind after a colon
    and a stated ``column-gap`` after a tilde (the
    reader's default step unstated) and a stated
    ``column-fill`` after an equals sign (the initial
    ``balance`` unstated); a rule, gap, or fill
    without columns states nothing here, so it never
    undoes an enclosing container's kind. An element
    stating no columns of its own but
    ``column-span: all`` is the kind ``span``: it
    stands across an enclosing container's columns
    instead of sitting in one of them."""
    inline = _columns_declaration(style or "")
    stated = {}
    for prop in ("column-count", "column-width"):
        inline_value, inline_important = inline.get(
            prop, ("", False))
        sheet, sheet_important = _sheet_value(
            rules or [], prop, tag, class_attr, element_id)
        if inline_value and inline_important:
            stated[prop] = inline_value
        elif sheet and sheet_important:
            stated[prop] = sheet
        else:
            stated[prop] = inline_value or sheet
    count = stated["column-count"]
    width = stated["column-width"]
    if count in ("2", "3", "4"):
        base = (count + width
                if width in ("w10", "w18", "w24") else count)
    elif count in ("", "auto") and width.startswith("w"):
        base = width
    elif _column_span(style, rules, tag, class_attr,
                      element_id):
        return "span"
    else:
        return ""
    rule = _column_rule(style, rules, tag, class_attr,
                        element_id)
    kind = f"{base}:{rule}" if rule else base
    gap = _column_gap(style, rules, tag, class_attr,
                      element_id)
    if gap in _COLUMN_GAP_STEPS:
        kind = f"{kind}~{gap}"
    fill = _column_fill(style, rules, tag, class_attr,
                        element_id)
    if fill in _COLUMN_FILLS:
        kind = f"{kind}={fill}"
    return kind


def _cell_columns(style: str | None,
                  rules: list | None = None, tag: str = "",
                  class_attr: str | None = None,
                  element_id: str | None = None) -> str:
    """A cell's own stated multi-column layout, as
    _columns reduces it — except a stated
    ``column-span``, which is not read on a cell: a
    cell is no child of a multi-column box, so its
    span stands it across nothing."""
    kind = _columns(style, rules, tag, class_attr,
                    element_id)
    return "" if kind == "span" else kind


def _stamp_columns(blocks: list, kind: str) -> None:
    """Stamp a container's column kind on each block it
    holds that no inner container has already stamped —
    the innermost stated container wins, as the blocks
    sit in its columns, not the outer one's."""
    if kind not in _COLUMN_KINDS:
        return
    for block in blocks:
        if (isinstance(block, (EpubParagraph, EpubDetails,
                               EpubFigure, EpubImage))
                and not getattr(block, "columns", "")):
            block.columns = kind


def _font_variant(style: str | None,
                  rules: list | None = None, tag: str = "",
                  class_attr: str | None = None,
                  element_id: str | None = None) -> tuple:
    """An element's stated CSS font variant as the
    (``font-variant-caps``, ``font-variant-numeric``,
    ``font-variant-ligatures``,
    ``font-variant-position``,
    ``font-variant-east-asian``,
    ``font-variant-alternates``) sextuple it states
    — each "" when it states none this reader
    honours, ``normal`` the stated reset — under the
    same cascade as alignment. The ``font-variant``
    shorthand states the six longhands together
    and resets the ones it omits, so declaration
    order decides between a shorthand and a longhand
    beside it, inline and in a stylesheet block alike
    (see ``_font_variant_declarations``). Across the
    inline style and the sheets, inline
    ``!important`` beats sheet ``!important`` beats
    inline beats sheet, per longhand. ``normal`` is
    stated, not absent: it switches off small caps,
    a numeric setting, a ligature setting, a variant
    position, an east-asian setting, or an
    alternates setting an enclosing element
    stated."""
    inline = {prop: (value, important)
              for prop, value, important in
              _font_variant_declarations(style or "")}
    stated = []
    for prop in ("font-variant-caps",
                 "font-variant-numeric",
                 "font-variant-ligatures",
                 "font-variant-position",
                 "font-variant-east-asian",
                 "font-variant-alternates"):
        inline_value, inline_important = inline.get(
            prop, ("", False))
        sheet, sheet_important = _sheet_value(
            rules or [], prop, tag, class_attr,
            element_id)
        if inline_value and inline_important:
            stated.append(inline_value)
        elif sheet and sheet_important:
            stated.append(sheet)
        else:
            stated.append(inline_value or sheet)
    return tuple(stated)


def _font_variant_caps(style: str | None,
                       rules: list | None = None, tag: str = "",
                       class_attr: str | None = None,
                       element_id: str | None = None) -> str:
    """The caps first of ``_font_variant``."""
    return _font_variant(
        style, rules, tag, class_attr, element_id)[0]


def _font_variant_numeric(style: str | None,
                          rules: list | None = None,
                          tag: str = "",
                          class_attr: str | None = None,
                          element_id: str | None = None) -> str:
    """The numeric second of ``_font_variant``."""
    return _font_variant(
        style, rules, tag, class_attr, element_id)[1]


def _font_variant_ligatures(style: str | None,
                            rules: list | None = None,
                            tag: str = "",
                            class_attr: str | None = None,
                            element_id: str | None = None) -> str:
    """The ligature third of ``_font_variant``."""
    return _font_variant(
        style, rules, tag, class_attr, element_id)[2]


def _font_variant_position(style: str | None,
                           rules: list | None = None,
                           tag: str = "",
                           class_attr: str | None = None,
                           element_id: str | None = None) -> str:
    """The position fourth of ``_font_variant``."""
    return _font_variant(
        style, rules, tag, class_attr, element_id)[3]


def _font_variant_east_asian(style: str | None,
                             rules: list | None = None,
                             tag: str = "",
                             class_attr: str | None = None,
                             element_id: str | None = None
                             ) -> str:
    """The east-asian fifth of ``_font_variant``."""
    return _font_variant(
        style, rules, tag, class_attr, element_id)[4]


def _font_variant_alternates(style: str | None,
                             rules: list | None = None,
                             tag: str = "",
                             class_attr: str | None = None,
                             element_id: str | None = None
                             ) -> str:
    """The alternates sixth of ``_font_variant``."""
    return _font_variant(
        style, rules, tag, class_attr, element_id)[5]


def _font_kerning(style: str | None,
                  rules: list | None = None, tag: str = "",
                  class_attr: str | None = None,
                  element_id: str | None = None) -> str:
    """An element's stated CSS ``font-kerning``, one
    of ``_FONT_KERNING_VALUES`` or "" when it states
    none this reader honours, under the same cascade
    as alignment. ``auto`` is stated, not absent: it
    switches off a kerning setting an enclosing
    element stated, as ``font-kerning`` inherits."""
    return _cascaded(style, "font-kerning",
                     _FONT_KERNING_VALUES, rules, tag,
                     class_attr, element_id)


def _text_justify(style: str | None,
                  rules: list | None = None, tag: str = "",
                  class_attr: str | None = None,
                  element_id: str | None = None) -> str:
    """An element's stated CSS ``text-justify``, one
    of ``_TEXT_JUSTIFY_VALUES`` or "" when it states
    none this reader honours, under the same cascade
    as alignment. ``auto`` (and ``initial``, the same
    reset) is stated, not absent: it switches off a
    text-justify setting an enclosing element
    stated, as ``text-justify`` inherits;
    ``inherit``/``unset`` state nothing, so the
    enclosing setting is kept."""
    return _cascaded(style, "text-justify",
                     _TEXT_JUSTIFY_VALUES, rules, tag,
                     class_attr, element_id)


def _line_break(style: str | None,
                rules: list | None = None, tag: str = "",
                class_attr: str | None = None,
                element_id: str | None = None) -> str:
    """An element's stated CSS ``line-break``, one
    of ``_LINE_BREAK_VALUES`` or "" when it states
    none this reader honours, under the same cascade
    as alignment. ``auto`` (and ``initial``, the same
    reset) is stated, not absent: it switches off a
    line-break setting an enclosing element stated,
    as ``line-break`` inherits; ``inherit``/``unset``
    state nothing, so the enclosing setting is
    kept."""
    return _cascaded(style, "line-break",
                     _LINE_BREAK_VALUES, rules, tag,
                     class_attr, element_id)


def _hanging_punctuation(
        style: str | None,
        rules: list | None = None, tag: str = "",
        class_attr: str | None = None,
        element_id: str | None = None) -> str:
    """An element's stated CSS
    ``hanging-punctuation``, a canonical
    combination of ``first``, ``allow-end`` or
    ``force-end``, and ``last`` — or ``none`` — or
    "" when it states none this reader honours,
    under the same cascade as alignment, its
    combination reduced through
    ``normalize_hanging_punctuation`` as the
    decoration properties are. ``none`` (and
    ``initial``, the same reset) is stated, not
    absent: it switches off a hanging-punctuation
    setting an enclosing element stated, as
    ``hanging-punctuation`` inherits;
    ``inherit``/``unset`` state nothing, so the
    enclosing setting is kept."""
    return _cascaded_decoration(
        style, "hanging-punctuation",
        normalize_hanging_punctuation, rules, tag,
        class_attr, element_id)


def _font_synthesis(
        style: str | None,
        rules: list | None = None, tag: str = "",
        class_attr: str | None = None,
        element_id: str | None = None) -> str:
    """An element's stated CSS
    ``font-synthesis``, a canonical combination of
    ``weight``, ``style``, and ``small-caps`` — or
    ``none``, or ``weight style`` — or "" when it
    states none this reader honours, under the same
    cascade as alignment, its combination reduced
    through ``normalize_font_synthesis`` as the
    decoration properties are. ``weight style``
    (and ``initial``, the same reset) is stated,
    not absent: it switches off a font-synthesis
    setting an enclosing element stated, as
    ``font-synthesis`` inherits; ``inherit``/
    ``unset`` state nothing, so the enclosing
    setting is kept."""
    return _cascaded_decoration(
        style, "font-synthesis",
        normalize_font_synthesis, rules, tag,
        class_attr, element_id)


def _text_wrap(style: str | None,
               rules: list | None = None, tag: str = "",
               class_attr: str | None = None,
               element_id: str | None = None) -> tuple:
    """An element's stated CSS text wrapping as
    the (``text-wrap-mode``, ``text-wrap-style``)
    pair it states — each "" when it states none
    this reader honours — under the same cascade
    as alignment. The ``text-wrap`` shorthand
    states the two longhands together and resets
    the component it omits, so declaration order
    decides between a shorthand and a longhand
    beside it, inline and in a stylesheet block
    alike (see ``_text_wrap_declarations``).
    Across the inline style and the sheets,
    inline ``!important`` beats sheet
    ``!important`` beats inline beats sheet, per
    longhand. ``wrap``/``auto`` are stated, not
    absent: each switches off its component of a
    setting an enclosing element stated, as both
    longhands inherit; ``inherit``/``unset``
    state nothing, so the enclosing component is
    kept."""
    inline = {prop: (value, important)
              for prop, value, important in
              _text_wrap_declarations(style or "")}
    stated = []
    for prop in ("text-wrap-mode", "text-wrap-style"):
        inline_value, inline_important = inline.get(
            prop, ("", False))
        sheet, sheet_important = _sheet_value(
            rules or [], prop, tag, class_attr,
            element_id)
        if inline_value and inline_important:
            stated.append(inline_value)
        elif sheet and sheet_important:
            stated.append(sheet)
        else:
            stated.append(inline_value or sheet)
    return tuple(stated)


def _font_optical_sizing(
        style: str | None,
        rules: list | None = None, tag: str = "",
        class_attr: str | None = None,
        element_id: str | None = None) -> str:
    """An element's stated CSS
    ``font-optical-sizing``, one of
    ``_FONT_OPTICAL_SIZING_VALUES`` or "" when
    it states none this reader honours, under
    the same cascade as alignment. ``auto``
    (and ``initial``, the same setting) is
    stated, not absent: it replaces a
    ``none`` an enclosing element stated, as
    ``font-optical-sizing`` inherits;
    ``inherit``/``unset`` state nothing, so the
    enclosing setting is kept."""
    return _cascaded(
        style, "font-optical-sizing",
        _FONT_OPTICAL_SIZING_VALUES, rules, tag,
        class_attr, element_id)


def _font_variant_emoji(
        style: str | None,
        rules: list | None = None, tag: str = "",
        class_attr: str | None = None,
        element_id: str | None = None) -> str:
    """An element's stated CSS
    ``font-variant-emoji``, one of
    ``_FONT_VARIANT_EMOJI_VALUES`` or "" when it
    states none this reader honours, under the
    same cascade as alignment. ``normal`` (and
    ``initial``, the same setting) is stated, not
    absent: it replaces a ``text``/``emoji``/
    ``unicode`` an enclosing element stated, as
    ``font-variant-emoji`` inherits;
    ``inherit``/``unset`` state nothing, so the
    enclosing setting is kept."""
    return _cascaded(
        style, "font-variant-emoji",
        _FONT_VARIANT_EMOJI_VALUES, rules, tag,
        class_attr, element_id)


def _text_rendering(
        style: str | None,
        rules: list | None = None, tag: str = "",
        class_attr: str | None = None,
        element_id: str | None = None) -> str:
    """An element's stated CSS
    ``text-rendering``, one of
    ``_TEXT_RENDERING_VALUES`` (the lowercased
    form the cascade matches, canonicalised when
    it rides) or "" when it states none this
    reader honours, under the same cascade as
    alignment. ``auto`` is stated, not absent:
    it is the explicit reset, replacing an
    ``optimizeSpeed``/``optimizeLegibility``/
    ``geometricPrecision`` an enclosing element
    stated, as ``text-rendering`` inherits;
    ``inherit``/``initial``/``unset`` state
    nothing, so the enclosing setting is
    kept."""
    return _cascaded(
        style, "text-rendering",
        _TEXT_RENDERING_VALUES, rules, tag,
        class_attr, element_id)


def _ruby_position(
        style: str | None,
        rules: list | None = None, tag: str = "",
        class_attr: str | None = None,
        element_id: str | None = None) -> str:
    """An element's stated CSS ``ruby-position``,
    reduced to "over", "under",
    "inter-character", a canonical
    ``over``/``under`` plus ``left``/``right``
    pair, or "" when it states none this reader
    honours, under the same cascade as alignment.
    ``over`` (and ``initial``, the same position)
    is stated, not absent: it is the reset,
    replacing an ``under``/``inter-character`` an
    enclosing element stated, as
    ``ruby-position`` inherits;
    ``inherit``/``unset`` state nothing, so the
    enclosing position is kept."""
    return _cascaded_decoration(
        style, "ruby-position",
        normalize_ruby_position, rules, tag,
        class_attr, element_id)


def _ruby_align(
        style: str | None,
        rules: list | None = None, tag: str = "",
        class_attr: str | None = None,
        element_id: str | None = None) -> str:
    """An element's stated CSS ``ruby-align``,
    reduced to "start", "center",
    "space-between", "space-around", or ""
    when it states none this reader honours,
    under the same cascade as alignment.
    ``space-around`` (and ``initial``, the same
    alignment) is stated, not absent: it is the
    reset, replacing a ``start``/``center``/
    ``space-between`` an enclosing element
    stated, as ``ruby-align`` inherits;
    ``inherit``/``unset`` state nothing, so the
    enclosing alignment is kept."""
    return _cascaded_decoration(
        style, "ruby-align",
        normalize_ruby_align, rules, tag,
        class_attr, element_id)


def _tab_size(
        style: str | None,
        rules: list | None = None, tag: str = "",
        class_attr: str | None = None,
        element_id: str | None = None) -> str:
    """An element's stated CSS ``tab-size``,
    reduced to a canonical bounded number/
    length, ``8``, or "" when it states none
    this reader honours, under the same cascade
    as alignment. ``8`` (and ``normal``/
    ``initial``, the same size) is stated, not
    absent: it is the reset, replacing a size
    an enclosing element stated, as
    ``tab-size`` inherits; ``inherit``/``unset``
    state nothing, so the enclosing size is
    kept."""
    return _cascaded_decoration(
        style, "tab-size",
        normalize_tab_size, rules, tag,
        class_attr, element_id)


def _caption_side(
        style: str | None,
        rules: list | None = None, tag: str = "",
        class_attr: str | None = None,
        element_id: str | None = None) -> str:
    """An element's stated CSS ``caption-side``,
    reduced to "top", "bottom", or "" when it
    states none this reader honours, under the
    same cascade as alignment. ``top`` (and
    ``initial``, the same side) is stated, not
    absent: it is the reset, replacing a
    ``bottom`` an enclosing element stated, as
    ``caption-side`` inherits; ``inherit``/
    ``unset`` state nothing, so the enclosing
    side is kept."""
    return _cascaded_decoration(
        style, "caption-side",
        normalize_caption_side, rules, tag,
        class_attr, element_id)


def _empty_cells(
        style: str | None,
        rules: list | None = None, tag: str = "",
        class_attr: str | None = None,
        element_id: str | None = None) -> str:
    """An element's stated CSS ``empty-cells``,
    reduced to "show", "hide", or "" when it
    states none this reader honours, under the
    same cascade as alignment. ``show`` (and
    ``initial``, the same value) is stated, not
    absent: it is the reset, replacing a
    ``hide`` an enclosing element stated, as
    ``empty-cells`` inherits; ``inherit``/
    ``unset`` state nothing, so the enclosing
    value is kept."""
    return _cascaded_decoration(
        style, "empty-cells",
        normalize_empty_cells, rules, tag,
        class_attr, element_id)


def _border_collapse(
        style: str | None,
        rules: list | None = None, tag: str = "",
        class_attr: str | None = None,
        element_id: str | None = None) -> str:
    """An element's stated CSS
    ``border-collapse``, reduced to
    "separate", "collapse", or "" when it
    states none this reader honours, under
    the same cascade as alignment.
    ``separate`` (and ``initial``, the same
    value) is stated, not absent: it is the
    reset, replacing a ``collapse`` an
    enclosing element stated, as
    ``border-collapse`` inherits;
    ``inherit``/``unset`` state nothing, so
    the enclosing value is kept."""
    return _cascaded_decoration(
        style, "border-collapse",
        normalize_border_collapse, rules, tag,
        class_attr, element_id)


def _table_layout(
        style: str | None,
        rules: list | None = None, tag: str = "",
        class_attr: str | None = None,
        element_id: str | None = None) -> str:
    """An element's stated CSS
    ``table-layout``, reduced to "auto",
    "fixed", or "" when it states none this
    reader honours, under the same cascade
    as alignment. ``auto`` (and ``initial``,
    the same value) is stated, not absent: it
    is the reset, replacing a ``fixed`` an
    enclosing element stated, though
    ``table-layout`` does not inherit — the
    carried value rides only inside the
    element stating it, as ``float`` does;
    ``inherit``/``unset`` state nothing, so
    the value already carried is kept."""
    return _cascaded_decoration(
        style, "table-layout",
        normalize_table_layout, rules, tag,
        class_attr, element_id)


def _border_spacing(
        style: str | None,
        rules: list | None = None, tag: str = "",
        class_attr: str | None = None,
        element_id: str | None = None) -> str:
    """An element's stated CSS
    ``border-spacing``, reduced to one or
    two canonical bounded lengths, "0", or
    "" when it states none this reader
    honours, under the same cascade as
    alignment. ``0`` (and ``initial``, the
    same value) is stated, not absent: it is
    the reset, replacing a spacing an
    enclosing element stated, as
    ``border-spacing`` inherits;
    ``inherit``/``unset`` state nothing, so
    the enclosing value is kept."""
    return _cascaded_decoration(
        style, "border-spacing",
        normalize_border_spacing, rules, tag,
        class_attr, element_id)


def _list_style_position(
        style: str | None,
        rules: list | None = None, tag: str = "",
        class_attr: str | None = None,
        element_id: str | None = None) -> str:
    """An element's stated CSS
    ``list-style-position``, reduced to
    "outside", "inside", or "" when it states
    none this reader honours, under the same
    cascade as alignment. ``outside`` (and
    ``initial``, the same value) is stated,
    not absent: it is the reset, replacing an
    ``inside`` an enclosing element stated,
    as ``list-style-position`` inherits;
    ``inherit``/``unset`` state nothing, so
    the enclosing value is kept. The
    ``list-style`` shorthand states the
    position together with the marker style
    and resets it to ``outside`` when it
    names none, declaration order deciding
    between shorthand and longhand beside it,
    inline and in a stylesheet block alike
    (see ``_list_style_declarations``)."""
    inline = {prop: (value, important)
              for prop, value, important in
              _list_style_declarations(style or "")}
    inline_value, inline_important = inline.get(
        "list-style-position", ("", False))
    sheet, sheet_important = _sheet_value(
        rules or [], "list-style-position", tag,
        class_attr, element_id)
    if inline_value and inline_important:
        return inline_value
    if sheet and sheet_important:
        return sheet
    return inline_value or sheet

def _text_overflow(
        style: str | None,
        rules: list | None = None, tag: str = "",
        class_attr: str | None = None,
        element_id: str | None = None) -> str:
    """An element's stated CSS
    ``text-overflow``, reduced to "clip",
    "ellipsis", or "" when it states none
    this reader honours, under the same
    cascade as alignment. ``clip`` (and
    ``initial``, the same value) is
    stated, not absent: it is the reset,
    replacing an ``ellipsis`` an enclosing
    element stated, though
    ``text-overflow`` does not inherit —
    the carried value rides only inside
    the element stating it, as ``float``
    does; ``inherit``/``unset`` state
    nothing, so the value already carried
    is kept. The two-value and quoted
    string forms state nothing either."""
    return _cascaded_decoration(
        style, "text-overflow",
        normalize_text_overflow, rules, tag,
        class_attr, element_id)


def _font_size_adjust(
        style: str | None,
        rules: list | None = None, tag: str = "",
        class_attr: str | None = None,
        element_id: str | None = None) -> str:
    """An element's stated CSS
    ``font-size-adjust``, reduced to a
    canonical bounded number from 0 to 2,
    "from-font", "none", or "" when it
    states none this reader honours, under
    the same cascade as alignment. ``none``
    (and ``initial``, the same value) is
    stated, not absent: it is the reset,
    replacing a value an enclosing element
    stated, as ``font-size-adjust``
    inherits; ``inherit``/``unset`` state
    nothing, so the enclosing value is
    kept. The metric-named forms state
    nothing either."""
    return _cascaded_decoration(
        style, "font-size-adjust",
        normalize_font_size_adjust, rules, tag,
        class_attr, element_id)


def _text_spacing_trim(
        style: str | None,
        rules: list | None = None, tag: str = "",
        class_attr: str | None = None,
        element_id: str | None = None) -> str:
    """An element's stated CSS
    ``text-spacing-trim``, reduced to one
    allowlisted keyword or "" when it
    states none this reader honours, under
    the same cascade as alignment.
    ``normal`` (and ``initial``, the same
    value) is stated, not absent: it is
    the explicit reset, replacing a value
    an enclosing element stated, as
    ``text-spacing-trim`` inherits;
    ``inherit``/``unset`` state nothing,
    so the enclosing value is kept."""
    return _cascaded_decoration(
        style, "text-spacing-trim",
        normalize_text_spacing_trim, rules, tag,
        class_attr, element_id)

def _text_autospace(
        style: str | None,
        rules: list | None = None, tag: str = "",
        class_attr: str | None = None,
        element_id: str | None = None) -> str:
    """An element's stated CSS
    ``text-autospace``, reduced to
    ``no-autospace``, the allowlisted
    tokens in canonical order, or ""
    when it states none this reader
    honours, under the same cascade as
    alignment. ``normal`` (and
    ``initial``, the same value) is
    stated, not absent: it is the
    explicit reset, replacing a value
    an enclosing element stated, as
    ``text-autospace`` inherits;
    ``inherit``/``unset`` state nothing,
    so the enclosing value is kept."""
    return _cascaded_decoration(
        style, "text-autospace",
        normalize_text_autospace, rules, tag,
        class_attr, element_id)


def _unicode_bidi(
        style: str | None,
        rules: list | None = None, tag: str = "",
        class_attr: str | None = None,
        element_id: str | None = None) -> str:
    """An element's stated CSS
    ``unicode-bidi``, reduced to one
    allowlisted keyword, or "" when it
    states none this reader honours,
    under the same cascade as
    alignment. ``normal`` (and
    ``initial``/``unset``, the same
    value, as the property does not
    inherit) is stated, not absent: it
    is the explicit reset, replacing a
    value an enclosing element stated,
    though ``unicode-bidi`` does not
    inherit — the carried value rides
    only inside the element stating
    it, as ``float`` does; ``inherit``
    states nothing, so the carried
    enclosing value is kept."""
    return _cascaded_decoration(
        style, "unicode-bidi",
        normalize_unicode_bidi, rules, tag,
        class_attr, element_id)


def _image_rendering(
        style: str | None,
        rules: list | None = None, tag: str = "",
        class_attr: str | None = None,
        element_id: str | None = None) -> str:
    """An element's stated CSS
    ``image-rendering``, reduced to one
    allowlisted keyword or "" when it
    states none this reader honours,
    under the same cascade as
    alignment. ``auto`` (and
    ``initial``, the same value) is
    stated, not absent: it is the
    explicit reset, replacing a value
    an enclosing element stated, as
    ``image-rendering`` inherits;
    ``inherit``/``unset`` state nothing,
    so the enclosing value is kept."""
    return _cascaded_decoration(
        style, "image-rendering",
        normalize_image_rendering, rules, tag,
        class_attr, element_id)


def _object_fit(
        style: str | None,
        rules: list | None = None, tag: str = "",
        class_attr: str | None = None,
        element_id: str | None = None) -> str:
    """An element's stated CSS
    ``object-fit``, reduced to one
    allowlisted keyword or "" when it
    states none this reader honours,
    under the same cascade as
    alignment. ``fill`` (and
    ``initial``, the same value) is
    stated, not absent: it is the
    explicit reset, replacing a value
    an enclosing element stated, though
    ``object-fit`` does not inherit —
    the carried value rides only inside
    the element stating it, as ``float``
    does; ``inherit``/``unset`` state
    nothing, so the enclosing value is
    kept."""
    return _cascaded_decoration(
        style, "object-fit",
        normalize_object_fit, rules, tag,
        class_attr, element_id)


def _object_position(
        style: str | None,
        rules: list | None = None, tag: str = "",
        class_attr: str | None = None,
        element_id: str | None = None) -> str:
    """An element's stated CSS
    ``object-position``, reduced to
    its canonical form or "" when it
    states none this reader honours,
    under the same cascade as
    alignment. ``50% 50%`` (and
    ``initial``, the same value) is
    stated, not absent: it is the
    explicit reset, replacing a value
    an enclosing element stated,
    though ``object-position`` does
    not inherit — the carried value
    rides only inside the element
    stating it, as ``float`` does;
    ``inherit``/``unset`` state
    nothing, so the enclosing value
    is kept."""
    return _cascaded_decoration(
        style, "object-position",
        normalize_object_position, rules, tag,
        class_attr, element_id)



def _aspect_ratio(
        style: str | None,
        rules: list | None = None, tag: str = "",
        class_attr: str | None = None,
        element_id: str | None = None) -> str:
    """An element's stated CSS
    ``aspect-ratio``, reduced to its
    canonical form or "" when it states
    none this reader honours, under the
    same cascade as alignment. ``auto``
    (and ``initial``, the same value)
    is stated, not absent: it is the
    explicit reset, replacing a value
    an enclosing element stated, though
    ``aspect-ratio`` does not inherit —
    the carried value rides only inside
    the element stating it, as ``float``
    does; ``inherit``/``unset`` state
    nothing, so the enclosing value is
    kept."""
    return _cascaded_decoration(
        style, "aspect-ratio",
        normalize_aspect_ratio, rules, tag,
        class_attr, element_id)


def _image_orientation(
        style: str | None,
        rules: list | None = None, tag: str = "",
        class_attr: str | None = None,
        element_id: str | None = None) -> str:
    """An element's stated CSS
    ``image-orientation``, reduced to
    one allowlisted keyword or ""
    when it states none this reader
    honours, under the same cascade
    as alignment. ``from-image`` (and
    ``initial``, the same value) is
    stated, not absent: it is the
    explicit reset, replacing a
    value an enclosing element
    stated, though
    ``image-orientation`` does not
    inherit — the carried value rides
    only inside the element stating
    it, as ``float`` does;
    ``inherit``/``unset`` state
    nothing, so the enclosing value
    is kept."""
    return _cascaded_decoration(
        style, "image-orientation",
        normalize_image_orientation, rules, tag,
        class_attr, element_id)


def _box_sizing(
        style: str | None,
        rules: list | None = None, tag: str = "",
        class_attr: str | None = None,
        element_id: str | None = None) -> str:
    """An element's stated CSS
    ``box-sizing``, reduced to one
    allowlisted keyword or "" when
    it states none this reader
    honours, under the same cascade
    as alignment. ``content-box``
    (and ``initial``, the same
    value) is stated, not absent: it
    is the explicit reset, replacing
    a value an enclosing element
    stated, though ``box-sizing``
    does not inherit — the carried
    value rides only inside the
    element stating it, as ``float``
    does; ``inherit``/``unset`` state
    nothing, so the enclosing value
    is kept."""
    return _cascaded_decoration(
        style, "box-sizing",
        normalize_box_sizing, rules, tag,
        class_attr, element_id)


def _text_size_adjust(
        style: str | None,
        rules: list | None = None, tag: str = "",
        class_attr: str | None = None,
        element_id: str | None = None) -> str:
    """An element's stated CSS
    ``text-size-adjust``, reduced to
    ``none``, ``auto``, a canonical
    bounded percentage from 0% to
    1000%, or "" when it states none
    this reader honours, under the
    same cascade as alignment.
    ``auto`` (and ``initial``, the
    same value) is stated, not
    absent: it is the explicit
    reset, replacing a value an
    enclosing element stated, as
    ``text-size-adjust`` inherits;
    ``inherit``/``unset`` state no
    value of their own, so the
    enclosing value is kept, and
    that stated choice still wins
    the cascade over a competing
    declaration it beats."""
    stated = _cascaded_decoration(
        style, "text-size-adjust",
        _text_size_adjust_value, rules, tag,
        class_attr, element_id)
    if stated == "inherit":
        # A stated ``inherit``/``unset``
        # keeps the enclosing value (the
        # property inherits), so it
        # states no value of its own
        # here.
        return ""
    return stated


def _stated_spacing(prop: str, style: str | None,
                    rules: list | None = None, tag: str = "",
                    class_attr: str | None = None,
                    element_id: str | None = None) -> str:
    """An element's stated CSS ``prop`` spacing
    (``letter-spacing`` or ``word-spacing``), reduced to
    "spaced", "normal", or "" when it states none this reader
    honours, under the same cascade as alignment. "normal" is
    stated, not absent: it switches off spacing an enclosing
    element stated."""
    inline, inline_important = _spacing_declaration(
        style or "", prop)
    sheet, sheet_important = _sheet_value(
        rules or [], prop, tag, class_attr, element_id)
    if inline and inline_important:
        return inline
    if sheet and sheet_important:
        return sheet
    return inline or sheet


def _text_indent(style: str | None,
                 rules: list | None = None, tag: str = "",
                 class_attr: str | None = None,
                 element_id: str | None = None) -> str:
    """An element's stated CSS ``text-indent``, reduced to
    "indent", "hanging", "none", or "" when it states none this
    reader honours, under the same cascade as alignment.
    "none" (a stated zero) is stated, not absent: it switches
    off an indent an enclosing element stated."""
    inline, inline_important = _indent_declaration(style or "")
    sheet, sheet_important = _sheet_value(
        rules or [], "text-indent", tag, class_attr, element_id)
    if inline and inline_important:
        return inline
    if sheet and sheet_important:
        return sheet
    return inline or sheet


def _white_space(style: str | None,
                 rules: list | None = None, tag: str = "",
                 class_attr: str | None = None,
                 element_id: str | None = None) -> str:
    """An element's stated CSS ``white-space``, one of
    ``_WHITE_SPACES`` or "" when it states none this reader
    honours, under the same cascade as alignment.
    ``normal``/``nowrap`` are stated, not absent: they switch
    off preservation an enclosing element stated."""
    return _cascaded(style, "white-space", _WHITE_SPACES,
                     rules, tag, class_attr, element_id)


def _font_size(style: str | None,
               rules: list | None = None, tag: str = "",
               class_attr: str | None = None,
               element_id: str | None = None) -> str:
    """An element's stated relative CSS ``font-size``, reduced
    to "large", "small", "medium", or "" when it states none
    this reader honours, under the same cascade as alignment.
    "medium" is stated, not absent: it returns words an
    enclosing element set larger or smaller to the surrounding
    size."""
    inline, inline_important = _font_size_declaration(style or "")
    sheet, sheet_important = _sheet_value(
        rules or [], "font-size", tag, class_attr, element_id)
    if inline and inline_important:
        return inline
    if sheet and sheet_important:
        return sheet
    return inline or sheet



def _font_family(style: str | None,
                 rules: list | None = None, tag: str = "",
                 class_attr: str | None = None,
                 element_id: str | None = None) -> str:
    """An element's stated CSS ``font-family``, reduced to
    "mono", "other", or "" when it states none this reader
    honours, under the same cascade as alignment. "other" is
    stated, not absent: it switches monospace off over
    inheritance and over a ``<code>`` tag."""
    inline, inline_important = _font_family_declaration(
        style or "")
    sheet, sheet_important = _sheet_value(
        rules or [], "font-family", tag, class_attr, element_id)
    if inline and inline_important:
        return inline
    if sheet and sheet_important:
        return sheet
    return inline or sheet

_FONT_STRETCH_KEYWORDS = {
    "ultra-condensed": "condensed", "extra-condensed": "condensed",
    "condensed": "condensed", "semi-condensed": "condensed",
    "normal": "normal", "semi-expanded": "expanded",
    "expanded": "expanded", "extra-expanded": "expanded",
    "ultra-expanded": "expanded",
}
_FONT_STRETCH_PERCENT = re.compile(
    r"^([+]?(?:\d+(?:\.\d+)?|\.\d+))%$")


def _font_stretch_value(value: str) -> str:
    """One ``font-stretch`` value reduced to "condensed",
    "expanded", "normal", or "" when it states nothing this
    reader honours. A percentage within five points of the
    normal width states that width, not a step away; the
    stated percentage itself is never kept."""
    if value in _FONT_STRETCH_KEYWORDS:
        return _FONT_STRETCH_KEYWORDS[value]
    match = _FONT_STRETCH_PERCENT.match(value)
    if match is None:
        return ""
    amount = float(match.group(1))
    if amount == 0:
        return ""
    if amount < 95:
        return "condensed"
    return "expanded" if amount > 105 else "normal"


def _font_stretch_declaration(
        declarations: str) -> tuple[str, bool]:
    """The ``font-stretch`` a declaration block states, as
    (value, important) reduced by ``_font_stretch_value`` —
    the same ``!important``/last-valid-wins reading as
    ``_font_size_declaration``."""
    found = ("", False)
    for declaration in declarations[:8192].split(";"):
        name, sep, value = declaration.partition(":")
        if not sep or name.strip().lower() != "font-stretch":
            continue
        value = value.strip().lower()
        important = value.endswith("!important")
        if important:
            value = value[:-len("!important")].strip()
        reduced = _font_stretch_value(value)
        if reduced and (important or not found[1]):
            found = (reduced, important)
    return found


def _font_stretch(style: str | None,
                  rules: list | None = None, tag: str = "",
                  class_attr: str | None = None,
                  element_id: str | None = None) -> str:
    """An element's stated CSS ``font-stretch``, reduced to
    "condensed", "expanded", "normal", or "" when it states
    none this reader honours, under the same cascade as
    alignment. "normal" is stated, not absent: it returns
    words an enclosing element set condensed or expanded to
    the normal width, as ``font-stretch`` inherits."""
    inline, inline_important = _font_stretch_declaration(
        style or "")
    sheet, sheet_important = _sheet_value(
        rules or [], "font-stretch", tag, class_attr, element_id)
    if inline and inline_important:
        return inline
    if sheet and sheet_important:
        return sheet
    return inline or sheet


_HYPHENS_VALUES = {"auto", "none", "manual"}


def _hyphens_declaration(
        declarations: str) -> tuple[str, bool]:
    """The ``hyphens`` a declaration block states, as
    (value, important) reduced to "auto", "none", or
    "manual" — the same ``!important``/last-valid-wins
    reading as ``_font_stretch_declaration``. Any other
    value states nothing this reader honours; the
    vendor-prefixed spellings are not read, as no prefixed
    property is."""
    found = ("", False)
    for declaration in declarations[:8192].split(";"):
        name, sep, value = declaration.partition(":")
        if not sep or name.strip().lower() != "hyphens":
            continue
        value = value.strip().lower()
        important = value.endswith("!important")
        if important:
            value = value[:-len("!important")].strip()
        if value in _HYPHENS_VALUES and (
                important or not found[1]):
            found = (value, important)
    return found


def _hyphens(style: str | None,
             rules: list | None = None, tag: str = "",
             class_attr: str | None = None,
             element_id: str | None = None) -> str:
    """An element's stated CSS ``hyphens``, reduced to
    "auto", "none", "manual", or "" when it states none
    this reader honours, under the same cascade as
    alignment. "manual" is stated, not absent: it returns
    words an enclosing element set to hyphenate (or never
    break) to the default, as ``hyphens`` inherits."""
    inline, inline_important = _hyphens_declaration(
        style or "")
    sheet, sheet_important = _sheet_value(
        rules or [], "hyphens", tag, class_attr, element_id)
    if inline and inline_important:
        return inline
    if sheet and sheet_important:
        return sheet
    return inline or sheet


def _word_breaking_declaration(declarations: str) -> dict:
    """The word breaking a declaration block states, as
    {"overflow-wrap": (value, important),
    "word-break": (value, important)} with either entry
    absent when unstated: ``overflow-wrap`` reduced to
    "normal"/"break-word"/"anywhere" (the legacy
    ``word-wrap`` name is the same property, read in
    declaration order under either name), ``word-break``
    to "normal"/"break-all"/"keep-all", and the
    deprecated ``word-break: break-word`` read as the
    pair a browser computes for it — ``word-break:
    normal`` with ``overflow-wrap: anywhere`` — at its
    place in declaration order, so a later stated
    ``overflow-wrap`` wins over it and an earlier one
    loses to it. The last valid declaration wins within
    one importance, as in a browser. Any other value —
    an expression, a vendor-prefixed spelling — states
    nothing and resets nothing."""
    found: dict = {}
    for declaration in declarations[:8192].split(";"):
        name, sep, value = declaration.partition(":")
        if not sep:
            continue
        name = name.strip().lower()
        value = value.strip().lower()
        important = value.endswith("!important")
        if important:
            value = value[:-len("!important")].strip()
        stated = []
        if name in ("overflow-wrap", "word-wrap"):
            if value in _OVERFLOW_WRAP_VALUES:
                stated = [("overflow-wrap", value)]
        elif name == "word-break":
            if value in _WORD_BREAK_VALUES:
                stated = [("word-break", value)]
            elif value == "break-word":
                stated = [("word-break", "normal"),
                          ("overflow-wrap", "anywhere")]
        for prop, reduced in stated:
            if important or not found.get(
                    prop, ("", False))[1]:
                found[prop] = (reduced, important)
    return found


def _word_breaking(style: str | None,
                   rules: list | None = None,
                   tag: str = "",
                   class_attr: str | None = None,
                   element_id: str | None = None) -> tuple:
    """An element's stated word breaking, as the
    (``overflow-wrap``, ``word-break``) pair reduced to
    the allowlisted words or "" for either when it
    states none this reader honours, under the same
    cascade as alignment. "normal" is stated, not
    absent: it returns words an enclosing element set
    to break (or never break) to the usual breaking, as
    both properties inherit."""
    inline = _word_breaking_declaration(style or "")
    return tuple(
        _cascaded_reduced(prop, inline, rules, tag,
                          class_attr, element_id)
        for prop in ("overflow-wrap", "word-break"))


def _decoration_style(style: str | None,
                      rules: list | None = None, tag: str = "",
                      class_attr: str | None = None,
                      element_id: str | None = None) -> str:
    """An element's stated CSS ``text-decoration-style``,
    reduced to "solid", "double", "dotted", "dashed",
    "wavy", or "" when it states none this reader honours,
    under the same cascade as alignment. The style word in
    a stated ``text-decoration`` shorthand (``underline
    wavy``) states it too; the longhand, when stated, wins
    over the shorthand, as ``text-decoration-line`` does.
    "solid" is stated, not absent: it returns lines an
    enclosing element drew wavy (or double, dotted, dashed)
    to the plain line. A shorthand naming no style word
    states nothing about the style — the shorthand's reset
    of the longhands it omits is not modelled, as with the
    lines themselves."""
    stated = _cascaded(style, "text-decoration-style",
                       _DECORATION_STYLES, rules, tag,
                       class_attr, element_id)
    if stated:
        return stated
    shorthand = _cascaded_decoration(
        style, "text-decoration", _text_decoration_value,
        rules, tag, class_attr, element_id)
    for word in shorthand.split():
        if word in _DECORATION_STYLES:
            return word
    return ""


def _decoration_thickness(style: str | None,
                          rules: list | None = None,
                          tag: str = "",
                          class_attr: str | None = None,
                          element_id: str | None = None) -> str:
    """An element's stated CSS
    ``text-decoration-thickness``, reduced to "auto",
    "from-font", a fixed step's code ("004".."028"), or ""
    when it states none this reader honours, under the
    same cascade as alignment. The thickness token in a
    stated ``text-decoration`` shorthand (``underline
    0.13em``) states it too; the longhand, when stated,
    wins over the shorthand, as ``text-decoration-style``
    does. "auto" is stated, not absent: it returns lines
    an enclosing element drew heavy (or from the font) to
    the usual weight. A shorthand naming no thickness
    states nothing about it — the shorthand's reset of
    the longhands it omits is not modelled, as with the
    style."""
    stated = _cascaded_decoration(
        style, "text-decoration-thickness",
        _decoration_thickness_value, rules, tag, class_attr,
        element_id)
    if stated:
        return stated
    shorthand = _cascaded_decoration(
        style, "text-decoration", _text_decoration_value,
        rules, tag, class_attr, element_id)
    for word in shorthand.split():
        if word.startswith("thickness-"):
            return word[len("thickness-"):]
    return ""


def _decoration_color(style: str | None,
                      rules: list | None = None, tag: str = "",
                      class_attr: str | None = None,
                      element_id: str | None = None) -> str:
    """An element's stated CSS ``text-decoration-color``,
    reduced to a canonical named colour, ``transparent``,
    ``currentcolor``, or a lowercase ``#rrggbb`` hex value,
    or "" when it states none this reader honours, under
    the same cascade as alignment. The colour token in a
    stated ``text-decoration`` shorthand (``underline
    dotted red``) states it too; the longhand, when
    stated, wins over the shorthand, as
    ``text-decoration-style`` does. ``currentcolor`` is
    stated, not absent: it returns lines an enclosing
    element drew in a stated colour to the usual colour.
    A shorthand naming no colour states nothing about it
    — the shorthand's reset of the longhands it omits is
    not modelled, as with the style."""
    stated = _cascaded_decoration(
        style, "text-decoration-color",
        normalize_decoration_color, rules, tag,
        class_attr, element_id)
    if stated:
        return stated
    shorthand = _cascaded_decoration(
        style, "text-decoration", _text_decoration_value,
        rules, tag, class_attr, element_id)
    for word in shorthand.split():
        if word.startswith("color-"):
            return word[len("color-"):]
    return ""


def _text_color(style: str | None,
                rules: list | None = None, tag: str = "",
                class_attr: str | None = None,
                element_id: str | None = None) -> str:
    """An element's stated CSS ``color``, reduced to a
    canonical named colour, ``initial``, or a lowercase
    ``#rrggbb`` hex value, or "" when it states none
    this reader honours, under the same cascade as
    alignment. ``initial`` is stated, not absent: it
    returns words an enclosing element set in a stated
    colour to the usual colour. The longhand is the
    only statement read — no shorthand names the text
    colour beside it. A colour stated on the chapter's
    html/body element is the page's own colour, the
    reader theme's to choose, and states nothing here,
    as a page background stated there does not."""
    if tag in ("html", "body"):
        return ""
    return _cascaded_decoration(
        style, "color", normalize_text_color, rules, tag,
        class_attr, element_id)


def _decoration_skip_ink(style: str | None,
                         rules: list | None = None,
                         tag: str = "",
                         class_attr: str | None = None,
                         element_id: str | None = None) -> str:
    """An element's stated CSS
    ``text-decoration-skip-ink``, reduced to "none",
    "auto", or "" when it states none this reader
    honours, under the same cascade as alignment.
    "auto" is stated, not absent: it returns lines an
    enclosing element drew through descenders to the
    usual breaking around them. The
    ``text-decoration`` shorthand names no skip-ink
    choice, so a shorthand beside it states nothing
    about it."""
    return _cascaded(style, "text-decoration-skip-ink",
                     _DECORATION_SKIP_INK_VALUES, rules, tag,
                     class_attr, element_id)


def _underline_offset(style: str | None,
                      rules: list | None = None,
                      tag: str = "",
                      class_attr: str | None = None,
                      element_id: str | None = None) -> str:
    """An element's stated CSS ``text-underline-offset``,
    reduced to "auto", a canonical bounded em value, or
    "" when it states none this reader honours, under
    the same cascade as alignment. "auto" is stated,
    not absent: it returns an underline an enclosing
    element set at a stated distance to the usual
    distance. The ``text-decoration`` shorthand names
    no offset, so a shorthand beside it states nothing
    about it."""
    return _cascaded_decoration(
        style, "text-underline-offset",
        normalize_underline_offset, rules, tag,
        class_attr, element_id)


def _underline_position(style: str | None,
                        rules: list | None = None,
                        tag: str = "",
                        class_attr: str | None = None,
                        element_id: str | None = None) -> str:
    """An element's stated CSS
    ``text-underline-position``, reduced to "auto", an
    allowlisted keyword or keyword pair in canonical
    form, or "" when it states none this reader
    honours, under the same cascade as alignment.
    "auto" is stated, not absent: it returns an
    underline an enclosing element set on a stated
    side to the usual side. The ``text-decoration``
    shorthand names no position, so a shorthand beside
    it states nothing about it."""
    return _cascaded_decoration(
        style, "text-underline-position",
        normalize_underline_position, rules, tag,
        class_attr, element_id)


def _emphasis_marks(style: str | None,
                    rules: list | None = None,
                    tag: str = "",
                    class_attr: str | None = None,
                    element_id: str | None = None) -> tuple:
    """An element's stated CSS emphasis marks as the
    (``text-emphasis-style``, ``text-emphasis-color``,
    ``text-emphasis-position``) triple it states —
    each "" when it states none this reader honours,
    ``none``/``currentcolor`` the stated resets —
    under the same cascade as alignment. The
    ``text-emphasis`` shorthand states the style and
    colour longhands together and resets the one it
    omits, so declaration order decides between a
    shorthand and a longhand beside it, inline and
    in a stylesheet block alike (see
    ``_emphasis_declarations``); it names no
    position, so it neither states nor resets where
    the marks sit. Across the inline style and the
    sheets, inline ``!important`` beats sheet
    ``!important`` beats inline beats sheet, per
    longhand. "none"/"currentcolor" are stated, not
    absent: they return words an enclosing element
    set with coloured marks to no marks in the usual
    colour, and a stated ``over`` likewise returns
    words an enclosing element set with marks under
    them to marks over them."""
    inline = {prop: (value, important)
              for prop, value, important in
              _emphasis_declarations(style or "")}
    marks = []
    for prop in ("text-emphasis-style",
                 "text-emphasis-color",
                 "text-emphasis-position"):
        inline_value, inline_important = inline.get(
            prop, ("", False))
        sheet, sheet_important = _sheet_value(
            rules or [], prop, tag, class_attr,
            element_id)
        if inline_value and inline_important:
            marks.append(inline_value)
        elif sheet and sheet_important:
            marks.append(sheet)
        else:
            marks.append(inline_value or sheet)
    return tuple(marks)


def _emphasis_style(style: str | None,
                    rules: list | None = None,
                    tag: str = "",
                    class_attr: str | None = None,
                    element_id: str | None = None) -> str:
    """The style third of ``_emphasis_marks``."""
    return _emphasis_marks(
        style, rules, tag, class_attr, element_id)[0]


def _emphasis_color(style: str | None,
                    rules: list | None = None,
                    tag: str = "",
                    class_attr: str | None = None,
                    element_id: str | None = None) -> str:
    """The colour third of ``_emphasis_marks``."""
    return _emphasis_marks(
        style, rules, tag, class_attr, element_id)[1]


def _emphasis_position(style: str | None,
                       rules: list | None = None,
                       tag: str = "",
                       class_attr: str | None = None,
                       element_id: str | None = None) -> str:
    """The position third of ``_emphasis_marks``."""
    return _emphasis_marks(
        style, rules, tag, class_attr, element_id)[2]


def _writing_mode(style: str | None,
                  rules: list | None = None, tag: str = "",
                  class_attr: str | None = None,
                  element_id: str | None = None) -> str:
    """An element's stated CSS ``writing-mode``, reduced to
    "vertical-rl", "vertical-lr", "horizontal-tb", or ""
    when it states none this reader honours, under the
    same cascade as alignment. "horizontal-tb" is stated,
    not absent: it returns words an enclosing vertical
    element set upright to horizontal lines, as
    ``writing-mode`` inherits. ``sideways-rl``/
    ``sideways-lr`` and vendor-prefixed spellings state
    nothing here."""
    return _cascaded(style, "writing-mode", _WRITING_MODES,
                     rules, tag, class_attr, element_id)


def _text_orientation(style: str | None,
                      rules: list | None = None, tag: str = "",
                      class_attr: str | None = None,
                      element_id: str | None = None) -> str:
    """An element's stated CSS ``text-orientation``,
    reduced to "upright", "mixed", "sideways", or ""
    when it states none this reader honours, under the
    same cascade as alignment. "mixed" is stated, not
    absent: it returns words an enclosing element set
    upright or sideways to the usual mixed setting, as
    ``text-orientation`` inherits. ``sideways-right``
    is the same setting as ``sideways`` and is read as
    it; ``sideways-left`` and vendor-prefixed spellings
    state nothing here."""
    stated = _cascaded(style, "text-orientation",
                       _TEXT_ORIENTATION_VALUES, rules, tag,
                       class_attr, element_id)
    return "sideways" if stated == "sideways-right" else stated


def _text_combine(style: str | None,
                  rules: list | None = None, tag: str = "",
                  class_attr: str | None = None,
                  element_id: str | None = None) -> str:
    """An element's stated CSS
    ``text-combine-upright``, reduced to "all", "none",
    "digits 2", "digits 3", "digits 4", or "" when it
    states none this reader honours, under the same
    cascade as alignment. "none" is stated, not
    absent: it returns words an enclosing element
    combined to the column's usual setting. The
    vendor-prefixed ``-webkit-text-combine``/
    ``-epub-text-combine`` spellings state nothing
    here."""
    return _cascaded(style, "text-combine-upright",
                     _TEXT_COMBINES, rules, tag,
                     class_attr, element_id)


def _line_height(style: str | None,
                 rules: list | None = None, tag: str = "",
                 class_attr: str | None = None,
                 element_id: str | None = None) -> str:
    """An element's stated CSS ``line-height``, reduced to
    "tight", "loose", "normal", or "" when it states none this
    reader honours, under the same cascade as alignment.
    "normal" is stated, not absent: it switches off a
    tight/loose leading an enclosing element stated."""
    inline, inline_important = _line_height_declaration(style or "")
    sheet, sheet_important = _sheet_value(
        rules or [], "line-height", tag, class_attr, element_id)
    if inline and inline_important:
        return inline
    if sheet and sheet_important:
        return sheet
    return inline or sheet


def _inset(style: str | None,
           rules: list | None = None, tag: str = "",
           class_attr: str | None = None,
           element_id: str | None = None,
           direction: str = "") -> str:
    """An element's own stated block inset, reduced to "left",
    "right", "both", or "" when it states none this reader
    honours. Each margin/padding longhand cascades on its own
    under the same rules as alignment (inline ``!important`` >
    sheet ``!important`` > inline > sheet), margin and padding
    add rather than override, and the logical inline sides
    resolve to the physical side against the element's stated
    ``direction`` — ``margin-inline-start`` is the right in a
    right-to-left passage, as in a browser."""
    inline = _inset_declarations(style or "")
    sides = set()
    for prop in sorted(_INSET_LONGHANDS):
        inline_value, inline_important = inline.get(
            prop, ("", False))
        sheet, sheet_important = _sheet_value(
            rules or [], prop, tag, class_attr, element_id)
        if inline_value and inline_important:
            value = inline_value
        elif sheet and sheet_important:
            value = sheet
        else:
            value = inline_value or sheet
        if value != "inset":
            continue
        if prop.endswith("-left"):
            sides.add("left")
        elif prop.endswith("-right"):
            sides.add("right")
        elif prop.endswith("-inline-start"):
            sides.add("right" if direction == "rtl" else "left")
        else:
            sides.add("left" if direction == "rtl" else "right")
    if sides == {"left", "right"}:
        return "both"
    return sides.pop() if sides else ""


def _shaded(style: str | None,
            rules: list | None = None, tag: str = "",
            class_attr: str | None = None,
            element_id: str | None = None) -> bool:
    """Whether an element's own stated background is a wash
    that would show, under the same cascade as alignment
    (inline ``!important`` > sheet ``!important`` > inline >
    sheet). A stated plain wash overrides a stylesheet
    shading; neither is kept beyond the one bit."""
    inline, inline_important = _background_declaration(style or "")
    sheet, sheet_important = _sheet_value(
        rules or [], "background-color", tag, class_attr,
        element_id)
    if inline and inline_important:
        value = inline
    elif sheet and sheet_important:
        value = sheet
    else:
        value = inline or sheet
    return value == "shaded"


# The only block border a block may carry: a stated visible
# ``border`` -- a sidebar, warning box, or pull quote set
# apart by a rule by class (``.sidebar { border: 1px solid
# #999; }``), or a quotation ruled down one side
# (``border-left: 3px solid #999``) -- flattened into the
# prose loses that the words are boxed off. The stated
# width, style, color, and side are never kept, only
# whether a rule that would show is stated, shown as one
# fixed border around the block. A stated ``none``/``hidden``
# style, a zero width, or a transparent color is "plain" --
# stated, not absent, so it overrides a stylesheet border
# under the cascade -- and a shorthand resets the components
# it does not state, as in a browser (``border: 1px`` alone
# states style ``none`` and shows nothing; ``border: solid``
# shows at the default width). Components are tracked per
# side within one declaration block, so a later longhand
# wins its side and ``!important`` beats a normal statement
# wherever it sits. ``var()``, ``inherit``, border images,
# radii, and an unrecognized token state nothing. A border
# does not inherit, but a container's box encloses
# everything inside it, so blocks carry their containers'
# border as well as their own (shown around each block,
# the reader having no container box to draw it on), and a
# stated ``border: none`` inside a bordered container does
# not remove the container's rule. A border stated on the
# html/body element (the page's own frame), on an inline
# element, a table, or a table cell is not read.
_BORDER_STYLES = frozenset(
    "none hidden dotted dashed solid double groove ridge "
    "inset outset".split())
_BORDER_WIDTHS = frozenset("thin medium thick".split())
_BORDER_LENGTH = re.compile(
    r"([0-9]*\.?[0-9]+)(px|em|rem|pt|pc|cm|mm|in|q|"
    r"vw|vh|vmin|vmax|ex|ch|%)?")
_BORDER_SIDES = ("top", "right", "bottom", "left")


def _border_tokens(value: str) -> list:
    """One border value split into tokens, keeping a
    functional color (``rgb(1, 2, 3)``) whole."""
    tokens, depth, current = [], 0, ""
    for char in value:
        if char == "(":
            depth += 1
        elif char == ")":
            depth = max(0, depth - 1)
        if char.isspace() and depth == 0:
            if current:
                tokens.append(current)
                current = ""
        else:
            current += char
    if current:
        tokens.append(current)
    return tokens


def _border_component(token: str) -> tuple[str, str]:
    """One border token as (component, reduced value):
    ("style", word), ("width", "zero"/"some"), ("color",
    "clear"/"some"), or ("", "") when it is not a token this
    reader honours."""
    if token in _BORDER_STYLES:
        return ("style", token)
    if token in _BORDER_WIDTHS:
        return ("width", "some")
    match = _BORDER_LENGTH.fullmatch(token)
    if match is not None and (match.group(2)
                              or float(match.group(1)) == 0):
        return ("width",
                "zero" if float(match.group(1)) == 0 else "some")
    if token == "transparent":
        return ("color", "clear")
    if token == "currentcolor" or _color_value(token):
        return ("color", "some")
    return ("", "")


def _border_declaration(declarations: str) -> tuple[str, bool]:
    """The block border one declaration block states, as
    ("bordered"/"plain"/"", important). Shorthands and
    longhands are read in declaration order per side and
    component, so within one importance the last statement
    wins and an ``!important`` statement beats a normal one
    wherever it sits, as in a browser. The importance
    reported is that of the statement that decides the
    outcome: an important plain beats a normal bordered in
    the cascade, and the reverse."""
    # side -> component -> (reduced value, important)
    sides = {side: {} for side in _BORDER_SIDES}
    stated = False

    def put(side, component, value, important):
        held = sides[side].get(component)
        if held is None or important or not held[1]:
            sides[side][component] = (value, important)

    for declaration in declarations[:8192].split(";"):
        name, sep, value = declaration.partition(":")
        if not sep:
            continue
        name = name.strip().lower()
        if not name.startswith("border"):
            continue
        value = value.strip().lower()
        important = value.endswith("!important")
        if important:
            value = value[:-len("!important")].strip()
        if value in ("inherit", "unset", "revert"):
            continue
        if value == "initial":
            # The initial border is style none on every side.
            for side in _BORDER_SIDES:
                put(side, "style", "none", important)
            stated = True
            continue
        rest = name[len("border"):]
        if rest.startswith("-"):
            rest = rest[1:]
        elif rest:
            continue
        parts = rest.split("-") if rest else []
        # Which sides, and which component ("" = shorthand).
        if not parts:
            targets, component = _BORDER_SIDES, ""
        elif parts in (["inline"], ["block"]):
            targets = (("left", "right") if parts == ["inline"]
                       else ("top", "bottom"))
            component = ""
        elif len(parts) == 1 and parts[0] in _BORDER_SIDES:
            targets, component = (parts[0],), ""
        elif len(parts) == 1 and parts[0] in (
                "style", "width", "color"):
            targets, component = _BORDER_SIDES, parts[0]
        elif (len(parts) == 2 and parts[0] in _BORDER_SIDES
              and parts[1] in ("style", "width", "color")):
            targets, component = (parts[0],), parts[1]
        elif (len(parts) == 2 and parts[0] in ("inline", "block")
              and parts[1] in ("start", "end")):
            # Logical sides are read against a left-to-right
            # page; the side itself is never kept.
            targets = ({("inline", "start"): ("left",),
                        ("inline", "end"): ("right",),
                        ("block", "start"): ("top",),
                        ("block", "end"): ("bottom",)}
                       [(parts[0], parts[1])])
            component = ""
        else:
            continue  # radius, image, spacing: not read
        tokens = _border_tokens(value)
        if not tokens:
            continue
        if component:
            # A longhand states one to four values, assigned
            # to the sides in order (one value: every side).
            if len(tokens) > 4 or (len(targets) == 1
                                   and len(tokens) > 1):
                continue
            reduced = []
            for token in tokens:
                kind, word = _border_component(token)
                if kind != component:
                    reduced = None
                    break
                reduced.append(word)
            if reduced is None:
                continue
            if len(targets) == 1:
                put(targets[0], component, reduced[0], important)
            else:
                order = [_BORDER_SIDES[i] for i in
                         (0, 1, 2, 3)[:len(reduced)]]
                if len(reduced) == 1:
                    order = list(_BORDER_SIDES)
                    reduced = reduced * 4
                elif len(reduced) == 2:
                    order = list(_BORDER_SIDES)
                    reduced = [reduced[0], reduced[1],
                               reduced[0], reduced[1]]
                elif len(reduced) == 3:
                    order = list(_BORDER_SIDES)
                    reduced = [reduced[0], reduced[1],
                               reduced[2], reduced[1]]
                for side, word in zip(order, reduced):
                    put(side, component, word, important)
            stated = True
        else:
            # A shorthand states each component at most once
            # and resets the ones it does not state.
            found = {}
            for token in tokens:
                kind, word = _border_component(token)
                if not kind or kind in found:
                    found = None
                    break
                found[kind] = word
            if found is None:
                continue
            for side in targets:
                put(side, "style", found.get("style", "none"),
                    important)
                put(side, "width", found.get("width", "some"),
                    important)
                put(side, "color", found.get("color", "some"),
                    important)
            stated = True
    if not stated:
        return ("", False)
    bordered = False
    decisive_important = False
    for side in _BORDER_SIDES:
        held = sides[side]
        style = held.get("style", ("none", False))
        width = held.get("width", ("some", False))
        color = held.get("color", ("some", False))
        if (style[0] not in ("none", "hidden")
                and width[0] != "zero" and color[0] != "clear"):
            bordered = True
            decisive_important = (decisive_important
                                  or style[1] or width[1]
                                  or color[1])
        elif style[1] or width[1] or color[1]:
            # An important statement hiding this side counts
            # for the plain outcome only when no side shows.
            if not bordered:
                decisive_important = True
    return ("bordered" if bordered else "plain",
            decisive_important)


def _bordered(style: str | None,
              rules: list | None = None, tag: str = "",
              class_attr: str | None = None,
              element_id: str | None = None) -> bool:
    """Whether an element's own stated border would show,
    under the same cascade as alignment (inline
    ``!important`` > sheet ``!important`` > inline > sheet).
    A stated plain border overrides a stylesheet border;
    neither is kept beyond the one bit."""
    inline, inline_important = _border_declaration(style or "")
    sheet, sheet_important = _sheet_value(
        rules or [], "border", tag, class_attr, element_id)
    if inline and inline_important:
        value = inline
    elif sheet and sheet_important:
        value = sheet
    else:
        value = inline or sheet
    return value == "bordered"


# The only ``display`` values read: ``none`` hides the element
# and everything inside it, as in a browser — a book that sets
# an answer key, a duplicate navigation block, or a footnote
# aside ``display: none`` does not show it in the reading flow,
# and showing it here would put words on the page the book
# itself withholds. Any other stated value shows the element,
# which is also how an author overrides the ``hidden``
# attribute (the browser's own stylesheet hides ``[hidden]``;
# any author ``display`` beats it). Only the common one-word
# values are read; a multi-keyword value (``block flow``) or an
# unknown word states nothing here.
_DISPLAYS = {
    "none", "block", "inline", "inline-block", "list-item",
    "table", "inline-table", "table-row", "table-cell",
    "table-caption", "table-row-group", "table-header-group",
    "table-footer-group", "table-column", "table-column-group",
    "flex", "inline-flex", "grid", "inline-grid", "flow-root",
    "contents", "run-in",
}


def _is_hidden(style: str | None, hidden_attr: bool,
               rules: list | None = None, tag: str = "",
               class_attr: str | None = None,
               element_id: str | None = None) -> bool:
    """Whether an element is hidden from the reading flow: a
    stated CSS ``display: none`` (inline or stylesheet, under
    the same cascade as alignment) hides it and its whole
    subtree — no descendant declaration brings it back, as in
    a browser; a stated ``display`` of any other read value
    shows it, overriding a ``hidden`` attribute; with no
    display stated, the ``hidden`` attribute hides it."""
    stated = _cascaded(style, "display", _DISPLAYS,
                       rules, tag, class_attr, element_id)
    if stated:
        return stated == "none"
    return hidden_attr


def _element_hidden(element, rules: list | None = None) -> bool:
    """``_is_hidden`` for one XML element."""
    return _is_hidden(element.get("style"),
                      element.get("hidden") is not None,
                      rules, _local_name(element.tag),
                      element.get("class"), element.get("id"))


# The only ``visibility`` values read. Unlike ``display:
# none``, ``visibility: hidden`` keeps the element's place —
# a hidden list item still consumes its number, a hidden
# cell stays in the grid empty — and it inherits, yet a
# descendant may state ``visible`` again and show, as in a
# browser, so the walk carries the effective state down
# instead of skipping the subtree. ``collapse`` removes a
# table row, row group, or cell from the grid (its subtree
# with it); on anything else it reads as ``hidden``.
_VISIBILITIES = {"visible", "hidden", "collapse"}
_COLLAPSE_TAGS = {"tr", "td", "th", "thead", "tbody", "tfoot"}

# A stated ``opacity`` of zero hides the same way — the
# element keeps its place — with one difference: opacity
# multiplies down the tree, so nothing inside a fully
# transparent element can show again, whatever it states
# (``visibility: visible`` or its own ``opacity: 1``), as in
# a browser. Only zero (or a negative value, which a browser
# clamps to zero) is read as hiding; a partial opacity shows
# at full strength here — fading is a showing this reader
# does not render — and the stated number itself is never
# kept. ``initial``/``unset`` state the default full opacity;
# ``inherit`` (the parent's computed value) and ``calc()``
# are not read.
_OPACITY_VALUE = re.compile(
    r"^([+-]?(?:\d+(?:\.\d+)?|\.\d+)"
    r"(?:e[+-]?\d+)?)(%)?$")


def _opacity_value(value: str) -> str:
    """One ``opacity`` value reduced to "gone" (zero or
    below, clamped), "shown" (stated above zero), or ""
    when it states nothing this reader honours."""
    if value in ("initial", "unset"):
        return "shown"
    match = _OPACITY_VALUE.match(value)
    if match is None:
        return ""
    return "gone" if float(match.group(1)) <= 0 else "shown"


def _opacity_declaration(
        declarations: str) -> tuple[str, bool]:
    """The ``opacity`` a declaration block states, as
    (value, important) with the value already reduced by
    ``_opacity_value``, or ("", False) — the same
    ``!important``/last-valid-wins reading as
    ``_spacing_declaration``."""
    found = ("", False)
    for declaration in declarations[:8192].split(";"):
        name, sep, value = declaration.partition(":")
        if not sep or name.strip().lower() != "opacity":
            continue
        value = value.strip().lower()
        important = value.endswith("!important")
        if important:
            value = value[:-len("!important")].strip()
        reduced = _opacity_value(value)
        if reduced and (important or not found[1]):
            found = (reduced, important)
    return found


def _opacity(style: str | None,
             rules: list | None = None, tag: str = "",
             class_attr: str | None = None,
             element_id: str | None = None) -> str:
    """An element's stated CSS ``opacity``, reduced to
    "gone", "shown", or "" when it states none this reader
    honours, under the same cascade as alignment. "shown"
    is stated, not absent: an inline ``opacity: 1`` beats a
    stylesheet's ``opacity: 0`` on the same element — but
    it cannot bring back words an ancestor made fully
    transparent."""
    inline, inline_important = _opacity_declaration(style or "")
    sheet, sheet_important = _sheet_value(
        rules or [], "opacity", tag, class_attr, element_id)
    if inline and inline_important:
        return inline
    if sheet and sheet_important:
        return sheet
    return inline or sheet


def _visibility(style: str | None, rules: list | None = None,
                tag: str = "", class_attr: str | None = None,
                element_id: str | None = None) -> str:
    """The ``visibility`` an element states (inline or
    stylesheet, same cascade as alignment), or "" when it
    states none this reader honours and inherits. A stated
    ``opacity`` of zero states "gone" instead, whatever
    ``visibility`` the element also states: fully
    transparent words do not show."""
    if _opacity(style, rules, tag, class_attr,
                element_id) == "gone":
        return "gone"
    return _cascaded(style, "visibility", _VISIBILITIES,
                     rules, tag, class_attr, element_id)


def _element_visibility(element, rules: list | None = None) -> str:
    """``_visibility`` for one XML element."""
    return _visibility(element.get("style"), rules,
                       _local_name(element.tag),
                       element.get("class"), element.get("id"))


def _effective_visible(stated: str,
                       inherited: bool | None) -> bool | None:
    """Whether an element shows, from its stated visibility
    and the state it inherits: True shows, False is
    ``visibility: hidden`` (a descendant may state
    ``visible`` and show again), and None is fully
    transparent (``opacity: 0`` on this element or an
    ancestor), which no descendant statement undoes. Both
    False and None are falsy, so callers asking only
    "does it show" read either as no."""
    if inherited is None or stated == "gone":
        return None
    if stated == "visible":
        return True
    if stated in ("hidden", "collapse"):
        return False
    return inherited


# The only text directions a block or run may carry. A chapter
# in a right-to-left language states it with ``dir="rtl"`` (on
# the html/body, a container, a paragraph, or an inline span)
# or with CSS ``direction: rtl`` inline or by class, and a
# nested left-to-right passage states ``ltr`` the same way;
# either way only one of these two words survives, so nothing
# of the book's markup or CSS text itself reaches the page.
# ``direction`` inherits, with ``ltr`` its initial value: a
# stated ``initial`` states that ``ltr`` again (carried, so a
# nested reset inside a container stated ``rtl`` works), a
# stated ``inherit``/``unset`` keeps the enclosing value, and
# ``revert``, a keyword beside another or twice, quoted or
# functional values, and vendor-prefixed spellings state
# nothing. The value only governs the directionality of
# content the reader already renders; the bidirectional
# algorithm itself is the browser's (documented limit).
# ``dir="auto"`` is not read: it asks the browser to guess the
# direction from the first strong character, a guess this
# reader does not make — unstated direction stays unstated.
# A stated CSS ``unicode-bidi`` is read (see
# ``normalize_unicode_bidi``), but the ``<bdi>``/``<bdo>``
# elements, which isolate or override the bidirectional
# algorithm inside a run, are still not read (documented
# limit).
_DIRECTIONS = {"rtl", "ltr"}


def _direction(style: str | None, dir_attr: str | None,
               rules: list | None = None, tag: str = "",
               class_attr: str | None = None,
               element_id: str | None = None) -> str:
    """An element's stated text direction, "rtl", "ltr", or ""
    when it states none this reader honours, following the
    browser cascade: the ``dir`` attribute is a presentational
    hint any CSS ``direction`` declaration beats (inline or
    stylesheet, ``!important`` as usual, the same cascade as
    alignment) — ``initial`` stating ``ltr`` again, so a
    passage stated back to it inside a container stated
    ``rtl`` keeps its own direction, and a stated
    ``inherit``/``unset`` keeping the enclosing direction
    over the hint, as the property inherits; with no CSS
    stated, a ``dir`` of exactly
    ``rtl``/``ltr`` (any case) holds. ``dir="auto"`` and any
    other value state nothing here, and neither does a
    ``<bdi>``/``<bdo>`` element: its ``dir`` means isolation
    or override, not ordinary directionality, and honouring
    it as the latter would state something the element does
    not mean."""
    if tag in ("bdi", "bdo"):
        return ""
    stated = _cascaded_decoration(
        style, "direction", _direction_value,
        rules, tag, class_attr, element_id)
    if stated == "inherit":
        # A stated ``inherit``/``unset`` keeps the
        # enclosing direction (the property
        # inherits) and, as CSS, beats the ``dir``
        # hint beside it, so it states no value of
        # its own here.
        return ""
    if stated:
        return stated
    attr = (dir_attr or "").strip().lower()
    return attr if attr in _DIRECTIONS else ""


def _with_direction(emphasis: frozenset, direction: str) -> frozenset:
    """``emphasis`` with its direction replaced by a stated one
    ("" keeps the inherited direction, as direction inherits
    in a browser until a nested element states its own)."""
    if direction in _DIRECTIONS:
        return (emphasis - _DIRECTIONS) | {direction}
    return emphasis


def _stated_direction(emphasis: frozenset) -> str:
    """The direction an emphasis set carries, or ""."""
    if "rtl" in emphasis:
        return "rtl"
    return "ltr" if "ltr" in emphasis else ""


def _list_style(style: str | None, type_attr: str | None,
                rules: list | None = None, tag: str = "",
                class_attr: str | None = None,
                element_id: str | None = None,
                inherited: str = "") -> str:
    """A list's (or item's) stated marker style, or "" when it
    states none this reader honours, under the browser cascade:
    the ``type`` attribute is a presentational hint any stylesheet
    rule beats; a normal inline style beats normal rules; a
    stylesheet ``!important`` beats a normal inline style; an
    inline ``!important`` beats everything. The ``list-style``
    shorthand states the style together with the position and
    resets it to ``disc`` when it names none, declaration order
    deciding between shorthand and longhand beside it, inline
    and in a stylesheet block alike (see
    ``_list_style_declarations``). With nothing stated,
    ``inherited`` (the enclosing list's style, for an item) holds,
    as ``list-style-type`` inherits in a browser."""
    inline = {prop: (value, important)
              for prop, value, important in
              _list_style_declarations(style or "")}
    inline, inline_important = inline.get(
        "list-style-type", ("", False))
    sheet, sheet_important = _sheet_value(
        rules or [], "list-style-type", tag, class_attr, element_id)
    if inline and inline_important:
        return inline
    if sheet and sheet_important:
        return sheet
    if inline:
        return inline
    if sheet:
        return sheet
    hint = _LIST_TYPE_STYLES.get((type_attr or "").strip(), "")
    return hint or inherited


@dataclass
class EpubCell:
    """One table cell: ``header`` for a ``th``, plain for a ``td``,
    with the same segment shape a paragraph carries (plain runs and
    link runs), so a link inside a cell is vetted exactly like a
    link inside a paragraph. An empty cell keeps its place — column
    alignment is information — with no segments and empty text.
    ``colspan``/``rowspan`` carry the book's grid spans as bounded
    integers (never markup): a row's colspans sum to at most
    ``MAX_CELLS_PER_ROW`` columns and a rowspan is at most
    ``MAX_ROWSPAN``, so a hostile table cannot claim a layout
    wider or taller than the reader will render."""

    header: bool = False
    segments: list = field(default_factory=list)
    text: str = ""
    colspan: int = 1
    rowspan: int = 1
    # One of _DIRECTIONS or "": the direction the book states
    # for this cell (its own, or inherited from the row, table,
    # or a container), never markup copied from the book.
    direction: str = ""
    # The normalized language tag the book states for this
    # cell (its own, or inherited the same way), or "" when
    # it states none usable — never attribute text copied
    # from the book.
    language: str = ""
    # One of _WRITING_MODES or "": the writing mode the
    # book states for this cell (its own, or inherited
    # from the row, table, or a container), never CSS
    # text copied from the book.
    writing_mode: str = ""
    # One of _TEXT_ORIENTATIONS or "": the text
    # orientation the book states for this cell (its
    # own, or inherited the same way), never CSS text
    # copied from the book.
    text_orientation: str = ""
    # One of _TEXT_COMBINES or "": the text combine
    # the book states for this cell (its own, or
    # carried the same way), never CSS text copied
    # from the book.
    text_combine: str = ""
    # One of _BREAK_INSIDE_VALUES or "": the
    # keep-together the book states for this cell
    # itself, never CSS text copied from the book.
    break_inside: str = ""
    # One of _COLUMN_KINDS or "": the multi-column layout
    # the book states for this cell itself, never CSS
    # text copied from the book.
    columns: str = ""
    # One of _ORPHANS_WIDOWS_VALUES or "": the fewest
    # lines the book asks to leave before a break in
    # this cell (its own, or inherited from the row,
    # table, or a container), never CSS text copied
    # from the book. A stated or inherited 2, the
    # initial value, is "" here.
    orphans: str = ""
    # The same for the fewest lines to carry past a
    # break in this cell.
    widows: str = ""
    # One of _ALIGN_LAST_VALUES or "": the last-line
    # alignment the book states for this cell (its own, or
    # inherited from the row, table, or a container), never
    # CSS text copied from the book. A stated or inherited
    # ``auto``, the initial value, is "" here.
    align_last: str = ""

    def __post_init__(self) -> None:
        self.direction = normalize_direction(
            self.direction)
        self.language = normalize_language_tag(self.language) or ""
        if self.writing_mode not in _WRITING_MODES:
            self.writing_mode = ""
        if self.text_orientation not in _TEXT_ORIENTATIONS:
            self.text_orientation = ""
        if self.text_combine not in _TEXT_COMBINES:
            self.text_combine = ""
        if self.break_inside not in _BREAK_INSIDE_VALUES:
            self.break_inside = ""
        if self.columns not in _COLUMN_KINDS:
            self.columns = ""
        if self.orphans not in _ORPHANS_WIDOWS_VALUES:
            self.orphans = ""
        if self.widows not in _ORPHANS_WIDOWS_VALUES:
            self.widows = ""
        if self.align_last not in _ALIGN_LAST_VALUES:
            self.align_last = ""


class EpubParagraph(str):
    """A paragraph's plain text — a real ``str``, so search, the
    text cap, and equality with plain text work as before — carrying
    ``segments``: the same text split into plain runs,
    :class:`EpubLink` runs, :class:`EpubEmphasis` runs, and
    :class:`EpubRuby` groups (whose plain text states
    ``base(annotation)``), in
    order, for the reader to render internal links, emphasis,
    and ruby annotations
    where the book places them, and ``kind``: the
    block the book placed it in (``p``, a heading level, ``li``,
    ``blockquote``, ``pre``, ``tr``, ``dt``/``dd``, or ``hr`` for
    a scene break), so the reader
    can show the
    book's own structure — headings, lists, quotations, tables —
    instead of flattening every block into the same paragraph.
    The kind is one of a fixed allowlist, never markup copied from
    the book. A ``tr`` row also carries ``cells`` (its
    :class:`EpubCell` list, header flags and per-cell segments);
    its plain text is the cells joined with ``" | "``, so search
    and the text cap read a row exactly as they read any block,
    and its ``segments`` share the cells' link runs."""

    segments: list
    kind: str
    cells: list
    align: str
    align_last: str
    direction: str
    language: str
    writing_mode: str
    text_orientation: str
    text_combine: str
    indent: str
    white_space: str
    line_height: str
    inset: str
    shaded: bool
    bordered: bool
    clear: str
    page_break_before: bool
    break_inside: str
    columns: str
    orphans: str
    widows: str
    list_kind: str
    list_value: int | None
    list_new: bool
    list_style: str

    def __new__(cls, text: str, segments: list | None = None,
                kind: str = "p", cells: list | None = None,
                align: str = "", list_kind: str = "",
                list_value: int | None = None,
                list_new: bool = False, list_style: str = "",
                direction: str = "", indent: str = "",
                white_space: str = "", line_height: str = "",
                inset: str = "", shaded: bool = False, bordered: bool = False,
                clear: str = "", page_break_before: bool = False,
                language: str = "", writing_mode: str = "",
                text_orientation: str = "",
                text_combine: str = "",
                break_inside: str = "",
                columns: str = "",
                orphans: str = "",
                widows: str = "",
                align_last: str = ""):
        paragraph = super().__new__(cls, text)
        paragraph.segments = segments if segments is not None else [text]
        paragraph.kind = kind if kind in _PARAGRAPH_KINDS else "p"
        paragraph.cells = cells if cells is not None else []
        # One of _ALIGNMENTS or "": the alignment the book states
        # for this block (its own, or inherited from a container),
        # never CSS text copied from the book.
        paragraph.align = align if align in _ALIGNMENTS else ""
        # One of _ALIGN_LAST_VALUES or "": the last-line
        # alignment the book states for this block (its own,
        # or inherited from a container or the chapter), so
        # a justified paragraph's last line sits where the
        # book set it — never CSS text copied from the book.
        # A stated or inherited ``auto``, the initial value,
        # is "" here, the reader's own last line.
        paragraph.align_last = (
            align_last if align_last in _ALIGN_LAST_VALUES
            else "")
        # One of _DIRECTIONS or "": the direction the book
        # states for this block (its own, or inherited from a
        # container), so the reader sets the whole block —
        # not only its inline runs — right-to-left or
        # left-to-right as stated. Never book markup.
        paragraph.direction = normalize_direction(
            direction)
        # The normalized language tag the book states for
        # this block (its own, or inherited from a container
        # or the chapter), or "" when it states none usable,
        # so the reader states the whole block's language —
        # not only a foreign passage's — for hyphenation and
        # screen readers. Never attribute text from the book.
        paragraph.language = (
            normalize_language_tag(language) or "")
        # One of _WRITING_MODES or "": the writing mode
        # the book states for this block (its own, or
        # inherited from a container or the chapter), so
        # the reader sets the whole block — not only its
        # inline runs — in vertical columns or horizontal
        # lines as stated. Never CSS text from the book.
        paragraph.writing_mode = (
            writing_mode if writing_mode in _WRITING_MODES
            else "")
        # One of _TEXT_ORIENTATIONS or "": the text
        # orientation the book states for this block
        # (its own, or inherited from a container or
        # the chapter), so the reader sets the whole
        # block's glyphs in a vertical column — not
        # only its inline runs' — upright, mixed, or
        # sideways as stated. Never CSS text from the
        # book.
        paragraph.text_orientation = (
            text_orientation
            if text_orientation in _TEXT_ORIENTATIONS
            else "")
        # One of _TEXT_COMBINES or "": the text
        # combine the book states for this block
        # (its own, or carried from a container or
        # the chapter), so the reader sets the whole
        # block's short runs — not only its inline
        # runs' — horizontally inside a vertical
        # column, or back to the column's usual
        # setting, as stated. Never CSS text from
        # the book.
        paragraph.text_combine = (
            text_combine if text_combine in _TEXT_COMBINES
            else "")
        # One of _INDENTS or "": the first-line indent the book
        # states for this block (its own, or inherited from a
        # container) — "indent" for a stated positive
        # ``text-indent``, "hanging" for a stated negative one —
        # never the stated length or any CSS text.
        paragraph.indent = indent if indent in _INDENTS else ""
        # One of _PRESERVED_WHITE_SPACES or "": the preserved
        # line breaks the book states for this block (its own,
        # or inherited from a container), so its text keeps the
        # author's lines — verse, code — instead of flattening
        # into flowing prose. Never CSS text from the book.
        paragraph.white_space = (
            white_space if white_space in _PRESERVED_WHITE_SPACES
            else "")
        # One of _LINE_HEIGHTS or "": the leading the book
        # states for this block (its own, or inherited from a
        # container) — "tight" for verse set close, "loose"
        # for large-print set open — never the stated value
        # or any CSS text.
        paragraph.line_height = (
            line_height if line_height in _LINE_HEIGHTS else "")
        # One of _INSETS or "": the sides this block sits inset
        # from (its own stated margin/padding, or a container's
        # that shifts it) — a quotation or letter set in from
        # the margin by class — never the stated length or any
        # CSS text.
        paragraph.inset = inset if inset in _INSETS else ""
        # True when the book states a background wash that
        # would show on this block (its own, or a container's
        # showing behind it) — a sidebar or pull quote set
        # apart by color — never the stated color or any CSS.
        paragraph.shaded = bool(shaded)
        # True when the book states a visible border on this
        # block (its own, or a container's box around it) --
        # a sidebar or warning box set apart by a rule --
        # never the stated width, style, color, or any CSS.
        paragraph.bordered = bool(bordered)
        # One of _CLEAR_VALUES or "": the sides this block
        # starts below floats on, as the book states with CSS
        # ``clear`` (its own, or a cleared container's or empty
        # spacer's carried to it as the first text block
        # after them) — the heading after a pull quote starts
        # below it instead of wrapping beside it. Never CSS
        # text from the book.
        paragraph.clear = clear if clear in _CLEAR_VALUES else ""
        # True when the book states a fresh page before this
        # block (CSS ``break-before``/``break-after`` or the
        # legacy aliases, its own or a container's, empty
        # spacer's, or preceding block's carried to it as the
        # first text block after the break) — the part title
        # starts apart from what precedes it instead of
        # flattening into the flow. One bit only, never CSS
        # text from the book, and it carries no words, so
        # search and the text cap never see it.
        paragraph.page_break_before = page_break_before is True
        # One of _BREAK_INSIDE_VALUES or "": the
        # keep-together the book states for this block
        # (its own, or a container's carried to each
        # block inside it) — the stanza or quotation
        # stays whole where the reader is paged or
        # printed instead of splitting across the break.
        # One allowlisted word only, never CSS text from
        # the book, and it carries no words, so search
        # and the text cap never see it.
        paragraph.break_inside = (
            break_inside if break_inside in _BREAK_INSIDE_VALUES
            else "")
        # One of _COLUMN_KINDS or "": the multi-column
        # layout of the container this block sits in (or
        # the block's own), stamped on it so the reader
        # shows it with its neighbours inside one fixed
        # multi-column box. One allowlisted kind only,
        # never CSS text from the book, and it carries
        # no words, so search and the text cap never
        # see it.
        paragraph.columns = (
            columns if columns in _COLUMN_KINDS else "")
        # One of _ORPHANS_WIDOWS_VALUES or "" each: the
        # fewest lines the book asks to leave before a
        # break in this block (``orphans``) and to carry
        # past one (``widows``), its own or inherited
        # from a container or the chapter — the stanza
        # does not strand one line at a page's foot or
        # head where the reader is paged or printed.
        # One allowlisted count each, never CSS text
        # from the book; a stated or inherited 2, the
        # initial value, stamps nothing, and neither
        # carries words, so search and the text cap
        # never see them.
        paragraph.orphans = (
            orphans if orphans in _ORPHANS_WIDOWS_VALUES
            else "")
        paragraph.widows = (
            widows if widows in _ORPHANS_WIDOWS_VALUES
            else "")
        # A list item also carries which list it sits in and, for
        # an ordered list, the marker number the book counts it
        # as — steps and references lose their meaning flattened
        # into bullets. Only "ul"/"ol" and a bounded integer ride
        # here, never book markup; a continuation paragraph of a
        # multi-paragraph item keeps the list kind with no number.
        paragraph.list_kind = (
            list_kind if paragraph.kind == "li"
            and list_kind in ("ul", "ol") else "")
        paragraph.list_value = (
            list_value if paragraph.list_kind == "ol"
            and isinstance(list_value, int)
            and not isinstance(list_value, bool)
            and -1_000_000 <= list_value <= 1_000_000 else None)
        # True on the first item of a list, so two lists back to
        # back stay two lists in the reader.
        paragraph.list_new = bool(list_new and paragraph.list_kind)
        # The marker style the book states for the item's list
        # (letters, roman numerals, a bullet shape, or none), one
        # of _LIST_STYLES or "" — never CSS or attribute text.
        paragraph.list_style = (
            list_style if paragraph.list_kind
            and list_style in _LIST_STYLES else "")
        return paragraph


class EpubDetails(str):
    """One collapsible section (``<details>``) in the chapter
    flow: a real ``str`` whose plain text is the summary's
    words then the content blocks' words, joined with
    newlines in reading order — so search, the text cap, and
    equality with plain text read the whole section, summary
    and folded content alike, exactly as the reader shows
    them once opened. ``summary_blocks`` is the first
    ``<summary>`` child's blocks (usually one paragraph;
    an image stated on the label rides there too), the
    always-visible label; ``blocks`` is the collapsible
    content in order — paragraphs, images, tables, lists,
    nested sections — each built exactly as at chapter level,
    so emphasis and vetted internal links inside the summary
    or the content survive. ``is_open`` is the book's stated
    ``open`` attribute (its presence, whatever its value, as
    in a browser): the one attribute the reader rebuilds,
    on a bare ``<details>``/``<summary>`` with no other
    attribute or style from the book. A section with no
    summary child has no label blocks — the reader rebuilds
    it without a ``<summary>`` and the browser supplies its
    own default label; a second ``<summary>`` is ordinary
    content, and content stated before the summary is still
    content, shown after the label as a browser shows it.
    An empty section (no summary, no content) is dropped at
    extraction and never reaches here from a book."""

    summary_blocks: list
    blocks: list
    is_open: bool
    kind: str
    segments: list
    cells: list
    break_inside: str
    columns: str
    orphans: str
    widows: str
    align_last: str

    def __new__(cls, summary_blocks: list | None = None,
                blocks: list | None = None,
                is_open: bool = False,
                break_inside: str = "",
                columns: str = "",
                orphans: str = "",
                widows: str = "",
                align_last: str = ""):
        summary = [block for block in summary_blocks
                   if isinstance(block, (str, EpubImage))] \
            if isinstance(summary_blocks, (list, tuple)) else []
        content = [block for block in blocks
                   if isinstance(block, (str, EpubImage))] \
            if isinstance(blocks, (list, tuple)) else []
        text = "\n".join(
            str(block) for block in [*summary, *content]
            if isinstance(block, str) and str(block))
        details = super().__new__(cls, text)
        details.summary_blocks = summary
        details.blocks = content
        details.is_open = is_open is True
        # One of _BREAK_INSIDE_VALUES or "": the
        # keep-together the book states for the section
        # (its own, or a container's carried to it).
        details.break_inside = (
            break_inside if break_inside in _BREAK_INSIDE_VALUES
            else "")
        # One of _COLUMN_KINDS or "": the multi-column
        # layout of a container around the section,
        # stamped on the group itself; the section's own
        # stated columns are stamped on its blocks.
        details.columns = (
            columns if columns in _COLUMN_KINDS else "")
        # One of _ORPHANS_WIDOWS_VALUES or "" each: the
        # line counts the book states for the section
        # (its own, or inherited from a container).
        details.orphans = (
            orphans if orphans in _ORPHANS_WIDOWS_VALUES
            else "")
        details.widows = (
            widows if widows in _ORPHANS_WIDOWS_VALUES
            else "")
        # One of _ALIGN_LAST_VALUES or "": the last-line
        # alignment the book states for the section (its
        # own, or inherited from a container).
        details.align_last = (
            align_last if align_last in _ALIGN_LAST_VALUES
            else "")
        details.kind = "details"
        details.segments = []
        details.cells = []
        return details

    @property
    def summary_text(self) -> str:
        """The label's plain text, or "" when the book stated
        no summary (or only an image on it)."""
        return "\n".join(
            str(block) for block in self.summary_blocks
            if isinstance(block, str) and str(block))

    @property
    def summary(self) -> EpubParagraph | None:
        """The label's first text block, or None."""
        for block in self.summary_blocks:
            if isinstance(block, EpubParagraph):
                return block
        return None


def _make_details(summary_blocks: list, blocks: list,
                  is_open: bool = False,
                  break_inside: str = "",
                  columns: str = "",
                  orphans_widows: tuple = ("", ""),
                  align_last: str = ""
                  ) -> EpubDetails | None:
    """One extracted section, or None when it is empty: a
    ``<details>`` stating no summary and no content (or only
    scene breaks at its content's edges, which separate
    nothing) is dropped, so a hostile chapter of empty
    sections cannot flood the flow with widgets. Scene
    breaks inside the summary or content are bounded as at
    chapter level."""
    summary = _normalize_scene_breaks(list(summary_blocks))
    content = _normalize_scene_breaks(list(blocks))
    if not summary and not content:
        return None
    orphans, widows = _stamped_orphans_widows(orphans_widows)
    return EpubDetails(summary, content, is_open, break_inside,
                       columns, orphans, widows,
                       align_last=align_last)


class EpubFigure(str):
    """One captioned figure (``<figure>`` with a
    ``<figcaption>``) in the chapter flow: a real ``str``
    whose plain text is the content blocks' words with the
    caption's words where the book places the caption —
    before the content, after it, or between blocks, as a
    browser shows it — joined with newlines in reading
    order, so search, the text cap, and equality with plain
    text read the figure and its caption together, exactly
    as the reader shows them. ``caption_blocks`` is the
    first ``<figcaption>`` child's blocks; ``blocks`` is
    the figure's other content in order — images,
    paragraphs, code, tables, lists, nested sections and
    figures — each built exactly as at chapter level, so
    emphasis and vetted internal links in the caption or
    the content survive; ``caption_at`` is how many content
    blocks precede the caption. Flattened into loose
    paragraphs, the caption loses what it captions, and a
    reader left to guess would show the image's alternative
    text as a second, invented caption beside the book's
    own; kept as one group, the reader rebuilds a bare
    ``<figure>``/``<figcaption>`` with no attribute or
    style from the book, and an image inside shows its
    alternative text only as alternative text. A figure
    stating no ``<figcaption>`` is not grouped at all — its
    blocks read in the flow as before — while a stated but
    empty or hidden caption still groups the figure, with
    no caption blocks: the book stated its caption, so
    none is invented from alternative text. A second
    ``<figcaption>``, and one nested in a container, is
    ordinary content. An empty figure (no caption words,
    no content) is dropped at extraction and never reaches
    here from a book."""

    caption_blocks: list
    blocks: list
    caption_at: int
    kind: str
    segments: list
    cells: list
    break_inside: str
    columns: str
    orphans: str
    widows: str
    align_last: str

    def __new__(cls, caption_blocks: list | None = None,
                blocks: list | None = None,
                caption_at: int = 0,
                break_inside: str = "",
                columns: str = "",
                orphans: str = "",
                widows: str = "",
                align_last: str = ""):
        caption = [block for block in caption_blocks
                   if isinstance(block, (str, EpubImage))] \
            if isinstance(caption_blocks, (list, tuple)) else []
        content = [block for block in blocks
                   if isinstance(block, (str, EpubImage))] \
            if isinstance(blocks, (list, tuple)) else []
        if (not isinstance(caption_at, int)
                or isinstance(caption_at, bool)):
            caption_at = len(content)
        caption_at = max(0, min(caption_at, len(content)))
        ordered = (content[:caption_at] + caption
                   + content[caption_at:])
        text = "\n".join(
            str(block) for block in ordered
            if isinstance(block, str) and str(block))
        figure = super().__new__(cls, text)
        figure.caption_blocks = caption
        figure.blocks = content
        figure.caption_at = caption_at
        # One of _BREAK_INSIDE_VALUES or "": the
        # keep-together the book states for the figure
        # (its own, or a container's carried to it), so
        # the picture and its caption stay together
        # where the reader is paged or printed.
        figure.break_inside = (
            break_inside if break_inside in _BREAK_INSIDE_VALUES
            else "")
        # One of _COLUMN_KINDS or "": the multi-column
        # layout of a container around the figure,
        # stamped on the group itself; the figure's own
        # stated columns are stamped on its blocks.
        figure.columns = (
            columns if columns in _COLUMN_KINDS else "")
        # One of _ORPHANS_WIDOWS_VALUES or "" each: the
        # line counts the book states for the figure
        # (its own, or inherited from a container).
        figure.orphans = (
            orphans if orphans in _ORPHANS_WIDOWS_VALUES
            else "")
        figure.widows = (
            widows if widows in _ORPHANS_WIDOWS_VALUES
            else "")
        # One of _ALIGN_LAST_VALUES or "": the last-line
        # alignment the book states for the figure (its
        # own, or inherited from a container).
        figure.align_last = (
            align_last if align_last in _ALIGN_LAST_VALUES
            else "")
        figure.kind = "figure"
        figure.segments = []
        figure.cells = []
        return figure

    @property
    def caption_text(self) -> str:
        """The caption's plain text, or "" when the book
        stated an empty or hidden caption (or only an image
        in it)."""
        return "\n".join(
            str(block) for block in self.caption_blocks
            if isinstance(block, str) and str(block))

    @property
    def ordered_blocks(self) -> list:
        """Content and caption in reading order."""
        return (self.blocks[:self.caption_at]
                + self.caption_blocks
                + self.blocks[self.caption_at:])


def _make_figure(caption_blocks: list, blocks: list,
                 caption_at: int = 0,
                 break_inside: str = "",
                 columns: str = "",
                 orphans_widows: tuple = ("", ""),
                 align_last: str = ""
                 ) -> EpubFigure | None:
    """One extracted captioned figure, or None when it is
    empty: a ``<figure>`` whose stated caption and content
    are both empty (or only scene breaks at their edges,
    which separate nothing) is dropped, so a hostile
    chapter of empty figures cannot flood the flow with
    figure boxes. Scene breaks inside the caption or
    content are bounded as at chapter level, on each side
    of the caption so its place among the content holds."""
    caption = _normalize_scene_breaks(list(caption_blocks))
    before = _normalize_scene_breaks(list(blocks[:caption_at]))
    after = _normalize_scene_breaks(list(blocks[caption_at:]))
    if not caption and not before and not after:
        return None
    orphans, widows = _stamped_orphans_widows(orphans_widows)
    return EpubFigure(caption, before + after, len(before),
                      break_inside, columns, orphans, widows,
                      align_last=align_last)


def _block_images(blocks: list) -> list:
    """Every image in a block flow, nested sections and
    figures included, in reading order (a section's summary
    before its content, a figure's caption where it sits)."""
    images: list = []
    for block in blocks:
        if isinstance(block, EpubImage):
            images.append(block)
        elif isinstance(block, EpubDetails):
            images.extend(_block_images(block.summary_blocks))
            images.extend(_block_images(block.blocks))
        elif isinstance(block, EpubFigure):
            images.extend(_block_images(block.ordered_blocks))
    return images


def _replace_images(blocks: list, vetted_by_raw: dict) -> list:
    """A block flow with each raw image reference replaced by
    its vetted image, unvetted ones dropped — inside
    collapsible sections and captioned figures too, a group
    left empty by the dropping dropped with them (a figure
    whose picture is dropped keeps its caption and words;
    the caption's place among what remains holds)."""
    kept: list = []
    for block in blocks:
        if isinstance(block, EpubImage):
            vetted = vetted_by_raw.get(id(block))
            if vetted is not None:
                kept.append(vetted)
        elif isinstance(block, EpubDetails):
            made = _make_details(
                _replace_images(block.summary_blocks,
                                vetted_by_raw),
                _replace_images(block.blocks, vetted_by_raw),
                block.is_open,
                getattr(block, "break_inside", ""),
                getattr(block, "columns", ""),
                (getattr(block, "orphans", ""),
                 getattr(block, "widows", "")),
                align_last=getattr(block, "align_last", ""))
            if made is not None:
                kept.append(made)
        elif isinstance(block, EpubFigure):
            before = _replace_images(
                block.blocks[:block.caption_at], vetted_by_raw)
            made = _make_figure(
                _replace_images(block.caption_blocks,
                                vetted_by_raw),
                before + _replace_images(
                    block.blocks[block.caption_at:],
                    vetted_by_raw),
                len(before),
                getattr(block, "break_inside", ""),
                getattr(block, "columns", ""),
                (getattr(block, "orphans", ""),
                 getattr(block, "widows", "")),
                align_last=getattr(block, "align_last", ""))
            if made is not None:
                kept.append(made)
        else:
            kept.append(block)
    return kept


def _link_segments(blocks: list):
    """Every segment that may carry a link run in a block
    flow — paragraphs, table cells (whose runs the row also
    shares), ruby parts, and a section's summary and content
    and a figure's caption and content recursively. The
    caller dedupes by identity."""
    for block in blocks:
        if isinstance(block, EpubDetails):
            yield from _link_segments(block.summary_blocks)
            yield from _link_segments(block.blocks)
        elif isinstance(block, EpubFigure):
            yield from _link_segments(block.ordered_blocks)
        elif isinstance(block, EpubParagraph):
            runs = list(block.segments)
            for cell in block.cells:
                runs.extend(cell.segments)
            for segment in runs:
                if isinstance(segment, EpubRuby):
                    yield from (part for _role, part
                                in segment.parts)
                else:
                    yield segment


# A scene break's plain text: the conventional asterism, so
# the extracted text, full-text search, and the reader all
# agree on what stands between the scenes. The reader shows
# the block itself as a bare ``<hr>``; no attribute of the
# book's element (class, style, a stated width or colour) is
# read, so nothing of its markup reaches the page.
_SCENE_BREAK_TEXT = "* * *"


def _scene_break() -> EpubParagraph:
    return EpubParagraph(
        _SCENE_BREAK_TEXT, [_SCENE_BREAK_TEXT], "hr")


def _is_scene_break(block: object) -> bool:
    return getattr(block, "kind", "") == "hr"


def _clear_leading_page_break(block: object) -> None:
    """Drop a stated page break on a flow's first block,
    descending into a section's summary or a figure's first
    block in reading order: it separates the block from
    nothing before it."""
    if isinstance(block, EpubDetails):
        inner = block.summary_blocks or block.blocks
    elif isinstance(block, EpubFigure):
        inner = block.ordered_blocks
    elif isinstance(block, EpubParagraph):
        block.page_break_before = False
        return
    else:
        return
    if inner:
        _clear_leading_page_break(inner[0])


def _normalize_scene_breaks(blocks: list,
                            chapter_edge: bool = False) -> list:
    """Scene breaks bounded, as edge ``<br>`` breaks are: a run
    of consecutive breaks is one break (a hostile chapter of
    nothing but ``<hr>`` cannot flood the flow), and a break
    at a chapter's edge — before its first block or after its
    last — is dropped, ornament separating nothing from
    nothing; a break between two blocks (an image counts) is
    the author's and stays. At a chapter edge a stated page
    break on the first block is dropped the same way: the
    chapter already starts fresh. Inside a section or
    figure the first block's page break is kept — the group
    itself sits mid-chapter, so the break still separates
    it from what precedes the group."""
    kept: list = []
    for block in blocks:
        if isinstance(block, EpubDetails):
            # A section's own content is bounded the same
            # way; one left with no summary and no content
            # (only edge breaks) is empty and drops out.
            block = _make_details(
                block.summary_blocks, block.blocks, block.is_open,
                getattr(block, "break_inside", ""),
                getattr(block, "columns", ""),
                (getattr(block, "orphans", ""),
                 getattr(block, "widows", "")),
                align_last=getattr(block, "align_last", ""))
            if block is None:
                continue
        elif isinstance(block, EpubFigure):
            # A figure's caption and content are bounded the
            # same way; one left with neither drops out.
            block = _make_figure(
                block.caption_blocks, block.blocks,
                block.caption_at,
                getattr(block, "break_inside", ""),
                getattr(block, "columns", ""),
                (getattr(block, "orphans", ""),
                 getattr(block, "widows", "")),
                align_last=getattr(block, "align_last", ""))
            if block is None:
                continue
        if _is_scene_break(block) and (
                not kept or _is_scene_break(kept[-1])):
            continue
        kept.append(block)
    while kept and _is_scene_break(kept[-1]):
        kept.pop()
    if chapter_edge and kept:
        _clear_leading_page_break(kept[0])
    return kept


@dataclass
class EpubChapter:
    """One spine document as plain text. ``note`` explains a chapter
    that was skipped (oversized, unparseable, escaping href, …);
    such a chapter has no paragraphs, and the rest of the book
    still reads.

    ``blocks`` is the chapter in reading order: paragraph strings,
    :class:`EpubDetails` sections, :class:`EpubFigure` captioned
    figures, and :class:`EpubImage` objects
    interleaved where the chapter markup places them (an image
    inside a paragraph splits that paragraph at that point; a
    section's plain text is its summary then its content and a
    figure's is its content with its caption where the book
    places it, so each sits in ``paragraphs`` as one
    entry). ``paragraphs`` and
    ``images`` are the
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


def _clean_preserved(value: str, collapse_spaces: bool) -> str:
    """One run of a block whose line breaks are the author's
    (a stated ``white-space: pre``/``pre-wrap``/``pre-line``/
    ``break-spaces``, or a ``<pre>`` block): breaks survive as
    ``\\n`` in the extracted text and its segments, so search
    reads the same words and the reader can show the lines.
    Spaces before a break are dropped (they show as nothing);
    indentation after one is kept, except under ``pre-line``,
    where runs of spaces collapse to one and a line's leading
    space goes, as in a browser. A run's edge spaces mid-line
    are kept — they separate its words from the next run's."""
    value = (value.replace(_LINE_BREAK, "\n")
             .replace("\r\n", "\n").replace("\r", "\n"))
    cleaned = "".join(
        ch if ch.isprintable() or ch in "\n\t" else " "
        for ch in value)
    if collapse_spaces:
        cleaned = re.sub(r"[ \t]+", " ", cleaned)
        cleaned = re.sub(r" ?\n ?", "\n", cleaned)
    else:
        cleaned = re.sub(r"[ \t]+\n", "\n", cleaned)
    return cleaned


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
        if _local_name(child.tag) == "br":
            parts.append(" ")  # a break separates, never glues
        elif _local_name(child.tag) not in _SKIP_TAGS:
            # A ruby annotation states itself in parentheses
            # after its base, as in a paragraph's plain text,
            # so a heading that is the chapter title reads the
            # same in both places; ``rp`` is skipped above.
            inner = _inline_text(child)
            if _local_name(child.tag) == "rt" and inner:
                inner = f"({inner})"
            parts.append(inner)
        parts.append(child.tail or "")
    return "".join(parts)


def _visible_inline_text(element: ElementTree.Element,
                         rules: list | None = None,
                         visible: bool = True) -> str:
    """``_inline_text`` withholding what the book hides: a
    ``display: none`` descendant contributes nothing, and
    ``visibility: hidden`` words stay out unless a descendant
    states ``visible`` again. For the chapter title, which a
    hidden heading must not supply."""
    if _element_hidden(element, rules):
        return ""
    visible = _effective_visible(
        _element_visibility(element, rules), visible)
    parts = [element.text or ""] if visible else []
    for child in element:
        if _local_name(child.tag) == "br":
            if visible:
                parts.append(" ")
        elif _local_name(child.tag) not in _SKIP_TAGS:
            inner = _visible_inline_text(child, rules, visible)
            if _local_name(child.tag) == "rt" and inner:
                inner = f"({inner})"
            parts.append(inner)
        if visible:
            parts.append(child.tail or "")
    return "".join(parts)


def _has_block_descendant(element: ElementTree.Element) -> bool:
    # A collapsible section (or a stray summary) or a figure
    # inside a paragraph splits it where it sits, as a block
    # does.
    return any(
        _local_name(descendant.tag) in _BLOCK_TAGS
        or _local_name(descendant.tag) in (
            "details", "summary", "figure")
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
# link and emphasis runs, and raw image references, in document
# order. Adjacent runs of the same kind merge so inline markup
# (<span>, …) never splits a paragraph; only an image, a link or
# emphasis boundary, or a block boundary does.
_FlowBuffer = list  # str | EpubLink | EpubEmphasis | EpubImage
#                     | _SCENE_BREAK


def _append_text(
    buffer: _FlowBuffer, raw: str, href: str | None = None,
    emphasis: frozenset = frozenset(),
) -> None:
    if not raw:
        return
    emphasis = _clean_emphasis(emphasis)
    last = buffer[-1] if buffer else None
    if href is not None:
        if (isinstance(last, EpubLink) and last.href == href
                and last.emphasis == emphasis):
            last.text += raw
        else:
            buffer.append(EpubLink(raw, href, emphasis=emphasis))
    elif emphasis:
        if (isinstance(last, EpubEmphasis)
                and last.emphasis == emphasis):
            last.text += raw
        else:
            buffer.append(EpubEmphasis(raw, emphasis))
    elif type(last) is str:
        buffer[-1] += raw
    else:
        buffer.append(raw)


def _ruby_role(emphasis: frozenset) -> str:
    """The ruby role a raw run states: ``"annotation"`` inside
    ``<rt>``/``<rtc>``, ``"base"`` inside ``<ruby>``/``<rb>``
    but outside an annotation, ``""`` outside ruby entirely.
    A stray ``<rt>`` states an annotation with no base."""
    if "rt" in emphasis:
        return "annotation"
    return "base" if "ruby" in emphasis else ""


def _append_segment(segments: list, cleaned: str,
                    href: str | None,
                    emphasis: frozenset) -> None:
    """Append one cleaned run to a paragraph's segments,
    merging with the previous segment where they are the same
    kind. Consecutive ruby runs coalesce into one
    :class:`EpubRuby` — base and annotation parts in order,
    the ``ruby``/``rt`` words stripped from each part's own
    emphasis — so the reader rebuilds one ``<ruby>`` around
    them and the plain text states ``base(annotation)``; a
    non-ruby run (a word, a separating space) ends the group,
    as a second ``<ruby>`` element after a space is a second
    group in the book too."""
    emphasis = _clean_emphasis(emphasis)
    role = _ruby_role(emphasis)
    part_emphasis = emphasis - {"ruby", "rt"}
    if href is not None:
        segment: object = EpubLink(
            cleaned, href, emphasis=part_emphasis)
    elif part_emphasis:
        segment = EpubEmphasis(cleaned, part_emphasis)
    else:
        segment = cleaned
    if role:
        last = segments[-1] if segments else None
        if not isinstance(last, EpubRuby):
            last = EpubRuby()
            segments.append(last)
        if last.parts and last.parts[-1][0] == role:
            previous = last.parts[-1][1]
            if (isinstance(previous, EpubLink)
                    and isinstance(segment, EpubLink)
                    and previous.href == segment.href
                    and previous.emphasis == segment.emphasis):
                previous.text += cleaned
                return
            if (isinstance(previous, EpubEmphasis)
                    and isinstance(segment, EpubEmphasis)
                    and previous.emphasis == segment.emphasis):
                previous.text += cleaned
                return
            if type(previous) is str and type(segment) is str:
                last.parts[-1] = (role, previous + cleaned)
                return
        last.parts.append((role, segment))
        return
    last = segments[-1] if segments else None
    if (isinstance(last, EpubLink)
            and isinstance(segment, EpubLink)
            and last.href == segment.href
            and last.emphasis == segment.emphasis):
        last.text += cleaned
    elif (isinstance(last, EpubEmphasis)
            and isinstance(segment, EpubEmphasis)
            and last.emphasis == segment.emphasis):
        last.text += cleaned
    elif type(last) is str and type(segment) is str:
        segments[-1] += cleaned
    else:
        segments.append(segment)


def _uniform_run_language(runs: list) -> str:
    """The one language every word-bearing run states, or
    "". A block whose words all state the same language
    carries it on the block itself, so the reader states
    it once there instead of on every run; a block mixing
    languages (a foreign passage inside it) states none
    at block level and each run states its own. A run
    stating no language among stated ones breaks the
    uniformity the same way — its words' language is the
    enclosing one the runs alone do not prove."""
    languages = {
        _stated_language(_clean_emphasis(emphasis))
        for raw, _href, emphasis in runs if raw.strip()}
    return languages.pop() if len(languages) == 1 else ""


def _uniform_run_writing_mode(runs: list) -> str:
    """The one writing mode every word-bearing run states,
    or "". A block whose words all state the same mode
    carries it on the block itself, so the reader states
    it once there instead of on every run; a block mixing
    modes (a horizontal passage inside a vertical one)
    states none at block level and each run states its
    own. A run stating no mode among stated ones breaks
    the uniformity the same way — its words' mode is the
    enclosing one the runs alone do not prove."""
    modes = {
        _stated_writing_mode(_clean_emphasis(emphasis))
        for raw, _href, emphasis in runs if raw.strip()}
    return modes.pop() if len(modes) == 1 else ""


def _uniform_run_text_combine(runs: list) -> str:
    """The one text combine every word-bearing run
    states, or "". A block whose words all state the
    same combine carries it on the block itself, so
    the reader states it once there instead of on
    every run; a block mixing combines (a combined
    year inside an uncombined column, a ``none``
    passage inside a combined one) states none at
    block level and each run states its own. A run
    stating no combine among stated ones breaks the
    uniformity the same way — its words' combine is
    the enclosing one the runs alone do not prove."""
    values = {
        _stated_text_combine(_clean_emphasis(emphasis))
        for raw, _href, emphasis in runs if raw.strip()}
    return values.pop() if len(values) == 1 else ""


def _uniform_run_text_orientation(runs: list) -> str:
    """The one text orientation every word-bearing run
    states, or "". A block whose words all state the
    same orientation carries it on the block itself, so
    the reader states it once there instead of on every
    run; a block mixing orientations (a mixed passage
    inside an upright one) states none at block level
    and each run states its own. A run stating no
    orientation among stated ones breaks the uniformity
    the same way — its words' orientation is the
    enclosing one the runs alone do not prove."""
    values = {
        _stated_text_orientation(_clean_emphasis(emphasis))
        for raw, _href, emphasis in runs if raw.strip()}
    return values.pop() if len(values) == 1 else ""


def _preserved_paragraph(runs: list, kind: str, align: str,
                         list_info: tuple, direction: str,
                         indent: str,
                         white_space: str,
                         line_height: str = "",
                         inset: str = "",
                         shaded: bool = False,
                         bordered: bool = False,
                         clear: str = "",
                         page_break_before: bool = False,
                         language: str = "",
                         writing_mode: str = "",
                         text_orientation: str = "",
                         text_combine: str = "",
                         break_inside: str = "",
                         orphans_widows: tuple = ("", ""),
                         align_last: str = ""
                         ) -> EpubParagraph | None:
    """One paragraph whose line breaks are the author's (see
    ``_paragraph_from_runs``): the runs cleaned with their
    breaks kept, joined exactly as authored — no separator
    space is invented at a run boundary, the preserved text
    carries its own — with blank lines at the edges dropped
    and at most one empty line in a row inside. The plain
    text is the segments joined, breaks included."""
    collapse_spaces = white_space == "pre-line"
    pieces: list = []
    for raw, href, emphasis in runs:
        cleaned = _clean_preserved(raw, collapse_spaces)
        cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
        if cleaned:
            pieces.append([cleaned, href,
                           _clean_emphasis(emphasis)])
    if not pieces:
        return None
    # Blank lines at the edges are source formatting, not
    # lines of the work (a browser drops the newline right
    # after a ``<pre>`` start tag the same way).
    while pieces:
        pieces[0][0] = re.sub(r"^(?:[ \t]*\n)+", "", pieces[0][0])
        if pieces[0][0]:
            break
        pieces.pop(0)
    while pieces:
        pieces[-1][0] = re.sub(r"(?:\n[ \t]*)+$", "", pieces[-1][0])
        if pieces[-1][0]:
            break
        pieces.pop()
    if not pieces:
        return None
    segments: list = []
    for cleaned, href, emphasis in pieces:
        if segments:
            # A break run split across run boundaries is
            # still at most one empty line.
            previous_text = _segment_text(segments[-1])
            excess = (len(previous_text)
                      - len(previous_text.rstrip("\n"))
                      + len(cleaned) - len(cleaned.lstrip("\n"))
                      - 2)
            if excess > 0:
                cleaned = cleaned[excess:]
                if not cleaned:
                    continue
        _append_segment(segments, cleaned, href, emphasis)
    text = "".join(_segment_text(segment) for segment in segments)
    if not text.strip():
        return None
    return EpubParagraph(
        text, segments, kind, align=align,
        list_kind=list_info[0] if list_info else "",
        list_value=list_info[1] if len(list_info) > 1 else None,
        list_new=bool(len(list_info) > 2 and list_info[2]),
        list_style=list_info[3] if len(list_info) > 3 else "",
        direction=direction, indent=indent,
        white_space=white_space, line_height=line_height,
        inset=inset, shaded=shaded, bordered=bordered,
        clear=clear, page_break_before=page_break_before,
        language=language or _uniform_run_language(runs),
        writing_mode=(writing_mode
                      or _uniform_run_writing_mode(runs)),
        text_orientation=(
            text_orientation
            or _uniform_run_text_orientation(runs)),
        text_combine=(
            text_combine
            or _uniform_run_text_combine(runs)),
        break_inside=break_inside,
        orphans=_stamped_orphans_widows(orphans_widows)[0],
        widows=_stamped_orphans_widows(orphans_widows)[1],
        align_last=align_last)


def _paragraph_from_runs(runs: list, kind: str = "p",
                         align: str = "",
                         list_info: tuple = (),
                         direction: str = "",
                         indent: str = "",
                         white_space: str = "",
                         line_height: str = "",
                         inset: str = "",
                         shaded: bool = False,
                         bordered: bool = False,
                         clear: str = "",
                         page_break_before: bool = False,
                         language: str = "",
                         writing_mode: str = "",
                         text_orientation: str = "",
                         text_combine: str = "",
                         break_inside: str = "",
                         orphans_widows: tuple = ("", ""),
                         align_last: str = ""
                         ) -> EpubParagraph | None:
    """One paragraph from raw (text, href-or-None, emphasis) runs,
    or None when the runs hold no words. The paragraph's plain
    text is the runs cleaned together, exactly as before links
    existed — except a ruby annotation, whose plain text
    states ``base(annotation)`` so base and annotation never
    run together; the segments are the same words split at
    link, emphasis, and ruby boundaries, with the separating
    space as its own
    plain run (so a run's own text never carries the spaces
    around it, an authored space inside a ruby group aside).

    A block whose stated ``white_space`` preserves breaks (or
    a ``pre`` block stating none, which a browser's own
    stylesheet sets to ``pre``) keeps the author's lines
    instead: breaks and indentation survive in the plain text
    and the segments alike, blank lines at the block's edges
    are dropped, and a run of blank lines inside it is at most
    one empty line, so a hostile block cannot flood the page
    with emptiness. ``white_space="normal"`` is a stated
    switch-off, not an absence: it flattens even a ``pre``
    block, as the book stated.

    A ``<br>`` (the ``_LINE_BREAK`` sentinel in a run) breaks
    the block into the author's lines the same way even when
    no ``white-space`` preserves them: each line is cleaned as
    flowing prose, the lines join with ``\\n`` in the plain
    text and the segments alike, breaks at the block's edges
    are dropped, and a run of breaks inside it is at most one
    empty line, so a hostile block cannot flood the page with
    emptiness either. The reader shows such a block at one
    fixed ``white-space:pre-line``."""
    if white_space in _PRESERVED_WHITE_SPACES or (
            kind == "pre" and not white_space):
        return _preserved_paragraph(
            runs, kind, align, list_info, direction, indent,
            white_space if white_space in _PRESERVED_WHITE_SPACES
            else "pre", line_height, inset, shaded, bordered,
            clear, page_break_before, language, writing_mode,
            text_orientation, text_combine, break_inside,
            orphans_widows, align_last)
    if any(_LINE_BREAK in raw for raw, _, _ in runs):
        lines: list = [[]]
        for raw, href, emphasis in runs:
            pieces = raw.split(_LINE_BREAK)
            for position, piece in enumerate(pieces):
                if position:
                    lines.append([])
                if piece:
                    lines[-1].append((piece, href, emphasis))
        built = [_paragraph_from_runs(line) for line in lines]
        while built and built[0] is None:
            built.pop(0)
        while built and built[-1] is None:
            built.pop()
        if not any(built):
            return None
        text_parts: list = []
        segments: list = []
        empty = 0
        for line in built:
            if line is None:
                empty += 1
                continue
            if text_parts:
                separator = "\n" * (2 if empty else 1)
                text_parts.append(separator)
                segments.append(separator)
            empty = 0
            text_parts.append(str(line))
            segments.extend(line.segments)
        return EpubParagraph(
            "".join(text_parts), segments, kind, align=align,
            list_kind=list_info[0] if list_info else "",
            list_value=list_info[1] if len(list_info) > 1 else None,
            list_new=bool(len(list_info) > 2 and list_info[2]),
            list_style=list_info[3] if len(list_info) > 3 else "",
            direction=direction, indent=indent,
            line_height=line_height, inset=inset, shaded=shaded,
            bordered=bordered, clear=clear,
            page_break_before=page_break_before,
            language=language or _uniform_run_language(runs),
            writing_mode=(writing_mode
                          or _uniform_run_writing_mode(runs)),
            text_orientation=(
                text_orientation
                or _uniform_run_text_orientation(runs)),
            text_combine=(
                text_combine
                or _uniform_run_text_combine(runs)),
            break_inside=break_inside,
            orphans=_stamped_orphans_widows(
                orphans_widows)[0],
            widows=_stamped_orphans_widows(
                orphans_widows)[1],
            align_last=align_last)
    segments = []
    # The whitespace between one cleaned run and the next, so a
    # separating space is stated once — and so source formatting
    # inside a ruby group (the newline and indent a pretty-
    # printed chapter puts between base and annotation) can be
    # told from an authored space between two annotated words.
    gap = ""
    gap_in_ruby = False
    previous_trailing = ""
    previous_in_ruby = False
    for raw, href, emphasis in runs:
        cleaned = _clean_text(raw)
        if not cleaned:
            gap += raw
            gap_in_ruby = gap_in_ruby or bool(
                raw.strip() == "" and raw
                and _ruby_role(_clean_emphasis(emphasis)))
            continue
        leading = raw[:len(raw) - len(raw.lstrip())]
        between = previous_trailing + gap + leading
        role = _ruby_role(_clean_emphasis(emphasis))
        # Whether the whitespace between the runs sits inside
        # the ruby group (a space between two annotated words
        # of one group) or outside it (the space between two
        # groups, which ends the first).
        between_in_ruby = (
            gap_in_ruby
            or (previous_trailing and previous_in_ruby)
            or (leading and role))
        prefix = ""
        if segments and between:
            continuing_ruby = (
                role and isinstance(segments[-1], EpubRuby)
                and between_in_ruby)
            if continuing_ruby:
                # An annotation attaches to its base, never a
                # space away from it in the plain text, and
                # formatting whitespace inside the group (a
                # newline and indent between base and
                # annotation, or between pairs) separates
                # nothing. An authored space inside the group —
                # between two annotated words, or inside a
                # multi-word base or annotation — still
                # separates, as part of the run it precedes, so
                # the group stays one group.
                last_role = (segments[-1].parts[-1][0]
                             if segments[-1].parts else "")
                if ("\n" not in between and "\r" not in between
                        and not (role == "annotation"
                                 and last_role == "base")):
                    prefix = " "
            elif not _segment_text(segments[-1]).endswith(" "):
                segments.append(" ")
        _append_segment(segments, prefix + cleaned, href, emphasis)
        gap = ""
        gap_in_ruby = False
        previous_trailing = raw[len(raw.rstrip()):]
        previous_in_ruby = bool(role)
    text = "".join(_segment_text(segment) for segment in segments)
    if not text:
        return None
    return EpubParagraph(
        text, segments, kind, align=align,
        list_kind=list_info[0] if list_info else "",
        list_value=list_info[1] if len(list_info) > 1 else None,
        list_new=bool(len(list_info) > 2 and list_info[2]),
        list_style=list_info[3] if len(list_info) > 3 else "",
        direction=direction, indent=indent,
        line_height=line_height, inset=inset, shaded=shaded,
        bordered=bordered, clear=clear,
        page_break_before=page_break_before,
        language=language or _uniform_run_language(runs),
        writing_mode=(writing_mode
                      or _uniform_run_writing_mode(runs)),
        text_orientation=(
            text_orientation
            or _uniform_run_text_orientation(runs)),
        text_combine=(
            text_combine
            or _uniform_run_text_combine(runs)),
        break_inside=break_inside,
        orphans=_stamped_orphans_widows(orphans_widows)[0],
        widows=_stamped_orphans_widows(orphans_widows)[1],
        align_last=align_last)


def _span(value, cap: int) -> int:
    """A ``colspan``/``rowspan`` attribute as a bounded integer.
    Only a plain run of digits counts (leading zeros fine);
    anything else — missing, signed, fractional, words, markup —
    and zero (HTML's rowspan-to-section-end, which this reader
    does not track sections for) reads as one, the safe cell."""
    if value is None:
        return 1
    text = str(value).strip()
    if not text.isdigit():
        return 1
    if len(text) > 10:
        return cap
    return max(1, min(cap, int(text)))


def _row_blocks(raw_cells: list, images: list,
                break_inside: str = "",
                orphans_widows: tuple = ("", ""),
                align_last: str = "") -> list:
    """One table row as flow blocks: the ``tr`` paragraph, then any
    images the row's cells embedded (an image inside a cell cannot
    sit inside the rendered table cell without breaking the row,
    so it follows the row in the flow, where the reader shows it
    as a figure).     ``raw_cells`` is ``(header, runs, colspan,
    rowspan, direction, break_inside, columns,
    orphans_widows, align_last)`` tuples, and
    ``break_inside`` is the keep-together stated for the
    row itself (its own, or its table's, section's, or a
    container's carried to it); ``orphans_widows`` is
    the line-count pair the row states or inherits the
    same way, each cell carrying its own pair, and
    ``align_last`` the last-line alignment the row states
    or inherits the same way, each cell carrying its own. Empty cells keep their place; a row of only
    empty cells is dropped (its images still show). Past
    ``MAX_CELLS_PER_ROW`` cells the excess merges into the last
    cell, joined with ``" | "``, so no words are lost to the cap.
    Colspans are honoured but the row's grid is at most
    ``MAX_CELLS_PER_ROW`` columns wide: each cell keeps at least
    its own column, and a claim past the remaining width is cut
    to what is left."""
    if len(raw_cells) > MAX_CELLS_PER_ROW:
        head = raw_cells[:MAX_CELLS_PER_ROW - 1]
        excess = raw_cells[MAX_CELLS_PER_ROW - 1:]
        merged_runs: list = []
        for position, (_, runs, _, _, _, _, _, _, _) in (
                enumerate(excess)):
            if position:
                merged_runs.append((" | ", None, frozenset()))
            merged_runs.extend(runs)
        raw_cells = head + [(
            excess[0][0], merged_runs,
            min(MAX_COLSPAN, sum(cell[2] for cell in excess)),
            excess[0][3], excess[0][4], excess[0][5],
            excess[0][6], excess[0][7], excess[0][8])]
    cells = []
    used = 0
    for position, (header, runs, colspan, rowspan,
                   direction, cell_break_inside,
                   cell_columns,
                   cell_orphans_widows,
                   cell_align_last) in enumerate(raw_cells):
        # Reserve one column for every cell still to come, so
        # the grid never exceeds the cap and no cell vanishes.
        room = MAX_CELLS_PER_ROW - used - (
            len(raw_cells) - position - 1)
        colspan = max(1, min(colspan, room))
        used += colspan
        paragraph = _paragraph_from_runs(runs, direction=direction)
        cells.append(EpubCell(
            header=header,
            segments=paragraph.segments if paragraph else [],
            text=str(paragraph) if paragraph else "",
            colspan=colspan,
            rowspan=max(1, min(MAX_ROWSPAN, rowspan)),
            direction=direction,
            language=paragraph.language if paragraph else "",
            writing_mode=(paragraph.writing_mode
                          if paragraph else ""),
            text_orientation=(paragraph.text_orientation
                              if paragraph else ""),
            text_combine=(paragraph.text_combine
                          if paragraph else ""),
            break_inside=cell_break_inside,
            columns=cell_columns,
            orphans=_stamped_orphans_widows(
                cell_orphans_widows)[0],
            widows=_stamped_orphans_widows(
                cell_orphans_widows)[1],
            align_last=cell_align_last,
        ))
    if not any(cell.text for cell in cells):
        return list(images)
    segments: list = []
    for position, cell in enumerate(cells):
        if position:
            segments.append(" | ")
        segments.extend(cell.segments)
    row = EpubParagraph(
        " | ".join(cell.text for cell in cells), segments, "tr",
        cells, break_inside=break_inside,
        orphans=_stamped_orphans_widows(orphans_widows)[0],
        widows=_stamped_orphans_widows(orphans_widows)[1],
        align_last=align_last)
    return [row, *images]


def _resolve_kind(tag: str, context: str) -> str:
    """The block kind a block element's words carry. A plain
    paragraph inside a list item, quotation, or definition
    term/description is that item, quotation, term, or
    description — a glossary's pairing is information a screen
    reader announces, and flattening it loses which definition
    belongs to which term; a heading, item, quotation,
    preformatted block, term, or description keeps its own kind
    wherever it sits; every other block tag (caption, …) reads
    as a paragraph. A table row never lends its kind: rows are
    built by the table code, not by flattening their cells into
    a paragraph."""
    if tag in _PARAGRAPH_KINDS and tag not in ("p", "tr"):
        return tag
    return context if context in (
        "li", "blockquote", "dt", "dd") else "p"


def _flush_flow(buffer: _FlowBuffer, out: list, kind: str = "p",
                align: str = "", pending: list | None = None,
                direction: str = "", writing_mode: str = "",
                indent: str = "",
                white_space: str = "",
                line_height: str = "",
                inset: str = "", shaded: bool = False, bordered: bool = False,
                clear_holder: list | None = None,
                page_break_holder: list | None = None,
                text_orientation: str = "",
                text_combine: str = "",
                break_inside: str = "",
                orphans_widows: tuple = ("", ""),
                align_last: str = "") -> None:
    runs: list = []

    def flush_runs() -> None:
        # The first paragraph an item produces carries its marker
        # number; later paragraphs of the same item are
        # continuations (list kind, no number), so one item is
        # never counted twice.
        list_info: tuple = ()
        if pending is not None and kind == "li":
            list_info = (pending[0],
                         None if pending[2] else pending[1],
                         pending[3] and not pending[2],
                         pending[4] if len(pending) > 4 else "")
        # A pending clear (a cleared container's, an empty
        # spacer's) is carried to the first text block made
        # here and consumed there; a flush that makes no
        # paragraph leaves it pending for the next block. A
        # pending page break is carried and consumed the
        # same way.
        paragraph = _paragraph_from_runs(
            runs, kind, align, list_info, direction, indent,
            white_space, line_height, inset, shaded, bordered,
            clear_holder[0] if clear_holder else "",
            bool(page_break_holder and page_break_holder[0]),
            writing_mode=writing_mode,
            text_orientation=text_orientation,
            text_combine=text_combine,
            break_inside=break_inside,
            orphans_widows=orphans_widows,
            align_last=align_last)
        if paragraph is not None and clear_holder:
            clear_holder[0] = ""
        if paragraph is not None and page_break_holder:
            page_break_holder[0] = False
        if paragraph is not None and pending is not None:
            pending[2] = True
        if paragraph is not None:
            out.append(paragraph)
        runs.clear()

    for item in buffer:
        if item is _SCENE_BREAK:
            flush_runs()
            out.append(_scene_break())
        elif isinstance(item, str):
            runs.append((item, None, frozenset()))
        elif isinstance(item, EpubLink):
            runs.append((item.text, item.href, item.emphasis))
        elif isinstance(item, EpubEmphasis):
            runs.append((item.text, None, item.emphasis))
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
    emphasis: frozenset = frozenset(),
    rules: list | None = None,
    visible: bool = True,
) -> None:
    """Append an inline element's text, links, and images to
    ``buffer`` in document order. The element has no block
    descendant (the caller checked), so everything inside is
    inline: words, emphasis, links, and images wherever they sit —
    directly, in a link, in a figure/div, or in an SVG cover
    wrapper. Text inside an ``a`` element is recorded as a link
    run; an image inside a link stays an image, splitting the
    paragraph there as any image does."""
    if _element_hidden(element, rules):
        return
    visible = _effective_visible(
        _element_visibility(element, rules), visible)
    if _local_name(element.tag) == "a":
        href = _link_href(element) or href
    tag = _local_name(element.tag)
    if tag == "br" and not visible:
        return
    if tag == "br":
        # The author's own line break, carried as the sentinel
        # under whatever link/emphasis surrounds it; its
        # attributes state nothing this reader honours.
        _append_text(buffer, _LINE_BREAK, href, emphasis)
        return
    if tag == "hr":
        # The author's scene break inside a block: it splits
        # the block where it sits, as an image does. Its
        # attributes state nothing this reader honours.
        if visible:
            buffer.append(_SCENE_BREAK)
        return
    (caps, numeric, ligatures, variant_position,
     east_asian, alternates) = _font_variant(
        element.get("style"), rules, tag,
        element.get("class"), element.get("id"))
    emphasis = _emphasis_for(
        tag, emphasis,
        _vertical_align(element.get("style"), rules, tag,
                        element.get("class"), element.get("id")),
        _font_emphasis(element.get("style"), rules, tag,
                       element.get("class"), element.get("id")),
        _text_transform(element.get("style"), rules, tag,
                        element.get("class"), element.get("id")),
        caps,
        _stated_spacing("letter-spacing",
                        element.get("style"), rules, tag,
                        element.get("class"),
                        element.get("id")),
        _stated_spacing("word-spacing",
                        element.get("style"), rules, tag,
                        element.get("class"),
                        element.get("id")),
        _direction(element.get("style"), element.get("dir"),
                   rules, tag, element.get("class"),
                   element.get("id")),
        _font_size(element.get("style"), rules, tag,
                   element.get("class"), element.get("id")),
        _font_family(element.get("style"), rules, tag,
                     element.get("class"),
                     element.get("id")),
        _float(element.get("style"), rules, tag,
               element.get("class"), element.get("id")),
        _font_stretch(element.get("style"), rules, tag,
                      element.get("class"),
                      element.get("id")),
        _hyphens(element.get("style"), rules, tag,
                 element.get("class"), element.get("id")),
        *_word_breaking(element.get("style"), rules, tag,
                        element.get("class"),
                        element.get("id")),
        decoration_style=_decoration_style(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id")),
        decoration_thickness=_decoration_thickness(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id")),
        decoration_color=_decoration_color(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id")),
        decoration_skip_ink=_decoration_skip_ink(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id")),
        underline_offset=_underline_offset(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id")),
        underline_position=_underline_position(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id")),
        emphasis_style=_emphasis_style(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id")),
        emphasis_color=_emphasis_color(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id")),
        emphasis_position=_emphasis_position(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id")),
        text_color=_text_color(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id")),
        numeric=numeric,
        ligatures=ligatures,
        variant_position=variant_position,
        east_asian=east_asian,
        alternates=alternates,
        kerning=_font_kerning(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id")),
        text_justify=_text_justify(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id")),
        line_break=_line_break(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id")),
        hanging_punctuation=_hanging_punctuation(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id")),
        font_synthesis=_font_synthesis(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id")),
        text_wrap=_text_wrap(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id")),
        font_optical_sizing=_font_optical_sizing(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id")),
        font_variant_emoji=_font_variant_emoji(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id")),
        text_rendering=_text_rendering(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id")),
        ruby_position=_ruby_position(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id")),
        ruby_align=_ruby_align(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id")),
        tab_size=_tab_size(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id")),
        caption_side=_caption_side(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id")),
        empty_cells=_empty_cells(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id")),
        border_collapse=_border_collapse(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id")),
        table_layout=_table_layout(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id")),
        border_spacing=_border_spacing(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id")),
        list_style_position=_list_style_position(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id")),
        text_overflow=_text_overflow(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id")),
        font_size_adjust=_font_size_adjust(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id")),
        text_spacing_trim=_text_spacing_trim(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id")),
        text_autospace=_text_autospace(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id")),
        unicode_bidi=_unicode_bidi(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id")),
        image_rendering=_image_rendering(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id")),
        object_fit=_object_fit(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id")),
        object_position=_object_position(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id")), aspect_ratio=_aspect_ratio(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id")), image_orientation=_image_orientation(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id")), box_sizing=_box_sizing(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id")),
        text_size_adjust=_text_size_adjust(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id")),
        writing_mode=_writing_mode(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id")),
        text_orientation=_text_orientation(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id")),
        text_combine=_text_combine(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id")),
        language=_element_language(element))
    if visible:
        _append_text(buffer, element.text or "", href, emphasis)
    for child in element:
        tag = _local_name(child.tag)
        child_visible = _effective_visible(
            _element_visibility(child, rules), visible)
        if tag in _SKIP_TAGS:
            pass
        elif tag == "hr":
            if child_visible and not _element_hidden(child, rules):
                buffer.append(_SCENE_BREAK)
        elif tag in ("img", "image"):
            image = (None if _element_hidden(child, rules)
                     or not child_visible
                     else _stamp_box_sizing(_stamp_image_orientation(_stamp_aspect_ratio(_stamp_object_position(
                         _stamp_object_fit(
                             _stamp_image_rendering(
                                 _raw_image(child), emphasis,
                                 _image_rendering(
                                     child.get("style"),
                                     rules, tag,
                                     child.get("class"),
                                     child.get("id"))),
                             emphasis,
                             _object_fit(
                                 child.get("style"), rules, tag,
                                 child.get("class"),
                                 child.get("id"))),
                         emphasis,
                         _object_position(
                             child.get("style"), rules, tag,
                             child.get("class"),
                             child.get("id"))), emphasis, _aspect_ratio(
                             child.get("style"), rules, tag,
                             child.get("class"),
                             child.get("id"))), emphasis, _image_orientation(
                             child.get("style"), rules, tag,
                             child.get("class"), child.get("id"))), emphasis, _box_sizing(
                             child.get("style"), rules, tag,
                             child.get("class"), child.get("id"))))
            if image is not None:
                buffer.append(image)
        elif tag == "svg":
            image = (None if _element_hidden(child, rules)
                     or not child_visible
                     else _stamp_box_sizing(_stamp_image_orientation(_stamp_aspect_ratio(_stamp_object_position(
                         _stamp_object_fit(
                             _stamp_image_rendering(
                                 _raw_inline_svg(child), emphasis,
                                 _image_rendering(
                                     child.get("style"),
                                     rules, tag,
                                     child.get("class"),
                                     child.get("id"))),
                             emphasis,
                             _object_fit(
                                 child.get("style"), rules, tag,
                                 child.get("class"),
                                 child.get("id"))),
                         emphasis,
                         _object_position(
                             child.get("style"), rules, tag,
                             child.get("class"),
                             child.get("id"))), emphasis, _aspect_ratio(
                             child.get("style"), rules, tag,
                             child.get("class"),
                             child.get("id"))), emphasis, _image_orientation(
                             child.get("style"), rules, tag,
                             child.get("class"), child.get("id"))), emphasis, _box_sizing(
                             child.get("style"), rules, tag,
                             child.get("class"), child.get("id"))))
            if image is not None:
                buffer.append(image)
            elif any(_local_name(d.tag) == "image"
                     for d in child.iter()):
                _inline_flow(child, buffer, href, emphasis, rules,
                             visible)
            # else: a refused/empty drawing shows nothing
        else:
            _inline_flow(child, buffer, href, emphasis, rules,
                         visible)
        if visible:
            _append_text(buffer, child.tail or "", href, emphasis)


_CELL_BLOCK_TAGS = _BLOCK_TAGS | {
    "div", "section", "article", "ul", "ol", "figure", "hr", "br",
    "thead", "tbody", "tfoot", "td", "th",
    # A collapsible section or a captioned figure inside a
    # cell flattens into it — summary/caption and content
    # where they sit, separated by spaces — as blocks in a
    # cell do: a cell is one place in the grid, not a
    # chapter, so there is no widget to fold or figure box
    # to draw there.
    "details", "summary",
}


def _cell_runs(element, images: list, href: str | None = None,
               emphasis: frozenset = frozenset(),
               rules: list | None = None,
               visible: bool = True) -> list:
    """A cell's words as raw (text, href, emphasis) runs. Blocks inside a
    cell (paragraphs, list items, quotations) flatten into the
    cell separated by spaces — a cell is one place in the grid,
    not a chapter — links keep their runs, images are collected
    into ``images`` for the row to emit after itself, and a
    nested table flattens into the cell (its cells joined with
    ``" | "``, its rows with ``"; "``) so inner rows can never
    corrupt the outer row's columns."""
    runs: list = []

    def walk(node, href, emphasis, visible=True) -> None:
        if _element_hidden(node, rules):
            return
        visible = _effective_visible(
            _element_visibility(node, rules), visible)
        if _local_name(node.tag) == "a":
            href = _link_href(node) or href
        node_tag = _local_name(node.tag)
        (caps, numeric, ligatures, variant_position,
         east_asian, alternates) = _font_variant(
            node.get("style"), rules, node_tag,
            node.get("class"), node.get("id"))
        emphasis = _emphasis_for(
            node_tag, emphasis,
            _vertical_align(node.get("style"), rules, node_tag,
                            node.get("class"), node.get("id")),
            _font_emphasis(node.get("style"), rules, node_tag,
                           node.get("class"), node.get("id")),
            _text_transform(node.get("style"), rules, node_tag,
                            node.get("class"), node.get("id")),
            caps,
            _stated_spacing("letter-spacing",
                            node.get("style"), rules,
                            node_tag, node.get("class"),
                            node.get("id")),
            _stated_spacing("word-spacing",
                            node.get("style"), rules,
                            node_tag, node.get("class"),
                            node.get("id")),
            _direction(node.get("style"), node.get("dir"),
                       rules, node_tag, node.get("class"),
                       node.get("id")),
            _font_size(node.get("style"), rules, node_tag,
                       node.get("class"), node.get("id")),
            _font_family(node.get("style"), rules, node_tag,
                         node.get("class"),
                         node.get("id")),
            _float(node.get("style"), rules, node_tag,
                   node.get("class"), node.get("id")),
            _font_stretch(node.get("style"), rules, node_tag,
                          node.get("class"),
                          node.get("id")),
            _hyphens(node.get("style"), rules, node_tag,
                     node.get("class"), node.get("id")),
            *_word_breaking(node.get("style"), rules,
                            node_tag, node.get("class"),
                            node.get("id")),
            decoration_style=_decoration_style(
                node.get("style"), rules, node_tag,
                node.get("class"), node.get("id")),
            decoration_thickness=_decoration_thickness(
                node.get("style"), rules, node_tag,
                node.get("class"), node.get("id")),
            decoration_color=_decoration_color(
                node.get("style"), rules, node_tag,
                node.get("class"), node.get("id")),
            decoration_skip_ink=_decoration_skip_ink(
                node.get("style"), rules, node_tag,
                node.get("class"), node.get("id")),
            underline_offset=_underline_offset(
                node.get("style"), rules, node_tag,
                node.get("class"), node.get("id")),
            underline_position=_underline_position(
                node.get("style"), rules, node_tag,
                node.get("class"), node.get("id")),
            emphasis_style=_emphasis_style(
                node.get("style"), rules, node_tag,
                node.get("class"), node.get("id")),
            emphasis_color=_emphasis_color(
                node.get("style"), rules, node_tag,
                node.get("class"), node.get("id")),
            emphasis_position=_emphasis_position(
                node.get("style"), rules, node_tag,
                node.get("class"), node.get("id")),
            text_color=_text_color(
                node.get("style"), rules, node_tag,
                node.get("class"), node.get("id")),
            numeric=numeric,
            ligatures=ligatures,
            variant_position=variant_position,
            east_asian=east_asian,
            alternates=alternates,
            kerning=_font_kerning(
                node.get("style"), rules, node_tag,
                node.get("class"), node.get("id")),
            text_justify=_text_justify(
                node.get("style"), rules, node_tag,
                node.get("class"), node.get("id")),
            line_break=_line_break(
                node.get("style"), rules, node_tag,
                node.get("class"), node.get("id")),
            hanging_punctuation=_hanging_punctuation(
                node.get("style"), rules, node_tag,
                node.get("class"), node.get("id")),
            font_synthesis=_font_synthesis(
                node.get("style"), rules, node_tag,
                node.get("class"), node.get("id")),
            text_wrap=_text_wrap(
                node.get("style"), rules, node_tag,
                node.get("class"), node.get("id")),
            font_optical_sizing=_font_optical_sizing(
                node.get("style"), rules, node_tag,
                node.get("class"), node.get("id")),
            font_variant_emoji=_font_variant_emoji(
                node.get("style"), rules, node_tag,
                node.get("class"), node.get("id")),
            text_rendering=_text_rendering(
                node.get("style"), rules, node_tag,
                node.get("class"), node.get("id")),
            ruby_position=_ruby_position(
                node.get("style"), rules, node_tag,
                node.get("class"), node.get("id")),
            ruby_align=_ruby_align(
                node.get("style"), rules, node_tag,
                node.get("class"), node.get("id")),
            tab_size=_tab_size(
                node.get("style"), rules, node_tag,
                node.get("class"), node.get("id")),
            caption_side=_caption_side(
                node.get("style"), rules, node_tag,
                node.get("class"), node.get("id")),
            empty_cells=_empty_cells(
                node.get("style"), rules, node_tag,
                node.get("class"), node.get("id")),
            border_collapse=_border_collapse(
                node.get("style"), rules, node_tag,
                node.get("class"), node.get("id")),
            table_layout=_table_layout(
                node.get("style"), rules, node_tag,
                node.get("class"), node.get("id")),
            border_spacing=_border_spacing(
                node.get("style"), rules, node_tag,
                node.get("class"), node.get("id")),
            list_style_position=_list_style_position(
                node.get("style"), rules, node_tag,
                node.get("class"), node.get("id")),
            text_overflow=_text_overflow(
                node.get("style"), rules, node_tag,
                node.get("class"), node.get("id")),
            font_size_adjust=_font_size_adjust(
                node.get("style"), rules, node_tag,
                node.get("class"), node.get("id")),
            text_spacing_trim=_text_spacing_trim(
                node.get("style"), rules, node_tag,
                node.get("class"), node.get("id")),
            text_autospace=_text_autospace(
                node.get("style"), rules, node_tag,
                node.get("class"), node.get("id")),
            unicode_bidi=_unicode_bidi(
                node.get("style"), rules, node_tag,
                node.get("class"), node.get("id")),
            image_rendering=_image_rendering(
                node.get("style"), rules, node_tag,
                node.get("class"), node.get("id")),
            object_fit=_object_fit(
                node.get("style"), rules, node_tag,
                node.get("class"), node.get("id")),
            object_position=_object_position(
                node.get("style"), rules, node_tag,
                node.get("class"), node.get("id")), aspect_ratio=_aspect_ratio(
                node.get("style"), rules, node_tag,
                node.get("class"), node.get("id")), image_orientation=_image_orientation(
                node.get("style"), rules, node_tag,
                node.get("class"), node.get("id")), box_sizing=_box_sizing(
                node.get("style"), rules, node_tag,
                node.get("class"), node.get("id")),
            text_size_adjust=_text_size_adjust(
                node.get("style"), rules, node_tag,
                node.get("class"), node.get("id")),
            writing_mode=_writing_mode(
                node.get("style"), rules, node_tag,
                node.get("class"), node.get("id")),
            text_orientation=_text_orientation(
                node.get("style"), rules, node_tag,
                node.get("class"), node.get("id")),
            text_combine=_text_combine(
                node.get("style"), rules, node_tag,
                node.get("class"), node.get("id")),
            language=_element_language(node))
        # A float inside a table is not read: a cell is one
        # place in the grid (see _FLOATS).
        emphasis = emphasis - _FLOAT_KINDS
        if node.text and visible:
            runs.append((node.text, href, emphasis))
        for child in node:
            tag = _local_name(child.tag)
            child_visible = _effective_visible(
                _element_visibility(child, rules), visible)
            if tag in _SKIP_TAGS:
                pass
            elif tag in ("img", "image"):
                image = (None if _element_hidden(child, rules)
                         or not child_visible
                         else _stamp_box_sizing(_stamp_image_orientation(_stamp_aspect_ratio(_stamp_object_position(
                             _stamp_object_fit(
                                 _stamp_image_rendering(
                                     _raw_image(child), emphasis,
                                     _image_rendering(
                                         child.get("style"),
                                         rules, tag,
                                         child.get("class"),
                                         child.get("id"))),
                                 emphasis,
                                 _object_fit(
                                     child.get("style"), rules,
                                     tag, child.get("class"),
                                     child.get("id"))),
                             emphasis,
                             _object_position(
                                 child.get("style"), rules,
                                 tag, child.get("class"),
                                 child.get("id"))), emphasis, _aspect_ratio(
                                 child.get("style"), rules,
                                 tag, child.get("class"),
                                 child.get("id"))), emphasis, _image_orientation(
                                 child.get("style"), rules, tag,
                                 child.get("class"), child.get("id"))), emphasis, _box_sizing(
                                 child.get("style"), rules, tag,
                                 child.get("class"), child.get("id"))))
                if image is not None:
                    images.append(image)
            elif tag == "svg":
                image = (None if _element_hidden(child, rules)
                         or not child_visible
                         else _stamp_box_sizing(_stamp_image_orientation(_stamp_aspect_ratio(_stamp_object_position(
                             _stamp_object_fit(
                                 _stamp_image_rendering(
                                     _raw_inline_svg(child),
                                     emphasis,
                                     _image_rendering(
                                         child.get("style"),
                                         rules, tag,
                                         child.get("class"),
                                         child.get("id"))),
                                 emphasis,
                                 _object_fit(
                                     child.get("style"), rules,
                                     tag, child.get("class"),
                                     child.get("id"))),
                             emphasis,
                             _object_position(
                                 child.get("style"), rules,
                                 tag, child.get("class"),
                                 child.get("id"))), emphasis, _aspect_ratio(
                                 child.get("style"), rules,
                                 tag, child.get("class"),
                                 child.get("id"))), emphasis, _image_orientation(
                                 child.get("style"), rules, tag,
                                 child.get("class"), child.get("id"))), emphasis, _box_sizing(
                                 child.get("style"), rules, tag,
                                 child.get("class"), child.get("id"))))
                if image is not None:
                    images.append(image)
                elif any(_local_name(d.tag) == "image"
                         for d in child.iter()):
                    # cover wrapper
                    walk(child, href, emphasis, visible)
            elif tag == "table" and _element_hidden(child, rules):
                pass
            elif tag == "table":
                runs.append((" ", href, emphasis))
                runs.extend(_nested_table_runs(
                    child, images, href, emphasis, rules, visible))
                runs.append((" ", href, emphasis))
            elif tag == "br" and not child_visible:
                pass
            elif tag == "br":
                # A break inside a cell is the author's line
                # there, as in a paragraph — not the space a
                # flattened block boundary becomes.
                runs.append((_LINE_BREAK, href, emphasis))
            elif tag in _CELL_BLOCK_TAGS:
                runs.append((" ", href, emphasis))
                walk(child, href, emphasis, visible)
                runs.append((" ", href, emphasis))
            else:
                walk(child, href, emphasis, visible)
            if child.tail and visible:
                runs.append((child.tail, href, emphasis))

    walk(element, href, emphasis, visible)
    return runs


def _row_cells_xml(tr, images: list,
                   emphasis: frozenset = frozenset(),
                   rules: list | None = None,
                   visible: bool = True,
                   orphans_widows: tuple = ("", ""),
                   align_last: str = "") -> list:
    """A ``tr`` element's ``(header, runs, colspan, rowspan,
    direction, break_inside, columns, orphans_widows,
    align_last)``
    cells, the keep-together and multi-column layout
    stated for the cell itself, the line-count pair
    it states or inherits from the row (``orphans_widows``,
    the row's effective pair), and the last-line alignment
    it states or inherits the same way (``align_last``, the
    row's effective alignment). Words sitting
    in the row outside any cell become a plain cell of their own
    where they sit, so nothing is lost and the columns after
    them stay put."""
    # The row's own stated direction is inherited by its
    # cells, as in a browser; a cell stating its own wins.
    # A stated text colour on the row is inherited the
    # same way, and a stated font variant (small caps,
    # numeric setting, ligature setting, position,
    # east-asian setting, and alternates setting
    # together), a stated kerning setting, a
    # stated text-justify setting, a stated
    # line-break setting, a stated
    # hanging-punctuation setting, a stated
    # font-synthesis setting, a stated
    # text-wrap setting, a stated
    # font-optical-sizing setting, a stated
    # font-variant-emoji setting, a stated
    # text-rendering setting, a stated
    # ruby-position setting, a stated
    # ruby-align setting, a stated tab-size
    # setting, a stated caption-side setting, a
    # stated empty-cells setting, a stated
    # border-collapse setting, a stated
    # table-layout setting, a stated
    # border-spacing setting, a stated
    # list-style-position setting, a stated
    # text-overflow setting, a stated
    # font-size-adjust setting, a stated
    # text-spacing-trim setting, a stated
    # text-autospace setting, a stated
    # unicode-bidi setting, a stated
    # image-rendering setting, a stated
    # object-fit setting, and a stated
    # object-position setting likewise.
    emphasis = _with_text_color(emphasis, _text_color(
        tr.get("style"), rules, "tr", tr.get("class"),
        tr.get("id")))
    emphasis = _with_font_variant(
        emphasis, *_font_variant(
            tr.get("style"), rules, "tr", tr.get("class"),
            tr.get("id")))
    emphasis = _with_font_kerning(emphasis, _font_kerning(
        tr.get("style"), rules, "tr", tr.get("class"),
        tr.get("id")))
    emphasis = _with_text_justify(emphasis, _text_justify(
        tr.get("style"), rules, "tr", tr.get("class"),
        tr.get("id")))
    emphasis = _with_line_break(emphasis, _line_break(
        tr.get("style"), rules, "tr", tr.get("class"),
        tr.get("id")))
    emphasis = _with_hanging_punctuation(
        emphasis, _hanging_punctuation(
            tr.get("style"), rules, "tr",
            tr.get("class"), tr.get("id")))
    emphasis = _with_font_synthesis(
        emphasis, _font_synthesis(
            tr.get("style"), rules, "tr",
            tr.get("class"), tr.get("id")))
    emphasis = _with_text_wrap(
        emphasis, *_text_wrap(
            tr.get("style"), rules, "tr",
            tr.get("class"), tr.get("id")))
    emphasis = _with_font_optical_sizing(
        emphasis, _font_optical_sizing(
            tr.get("style"), rules, "tr",
            tr.get("class"), tr.get("id")))
    emphasis = _with_font_variant_emoji(
        emphasis, _font_variant_emoji(
            tr.get("style"), rules, "tr",
            tr.get("class"), tr.get("id")))
    emphasis = _with_text_rendering(
        emphasis, _text_rendering(
            tr.get("style"), rules, "tr",
            tr.get("class"), tr.get("id")))
    emphasis = _with_ruby_position(
        emphasis, _ruby_position(
            tr.get("style"), rules, "tr",
            tr.get("class"), tr.get("id")))
    emphasis = _with_ruby_align(
        emphasis, _ruby_align(
            tr.get("style"), rules, "tr",
            tr.get("class"), tr.get("id")))
    emphasis = _with_tab_size(
        emphasis, _tab_size(
            tr.get("style"), rules, "tr",
            tr.get("class"), tr.get("id")))
    emphasis = _with_caption_side(
        emphasis, _caption_side(
            tr.get("style"), rules, "tr",
            tr.get("class"), tr.get("id")))
    emphasis = _with_empty_cells(
        emphasis, _empty_cells(
            tr.get("style"), rules, "tr",
            tr.get("class"), tr.get("id")))
    emphasis = _with_border_collapse(
        emphasis, _border_collapse(
            tr.get("style"), rules, "tr",
            tr.get("class"), tr.get("id")))
    emphasis = _with_table_layout(
        emphasis, _table_layout(
            tr.get("style"), rules, "tr",
            tr.get("class"), tr.get("id")))
    emphasis = _with_border_spacing(
        emphasis, _border_spacing(
            tr.get("style"), rules, "tr",
            tr.get("class"), tr.get("id")))
    emphasis = _with_list_style_position(
        emphasis, _list_style_position(
            tr.get("style"), rules, "tr",
            tr.get("class"), tr.get("id")))
    emphasis = _with_text_overflow(
        emphasis, _text_overflow(
            tr.get("style"), rules, "tr",
            tr.get("class"), tr.get("id")))
    emphasis = _with_font_size_adjust(
        emphasis, _font_size_adjust(
            tr.get("style"), rules, "tr",
            tr.get("class"), tr.get("id")))
    emphasis = _with_text_spacing_trim(
        emphasis, _text_spacing_trim(
            tr.get("style"), rules, "tr",
            tr.get("class"), tr.get("id")))
    emphasis = _with_text_autospace(
        emphasis, _text_autospace(
            tr.get("style"), rules, "tr",
            tr.get("class"), tr.get("id")))
    emphasis = _with_unicode_bidi(
        emphasis, _unicode_bidi(
            tr.get("style"), rules, "tr",
            tr.get("class"), tr.get("id")))
    emphasis = _with_image_rendering(
        emphasis, _image_rendering(
            tr.get("style"), rules, "tr",
            tr.get("class"), tr.get("id")))
    emphasis = _with_object_fit(
        emphasis, _object_fit(
            tr.get("style"), rules, "tr",
            tr.get("class"), tr.get("id")))
    emphasis = _with_box_sizing(_with_image_orientation(_with_aspect_ratio(_with_object_position(
        emphasis, _object_position(
            tr.get("style"), rules, "tr",
            tr.get("class"), tr.get("id"))), _aspect_ratio(
            tr.get("style"), rules, "tr",
            tr.get("class"), tr.get("id"))), _image_orientation(
            tr.get("style"), rules, "tr",
            tr.get("class"), tr.get("id"))), _box_sizing(
            tr.get("style"), rules, "tr",
            tr.get("class"), tr.get("id")))
    emphasis = _with_text_size_adjust(
        emphasis, _text_size_adjust(
            tr.get("style"), rules, "tr",
            tr.get("class"), tr.get("id")))
    emphasis = _with_text_combine(_with_text_orientation(
        _with_writing_mode(
            _with_language(
                _with_direction(emphasis, _direction(
                    tr.get("style"), tr.get("dir"), rules,
                    "tr", tr.get("class"), tr.get("id"))),
                _element_language(tr)), _writing_mode(
                    tr.get("style"), rules, "tr",
                    tr.get("class"), tr.get("id"))),
            _text_orientation(
                tr.get("style"), rules, "tr",
                tr.get("class"), tr.get("id"))),
        _text_combine(
            tr.get("style"), rules, "tr",
            tr.get("class"), tr.get("id"))) - _FLOAT_KINDS
    visible = _effective_visible(
        _element_visibility(tr, rules), visible)
    cells: list = []
    stray: list = []

    def flush_stray() -> None:
        if _clean_text("".join(raw for raw, _, _ in stray)):
            cells.append((False, list(stray), 1, 1,
                          _stated_direction(emphasis), "", "",
                          orphans_widows, align_last))
        stray.clear()

    if tr.text and visible:
        stray.append((tr.text, None, emphasis))
    for child in tr:
        tag = _local_name(child.tag)
        if _element_hidden(child, rules) or (
                tag in _COLLAPSE_TAGS
                and _element_visibility(child, rules) == "collapse"):
            pass  # a hidden/collapsed cell leaves the grid
        elif tag in ("td", "th"):
            flush_stray()
            cells.append((tag == "th",
                          _cell_runs(child, images,
                                     emphasis=emphasis, rules=rules,
                                     visible=visible),
                          _span(child.get("colspan"), MAX_COLSPAN),
                          _span(child.get("rowspan"), MAX_ROWSPAN),
                          _stated_direction(_with_direction(
                              emphasis, _direction(
                                  child.get("style"),
                                  child.get("dir"), rules, tag,
                                  child.get("class"),
                                  child.get("id")))),
                          _break_inside(
                              child.get("style"), rules, tag,
                              child.get("class"),
                              child.get("id")),
                          _cell_columns(
                              child.get("style"), rules, tag,
                              child.get("class"),
                              child.get("id")),
                          _orphans_widows(
                              child.get("style"), rules, tag,
                              child.get("class"),
                              child.get("id"),
                              inherited=orphans_widows),
                          _text_align_last(
                              child.get("style"), rules, tag,
                              child.get("class"),
                              child.get("id"),
                              inherited=align_last)))
        elif tag == "table":
            flush_stray()
            cells.append((False,
                          _nested_table_runs(child, images, None,
                                             emphasis, rules, visible),
                          1, 1, _stated_direction(emphasis), "",
                          "", orphans_widows, align_last))
        elif tag in _SKIP_TAGS:
            pass
        elif tag in ("img", "image"):
            image = (_stamp_box_sizing(_stamp_image_orientation(_stamp_aspect_ratio(_stamp_object_position(
                _stamp_object_fit(
                    _stamp_image_rendering(
                        _raw_image(child), emphasis,
                        _image_rendering(
                            child.get("style"), rules, tag,
                            child.get("class"),
                            child.get("id"))),
                    emphasis,
                    _object_fit(
                        child.get("style"), rules, tag,
                        child.get("class"), child.get("id"))),
                emphasis,
                _object_position(
                    child.get("style"), rules, tag,
                    child.get("class"), child.get("id"))), emphasis, _aspect_ratio(
                    child.get("style"), rules, tag,
                    child.get("class"), child.get("id"))), emphasis, _image_orientation(
                    child.get("style"), rules, tag,
                    child.get("class"), child.get("id"))), emphasis, _box_sizing(
                    child.get("style"), rules, tag,
                    child.get("class"), child.get("id")))
                if _effective_visible(
                    _element_visibility(child, rules), visible)
                else None)
            if image is not None:
                images.append(image)
        elif tag == "svg":
            image = (_stamp_box_sizing(_stamp_image_orientation(_stamp_aspect_ratio(_stamp_object_position(
                _stamp_object_fit(
                    _stamp_image_rendering(
                        _raw_inline_svg(child), emphasis,
                        _image_rendering(
                            child.get("style"), rules, tag,
                            child.get("class"),
                            child.get("id"))),
                    emphasis,
                    _object_fit(
                        child.get("style"), rules, tag,
                        child.get("class"), child.get("id"))),
                emphasis,
                _object_position(
                    child.get("style"), rules, tag,
                    child.get("class"), child.get("id"))), emphasis, _aspect_ratio(
                    child.get("style"), rules, tag,
                    child.get("class"), child.get("id"))), emphasis, _image_orientation(
                    child.get("style"), rules, tag,
                    child.get("class"), child.get("id"))), emphasis, _box_sizing(
                    child.get("style"), rules, tag,
                    child.get("class"), child.get("id")))
                if _effective_visible(
                    _element_visibility(child, rules), visible)
                else None)
            if image is not None:
                images.append(image)
        else:
            stray.extend(_cell_runs(child, images,
                                    emphasis=emphasis, rules=rules,
                                    visible=visible))
        if child.tail and visible:
            stray.append((child.tail, None, emphasis))
    flush_stray()
    return cells


def _table_parts_xml(table,
                     emphasis: frozenset = frozenset(),
                     rules: list | None = None,
                     visible: bool = True,
                     break_inside: str = "",
                     orphans_widows: tuple = ("", ""),
                     align_last: str = "") -> list:
    """A table's parts in order: ``("caption", runs, images,
    direction, break_inside, columns, orphans_widows,
    align_last)``
    and ``("row", raw_cells, images, break_inside,
    orphans_widows, align_last)``, the keep-together stated
    for the caption or row (its own, or the table's, a
    section's, or a container's carried to it), the
    line-count pair it states or inherits the same way, and
    the last-line alignment it states or inherits the same
    way; ``break_inside`` is a container's carried to the
    table itself, ``orphans_widows`` the pair the table
    inherits from its container or the chapter, and
    ``align_last`` the alignment it inherits the same way.
    Sections (thead/tbody/tfoot)
    are transparent, a caption stays a paragraph of its own, a
    cell with no row around it is a one-cell row, and stray words
    between rows read as a paragraph where they sit."""
    parts: list = []

    def stray_part(runs, images, direction="",
                   stray_break_inside="",
                   stray_orphans_widows=("", ""),
                   stray_align_last="") -> None:
        if _clean_text("".join(raw for raw, _, _ in runs)):
            parts.append(("caption", runs, images, direction,
                          stray_break_inside, "",
                          stray_orphans_widows,
                          stray_align_last))
        else:
            parts.extend(("caption", [], [image], direction,
                          stray_break_inside, "",
                          stray_orphans_widows,
                          stray_align_last)
                         for image in images)

    def walk(element, current, visible=True,
             carried="", carried_ow=("", ""),
             carried_al="") -> None:
        if _element_hidden(element, rules):
            return
        visible = _effective_visible(
            _element_visibility(element, rules), visible)
        # A stated direction (or writing mode, text
        # orientation, text combine, text colour,
        # font variant, kerning setting,
        # text-justify setting, line-break setting,
        # hanging-punctuation setting,
        # font-synthesis setting, text-wrap
        # setting, font-optical-sizing setting,
        # font-variant-emoji setting,
        # text-rendering setting, ruby-position
        # setting, ruby-align setting, tab-size
        # setting, caption-side setting,
        # empty-cells setting, border-collapse
        # setting, border-spacing setting,
        # list-style-position setting,
        # font-size-adjust setting,
        # text-spacing-trim setting,
        # text-autospace setting,
        # unicode-bidi setting,
        # image-rendering setting,
        # object-fit setting, or
        # object-position setting)
        # on the
        # table, a section, or a wrapper is inherited
        # by the rows and cells inside it, as in a
        # browser; a stated table-layout setting
        # rides the same rows and cells inside the
        # element stating it, though the property
        # does not inherit, as with ``float``, and
        # a stated text-overflow setting likewise,
        # and a stated object-fit setting likewise,
        # and a stated object-position setting
        # likewise.
        tag = _local_name(element.tag)
        current = _with_text_color(current, _text_color(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id")))
        current = _with_font_variant(
            current, *_font_variant(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")))
        current = _with_font_kerning(
            current, _font_kerning(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")))
        current = _with_text_justify(
            current, _text_justify(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")))
        current = _with_line_break(
            current, _line_break(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")))
        current = _with_hanging_punctuation(
            current, _hanging_punctuation(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")))
        current = _with_font_synthesis(
            current, _font_synthesis(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")))
        current = _with_text_wrap(
            current, *_text_wrap(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")))
        current = _with_font_optical_sizing(
            current, _font_optical_sizing(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")))
        current = _with_font_variant_emoji(
            current, _font_variant_emoji(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")))
        current = _with_text_rendering(
            current, _text_rendering(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")))
        current = _with_ruby_position(
            current, _ruby_position(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")))
        current = _with_ruby_align(
            current, _ruby_align(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")))
        current = _with_tab_size(
            current, _tab_size(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")))
        current = _with_caption_side(
            current, _caption_side(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")))
        current = _with_empty_cells(
            current, _empty_cells(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")))
        current = _with_border_collapse(
            current, _border_collapse(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")))
        current = _with_table_layout(
            current, _table_layout(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")))
        current = _with_border_spacing(
            current, _border_spacing(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")))
        current = _with_list_style_position(
            current, _list_style_position(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")))
        current = _with_text_overflow(
            current, _text_overflow(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")))
        current = _with_font_size_adjust(
            current, _font_size_adjust(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")))
        current = _with_text_spacing_trim(
            current, _text_spacing_trim(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")))
        current = _with_text_autospace(
            current, _text_autospace(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")))
        current = _with_unicode_bidi(
            current, _unicode_bidi(
                element.get("style"), rules, tag,
                element.get("class"),
                element.get("id")))
        current = _with_image_rendering(
            current, _image_rendering(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")))
        current = _with_object_fit(
            current, _object_fit(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")))
        current = _with_box_sizing(_with_image_orientation(_with_aspect_ratio(_with_object_position(
            current, _object_position(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id"))), _aspect_ratio(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id"))), _image_orientation(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id"))), _box_sizing(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")))
        current = _with_text_size_adjust(
            current, _text_size_adjust(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")))
        current = _with_text_combine(_with_text_orientation(
            _with_writing_mode(
                _with_language(
                    _with_direction(current, _direction(
                        element.get("style"),
                        element.get("dir"), rules, tag,
                        element.get("class"),
                        element.get("id"))),
                    _element_language(element)),
                _writing_mode(
                    element.get("style"), rules, tag,
                    element.get("class"),
                    element.get("id"))),
                _text_orientation(
                    element.get("style"), rules, tag,
                    element.get("class"),
                    element.get("id"))),
            _text_combine(
                element.get("style"), rules, tag,
                element.get("class"),
                element.get("id"))) - _FLOAT_KINDS
        # A keep-together stated on the table, a section,
        # or a wrapper is carried to the rows and caption
        # inside it, as a container's is to its blocks.
        if tag in _BREAK_INSIDE_TAGS:
            carried = _union_break_inside(carried, _break_inside(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")))
        # Orphans/widows inherit: a count stated on the
        # table, a section, or a wrapper holds for the
        # caption, rows, and cells inside it until a
        # nearer element states its own.
        if tag in _ORPHANS_WIDOWS_TAGS:
            carried_ow = _orphans_widows(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id"),
                inherited=carried_ow)
        # Last-line alignment inherits the same way: a
        # value stated on the table, a section, or a
        # wrapper holds for the caption, rows, and cells
        # inside it until a nearer element states its own.
        if tag in _ALIGN_LAST_TAGS:
            carried_al = _text_align_last(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id"),
                inherited=carried_al)
        if element.text and element.text.strip() and visible:
            stray_part([(element.text, None, current)], [],
                       _stated_direction(current), carried,
                       carried_ow, carried_al)
        for child in element:
            tag = _local_name(child.tag)
            if _element_hidden(child, rules) or (
                    tag in _COLLAPSE_TAGS
                    and _element_visibility(child, rules)
                    == "collapse"):
                pass  # hidden/collapsed row/caption/cell
            elif tag in _SKIP_TAGS or tag in ("col", "colgroup"):
                pass
            elif tag == "caption":
                images: list = []
                parts.append(("caption",
                              _cell_runs(child, images,
                                         emphasis=current, rules=rules,
                                         visible=visible),
                              images,
                              _stated_direction(_with_direction(
                                  current, _direction(
                                      child.get("style"),
                                      child.get("dir"), rules, tag,
                                      child.get("class"),
                                      child.get("id")))),
                              _union_break_inside(
                                  carried, _break_inside(
                                      child.get("style"), rules,
                                      tag, child.get("class"),
                                      child.get("id"))),
                              _columns(
                                  child.get("style"), rules,
                                  tag, child.get("class"),
                                  child.get("id")),
                              _orphans_widows(
                                  child.get("style"), rules,
                                  tag, child.get("class"),
                                  child.get("id"),
                                  inherited=carried_ow),
                              _text_align_last(
                                  child.get("style"), rules,
                                  tag, child.get("class"),
                                  child.get("id"),
                                  inherited=carried_al)))
            elif tag in ("thead", "tbody", "tfoot", "table"):
                walk(child, current, visible, carried,
                     carried_ow, carried_al)
            elif tag == "tr":
                images = []
                row_ow = _orphans_widows(
                    child.get("style"), rules, tag,
                    child.get("class"), child.get("id"),
                    inherited=carried_ow)
                row_al = _text_align_last(
                    child.get("style"), rules, tag,
                    child.get("class"), child.get("id"),
                    inherited=carried_al)
                parts.append(("row",
                              _row_cells_xml(
                                  child, images, current,
                                  rules, visible, row_ow,
                                  row_al),
                              images,
                              _union_break_inside(
                                  carried, _break_inside(
                                      child.get("style"), rules,
                                      tag, child.get("class"),
                                      child.get("id"))),
                              row_ow, row_al))
            elif tag in ("td", "th"):
                images = []
                parts.append(("row", [(tag == "th",
                                        _cell_runs(
                                            child, images,
                                            emphasis=current, rules=rules,
                                            visible=visible),
                                        _span(child.get("colspan"),
                                              MAX_COLSPAN),
                                        _span(child.get("rowspan"),
                                              MAX_ROWSPAN),
                                        _stated_direction(
                                            _with_direction(
                                                current, _direction(
                                                    child.get("style"),
                                                    child.get("dir"),
                                                    rules, tag,
                                                    child.get("class"),
                                                    child.get("id")))),
                                        _break_inside(
                                            child.get("style"),
                                            rules, tag,
                                            child.get("class"),
                                            child.get("id")),
                                        _cell_columns(
                                            child.get("style"),
                                            rules, tag,
                                            child.get("class"),
                                            child.get("id")),
                                        _orphans_widows(
                                            child.get("style"),
                                            rules, tag,
                                            child.get("class"),
                                            child.get("id"),
                                            inherited=carried_ow),
                                        _text_align_last(
                                            child.get("style"),
                                            rules, tag,
                                            child.get("class"),
                                            child.get("id"),
                                            inherited=carried_al))],
                              images, carried, carried_ow,
                              carried_al))
            elif any(_local_name(d.tag) in ("tr", "caption", "table",
                                             "td", "th")
                     for d in child.iter() if d is not child):
                # a wrapper: look inside it
                walk(child, current, visible, carried,
                     carried_ow, carried_al)
            else:
                images = []
                stray_part(
                    _cell_runs(child, images,
                               emphasis=current, rules=rules,
                               visible=visible), images,
                    _stated_direction(_with_direction(
                        current, _direction(
                            child.get("style"), child.get("dir"),
                            rules, tag, child.get("class"),
                            child.get("id")))),
                    _union_break_inside(carried, _break_inside(
                        child.get("style"), rules, tag,
                        child.get("class"), child.get("id"))
                        if tag in _BREAK_INSIDE_TAGS else ""),
                    _orphans_widows(
                        child.get("style"), rules, tag,
                        child.get("class"), child.get("id"),
                        inherited=carried_ow)
                    if tag in _ORPHANS_WIDOWS_TAGS
                    else carried_ow,
                    _text_align_last(
                        child.get("style"), rules, tag,
                        child.get("class"), child.get("id"),
                        inherited=carried_al)
                    if tag in _ALIGN_LAST_TAGS
                    else carried_al)
            if child.tail and child.tail.strip() and visible:
                stray_part([(child.tail, None, current)], [],
                           _stated_direction(current), carried,
                           carried_ow, carried_al)

    walk(table, emphasis, visible, break_inside,
         orphans_widows, align_last)
    return parts


def _nested_table_runs(table, images: list, href,
                       emphasis: frozenset = frozenset(),
                       rules: list | None = None,
                       visible: bool = True) -> list:
    """A table inside a cell, flattened to runs for that cell:
    caption and rows separated with ``"; "``, cells with
    ``" | "``, empty rows skipped, images handed to the outer
    row. The outer row keeps its own columns; the inner grid
    reads as text, which is the honest limit here."""
    runs: list = []
    for kind, payload, part_images, *_rest in _table_parts_xml(
            table, emphasis, rules, visible):
        images.extend(part_images)
        if kind == "caption":
            part_runs = list(payload)
        else:
            if not any(_clean_text(
                    "".join(raw for raw, _, _ in cell_runs))
                       for _, cell_runs, _, _, _, _, _, _, _
                       in payload):
                continue  # an all-empty inner row says nothing
            part_runs = []
            for position, (_, cell_runs, _, _, _, _, _, _ow,
                           _al) in enumerate(payload):
                if position:
                    part_runs.append((" | ", href, emphasis))
                part_runs.extend(cell_runs)
        if not _clean_text("".join(raw for raw, _, _ in part_runs)):
            continue
        if runs:
            runs.append(("; ", href, emphasis))
        # A direction, size, language, writing mode,
        # text orientation, or text combine the
        # inner table stated wins over the outer cell's;
        # the union would carry both.
        runs.extend(
            (raw, run_href if run_href is not None else href,
             (run_emphasis - _FLOAT_KINDS)
             | (emphasis - _FLOAT_KINDS
                             - (_DIRECTIONS
                                if run_emphasis & _DIRECTIONS
                                else frozenset())
                             - (_WRITING_KINDS
                                if run_emphasis & _WRITING_KINDS
                                else frozenset())
                             - (_ORIENTATION_KINDS
                                if run_emphasis
                                & _ORIENTATION_KINDS
                                else frozenset())
                             - (_COMBINE_KINDS
                                if run_emphasis
                                & _COMBINE_KINDS
                                else frozenset())
                             - ({"large", "small"}
                                if run_emphasis
                                & {"large", "small"}
                                else frozenset())
                             - (frozenset(
                                 entry for entry in emphasis
                                 if isinstance(entry, str)
                                 and entry.startswith("lang:"))
                                if _stated_language(run_emphasis)
                                else frozenset())))
            for raw, run_href, run_emphasis in part_runs)
    return runs


def _table_blocks_xml(table,
                      emphasis: frozenset = frozenset(),
                      rules: list | None = None,
                      visible: bool = True,
                      break_inside: str = "",
                      orphans_widows: tuple = ("", ""),
                      align_last: str = "") -> list:
    blocks: list = []
    for kind, payload, images, *rest in _table_parts_xml(
            table, emphasis, rules, visible, break_inside,
            orphans_widows, align_last):
        if kind == "caption":
            paragraph = _paragraph_from_runs(
                payload, direction=rest[0] if rest else "",
                break_inside=rest[1] if len(rest) > 1 else "",
                orphans_widows=(rest[3]
                                if len(rest) > 3 else ("", "")),
                align_last=rest[4] if len(rest) > 4 else "")
            if paragraph is not None:
                # The caption's own stated columns ride
                # its paragraph; a container around the
                # table stamps it only if it stated none.
                _stamp_columns(
                    [paragraph],
                    rest[2] if len(rest) > 2 else "")
                blocks.append(paragraph)
            blocks.extend(images)
        else:
            blocks.extend(_row_blocks(
                payload, images,
                break_inside=rest[0] if rest else "",
                orphans_widows=(rest[1]
                                if len(rest) > 1 else ("", "")),
                align_last=rest[2] if len(rest) > 2 else ""))
    return blocks


def _blocks_from_xml(root: ElementTree.Element,
                     rules: list | None = None) -> list:
    def collect(element: ElementTree.Element, context: str = "p",
                align: str = "",
                emphasis: frozenset = frozenset(),
                list_ctx: list | None = None,
                pending: list | None = None,
                indent: str = "",
                white_space: str = "",
                line_height: str = "",
                inset: str = "",
                shaded: bool = False,
                bordered: bool = False,
                visible: bool = True,
                details_depth: int = 0,
                figure_depth: int = 0,
                clear_holder: list | None = None,
                page_break_holder: list | None = None,
                break_inside: str = "",
                orphans_widows: tuple = ("", ""),
                align_last: str = "") -> list:
        # A stated ``break-after`` is pending only once the
        # element's own blocks are made, however many it
        # held, so it is noted here around the collecting
        # below; a hidden, collapsed, or skipped element
        # states no break, as it shows nothing.
        tag = _local_name(element.tag)
        after = (
            page_break_holder is not None
            and tag in _PAGE_BREAK_TAGS
            and tag not in _SKIP_TAGS
            and not _element_hidden(element, rules)
            and not (tag in _COLLAPSE_TAGS
                     and _element_visibility(element, rules)
                     == "collapse")
            and _page_break(element.get("style"), rules, tag,
                            element.get("class"),
                            element.get("id"),
                            "after") == "page")
        blocks = collect_inner(
            element, context, align, emphasis, list_ctx,
            pending, indent, white_space, line_height, inset,
            shaded, bordered, visible, details_depth,
            figure_depth, clear_holder, page_break_holder,
            break_inside, orphans_widows, align_last)
        # A stated multi-column layout applies to this
        # container (see _COLUMN_KINDS): its kind is
        # stamped on the blocks it holds that no inner
        # container has stamped. A figure's or section's
        # own kind is stamped on the blocks inside the
        # group, whose content flows in its columns; a
        # container around the group stamps the group
        # itself the same way when it returns there. A
        # figure/section stating ``column-span: all``
        # carries ``span`` on the group itself instead,
        # so the enclosing container's kind stays off
        # it and it reads across those columns, its own
        # kind (when it states one) still stamping the
        # blocks inside.
        if tag in _COLUMN_TAGS and not _element_hidden(
                element, rules):
            kind = _columns(element.get("style"), rules, tag,
                            element.get("class"),
                            element.get("id"))
            if kind:
                if (tag == "figure" and len(blocks) == 1
                        and isinstance(blocks[0], EpubFigure)):
                    if kind != "span":
                        _stamp_columns(
                            blocks[0].ordered_blocks, kind)
                    if _column_span(
                            element.get("style"), rules, tag,
                            element.get("class"),
                            element.get("id")):
                        _stamp_columns(blocks, "span")
                elif (tag == "details" and len(blocks) == 1
                        and isinstance(blocks[0], EpubDetails)):
                    if kind != "span":
                        _stamp_columns(
                            [*blocks[0].summary_blocks,
                             *blocks[0].blocks], kind)
                    if _column_span(
                            element.get("style"), rules, tag,
                            element.get("class"),
                            element.get("id")):
                        _stamp_columns(blocks, "span")
                else:
                    _stamp_columns(blocks, kind)
        if after:
            page_break_holder[0] = True
        return blocks

    def collect_inner(element: ElementTree.Element, context: str = "p",
                align: str = "",
                emphasis: frozenset = frozenset(),
                list_ctx: list | None = None,
                pending: list | None = None,
                indent: str = "",
                white_space: str = "",
                line_height: str = "",
                inset: str = "",
                shaded: bool = False,
                bordered: bool = False,
                visible: bool = True,
                details_depth: int = 0,
                figure_depth: int = 0,
                clear_holder: list | None = None,
                page_break_holder: list | None = None,
                break_inside: str = "",
                orphans_widows: tuple = ("", ""),
                align_last: str = "") -> list:
        if _element_hidden(element, rules):
            # Hidden from the flow whole: a hidden list item
            # consumes no number, as in a browser.
            return []
        tag = _local_name(element.tag)
        if (tag in _COLLAPSE_TAGS
                and _element_visibility(element, rules)
                == "collapse"):
            return []  # a collapsed row/cell leaves the grid
        # Visibility inherits, yet a descendant may state
        # ``visible`` again, so an invisible element is still
        # walked; only its own words and pictures are withheld.
        visible = _effective_visible(
            _element_visibility(element, rules), visible)
        (caps, numeric, ligatures, variant_position,
         east_asian, alternates) = _font_variant(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id"))
        emphasis = _emphasis_for(
            tag, emphasis,
            _vertical_align(element.get("style"), rules, tag,
                            element.get("class"),
                            element.get("id")),
            _font_emphasis(element.get("style"), rules, tag,
                           element.get("class"),
                           element.get("id")),
            _text_transform(element.get("style"), rules, tag,
                            element.get("class"),
                            element.get("id")),
            caps,
            _stated_spacing("letter-spacing",
                            element.get("style"), rules, tag,
                            element.get("class"),
                            element.get("id")),
            _stated_spacing("word-spacing",
                            element.get("style"), rules, tag,
                            element.get("class"),
                            element.get("id")),
            _direction(element.get("style"), element.get("dir"),
                       rules, tag, element.get("class"),
                       element.get("id")),
            _font_size(element.get("style"), rules, tag,
                       element.get("class"), element.get("id")),
            _font_family(element.get("style"), rules, tag,
                         element.get("class"),
                         element.get("id")),
            _float(element.get("style"), rules, tag,
                   element.get("class"), element.get("id")),
            # font-stretch is not wired on this container
            # path; hyphens is, as books state it on the
            # body/div around the prose, and re-applying it
            # on the block element itself changes nothing.
            # Word breaking is wired the same way, as
            # books state it on the container around a
            # long URL or CJK passage.
            # writing-mode is wired the same way: a
            # vertical chapter states it on the body/div
            # around the prose, and text-orientation and
            # text-combine-upright with it.
            hyphens=_hyphens(element.get("style"), rules, tag,
                             element.get("class"),
                             element.get("id")),
            overflow_wrap=_word_breaking(
                element.get("style"), rules, tag,
                element.get("class"),
                element.get("id"))[0],
            word_break=_word_breaking(
                element.get("style"), rules, tag,
                element.get("class"),
                element.get("id"))[1],
            decoration_style=_decoration_style(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")),
            decoration_thickness=_decoration_thickness(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")),
            decoration_color=_decoration_color(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")),
            decoration_skip_ink=_decoration_skip_ink(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")),
            underline_offset=_underline_offset(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")),
            underline_position=_underline_position(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")),
            emphasis_style=_emphasis_style(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")),
            emphasis_color=_emphasis_color(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")),
            emphasis_position=_emphasis_position(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")),
            text_color=_text_color(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")),
            numeric=numeric,
            ligatures=ligatures,
            variant_position=variant_position,
            east_asian=east_asian,
            alternates=alternates,
            kerning=_font_kerning(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")),
            text_justify=_text_justify(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")),
            line_break=_line_break(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")),
            hanging_punctuation=_hanging_punctuation(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")),
            font_synthesis=_font_synthesis(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")),
            text_wrap=_text_wrap(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")),
            font_optical_sizing=_font_optical_sizing(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")),
            font_variant_emoji=_font_variant_emoji(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")),
            text_rendering=_text_rendering(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")),
            ruby_position=_ruby_position(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")),
            ruby_align=_ruby_align(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")),
            tab_size=_tab_size(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")),
            caption_side=_caption_side(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")),
            empty_cells=_empty_cells(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")),
            border_collapse=_border_collapse(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")),
            table_layout=_table_layout(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")),
            border_spacing=_border_spacing(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")),
            list_style_position=_list_style_position(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")),
            text_overflow=_text_overflow(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")),
            font_size_adjust=_font_size_adjust(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")),
            text_spacing_trim=_text_spacing_trim(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")),
            text_autospace=_text_autospace(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")),
            unicode_bidi=_unicode_bidi(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")),
            image_rendering=_image_rendering(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")),
            object_fit=_object_fit(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")),
            object_position=_object_position(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")), aspect_ratio=_aspect_ratio(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")), image_orientation=_image_orientation(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")), box_sizing=_box_sizing(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")),
            text_size_adjust=_text_size_adjust(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")),
            writing_mode=_writing_mode(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")),
            text_orientation=_text_orientation(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")),
            text_combine=_text_combine(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id")),
            language=_element_language(element))
        # Alignment inherits: a centred container centres the
        # blocks inside it unless a block states its own.
        align = _alignment(element.get("style"),
                           element.get("align"), rules, tag,
                           element.get("class"),
                           element.get("id")) or align
        # First-line indent inherits the same way, except a
        # stated zero ("none") switches an inherited indent
        # off instead of leaving it in place.
        stated_indent = _text_indent(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id"))
        if stated_indent:
            indent = ("" if stated_indent == "none"
                      else stated_indent)
        # Preserved line breaks inherit the same way, except
        # a stated ``normal``/``nowrap`` switches preservation
        # off instead of leaving it in place; the switch-off
        # rides along as "normal" so it also flattens a
        # ``pre`` block, which otherwise preserves its breaks
        # unstated.
        stated_white_space = _white_space(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id"))
        if stated_white_space:
            white_space = (
                stated_white_space
                if stated_white_space in _PRESERVED_WHITE_SPACES
                else "normal")
        # Leading inherits the same way, except a stated
        # ``normal`` (or ordinary leading) switches a
        # tight/loose leading off instead of leaving it.
        stated_line_height = _line_height(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id"))
        if stated_line_height:
            line_height = ("" if stated_line_height == "normal"
                           else stated_line_height)
        # An inset does not inherit, but a container's margin
        # shifts everything inside it, so the block carries
        # the union of its containers' and its own insets; a
        # stated zero inside an inset container does not pull
        # it back to the margin, as in a browser.
        inset = _union_inset(inset, _inset(
            element.get("style"), rules, tag,
            element.get("class"), element.get("id"),
            _stated_direction(emphasis)))
        # Shading does not inherit either, but a container's
        # background shows behind everything inside it, so
        # the block carries its containers' shading as well
        # as its own; a stated transparent inside a shaded
        # container does not unshade it, as in a browser.
        if tag not in ("html", "body"):
            shaded = shaded or _shaded(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id"))
            # A border does not inherit either, but a
            # container's box encloses everything inside it,
            # so blocks carry their containers' border as
            # well as their own; a stated ``border: none``
            # inside a bordered container does not remove
            # the container's rule, as in a browser. Shown
            # around each block, since the reader has no
            # container box to draw it on (documented).
            bordered = bordered or _bordered(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id"))
        # A keep-together does not inherit, but a
        # container's ask covers everything inside it,
        # so blocks carry the union of their containers'
        # and their own values, as with shading/border
        # (see _BREAK_INSIDE_VALUES). The chapter's
        # html/body state none here.
        if tag in _BREAK_INSIDE_TAGS:
            break_inside = _union_break_inside(
                break_inside, _break_inside(
                    element.get("style"), rules, tag,
                    element.get("class"), element.get("id")))
        # Orphans/widows inherit: a count stated on this
        # element replaces the inherited one for it and
        # everything inside it, each property on its
        # own; the chapter's html/body state theirs the
        # same way (see _ORPHANS_WIDOWS_VALUES). A value
        # on an inline element is not read.
        if tag in _ORPHANS_WIDOWS_TAGS:
            orphans_widows = _orphans_widows(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id"),
                inherited=orphans_widows)
        # Last-line alignment inherits the same way: a
        # value stated on this element replaces the
        # inherited one for it and everything inside it,
        # a stated ``auto`` resetting it; the chapter's
        # html/body state theirs the same way (see
        # _ALIGN_LAST_VALUES). A value on an inline
        # element is not read.
        if tag in _ALIGN_LAST_TAGS:
            align_last = _text_align_last(
                element.get("style"), rules, tag,
                element.get("class"), element.get("id"),
                inherited=align_last)
        if tag in _SKIP_TAGS:
            return []
        # Clear does not inherit and the reader has no
        # container box, so a stated clear joins the pending
        # clear the next text block made anywhere inside (or,
        # for an empty spacer, after) this element carries,
        # consumed there (see _CLEARS). A clear on an inline
        # element is not read, as in a browser.
        if clear_holder is not None and tag in _CLEAR_TAGS:
            clear_holder[0] = _union_clear(
                clear_holder[0],
                _clear(element.get("style"), rules, tag,
                       element.get("class"),
                       element.get("id")))
        # A stated ``break-before`` joins the pending page
        # break the same way, carried to the first text
        # block inside (or, for an empty spacer, after) this
        # element and consumed there (see _PAGE_BREAKS). A
        # break on an inline element is not read.
        if (page_break_holder is not None
                and tag in _PAGE_BREAK_TAGS
                and _page_break(element.get("style"), rules, tag,
                                element.get("class"),
                                element.get("id")) == "page"):
            page_break_holder[0] = True
        if tag in ("ul", "ol"):
            # A new list counts from its own start; nested items
            # never consume the outer list's numbers. A reversed
            # list with no start counts down from its item count,
            # as a browser reads it.
            if tag == "ol":
                step = -1 if element.get("reversed") is not None else 1
                start = _list_int(element.get("start"))
                if start is None:
                    start = (sum(1 for child in element
                                 if _local_name(child.tag) == "li"
                                 and not _element_hidden(child, rules))
                             if step < 0 else 1)
                list_ctx = ["ol", start, step, True, _list_style(
                    element.get("style"), element.get("type"), rules,
                    tag, element.get("class"), element.get("id"))]
            else:
                list_ctx = ["ul", None, 0, True, _list_style(
                    element.get("style"), element.get("type"), rules,
                    tag, element.get("class"), element.get("id"))]
        elif tag == "li" and list_ctx is not None:
            value = None
            if list_ctx[0] == "ol":
                value = _list_int(element.get("value"))
                if value is None:
                    value = list_ctx[1]
                list_ctx[1] = value + list_ctx[2]
            pending = [list_ctx[0], value, False, list_ctx[3],
                       _list_style(
                           element.get("style"), element.get("type"),
                           rules, tag, element.get("class"),
                           element.get("id"),
                           inherited=list_ctx[4])]
            list_ctx[3] = False
        if tag == "table":
            return _table_blocks_xml(element, emphasis, rules,
                                     visible, break_inside,
                                     orphans_widows,
                                     align_last)
        if tag == "tr":
            images: list = []
            return _row_blocks(
                _row_cells_xml(element, images, emphasis, rules,
                               visible, orphans_widows,
                               align_last),
                images, break_inside, orphans_widows,
                align_last)
        if tag in ("td", "th"):
            # A cell with no row around it reads as a paragraph.
            images = []
            paragraph = _paragraph_from_runs(
                _cell_runs(element, images, emphasis=emphasis,
                           rules=rules, visible=visible),
                _resolve_kind("p", context), align,
                direction=_stated_direction(emphasis),
                inset=inset, shaded=shaded, bordered=bordered,
                clear=clear_holder[0] if clear_holder else "",
                page_break_before=bool(
                    page_break_holder and page_break_holder[0]),
                break_inside=break_inside,
                orphans_widows=orphans_widows,
                align_last=align_last)
            if paragraph is not None and clear_holder:
                clear_holder[0] = ""
            if paragraph is not None and page_break_holder:
                page_break_holder[0] = False
            return ([paragraph] if paragraph is not None else []) + images
        if tag == "hr":
            return [_scene_break()] if visible else []
        if (tag == "details"
                and details_depth < MAX_DETAILS_DEPTH) or (
                tag == "figure"
                and figure_depth < MAX_FIGURE_DEPTH):
            # A labelled group. A collapsible section: the
            # first <summary> child is the always-visible
            # label wherever it sits (content stated before
            # it is still content, shown after the label as
            # a browser shows it). A figure: the first
            # <figcaption> child is its caption, kept where
            # the book places it among the content — before
            # it, after it, or between blocks, as a browser
            # shows it — and a figure stating no caption is
            # not grouped at all, its blocks reading in the
            # flow as before. A second label, and a label
            # nested in a container, is ordinary content.
            # Everything else collects as at chapter level,
            # loose words as paragraphs of their own — the
            # group lends no list-item or term kind to its
            # content, a quotation's kind it keeps. Past the
            # depth cap the group flattens through the
            # container path below instead.
            label_tag = ("summary" if tag == "details"
                         else "figcaption")
            child_details_depth = details_depth + (
                1 if tag == "details" else 0)
            child_figure_depth = figure_depth + (
                1 if tag == "figure" else 0)
            content_context = (
                context if context == "blockquote" else "p")
            label_blocks: list = []
            label_seen = False
            label_at = 0
            blocks = []
            buffer = []
            if visible:
                _append_text(buffer, element.text or "",
                             emphasis=emphasis)
            for child in element:
                child_tag = _local_name(child.tag)
                if child_tag in _SKIP_TAGS:
                    pass
                elif child_tag == label_tag and not label_seen:
                    label_seen = True
                    _flush_flow(
                        buffer, blocks, content_context, align,
                        None, _stated_direction(emphasis),
                        _stated_writing_mode(emphasis),
                        indent, white_space, line_height, inset,
                        shaded, bordered, clear_holder=clear_holder,
                        page_break_holder=page_break_holder,
                        text_orientation=_stated_text_orientation(emphasis),
                        text_combine=_stated_text_combine(emphasis),
                        break_inside=break_inside,
                        orphans_widows=orphans_widows,
                        align_last=align_last)
                    label_at = len(blocks)
                    label_blocks = collect(
                        child, "p", align, emphasis, None, None,
                        indent, white_space, line_height, inset,
                        shaded, bordered, visible,
                        child_details_depth, child_figure_depth,
                            clear_holder=clear_holder,
                            page_break_holder=page_break_holder,
                            break_inside=break_inside,
                            orphans_widows=orphans_widows,
                            align_last=align_last)
                elif child_tag == "hr":
                    _flush_flow(
                        buffer, blocks, content_context, align,
                        None, _stated_direction(emphasis),
                        _stated_writing_mode(emphasis),
                        indent, white_space, line_height, inset,
                        shaded, bordered, clear_holder=clear_holder,
                        page_break_holder=page_break_holder,
                        text_orientation=_stated_text_orientation(emphasis),
                        text_combine=_stated_text_combine(emphasis),
                        break_inside=break_inside,
                        orphans_widows=orphans_widows,
                        align_last=align_last)
                    if _effective_visible(
                            _element_visibility(child, rules),
                            visible) and not _element_hidden(
                            child, rules):
                        blocks.append(_scene_break())
                        # The rule is shown bare; a clear it
                        # states is carried past it to the
                        # next text block (see _CLEARS).
                        if clear_holder is not None:
                            clear_holder[0] = _union_clear(
                                clear_holder[0],
                                _clear(child.get("style"),
                                       rules, child_tag,
                                       child.get("class"),
                                       child.get("id")))
                        # A page break the rule states is
                        # carried past it the same way.
                        if page_break_holder is not None and (
                                _page_break(
                                    child.get("style"), rules,
                                    child_tag, child.get("class"),
                                    child.get("id")) == "page"
                                or _page_break(
                                    child.get("style"), rules,
                                    child_tag, child.get("class"),
                                    child.get("id"),
                                    "after") == "page"):
                            page_break_holder[0] = True
                elif (child_tag in _BLOCK_TAGS
                      or child_tag in ("table", "td", "th",
                                       "details", "summary",
                                       "figure", "figcaption")
                      or _has_block_descendant(child)):
                    _flush_flow(
                        buffer, blocks, content_context, align,
                        None, _stated_direction(emphasis),
                        _stated_writing_mode(emphasis),
                        indent, white_space, line_height, inset,
                        shaded, bordered, clear_holder=clear_holder,
                        page_break_holder=page_break_holder,
                        text_orientation=_stated_text_orientation(emphasis),
                        text_combine=_stated_text_combine(emphasis),
                        break_inside=break_inside,
                        orphans_widows=orphans_widows,
                        align_last=align_last)
                    blocks.extend(collect(
                        child, content_context, align, emphasis,
                        list_ctx, None, indent, white_space,
                        line_height, inset, shaded, bordered,
                        visible, child_details_depth,
                        child_figure_depth, clear_holder=clear_holder,
                            page_break_holder=page_break_holder,
                            break_inside=break_inside,
                            orphans_widows=orphans_widows,
                            align_last=align_last))
                elif child_tag in ("img", "image"):
                    image = (None if _element_hidden(child, rules)
                             or not _effective_visible(
                                 _element_visibility(child, rules),
                                 visible)
                             else _stamp_box_sizing(_stamp_image_orientation(_stamp_aspect_ratio(_stamp_object_position(
                                 _stamp_object_fit(
                                     _stamp_image_rendering(
                                         _raw_image(child),
                                         emphasis,
                                         _image_rendering(
                                             child.get("style"),
                                             rules, child_tag,
                                             child.get("class"),
                                             child.get("id"))),
                                     emphasis,
                                     _object_fit(
                                         child.get("style"),
                                         rules, child_tag,
                                         child.get("class"),
                                         child.get("id"))),
                                 emphasis,
                                 _object_position(
                                     child.get("style"),
                                     rules, child_tag,
                                     child.get("class"),
                                     child.get("id"))), emphasis, _aspect_ratio(
                                     child.get("style"),
                                     rules, child_tag,
                                     child.get("class"),
                                     child.get("id"))), emphasis, _image_orientation(
                                     child.get("style"), rules, child_tag,
                                     child.get("class"), child.get("id"))), emphasis, _box_sizing(
                                     child.get("style"), rules, child_tag,
                                     child.get("class"), child.get("id"))))
                    if image is not None:
                        buffer.append(image)
                elif child_tag == "svg" and (
                        _element_hidden(child, rules)
                        or not _effective_visible(
                            _element_visibility(child, rules),
                            visible)):
                    pass
                elif child_tag == "svg":
                    image = _stamp_box_sizing(_stamp_image_orientation(_stamp_aspect_ratio(_stamp_object_position(
                        _stamp_object_fit(
                            _stamp_image_rendering(
                                _raw_inline_svg(child),
                                emphasis,
                                _image_rendering(
                                    child.get("style"), rules,
                                    child_tag,
                                    child.get("class"),
                                    child.get("id"))),
                            emphasis,
                            _object_fit(
                                child.get("style"), rules,
                                child_tag, child.get("class"),
                                child.get("id"))),
                        emphasis,
                        _object_position(
                            child.get("style"), rules,
                            child_tag, child.get("class"),
                            child.get("id"))), emphasis, _aspect_ratio(
                            child.get("style"), rules,
                            child_tag, child.get("class"),
                            child.get("id"))), emphasis, _image_orientation(
                            child.get("style"), rules, child_tag,
                            child.get("class"), child.get("id"))), emphasis, _box_sizing(
                            child.get("style"), rules, child_tag,
                            child.get("class"), child.get("id")))
                    if image is not None:
                        buffer.append(image)
                    elif any(_local_name(d.tag) == "image"
                             for d in child.iter()):
                        _inline_flow(child, buffer,
                                     emphasis=emphasis,
                                     rules=rules,
                                     visible=visible)
                else:
                    # A container with only inline words (or
                    # none: the empty ``.clear`` spacer) never
                    # reaches collect, so its stated clear is
                    # noted here: words before it flush first,
                    # its own words (or the next block) carry
                    # the clear.
                    stated = (_clear(child.get("style"), rules,
                                     child_tag, child.get("class"),
                                     child.get("id"))
                              if clear_holder is not None
                              and child_tag in _CLEAR_TAGS
                              and not _element_hidden(
                                  child, rules) else "")
                    # A keep-together this container states
                    # is noted the same way: its own words
                    # flush as their own block carrying it,
                    # so the words around it do not.
                    child_break_inside = (
                        _break_inside(child.get("style"), rules,
                                      child_tag,
                                      child.get("class"),
                                      child.get("id"))
                        if child_tag in _BREAK_INSIDE_TAGS
                        and not _element_hidden(child, rules)
                        else "")
                    # Line counts this container states are
                    # noted the same way: its own words
                    # flush as their own block carrying
                    # them, so the words around it keep
                    # the counts they inherit.
                    child_orphans_widows = (
                        _orphans_widows(
                            child.get("style"), rules,
                            child_tag, child.get("class"),
                            child.get("id"),
                            inherited=orphans_widows)
                        if child_tag in _ORPHANS_WIDOWS_TAGS
                        and not _element_hidden(child, rules)
                        else orphans_widows)
                    # Last-line alignment this container
                    # states is noted the same way: its
                    # own words flush as their own block
                    # carrying it, so the words around it
                    # keep the alignment they inherit.
                    child_align_last = (
                        _text_align_last(
                            child.get("style"), rules,
                            child_tag, child.get("class"),
                            child.get("id"),
                            inherited=align_last)
                        if child_tag in _ALIGN_LAST_TAGS
                        and not _element_hidden(child, rules)
                        else align_last)
                    # A multi-column layout this container
                    # states is noted the same way: its own
                    # words flush as their own block stamped
                    # with its kind, so the words around it
                    # do not.
                    child_columns = (
                        _columns(child.get("style"), rules,
                                 child_tag, child.get("class"),
                                 child.get("id"))
                        if child_tag in _COLUMN_TAGS
                        and not _element_hidden(child, rules)
                        else "")
                    # A page break this container states is
                    # noted the same way: ``break-before``
                    # pending for its own words (or the next
                    # block, for an empty spacer),
                    # ``break-after`` pending once its words
                    # are flushed, for the block after it.
                    break_before = (
                        page_break_holder is not None
                        and child_tag in _PAGE_BREAK_TAGS
                        and not _element_hidden(child, rules)
                        and _page_break(
                            child.get("style"), rules, child_tag,
                            child.get("class"),
                            child.get("id")) == "page")
                    break_after = (
                        page_break_holder is not None
                        and child_tag in _PAGE_BREAK_TAGS
                        and not _element_hidden(child, rules)
                        and _page_break(
                            child.get("style"), rules, child_tag,
                            child.get("class"), child.get("id"),
                            "after") == "page")
                    if (stated in _CLEAR_VALUES or break_before
                            or child_break_inside or child_columns
                            or child_orphans_widows
                            != orphans_widows
                            or child_align_last != align_last):
                        _flush_flow(
                            buffer, blocks, content_context,
                            align, None,
                            _stated_direction(emphasis),
                            _stated_writing_mode(emphasis), indent,
                            white_space, line_height, inset,
                            shaded, bordered,
                            clear_holder=clear_holder,
                            page_break_holder=page_break_holder,
                            text_orientation=_stated_text_orientation(emphasis),
                            text_combine=_stated_text_combine(emphasis),
                            break_inside=break_inside,
                            orphans_widows=orphans_widows,
                            align_last=align_last)
                        if stated in _CLEAR_VALUES:
                            clear_holder[0] = _union_clear(
                                clear_holder[0], stated)
                        if break_before:
                            page_break_holder[0] = True
                    columns_at = len(blocks)
                    _inline_flow(child, buffer, emphasis=emphasis,
                                 rules=rules, visible=visible)
                    if (break_after or child_break_inside
                            or child_columns
                            or child_orphans_widows
                            != orphans_widows
                            or child_align_last != align_last):
                        _flush_flow(
                            buffer, blocks, content_context,
                            align, None,
                            _stated_direction(emphasis),
                            _stated_writing_mode(emphasis), indent,
                            white_space, line_height, inset,
                            shaded, bordered,
                            clear_holder=clear_holder,
                            page_break_holder=page_break_holder,
                            text_orientation=_stated_text_orientation(emphasis),
                            text_combine=_stated_text_combine(emphasis),
                            break_inside=_union_break_inside(
                                break_inside, child_break_inside),
                            orphans_widows=child_orphans_widows,
                            align_last=child_align_last)
                        _stamp_columns(blocks[columns_at:],
                                       child_columns)
                        if break_after:
                            page_break_holder[0] = True
                if visible:
                    _append_text(buffer, child.tail or "",
                                 emphasis=emphasis)
            _flush_flow(buffer, blocks, content_context, align,
                        None, _stated_direction(emphasis),
                        _stated_writing_mode(emphasis), indent,
                        white_space, line_height, inset, shaded,
                        bordered, clear_holder=clear_holder,
                        page_break_holder=page_break_holder,
                        text_orientation=_stated_text_orientation(emphasis),
                        text_combine=_stated_text_combine(emphasis),
                        break_inside=break_inside,
                        orphans_widows=orphans_widows,
                        align_last=align_last)
            if tag == "figure":
                if not label_seen:
                    # No caption stated: not a group, the
                    # blocks read in the flow as before.
                    return blocks
                # No attribute or style of the figure or its
                # caption is kept beyond the stated
                # keep-together and line counts; the
                # caption's place among
                # the content is the other thing carried.
                made = _make_figure(label_blocks, blocks,
                                    label_at, break_inside,
                                    orphans_widows=orphans_widows,
                                    align_last=align_last)
                return [made] if made is not None else []
            # The stated ``open`` attribute, by presence
            # alone as in a browser, is the one attribute
            # kept, beside the stated keep-together and
            # line counts; every
            # other attribute and style of the section and
            # its summary states nothing here.
            made = _make_details(
                label_blocks, blocks,
                element.get("open") is not None, break_inside,
                orphans_widows=orphans_widows,
                align_last=align_last)
            return [made] if made is not None else []
        if tag in _BLOCK_TAGS and not _has_block_descendant(element):
            buffer: _FlowBuffer = []
            _inline_flow(element, buffer, emphasis=emphasis,
                         rules=rules, visible=visible)
            blocks: list = []
            _flush_flow(buffer, blocks, _resolve_kind(tag, context),
                        align, pending,
                        _stated_direction(emphasis),
                        _stated_writing_mode(emphasis), indent,
                        white_space, line_height, inset, shaded, bordered,
                            clear_holder=clear_holder,
                            page_break_holder=page_break_holder,
                            text_orientation=_stated_text_orientation(emphasis),
                            text_combine=_stated_text_combine(emphasis),
                            break_inside=break_inside,
                            orphans_widows=orphans_widows,
                            align_last=align_last)
            return blocks
        # A container that is itself a list item or quotation lends
        # its kind to the paragraphs and loose words inside it.
        # A stray summary or figcaption (or a section or figure
        # past the depth cap, flattening) lends none: its words
        # are ordinary paragraphs where they sit.
        context = ("p" if tag in ("summary", "details",
                                  "figure", "figcaption")
                   else _resolve_kind(tag, context))
        blocks = []
        buffer = []
        if visible:
            _append_text(buffer, element.text or "",
                         emphasis=emphasis)
        for child in element:
            child_tag = _local_name(child.tag)
            if child_tag in _SKIP_TAGS:
                pass
            elif child_tag == "hr":
                _flush_flow(buffer, blocks, context, align,
                            pending if context == "li" else None,
                            _stated_direction(emphasis),
                            _stated_writing_mode(emphasis), indent,
                            white_space, line_height, inset,
                            shaded, bordered, clear_holder=clear_holder,
                            page_break_holder=page_break_holder,
                            text_orientation=_stated_text_orientation(emphasis),
                            text_combine=_stated_text_combine(emphasis),
                            break_inside=break_inside,
                            orphans_widows=orphans_widows,
                            align_last=align_last)
                if _effective_visible(
                        _element_visibility(child, rules),
                        visible) and not _element_hidden(
                        child, rules):
                    blocks.append(_scene_break())
                    # The rule is shown bare; a clear it
                    # states is carried past it to the next
                    # text block (see _CLEARS).
                    if clear_holder is not None:
                        clear_holder[0] = _union_clear(
                            clear_holder[0],
                            _clear(child.get("style"), rules,
                                   child_tag,
                                   child.get("class"),
                                   child.get("id")))
                    # A page break the rule states is
                    # carried past it the same way.
                    if page_break_holder is not None and (
                            _page_break(
                                child.get("style"), rules,
                                child_tag, child.get("class"),
                                child.get("id")) == "page"
                            or _page_break(
                                child.get("style"), rules,
                                child_tag, child.get("class"),
                                child.get("id"),
                                "after") == "page"):
                        page_break_holder[0] = True
            elif (child_tag in _BLOCK_TAGS
                  or child_tag in ("table", "td", "th",
                                   "details", "summary",
                                   "figure", "figcaption")
                  or _has_block_descendant(child)):
                _flush_flow(buffer, blocks, context, align,
                            pending if context == "li" else None,
                            _stated_direction(emphasis),
                            _stated_writing_mode(emphasis), indent,
                            white_space, line_height, inset, shaded, bordered,
                                clear_holder=clear_holder,
                                page_break_holder=page_break_holder,
                                text_orientation=_stated_text_orientation(emphasis),
                                text_combine=_stated_text_combine(emphasis),
                                break_inside=break_inside,
                                orphans_widows=orphans_widows,
                                align_last=align_last)
                blocks.extend(collect(
                    child, context, align, emphasis,
                    list_ctx, pending, indent,
                    white_space, line_height,
                    inset, shaded, bordered, visible,
                    details_depth + (1 if tag == "details"
                                     else 0),
                    figure_depth + (1 if tag == "figure"
                                    else 0), clear_holder=clear_holder,
                            page_break_holder=page_break_holder,
                            break_inside=break_inside,
                            orphans_widows=orphans_widows,
                            align_last=align_last))
            elif child_tag in ("img", "image"):
                image = (None if _element_hidden(child, rules)
                         or not _effective_visible(
                             _element_visibility(child, rules),
                             visible)
                         else _stamp_box_sizing(_stamp_image_orientation(_stamp_aspect_ratio(_stamp_object_position(
                             _stamp_object_fit(
                                 _stamp_image_rendering(
                                     _raw_image(child), emphasis,
                                     _image_rendering(
                                         child.get("style"),
                                         rules, child_tag,
                                         child.get("class"),
                                         child.get("id"))),
                                 emphasis,
                                 _object_fit(
                                     child.get("style"), rules,
                                     child_tag,
                                     child.get("class"),
                                     child.get("id"))),
                             emphasis,
                             _object_position(
                                 child.get("style"), rules,
                                 child_tag,
                                 child.get("class"),
                                 child.get("id"))), emphasis, _aspect_ratio(
                                 child.get("style"), rules,
                                 child_tag,
                                 child.get("class"),
                                 child.get("id"))), emphasis, _image_orientation(
                                 child.get("style"), rules, child_tag,
                                 child.get("class"), child.get("id"))), emphasis, _box_sizing(
                                 child.get("style"), rules, child_tag,
                                 child.get("class"), child.get("id"))))
                if image is not None:
                    buffer.append(image)
            elif child_tag == "svg" and (
                    _element_hidden(child, rules)
                    or not _effective_visible(
                        _element_visibility(child, rules), visible)):
                pass
            elif child_tag == "svg":
                image = _stamp_box_sizing(_stamp_image_orientation(_stamp_aspect_ratio(_stamp_object_position(
                    _stamp_object_fit(
                        _stamp_image_rendering(
                            _raw_inline_svg(child), emphasis,
                            _image_rendering(
                                child.get("style"), rules,
                                child_tag, child.get("class"),
                                child.get("id"))),
                        emphasis,
                        _object_fit(
                            child.get("style"), rules,
                            child_tag, child.get("class"),
                            child.get("id"))),
                    emphasis,
                    _object_position(
                        child.get("style"), rules,
                        child_tag, child.get("class"),
                        child.get("id"))), emphasis, _aspect_ratio(
                        child.get("style"), rules,
                        child_tag, child.get("class"),
                        child.get("id"))), emphasis, _image_orientation(
                        child.get("style"), rules, child_tag,
                        child.get("class"), child.get("id"))), emphasis, _box_sizing(
                        child.get("style"), rules, child_tag,
                        child.get("class"), child.get("id")))
                if image is not None:
                    buffer.append(image)
                elif any(_local_name(d.tag) == "image"
                         for d in child.iter()):
                    _inline_flow(child, buffer, emphasis=emphasis,
                                 rules=rules, visible=visible)
            else:
                # A container with only inline words (or
                # none: the empty ``.clear`` spacer) never
                # reaches collect, so its stated clear is
                # noted here: words before it flush first,
                # its own words (or the next block) carry
                # the clear.
                stated = (_clear(child.get("style"), rules,
                                 child_tag, child.get("class"),
                                 child.get("id"))
                          if clear_holder is not None
                          and child_tag in _CLEAR_TAGS
                          and not _element_hidden(
                              child, rules) else "")
                # A keep-together this container states is
                # noted the same way (see the group loop
                # above).
                child_break_inside = (
                    _break_inside(child.get("style"), rules,
                                  child_tag, child.get("class"),
                                  child.get("id"))
                    if child_tag in _BREAK_INSIDE_TAGS
                    and not _element_hidden(child, rules)
                    else "")
                # Line counts noted the same way (see the
                # group loop above).
                child_orphans_widows = (
                    _orphans_widows(
                        child.get("style"), rules,
                        child_tag, child.get("class"),
                        child.get("id"),
                        inherited=orphans_widows)
                    if child_tag in _ORPHANS_WIDOWS_TAGS
                    and not _element_hidden(child, rules)
                    else orphans_widows)
                # Last-line alignment this container
                # states is noted the same way: its
                # own words flush as their own block
                # carrying it, so the words around it
                # keep the alignment they inherit.
                child_align_last = (
                    _text_align_last(
                        child.get("style"), rules,
                        child_tag, child.get("class"),
                        child.get("id"),
                        inherited=align_last)
                    if child_tag in _ALIGN_LAST_TAGS
                    and not _element_hidden(child, rules)
                    else align_last)
                # A multi-column layout this container
                # states is noted the same way: its own
                # words flush as their own block stamped
                # with its kind, so the words around it
                # do not.
                child_columns = (
                    _columns(child.get("style"), rules,
                             child_tag, child.get("class"),
                             child.get("id"))
                    if child_tag in _COLUMN_TAGS
                    and not _element_hidden(child, rules)
                    else "")
                # A page break this container states is
                # noted the same way (see the group loop
                # above).
                break_before = (
                    page_break_holder is not None
                    and child_tag in _PAGE_BREAK_TAGS
                    and not _element_hidden(child, rules)
                    and _page_break(
                        child.get("style"), rules, child_tag,
                        child.get("class"),
                        child.get("id")) == "page")
                break_after = (
                    page_break_holder is not None
                    and child_tag in _PAGE_BREAK_TAGS
                    and not _element_hidden(child, rules)
                    and _page_break(
                        child.get("style"), rules, child_tag,
                        child.get("class"), child.get("id"),
                        "after") == "page")
                if (stated in _CLEAR_VALUES or break_before
                        or child_break_inside or child_columns
                        or child_orphans_widows
                        != orphans_widows
                        or child_align_last != align_last):
                    _flush_flow(
                        buffer, blocks, context, align,
                        pending if context == "li" else None,
                        _stated_direction(emphasis),
                        _stated_writing_mode(emphasis), indent,
                        white_space, line_height, inset,
                        shaded, bordered,
                        clear_holder=clear_holder,
                        page_break_holder=page_break_holder,
                        text_orientation=_stated_text_orientation(emphasis),
                        text_combine=_stated_text_combine(emphasis),
                        break_inside=break_inside,
                        orphans_widows=orphans_widows,
                        align_last=align_last)
                    if stated in _CLEAR_VALUES:
                        clear_holder[0] = _union_clear(
                            clear_holder[0], stated)
                    if break_before:
                        page_break_holder[0] = True
                columns_at = len(blocks)
                _inline_flow(child, buffer, emphasis=emphasis,
                             rules=rules, visible=visible)
                if (break_after or child_break_inside
                        or child_columns
                        or child_orphans_widows
                        != orphans_widows
                        or child_align_last != align_last):
                    _flush_flow(
                        buffer, blocks, context, align,
                        pending if context == "li" else None,
                        _stated_direction(emphasis),
                        _stated_writing_mode(emphasis), indent,
                        white_space, line_height, inset,
                        shaded, bordered,
                        clear_holder=clear_holder,
                        page_break_holder=page_break_holder,
                        text_orientation=_stated_text_orientation(emphasis),
                        text_combine=_stated_text_combine(emphasis),
                        break_inside=_union_break_inside(
                            break_inside, child_break_inside),
                        orphans_widows=child_orphans_widows,
                        align_last=child_align_last)
                    _stamp_columns(blocks[columns_at:],
                                   child_columns)
                    if break_after:
                        page_break_holder[0] = True
            if visible:
                _append_text(buffer, child.tail or "",
                             emphasis=emphasis)
        _flush_flow(buffer, blocks, context, align,
                    pending if context == "li" else None,
                    _stated_direction(emphasis),
                    _stated_writing_mode(emphasis), indent,
                    white_space, line_height, inset, shaded, bordered,
                        clear_holder=clear_holder,
                        page_break_holder=page_break_holder,
                        text_orientation=_stated_text_orientation(emphasis),
                        text_combine=_stated_text_combine(emphasis),
                        break_inside=break_inside,
                        orphans_widows=orphans_widows,
                        align_last=align_last)
        return blocks

    if _element_hidden(root, rules):
        return []
    body = next(
        (el for el in root.iter() if _local_name(el.tag) == "body"), root
    )
    # A direction stated on the html element (the usual
    # ``<html dir="rtl">`` of a right-to-left book) is inherited
    # by the body and everything in it, unless the body or a
    # nearer element states its own.
    seed = frozenset()
    seed_indent = ""
    seed_white_space = ""
    seed_line_height = ""
    seed_inset = ""
    seed_orphans_widows: tuple = ("", "")
    seed_align_last = ""
    seed_visible = True
    if body is not root:
        seed_visible = _effective_visible(
            _element_visibility(root, rules), True)
        seed = _with_direction(seed, _direction(
            root.get("style"), root.get("dir"), rules,
            _local_name(root.tag), root.get("class"),
            root.get("id")))
        # A language stated on the html element is inherited
        # the same way, until the body or a nearer element
        # states its own.
        seed = _with_language(seed, _element_language(root))
        # A writing mode stated on the html element (the
        # usual ``<html style="writing-mode: vertical-rl">``
        # of a vertical book, or its class rule) is
        # inherited the same way.
        seed = _with_writing_mode(seed, _writing_mode(
            root.get("style"), rules,
            _local_name(root.tag), root.get("class"),
            root.get("id")))
        # A text orientation stated on the html element
        # is inherited the same way.
        seed = _with_text_orientation(
            seed, _text_orientation(
                root.get("style"), rules,
                _local_name(root.tag), root.get("class"),
                root.get("id")))
        # A text combine stated on the html element is
        # carried the same way.
        seed = _with_text_combine(
            seed, _text_combine(
                root.get("style"), rules,
                _local_name(root.tag), root.get("class"),
                root.get("id")))
        stated = _text_indent(
            root.get("style"), rules, _local_name(root.tag),
            root.get("class"), root.get("id"))
        seed_indent = "" if stated == "none" else stated
        stated = _white_space(
            root.get("style"), rules, _local_name(root.tag),
            root.get("class"), root.get("id"))
        seed_white_space = (
            stated if stated in _PRESERVED_WHITE_SPACES
            else "normal" if stated else "")
        stated = _line_height(
            root.get("style"), rules, _local_name(root.tag),
            root.get("class"), root.get("id"))
        seed_line_height = "" if stated == "normal" else stated
        seed_inset = _inset(
            root.get("style"), rules, _local_name(root.tag),
            root.get("class"), root.get("id"),
            _stated_direction(seed))
        # Line counts stated on the html element are
        # inherited the same way, until the body or a
        # nearer element states its own.
        seed_orphans_widows = _orphans_widows(
            root.get("style"), rules, _local_name(root.tag),
            root.get("class"), root.get("id"))
        # A last-line alignment stated on the html
        # element is inherited the same way, until the
        # body or a nearer element states its own.
        seed_align_last = _text_align_last(
            root.get("style"), rules, _local_name(root.tag),
            root.get("class"), root.get("id"))
    return collect(body, emphasis=seed, indent=seed_indent,
                   white_space=seed_white_space,
                   line_height=seed_line_height,
                   inset=seed_inset,
                   visible=seed_visible, clear_holder=[""],
                   page_break_holder=[False],
                   orphans_widows=seed_orphans_widows,
                   align_last=seed_align_last)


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
                kept = blocks[:position] + blocks[position + 1:]
                # A clear the dropped heading stated still
                # starts the next text block below the float
                # it was clearing.
                clear = getattr(block, "clear", "")
                page_break = getattr(
                    block, "page_break_before", False) is True
                if clear or page_break:
                    for following in kept[position:]:
                        if isinstance(following, EpubParagraph):
                            if clear:
                                following.clear = _union_clear(
                                    clear, following.clear)
                            if page_break:
                                following.page_break_before = True
                            break
                return kept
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

    def __init__(self, stylesheet_loader=None) -> None:
        super().__init__(convert_charrefs=True)
        # Loads a linked stylesheet's text from inside the archive
        # (or None); rules accumulate as link/style elements are
        # met — in practice the head, before any block — so a
        # sloppy-HTML chapter aligns like an XHTML one. A style
        # element met mid-body aligns only what follows it.
        self._stylesheet_loader = stylesheet_loader
        self._css_rules: list = []
        self._sheet_count = 0
        self._style_capture: list | None = None
        self.paragraphs: list[str] = []
        self.images: list[EpubImage] = []
        self.blocks: list = []
        self.title = ""
        self._buffer: list = []  # raw (text, href, emphasis) runs
        self._link_stack: list = []
        # Open emphasis/position entries, (tag, kind): kind is
        # em/strong/sub/sup/code/small/s from a tag,
        # vsup/vsub/baseline from a stated CSS vertical-align, or
        # em-on/em-off/strong-on/strong-off/s-on/s-off from stated
        # font-style/font-weight/text-decoration, or
        # tt-upper/tt-lower/tt-capitalize/tt-none from a stated
        # text-transform, or fv-small-caps/fv-all-small-caps/
        # fv-normal from a stated font-variant small caps, or
        # fvn-<setting> from a stated numeric setting, or
        # fvl-<setting> from a stated ligature setting, or
        # fvea-<setting> from a stated east-asian setting, or
        # fva-<setting> from a stated alternates setting.
        self._emphasis_stack: list = []
        self._skip_depth = 0
        # Tags of the hidden subtree being skipped (display:
        # none / hidden attribute), outermost first; while it
        # is non-empty nothing inside is read, as in the XML
        # path. Void elements never enter it.
        self._hidden_stack: list = []
        # Open elements with the ``visibility`` each states
        # ("" inherits), outermost first; the effective state
        # folds down the stack, so a descendant stating
        # ``visible`` shows inside a hidden ancestor, as in
        # the XML path. Void elements never enter it.
        self._visibility_stack: list = []
        self._svg_visible = True
        self._in_title = False
        self._svg_stack: list = []  # elements of the drawing being read
        self._svg_root = None
        self._svg_discard = False  # drawing inside skipped markup
        self._svg_refused = False  # past the element cap: show nothing
        self._svg_count = 0
        # (tag, align, pending, direction, indent, white_space,
        # line_height, inset, shaded, bordered, language,
        # writing_mode, text_orientation, text_combine,
        # break_inside, columns, orphans_widows, align_last),
        # outermost first
        self._block_stack: list = []
        # [kind, next value, step, new, style, direction, inset,
        # shaded, bordered, language, writing_mode,
        # text_orientation, text_combine, break_inside,
        # columns, block depth when opened, orphans_widows,
        # align_last] per list
        self._list_stack: list = []
        # The html/body elements' attributes, for a direction
        # stated there (``<html dir="rtl">``): read lazily, so
        # a stylesheet met in the head is in force by the time
        # the first block asks.
        self._html_attrs: dict | None = None
        self._body_attrs: dict | None = None
        self._caption_direction = ""
        self._caption_language = ""
        self._caption_writing_mode = ""
        self._caption_text_orientation = ""
        self._caption_text_combine = ""
        self._caption_break_inside = ""
        self._caption_columns = ""
        self._caption_orphans_widows: tuple = ("", "")
        self._caption_align_last = ""
        # Open tables, outermost first. Each context holds the row
        # and cell being read (``cell`` is [header, runs, colspan,
        # rowspan]), images
        # queued to follow the row, and — for a table nested in a
        # cell — ``flatten`` with the outer context its rows
        # flatten into, as in the XML path.
        self._tables: list = []
        self._caption_depth = 0
        # Open <details> sections, outermost first. Each frame
        # collects its summary blocks and content blocks apart
        # from the chapter flow until the section closes (its
        # end tag, an ancestor's end, or the chapter's end),
        # when it joins the flow as one EpubDetails. A frame
        # past the depth cap is flattened: its blocks route
        # straight to the enclosing flow as ordinary blocks.
        self._details_stack: list = []
        # Sections/summaries flattened inside a cell, caption,
        # or stray in a table, awaiting their end tags, so an
        # end tag there does not close an enclosing section.
        self._flattened_details = 0
        # Open <figure> groups, outermost first, collecting
        # their caption and content apart like sections; a
        # figure stating no <figcaption> emits its blocks
        # into the enclosing flow when it closes, ungrouped.
        self._figure_stack: list = []
        self._flattened_figures = 0
        # Opening order of section/figure frames, so blocks
        # route to the innermost open group of either kind.
        self._group_seq = 0
        # The clear stated by a container, an empty spacer, a
        # table, or a scene break, pending for the first text
        # block after it and consumed there, as in the XML
        # path (see _CLEARS).
        self._pending_clear = ""
        # The page break stated by a container, an empty
        # spacer, a table, a scene break, or a preceding
        # block's ``break-after``, pending the same way (see
        # _PAGE_BREAKS). Open elements that stated a
        # ``break-after`` wait on a stack for their end tag
        # (or an implied close, which defers the break past
        # the flush that ends their words).
        self._pending_page_break = False
        self._page_break_after_stack: list = []
        self._deferred_page_break_after = False

    def _is_visible_now(self, stated: str = "") -> bool:
        """Whether words here show: the html/body stated
        visibility (read lazily, so a stylesheet met in the
        head is in force), folded through every open
        element's stated value, then ``stated`` for an
        element about to open."""
        visible = True
        for attrs, tag in ((self._html_attrs, "html"),
                           (self._body_attrs, "body")):
            if attrs is not None:
                visible = _effective_visible(_visibility(
                    attrs.get("style"), self._css_rules, tag,
                    attrs.get("class"), attrs.get("id")), visible)
        for tag, value in self._visibility_stack:
            if tag not in ("html", "body"):
                visible = _effective_visible(value, visible)
        return _effective_visible(stated, visible)

    def _effective_kind(self) -> str:
        kind = "p"
        for (tag, _align, _pending, _dir, _ind, _ws, _lh, _ins,
                _shd, _brd, _lang, _wm, _to, _tc, _bi, _col, _ow, _al) in (
                self._block_stack):
            # A section (or its summary) and a figure (or its
            # caption) lend no list-item or term kind to the
            # words inside them, as in the XML path; a
            # quotation around or inside one keeps its own.
            if tag in ("summary", "figcaption"):
                kind = "p"
            elif tag in ("details", "figure"):
                kind = kind if kind == "blockquote" else "p"
            else:
                kind = _resolve_kind(tag, kind)
        return kind

    def _effective_align(self) -> str:
        # The innermost stated alignment wins, as in a browser.
        for (_tag, align, _pending, _dir, _ind, _ws, _lh, _ins,
                _shd, _brd, _lang, _wm, _to, _tc, _bi, _col, _ow, _al) in reversed(
                self._block_stack):
            if align:
                return align
        return ""

    def _document_direction(self) -> str:
        # A direction stated on the body wins over one stated
        # on the html element; either is inherited by every
        # block that states none nearer.
        for tag, attrs in (("body", self._body_attrs),
                           ("html", self._html_attrs)):
            if attrs is not None:
                stated = _direction(
                    attrs.get("style"), attrs.get("dir"),
                    self._css_rules, tag, attrs.get("class"),
                    attrs.get("id"))
                if stated:
                    return stated
        return ""

    def _effective_direction(self) -> str:
        # The innermost stated direction wins, as in a browser:
        # block/container first, then the enclosing list, then
        # the document's own.
        for (_tag, _align, _pending, direction, _ind, _ws, _lh, _ins,
                _shd, _brd, _lang, _wm, _to, _tc, _bi, _col, _ow, _al) in (
                reversed(self._block_stack)):
            if direction:
                return direction
        if self._list_stack and len(self._list_stack[-1]) > 5:
            if self._list_stack[-1][5]:
                return self._list_stack[-1][5]
        return self._document_direction()

    def _document_language(self) -> str:
        # A language stated on the body wins over one stated
        # on the html element; either is inherited by every
        # block that states none nearer.
        for attrs in (self._body_attrs, self._html_attrs):
            if attrs is not None:
                stated = _attrs_language(attrs)
                if stated:
                    return stated
        return ""

    def _effective_language(self) -> str:
        # The innermost stated language wins, as in a
        # browser: block/container first, then the enclosing
        # list, then the document's own. A block start clears
        # the emphasis stack, so the block's language is read
        # from here at flush time, as its direction is.
        for entry in reversed(self._block_stack):
            if len(entry) > 10 and entry[10]:
                return entry[10]
        if self._list_stack and len(self._list_stack[-1]) > 9:
            if self._list_stack[-1][9]:
                return self._list_stack[-1][9]
        return self._document_language()

    def _entry_language(self, values: dict) -> str:
        # A block entry's language: its own stated one, or
        # the enclosing list's — a list sits between its
        # items and any container around it, so an item
        # stating none inherits the list's language, not
        # the container's outside the list.
        stated = _attrs_language(values)
        if stated:
            return stated
        if self._list_stack and len(self._list_stack[-1]) > 9:
            return self._list_stack[-1][9]
        return ""

    def _document_writing_mode(self) -> str:
        # A writing mode stated on the body wins over one
        # stated on the html element; either is inherited
        # by every block that states none nearer.
        for tag, attrs in (("body", self._body_attrs),
                           ("html", self._html_attrs)):
            if attrs is not None:
                stated = _writing_mode(
                    attrs.get("style"), self._css_rules, tag,
                    attrs.get("class"), attrs.get("id"))
                if stated:
                    return stated
        return ""

    def _effective_writing_mode(self) -> str:
        # The innermost stated writing mode wins, as in a
        # browser: block/container first, then the
        # enclosing list, then the document's own. A block
        # start clears the emphasis stack, so the block's
        # mode is read from here at flush time, as its
        # direction and language are.
        for entry in reversed(self._block_stack):
            if len(entry) > 11 and entry[11]:
                return entry[11]
        if self._list_stack and len(self._list_stack[-1]) > 10:
            if self._list_stack[-1][10]:
                return self._list_stack[-1][10]
        return self._document_writing_mode()

    def _entry_writing_mode(self, tag, values: dict) -> str:
        # A block entry's writing mode: its own stated
        # one, or the enclosing list's — a list sits
        # between its items and any container around it,
        # so an item stating none inherits the list's
        # mode, not the container's outside the list.
        stated = _writing_mode(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if stated:
            return stated
        if self._list_stack and len(self._list_stack[-1]) > 10:
            return self._list_stack[-1][10]
        return ""

    def _document_text_orientation(self) -> str:
        # A text orientation stated on the body wins over
        # one stated on the html element; either is
        # inherited by every block that states none
        # nearer.
        for tag, attrs in (("body", self._body_attrs),
                           ("html", self._html_attrs)):
            if attrs is not None:
                stated = _text_orientation(
                    attrs.get("style"), self._css_rules, tag,
                    attrs.get("class"), attrs.get("id"))
                if stated:
                    return stated
        return ""

    def _effective_text_orientation(self) -> str:
        # The innermost stated text orientation wins, as
        # in a browser: block/container first, then the
        # enclosing list, then the document's own. A
        # block start clears the emphasis stack, so the
        # block's orientation is read from here at flush
        # time, as its writing mode is.
        for entry in reversed(self._block_stack):
            if len(entry) > 12 and entry[12]:
                return entry[12]
        if self._list_stack and len(self._list_stack[-1]) > 11:
            if self._list_stack[-1][11]:
                return self._list_stack[-1][11]
        return self._document_text_orientation()

    def _entry_text_orientation(self, tag, values: dict) -> str:
        # A block entry's text orientation: its own
        # stated one, or the enclosing list's — a list
        # sits between its items and any container
        # around it, so an item stating none inherits
        # the list's orientation, not the container's
        # outside the list.
        stated = _text_orientation(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if stated:
            return stated
        if self._list_stack and len(self._list_stack[-1]) > 11:
            return self._list_stack[-1][11]
        return ""

    def _document_text_combine(self) -> str:
        # A text combine stated on the body wins over
        # one stated on the html element; either is
        # carried to every block that states none
        # nearer.
        for tag, attrs in (("body", self._body_attrs),
                           ("html", self._html_attrs)):
            if attrs is not None:
                stated = _text_combine(
                    attrs.get("style"), self._css_rules, tag,
                    attrs.get("class"), attrs.get("id"))
                if stated:
                    return stated
        return ""

    def _effective_text_combine(self) -> str:
        # The innermost stated text combine wins:
        # block/container first, then the enclosing
        # list, then the document's own. A block
        # start clears the emphasis stack, so the
        # block's combine is read from here at flush
        # time, as its text orientation is.
        for entry in reversed(self._block_stack):
            if len(entry) > 13 and entry[13]:
                return entry[13]
        if self._list_stack and len(self._list_stack[-1]) > 12:
            if self._list_stack[-1][12]:
                return self._list_stack[-1][12]
        return self._document_text_combine()

    def _entry_text_combine(self, tag, values: dict) -> str:
        # A block entry's text combine: its own
        # stated one, or the enclosing list's — a list
        # sits between its items and any container
        # around it, so an item stating none is
        # carried the list's combine, not the
        # container's outside the list.
        stated = _text_combine(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if stated:
            return stated
        if self._list_stack and len(self._list_stack[-1]) > 12:
            return self._list_stack[-1][12]
        return ""

    def _document_indent(self) -> str:
        # An indent stated on the body wins over one stated on
        # the html element; either is inherited by every block
        # that states none nearer. A stated zero on the body
        # switches the html element's indent off.
        for tag, attrs in (("body", self._body_attrs),
                           ("html", self._html_attrs)):
            if attrs is not None:
                stated = _text_indent(
                    attrs.get("style"), self._css_rules, tag,
                    attrs.get("class"), attrs.get("id"))
                if stated:
                    return "" if stated == "none" else stated
        return ""

    def _effective_indent(self) -> str:
        # The innermost stated indent wins, as in a browser; a
        # stated zero ("none") switches an inherited indent
        # off rather than leaving it in place.
        for (_tag, _align, _pending, _dir, indent, _ws, _lh, _ins,
                _shd, _brd, _lang, _wm, _to, _tc, _bi, _col, _ow, _al) in (
                reversed(self._block_stack)):
            if indent:
                return "" if indent == "none" else indent
        return self._document_indent()

    def _document_white_space(self) -> str:
        # A white-space stated on the body wins over one
        # stated on the html element; either is inherited by
        # every block that states none nearer. A stated
        # ``normal``/``nowrap`` rides along as "normal", the
        # switch-off, as in the XML path.
        for tag, attrs in (("body", self._body_attrs),
                           ("html", self._html_attrs)):
            if attrs is not None:
                stated = _white_space(
                    attrs.get("style"), self._css_rules, tag,
                    attrs.get("class"), attrs.get("id"))
                if stated:
                    return (stated if stated
                            in _PRESERVED_WHITE_SPACES
                            else "normal")
        return ""

    def _effective_white_space(self) -> str:
        # The innermost stated white-space wins, as in a
        # browser; a stated ``normal``/``nowrap`` switches
        # inherited preservation off rather than leaving it
        # in place.
        for (_tag, _align, _pending, _dir, _ind, stated, _lh, _ins,
                _shd, _brd, _lang, _wm, _to, _tc, _bi, _col, _ow, _al) in (
                reversed(self._block_stack)):
            if stated:
                return (stated if stated
                        in _PRESERVED_WHITE_SPACES else "normal")
        return self._document_white_space()

    def _document_line_height(self) -> str:
        # A leading stated on the body wins over one stated
        # on the html element; either is inherited by every
        # block that states none nearer. A stated ``normal``
        # on the body switches the html element's leading off.
        for tag, attrs in (("body", self._body_attrs),
                           ("html", self._html_attrs)):
            if attrs is not None:
                stated = _line_height(
                    attrs.get("style"), self._css_rules, tag,
                    attrs.get("class"), attrs.get("id"))
                if stated:
                    return "" if stated == "normal" else stated
        return ""

    def _effective_line_height(self) -> str:
        # The innermost stated leading wins, as in a browser;
        # a stated ``normal`` switches an inherited tight/loose
        # leading off rather than leaving it in place.
        for (_tag, _align, _pending, _dir, _ind, _ws, stated, _ins,
                _shd, _brd, _lang, _wm, _to, _tc, _bi, _col, _ow, _al) in (
                reversed(self._block_stack)):
            if stated:
                return "" if stated == "normal" else stated
        return self._document_line_height()

    def _stated_inset(self, tag: str, values: dict) -> str:
        # One element's own stated inset, its logical sides
        # resolved against its own stated direction or the
        # direction in force where it opens.
        direction = _direction(
            values.get("style"), values.get("dir"),
            self._css_rules, tag, values.get("class"),
            values.get("id")) or self._effective_direction()
        return _inset(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"), direction)

    def _document_inset(self) -> str:
        # An inset stated on the html or body element shifts
        # every block inside it; both together shift it from
        # both sides where they state them.
        inset = ""
        for tag, attrs in (("html", self._html_attrs),
                           ("body", self._body_attrs)):
            if attrs is not None:
                inset = _union_inset(inset, _inset(
                    attrs.get("style"), self._css_rules, tag,
                    attrs.get("class"), attrs.get("id"),
                    self._document_direction()))
        return inset

    def _effective_inset(self) -> str:
        # An inset does not inherit, but every open container's
        # margin shifts the block inside it, so the block
        # carries the union of the document's, the open lists',
        # and the open blocks' insets, as in the XML path.
        inset = self._document_inset()
        for ctx in self._list_stack:
            if len(ctx) > 6:
                inset = _union_inset(inset, ctx[6])
        for entry in self._block_stack:
            inset = _union_inset(inset, entry[7])
        return inset

    def _stated_shaded(self, tag: str, values: dict) -> bool:
        # One element's own stated background wash.
        return _shaded(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))

    def _stated_bordered(self, tag: str, values: dict) -> bool:
        # One element's own stated visible border.
        return _bordered(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))

    def _effective_bordered(self) -> bool:
        # A container's box encloses everything inside it, so
        # the block carries the open lists' and open blocks'
        # border as well as its own, as in the XML path. The
        # html/body page border is not read.
        for ctx in self._list_stack:
            if len(ctx) > 8 and ctx[8]:
                return True
        return any(entry[9] for entry in self._block_stack)

    def _effective_shaded(self) -> bool:
        # A container's background shows behind everything
        # inside it, so the block carries the open lists' and
        # open blocks' shading as well as its own, as in the
        # XML path. The html/body page color is not read.
        for ctx in self._list_stack:
            if len(ctx) > 7 and ctx[7]:
                return True
        return any(entry[8] for entry in self._block_stack)

    def _stated_break_inside(self, tag: str,
                             values: dict) -> str:
        # One element's own stated keep-together, or ""
        # for an element whose stated value is not read
        # (inline, the chapter's html/body).
        if tag not in _BREAK_INSIDE_TAGS:
            return ""
        return _break_inside(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))

    def _effective_break_inside(self) -> str:
        # A keep-together does not inherit, but every
        # open container's ask covers the block inside
        # it, so the block carries the union of the open
        # lists' and open blocks' values, as in the XML
        # path.
        value = ""
        for ctx in self._list_stack:
            if len(ctx) > 13:
                value = _union_break_inside(value, ctx[13])
        for entry in self._block_stack:
            if len(entry) > 14:
                value = _union_break_inside(value, entry[14])
        return value

    def _stated_orphans_widows(self, tag: str,
                               values: dict) -> tuple:
        # One element's own stated (orphans, widows), or
        # ("", "") for an element whose stated value is
        # not read (inline). The ``inherit`` marker rides
        # along, to resolve against whatever encloses it.
        if tag not in _ORPHANS_WIDOWS_TAGS:
            return ("", "")
        return _orphans_widows(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))

    def _document_orphans_widows(self) -> tuple:
        # Line counts stated on the html element are
        # inherited by the body and everything in it,
        # until the body or a nearer element states its
        # own, each property on its own.
        pair: tuple = ("", "")
        for tag, attrs in (("html", self._html_attrs),
                           ("body", self._body_attrs)):
            if attrs is not None:
                pair = _orphans_widows(
                    attrs.get("style"), self._css_rules, tag,
                    attrs.get("class"), attrs.get("id"),
                    inherited=pair)
        return pair

    def _effective_orphans_widows(self) -> tuple:
        # The innermost stated count wins for each
        # property, as both inherit in a browser: the
        # document's pair, then each open list's and
        # open block's own stated pair in the order
        # they opened (a list sits between its items
        # and any container around it), as in the XML
        # path.
        pair = self._document_orphans_widows()
        candidates = [
            (index, entry[16])
            for index, entry in enumerate(self._block_stack)
            if len(entry) > 16]
        candidates.extend(
            (ctx[15] - 0.5, ctx[16])
            for ctx in self._list_stack if len(ctx) > 16)
        for _position, stated in sorted(candidates):
            pair = _merge_orphans_widows(pair, stated)
        return pair

    def _stated_align_last(self, tag: str,
                           values: dict) -> str:
        # One element's own stated ``text-align-last``, or
        # "" for an element whose stated value is not read
        # (inline). The keywords ride along, to resolve
        # against whatever encloses it.
        if tag not in _ALIGN_LAST_TAGS:
            return ""
        return _stated_align_last(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))

    def _document_align_last(self) -> str:
        # A last-line alignment stated on the html element
        # is inherited by the body and everything in it,
        # until the body or a nearer element states its
        # own, a stated ``auto`` there resetting it.
        value = ""
        for tag, attrs in (("html", self._html_attrs),
                           ("body", self._body_attrs)):
            if attrs is not None:
                value = _text_align_last(
                    attrs.get("style"), self._css_rules, tag,
                    attrs.get("class"), attrs.get("id"),
                    inherited=value)
        return value

    def _effective_align_last(self) -> str:
        # The innermost stated last-line alignment wins, as
        # it inherits in a browser: the document's value,
        # then each open list's and open block's own stated
        # value in the order they opened (a list sits
        # between its items and any container around it),
        # as in the XML path. A stated ``auto``/``initial``
        # resets it to the reader's own last line.
        value = self._document_align_last()
        candidates = [
            (index, entry[17])
            for index, entry in enumerate(self._block_stack)
            if len(entry) > 17]
        candidates.extend(
            (ctx[15] - 0.5, ctx[17])
            for ctx in self._list_stack if len(ctx) > 17)
        for _position, stated in sorted(candidates):
            value = _resolve_align_last(value, stated)
        return value

    def _stated_columns(self, tag: str, values: dict) -> str:
        # One element's own stated multi-column layout,
        # or "" for an element whose stated value is not
        # read (inline, a row or row group, the chapter's
        # html/body).
        if tag not in _COLUMN_TAGS:
            return ""
        return _columns(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))

    def _stated_span(self, tag: str, values: dict) -> bool:
        # Whether the element states ``column-span:
        # all``, read only where its columns are.
        if tag not in _COLUMN_TAGS:
            return False
        return _column_span(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))

    def _effective_columns(self, boundary: int = -1) -> str:
        # The innermost stated multi-column container
        # open here, as in the XML path: column
        # properties do not inherit, so the blocks inside
        # sit in that container's columns and a nested
        # single-column statement does not undo it.
        # ``boundary`` is the block-stack index of a
        # figure/section element whose inner blocks are
        # being stamped: containers outside it stamp the
        # group itself, not its blocks, so only it and
        # what opened inside it count here. A list or
        # table opened after ``depth`` block entries sits
        # between entry depth-1 and depth.
        best_kind = ""
        best_position = None
        candidates = [
            (index, entry[15])
            for index, entry in enumerate(self._block_stack)
            if len(entry) > 15]
        candidates.extend(
            (ctx[15] - 0.5, ctx[14])
            for ctx in self._list_stack if len(ctx) > 15)
        candidates.extend(
            (context.get("columns_depth", 0) - 0.5,
             context.get("columns", ""))
            for context in self._tables
            if not context.get("flatten"))
        for position, kind in candidates:
            if (kind in _COLUMN_KINDS
                    and position >= boundary
                    and (best_position is None
                         or position > best_position)):
                best_kind = kind
                best_position = position
        return best_kind

    def _current_emphasis(self) -> frozenset:
        """The emphasis/position open elements state, in order:
        a CSS-raised/lowered run replaces any inherited position
        and ``baseline`` returns to the line, a stated
        font-style/font-weight/text-decoration switches its
        emphasis on or off
        over the tag and inheritance, a stated text-transform
        replaces any inherited one (tt-none returns the words to
        their own casing) and a stated font-variant small caps
        does the same (fv-normal switches it off) and a stated
        numeric setting likewise (fvn-<setting>, fvn-normal
        the reset) and a stated ligature setting likewise
        (fvl-<setting>, fvl-normal the reset, fvl-none
        every ligature off) and a stated variant position
        likewise (fvp-sub/fvp-super, fvp-normal the
        reset) and a stated east-asian setting likewise
        (fvea-<setting>, fvea-normal the reset) and a
        stated alternates setting likewise
        (fva-<setting>, fva-normal the reset) and a
        stated kerning setting likewise
        (fk-normal/fk-none, fk-auto the reset), a
        stated text-justify setting likewise
        (tj-inter-word/tj-inter-character/tj-none,
        tj-auto/tj-initial the reset), a stated
        line-break setting likewise
        (lb-loose/lb-normal/lb-strict/lb-anywhere,
        lb-auto/lb-initial the reset), a stated
        hanging-punctuation setting likewise
        (hp-<tokens> in canonical combination,
        hp-none/hp-initial the reset), a stated
        font-synthesis setting likewise
        (fsyn-<tokens> in canonical combination,
        fsyn-weight style/fsyn-initial the reset), a
        stated text-wrap mode/style likewise
        (twm-wrap/twm-nowrap and
        tws-auto/tws-balance/tws-pretty/
        tws-stable, each component stated or
        reset on its own), a stated
        font-optical-sizing setting likewise
        (fos-auto/fos-none, fos-initial stating
        fos-auto again), a stated
        font-variant-emoji setting likewise
        (fvem-normal/fvem-text/fvem-emoji/
        fvem-unicode, fvem-initial stating
        fvem-normal again), a stated
        text-rendering setting likewise
        (trnd-auto/trnd-optimizespeed/
        trnd-optimizelegibility/
        trnd-geometricprecision, the lowercased
        stated keyword, trnd-auto the explicit
        reset), a stated ruby-position likewise
        (rubypos-<position> in canonical order,
        rubypos-over the reset), a stated
        ruby-align likewise
        (rubyalign-<alignment>,
        rubyalign-space-around the reset), a stated
        tab-size likewise (tabsize-<size>,
        tabsize-8 the reset), a stated
        caption-side likewise (captside-<side>,
        captside-top the reset), a stated
        empty-cells likewise (emptycells-<value>,
        emptycells-show the reset), a stated
        border-collapse likewise
        (bordercollapse-<value>,
        bordercollapse-separate the reset), a
        stated table-layout likewise
        (tablelayout-<value>,
        tablelayout-auto the reset), a stated
        border-spacing likewise
        (borderspacing-<value>,
        borderspacing-0 the reset), a stated
        list-style-position likewise
        (liststylepos-<value>,
        liststylepos-outside the reset), a
        stated text-overflow likewise
        (textoverflow-<value>,
        textoverflow-clip the reset), a stated
        font-size-adjust likewise
        (fontsizeadjust-<value>,
        fontsizeadjust-none the reset), a
        stated text-spacing-trim likewise
        (textspacingtrim-<value>,
        textspacingtrim-normal the reset), a
        stated text-autospace likewise
        (textautospace-<value>,
        textautospace-normal the reset), a
        stated unicode-bidi likewise
        (unicodebidi-<value>,
        unicodebidi-normal the reset), a
        stated image-rendering likewise
        (imagerendering-<value>,
        imagerendering-auto the reset), a
        stated object-fit likewise
        (objectfit-<value>,
        objectfit-fill the reset), a
        stated object-position likewise
        (objectposition-<value>,
        objectposition-50% 50% the
        reset),
        and a stated
        letter-spacing does the same (ls-normal switches spacing
        off) and a stated word-spacing likewise (ws-normal),
        and a stated direction replaces any inherited one
        (dir-rtl/dir-ltr), and a stated writing mode
        likewise (wm-vertical-rl/wm-vertical-lr/
        wm-horizontal-tb), and a stated text orientation
        likewise (to-upright/to-mixed/to-sideways), and a
        stated text combine likewise (tc-all/tc-none/
        tc-digits 2/tc-digits 3/tc-digits 4), and a
        stated language likewise
        (lang:<tag>), and a stated decoration style likewise
        (deco-solid/deco-double/deco-dotted/deco-dashed/
        deco-wavy, solid the reset), and a stated decoration
        thickness likewise (dect-auto/dect-from-font/
        dect-<step>, auto the reset), and a stated decoration
        colour likewise (decc-<colour>, currentcolor the
        reset), and a stated decoration skip-ink likewise
        (decsi-none/decsi-auto, auto the reset), and a
        stated underline offset likewise
        (decuo-<offset>, auto the reset), and a
        stated underline position likewise
        (decup-<position>, auto the reset), and a
        stated emphasis-mark style likewise
        (emphst-<style>, none the reset), and a
        stated emphasis-mark colour likewise
        (emphc-<colour>, currentcolor the reset), and a
        stated emphasis-mark position likewise
        (emphpos-<position>), and a stated text colour
        likewise (txtc-<colour>, initial the reset), and
        a
        stated relative font-size
        likewise (fs-large/fs-small/fs-medium), and a stated
        float likewise (fl-float-left/fl-float-right/fl-none),
        while nested
        ``<sub>``/``<sup>`` tags keep both, as in the XML path."""
        result: frozenset = frozenset()
        # A position stated on an open list is
        # inherited by its items, as in the XML
        # path: the innermost list stating one
        # seeds the run, and an item or nested
        # element stating its own replaces it
        # through the stack below. (A block start
        # clears the stack, so the list's own
        # entries cannot ride it there.)
        for ctx in reversed(self._list_stack):
            if len(ctx) > 18 and ctx[18]:
                result = _with_list_style_position(
                    result, ctx[18])
                break
        for _tag, kind in self._emphasis_stack:
            if kind == "baseline":
                result = result - {"sub", "sup"}
            elif kind in ("vsup", "vsub"):
                result = (result - {"sub", "sup"}) | {kind[1:]}
            elif kind.startswith("tt-"):
                result = result - {"upper", "lower", "capitalize"}
                if kind != "tt-none":
                    result = result | {kind[3:]}
            elif kind.startswith("fk-"):
                result = _with_font_kerning(
                    result, kind[3:])
            elif kind.startswith("tj-"):
                result = _with_text_justify(
                    result, kind[3:])
            elif kind.startswith("lb-"):
                result = _with_line_break(
                    result, kind[3:])
            elif kind.startswith("hp-"):
                result = _with_hanging_punctuation(
                    result, kind[3:])
            elif kind.startswith("fsyn-"):
                result = _with_font_synthesis(
                    result, kind[5:])
            elif kind.startswith("twm-"):
                result = _with_text_wrap(
                    result, mode=kind[4:])
            elif kind.startswith("tws-"):
                result = _with_text_wrap(
                    result, style=kind[4:])
            elif kind.startswith("fos-"):
                result = _with_font_optical_sizing(
                    result, kind[4:])
            elif kind.startswith("fvem-"):
                result = _with_font_variant_emoji(
                    result, kind[5:])
            elif kind.startswith("trnd-"):
                result = _with_text_rendering(
                    result, kind[5:])
            elif kind.startswith("rubypos-"):
                result = _with_ruby_position(
                    result, kind[8:])
            elif kind.startswith("rubyalign-"):
                result = _with_ruby_align(
                    result, kind[10:])
            elif kind.startswith("tabsize-"):
                result = _with_tab_size(
                    result, kind[8:])
            elif kind.startswith("captside-"):
                result = _with_caption_side(
                    result, kind[9:])
            elif kind.startswith("emptycells-"):
                result = _with_empty_cells(
                    result, kind[11:])
            elif kind.startswith("bordercollapse-"):
                result = _with_border_collapse(
                    result, kind[15:])
            elif kind.startswith("tablelayout-"):
                result = _with_table_layout(
                    result, kind[12:])
            elif kind.startswith("borderspacing-"):
                result = _with_border_spacing(
                    result, kind[14:])
            elif kind.startswith("liststylepos-"):
                result = _with_list_style_position(
                    result, kind[13:])
            elif kind.startswith("textoverflow-"):
                result = _with_text_overflow(
                    result, kind[13:])
            elif kind.startswith("fontsizeadjust-"):
                result = _with_font_size_adjust(
                    result, kind[15:])
            elif kind.startswith("textspacingtrim-"):
                result = _with_text_spacing_trim(
                    result, kind[16:])
            elif kind.startswith("textautospace-"):
                result = _with_text_autospace(
                    result, kind[14:])
            elif kind.startswith("unicodebidi-"):
                result = _with_unicode_bidi(
                    result, kind[12:])
            elif kind.startswith("imagerendering-"):
                result = _with_image_rendering(
                    result, kind[15:])
            elif kind.startswith("objectfit-"):
                result = _with_object_fit(
                    result, kind[10:])
            elif kind.startswith(
                    "objectposition-"):
                result = _with_object_position(
                    result, kind[15:])
            elif kind.startswith(
                    "aspectratio-"):
                result = _with_aspect_ratio(
                    result, kind[12:])
            elif kind.startswith(
                    "imageorientation-"):
                result = _with_image_orientation(
                    result, kind[17:])
            elif kind.startswith(
                    "boxsizing-"):
                result = _with_box_sizing(
                    result, kind[10:])
            elif kind.startswith(
                    "textsizeadjust-"):
                result = _with_text_size_adjust(
                    result, kind[15:])
            elif kind.startswith("fva-"):
                result = _with_font_variant_alternates(
                    result, kind[4:])
            elif kind.startswith("fvea-"):
                result = _with_font_variant_east_asian(
                    result, kind[5:])
            elif kind.startswith("fvp-"):
                result = _with_font_variant_position(
                    result, kind[4:])
            elif kind.startswith("fvl-"):
                result = _with_font_variant_ligatures(
                    result, kind[4:])
            elif kind.startswith("fvn-"):
                result = _with_font_variant_numeric(
                    result, kind[4:])
            elif kind.startswith("fv-"):
                result = result - {"small-caps",
                                   "all-small-caps"}
                if kind != "fv-normal":
                    result = result | {kind[3:]}
            elif kind.startswith("ls-"):
                result = result - {"spaced"}
                if kind == "ls-spaced":
                    result = result | {"spaced"}
            elif kind.startswith("ws-"):
                result = result - {"word-spaced"}
                if kind == "ws-spaced":
                    result = result | {"word-spaced"}
            elif kind.startswith("dir-"):
                result = (result - {"rtl", "ltr"}) | {kind[4:]}
            elif kind.startswith("wm-"):
                result = _with_writing_mode(result, kind[3:])
            elif kind.startswith("to-"):
                result = _with_text_orientation(
                    result, kind[3:])
            elif kind.startswith("tc-"):
                result = _with_text_combine(
                    result, kind[3:])
            elif kind.startswith("lang:"):
                # A stated language replaces any inherited
                # one; the words after the element closes
                # return to the enclosing language, as its
                # entries leave the stack with it.
                result = _with_language(result, kind[5:])
            elif kind.startswith("fs-"):
                result = result - {"large", "small"}
                if kind != "fs-medium":
                    result = result | {kind[3:]}
            elif kind.startswith("fl-"):
                result = result - _FLOAT_KINDS
                if kind != "fl-none":
                    result = result | {kind[3:]}
            elif kind.startswith("fst-"):
                result = result - {"condensed", "expanded"}
                if kind != "fst-normal":
                    result = result | {kind[4:]}
            elif kind.startswith("hyph-"):
                result = result - {"hyphens-auto",
                                   "hyphens-none"}
                if kind != "hyph-manual":
                    result = result | {f"hyphens-{kind[5:]}"}
            elif kind.startswith("ow-"):
                result = _with_word_breaking(
                    result, overflow_wrap=kind[3:])
            elif kind.startswith("wb-"):
                result = _with_word_breaking(
                    result, word_break=kind[3:])
            elif kind.startswith("deco-"):
                result = _with_decoration_style(
                    result, kind[5:])
            elif kind.startswith("dect-"):
                result = _with_decoration_thickness(
                    result, kind[5:])
            elif kind.startswith("decc-"):
                result = _with_decoration_color(
                    result, kind[5:])
            elif kind.startswith("decsi-"):
                result = _with_decoration_skip_ink(
                    result, kind[6:])
            elif kind.startswith("decuo-"):
                result = _with_underline_offset(
                    result, kind[6:])
            elif kind.startswith("decup-"):
                result = _with_underline_position(
                    result, kind[6:])
            elif kind.startswith("emphst-"):
                result = _with_emphasis_style(
                    result, kind[7:])
            elif kind.startswith("emphc-"):
                result = _with_emphasis_color(
                    result, kind[6:])
            elif kind.startswith("emphpos-"):
                result = _with_emphasis_position(
                    result, kind[8:])
            elif kind.startswith("txtc-"):
                result = _with_text_color(
                    result, kind[5:])
            elif kind == "ff-mono":
                result = result | {"mono"}
            elif kind == "ff-other":
                result = result - {"mono", "code", "kbd",
                                   "samp"}
            elif kind.endswith("-on"):
                result = result | {kind[:-3]}
            elif kind.endswith("-off"):
                result = result - {kind[:-4]}
            elif kind:
                result = result | {kind}
        return result

    def _push_emphasis(self, tag, values: dict) -> None:
        # A sentinel opens each element's entries, so closing
        # an inner element removes only its own — nested spans
        # stating opposite emphasis (a plain span inside an
        # italic one) must not take the outer span's entries
        # with them when they close.
        self._emphasis_stack.append((tag, ""))
        kind = _EMPHASIS_TAGS.get(tag)
        if kind:
            self._emphasis_stack.append((tag, kind))
        vertical = _vertical_align(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if vertical:
            marker = {"sup": "vsup", "sub": "vsub"}.get(
                vertical, vertical)
            self._emphasis_stack.append((tag, marker))
        for state, word in zip(
                _font_emphasis(values.get("style"),
                               self._css_rules, tag,
                               values.get("class"),
                               values.get("id")),
                ("em", "strong", "s", "u", "overline")):
            if state:
                self._emphasis_stack.append(
                    (tag, f"{word}-{state}"))
        transform = _text_transform(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if transform:
            self._emphasis_stack.append((tag, f"tt-{transform}"))
        (caps, numeric, ligatures, variant_position,
         east_asian, alternates) = _font_variant(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if caps:
            self._emphasis_stack.append((tag, f"fv-{caps}"))
        if numeric:
            self._emphasis_stack.append(
                (tag, f"fvn-{numeric}"))
        if ligatures:
            self._emphasis_stack.append(
                (tag, f"fvl-{ligatures}"))
        if variant_position:
            self._emphasis_stack.append(
                (tag, f"fvp-{variant_position}"))
        if east_asian:
            self._emphasis_stack.append(
                (tag, f"fvea-{east_asian}"))
        if alternates:
            self._emphasis_stack.append(
                (tag, f"fva-{alternates}"))
        kerning = _font_kerning(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if kerning:
            self._emphasis_stack.append(
                (tag, f"fk-{kerning}"))
        justify = _text_justify(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if justify:
            self._emphasis_stack.append(
                (tag, f"tj-{justify}"))
        breaking = _line_break(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if breaking:
            self._emphasis_stack.append(
                (tag, f"lb-{breaking}"))
        hanging = _hanging_punctuation(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if hanging:
            self._emphasis_stack.append(
                (tag, f"hp-{hanging}"))
        synthesis = _font_synthesis(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if synthesis:
            self._emphasis_stack.append(
                (tag, f"fsyn-{synthesis}"))
        wrap_mode, wrap_style = _text_wrap(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if wrap_mode:
            self._emphasis_stack.append(
                (tag, f"twm-{wrap_mode}"))
        if wrap_style:
            self._emphasis_stack.append(
                (tag, f"tws-{wrap_style}"))
        optical = _font_optical_sizing(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if optical:
            self._emphasis_stack.append(
                (tag, f"fos-{optical}"))
        emoji = _font_variant_emoji(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if emoji:
            self._emphasis_stack.append(
                (tag, f"fvem-{emoji}"))
        rendering = _text_rendering(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if rendering:
            self._emphasis_stack.append(
                (tag, f"trnd-{rendering}"))
        ruby_position = _ruby_position(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if ruby_position:
            self._emphasis_stack.append(
                (tag, f"rubypos-{ruby_position}"))
        ruby_align = _ruby_align(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if ruby_align:
            self._emphasis_stack.append(
                (tag, f"rubyalign-{ruby_align}"))
        tab_size = _tab_size(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if tab_size:
            self._emphasis_stack.append(
                (tag, f"tabsize-{tab_size}"))
        caption_side = _caption_side(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if caption_side:
            self._emphasis_stack.append(
                (tag, f"captside-{caption_side}"))
        empty_cells = _empty_cells(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if empty_cells:
            self._emphasis_stack.append(
                (tag, f"emptycells-{empty_cells}"))
        border_collapse = _border_collapse(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if border_collapse:
            self._emphasis_stack.append(
                (tag,
                 f"bordercollapse-{border_collapse}"))
        table_layout = _table_layout(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if table_layout:
            self._emphasis_stack.append(
                (tag,
                 f"tablelayout-{table_layout}"))
        border_spacing = _border_spacing(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if border_spacing:
            self._emphasis_stack.append(
                (tag,
                 f"borderspacing-{border_spacing}"))
        list_style_position = _list_style_position(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if list_style_position:
            self._emphasis_stack.append(
                (tag,
                 "liststylepos-"
                 f"{list_style_position}"))
        text_overflow = _text_overflow(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if text_overflow:
            self._emphasis_stack.append(
                (tag,
                 f"textoverflow-{text_overflow}"))
        font_size_adjust = _font_size_adjust(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if font_size_adjust:
            self._emphasis_stack.append(
                (tag,
                 "fontsizeadjust-"
                 f"{font_size_adjust}"))
        text_spacing_trim = _text_spacing_trim(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if text_spacing_trim:
            self._emphasis_stack.append(
                (tag,
                 "textspacingtrim-"
                 f"{text_spacing_trim}"))
        text_autospace = _text_autospace(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if text_autospace:
            self._emphasis_stack.append(
                (tag,
                 "textautospace-"
                 f"{text_autospace}"))
        unicode_bidi = _unicode_bidi(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if unicode_bidi:
            self._emphasis_stack.append(
                (tag,
                 "unicodebidi-"
                 f"{unicode_bidi}"))
        image_rendering = _image_rendering(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if image_rendering:
            self._emphasis_stack.append(
                (tag,
                 "imagerendering-"
                 f"{image_rendering}"))
        object_fit = _object_fit(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if object_fit:
            self._emphasis_stack.append(
                (tag,
                 "objectfit-"
                 f"{object_fit}"))
        object_position = _object_position(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if object_position:
            self._emphasis_stack.append(
                (tag,
                 "objectposition-"
                 f"{object_position}"))
        aspect_ratio = _aspect_ratio(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if aspect_ratio:
            self._emphasis_stack.append(
                (tag,
                 "aspectratio-"
                 f"{aspect_ratio}"))
        image_orientation = _image_orientation(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if image_orientation:
            self._emphasis_stack.append(
                (tag,
                 "imageorientation-"
                 f"{image_orientation}"))
        box_sizing = _box_sizing(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if box_sizing:
            self._emphasis_stack.append(
                (tag,
                 "boxsizing-"
                 f"{box_sizing}"))
        text_size_adjust = _text_size_adjust(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if text_size_adjust:
            self._emphasis_stack.append(
                (tag,
                 "textsizeadjust-"
                 f"{text_size_adjust}"))
        spacing = _stated_spacing(
            "letter-spacing", values.get("style"),
            self._css_rules, tag, values.get("class"),
            values.get("id"))
        if spacing:
            self._emphasis_stack.append((tag, f"ls-{spacing}"))
        word_spacing = _stated_spacing(
            "word-spacing", values.get("style"),
            self._css_rules, tag, values.get("class"),
            values.get("id"))
        if word_spacing:
            self._emphasis_stack.append(
                (tag, f"ws-{word_spacing}"))
        direction = _direction(
            values.get("style"), values.get("dir"),
            self._css_rules, tag, values.get("class"),
            values.get("id"))
        if direction:
            self._emphasis_stack.append((tag, f"dir-{direction}"))
        font_size = _font_size(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if font_size:
            self._emphasis_stack.append((tag, f"fs-{font_size}"))
        font_family = _font_family(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if font_family:
            self._emphasis_stack.append(
                (tag, f"ff-{font_family}"))
        float_side = _float(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if float_side:
            self._emphasis_stack.append(
                (tag, f"fl-{float_side}"))
        font_stretch = _font_stretch(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if font_stretch:
            self._emphasis_stack.append(
                (tag, f"fst-{font_stretch}"))
        hyphens = _hyphens(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if hyphens:
            self._emphasis_stack.append(
                (tag, f"hyph-{hyphens}"))
        overflow_wrap, word_break = _word_breaking(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if overflow_wrap:
            self._emphasis_stack.append(
                (tag, f"ow-{overflow_wrap}"))
        if word_break:
            self._emphasis_stack.append(
                (tag, f"wb-{word_break}"))
        decoration_style = _decoration_style(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if decoration_style:
            self._emphasis_stack.append(
                (tag, f"deco-{decoration_style}"))
        decoration_thickness = _decoration_thickness(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if decoration_thickness:
            self._emphasis_stack.append(
                (tag, f"dect-{decoration_thickness}"))
        decoration_color = _decoration_color(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if decoration_color:
            self._emphasis_stack.append(
                (tag, f"decc-{decoration_color}"))
        decoration_skip_ink = _decoration_skip_ink(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if decoration_skip_ink:
            self._emphasis_stack.append(
                (tag, f"decsi-{decoration_skip_ink}"))
        underline_offset = _underline_offset(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if underline_offset:
            self._emphasis_stack.append(
                (tag, f"decuo-{underline_offset}"))
        underline_position = _underline_position(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if underline_position:
            self._emphasis_stack.append(
                (tag, f"decup-{underline_position}"))
        (emphasis_style, emphasis_color,
         emphasis_position) = _emphasis_marks(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if emphasis_style:
            self._emphasis_stack.append(
                (tag, f"emphst-{emphasis_style}"))
        if emphasis_color:
            self._emphasis_stack.append(
                (tag, f"emphc-{emphasis_color}"))
        if emphasis_position:
            self._emphasis_stack.append(
                (tag, f"emphpos-{emphasis_position}"))
        text_color = _text_color(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if text_color:
            self._emphasis_stack.append(
                (tag, f"txtc-{text_color}"))
        writing_mode = _writing_mode(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if writing_mode:
            self._emphasis_stack.append(
                (tag, f"wm-{writing_mode}"))
        text_orientation = _text_orientation(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if text_orientation:
            self._emphasis_stack.append(
                (tag, f"to-{text_orientation}"))
        text_combine = _text_combine(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        if text_combine:
            self._emphasis_stack.append(
                (tag, f"tc-{text_combine}"))
        language = _attrs_language(values)
        if language:
            self._emphasis_stack.append(
                (tag, f"lang:{language}"))

    def _pop_emphasis(self, tag) -> None:
        # Remove only the innermost open element of this tag:
        # from its sentinel to the next element's sentinel.
        # Entries pushed inside it stay — a misnested
        # ``<em><strong></em> depois</strong>`` keeps the strong
        # for "depois", as a browser reads it — and an outer
        # element of the same tag keeps its own entries when an
        # inner one closes.
        for position in range(
                len(self._emphasis_stack) - 1, -1, -1):
            if self._emphasis_stack[position] == (tag, ""):
                end = position + 1
                while (end < len(self._emphasis_stack)
                       and self._emphasis_stack[end][1] != ""):
                    end += 1
                del self._emphasis_stack[position:end]
                return

    def _pop_ruby_parts(self, parts=("rt", "rb", "rtc")) -> None:
        # Sloppy HTML closes a ruby base/annotation by
        # implication: a new ``<rt>``/``<rb>``/``<rtc>`` ends
        # the open one (so the next base is not read as part
        # of the previous annotation; a new ``<rt>`` inside an
        # ``<rtc>`` keeps the container), and ``</ruby>`` ends
        # whatever part it left open, so the words after the
        # group are not read as annotation. An unclosed ruby
        # itself ends with its block, whose start/end clears
        # the emphasis stack, as an unclosed ``<sup>`` does.
        for part in parts:
            while any(tag == part
                      for tag, _kind in self._emphasis_stack):
                self._pop_emphasis(part)

    # -- labelled groups ---------------------------------------
    # A <details> or <figure> frame collects its blocks apart
    # until it closes; blocks route to the innermost open
    # frame of either kind (its summary/caption while the
    # label is being read), a flattened frame past the depth
    # cap routing straight through.

    def _details_target(self):
        for frame in reversed(self._details_stack):
            if not frame["flatten"]:
                return frame
        return None

    def _figure_target(self):
        for frame in reversed(self._figure_stack):
            if not frame["flatten"]:
                return frame
        return None

    def _group_target(self):
        """The innermost open group frame blocks route to."""
        candidates = [frame for frame in (
            self._details_target(), self._figure_target())
            if frame is not None]
        if not candidates:
            return None
        return max(candidates, key=lambda frame: frame["seq"])

    def _next_group_seq(self) -> int:
        self._group_seq += 1
        return self._group_seq

    def _frame_orphaned(self, frame) -> bool:
        # The ancestor the group opened inside has closed
        # (its block-stack entry is gone), so the group
        # ended with it, as a browser reads an unclosed
        # <details> or <figure> in a closed item or
        # container — unless a table opened inside the group
        # is still open, in which case its rows still belong
        # to the group.
        ancestor = frame["ancestor"]
        return (ancestor is not None
                and not any(entry is ancestor
                            for entry in self._block_stack)
                and len(self._tables) <= frame["table_depth"])

    def _close_details_frame(self) -> None:
        frame = self._details_stack.pop()
        if frame["flatten"]:
            return  # its blocks already routed through
        made = _make_details(frame["summary_blocks"],
                             frame["blocks"], frame["is_open"],
                             frame.get("break_inside", ""),
                             orphans_widows=frame.get(
                                 "orphans_widows", ("", "")),
                             align_last=frame.get(
                                 "align_last", ""))
        if made is not None and not made.columns:
            made.columns = frame.get("columns", "")
        if made is not None:
            self._append_block(made, from_close=True)

    def _close_figure_frame(self) -> None:
        frame = self._figure_stack.pop()
        if frame["flatten"]:
            return  # its blocks already routed through
        if not frame["caption_seen"]:
            # No caption stated: not a group, the blocks
            # read in the enclosing flow as before.
            for block in frame["blocks"]:
                self._append_block(block, from_close=True)
            return
        made = _make_figure(frame["caption_blocks"],
                            frame["blocks"], frame["caption_at"],
                            frame.get("break_inside", ""),
                            orphans_widows=frame.get(
                                "orphans_widows", ("", "")),
                            align_last=frame.get(
                                "align_last", ""))
        if made is not None and not made.columns:
            made.columns = frame.get("columns", "")
        if made is not None:
            self._append_block(made, from_close=True)

    def _close_top_group(self) -> None:
        """Close the innermost open group frame, whichever
        kind it is (each stack's top is its innermost)."""
        tops = []
        if self._details_stack:
            tops.append(self._details_stack[-1])
        if self._figure_stack:
            tops.append(self._figure_stack[-1])
        if not tops:
            return
        frame = max(tops, key=lambda top: top["seq"])
        if frame["group"] == "details":
            self._close_details_frame()
        else:
            self._close_figure_frame()

    def _close_groups_above(self, frame) -> None:
        """Close every group opened inside ``frame`` that
        its end tag (or its label's) left unclosed, the
        innermost first, flushing each one's words into it
        before it joins the flow holding it."""
        while True:
            tops = []
            if self._details_stack:
                tops.append(self._details_stack[-1])
            if self._figure_stack:
                tops.append(self._figure_stack[-1])
            if not tops or max(
                    top["seq"] for top in tops) <= frame["seq"]:
                return
            self._flush()
            self._close_top_group()

    def _close_orphaned_groups(self) -> None:
        # Close every frame from the outermost orphaned one
        # in: the words that prompted this are outside it.
        # The buffer is not flushed into it — an ancestor's
        # end tag already flushed the group's own words, and
        # what sits in the buffer now follows it.
        orphaned = [frame for frame in (
            *self._details_stack, *self._figure_stack)
            if self._frame_orphaned(frame)]
        if not orphaned:
            return
        threshold = min(frame["seq"] for frame in orphaned)
        while any(frame["seq"] >= threshold for frame in (
                *self._details_stack, *self._figure_stack)):
            self._close_top_group()

    def _append_block(self, block, from_close: bool = False) -> None:
        if not from_close:
            self._close_orphaned_groups()
        frame = self._group_target()
        if not from_close and not getattr(block, "columns", ""):
            # Stamp the innermost stated multi-column
            # container's kind on the block, as the XML
            # path stamps a container's blocks; inside a
            # figure/section only that group and what
            # opened inside it count, a container around
            # the group stamping the group itself when it
            # closes. A block already stamped (a caption
            # stating its own) keeps its kind.
            kind = self._effective_columns(
                frame["block_depth"] - 1
                if frame is not None else -1)
            if kind and isinstance(
                    block, (EpubParagraph, EpubDetails,
                            EpubFigure, EpubImage)):
                block.columns = kind
        if frame is not None:
            if frame["group"] == "details" and frame["in_summary"]:
                frame["summary_blocks"].append(block)
            elif frame["group"] == "figure" and frame["in_caption"]:
                frame["caption_blocks"].append(block)
            else:
                frame["blocks"].append(block)
            return
        self.blocks.append(block)
        if isinstance(block, str):
            self.paragraphs.append(block)
        elif isinstance(block, EpubImage):
            self.images.append(block)

    def _cell_target_runs(self):
        """The runs a flattened block boundary separates
        inside a table cell or caption, or None outside one:
        a group there flattens into the cell, as in XML."""
        if self._caption_depth:
            return self._buffer
        if self._tables:
            context = self._tables[-1]
            if context["caption_runs"] is not None:
                return context["caption_runs"]
            if context["cell"] is not None:
                return context["cell"][1]
            if context["flatten"]:
                return self._flatten_target(context)
        return None

    def _label_is_label(self, frame, seen: str,
                        inside: str) -> bool:
        """Whether a label element starting here is ``frame``'s
        label: its first such child, with no container, list,
        table, or inline element between it and the group."""
        if frame is None or self._group_target() is not frame:
            return False
        # An unclosed paragraph before the label is closed by
        # it, as a browser reads it, and stays content; any
        # other open block or container between the group and
        # the label makes it ordinary content.
        extra = self._block_stack[frame["block_depth"]:]
        return (not frame[seen]
                and not frame[inside]
                and all(entry[0] == "p" for entry in extra)
                and len(self._list_stack) == frame["list_depth"]
                and len(self._emphasis_stack)
                <= frame["emphasis_depth"]
                and not self._tables
                and not self._caption_depth)

    def _summary_is_label(self) -> bool:
        frame = self._details_target()
        if frame is None or frame is not self._details_stack[-1]:
            return False
        return self._label_is_label(
            frame, "summary_seen", "in_summary")

    def _caption_is_caption(self) -> bool:
        frame = self._figure_target()
        if frame is None or frame is not self._figure_stack[-1]:
            return False
        return self._label_is_label(
            frame, "caption_seen", "in_caption")

    def _close_groups_for_implied(self, tag) -> None:
        """A new item/term closes the previous one, and a
        group it left unclosed with it, as a browser reads
        sloppy lists — the group's words stay in the item
        they were stated in, the new item follows it."""
        if tag not in ("li", "dt", "dd"):
            return
        closing = ("li",) if tag == "li" else ("dt", "dd")
        candidates = []
        for frame in (*self._details_stack, *self._figure_stack):
            ancestor = frame["ancestor"]
            if (ancestor is not None
                    and ancestor[0] in closing
                    and frame["list_depth"] == len(self._list_stack)
                    and any(entry is ancestor
                            for entry in self._block_stack)):
                candidates.append(frame)
        if not candidates:
            return
        outermost = min(candidates, key=lambda frame: frame["seq"])
        ancestor = outermost["ancestor"]
        self._flush()
        while any(frame["seq"] >= outermost["seq"] for frame in (
                *self._details_stack, *self._figure_stack)):
            self._close_top_group()
        for index in range(len(self._block_stack) - 1, -1, -1):
            if self._block_stack[index] is ancestor:
                del self._block_stack[index:]
                break
        for label in ("summary", "details",
                      "figcaption", "figure"):
            self._pop_emphasis(label)

    def _note_clear(self, tag, values: dict) -> None:
        # One element's stated clear joins the pending clear
        # the next text block carries. Inside a table nothing
        # is noted: a cell is one place in the grid, as in
        # the XML path. A stated page break is noted beside
        # it: ``break-before`` joins the pending break, and
        # ``break-after`` waits on the stack for the element
        # to end (see _apply_page_break_after).
        if self._tables or self._caption_depth:
            return
        self._pending_clear = _union_clear(
            self._pending_clear,
            _clear(values.get("style"), self._css_rules, tag,
                   values.get("class"), values.get("id")))
        if tag in _PAGE_BREAK_TAGS:
            if _page_break(values.get("style"), self._css_rules,
                           tag, values.get("class"),
                           values.get("id")) == "page":
                self._pending_page_break = True
            self._page_break_after_stack.append((tag, _page_break(
                values.get("style"), self._css_rules, tag,
                values.get("class"), values.get("id"),
                "after") == "page"))

    def _apply_page_break_after(self, tag) -> None:
        # An element ended (its end tag, read after the
        # handling that flushed its words): a ``break-after``
        # it or an unclosed element inside it stated is now
        # pending for the next text block. Inside a table
        # nothing was noted, so nothing applies there — the
        # table's own break applies once it has closed.
        if self._tables or self._caption_depth:
            return
        stack = self._page_break_after_stack
        for position in range(len(stack) - 1, -1, -1):
            if stack[position][0] == tag:
                break
        else:
            return
        stated = any(after for _tag, after in stack[position:])
        del stack[position:]
        if not stated:
            return
        if tag in ("aside", "nav", "header", "footer", "main"):
            # Read as inline here, so its words may sit in
            # the paragraph being built; flush them so the
            # break lands before what follows it, not on
            # the paragraph holding it.
            self._flush()
        self._pending_page_break = True

    def _implied_page_break_after(self, tag) -> None:
        # Sloppy HTML closes some elements by implication: a
        # new block ends an unclosed paragraph, a new item
        # the previous item. A ``break-after`` on an element
        # closed that way is deferred past the flush that
        # ends its words (see _flush), so it lands on the
        # block after it, not on its own last block.
        if self._tables or self._caption_depth:
            return
        if tag == "li":
            closing = {"li", "p"}
        elif tag in ("dt", "dd"):
            closing = {"dt", "dd", "p"}
        elif tag in (_BLOCK_TAGS | {
                "div", "section", "article", "ul", "ol", "dl",
                "table", "figure", "blockquote", "pre",
                "details", "summary", "hr"}):
            closing = {"p"}
        else:
            return
        transparent = {"div", "section", "article", "aside",
                       "nav", "header", "footer", "main",
                       "blockquote", "address"}
        stack = self._page_break_after_stack
        last_closing = None
        for position in range(len(stack) - 1, -1, -1):
            entry_tag = stack[position][0]
            if entry_tag in closing:
                last_closing = position
            elif entry_tag not in transparent:
                break
        if last_closing is None:
            return
        # Only through the outermost element the implication
        # closes: a container below it (the div a new
        # paragraph sits in) is still open.
        stated = any(after for _tag, after
                     in stack[last_closing:])
        del stack[last_closing:]
        if stated:
            self._deferred_page_break_after = True

    def _push_block_entry(self, tag, values: dict) -> None:
        # A container's stated alignment/direction/indent/
        # white-space/leading/inset/shading/border/language/
        # writing-mode/text-orientation/text-combine/
        # break-inside,
        # lent to the blocks inside it as a div lends its
        # own. Its
        # stated clear is pending for the first text block
        # inside it, as in the XML path, and its stated page
        # break likewise.
        self._note_clear(tag, values)
        self._block_stack.append((tag, _alignment(
            values.get("style"), values.get("align"),
            self._css_rules, tag, values.get("class"),
            values.get("id")), None, _direction(
                values.get("style"), values.get("dir"),
                self._css_rules, tag, values.get("class"),
                values.get("id")), _text_indent(
                values.get("style"), self._css_rules, tag,
                values.get("class"), values.get("id")),
            _white_space(
                values.get("style"), self._css_rules, tag,
                values.get("class"), values.get("id")),
            _line_height(
                values.get("style"), self._css_rules, tag,
                values.get("class"), values.get("id")),
            self._stated_inset(tag, values),
            self._stated_shaded(tag, values),
            self._stated_bordered(tag, values),
            self._entry_language(values),
            self._entry_writing_mode(tag, values),
            self._entry_text_orientation(tag, values),
            self._entry_text_combine(tag, values),
            self._stated_break_inside(tag, values),
            self._stated_columns(tag, values),
            self._stated_orphans_widows(tag, values),
            self._stated_align_last(tag, values)))

    def _flush(self, kind: str | None = None,
               direction: str | None = None,
               language: str | None = None,
               writing_mode: str | None = None,
               text_orientation: str | None = None,
               text_combine: str | None = None,
               break_inside: str | None = None,
               columns: str = "",
               orphans_widows: tuple | None = None,
               align_last: str | None = None) -> None:
        effective = kind or self._effective_kind()
        list_info: tuple = ()
        pending = None
        if effective == "li":
            for (tag, _align, candidate, _dir, _ind, _ws, _lh, _ins,
                    _shd, _brd, _lang, _wm, _to, _tc, _bi, _col, _ow, _al) in reversed(
                    self._block_stack):
                if tag in ("details", "summary",
                           "figure", "figcaption"):
                    break  # an item outside the group is not
                    # this item's marker to consume
                if tag == "li" and candidate is not None:
                    pending = candidate
                    break
            if pending is not None:
                list_info = (pending[0],
                             None if pending[2] else pending[1],
                             pending[3] and not pending[2],
                             pending[4] if len(pending) > 4 else "")
        paragraph = _paragraph_from_runs(
            self._buffer, effective, self._effective_align(),
            list_info,
            direction=(self._effective_direction()
                       if direction is None else direction),
            indent=self._effective_indent(),
            white_space=self._effective_white_space(),
            line_height=self._effective_line_height(),
            inset=self._effective_inset(),
            shaded=self._effective_shaded(),
            bordered=self._effective_bordered(),
            clear=self._pending_clear,
            page_break_before=self._pending_page_break,
            language=(self._effective_language()
                      if language is None else language),
            writing_mode=(self._effective_writing_mode()
                          if writing_mode is None
                          else writing_mode),
            text_orientation=(
                self._effective_text_orientation()
                if text_orientation is None
                else text_orientation),
            text_combine=(
                self._effective_text_combine()
                if text_combine is None
                else text_combine),
            break_inside=(
                self._effective_break_inside()
                if break_inside is None
                else break_inside),
            orphans_widows=(
                self._effective_orphans_widows()
                if orphans_widows is None
                else orphans_widows),
            align_last=(
                self._effective_align_last()
                if align_last is None
                else align_last))
        if paragraph is not None:
            self._pending_clear = ""
            self._pending_page_break = False
        if self._deferred_page_break_after:
            # The flush that ended an implied-closed
            # element's words: its ``break-after`` is
            # pending now, for the next text block.
            self._deferred_page_break_after = False
            self._pending_page_break = True
        if paragraph is not None and columns in _COLUMN_KINDS:
            # A caption stating its own columns keeps
            # them over its table's or a container's.
            paragraph.columns = columns
        if paragraph is not None and pending is not None:
            pending[2] = True
        self._buffer = []
        if paragraph is not None:
            self._append_block(paragraph)

    # -- tables ---------------------------------------------------
    # Sloppy HTML tables close themselves the way browsers read
    # them: a new cell closes the previous cell, a new row closes
    # the previous row, and </table> (or the chapter's end) closes
    # whatever is still open.

    def _in_cell(self) -> bool:
        return bool(self._tables) and self._tables[-1]["cell"] is not None

    def _close_cell(self, context) -> None:
        if context["cell"] is not None:
            (header, runs, colspan, rowspan, direction,
             cell_break_inside, cell_columns,
             cell_orphans_widows,
             cell_align_last) = context["cell"]
            if context["row"] is None:
                context["row"] = []
            context["row"].append(
                (header, runs, colspan, rowspan, direction,
                 cell_break_inside, cell_columns,
                 cell_orphans_widows, cell_align_last))
            context["cell"] = None

    def _flatten_target(self, context):
        outer = context["outer"]
        if outer is None:
            return None
        if outer["cell"] is not None:
            return outer["cell"][1]
        return outer["caption_runs"]

    def _emit_row(self, context) -> None:
        self._close_cell(context)
        if context["row"] is None:
            return
        cells, context["row"] = context["row"], None
        images, context["images"] = context["images"], []
        if context["flatten"]:
            target = self._flatten_target(context)
            if target is not None:
                if any(_clean_text(
                        "".join(raw for raw, _, _ in runs))
                       for _, runs, _, _, _, _, _, _, _
                       in cells):
                    if context["flattened"]:
                        target.append(("; ", None, frozenset()))
                    for position, (_, runs, _, _, _, _, _, _ow,
                                   _al) in enumerate(cells):
                        if position:
                            target.append((" | ", None, frozenset()))
                        target.extend(runs)
                    context["flattened"] = True
                if context["outer"] is not None:
                    context["outer"]["images"].extend(images)
                return
        for block in _row_blocks(
                cells, images,
                _union_break_inside(
                    _union_break_inside(
                        context.get("break_inside", ""),
                        context.get("section_break_inside", "")),
                    context.get("row_break_inside", "")),
                context.get("row_orphans_widows", ("", "")),
                context.get("row_align_last", "")):
            self._append_block(block)

    def _emit_image(self, image) -> None:
        # An image inside a cell (or a row) follows the row, as in
        # the XML path; anywhere else it splits the flow here.
        if self._tables:
            context = self._tables[-1]
            if (context["cell"] is not None
                    or context["row"] is not None
                    or context["caption_runs"] is not None):
                context["images"].append(image)
                return
        self._flush()
        self._append_block(image)

    def _emit_scene_break(self) -> None:
        # A scene break where the words around it are going:
        # inside a table cell or caption it is only a
        # separator between the words, as in the XML path — a
        # cell is one place in the grid, not a chapter — and
        # stray in a table outside any cell it states nothing;
        # anywhere else it ends the block before it and stands
        # as its own ``hr`` block.
        if self._caption_depth:
            self._buffer.append((" ", None, frozenset()))
        elif self._tables:
            context = self._tables[-1]
            if context["caption_runs"] is not None:
                context["caption_runs"].append(
                    (" ", None, frozenset()))
            elif context["cell"] is not None:
                context["cell"][1].append((" ", None, frozenset()))
            elif context["flatten"]:
                target = self._flatten_target(context)
                if target is not None:
                    target.append((" ", None, frozenset()))
            # else: stray in the table, outside any cell
        else:
            self._flush()
            self._append_block(_scene_break())

    def _new_table(self, implicit: bool = False,
                   direction: str = "", language: str = "",
                   writing_mode: str = "",
                   text_orientation: str = "",
                   text_combine: str = "",
                   break_inside: str = "",
                   columns: str = "",
                   orphans_widows: tuple = ("", ""),
                   align_last: str = ""):
        outer = self._tables[-1] if self._tables else None
        flatten = bool(outer and (outer["cell"] is not None
                                  or outer["caption_runs"] is not None))
        if not flatten:
            self._flush()
        if not direction:
            # Inherited: from the outer cell a nested table
            # sits in, else from the enclosing block/document.
            if flatten and outer["cell"] is not None:
                direction = outer["cell"][4]
            else:
                direction = self._effective_direction()
        if not language:
            # Inherited the same way, from the enclosing
            # block/document (a nested table's outer cell
            # language rides its runs already).
            language = self._effective_language()
        if not writing_mode:
            # Inherited the same way (a nested table's
            # outer cell mode rides its runs already).
            writing_mode = self._effective_writing_mode()
        if not text_orientation:
            # Inherited the same way.
            text_orientation = (
                self._effective_text_orientation())
        if not text_combine:
            # Carried the same way.
            text_combine = self._effective_text_combine()
        # A container's keep-together covers the table
        # inside it, as in the XML path; a nested table
        # flattened into a cell states none of its own.
        if not flatten:
            break_inside = _union_break_inside(
                self._effective_break_inside(), break_inside)
        # Line counts inherit into the table: from the
        # outer cell a nested table sits in, else from
        # the enclosing block/document, until the table
        # itself states its own.
        if flatten and outer["cell"] is not None:
            inherited_ow = outer["cell"][7]
        elif flatten:
            inherited_ow = outer.get(
                "orphans_widows", ("", ""))
        else:
            inherited_ow = self._effective_orphans_widows()
        orphans_widows = _merge_orphans_widows(
            inherited_ow, orphans_widows)
        # Last-line alignment inherits into the table the
        # same way, until the table itself states its own.
        if flatten and outer["cell"] is not None:
            inherited_al = outer["cell"][8]
        elif flatten:
            inherited_al = outer.get("align_last", "")
        else:
            inherited_al = self._effective_align_last()
        align_last = _resolve_align_last(
            inherited_al, align_last)
        context = {
            "row": None, "cell": None, "images": [],
            "flatten": flatten, "outer": outer if flatten else None,
            "flattened": False, "caption_runs": None,
            "implicit": implicit, "direction": direction,
            "section_direction": "", "row_direction": "",
            "caption_direction": "",
            "language": language,
            "section_language": "", "row_language": "",
            "caption_language": "", "cell_language": "",
            "writing_mode": writing_mode,
            "section_writing_mode": "",
            "row_writing_mode": "",
            "caption_writing_mode": "",
            "cell_writing_mode": "",
            "text_orientation": text_orientation,
            "section_text_orientation": "",
            "row_text_orientation": "",
            "caption_text_orientation": "",
            "cell_text_orientation": "",
            "text_combine": text_combine,
            "section_text_combine": "",
            "row_text_combine": "",
            "caption_text_combine": "",
            "cell_text_combine": "",
            "break_inside": break_inside,
            "section_break_inside": "",
            "row_break_inside": "",
            "caption_break_inside": "",
            "orphans_widows": orphans_widows,
            "section_orphans_widows": ("", ""),
            "row_orphans_widows": ("", ""),
            "align_last": align_last,
            "section_align_last": "",
            "row_align_last": "",
            "columns": columns,
            "columns_depth": len(self._block_stack),
        }
        self._tables.append(context)
        return context

    def _close_table(self) -> None:
        if not self._tables:
            return
        context = self._tables[-1]
        self._emit_row(context)
        self._tables.pop()
        if context["caption_runs"]:
            target = self._flatten_target(context)
            if target is not None:
                if _clean_text("".join(
                        raw for raw, _, _ in target)):
                    target.append(("; ", None, frozenset()))
                target.extend(context["caption_runs"])
        if context["flatten"] and context["outer"] is not None:
            context["outer"]["images"].extend(context["images"])
        else:
            for image in context["images"]:
                self._append_block(image)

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
        if discard or refused or not self._svg_visible:
            return
        # The drawing (or the raster a cover shape
        # wraps) shows with the image-rendering,
        # object-fit, object-position,
        # aspect-ratio, image-orientation, and
        # box-sizing stated
        # on it, on the ``<svg>`` around it, or
        # carried from the passage around that,
        # as in the XML path.
        svg_own = _image_rendering(
            root.get("style"), self._css_rules, "svg",
            root.get("class"), root.get("id"))
        svg_fit = _object_fit(
            root.get("style"), self._css_rules, "svg",
            root.get("class"), root.get("id"))
        svg_position = _object_position(
            root.get("style"), self._css_rules, "svg",
            root.get("class"), root.get("id"))
        svg_ratio = _aspect_ratio(
            root.get("style"), self._css_rules, "svg",
            root.get("class"), root.get("id"))
        svg_orientation = _image_orientation(
            root.get("style"), self._css_rules, "svg",
            root.get("class"), root.get("id"))
        svg_sizing = _box_sizing(
            root.get("style"), self._css_rules, "svg",
            root.get("class"), root.get("id"))
        image = _stamp_box_sizing(_stamp_image_orientation(_stamp_aspect_ratio(_stamp_object_position(
            _stamp_object_fit(
                _stamp_image_rendering(
                    _raw_inline_svg(root),
                    self._current_emphasis(), svg_own),
                self._current_emphasis(), svg_fit),
            self._current_emphasis(),
            svg_position), self._current_emphasis(), svg_ratio),
            self._current_emphasis(), svg_orientation),
            self._current_emphasis(), svg_sizing)
        if image is not None:
            self._emit_image(image)
            return
        # Cover shape (<svg><image .../></svg>): the raster it
        # points at is the picture, as in the XML path.
        for descendant in root.iter():
            if _svg_local(descendant.tag) == "image":
                raster = _stamp_box_sizing(_stamp_image_orientation(_stamp_aspect_ratio(_stamp_object_position(
                    _stamp_object_fit(
                        _stamp_image_rendering(
                            _raw_image(descendant),
                            _with_image_rendering(
                                self._current_emphasis(),
                                svg_own),
                            _image_rendering(
                                descendant.get("style"),
                                self._css_rules, "image",
                                descendant.get("class"),
                                descendant.get("id"))),
                        _with_object_fit(
                            self._current_emphasis(), svg_fit),
                        _object_fit(
                            descendant.get("style"),
                            self._css_rules, "image",
                            descendant.get("class"),
                            descendant.get("id"))),
                    _with_object_position(
                        self._current_emphasis(), svg_position),
                    _object_position(
                        descendant.get("style"),
                        self._css_rules, "image",
                        descendant.get("class"),
                        descendant.get("id"))), _with_aspect_ratio(_with_object_position(
                        self._current_emphasis(), svg_position), svg_ratio), _aspect_ratio(
                        descendant.get("style"),
                        self._css_rules, "image",
                        descendant.get("class"),
                        descendant.get("id"))),
                    _with_image_orientation(
                        self._current_emphasis(),
                        svg_orientation),
                    _image_orientation(
                        descendant.get("style"),
                        self._css_rules, "image",
                        descendant.get("class"),
                        descendant.get("id"))),
                    _with_box_sizing(
                        self._current_emphasis(),
                        svg_sizing),
                    _box_sizing(
                        descendant.get("style"),
                        self._css_rules, "image",
                        descendant.get("class"),
                        descendant.get("id")))
                if raster is not None:
                    self._emit_image(raster)

    def _table_start(self, tag, attrs=()) -> None:
        values = dict(attrs)
        stated = _direction(
            values.get("style"), values.get("dir"),
            self._css_rules, tag, values.get("class"),
            values.get("id"))
        stated_language = _attrs_language(values)
        stated_writing_mode = _writing_mode(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        stated_text_orientation = _text_orientation(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        stated_text_combine = _text_combine(
            values.get("style"), self._css_rules, tag,
            values.get("class"), values.get("id"))
        stated_break_inside = self._stated_break_inside(
            tag, values)
        stated_columns = self._stated_columns(tag, values)
        if tag in ("td", "th") and stated_columns == "span":
            # A span is not read on a cell, as in the
            # XML path.
            stated_columns = ""
        stated_orphans_widows = self._stated_orphans_widows(
            tag, values)
        stated_align_last = self._stated_align_last(
            tag, values)
        if tag == "table":
            if (self._tables and self._tables[-1]["implicit"]
                    and self._tables[-1]["row"] is None
                    and self._tables[-1]["cell"] is None):
                self._tables.pop()
            self._new_table(
                direction=stated,
                language=stated_language,
                writing_mode=stated_writing_mode,
                text_orientation=stated_text_orientation,
                text_combine=stated_text_combine,
                break_inside=stated_break_inside,
                columns=stated_columns,
                orphans_widows=stated_orphans_widows,
                align_last=stated_align_last)
            return
        if tag in ("col", "colgroup"):
            return
        if tag == "caption":
            if self._tables and self._tables[-1]["flatten"]:
                if self._tables[-1]["caption_runs"] is None:
                    self._tables[-1]["caption_runs"] = []
                self._tables[-1]["caption_direction"] = (
                    stated or self._tables[-1]["direction"])
                self._tables[-1]["caption_language"] = (
                    stated_language
                    or self._tables[-1]["language"])
                self._tables[-1]["caption_writing_mode"] = (
                    stated_writing_mode
                    or self._tables[-1]["writing_mode"])
                self._tables[-1][
                    "caption_text_orientation"] = (
                    stated_text_orientation
                    or self._tables[-1]["text_orientation"])
                self._tables[-1][
                    "caption_text_combine"] = (
                    stated_text_combine
                    or self._tables[-1]["text_combine"])
            else:
                if self._tables:
                    self._emit_row(self._tables[-1])
                self._flush()
                self._caption_depth += 1
                self._caption_direction = stated or (
                    self._tables[-1]["direction"]
                    if self._tables
                    else self._effective_direction())
                self._caption_language = stated_language or (
                    self._tables[-1]["language"]
                    if self._tables
                    else self._effective_language())
                self._caption_writing_mode = (
                    stated_writing_mode or (
                        self._tables[-1]["writing_mode"]
                        if self._tables
                        else self._effective_writing_mode()))
                self._caption_text_orientation = (
                    stated_text_orientation or (
                        self._tables[-1]["text_orientation"]
                        if self._tables
                        else self._effective_text_orientation()))
                self._caption_text_combine = (
                    stated_text_combine or (
                        self._tables[-1]["text_combine"]
                        if self._tables
                        else self._effective_text_combine()))
                self._caption_break_inside = (
                    _union_break_inside(
                        self._tables[-1].get("break_inside", "")
                        if self._tables
                        else self._effective_break_inside(),
                        stated_break_inside))
                self._caption_columns = stated_columns
                self._caption_orphans_widows = \
                    _merge_orphans_widows(
                        self._tables[-1].get(
                            "orphans_widows", ("", ""))
                        if self._tables
                        else self._effective_orphans_widows(),
                        stated_orphans_widows)
                self._caption_align_last = \
                    _resolve_align_last(
                        self._tables[-1].get(
                            "align_last", "")
                        if self._tables
                        else self._effective_align_last(),
                        stated_align_last)
            return
        if self._caption_depth or (
                self._tables
                and self._tables[-1]["caption_runs"] is not None):
            return  # rows/cells inside a caption are its words
        if tag in ("thead", "tbody", "tfoot"):
            if self._tables:
                self._emit_row(self._tables[-1])
                self._tables[-1]["section_direction"] = stated
                self._tables[-1]["section_language"] = (
                    stated_language)
                self._tables[-1]["section_writing_mode"] = (
                    stated_writing_mode)
                self._tables[-1][
                    "section_text_orientation"] = (
                    stated_text_orientation)
                self._tables[-1][
                    "section_text_combine"] = (
                    stated_text_combine)
                self._tables[-1]["section_break_inside"] = (
                    stated_break_inside)
                self._tables[-1][
                    "section_orphans_widows"] = (
                    stated_orphans_widows)
                self._tables[-1][
                    "section_align_last"] = (
                    stated_align_last)
            return
        context = (self._tables[-1] if self._tables
                   else self._new_table(implicit=True))
        if tag == "tr":
            if not context["flatten"]:
                self._flush()  # stray words before the row
            self._emit_row(context)
            context["row"] = []
            context["row_direction"] = (
                stated or context["section_direction"]
                or context["direction"])
            context["row_language"] = (
                stated_language or context["section_language"]
                or context["language"])
            context["row_writing_mode"] = (
                stated_writing_mode
                or context["section_writing_mode"]
                or context["writing_mode"])
            context["row_text_orientation"] = (
                stated_text_orientation
                or context["section_text_orientation"]
                or context["text_orientation"])
            context["row_text_combine"] = (
                stated_text_combine
                or context["section_text_combine"]
                or context["text_combine"])
            context["row_break_inside"] = stated_break_inside
            context["row_orphans_widows"] = \
                _merge_orphans_widows(
                    _merge_orphans_widows(
                        context.get("orphans_widows",
                                    ("", "")),
                        context.get(
                            "section_orphans_widows",
                            ("", ""))),
                    stated_orphans_widows)
            context["row_align_last"] = \
                _resolve_align_last(
                    _resolve_align_last(
                        context.get("align_last", ""),
                        context.get(
                            "section_align_last", "")),
                    stated_align_last)
        else:  # td / th: a new cell closes the previous one
            if context["row"] is None:
                if not context["flatten"]:
                    self._flush()
                context["row"] = []
                context["row_direction"] = (
                    context["section_direction"]
                    or context["direction"])
                context["row_language"] = (
                    context["section_language"]
                    or context["language"])
                context["row_writing_mode"] = (
                    context["section_writing_mode"]
                    or context["writing_mode"])
                context["row_text_orientation"] = (
                    context["section_text_orientation"]
                    or context["text_orientation"])
                context["row_text_combine"] = (
                    context["section_text_combine"]
                    or context["text_combine"])
                context["row_break_inside"] = ""
                context["row_orphans_widows"] = \
                    _merge_orphans_widows(
                        context.get("orphans_widows",
                                    ("", "")),
                        context.get(
                            "section_orphans_widows",
                            ("", "")))
                context["row_align_last"] = \
                    _resolve_align_last(
                        context.get("align_last", ""),
                        context.get(
                            "section_align_last", ""))
            self._close_cell(context)
            context["cell"] = [
                tag == "th", [],
                _span(values.get("colspan"), MAX_COLSPAN),
                _span(values.get("rowspan"), MAX_ROWSPAN),
                stated or context["row_direction"]
                or context["direction"],
                stated_break_inside, stated_columns,
                _merge_orphans_widows(
                    context.get("row_orphans_widows",
                                ("", "")),
                    stated_orphans_widows),
                _resolve_align_last(
                    context.get("row_align_last", ""),
                    stated_align_last)]
            context["cell_language"] = (
                stated_language or context["row_language"]
                or context["language"])
            context["cell_writing_mode"] = (
                stated_writing_mode
                or context["row_writing_mode"]
                or context["writing_mode"])
            context["cell_text_orientation"] = (
                stated_text_orientation
                or context["row_text_orientation"]
                or context["text_orientation"])
            context["cell_text_combine"] = (
                stated_text_combine
                or context["row_text_combine"]
                or context["text_combine"])

    def _table_end(self, tag) -> None:
        if tag == "table":
            self._close_table()
        elif tag == "caption":
            if (self._tables
                    and self._tables[-1]["caption_runs"] is not None):
                context = self._tables[-1]
                runs, context["caption_runs"] = (
                    context["caption_runs"], None)
                target = self._flatten_target(context)
                if target is not None and _clean_text(
                        "".join(raw for raw, _, _ in runs)):
                    if _clean_text("".join(
                            raw for raw, _, _ in target)):
                        target.append(("; ", None, frozenset()))
                    target.extend(runs)
            elif self._caption_depth:
                self._caption_depth -= 1
                # a caption stays a paragraph, in its
                # direction, language, writing mode, text
                # orientation, text combine, and
                # keep-together
                self._flush("p", self._caption_direction,
                            self._caption_language,
                            self._caption_writing_mode,
                            self._caption_text_orientation,
                            self._caption_text_combine,
                            self._caption_break_inside,
                            self._caption_columns,
                            self._caption_orphans_widows,
                            self._caption_align_last)
                self._caption_direction = ""
                self._caption_language = ""
                self._caption_writing_mode = ""
                self._caption_text_orientation = ""
                self._caption_text_combine = ""
                self._caption_break_inside = ""
                self._caption_columns = ""
                self._caption_orphans_widows = ("", "")
                self._caption_align_last = ""
        elif tag in ("thead", "tbody", "tfoot", "tr"):
            if self._tables:
                self._emit_row(self._tables[-1])
                if tag != "tr":
                    self._tables[-1]["section_direction"] = ""
                    self._tables[-1]["section_language"] = ""
                    self._tables[-1][
                        "section_writing_mode"] = ""
                    self._tables[-1][
                        "section_text_orientation"] = ""
                    self._tables[-1][
                        "section_text_combine"] = ""
                    self._tables[-1][
                        "section_break_inside"] = ""
                    self._tables[-1][
                        "section_orphans_widows"] = ("", "")
                    self._tables[-1][
                        "section_align_last"] = ""
        elif tag in ("td", "th"):
            if self._tables:
                self._close_cell(self._tables[-1])

    def _add_stylesheet(self, text: str | None) -> None:
        if text is None or self._sheet_count >= (
                MAX_STYLESHEETS_PER_CHAPTER):
            return
        self._sheet_count += 1
        order = (self._css_rules[-1].order + 1
                 if self._css_rules else 0)
        self._css_rules.extend(_parse_css_rules(text, order))
        del self._css_rules[MAX_CSS_RULES:]

    # Elements that never have content or an end tag, so a
    # hidden one hides only itself.
    _VOID_TAGS = {"area", "base", "br", "col", "embed", "hr",
                  "img", "input", "link", "meta", "source",
                  "track", "wbr"}
    # Never rendered anyway, and a stylesheet must load even
    # where it sits: these are exempt from the hidden check.
    _HIDDEN_EXEMPT = {"head", "title", "link", "style", "meta",
                      "script", "noscript", "template", "base"}

    def handle_starttag(self, tag, attrs):
        if self._hidden_stack:
            # Sloppy HTML closes some elements by implication:
            # a new item/cell/row ends a hidden unclosed one,
            # and the new element is then read on its own.
            implied = {"li": {"li"}, "p": {"p"},
                       "dt": {"dt", "dd"}, "dd": {"dt", "dd"},
                       "td": {"td", "th"}, "th": {"td", "th"},
                       "tr": {"tr", "td", "th"},
                       "thead": {"thead", "tbody", "tfoot",
                                 "tr", "td", "th"},
                       "tbody": {"thead", "tbody", "tfoot",
                                 "tr", "td", "th"},
                       "tfoot": {"thead", "tbody", "tfoot",
                                 "tr", "td", "th"}}
            if self._hidden_stack[-1] in implied.get(tag, set()):
                self._hidden_stack.pop()
            if self._hidden_stack:
                if tag not in self._VOID_TAGS:
                    self._hidden_stack.append(tag)
                return
        if tag not in self._HIDDEN_EXEMPT and not self._svg_stack:
            values = dict(attrs)
            if _is_hidden(values.get("style"), "hidden" in values,
                          self._css_rules, tag,
                          values.get("class"), values.get("id")):
                # A hidden block/list/table ends the paragraph
                # before it, as its visible form would; a
                # hidden inline element does not. Inside a
                # cell the buffer is not the cell's runs, so
                # only flush outside tables.
                if tag == "summary" and self._summary_is_label():
                    # A hidden label is still the label: a
                    # second summary is ordinary content.
                    self._details_target()["summary_seen"] = True
                if tag == "figcaption" \
                        and self._caption_is_caption():
                    # A hidden caption is still the caption:
                    # a second figcaption is ordinary
                    # content, and no caption is invented
                    # from alternative text in its place.
                    frame = self._figure_target()
                    self._flush()
                    frame["caption_seen"] = True
                    frame["caption_at"] = len(frame["blocks"])
                if not self._tables and tag in (
                        _BLOCK_TAGS | {"div", "section", "article",
                                       "ul", "ol", "dl", "table",
                                       "figure", "details",
                                       "summary"}):
                    self._flush()
                if tag not in self._VOID_TAGS:
                    self._hidden_stack.append(tag)
                return
            if (tag in _COLLAPSE_TAGS
                    and _visibility(values.get("style"),
                                    self._css_rules, tag,
                                    values.get("class"),
                                    values.get("id")) == "collapse"):
                # A collapsed row/cell/section leaves the grid
                # with its subtree, as display: none does.
                self._hidden_stack.append(tag)
                return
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
        # Sloppy HTML closes some elements by implication; a
        # new item/cell/row (or a block closing a paragraph)
        # ends the unclosed one, visibility included, so the
        # new element inherits from its real parent.
        implied = {"li": {"li", "p"}, "p": {"p"},
                   "dt": {"dt", "dd", "p"}, "dd": {"dt", "dd", "p"},
                   "td": {"td", "th", "p"}, "th": {"td", "th", "p"},
                   "tr": {"tr", "td", "th", "p"},
                   "thead": {"thead", "tbody", "tfoot", "tr",
                             "td", "th", "p"},
                   "tbody": {"thead", "tbody", "tfoot", "tr",
                             "td", "th", "p"},
                   "tfoot": {"thead", "tbody", "tfoot", "tr",
                             "td", "th", "p"}}
        closes_p = _BLOCK_TAGS | {"div", "section", "article",
                                  "ul", "ol", "dl", "table",
                                  "figure", "blockquote", "pre",
                                  "details", "summary"}
        while self._visibility_stack and (
                self._visibility_stack[-1][0]
                in implied.get(tag, set())
                or (tag in closes_p
                    and self._visibility_stack[-1][0] == "p")):
            self._visibility_stack.pop()
        if tag not in self._VOID_TAGS:
            values = dict(attrs)
            stated = ("" if tag in self._HIDDEN_EXEMPT else
                      _visibility(values.get("style"),
                                  self._css_rules, tag,
                                  values.get("class"),
                                  values.get("id")))
            self._visibility_stack.append((tag, stated))
        if (self._tables and self._tables[-1]["implicit"]
                and self._tables[-1]["row"] is None
                and self._tables[-1]["cell"] is None
                and tag not in ("tr", "td", "th", "thead", "tbody",
                                "tfoot")):
            self._tables.pop()  # the implied table is over
        if tag in ("rt", "rb", "rtc") and not self._skip_depth:
            self._pop_ruby_parts(
                ("rt", "rb") if tag == "rt"
                else ("rt", "rb", "rtc"))
        if not self._skip_depth and not self._tables:
            self._close_groups_for_implied(tag)
            self._implied_page_break_after(tag)
        if tag in ("html", "body"):
            # Kept for a direction stated there; the blocks
            # inside inherit it (see _document_direction).
            if tag == "html":
                self._html_attrs = dict(attrs)
            else:
                self._body_attrs = dict(attrs)
        elif tag == "svg":
            self._svg_visible = self._is_visible_now()
            self._svg_discard = bool(self._skip_depth)
            self._svg_refused = False
            self._svg_count = 1
            self._svg_root = self._svg_element(tag, attrs)
            self._svg_stack = [self._svg_root]
        elif tag == "a" and not self._skip_depth:
            values = dict(attrs)
            href = (values.get("href") or "").strip()
            self._link_stack.append(
                href if href and len(href) <= MAX_LINK_HREF else None)
            self._push_emphasis(tag, values)
        elif tag in ("img", "image") and not self._skip_depth:
            values = dict(attrs)
            if not self._is_visible_now(_visibility(
                    values.get("style"), self._css_rules, tag,
                    values.get("class"), values.get("id"))):
                return
            src = (values.get("src") or values.get("href")
                   or values.get("xlink:href") or "")
            if src:
                alt = values.get("alt") or values.get("title") or ""
                self._emit_image(_stamp_box_sizing(_stamp_image_orientation(_stamp_aspect_ratio(_stamp_object_position(
                    _stamp_object_fit(
                        _stamp_image_rendering(
                            EpubImage(
                                -1, src,
                                _clean_text(alt)[
                                    :MAX_IMAGE_ALT]),
                            self._current_emphasis(),
                            _image_rendering(
                                values.get("style"),
                                self._css_rules, tag,
                                values.get("class"),
                                values.get("id"))),
                        self._current_emphasis(),
                        _object_fit(
                            values.get("style"),
                            self._css_rules, tag,
                            values.get("class"),
                            values.get("id"))),
                    self._current_emphasis(),
                    _object_position(
                        values.get("style"),
                        self._css_rules, tag,
                        values.get("class"),
                        values.get("id"))), self._current_emphasis(), _aspect_ratio(
                        values.get("style"),
                        self._css_rules, tag,
                        values.get("class"),
                        values.get("id"))), self._current_emphasis(), _image_orientation(
                        values.get("style"), self._css_rules, tag,
                        values.get("class"), values.get("id"))), self._current_emphasis(), _box_sizing(
                        values.get("style"), self._css_rules, tag,
                        values.get("class"), values.get("id"))))
        elif tag == "link":
            # A linked stylesheet inside the archive, read only
            # for its alignment/position rules; the loader
            # refuses anything
            # outside the book. Met in the head, so it is in force
            # before the first block.
            values = dict(attrs)
            if ("stylesheet" in (values.get("rel") or "").lower().split()
                    and values.get("href")
                    and self._stylesheet_loader is not None):
                self._add_stylesheet(
                    self._stylesheet_loader(values["href"]))
        elif tag == "style":
            self._style_capture = []
            self._skip_depth += 1
        elif tag in _SKIP_TAGS:
            self._skip_depth += 1
        elif tag == "title":
            self._in_title = True
        elif tag == "hr" and not self._skip_depth:
            values = dict(attrs)
            if self._is_visible_now(_visibility(
                    values.get("style"), self._css_rules, tag,
                    values.get("class"), values.get("id"))):
                # The rule is shown bare; a clear it states is
                # carried to the next text block, as in the
                # XML path, and a page break it states
                # likewise (a void element has no end to
                # wait for, so before and after both carry).
                self._emit_scene_break()
                self._note_clear(tag, values)
                if self._page_break_after_stack and (
                        self._page_break_after_stack[-1][0]
                        == "hr"):
                    _tag, after = (
                        self._page_break_after_stack.pop())
                    if after:
                        self._pending_page_break = True
        elif tag == "br" and not self._skip_depth:
            values = dict(attrs)
            if self._is_visible_now(_visibility(
                    values.get("style"), self._css_rules, tag,
                    values.get("class"), values.get("id"))):
                self._add_line_break()
        elif tag in _EMPHASIS_TAGS and not self._skip_depth:
            self._push_emphasis(tag, dict(attrs))
        elif (tag in ("table", "tr", "td", "th", "caption", "thead",
                      "tbody", "tfoot", "col", "colgroup")
              and not self._skip_depth):
            if tag in ("td", "th", "tr", "caption"):
                self._emphasis_stack = []
            if tag == "table" and not self._in_cell():
                # A clear on the table itself is carried to
                # the next text block after it; a clear inside
                # the table is not read (see _note_clear).
                self._flush()
                if (self._block_stack
                        and self._block_stack[-1][0] == "p"):
                    self._block_stack.pop()
                if not self._tables:
                    self._note_clear(tag, dict(attrs))
            self._table_start(tag, attrs)
            if tag in ("td", "th", "tr", "caption"):
                # The cell/row/caption's effective direction,
                # language, writing mode, text orientation,
                # and text combine (its own, or carried
                # from the row, table, or container) ride
                # its runs, so a nested passage stating
                # the other direction, language, mode,
                # orientation, or combine switches and the
                # words after
                # it switch back. The matching end tag
                # clears the stack, as before.
                values = dict(attrs)
                self._push_emphasis(tag, values)
                direction = ""
                language = ""
                writing_mode = ""
                text_orientation = ""
                text_combine = ""
                if self._tables:
                    context = self._tables[-1]
                    if tag in ("td", "th") and context["cell"]:
                        direction = context["cell"][4]
                        language = context["cell_language"]
                        writing_mode = (
                            context["cell_writing_mode"])
                        text_orientation = (
                            context["cell_text_orientation"])
                        text_combine = (
                            context["cell_text_combine"])
                    elif tag == "tr":
                        direction = context["row_direction"]
                        language = context["row_language"]
                        writing_mode = (
                            context["row_writing_mode"])
                        text_orientation = (
                            context["row_text_orientation"])
                        text_combine = (
                            context["row_text_combine"])
                    elif tag == "caption":
                        direction = (context["caption_direction"]
                                     or self._caption_direction)
                        language = (context["caption_language"]
                                    or self._caption_language)
                        writing_mode = (
                            context["caption_writing_mode"]
                            or self._caption_writing_mode)
                        text_orientation = (
                            context[
                                "caption_text_orientation"]
                            or self._caption_text_orientation)
                        text_combine = (
                            context["caption_text_combine"]
                            or self._caption_text_combine)
                elif tag == "caption":
                    direction = self._caption_direction
                    language = self._caption_language
                    writing_mode = self._caption_writing_mode
                    text_orientation = (
                        self._caption_text_orientation)
                    text_combine = self._caption_text_combine
                if direction:
                    self._emphasis_stack.append(
                        (tag, f"dir-{direction}"))
                if language:
                    self._emphasis_stack.append(
                        (tag, f"lang:{language}"))
                if writing_mode:
                    self._emphasis_stack.append(
                        (tag, f"wm-{writing_mode}"))
                if text_orientation:
                    self._emphasis_stack.append(
                        (tag, f"to-{text_orientation}"))
                if text_combine:
                    self._emphasis_stack.append(
                        (tag, f"tc-{text_combine}"))
        elif (self._in_cell() and not self._skip_depth
              and tag in _CELL_BLOCK_TAGS):
            # A block inside a cell flattens into it, separated
            # by a space, as in the XML path; a direction it
            # states rides its words until it closes.
            self._tables[-1]["cell"][1].append(
                (" ", None, frozenset()))
            if tag in ("details", "summary"):
                self._flattened_details += 1
            if tag in ("figure", "figcaption"):
                self._flattened_figures += 1
            if tag not in ("br", "hr"):
                self._push_emphasis(tag, dict(attrs))
        elif tag in ("details", "summary") \
                and not self._skip_depth:
            values = dict(attrs)
            target = self._cell_target_runs()
            if target is not None:
                # Inside a cell or caption the section
                # flattens into it, summary then content
                # separated by spaces, as in the XML path.
                target.append((" ", None, frozenset()))
                self._flattened_details += 1
                self._push_emphasis(tag, values)
            elif self._tables:
                # Stray in a table, outside any cell: a
                # transparent container, its words handled
                # by the table logic around it.
                self._flattened_details += 1
                self._push_emphasis(tag, values)
            elif tag == "summary" and self._summary_is_label():
                # The label: words before it are content
                # already, flushed to the section; what
                # follows until </summary> is the label.
                self._flush()
                frame = self._details_target()
                del self._block_stack[frame["block_depth"]:]
                frame["summary_seen"] = True
                frame["in_summary"] = True
                frame["summary_table_depth"] = len(self._tables)
                self._push_block_entry(tag, values)
                self._push_emphasis(tag, values)
            else:
                # A section, a stray summary, or a second
                # summary (ordinary content): a container
                # lending its stated properties to the
                # blocks inside, closing an open paragraph
                # as a browser reads it.
                self._flush()
                if (self._block_stack
                        and self._block_stack[-1][0] == "p"):
                    self._block_stack.pop()
                ancestor = (self._block_stack[-1]
                            if self._block_stack else None)
                outer_columns = self._effective_columns()
                if tag in ("details", "figure") and \
                        self._stated_span(tag, values):
                    # A spanning group carries ``span``
                    # itself, as in the XML path, so the
                    # enclosing columns stay off it.
                    outer_columns = "span"
                self._push_block_entry(tag, values)
                self._push_emphasis(tag, values)
                if tag == "details":
                    depth = sum(
                        1 for frame in self._details_stack
                        if not frame["flatten"])
                    self._details_stack.append({
                        "group": "details",
                        "columns": outer_columns,
                        "break_inside":
                            self._effective_break_inside(),
                        "orphans_widows":
                            self._effective_orphans_widows(),
                        "align_last":
                            self._effective_align_last(),
                        "seq": self._next_group_seq(),
                        "is_open": "open" in values,
                        "summary_blocks": [], "blocks": [],
                        "summary_seen": False,
                        "in_summary": False,
                        "summary_table_depth": 0,
                        "ancestor": ancestor,
                        "block_depth": len(self._block_stack),
                        "list_depth": len(self._list_stack),
                        "emphasis_depth": len(
                            self._emphasis_stack),
                        "table_depth": len(self._tables),
                        "flatten": depth >= MAX_DETAILS_DEPTH,
                    })
        elif tag in ("figure", "figcaption") \
                and not self._skip_depth:
            values = dict(attrs)
            target = self._cell_target_runs()
            if target is not None:
                # Inside a cell or caption the figure
                # flattens into it, content and caption
                # separated by spaces, as in the XML path.
                target.append((" ", None, frozenset()))
                self._flattened_figures += 1
                self._push_emphasis(tag, values)
            elif self._tables:
                # Stray in a table, outside any cell: a
                # transparent container, its words handled
                # by the table logic around it.
                self._flattened_figures += 1
                self._push_emphasis(tag, values)
            elif tag == "figcaption" and self._caption_is_caption():
                # The caption: content before it is flushed
                # to the figure and its place recorded; what
                # follows until </figcaption> is the caption.
                self._flush()
                frame = self._figure_target()
                del self._block_stack[frame["block_depth"]:]
                frame["caption_seen"] = True
                frame["in_caption"] = True
                frame["caption_at"] = len(frame["blocks"])
                frame["caption_table_depth"] = len(self._tables)
                self._push_block_entry(tag, values)
                self._push_emphasis(tag, values)
            else:
                # A figure, a stray figcaption, or a second
                # figcaption (ordinary content): a container
                # lending its stated properties to the
                # blocks inside, closing an open paragraph
                # as a browser reads it.
                self._flush()
                if (self._block_stack
                        and self._block_stack[-1][0] == "p"):
                    self._block_stack.pop()
                ancestor = (self._block_stack[-1]
                            if self._block_stack else None)
                outer_columns = self._effective_columns()
                if tag in ("details", "figure") and \
                        self._stated_span(tag, values):
                    # A spanning group carries ``span``
                    # itself, as in the XML path, so the
                    # enclosing columns stay off it.
                    outer_columns = "span"
                self._push_block_entry(tag, values)
                self._push_emphasis(tag, values)
                if tag == "figure":
                    depth = sum(
                        1 for frame in self._figure_stack
                        if not frame["flatten"])
                    self._figure_stack.append({
                        "group": "figure",
                        "columns": outer_columns,
                        "break_inside":
                            self._effective_break_inside(),
                        "orphans_widows":
                            self._effective_orphans_widows(),
                        "align_last":
                            self._effective_align_last(),
                        "seq": self._next_group_seq(),
                        "caption_blocks": [], "blocks": [],
                        "caption_seen": False,
                        "in_caption": False,
                        "caption_at": 0,
                        "caption_table_depth": 0,
                        "ancestor": ancestor,
                        "block_depth": len(self._block_stack),
                        "list_depth": len(self._list_stack),
                        "emphasis_depth": len(
                            self._emphasis_stack),
                        "table_depth": len(self._tables),
                        "flatten": depth >= MAX_FIGURE_DEPTH,
                    })
        elif (self._tables and not self._skip_depth
              and tag in _BLOCK_TAGS | {"div", "section", "article",
                                         "ul", "ol", "br"}):
            pass  # stray block boundary inside a table, outside a cell
        elif tag in _BLOCK_TAGS and not self._skip_depth:
            self._emphasis_stack = []
            # A new item or paragraph closes an unclosed one of the
            # same kind, as browsers read sloppy HTML lists.
            if (tag in ("li", "p") and self._block_stack
                    and self._block_stack[-1][0] == tag) or (
                    tag in ("dt", "dd") and self._block_stack
                    and self._block_stack[-1][0] in ("dt", "dd")):
                self._flush()
                self._block_stack.pop()
            self._flush()
            if (tag != "p" and self._block_stack
                    and self._block_stack[-1][0] == "p"):
                self._block_stack.pop()
            values = dict(attrs)
            self._note_clear(tag, values)
            pending = None
            if tag == "li" and self._list_stack:
                ctx = self._list_stack[-1]
                value = None
                if ctx[0] == "ol":
                    value = _list_int(values.get("value"))
                    if value is None:
                        value = ctx[1]
                    if value is not None:
                        ctx[1] = value + ctx[2]
                pending = [ctx[0], value, False, ctx[3],
                           _list_style(
                               values.get("style"), values.get("type"),
                               self._css_rules, tag,
                               values.get("class"), values.get("id"),
                               inherited=ctx[4] if len(ctx) > 4 else "")]
                ctx[3] = False
            self._block_stack.append((tag, _alignment(
                values.get("style"), values.get("align"),
                self._css_rules, tag, values.get("class"),
                values.get("id")), pending, _direction(
                    values.get("style"), values.get("dir"),
                    self._css_rules, tag, values.get("class"),
                    values.get("id")), _text_indent(
                    values.get("style"), self._css_rules, tag,
                    values.get("class"), values.get("id")),
                _white_space(
                    values.get("style"), self._css_rules, tag,
                    values.get("class"), values.get("id")),
                _line_height(
                    values.get("style"), self._css_rules, tag,
                    values.get("class"), values.get("id")),
                self._stated_inset(tag, values),
                self._stated_shaded(tag, values),
                self._stated_bordered(tag, values),
                self._entry_language(values),
                self._entry_writing_mode(tag, values),
                self._entry_text_orientation(tag, values),
                self._entry_text_combine(tag, values),
                self._stated_break_inside(tag, values),
                self._stated_columns(tag, values),
                self._stated_orphans_widows(tag, values),
                self._stated_align_last(tag, values)))
            self._push_emphasis(tag, values)
        elif tag in ("ul", "ol") and not self._skip_depth \
                and not self._tables:
            self._flush()
            if (self._block_stack
                    and self._block_stack[-1][0] == "p"):
                self._block_stack.pop()
            values = dict(attrs)
            self._note_clear(tag, values)
            if tag == "ol":
                step = -1 if "reversed" in values else 1
                start = _list_int(values.get("start"))
                # A reversed list with no start counts down from
                # its item count, which a streaming parse cannot
                # know yet; its items carry no number and the
                # reader numbers them in order (documented limit).
                if start is None and step > 0:
                    start = 1
                self._list_stack.append(["ol", start, step, True,
                                         _list_style(
                                             values.get("style"),
                                             values.get("type"),
                                             self._css_rules, tag,
                                             values.get("class"),
                                             values.get("id")),
                                         _direction(
                                             values.get("style"),
                                             values.get("dir"),
                                             self._css_rules, tag,
                                             values.get("class"),
                                             values.get("id"))
                                         or self._effective_direction(),
                                         self._stated_inset(
                                             tag, values),
                                         self._stated_shaded(
                                             tag, values),
                                         self._stated_bordered(
                                             tag, values),
                                         _attrs_language(values)
                                         or self._effective_language(),
                                         _writing_mode(
                                             values.get("style"),
                                             self._css_rules, tag,
                                             values.get("class"),
                                             values.get("id"))
                                         or self._effective_writing_mode(),
                                         _text_orientation(
                                             values.get("style"),
                                             self._css_rules, tag,
                                             values.get("class"),
                                             values.get("id"))
                                         or self._effective_text_orientation(),
                                         _text_combine(
                                             values.get("style"),
                                             self._css_rules, tag,
                                             values.get("class"),
                                             values.get("id"))
                                         or self._effective_text_combine(),
                                         self._stated_break_inside(
                                             tag, values),
                                         self._stated_columns(
                                             tag, values),
                                         len(self._block_stack),
                                         self._stated_orphans_widows(
                                             tag, values),
                                         self._stated_align_last(
                                             tag, values),
                                         _list_style_position(
                                             values.get("style"),
                                             self._css_rules, tag,
                                             values.get("class"),
                                             values.get("id"))])
            else:
                self._list_stack.append(["ul", None, 0, True,
                                         _list_style(
                                             values.get("style"),
                                             values.get("type"),
                                             self._css_rules, tag,
                                             values.get("class"),
                                             values.get("id")),
                                         _direction(
                                             values.get("style"),
                                             values.get("dir"),
                                             self._css_rules, tag,
                                             values.get("class"),
                                             values.get("id"))
                                         or self._effective_direction(),
                                         self._stated_inset(
                                             tag, values),
                                         self._stated_shaded(
                                             tag, values),
                                         self._stated_bordered(
                                             tag, values),
                                         _attrs_language(values)
                                         or self._effective_language(),
                                         _writing_mode(
                                             values.get("style"),
                                             self._css_rules, tag,
                                             values.get("class"),
                                             values.get("id"))
                                         or self._effective_writing_mode(),
                                         _text_orientation(
                                             values.get("style"),
                                             self._css_rules, tag,
                                             values.get("class"),
                                             values.get("id"))
                                         or self._effective_text_orientation(),
                                         _text_combine(
                                             values.get("style"),
                                             self._css_rules, tag,
                                             values.get("class"),
                                             values.get("id"))
                                         or self._effective_text_combine(),
                                         self._stated_break_inside(
                                             tag, values),
                                         self._stated_columns(
                                             tag, values),
                                         len(self._block_stack),
                                         self._stated_orphans_widows(
                                             tag, values),
                                         self._stated_align_last(
                                             tag, values),
                                         _list_style_position(
                                             values.get("style"),
                                             self._css_rules, tag,
                                             values.get("class"),
                                             values.get("id"))])
        elif tag in ("div", "section", "article", "dl") \
                and not self._skip_depth:
            self._emphasis_stack = []
            # A container: flush what precedes it, then lend its
            # stated alignment and direction to the blocks
            # inside it.
            self._flush()
            if (self._block_stack
                    and self._block_stack[-1][0] == "p"):
                self._block_stack.pop()
            values = dict(attrs)
            self._note_clear(tag, values)
            self._block_stack.append((tag, _alignment(
                values.get("style"), values.get("align"),
                self._css_rules, tag, values.get("class"),
                values.get("id")), None, _direction(
                    values.get("style"), values.get("dir"),
                    self._css_rules, tag, values.get("class"),
                    values.get("id")), _text_indent(
                    values.get("style"), self._css_rules, tag,
                    values.get("class"), values.get("id")),
                _white_space(
                    values.get("style"), self._css_rules, tag,
                    values.get("class"), values.get("id")),
                _line_height(
                    values.get("style"), self._css_rules, tag,
                    values.get("class"), values.get("id")),
                self._stated_inset(tag, values),
                self._stated_shaded(tag, values),
                self._stated_bordered(tag, values),
                self._entry_language(values),
                self._entry_writing_mode(tag, values),
                self._entry_text_orientation(tag, values),
                self._entry_text_combine(tag, values),
                self._stated_break_inside(tag, values),
                self._stated_columns(tag, values),
                self._stated_orphans_widows(tag, values),
                self._stated_align_last(tag, values)))
            self._push_emphasis(tag, values)
        elif tag in ("div", "section", "article", "ul", "ol",
                     "dl"):
            self._flush()
        elif tag in ("aside", "nav", "header", "footer",
                     "main") and not self._skip_depth:
            # A block container read as inline here; a clear
            # it states is still pending for the first text
            # block inside it, as in the XML path.
            self._note_clear(tag, dict(attrs))
            self._push_emphasis(tag, dict(attrs))
        elif not self._skip_depth:
            # Any other inline element (span, code, small, …)
            # states nothing unless its class/style raises or
            # lowers it — the footnote-marker shape.
            self._push_emphasis(tag, dict(attrs))

    def handle_endtag(self, tag):
        if self._hidden_stack:
            for position in range(len(self._hidden_stack) - 1,
                                  -1, -1):
                if self._hidden_stack[position] == tag:
                    del self._hidden_stack[position:]
                    return
            # An end tag for an ancestor outside the hidden
            # subtree ends it by implication (an unclosed
            # hidden item before </ul>); fall through and read
            # that end tag normally. Any other stray end tag
            # inside the subtree is ignored.
            self._hidden_stack.clear()
            if tag not in ("ul", "ol", "div", "section",
                           "article", "dl", "table", "body",
                           "html", "details", "summary",
                           "figure", "figcaption"):
                return
        if self._svg_stack:
            wanted = _HTML_SVG_TAGS.get(tag, tag)
            for position in range(len(self._svg_stack) - 1, -1, -1):
                if self._svg_stack[position].tag == wanted:
                    del self._svg_stack[position:]
                    break
            if not self._svg_stack:
                self._finish_svg()
                for position in range(
                        len(self._visibility_stack) - 1, -1, -1):
                    if self._visibility_stack[position][0] == "svg":
                        del self._visibility_stack[position:]
                        break
            return
        for position in range(len(self._visibility_stack) - 1,
                              -1, -1):
            if self._visibility_stack[position][0] == tag:
                del self._visibility_stack[position:]
                break
        if (self._tables and self._tables[-1]["implicit"]
                and self._tables[-1]["row"] is None
                and self._tables[-1]["cell"] is None
                and tag not in ("table", "tr", "td", "th", "caption",
                                "thead", "tbody", "tfoot")):
            self._tables.pop()
        if tag == "br" and not self._skip_depth:
            # A browser reads a stray ``</br>`` as a ``<br>``.
            if self._is_visible_now():
                self._add_line_break()
        elif tag == "a":
            if self._link_stack:
                self._link_stack.pop()
            self._pop_emphasis(tag)
        elif tag in ("ruby", "rtc"):
            self._pop_ruby_parts()
            self._pop_emphasis(tag)
        elif tag in _EMPHASIS_TAGS:
            self._pop_emphasis(tag)
        elif tag == "style" and self._style_capture is not None:
            self._add_stylesheet("".join(self._style_capture))
            self._style_capture = None
            self._skip_depth = max(0, self._skip_depth - 1)
        elif tag in _SKIP_TAGS:
            self._skip_depth = max(0, self._skip_depth - 1)
        elif tag == "title":
            self._in_title = False
        elif (tag in ("table", "tr", "td", "th", "caption", "thead",
                      "tbody", "tfoot")
              and not self._skip_depth):
            if tag in ("td", "th", "tr", "caption"):
                self._emphasis_stack = []
            self._table_end(tag)
        elif (self._in_cell() and not self._skip_depth
              and tag in _CELL_BLOCK_TAGS):
            self._tables[-1]["cell"][1].append(
                (" ", None, frozenset()))
            if tag in ("details", "summary"):
                self._flattened_details = max(
                    0, self._flattened_details - 1)
            if tag in ("figure", "figcaption"):
                self._flattened_figures = max(
                    0, self._flattened_figures - 1)
            if tag not in ("br", "hr"):
                self._pop_emphasis(tag)
        elif tag in ("details", "summary") \
                and not self._skip_depth:
            if self._flattened_details:
                # Flattened inside a cell, caption, or stray
                # in a table: a separator where its words
                # went, never closing an enclosing section.
                self._flattened_details -= 1
                target = self._cell_target_runs()
                if target is not None:
                    target.append((" ", None, frozenset()))
                self._pop_emphasis(tag)
            elif tag == "summary":
                frame = self._details_target()
                if frame is not None and frame["in_summary"]:
                    # A table or nested group the label left
                    # open ends with the label.
                    while len(self._tables) > frame[
                            "summary_table_depth"]:
                        self._close_table()
                    self._close_groups_above(frame)
                    self._flush()
                    frame["in_summary"] = False
                    for position in range(
                            len(self._block_stack) - 1, -1, -1):
                        if self._block_stack[position][0] == tag:
                            del self._block_stack[position:]
                            break
                elif any(entry[0] == tag
                         for entry in self._block_stack):
                    # A stray or second summary, ordinary
                    # content: its words are a paragraph.
                    self._flush()
                    for position in range(
                            len(self._block_stack) - 1, -1, -1):
                        if self._block_stack[position][0] == tag:
                            del self._block_stack[position:]
                            break
                self._pop_emphasis(tag)
            elif self._details_stack:
                frame = self._details_stack[-1]
                # A group or table the section left open ends
                # with it; their blocks are its content.
                self._close_groups_above(frame)
                while len(self._tables) > frame["table_depth"]:
                    self._close_table()
                self._flush()
                if frame["in_summary"]:
                    self._pop_emphasis("summary")
                self._close_details_frame()
                for position in range(
                        len(self._block_stack) - 1, -1, -1):
                    if self._block_stack[position][0] == tag:
                        del self._block_stack[position:]
                        break
                self._pop_emphasis(tag)
            else:
                self._pop_emphasis(tag)
        elif tag in ("figure", "figcaption") \
                and not self._skip_depth:
            if self._flattened_figures:
                # Flattened inside a cell, caption, or stray
                # in a table: a separator where its words
                # went, never closing an enclosing figure.
                self._flattened_figures -= 1
                target = self._cell_target_runs()
                if target is not None:
                    target.append((" ", None, frozenset()))
                self._pop_emphasis(tag)
            elif tag == "figcaption":
                frame = self._figure_target()
                if frame is not None and frame["in_caption"]:
                    # A table or nested group the caption
                    # left open ends with the caption.
                    while len(self._tables) > frame[
                            "caption_table_depth"]:
                        self._close_table()
                    self._close_groups_above(frame)
                    self._flush()
                    frame["in_caption"] = False
                    for position in range(
                            len(self._block_stack) - 1, -1, -1):
                        if self._block_stack[position][0] == tag:
                            del self._block_stack[position:]
                            break
                elif any(entry[0] == tag
                         for entry in self._block_stack):
                    # A stray or second figcaption, ordinary
                    # content: its words are a paragraph.
                    self._flush()
                    for position in range(
                            len(self._block_stack) - 1, -1, -1):
                        if self._block_stack[position][0] == tag:
                            del self._block_stack[position:]
                            break
                self._pop_emphasis(tag)
            elif self._figure_stack:
                frame = self._figure_stack[-1]
                # A group or table the figure left open ends
                # with it; their blocks are its content.
                self._close_groups_above(frame)
                while len(self._tables) > frame["table_depth"]:
                    self._close_table()
                self._flush()
                if frame["in_caption"]:
                    self._pop_emphasis("figcaption")
                self._close_figure_frame()
                for position in range(
                        len(self._block_stack) - 1, -1, -1):
                    if self._block_stack[position][0] == tag:
                        del self._block_stack[position:]
                        break
                self._pop_emphasis(tag)
            else:
                self._pop_emphasis(tag)
        elif (self._tables and not self._skip_depth
              and tag in _BLOCK_TAGS | {"div", "section", "article",
                                         "ul", "ol"}):
            pass  # stray block boundary inside a table, outside a cell
        elif tag in _BLOCK_TAGS and not self._skip_depth:
            self._emphasis_stack = []
            self._flush()
            for position in range(len(self._block_stack) - 1, -1, -1):
                if self._block_stack[position][0] == tag:
                    del self._block_stack[position:]
                    break
        elif tag in ("ul", "ol") and not self._skip_depth:
            # The list ends any item it left unclosed.
            self._flush()
            for position in range(len(self._list_stack) - 1, -1, -1):
                if self._list_stack[position][0] == tag:
                    del self._list_stack[position:]
                    break
            for position in range(len(self._block_stack) - 1, -1, -1):
                if self._block_stack[position][0] == "li":
                    del self._block_stack[position:]
                    break
        elif tag in ("div", "section", "article", "dl"):
            # A definition list ends any term/description it left
            # unclosed, as a list ends its items.
            self._pop_emphasis(tag)
            self._flush()
            for position in range(len(self._block_stack) - 1, -1, -1):
                if self._block_stack[position][0] == tag:
                    del self._block_stack[position:]
                    break
        else:
            self._pop_emphasis(tag)
        if not self._skip_depth:
            self._apply_page_break_after(tag)

    def _add_line_break(self) -> None:
        """A ``<br>`` where the words around it are going: the
        author's line break inside the block, cell, or caption
        being built, under the link/emphasis around it — never
        a paragraph split, as the XML path reads it. A break
        stray in a table outside any cell states no line and is
        dropped, as stray block boundaries there are."""
        href = self._link_stack[-1] if self._link_stack else None
        emphasis = self._current_emphasis()
        if self._tables and not self._caption_depth:
            # A float inside a table is not read (see _FLOATS).
            emphasis = emphasis - _FLOAT_KINDS
        run = (_LINE_BREAK, href, emphasis)
        if self._caption_depth:
            self._buffer.append(run)
        elif self._tables:
            context = self._tables[-1]
            if context["caption_runs"] is not None:
                context["caption_runs"].append(run)
            elif context["cell"] is not None:
                context["cell"][1].append(run)
            elif context["flatten"]:
                target = self._flatten_target(context)
                if target is not None:
                    target.append(run)
            # else: stray in the table, outside any cell
        else:
            self._buffer.append(run)

    def handle_data(self, data):
        if self._style_capture is not None:
            if sum(map(len, self._style_capture)) < MAX_STYLESHEET_BYTES:
                self._style_capture.append(
                    data[:MAX_STYLESHEET_BYTES])
        elif self._svg_stack:
            if not self._svg_refused:
                current = self._svg_stack[-1]
                if len(current):
                    last = current[-1]
                    last.tail = (last.tail or "") + data
                else:
                    current.text = (current.text or "") + data
        elif self._in_title:
            self.title += data  # <title> lives inside the skipped <head>
        elif self._hidden_stack:
            pass  # words inside a hidden subtree are not read
        elif not self._is_visible_now():
            pass  # visibility: hidden words are not read
        elif not self._skip_depth:
            href = self._link_stack[-1] if self._link_stack else None
            emphasis = self._current_emphasis()
            if self._tables and not self._caption_depth:
                # A float inside a table is not read (see
                # _FLOATS).
                emphasis = emphasis - _FLOAT_KINDS
            if (self._tables and self._tables[-1]["implicit"]
                    and self._tables[-1]["row"] is None
                    and self._tables[-1]["cell"] is None):
                self._tables.pop()
            if self._caption_depth:
                self._buffer.append((data, href, emphasis))
            elif self._tables:
                context = self._tables[-1]
                if context["caption_runs"] is not None:
                    context["caption_runs"].append((data, href, emphasis))
                elif context["cell"] is not None:
                    context["cell"][1].append((data, href, emphasis))
                elif context["row"] is not None:
                    # Words in a row outside any cell become a
                    # plain cell where they sit, as in XML.
                    if data.strip():
                        context["cell"] = [
                            False, [(data, href, emphasis)], 1, 1,
                            context["row_direction"]
                            or context["direction"], ""]
                elif context["flatten"]:
                    target = self._flatten_target(context)
                    if target is not None:
                        target.append((data, href, emphasis))
                else:
                    self._buffer.append((data, href, emphasis))
            else:
                self._buffer.append((data, href, emphasis))

    def close(self):
        super().close()
        if self._style_capture is not None:
            self._add_stylesheet("".join(self._style_capture))
            self._style_capture = None
        if self._svg_stack:  # a drawing the chapter never closed
            self._svg_stack = []
            self._finish_svg()
        while self._tables:  # tables the chapter never closed
            self._close_table()
        # Groups the chapter never closed end here, an
        # unclosed summary or caption with them; one whose
        # ancestor already closed ends before the words that
        # followed it, which the flush then places outside
        # it.
        self._close_orphaned_groups()
        self._flush()
        while self._details_stack or self._figure_stack:
            self._close_top_group()


def _xml_stylesheet_rules(root, stylesheet_loader) -> list:
    """Alignment rules from the chapter's linked and embedded
    stylesheets, in document order. A linked sheet is loaded only
    through ``stylesheet_loader`` (inside the archive, bounded);
    an embedded ``<style>`` is read as text and reduced to rules
    like any sheet. Count and rule caps bound the whole chapter."""
    rules: list = []
    sheets = 0
    for element in root.iter():
        if sheets >= MAX_STYLESHEETS_PER_CHAPTER:
            break
        tag = _local_name(element.tag)
        text = None
        if tag == "link":
            rel = (element.get("rel") or "").lower().split()
            if "stylesheet" in rel and element.get("href") \
                    and stylesheet_loader is not None:
                text = stylesheet_loader(element.get("href", ""))
        elif tag == "style":
            text = "".join(element.itertext())
        if text is None:
            continue
        sheets += 1
        order = rules[-1].order + 1 if rules else 0
        rules.extend(_parse_css_rules(text, order))
        del rules[MAX_CSS_RULES:]
    return rules


def _chapter_from_bytes(data: bytes, fallback_title: str,
                        stylesheet_loader=None) -> EpubChapter:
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
        parser = _TextHTMLParser(stylesheet_loader)
        parser.feed(data.decode("utf-8", errors="replace"))
        parser.close()
        title = _clean_text(parser.title)[:MAX_CHAPTER_TITLE]
        blocks = _normalize_scene_breaks(
            _drop_title_heading(title, parser.blocks),
            chapter_edge=True)
        return EpubChapter(
            title=title or fallback_title,
            paragraphs=[b for b in blocks if isinstance(b, str)],
            images=_block_images(blocks),
            blocks=blocks,
        )
    rules = _xml_stylesheet_rules(root, stylesheet_loader)
    title = ""
    for element in root.iter():
        if (_local_name(element.tag) in _HEADING_TAGS
                and not _element_hidden(element, rules)):
            title = _clean_text(
                _visible_inline_text(element, rules))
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
    blocks = _normalize_scene_breaks(_drop_title_heading(
        title,
        _blocks_from_xml(root, rules)), chapter_edge=True)
    return EpubChapter(
        title=title or fallback_title,
        paragraphs=[b for b in blocks if isinstance(b, str)],
        images=_block_images(blocks),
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
        # Stylesheets, cached by archive path across chapters (a
        # book usually links one sheet from every chapter) under a
        # whole-book byte cap; a refused sheet is cached as refused
        # so a hostile book cannot make the reader re-read it.
        stylesheet_cache: dict = {}
        stylesheet_bytes = [0]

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
            chapter_dir = posixpath.dirname(resolved)

            def load_stylesheet(href: str,
                                chapter_dir: str = chapter_dir):
                """One linked stylesheet's text, or None: it must
                resolve inside the archive to a member that exists
                and reads as CSS (a ``.css`` name the manifest does
                not contradict, or a manifest ``text/css``), under
                per-sheet and whole-book byte caps. External and
                escaping references load nothing."""
                if not href or len(href) > MAX_LINK_HREF:
                    return None
                target = _resolve_relative(chapter_dir, href)
                if target is None or target not in name_set:
                    return None
                if target in stylesheet_cache:
                    return stylesheet_cache[target]
                declared = manifest_media.get(target, "")
                is_css_name = target.lower().endswith(".css")
                text = None
                if declared in ("", "text/css") and (
                        is_css_name or declared == "text/css"):
                    try:
                        with archive.open(target) as handle:
                            sheet = handle.read(
                                MAX_STYLESHEET_BYTES + 1)
                    except (KeyError, zipfile.BadZipFile,
                            zipfile.LargeZipFile, RuntimeError,
                            OSError, EOFError,
                            NotImplementedError):
                        sheet = None
                    if sheet is not None and len(sheet) <= (
                            MAX_STYLESHEET_BYTES) and (
                            stylesheet_bytes[0] + len(sheet)
                            <= MAX_TOTAL_STYLESHEET_BYTES):
                        stylesheet_bytes[0] += len(sheet)
                        text = sheet.decode("utf-8", errors="replace")
                stylesheet_cache[target] = text
                return text

            chapter = _chapter_from_bytes(raw, fallback,
                                          load_stylesheet)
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
            for image in _block_images(kept):
                if image_count >= MAX_IMAGES:
                    result.truncated = True
                    break
                if image.inline_svg is not None:
                    vetted_image = EpubImage(
                        image_count, "", image.alt, "image/svg+xml",
                        image.inline_svg,
                        getattr(image, "columns", ""),
                        getattr(image, "image_rendering", ""),
                        getattr(image, "object_fit", ""),
                        getattr(image,
                                "object_position", ""),
                        getattr(image,
                                "aspect_ratio", ""),
                        getattr(image,
                                "image_orientation",
                                ""),
                        getattr(image,
                                "box_sizing",
                                ""))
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
                    image_count, target, image.alt, media_type,
                    columns=getattr(image, "columns", ""),
                    image_rendering=getattr(
                        image, "image_rendering", ""),
                    object_fit=getattr(
                        image, "object_fit", ""),
                    object_position=getattr(
                        image, "object_position", ""), aspect_ratio=getattr(image, "aspect_ratio", ""),
                    image_orientation=getattr(
                        image, "image_orientation",
                        ""),
                    box_sizing=getattr(
                        image, "box_sizing",
                        ""))
                vetted.append(vetted_image)
                vetted_by_raw[id(image)] = vetted_image
                image_count += 1
            chapter.images = vetted
            chapter.blocks = _normalize_scene_breaks(
                _replace_images(kept, vetted_by_raw),
                chapter_edge=True)
            chapter.paragraphs = [
                b for b in chapter.blocks if isinstance(b, str)]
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
        # A row's segments share its cells' link runs, and a
        # link inside a ruby base or annotation, a section's
        # summary, or its folded content is vetted like any
        # other; vet each run once, whichever list reaches it
        # first, so the link cap counts it once.
        seen: set = set()
        for segment in _link_segments(chapter.blocks):
            if id(segment) in seen:
                continue
            seen.add(id(segment))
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
