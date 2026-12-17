"""The reader: browse and read your own shelf in a browser, locally.

Discovery lets shelves find each other; the reader is what a person
actually opens. It serves the node's *local* catalog — search runs on
this machine, over records this node already holds, so reading works
offline and no search server sees what you look for. TXT/MD works open
in place, EPUB works open in place as extracted plain text with the
images their chapters embed (see ``epub_text``: chapters in
spine order, markup parsed only to recover its words, image
references, and internal link targets — no scripts or layout, and
a link pointing outside the book is plain text, never
clickable; raster bytes are served only when their magic bytes
match the claimed type, and an SVG only as a sanitized rebuild), and PDF
works open
in place as the text their pages show plus the raster images each
page paints (see ``pdf_text``: page-tree order, ToUnicode-decoded,
JPEG served as-is and raw/Flate samples re-encoded as PNG, the
document outline as a contents list, and link annotations that
jump inside the book listed by target page — no layout, and a
link pointing outside the book is never clickable, its target
never kept — so a scanned PDF reads as its page
images);
anything else downloads as verified bytes for a local reader app.
Fetching from peers happens only through the network connection
the reader explicitly switches on (the Network page, off by
default — see ``network.py``): then the catalog syncs periodically
from several peers, works other shelves hold appear marked
available on the network, and clicking download fetches that one
work verified. With the network off, nothing here fetches from
peers and opening a page dials nobody.

Two trust rules shape this module:

* **Catalog metadata is untrusted.** Anyone can sign a record with a
  title full of markup, so every field is HTML-escaped, downloads are
  always attachments with ``nosniff`` (a work claiming to be a PDF but
  containing HTML must not execute in the reader's origin), and the
  pages carry a restrictive Content-Security-Policy with no scripts.
* **The reader is for this machine.** It binds loopback by default and,
  when bound to loopback, refuses requests whose ``Host`` header is
  not a loopback name — otherwise any website the operator visits
  could resolve its own hostname to 127.0.0.1 (DNS rebinding) and read
  the shelf. Binding beyond loopback is the operator's explicit
  choice and publishes every held work to whoever can reach the port;
  the CLI warns when asked to do that. Serving peers is ``serve``;
  this is for reading.
"""

from __future__ import annotations

import html
import re
import secrets
import shlex
import time
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlencode, urlparse

from .catalog import CatalogRecord, Collection
from .display import (
    ALIGNMENTS,
    LINE_SPACINGS,
    PARAGRAPH_SPACINGS,
    READING_WIDTHS,
    TEXT_SIZES,
    THEMES,
    TYPEFACES,
    DisplaySettings,
)
from .i18n import format_date, format_number, translate
from .httpserver import (
    HANDLER_TIMEOUT_SECONDS,
    BoundedThreadingHTTPServer,
    display_url,
)
from .epub_text import (
    EpubDetails,
    EpubEmphasis,
    EpubFigure,
    EpubLink,
    EpubParagraph,
    EpubRuby,
    EpubTextError,
    extract_epub_image,
    extract_epub_text,
    normalize_decoration_color,
    normalize_emphasis_color,
    normalize_emphasis_position,
    normalize_emphasis_style,
    normalize_font_variant_alternates,
    normalize_font_variant_ligatures,
    normalize_font_variant_numeric,
    normalize_font_variant_east_asian,
    normalize_font_variant_position,
    normalize_font_kerning,
    normalize_box_decoration_break,
    normalize_hyphenate_character,
    normalize_initial_letter,
    normalize_text_box_trim,
    normalize_text_box_edge,
    normalize_margin_trim,
    normalize_initial_letter_align,
    normalize_font_palette,
    normalize_overflow_anchor,
    normalize_hyphenate_limit_chars,
    normalize_hyphenate_limit_lines,
    normalize_hyphenate_limit_zone,
    normalize_font_optical_sizing,
    normalize_font_variant_emoji,
    normalize_font_synthesis,
    normalize_hanging_punctuation,
    normalize_language_tag,
    normalize_line_break,
    normalize_ruby_align,
    normalize_ruby_merge,
    normalize_ruby_overhang,
    normalize_ruby_position,
    normalize_caption_side,
    normalize_empty_cells,
    normalize_border_collapse,
    normalize_border_spacing,
    normalize_border_radius,
    normalize_box_shadow,
    normalize_text_shadow,
    normalize_filter,
    normalize_transform,
    normalize_mix_blend_mode,
    normalize_background_blend_mode,
    normalize_isolation,
    normalize_overflow,
    normalize_scroll_behavior,
    normalize_overscroll_behavior,
    normalize_scroll_snap_type,
    normalize_scroll_snap_align,
    normalize_scroll_snap_stop,
    normalize_scroll_margin,
    normalize_scroll_padding,
    normalize_scrollbar_width,
    normalize_scrollbar_color,
    normalize_scrollbar_gutter,
    normalize_cursor,
    normalize_user_select,
    normalize_touch_action,
    normalize_font_feature_settings,
    normalize_font_variation_settings,
    normalize_font_language_override,
    normalize_outline,
    normalize_outline_offset,
    normalize_list_style_position,
    normalize_table_layout,
    normalize_text_overflow,
    normalize_font_size_adjust,
    normalize_text_spacing_trim,
    normalize_text_autospace,
    normalize_unicode_bidi,
    normalize_image_rendering,
    normalize_object_fit,
    normalize_object_position,
    normalize_aspect_ratio,
    normalize_image_orientation,
    normalize_box_sizing,
    normalize_text_size_adjust,
    normalize_quotes,
    normalize_forced_color_adjust,
    normalize_print_color_adjust,
    normalize_accent_color,
    normalize_color_scheme,
    normalize_caret_color,
    normalize_max_width,
    normalize_min_width,
    normalize_width,
    normalize_max_height,
    normalize_min_height,
    normalize_height,
    normalize_margin_top,
    normalize_margin_bottom,
    normalize_padding_top,
    normalize_padding_bottom,
    normalize_direction,
    normalize_tab_size,
    normalize_text_color,
    normalize_text_justify,
    normalize_text_rendering,
    normalize_text_wrap,
    normalize_underline_offset,
    normalize_underline_position,
)
from .pdf_text import PdfTextError, extract_pdf_image, extract_pdf_text
from .identity import Identity, load_or_create_identity_file
from .metadata import (
    MetadataError,
    extract_epub_metadata,
    extract_pdf_metadata,
)
from .network import NetworkError, NetworkService
from .node import Node
from .notes import MAX_NOTE_TEXT
from .peers import literal_ip_for_host
from .reading import MAX_NOTE_LENGTH, STATUSES, ReadingState
from .starter import seed_starter
from .search import SearchFilters
from .work import IntegrityError, is_hex, is_valid_work_id, work_id_for

MAX_QUERY_LENGTH = 500
MAX_RESULTS = 100
MAX_FORM_BYTES = 8192
# A signed note is up to MAX_NOTE_TEXT characters; URL-encoding
# can triple non-ASCII bytes, so its form cap is larger.
MAX_NOTE_FORM_BYTES = 64 * 1024
# One uploaded book, whole, in memory: generous for a book
# (the largest starter classic is 16 MiB), bounded so a hostile
# or accidental giant file cannot pin the reader. Bigger works
# still enter through the CLI ``add`` on this machine.
MAX_UPLOAD_BYTES = 128 * 1024 * 1024
MAX_UPLOAD_FORM_BYTES = MAX_UPLOAD_BYTES + 1024 * 1024
# A text written in the reader: a whole novel fits, a runaway
# paste does not pin the shelf. URL-encoding can triple
# non-ASCII bytes, so the form cap is larger than the text cap;
# a text merely over the character cap still parses, so the
# writer gets their draft back with the friendly refusal.
MAX_WRITE_TEXT_CHARS = 1_000_000
MAX_WRITE_FORM_BYTES = 4 * 1024 * 1024
WRITE_LICENSES = (
    "CC BY 4.0",
    "CC BY-SA 4.0",
    "CC0 1.0 (public domain dedication)",
    "All rights reserved",
)
# In-place reading is for comfort, not bulk transfer: a huge text work
# shows its beginning and offers the verified download for the rest.
MAX_READ_CHARS = 1_000_000

_READABLE_FORMATS = {"txt", "md", "epub", "pdf"}
_CONTENT_TYPES = {
    "pdf": "application/pdf",
    "epub": "application/epub+zip",
    "txt": "text/plain; charset=utf-8",
    "md": "text/markdown; charset=utf-8",
}
_PAGE_CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; img-src 'self'; "
    "form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
)

_FAVICON_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
    '<rect width="64" height="64" rx="10" fill="#0d5c46"/>'
    '<path d="M18 12h26a4 4 0 0 1 4 4v36H22a4 4 0 0 1-4-4z" '
    'fill="#fdfcf8"/>'
    '<rect x="18" y="12" width="7" height="40" fill="#c9a227"/>'
    '<rect x="31" y="22" width="11" height="3" fill="#0d5c46"/>'
    '<rect x="31" y="29" width="11" height="3" fill="#0d5c46"/>'
    '<rect x="31" y="36" width="8" height="3" fill="#0d5c46"/>'
    "</svg>"
).encode("utf-8")

# The reader's chrome colours are CSS variables on ``body``: the
# light palette is the default, ``theme-dark`` swaps in the dark
# palette whatever the system says, ``theme-light`` keeps the
# light one, and ``theme-system`` swaps only under a dark system
# (the media query below). The dark variable values therefore
# appear twice — once per selector that can select them — while
# every rule that uses them appears once. ``color-scheme`` follows
# the chosen theme so form controls and scrollbars match; the
# forced-colours and print blocks come last and win over any theme.
_STYLE = """
body{--ink:#14231c;--paper:#f6f4ea;--link:#0d5c46;--rule:#d9e2d2;
--badge:#0d5c46;--muted:#52645a;--border:#c3d2c2;--quote-ink:#24382e;
--wash:#e9f0e2;--mark-bg:#f2df9e;--mark-ink:currentColor;
--caption:#42564a;--gold:#b08a2e;--shelf:#fffefa;--field:#ffffff;
--btn-bg:#0d5c46;--btn-ink:#ffffff;--mast:#0b3d2e;--mast-ink:#f2ecd8;
--mast-muted:#b8c9b4;color-scheme:light;
font-family:"Iowan Old Style","Palatino Linotype",Palatino,Georgia,serif;
max-width:46rem;margin:0 auto;padding:0 1.1rem 2.5rem;
line-height:1.6;color:var(--ink);background:var(--paper)}
body.theme-light{color-scheme:light}
body.theme-dark{--ink:#e9f0e6;--paper:#081a12;--link:#e6cd8f;
--rule:#27513c;--badge:#b8c9b4;--muted:#b8c9b4;--border:#27513c;
--quote-ink:#d7e4d2;--wash:#123528;--mark-bg:#6b5518;
--mark-ink:#f5efdc;--caption:#b8c9b4;--gold:#c9a959;--shelf:#0e2418;
--field:#0c2117;--btn-bg:#c9a959;--btn-ink:#081a12;--mast:#06130c;
--mast-ink:#f2ecd8;--mast-muted:#b8c9b4;color-scheme:dark}
body.theme-dark input,body.theme-dark button,body.theme-dark select,
body.theme-dark textarea{background:#0c2117;border:1px solid #27513c}
a{color:var(--link)}
.masthead{background:var(--mast);color:var(--mast-ink);
margin:0 -1.1rem 2rem;padding:1.6rem 1.1rem 1.1rem;
border-bottom:3px solid var(--gold);text-align:center}
.brand{font-size:2.1rem;letter-spacing:.02em;margin:0;line-height:1.1}
.brand a{color:var(--mast-ink);text-decoration:none}
.brand .liv{color:var(--gold);letter-spacing:.24em}
.tagline{color:var(--mast-muted);font-style:italic;
margin:.35rem 0 1.1rem;font-size:1.02rem}
nav{display:flex;flex-wrap:wrap;gap:.35rem;justify-content:center}
nav a{text-decoration:none;font-size:.92rem;letter-spacing:.02em;
color:var(--mast-ink);border:1px solid var(--gold);
border-radius:999px;padding:.55rem .95rem}
nav a:hover{background:var(--gold);color:var(--mast)}
h1{font-size:2.15rem;line-height:1.15;margin:.2rem 0 .8rem;
letter-spacing:.01em}
h2{font-size:1.35rem;letter-spacing:.01em;color:var(--link);
border-bottom:2px solid var(--gold);padding-bottom:.3rem;
margin-top:2.1rem}
h3{font-size:1.12rem;color:var(--link);margin-top:1.6rem}
footer{margin-top:3.2rem;padding-top:.9rem;text-align:center;
color:var(--muted);font-style:italic;font-size:.92rem;
border-top:1px solid var(--rule)}
body.font-sans .brand,body.font-sans h1,body.font-sans h2{
font-family:ui-sans-serif,system-ui,sans-serif}
body.text-small{font-size:.9rem}
body.text-large{font-size:1.15rem}
body.text-extra-large{font-size:1.35rem}
body.font-sans,body.font-sans pre{font-family:ui-sans-serif,system-ui,sans-serif}
body.spacing-compact{line-height:1.35}
body.spacing-relaxed{line-height:1.85}
body.width-narrow{max-width:36rem}
body.width-wide{max-width:60rem}
body.align-left article,body.align-left .sample{text-align:left}
body.align-justified article,body.align-justified .sample{
text-align:justify}
body.align-justified article pre{text-align:left}
body.para-compact article p,body.para-compact .sample{
margin-top:.35em;margin-bottom:.35em}
body.para-default article p,body.para-default .sample{
margin-top:1em;margin-bottom:1em}
body.para-relaxed article p,body.para-relaxed .sample{
margin-top:1.7em;margin-bottom:1.7em}
.work{background:var(--shelf);border:1px solid var(--rule);
border-radius:.9rem;padding:1rem 1.1rem;margin:.85rem 0;
box-shadow:0 .18rem .7rem rgba(8,26,18,.10)}
.work-card{display:flex;gap:1.05rem;align-items:flex-start}
.cover{flex:0 0 3.4rem;width:3.4rem;height:4.9rem;border-radius:.3rem;
background:var(--mast);color:var(--mast-ink);
border-left:.45rem solid var(--gold);
display:flex;align-items:center;justify-content:center;
font-size:1.35rem;letter-spacing:.05em;text-align:center}
.cover-1{background:#0d5c46}.cover-2{background:#123528}
.cover-3{background:#27513c}
.work-body{flex:1 1 auto;min-width:0}
.work-title{font-size:1.28rem;font-weight:600;line-height:1.3}
.work-title a{text-decoration:none;color:var(--ink)}
.work-title a:hover{color:var(--link);text-decoration:underline}
.work-author{color:var(--muted);margin:.15rem 0 .45rem}
.work-action{display:inline-block;margin-top:.55rem;
background:var(--btn-bg);color:var(--btn-ink);text-decoration:none;
border-radius:999px;padding:.42rem 1.15rem;font-size:.98rem}
.work-action:hover{text-decoration:underline}
.badge{font-size:.74rem;text-transform:uppercase;letter-spacing:.07em;
color:var(--badge);border:1px solid var(--badge);
border-radius:999px;padding:.12rem .6rem;white-space:nowrap}
.net-strip{background:var(--wash);border:1px solid var(--rule);
border-radius:.9rem;padding:.75rem 1rem}
.empty-shelf{background:var(--shelf);border:1px solid var(--rule);
border-radius:1rem;padding:1.3rem 1.4rem;margin:1rem 0;
box-shadow:0 .18rem .7rem rgba(8,26,18,.10)}
button.primary{font-size:1.08rem;padding:.8rem 1.7rem}
.meta{color:var(--muted);font-size:.92rem} pre{white-space:pre-wrap;word-wrap:break-word;
font-family:Georgia,serif;font-size:1.02em}
form[action="/search"]{background:var(--shelf);
border:1px solid var(--rule);border-radius:1rem;
padding:1.1rem 1.15rem;margin:1.1rem 0;
box-shadow:0 .18rem .7rem rgba(8,26,18,.08)}
.search-row{display:flex;gap:.6rem;align-items:stretch}
.search-row input[type=search]{flex:1 1 auto;width:auto;
padding:.65rem .8rem;font-size:1.05rem}
.filters{display:flex;flex-wrap:wrap;gap:.8rem 1rem;margin-top:1rem}
.filters label{display:flex;flex-direction:column;gap:.25rem;
font-size:.9rem;color:var(--muted)}
.filters input[type=text]{width:9.5rem}
.filters input[type=checkbox]{width:1.15rem;height:1.15rem}
.search-row button{flex:0 0 auto}
.filters .check{flex-direction:row;align-items:center;
color:var(--ink);font-size:.95rem;padding-top:1.35rem}
button{background:var(--btn-bg);color:var(--btn-ink);
border:1px solid var(--btn-bg);border-radius:999px;
padding:.55rem 1.35rem;letter-spacing:.02em;cursor:pointer;
font-size:1rem}
button:hover{text-decoration:underline}
input,select,textarea{background:var(--field);color:var(--ink);
border:1px solid var(--border);border-radius:.55rem;
padding:.5rem .65rem}
article{background:var(--shelf);border:1px solid var(--rule);
border-radius:1rem;padding:1.8rem 1.9rem;margin:1.1rem 0;
box-shadow:0 .2rem .8rem rgba(8,26,18,.12);font-size:1.06rem}
article>p:first-of-type::first-letter{font-size:2.7em;float:left;
line-height:.88;padding:.05em .14em 0 0;color:var(--link)}
blockquote{margin:1rem 0 1rem 1rem;padding-left:1rem;
border-left:3px solid var(--gold);color:var(--quote-ink)}
.tablewrap{overflow-x:auto;margin:1rem 0}
table{border-collapse:collapse}
th,td{border:1px solid var(--border);padding:.35rem .6rem;text-align:left;
vertical-align:top}
th{background:var(--wash)}
dt{font-weight:bold;margin-top:.6rem} dd{margin-left:1.5rem}
mark{background:var(--mark-bg);color:var(--mark-ink);padding:0 .1rem}
details{margin:1rem 0} summary{cursor:pointer}
figure{margin:1rem 0}
figcaption{color:var(--caption);font-size:.95rem;margin:.4rem 0}
code{font-family:ui-monospace,monospace;font-size:.92em;background:var(--wash);
padding:.05rem .3rem;border-radius:.25rem}
img{max-width:100%;height:auto}
input,select,textarea{font:inherit;color:inherit}
button{font:inherit;width:auto}
a:focus-visible,button:focus-visible,input:focus-visible,
select:focus-visible,textarea:focus-visible,summary:focus-visible{
outline:3px solid var(--link);outline-offset:2px}
.skip{position:absolute;left:-9999px;top:0;background:var(--paper);
color:var(--link);padding:.6rem 1rem;z-index:1}
.skip:focus{left:0}
button,input[type=search]{min-height:2.75rem}
@media (max-width:40rem){.brand{font-size:1.7rem}
.search-row{flex-direction:column}
.filters input[type=text]{width:100%;box-sizing:border-box}
article{padding:1.2rem 1.1rem}}
@media (prefers-color-scheme:dark){
body.theme-system{--ink:#e9f0e6;--paper:#081a12;--link:#e6cd8f;
--rule:#27513c;--badge:#b8c9b4;--muted:#b8c9b4;--border:#27513c;
--quote-ink:#d7e4d2;--wash:#123528;--mark-bg:#6b5518;
--mark-ink:#f5efdc;--caption:#b8c9b4;--gold:#c9a959;--shelf:#0e2418;
--field:#0c2117;--btn-bg:#c9a959;--btn-ink:#081a12;--mast:#06130c;
--mast-ink:#f2ecd8;--mast-muted:#b8c9b4;color-scheme:dark}
body.theme-system input,body.theme-system button,
body.theme-system select,body.theme-system textarea{
background:#0c2117;border:1px solid #27513c}
}
@media (forced-colors:active){
body{background:Canvas;color:CanvasText}
a{color:LinkText} mark{background:Highlight;color:HighlightText}
.badge,th,td,blockquote,.work,article,nav,footer,h1,h2,
.cover,.net-strip,.empty-shelf{
border-color:CanvasText}
.brand a,.brand .liv,.tagline,footer,h2{color:CanvasText}
.skip{background:Canvas;color:LinkText}
a:focus-visible,button:focus-visible,input:focus-visible,
select:focus-visible,textarea:focus-visible,summary:focus-visible{
outline-color:Highlight}}
@page{margin:2cm}
@media print{
:root{color-scheme:light}
body.theme-system,body.theme-light,body.theme-dark{color-scheme:light}
body,body.width-narrow,body.width-wide{max-width:none}
body{margin:0;padding:0;font-size:11pt;
color:#000;background:#fff}
body.text-small{font-size:10pt}
body.text-large{font-size:13pt}
body.text-extra-large{font-size:15pt}
*{color:#000!important;background:transparent!important;
box-shadow:none!important;text-shadow:none!important;
filter:none!important;transform:none!important;
mix-blend-mode:normal!important;
background-blend-mode:normal!important;
isolation:auto!important;
overflow:visible!important;
scroll-behavior:auto!important;
overscroll-behavior:auto!important;
scroll-snap-type:none!important;
scroll-snap-align:none!important;
scroll-snap-stop:normal!important;
scroll-margin:0!important;
scroll-padding:auto!important;
scrollbar-width:auto!important;
scrollbar-color:auto!important;
scrollbar-gutter:auto!important;
cursor:auto!important;
user-select:auto!important;
touch-action:auto!important;
font-feature-settings:normal!important;
font-variation-settings:normal!important;
font-language-override:normal!important;
font-kerning:auto!important;
box-decoration-break:slice!important;
hyphenate-character:auto!important;
initial-letter:normal!important;
text-box-trim:none!important;
text-box-edge:auto!important;
margin-trim:none!important;
initial-letter-align:auto!important;
font-palette:normal!important;
overflow-anchor:auto!important;
hyphenate-limit-chars:auto!important;
hyphenate-limit-lines:no-limit!important;
hyphenate-limit-zone:0!important}
header,footer,nav,.skip,form{display:none!important}
article,.work{border:none!important;box-shadow:none!important;
padding:0!important}
a{text-decoration:none}
mark{text-decoration:underline}
.meta,figcaption,blockquote{color:#000!important}
.work,.badge,th,td,blockquote{border-color:#999}
.tablewrap{overflow:visible}
img{max-width:100%}
figure,blockquote,tr{break-inside:avoid}
h1,h2,h3,h4,h5,h6{break-after:avoid}
p,li{orphans:3;widows:3}
}
""".strip()


def _esc(value: object) -> str:
    return html.escape(str(value), quote=True)




def _emphasized_html(escaped: str, emphasis: object,
                     suppress_language: str = "",
                     suppress_writing_mode: str = "",
                     suppress_text_orientation: str = "",
                     suppress_text_combine: str = "",
                     suppress_ruby_position: bool = False,
                     suppress_ruby_align: bool = False,
                     suppress_ruby_overhang: bool = False,
                     suppress_ruby_merge: bool = False) -> str:
    """Escaped words wrapped in the emphasis/position the book
    stated. Extraction already reduces it to a subset of
    {"em", "strong", "sub", "sup", "code", "small", "s",
    "mark", "q", "abbr", "dfn", "cite", "kbd", "var",
    "ins", "samp", "u", "overline", "upper", "lower", "capitalize",
    "small-caps", "all-small-caps", "spaced",
    "word-spaced", "large", "mono", "rtl", "ltr",
    "float-left", "float-right", "condensed",
    "expanded", "hyphens-auto", "hyphens-none",
    "overflow-wrap-break-word", "overflow-wrap-anywhere",
    "word-break-all", "word-break-keep-all",
    "decoration-double", "decoration-dotted",
    "decoration-dashed", "decoration-wavy",
    "decoration-thickness-004", "decoration-thickness-006",
    "decoration-thickness-009", "decoration-thickness-013",
    "decoration-thickness-019", "decoration-thickness-028",
    "decoration-thickness-from-font",
    "decoration-skip-ink-none",
    "writing-vertical-rl", "writing-vertical-lr",
    "writing-horizontal-tb", "orientation-upright",
    "orientation-mixed", "orientation-sideways",
    "combine-all", "combine-none", "combine-digits-2",
    "combine-digits-3", "combine-digits-4"} plus at
    most one ``lang:<tag>`` stated-language entry and at
    most one ``decoration-color:<colour>`` entry whose
    colour re-validates as canonical, and at most one
    ``decoration-underline-offset:<offset>`` entry whose
    offset re-validates as canonical and bounded, and
    at most one
    ``decoration-underline-position:<position>`` entry
    whose position re-validates as allowlisted, and
    at most one ``emphasis-style:<style>`` entry whose
    style re-validates as allowlisted, and at most one
    ``emphasis-color:<colour>`` entry whose colour
    re-validates as canonical, and at most one
    ``emphasis-position:<position>`` entry whose
    position re-validates as allowlisted, and at most
    one ``text-color:<colour>`` entry whose colour
    re-validates as canonical, and at most one
    ``numeric:<setting>`` entry whose setting
    re-validates as allowlisted, and at most one
    ``ligatures:<setting>`` entry whose setting
    re-validates as allowlisted, and at most one
    ``variant-position:<position>`` entry whose
    position re-validates as allowlisted, and at most
    one ``east-asian:<setting>`` entry whose setting
    re-validates as allowlisted, and at most one
    ``alternates:<setting>`` entry whose setting
    re-validates as allowlisted, and at most one
    ``kerning:<setting>`` entry whose setting
    re-validates as allowlisted, and at most one
    ``text-justify:<setting>`` entry whose setting
    re-validates as allowlisted, and at most one
    ``line-break:<setting>`` entry whose setting
    re-validates as allowlisted, and at most one
    ``hanging-punctuation:<tokens>`` entry whose
    setting re-validates as allowlisted, and at most
    one ``font-synthesis:<tokens>`` entry whose
    setting re-validates as allowlisted, and at
    most one ``text-wrap:<setting>`` entry whose
    setting re-validates as allowlisted, and at
    most one ``font-optical-sizing:<setting>``
    entry whose setting re-validates as
    allowlisted, and at most one
    ``font-variant-emoji:<setting>`` entry whose
    setting re-validates as allowlisted, and at
    most one ``text-rendering:<setting>`` entry
    whose setting re-validates as allowlisted, and
    at most one ``ruby-position:<position>`` entry
    whose position re-validates as allowlisted, and
    at most one ``ruby-align:<alignment>`` entry
    whose alignment re-validates as allowlisted,
    and at most one ``ruby-overhang:<value>``
    entry whose value re-validates as
    allowlisted, and at most one
    ``ruby-merge:<value>`` entry whose value
    re-validates as allowlisted, and at most
    one ``tab-size:<size>`` entry
    whose size re-validates as canonical and
    bounded, at most one
    ``caption-side:<side>`` entry whose side
    re-validates as allowlisted, and at most
    one ``empty-cells:<value>`` entry whose
    value re-validates as allowlisted, and at
    most one ``border-collapse:<value>`` entry
    whose value re-validates as allowlisted, and
    at most one ``table-layout:<value>`` entry
    whose value re-validates as allowlisted,
    and at most one
    ``border-spacing:<value>`` entry whose
    value re-validates as canonical and
    bounded, and at most one
    ``list-style-position:<value>`` entry
    whose value re-validates as allowlisted,
    and at most one
    ``text-overflow:<value>`` entry whose
    value re-validates as allowlisted, and
    at most one
    ``font-size-adjust:<value>`` entry whose
    value re-validates as canonical and
    bounded, and at most one
    ``text-spacing-trim:<value>`` entry
    whose value re-validates as
    allowlisted, and at most one
    ``text-autospace:<value>`` entry
    whose value re-validates as
    allowlisted, and at most one
    ``unicode-bidi:<value>`` entry
    whose value re-validates as
    allowlisted, and at most
    one ``image-rendering:<value>`` entry
    whose value re-validates as
    allowlisted, and at most
    one ``object-fit:<value>`` entry
    whose value re-validates as
    allowlisted, and at most
    one ``object-position:<value>``
    entry whose value re-validates as
    canonical, and at most
    one ``aspect-ratio:<value>``
    entry whose value re-validates as
    canonical, and at most
    one ``image-orientation:<value>``
    entry whose value re-validates as
    allowlisted, and at most
    one ``box-sizing:<value>``
    entry whose value re-validates as
    allowlisted, and at most
    one ``text-size-adjust:<value>``
    entry whose value re-validates as
    canonical and bounded, and at most
    one ``quotes:<value>`` entry whose
    value re-validates as allowlisted,
    and at most one
    ``forced-color-adjust:<value>``
    entry whose value re-validates as
    allowlisted, and at most one
    ``print-color-adjust:<value>``
    entry whose value re-validates as
    allowlisted, and at most one
    ``accent-color:<value>`` entry
    whose value re-validates as
    allowlisted, and at most one
    ``color-scheme:<value>`` entry
    whose value re-validates as
    allowlisted, and at most one
    ``caret-color:<value>`` entry
    whose value re-validates as
    allowlisted;
    this checks again so the tags
    are uninjectable by construction, whatever a hand-built
    segment carries. Wrapping order is fixed (position outermost
    of the pair, so a raised emphasized marker reads as one), and
    a run carrying both ``sub`` and ``sup`` — nested in the book —
    keeps both, stacked as the book nested them in effect."""
    kinds = (set(emphasis) & {"em", "strong", "sub", "sup",
                              "code", "small", "s", "mark", "q",
                              "abbr", "dfn", "cite", "kbd", "var", "ins", "samp",
                              "u", "overline",
                              "upper", "lower", "capitalize",
                              "small-caps", "all-small-caps",
                              "spaced", "word-spaced",
                              "large", "mono", "rtl", "ltr",
                              "float-left", "float-right",
                              "condensed", "expanded",
                              "hyphens-auto", "hyphens-none",
                              "overflow-wrap-break-word",
                              "overflow-wrap-anywhere",
                              "word-break-all",
                              "word-break-keep-all",
                              "decoration-double",
                              "decoration-dotted",
                              "decoration-dashed",
                              "decoration-wavy",
                              "decoration-thickness-004",
                              "decoration-thickness-006",
                              "decoration-thickness-009",
                              "decoration-thickness-013",
                              "decoration-thickness-019",
                              "decoration-thickness-028",
                              "decoration-thickness-from-font",
                              "decoration-skip-ink-none",
                              "writing-vertical-rl",
                              "writing-vertical-lr",
                              "writing-horizontal-tb",
                              "orientation-upright",
                              "orientation-mixed",
                              "orientation-sideways",
                              "combine-all", "combine-none",
                              "combine-digits-2",
                              "combine-digits-3",
                              "combine-digits-4"}
             if isinstance(emphasis, (set, frozenset, list, tuple))
             else set())
    if "em" in kinds:
        escaped = f"<em>{escaped}</em>"
    if "strong" in kinds:
        escaped = f"<strong>{escaped}</strong>"
    if "code" in kinds:
        escaped = f"<code>{escaped}</code>"
    if "small" in kinds:
        escaped = f"<small>{escaped}</small>"
    # A stated decoration style, thickness, colour,
    # skip-ink choice, underline offset, and underline
    # position are shown
    # from the fixed
    # declarations they name, on the very elements
    # carrying the lines — none of
    # ``text-decoration-style``,
    # ``text-decoration-thickness``, or
    # ``text-decoration-color`` inherits, so a wrapper
    # around a ``<u>`` would leave its line plain, at the
    # usual weight, and in the usual colour; the
    # skip-ink choice rides the same element, so the
    # line drawn there is the line that does not break
    # around descenders, the underline offset likewise,
    # so the line drawn there sits at the stated
    # distance, and the underline position likewise, so
    # it sits on the stated side of the words.
    # Extraction
    # states at most one of each; a hand-built run
    # carrying several gets the first in these fixed
    # orders (the first usable colour in sorted order).
    # No CSS text from the book reaches the page: the
    # book's stated thickness was bucketed to one of
    # these fixed steps at extraction, and its stated
    # colour is re-validated here to the canonical
    # allowlisted named colour, ``transparent``, or
    # ``#rrggbb`` hex value it names, its stated
    # offset to the canonical bounded em value it
    # names, and its stated position to the allowlisted
    # keyword or keyword pair it names — anything else
    # a hand-built run carries is never emitted.
    decoration_style = next(
        (word for word in ("double", "dotted", "dashed",
                           "wavy")
         if f"decoration-{word}" in kinds), "")
    decoration_thickness = next(
        (shown for code, shown in (
            ("004", "0.04em"), ("006", "0.06em"),
            ("009", "0.09em"), ("013", "0.13em"),
            ("019", "0.19em"), ("028", "0.28em"),
            ("from-font", "from-font"))
         if f"decoration-thickness-{code}" in kinds), "")
    decoration_colors = sorted(
        color for entry in (emphasis
                            if isinstance(
                                emphasis,
                                (set, frozenset, list, tuple))
                            else ())
        if isinstance(entry, str)
        and entry.startswith("decoration-color:")
        for color in [normalize_decoration_color(
            entry[len("decoration-color:"):])]
        if color and color != "currentcolor")
    decoration_color = (decoration_colors[0]
                        if decoration_colors else "")
    # The one skip-ink marker re-validates by exact
    # membership above: only it can produce the fixed
    # declaration, whatever else a hand-built run
    # carries.
    decoration_skip_ink = (
        "none" if "decoration-skip-ink-none" in kinds
        else "")
    underline_offsets = sorted(
        offset for entry in (emphasis
                             if isinstance(
                                 emphasis,
                                 (set, frozenset, list, tuple))
                             else ())
        if isinstance(entry, str)
        and entry.startswith(
            "decoration-underline-offset:")
        for offset in [normalize_underline_offset(
            entry[len("decoration-underline-offset:"):])]
        if offset and offset != "auto")
    underline_offset = (underline_offsets[0]
                        if underline_offsets else "")
    underline_positions = sorted(
        position for entry in (emphasis
                               if isinstance(
                                   emphasis,
                                   (set, frozenset, list,
                                    tuple))
                               else ())
        if isinstance(entry, str)
        and entry.startswith(
            "decoration-underline-position:")
        for position in [normalize_underline_position(
            entry[len(
                "decoration-underline-position:"):])]
        if position and position != "auto")
    underline_position = (underline_positions[0]
                          if underline_positions else "")
    # A stated emphasis-mark style, colour, and
    # position are shown from the fixed declarations
    # they name, on a wrapper around the run: the
    # marks are drawn beside the words themselves,
    # whatever lines the run also carries, and
    # ``text-emphasis-style``,
    # ``text-emphasis-color``, and
    # ``text-emphasis-position`` all inherit, so the
    # wrapper's marks are the run's marks. Extraction
    # states at most one of each; a hand-built run
    # carrying several gets the first usable one in
    # sorted order, re-validated here to the
    # allowlisted fill and/or shape keyword, the
    # canonical colour, and the allowlisted position
    # they name — anything else a hand-built run
    # carries is never emitted, and no CSS text from
    # the book reaches the page. A colour or position
    # stated with no marks of its own is shown the
    # same way, drawing nothing by itself, as the
    # decoration colour is.
    emphasis_styles = sorted(
        style for entry in (emphasis
                            if isinstance(
                                emphasis,
                                (set, frozenset, list,
                                 tuple))
                            else ())
        if isinstance(entry, str)
        and entry.startswith("emphasis-style:")
        for style in [normalize_emphasis_style(
            entry[len("emphasis-style:"):])]
        if style and style != "none")
    emphasis_style = (emphasis_styles[0]
                      if emphasis_styles else "")
    emphasis_colors = sorted(
        color for entry in (emphasis
                            if isinstance(
                                emphasis,
                                (set, frozenset, list,
                                 tuple))
                            else ())
        if isinstance(entry, str)
        and entry.startswith("emphasis-color:")
        for color in [normalize_emphasis_color(
            entry[len("emphasis-color:"):])]
        if color and color != "currentcolor")
    emphasis_color = (emphasis_colors[0]
                      if emphasis_colors else "")
    emphasis_positions = sorted(
        position for entry in (emphasis
                               if isinstance(
                                   emphasis,
                                   (set, frozenset, list,
                                    tuple))
                               else ())
        if isinstance(entry, str)
        and entry.startswith("emphasis-position:")
        for position in [normalize_emphasis_position(
            entry[len("emphasis-position:"):])]
        if position)
    emphasis_position = (emphasis_positions[0]
                         if emphasis_positions else "")
    line_declarations = []
    if decoration_style:
        line_declarations.append(
            f"text-decoration-style: {decoration_style}")
    if decoration_thickness:
        line_declarations.append(
            "text-decoration-thickness: "
            f"{decoration_thickness}")
    if decoration_color:
        line_declarations.append(
            f"text-decoration-color: {decoration_color}")
    if decoration_skip_ink:
        line_declarations.append(
            "text-decoration-skip-ink: "
            f"{decoration_skip_ink}")
    if underline_offset:
        line_declarations.append(
            f"text-underline-offset: {underline_offset}")
    if underline_position:
        line_declarations.append(
            "text-underline-position: "
            f"{underline_position}")
    line_style = (f' style="{"; ".join(line_declarations)}"'
                  if line_declarations else "")
    if "s" in kinds:
        escaped = f"<s{line_style}>{escaped}</s>"
    if "u" in kinds:
        escaped = f"<u{line_style}>{escaped}</u>"
    # A stated overline is shown from one fixed style, in
    # the stated decoration style, at the stated
    # thickness, in the stated colour, with the
    # stated skip-ink choice, at the stated
    # underline offset, and at the stated underline
    # position when the book states them.
    if "overline" in kinds:
        shown = (f"overline {decoration_style}"
                 if decoration_style else "overline")
        declarations = [f"text-decoration: {shown}"]
        if decoration_thickness:
            declarations.append(
                "text-decoration-thickness: "
                f"{decoration_thickness}")
        if decoration_color:
            declarations.append(
                "text-decoration-color: "
                f"{decoration_color}")
        if decoration_skip_ink:
            declarations.append(
                "text-decoration-skip-ink: "
                f"{decoration_skip_ink}")
        if underline_offset:
            declarations.append(
                f"text-underline-offset: {underline_offset}")
        if underline_position:
            declarations.append(
                "text-underline-position: "
                f"{underline_position}")
        escaped = (f'<span style="{"; ".join(declarations)}">'
                   f"{escaped}</span>")
    if line_declarations and not kinds & {"s", "u",
                                          "overline", "ins"}:
        # A style, thickness, colour, skip-ink choice,
        # underline offset, or underline position stated
        # with no line of its
        # own (the line sits on an enclosing element the
        # flat run does not carry, or on the reader's own
        # link underline): shown as the fixed declarations
        # alone, which draw nothing by themselves.
        escaped = (f'<span style="'
                   f'{"; ".join(line_declarations)}">'
                   f"{escaped}</span>")
    emphasis_declarations = []
    if emphasis_style:
        emphasis_declarations.append(
            f"text-emphasis-style: {emphasis_style}")
    if emphasis_color:
        emphasis_declarations.append(
            f"text-emphasis-color: {emphasis_color}")
    if emphasis_position:
        emphasis_declarations.append(
            "text-emphasis-position: "
            f"{emphasis_position}")
    if emphasis_declarations:
        escaped = (f'<span style="'
                   f'{"; ".join(emphasis_declarations)}">'
                   f"{escaped}</span>")
    if "mark" in kinds:
        escaped = f"<mark>{escaped}</mark>"
    if "q" in kinds:
        escaped = f"<q>{escaped}</q>"
    for word in ("abbr", "dfn", "cite", "kbd", "var", "ins",
                 "samp"):
        if word in kinds:
            # ``<ins>`` carries an underline of its own, so
            # it takes the stated decoration style,
            # thickness, colour, skip-ink choice,
            # underline offset, and underline position
            # too.
            attr = line_style if word == "ins" else ""
            escaped = f"<{word}{attr}>{escaped}</{word}>"
    # A stated text colour is shown as the one fixed
    # ``color`` declaration it names, wrapping the run
    # and whatever lines or marks it carries, so a line
    # or mark with no colour of its own is drawn in the
    # words' colour as in a browser, and a link's words
    # keep the book's stated colour inside the reader's
    # anchor, whose underline still marks them as a
    # link. Extraction states at most one; a hand-built
    # run carrying several gets the first usable one in
    # sorted order, re-validated here to the canonical
    # allowlisted named colour or ``#rrggbb`` hex value
    # it names — ``transparent`` and anything else a
    # hand-built run carries is never emitted, so no
    # CSS text from the book reaches the page and
    # stated words cannot be made invisible. The colour
    # is the book's as stated: it may contrast poorly
    # with the reader's theme, display settings are
    # unchanged, and printing still forces black.
    text_colors = sorted(
        color for entry in (emphasis
                            if isinstance(
                                emphasis,
                                (set, frozenset, list,
                                 tuple))
                            else ())
        if isinstance(entry, str)
        and entry.startswith("text-color:")
        for color in [normalize_text_color(
            entry[len("text-color:"):])]
        if color and color != "initial")
    if text_colors:
        escaped = (f'<span style="color: {text_colors[0]}">'
                   f"{escaped}</span>")
    # A stated text-transform is shown, not rewritten: the words
    # keep the author's casing in the page source (and in search)
    # and the browser shows them transformed, from a fixed style
    # per allowlisted word. Extraction states at most one; a
    # hand-built run carrying several gets the first in this
    # fixed order.
    for word, shown in (("upper", "uppercase"),
                        ("lower", "lowercase"),
                        ("capitalize", "capitalize")):
        if word in kinds:
            escaped = (f'<span style="text-transform: {shown}">'
                       f"{escaped}</span>")
            break
    # A stated small caps is shown the same way, from a fixed
    # ``font-variant-caps`` style per allowlisted word — the
    # longhand, so showing it resets nothing else. Extraction
    # states at most one; a hand-built run carrying both gets
    # the first in this fixed order.
    for word in ("small-caps", "all-small-caps"):
        if word in kinds:
            escaped = (f'<span style="font-variant-caps: {word}">'
                       f"{escaped}</span>")
            break
    # A stated numeric setting is shown the same way, as
    # the one fixed ``font-variant-numeric`` declaration
    # it names — the longhand, so showing it resets
    # nothing else, and the small caps above and the
    # figures here compose as the book stated them.
    # Extraction states at most one; a hand-built run
    # carrying several gets the first usable one in
    # sorted order, re-validated here to the allowlisted
    # keywords in canonical form — a conflicting,
    # duplicated, or hostile setting, and the ``normal``
    # reset, are never emitted, so no CSS text from the
    # book reaches the page.
    numeric_settings = sorted(
        setting for entry in (emphasis
                              if isinstance(
                                  emphasis,
                                  (set, frozenset, list,
                                   tuple))
                              else ())
        if isinstance(entry, str)
        and entry.startswith("numeric:")
        for setting in [normalize_font_variant_numeric(
            entry[len("numeric:"):])]
        if setting and setting != "normal")
    if numeric_settings:
        escaped = (
            '<span style="font-variant-numeric: '
            f'{numeric_settings[0]}">{escaped}</span>')
    # A stated ligature setting is shown the same
    # way, as the one fixed
    # ``font-variant-ligatures`` declaration it names
    # — the longhand, so showing it resets nothing
    # else, and the small caps, the figures, and the
    # letter joining compose as the book stated them.
    # Extraction states at most one; a hand-built run
    # carrying several gets the first usable one in
    # sorted order, re-validated here to the
    # allowlisted keywords in canonical form — a
    # conflicting, duplicated, or hostile setting, and
    # the ``normal`` reset, are never emitted, while
    # ``none`` (every ligature off) is emitted as
    # stated, so no CSS text from the book reaches
    # the page.
    ligature_settings = sorted(
        setting for entry in (emphasis
                              if isinstance(
                                  emphasis,
                                  (set, frozenset, list,
                                   tuple))
                              else ())
        if isinstance(entry, str)
        and entry.startswith("ligatures:")
        for setting in [
            normalize_font_variant_ligatures(
                entry[len("ligatures:"):])]
        if setting and setting != "normal")
    if ligature_settings:
        escaped = (
            '<span style="font-variant-ligatures: '
            f'{ligature_settings[0]}">{escaped}</span>')
    # A stated variant position is shown the same
    # way, as the one fixed
    # ``font-variant-position`` declaration it names
    # — the longhand, so showing it resets nothing
    # else, and the small caps, the figures, the
    # letter joining, and the position compose as the
    # book stated them. Extraction states at most
    # one; a hand-built run carrying several gets the
    # first usable one in sorted order, re-validated
    # here to the allowlisted keyword — a multiple,
    # hostile, or reset kind is never emitted, so no
    # CSS text from the book reaches the page.
    variant_positions = sorted(
        position for entry in (emphasis
                               if isinstance(
                                   emphasis,
                                   (set, frozenset, list,
                                    tuple))
                               else ())
        if isinstance(entry, str)
        and entry.startswith("variant-position:")
        for position in [
            normalize_font_variant_position(
                entry[len("variant-position:"):])]
        if position and position != "normal")
    if variant_positions:
        escaped = (
            '<span style="font-variant-position: '
            f'{variant_positions[0]}">{escaped}</span>')
    # A stated east-asian setting is shown the same
    # way, as the one fixed
    # ``font-variant-east-asian`` declaration it names
    # — the longhand, so showing it resets nothing
    # else, and the small caps, the figures, the
    # letter joining, the position, and the East
    # Asian forms compose as the book stated them.
    # Extraction states at most one; a hand-built run
    # carrying several gets the first usable one in
    # sorted order, re-validated here to the
    # allowlisted keywords in canonical form — a
    # conflicting, duplicated, hostile, or reset
    # setting is never emitted, so no CSS text from
    # the book reaches the page.
    east_asian_settings = sorted(
        setting for entry in (emphasis
                              if isinstance(
                                  emphasis,
                                  (set, frozenset, list,
                                   tuple))
                              else ())
        if isinstance(entry, str)
        and entry.startswith("east-asian:")
        for setting in [
            normalize_font_variant_east_asian(
                entry[len("east-asian:"):])]
        if setting and setting != "normal")
    if east_asian_settings:
        escaped = (
            '<span style="font-variant-east-asian: '
            f'{east_asian_settings[0]}">{escaped}</span>')
    # A stated alternates setting is shown the same
    # way, as the one fixed
    # ``font-variant-alternates`` declaration it
    # names — the longhand, so showing it resets
    # nothing else, and the small caps, the figures,
    # the letter joining, the position, the East
    # Asian forms, and the alternate forms compose
    # as the book stated them. Extraction states at
    # most one; a hand-built run carrying several
    # gets the first usable one in sorted order,
    # re-validated here to ``historical-forms`` or
    # the allowlisted functions with strictly
    # bounded identifier names in canonical form —
    # a conflicting, duplicated, hostile, or reset
    # setting is never emitted, so no CSS text from
    # the book reaches the page.
    alternates_settings = sorted(
        setting for entry in (emphasis
                              if isinstance(
                                  emphasis,
                                  (set, frozenset, list,
                                   tuple))
                              else ())
        if isinstance(entry, str)
        and entry.startswith("alternates:")
        for setting in [
            normalize_font_variant_alternates(
                entry[len("alternates:"):])]
        if setting and setting != "normal")
    if alternates_settings:
        escaped = (
            '<span style="font-variant-alternates: '
            f'{alternates_settings[0]}">{escaped}</span>')
    # A stated kerning setting is shown the same
    # way, as the one fixed ``font-kerning``
    # declaration it names, and the small caps, the
    # figures, the letter joining, the position, the
    # East Asian forms, the alternate forms, and the
    # letter-pair spacing compose as the book stated
    # them. Extraction states at most one; a
    # hand-built run carrying several gets the first
    # usable one in sorted order, re-validated here
    # to the allowlisted keyword — a multiple,
    # hostile, or reset kind is never emitted, while
    # ``none`` (kerning stated off) is emitted as
    # stated, so no CSS text from the book reaches
    # the page.
    kerning_settings = sorted(
        setting for entry in (emphasis
                              if isinstance(
                                  emphasis,
                                  (set, frozenset, list,
                                   tuple))
                              else ())
        if isinstance(entry, str)
        and entry.startswith("kerning:")
        for setting in [
            normalize_font_kerning(
                entry[len("kerning:"):])]
        if setting and setting != "auto")
    if kerning_settings:
        escaped = (
            '<span style="font-kerning: '
            f'{kerning_settings[0]}">{escaped}</span>')
    # A stated text-justify setting is shown the
    # same way, as the one fixed ``text-justify``
    # declaration it names, and the small caps, the
    # figures, the letter joining, the position, the
    # East Asian forms, the alternate forms, the
    # letter-pair spacing, and the justified-line
    # spreading compose as the book stated them.
    # Extraction states at most one; a hand-built
    # run carrying several gets the first usable one
    # in sorted order, re-validated here to the
    # allowlisted keyword — a multiple, hostile, or
    # reset kind is never emitted, while ``none``
    # (spreading stated off) is emitted as stated,
    # so no CSS text from the book reaches the page.
    justify_settings = sorted(
        setting for entry in (emphasis
                              if isinstance(
                                  emphasis,
                                  (set, frozenset, list,
                                   tuple))
                              else ())
        if isinstance(entry, str)
        and entry.startswith("text-justify:")
        for setting in [
            normalize_text_justify(
                entry[len("text-justify:"):])]
        if setting and setting != "auto")
    if justify_settings:
        escaped = (
            '<span style="text-justify: '
            f'{justify_settings[0]}">{escaped}</span>')
    # A stated line-break setting is shown the
    # same way, as the one fixed ``line-break``
    # declaration it names, and the small caps, the
    # figures, the letter joining, the position, the
    # East Asian forms, the alternate forms, the
    # letter-pair spacing, the justified-line
    # spreading, and the CJK line breaking compose
    # as the book stated them. Extraction states at
    # most one; a hand-built run carrying several
    # gets the first usable one in sorted order,
    # re-validated here to the allowlisted keyword
    # — a multiple, hostile, or reset kind is never
    # emitted, while ``normal`` (the usual rules
    # stated against an enclosing loose or strict
    # passage) is emitted as stated, so no CSS text
    # from the book reaches the page.
    breaking_settings = sorted(
        setting for entry in (emphasis
                              if isinstance(
                                  emphasis,
                                  (set, frozenset, list,
                                   tuple))
                              else ())
        if isinstance(entry, str)
        and entry.startswith("line-break:")
        for setting in [
            normalize_line_break(
                entry[len("line-break:"):])]
        if setting and setting != "auto")
    if breaking_settings:
        escaped = (
            '<span style="line-break: '
            f'{breaking_settings[0]}">{escaped}</span>')
    # A stated hanging-punctuation setting is shown
    # the same way, as the one fixed
    # ``hanging-punctuation`` declaration it names,
    # and the small caps, the figures, the letter
    # joining, the position, the East Asian forms,
    # the alternate forms, the letter-pair spacing,
    # the justified-line spreading, the CJK line
    # breaking, and the hanging punctuation compose
    # as the book stated them. Extraction states at
    # most one; a hand-built run carrying several
    # gets the first usable one in sorted order,
    # re-validated here to the allowlisted
    # combination in canonical order — a conflicting,
    # duplicated, hostile, or reset kind is never
    # emitted, so no CSS text from the book reaches
    # the page.
    hanging_settings = sorted(
        setting for entry in (emphasis
                              if isinstance(
                                  emphasis,
                                  (set, frozenset, list,
                                   tuple))
                              else ())
        if isinstance(entry, str)
        and entry.startswith("hanging-punctuation:")
        for setting in [
            normalize_hanging_punctuation(
                entry[len("hanging-punctuation:"):])]
        if setting and setting != "none")
    if hanging_settings:
        escaped = (
            '<span style="hanging-punctuation: '
            f'{hanging_settings[0]}">{escaped}</span>')
    # A stated font-synthesis setting is shown the
    # same way, as the one fixed ``font-synthesis``
    # declaration it names, and the small caps, the
    # figures, the letter joining, the position, the
    # East Asian forms, the alternate forms, the
    # letter-pair spacing, the justified-line
    # spreading, the CJK line breaking, the hanging
    # punctuation, and the faked-face permission
    # compose as the book stated them. Extraction
    # states at most one; a hand-built run carrying
    # several gets the first usable one in sorted
    # order, re-validated here to the allowlisted
    # combination in canonical order — a
    # conflicting, duplicated, hostile, or reset
    # kind is never emitted, while ``none`` (every
    # fake forbidden) is emitted as stated, so no
    # CSS text from the book reaches the page.
    synthesis_settings = sorted(
        setting for entry in (emphasis
                              if isinstance(
                                  emphasis,
                                  (set, frozenset, list,
                                   tuple))
                              else ())
        if isinstance(entry, str)
        and entry.startswith("font-synthesis:")
        for setting in [
            normalize_font_synthesis(
                entry[len("font-synthesis:"):])]
        if setting and setting != "weight style")
    if synthesis_settings:
        escaped = (
            '<span style="font-synthesis: '
            f'{synthesis_settings[0]}">{escaped}</span>')
    # A stated text-wrap setting is shown the
    # same way, as the fixed declaration(s) it
    # names — the one ``text-wrap`` declaration
    # for ``nowrap``/``balance``/``pretty``/
    # ``stable``, the two longhand declarations
    # for a no-wrap mode carrying a stated style
    # under it — and the small caps, the
    # figures, the letter joining, the
    # position, the East Asian forms, the
    # alternate forms, the letter-pair spacing,
    # the justified-line spreading, the CJK line
    # breaking, the hanging punctuation, the
    # faked-face permission, and the line wrapping
    # compose as the book stated them. Extraction
    # states at most one; a hand-built run
    # carrying several gets the first usable one
    # in sorted order, re-validated here to the
    # one allowlisted setting — a combined,
    # duplicated, hostile, or reset kind is never
    # emitted, so no CSS text from the book
    # reaches the page.
    wrap_settings = sorted(
        setting for entry in (emphasis
                              if isinstance(
                                  emphasis,
                                  (set, frozenset, list,
                                   tuple))
                              else ())
        if isinstance(entry, str)
        and entry.startswith("text-wrap:")
        for setting in [
            normalize_text_wrap(
                entry[len("text-wrap:"):])]
        if setting and setting != "wrap")
    if wrap_settings:
        setting = wrap_settings[0]
        if setting.startswith("nowrap-"):
            declaration = (
                "text-wrap-mode: nowrap; "
                "text-wrap-style: "
                f"{setting[len('nowrap-'):]}")
        else:
            declaration = f"text-wrap: {setting}"
        escaped = (
            f'<span style="{declaration}">'
            f"{escaped}</span>")
    # A stated font-optical-sizing setting is
    # shown the same way, as the one fixed
    # ``font-optical-sizing`` declaration it
    # names, and the small caps, the figures, the
    # letter joining, the position, the East
    # Asian forms, the alternate forms, the
    # letter-pair spacing, the justified-line
    # spreading, the CJK line breaking, the
    # hanging punctuation, the faked-face
    # permission, the line wrapping, and the
    # size-adjusted glyph shapes compose as the
    # book stated them. Extraction states at most
    # one; a hand-built run carrying several gets
    # the first usable one in sorted order,
    # re-validated here to the allowlisted
    # keyword — a multiple or hostile kind is
    # never emitted, while ``auto`` and ``none``
    # are each emitted as stated (``initial``
    # stating ``auto`` again), so no CSS text
    # from the book reaches the page.
    optical_settings = sorted(
        setting for entry in (emphasis
                              if isinstance(
                                  emphasis,
                                  (set, frozenset, list,
                                   tuple))
                              else ())
        if isinstance(entry, str)
        and entry.startswith("font-optical-sizing:")
        for setting in [
            normalize_font_optical_sizing(
                entry[len("font-optical-sizing:"):])]
        if setting)
    if optical_settings:
        escaped = (
            '<span style="font-optical-sizing: '
            f'{optical_settings[0]}">{escaped}</span>')
    # A stated font-variant-emoji setting is
    # shown the same way, as the one fixed
    # ``font-variant-emoji`` declaration it names,
    # and the small caps, the figures, the letter
    # joining, the position, the East Asian
    # forms, the alternate forms, the letter-pair
    # spacing, the justified-line spreading, the
    # CJK line breaking, the hanging punctuation,
    # the faked-face permission, the line
    # wrapping, the size-adjusted glyph shapes,
    # and the text-or-emoji presentation compose
    # as the book stated them. Extraction states
    # at most one; a hand-built run carrying
    # several gets the first usable one in sorted
    # order, re-validated here to the allowlisted
    # keyword — a multiple or hostile kind is
    # never emitted, while ``normal``, ``text``,
    # ``emoji``, and ``unicode`` are each emitted
    # as stated (``initial`` stating ``normal``
    # again), so no CSS text from the book reaches
    # the page.
    emoji_settings = sorted(
        setting for entry in (emphasis
                              if isinstance(
                                  emphasis,
                                  (set, frozenset, list,
                                   tuple))
                              else ())
        if isinstance(entry, str)
        and entry.startswith("font-variant-emoji:")
        for setting in [
            normalize_font_variant_emoji(
                entry[len("font-variant-emoji:"):])]
        if setting)
    if emoji_settings:
        escaped = (
            '<span style="font-variant-emoji: '
            f'{emoji_settings[0]}">{escaped}</span>')
    # A stated text-rendering setting is shown
    # the same way, as the one fixed
    # ``text-rendering`` declaration it names, and
    # the small caps, the figures, the letter
    # joining, the position, the East Asian
    # forms, the alternate forms, the letter-pair
    # spacing, the justified-line spreading, the
    # CJK line breaking, the hanging punctuation,
    # the faked-face permission, the line
    # wrapping, the size-adjusted glyph shapes,
    # the text-or-emoji presentation, and the
    # speed-or-legibility hint compose as the
    # book stated them. Extraction states at most
    # one; a hand-built run carrying several gets
    # the first usable one in sorted order,
    # re-validated here to the allowlisted
    # keyword in canonical camelCase however it
    # was cased — a multiple or hostile kind is
    # never emitted, while ``auto`` (the explicit
    # reset), ``optimizeSpeed``,
    # ``optimizeLegibility``, and
    # ``geometricPrecision`` are each emitted as
    # stated, so no CSS text from the book
    # reaches the page.
    rendering_settings = sorted(
        setting for entry in (emphasis
                              if isinstance(
                                  emphasis,
                                  (set, frozenset, list,
                                   tuple))
                              else ())
        if isinstance(entry, str)
        and entry.startswith("text-rendering:")
        for setting in [
            normalize_text_rendering(
                entry[len("text-rendering:"):])]
        if setting)
    if rendering_settings:
        escaped = (
            '<span style="text-rendering: '
            f'{rendering_settings[0]}">{escaped}</span>')
    # A stated ruby position is shown the same
    # way, as the one fixed ``ruby-position``
    # declaration it names, and the small caps,
    # the figures, the letter joining, the
    # position, the East Asian forms, the
    # alternate forms, the letter-pair spacing,
    # the justified-line spreading, the CJK line
    # breaking, the hanging punctuation, the
    # faked-face permission, the line wrapping,
    # the size-adjusted glyph shapes, the
    # text-or-emoji presentation, the
    # speed-or-legibility hint, and the ruby
    # annotation's place compose as the book
    # stated them. Extraction states at most one;
    # a hand-built run carrying several gets the
    # first usable one in sorted order,
    # re-validated here to the allowlisted
    # keyword or keyword pair in canonical order
    # however it was ordered or cased — a
    # multiple or hostile kind is never emitted,
    # while ``under``, ``inter-character``, and
    # each ``over``/``under`` plus
    # ``left``/``right`` pair are emitted as
    # stated; ``over`` alone is the initial
    # position and needs no declaration, so a
    # forged ``over``/``initial`` marker emits
    # nothing either, and no CSS text from the
    # book reaches the page. Inside a rebuilt
    # ruby group the declaration rides the
    # ``<ruby>`` element itself instead (see
    # ``_segments_html``), where it places the
    # annotation, so the parts suppress theirs.
    if not suppress_ruby_position:
        ruby_settings = sorted(
            setting for entry in (emphasis
                                  if isinstance(
                                      emphasis,
                                      (set, frozenset, list,
                                       tuple))
                                  else ())
            if isinstance(entry, str)
            and entry.startswith("ruby-position:")
            for setting in [
                normalize_ruby_position(
                    entry[len("ruby-position:"):])]
            if setting and setting != "over")
        if ruby_settings:
            escaped = (
                '<span style="ruby-position: '
                f'{ruby_settings[0]}">{escaped}</span>')
    # A stated ruby alignment is shown the same
    # way, as the one fixed ``ruby-align``
    # declaration it names, composing with the
    # ruby position and every other stated
    # setting as the book stated them.
    # Extraction states at most one; a hand-built
    # run carrying several gets the first usable
    # one in sorted order, re-validated here to
    # the allowlisted keyword however it was
    # cased — a multiple or hostile kind is never
    # emitted, while ``start``, ``center``, and
    # ``space-between`` are emitted as stated;
    # ``space-around`` is the initial alignment
    # and needs no declaration, so a forged
    # ``space-around``/``initial`` marker emits
    # nothing either, and no CSS text from the
    # book reaches the page. Inside a rebuilt
    # ruby group the declaration rides the
    # ``<ruby>`` element itself instead (see
    # ``_segments_html``), where it spreads the
    # annotation, so the parts suppress theirs.
    if not suppress_ruby_align:
        ruby_align_settings = sorted(
            setting for entry in (emphasis
                                  if isinstance(
                                      emphasis,
                                      (set, frozenset, list,
                                       tuple))
                                  else ())
            if isinstance(entry, str)
            and entry.startswith("ruby-align:")
            for setting in [
                normalize_ruby_align(
                    entry[len("ruby-align:"):])]
            if setting and setting != "space-around")
        if ruby_align_settings:
            escaped = (
                '<span style="ruby-align: '
                f'{ruby_align_settings[0]}">'
                f'{escaped}</span>')
    # A stated ruby overhang is shown the same
    # way, as the one fixed ``ruby-overhang``
    # declaration it names, composing with the
    # ruby position, the ruby alignment, and
    # every other stated setting as the book
    # stated them. Extraction states at most
    # one; a hand-built run carrying several
    # gets the first usable one in sorted
    # order, re-validated here to the
    # allowlisted keyword however it was cased
    # — a multiple or hostile kind is never
    # emitted, while ``none`` is emitted as
    # stated; ``auto`` is the initial value and
    # needs no declaration, so a forged
    # ``auto``/``initial`` marker emits nothing
    # either, and no CSS text from the book
    # reaches the page. Inside a rebuilt ruby
    # group the declaration rides the
    # ``<ruby>`` element itself instead (see
    # ``_segments_html``), where it bounds the
    # annotation, so the parts suppress theirs.
    if not suppress_ruby_overhang:
        ruby_overhang_settings = sorted(
            setting for entry in (emphasis
                                  if isinstance(
                                      emphasis,
                                      (set, frozenset, list,
                                       tuple))
                                  else ())
            if isinstance(entry, str)
            and entry.startswith("ruby-overhang:")
            for setting in [
                normalize_ruby_overhang(
                    entry[len("ruby-overhang:"):])]
            if setting and setting != "auto")
        if ruby_overhang_settings:
            escaped = (
                '<span style="ruby-overhang: '
                f'{ruby_overhang_settings[0]}">'
                f'{escaped}</span>')
    # A stated ruby merge is shown the same
    # way, as the one fixed ``ruby-merge``
    # declaration it names, composing with the
    # ruby position, the ruby alignment, the
    # ruby overhang, and every other stated
    # setting as the book stated them.
    # Extraction states at most one; a
    # hand-built run carrying several gets the
    # first usable one in sorted order,
    # re-validated here to the allowlisted
    # keyword however it was cased — a
    # multiple or hostile kind is never
    # emitted, while ``separate``/``collapse``
    # are emitted as stated; ``auto`` is the
    # initial value and needs no declaration,
    # so a forged ``auto``/``initial`` marker
    # emits nothing either, and no CSS text
    # from the book reaches the page. Inside a
    # rebuilt ruby group the declaration rides
    # the ``<ruby>`` element itself instead
    # (see ``_segments_html``), where it
    # groups the annotation, so the parts
    # suppress theirs.
    if not suppress_ruby_merge:
        ruby_merge_settings = sorted(
            setting for entry in (emphasis
                                  if isinstance(
                                      emphasis,
                                      (set, frozenset, list,
                                       tuple))
                                  else ())
            if isinstance(entry, str)
            and entry.startswith("ruby-merge:")
            for setting in [
                normalize_ruby_merge(
                    entry[len("ruby-merge:"):])]
            if setting and setting != "auto")
        if ruby_merge_settings:
            escaped = (
                '<span style="ruby-merge: '
                f'{ruby_merge_settings[0]}">'
                f'{escaped}</span>')
    # A stated tab size is shown the same way,
    # as the one fixed ``tab-size`` declaration
    # it names, composing with every other stated
    # setting as the book stated them. Extraction
    # states at most one; a hand-built run
    # carrying several gets the first usable one
    # in sorted order, re-validated here to the
    # canonical bounded number/length however it
    # was cased — a multiple or hostile kind is
    # never emitted, while each bounded size is
    # emitted as stated; ``8`` is the initial
    # size and needs no declaration, so a forged
    # ``8``/``normal``/``initial`` marker emits
    # nothing either, and no CSS text from the
    # book reaches the page. It only widens or
    # narrows tab characters the words carry.
    tab_size_settings = sorted(
        setting for entry in (emphasis
                              if isinstance(
                                  emphasis,
                                  (set, frozenset, list,
                                   tuple))
                              else ())
        if isinstance(entry, str)
        and entry.startswith("tab-size:")
        for setting in [
            normalize_tab_size(
                entry[len("tab-size:"):])]
        if setting and setting != "8")
    if tab_size_settings:
        escaped = (
            '<span style="tab-size: '
            f'{tab_size_settings[0]}">'
            f'{escaped}</span>')
    # A stated caption side is shown the same
    # way, as the one fixed ``caption-side``
    # declaration it names, composing with every
    # other stated setting as the book stated
    # them. Extraction states at most one; a
    # hand-built run carrying several gets the
    # first usable one in sorted order,
    # re-validated here to the allowlisted side
    # however it was cased — a multiple or
    # hostile kind is never emitted; ``top`` is
    # the initial side and needs no declaration,
    # so a forged ``top``/``initial`` marker
    # emits nothing either, and no CSS text from
    # the book reaches the page. It only places a
    # table caption the book states; this reader
    # rebuilds a caption as a paragraph outside
    # the table grid, so the declaration does
    # not move it in the current layout.
    caption_side_settings = sorted(
        setting for entry in (emphasis
                              if isinstance(
                                  emphasis,
                                  (set, frozenset, list,
                                   tuple))
                              else ())
        if isinstance(entry, str)
        and entry.startswith("caption-side:")
        for setting in [
            normalize_caption_side(
                entry[len("caption-side:"):])]
        if setting and setting != "top")
    if caption_side_settings:
        escaped = (
            '<span style="caption-side: '
            f'{caption_side_settings[0]}">'
            f'{escaped}</span>')
    # A stated empty-cells value is shown the
    # same way, as the one fixed ``empty-cells``
    # declaration it names, composing with every
    # other stated setting as the book stated
    # them. Extraction states at most one; a
    # hand-built run carrying several gets the
    # first usable one in sorted order,
    # re-validated here to the allowlisted value
    # however it was cased — a multiple or
    # hostile kind is never emitted; ``show`` is
    # the initial value and needs no declaration,
    # so a forged ``show``/``initial`` marker
    # emits nothing either, and no CSS text from
    # the book reaches the page. It only governs
    # empty table cells the book states; an
    # empty cell carries no run of words for it
    # to ride on, so the declaration does not
    # hide any cell's borders or background in
    # the current layout.
    empty_cells_settings = sorted(
        setting for entry in (emphasis
                              if isinstance(
                                  emphasis,
                                  (set, frozenset, list,
                                   tuple))
                              else ())
        if isinstance(entry, str)
        and entry.startswith("empty-cells:")
        for setting in [
            normalize_empty_cells(
                entry[len("empty-cells:"):])]
        if setting and setting != "show")
    if empty_cells_settings:
        escaped = (
            '<span style="empty-cells: '
            f'{empty_cells_settings[0]}">'
            f'{escaped}</span>')
    # A stated border-collapse value is shown
    # the same way, as the one fixed
    # ``border-collapse`` declaration it names,
    # composing with every other stated setting
    # as the book stated them. Extraction
    # states at most one; a hand-built run
    # carrying several gets the first usable
    # one in sorted order, re-validated here to
    # the allowlisted value however it was
    # cased — a multiple or hostile kind is
    # never emitted; ``separate`` is the
    # initial value and needs no declaration,
    # so a forged ``separate``/``initial``
    # marker emits nothing either, and no CSS
    # text from the book reaches the page. It
    # only governs table cell borders the book
    # states; this reader's own table layout
    # collapses borders by default and the
    # declaration rides on the run's span, so a
    # stated ``separate`` does not separate the
    # table's borders in the current layout.
    border_collapse_settings = sorted(
        setting for entry in (emphasis
                              if isinstance(
                                  emphasis,
                                  (set, frozenset, list,
                                   tuple))
                              else ())
        if isinstance(entry, str)
        and entry.startswith("border-collapse:")
        for setting in [
            normalize_border_collapse(
                entry[len("border-collapse:"):])]
        if setting and setting != "separate")
    if border_collapse_settings:
        escaped = (
            '<span style="border-collapse: '
            f'{border_collapse_settings[0]}">'
            f'{escaped}</span>')
    # A stated table-layout value is shown the
    # same way, as the one fixed
    # ``table-layout`` declaration it names,
    # composing with every other stated setting
    # as the book stated them. Extraction
    # states at most one; a hand-built run
    # carrying several gets the first usable
    # one in sorted order, re-validated here to
    # the allowlisted value however it was
    # cased — a multiple or hostile kind is
    # never emitted; ``auto`` is the initial
    # value and needs no declaration, so a
    # forged ``auto``/``initial`` marker emits
    # nothing either, and no CSS text from the
    # book reaches the page. This reader
    # rebuilds tables in its own grid and the
    # declaration rides on the run's span, so a
    # stated ``fixed`` only governs column
    # sizing where the browser applies it to
    # the rebuilt table, and does not by
    # itself size that table's columns in the
    # current layout.
    table_layout_settings = sorted(
        setting for entry in (emphasis
                              if isinstance(
                                  emphasis,
                                  (set, frozenset, list,
                                   tuple))
                              else ())
        if isinstance(entry, str)
        and entry.startswith("table-layout:")
        for setting in [
            normalize_table_layout(
                entry[len("table-layout:"):])]
        if setting and setting != "auto")
    if table_layout_settings:
        escaped = (
            '<span style="table-layout: '
            f'{table_layout_settings[0]}">'
            f'{escaped}</span>')
    # A stated border spacing is shown the
    # same way, as the one fixed
    # ``border-spacing`` declaration it names,
    # composing with every other stated
    # setting as the book stated them.
    # Extraction states at most one; a
    # hand-built run carrying several gets
    # the first usable one in sorted order,
    # re-validated here to the canonical
    # bounded length or pair however it was
    # cased — a multiple or hostile kind is
    # never emitted; ``0`` is the initial
    # value and needs no declaration, so a
    # forged ``0``/``initial`` marker emits
    # nothing either, and no CSS text from
    # the book reaches the page. It only
    # spaces table cell borders the book
    # states; this reader rebuilds tables
    # with ``border-collapse: collapse`` by
    # default, where spacing has no effect,
    # and the declaration rides on the run's
    # span, so it does not space the rebuilt
    # table's cells in the current layout.
    border_spacing_settings = sorted(
        setting for entry in (emphasis
                              if isinstance(
                                  emphasis,
                                  (set, frozenset, list,
                                   tuple))
                              else ())
        if isinstance(entry, str)
        and entry.startswith("border-spacing:")
        for setting in [
            normalize_border_spacing(
                entry[len("border-spacing:"):])]
        if setting and setting != "0")
    if border_spacing_settings:
        escaped = (
            '<span style="border-spacing: '
            f'{border_spacing_settings[0]}">'
            f'{escaped}</span>')
    # A stated list-style-position value is
    # shown the same way, as the one fixed
    # ``list-style-position:inside``
    # declaration — the only value that can
    # ride — composing with every other
    # stated setting as the book stated them.
    # Extraction states at most one; a
    # hand-built run carrying several gets the
    # first usable one in sorted order,
    # re-validated here to the allowlisted
    # value however it was cased — a multiple
    # or hostile kind is never emitted;
    # ``outside`` is the initial value and
    # needs no declaration, so a forged
    # ``outside``/``initial`` marker emits
    # nothing either, and no CSS text from the
    # book reaches the page. It only positions
    # a marker the book states; this reader
    # rebuilds lists in its own markup and the
    # declaration rides on the run's span, so
    # it may not move the rebuilt marker in
    # the current layout.
    list_style_position_settings = sorted(
        setting for entry in (emphasis
                              if isinstance(
                                  emphasis,
                                  (set, frozenset, list,
                                   tuple))
                              else ())
        if isinstance(entry, str)
        and entry.startswith("list-style-position:")
        for setting in [
            normalize_list_style_position(
                entry[len("list-style-position:"):])]
        if setting and setting != "outside")
    if list_style_position_settings:
        escaped = (
            '<span style="list-style-position:inside">'
            f'{escaped}</span>')
    # A stated text-overflow value is shown
    # the same way, as the one fixed
    # ``text-overflow:ellipsis`` declaration
    # — the only value that can ride —
    # composing with every other stated
    # setting as the book stated them.
    # Extraction states at most one; a
    # hand-built run carrying several gets
    # the first usable one in sorted order,
    # re-validated here to the allowlisted
    # value however it was cased — a
    # multiple, quoted-string, or hostile
    # kind is never emitted, so the book's
    # own truncation string never reaches
    # the page; ``clip`` is the initial
    # value and needs no declaration, so a
    # forged ``clip``/``initial`` marker
    # emits nothing either, and no CSS text
    # from the book reaches the page. The
    # value only has visual effect when
    # content overflows a non-wrapping box,
    # which this reader's rebuilt wrapping
    # layout generally does not produce, so
    # it may not visibly truncate anything;
    # no truncation is invented.
    text_overflow_settings = sorted(
        setting for entry in (emphasis
                              if isinstance(
                                  emphasis,
                                  (set, frozenset, list,
                                   tuple))
                              else ())
        if isinstance(entry, str)
        and entry.startswith("text-overflow:")
        for setting in [
            normalize_text_overflow(
                entry[len("text-overflow:"):])]
        if setting and setting != "clip")
    if text_overflow_settings:
        escaped = (
            '<span style="text-overflow:ellipsis">'
            f'{escaped}</span>')
    # A stated font-size-adjust value is
    # shown the same way, as the one fixed
    # ``font-size-adjust`` declaration it
    # names, composing with every other
    # stated setting as the book stated
    # them. Extraction states at most one;
    # a hand-built run carrying several gets
    # the first usable one in sorted order,
    # re-validated here to the canonical
    # bounded number (0 to 2) or
    # ``from-font`` however it was cased or
    # padded — a multiple, metric-named, or
    # hostile kind is never emitted, while
    # each bounded value is emitted as
    # stated; ``none`` is the initial value
    # and needs no declaration, so a forged
    # ``none``/``initial`` marker emits
    # nothing either, and no CSS text from
    # the book reaches the page. It only
    # scales a fallback font the browser
    # substitutes, so where the browser
    # lacks support for it (``from-font`` is
    # the newer value) or the stated ratio
    # already matches the font in use, it
    # changes nothing shown; no font is
    # invented or kept.
    font_size_adjust_settings = sorted(
        setting for entry in (emphasis
                              if isinstance(
                                  emphasis,
                                  (set, frozenset, list,
                                   tuple))
                              else ())
        if isinstance(entry, str)
        and entry.startswith("font-size-adjust:")
        for setting in [
            normalize_font_size_adjust(
                entry[len("font-size-adjust:"):])]
        if setting and setting != "none")
    if font_size_adjust_settings:
        escaped = (
            '<span style="font-size-adjust: '
            f'{font_size_adjust_settings[0]}">'
            f'{escaped}</span>')
    # A stated text-spacing-trim value is
    # shown the same way, as the one fixed
    # ``text-spacing-trim`` declaration it
    # names, composing with every other
    # stated setting as the book stated
    # them. Extraction states at most one;
    # a hand-built run carrying several gets
    # the first usable one in sorted order,
    # re-validated here to the one
    # allowlisted keyword, lowercase
    # however it was cased or padded — a
    # multiple or hostile kind is never
    # emitted, while each allowlisted value
    # is emitted as stated; ``normal`` is
    # the initial value and rides as
    # stated, so a forged ``initial``
    # marker emits that same ``normal``,
    # and no CSS text from the book reaches
    # the page. It only governs the spacing
    # around CJK fullwidth punctuation, so
    # elsewhere — and in a browser without
    # support for the property — it changes
    # nothing shown.
    text_spacing_trim_settings = sorted(
        setting for entry in (emphasis
                              if isinstance(
                                  emphasis,
                                  (set, frozenset, list,
                                   tuple))
                              else ())
        if isinstance(entry, str)
        and entry.startswith("text-spacing-trim:")
        for setting in [
            normalize_text_spacing_trim(
                entry[len("text-spacing-trim:"):])]
        if setting)
    if text_spacing_trim_settings:
        escaped = (
            '<span style="text-spacing-trim: '
            f'{text_spacing_trim_settings[0]}">'
            f'{escaped}</span>')
    # A stated text-autospace value is
    # shown the same way, as the one fixed
    # ``text-autospace`` declaration it
    # names, composing with every other
    # stated setting as the book stated
    # them. Extraction states at most one;
    # a hand-built run carrying several gets
    # the first usable one in sorted order,
    # re-validated here to ``no-autospace``
    # or the allowlisted tokens in
    # canonical order, lowercase however
    # they were ordered, cased, or padded
    # — a token twice, ``normal`` or
    # ``no-autospace`` beside another
    # token, and a hostile kind are never
    # emitted, while each allowlisted
    # value is emitted as stated;
    # ``normal`` is the initial value and
    # needs no declaration, so a forged
    # ``normal``/``initial`` marker emits
    # nothing either, and no CSS text from
    # the book reaches the page. It only
    # governs the spacing between CJK
    # ideographs and neighbouring Latin
    # letters, digits, or punctuation, so
    # elsewhere — and in a browser without
    # support for the property — it
    # changes nothing shown.
    text_autospace_settings = sorted(
        setting for entry in (emphasis
                              if isinstance(
                                  emphasis,
                                  (set, frozenset, list,
                                   tuple))
                              else ())
        if isinstance(entry, str)
        and entry.startswith("text-autospace:")
        for setting in [
            normalize_text_autospace(
                entry[len("text-autospace:"):])]
        if setting and setting != "normal")
    if text_autospace_settings:
        escaped = (
            '<span style="text-autospace: '
            f'{text_autospace_settings[0]}">'
            f'{escaped}</span>')
    # A stated unicode-bidi value is
    # shown the same way, as the one fixed
    # ``unicode-bidi`` declaration it
    # names, composing with every other
    # stated setting as the book stated
    # them. Extraction states at most one;
    # a hand-built run carrying several gets
    # the first usable one in sorted order,
    # re-validated here to one allowlisted
    # keyword, lowercase however it was
    # cased or padded — a keyword beside
    # another, a keyword twice, and a
    # hostile kind are never emitted,
    # while each allowlisted value is
    # emitted as stated; ``normal`` is
    # the initial value and needs no
    # declaration, so a forged
    # ``normal``/``initial``/``unset``
    # marker emits nothing either, and no
    # CSS text from the book reaches the
    # page. It only governs the
    # bidirectional ordering of
    # mixed-direction text, so in
    # single-direction text it changes
    # nothing shown.
    unicode_bidi_settings = sorted(
        setting for entry in (emphasis
                              if isinstance(
                                  emphasis,
                                  (set, frozenset, list,
                                   tuple))
                              else ())
        if isinstance(entry, str)
        and entry.startswith("unicode-bidi:")
        for setting in [
            normalize_unicode_bidi(
                entry[len("unicode-bidi:"):])]
        if setting and setting != "normal")
    if unicode_bidi_settings:
        escaped = (
            '<span style="unicode-bidi: '
            f'{unicode_bidi_settings[0]}">'
            f'{escaped}</span>')
    # A stated image-rendering value is
    # shown the same way, as the one fixed
    # ``image-rendering`` declaration it
    # names, composing with every other
    # stated setting as the book stated
    # them. Extraction states at most one;
    # a hand-built run carrying several gets
    # the first usable one in sorted order,
    # re-validated here to one allowlisted
    # keyword, lowercase however it was
    # cased or padded — a keyword beside
    # another, a keyword twice, and a
    # hostile kind are never emitted,
    # while each allowlisted value is
    # emitted as stated, ``auto`` — the
    # initial value a stated ``initial``
    # also states — included, and no CSS
    # text from the book reaches the
    # page. The declaration on the run
    # carries the inherited value; where
    # it takes effect is the image
    # itself, stamped at extraction and
    # emitted on the ``<img>`` (see
    # ``_image_style``). It only governs
    # how the browser scales images the
    # reader already renders — no image
    # is invented or upscaled here — so
    # at an image's own size it changes
    # nothing shown.
    image_rendering_settings = sorted(
        setting for entry in (emphasis
                              if isinstance(
                                  emphasis,
                                  (set, frozenset, list,
                                   tuple))
                              else ())
        if isinstance(entry, str)
        and entry.startswith("image-rendering:")
        for setting in [
            normalize_image_rendering(
                entry[len("image-rendering:"):])]
        if setting)
    if image_rendering_settings:
        escaped = (
            '<span style="image-rendering: '
            f'{image_rendering_settings[0]}">'
            f'{escaped}</span>')
    # A stated object-fit value is shown
    # the same way, as the one fixed
    # ``object-fit`` declaration it names,
    # composing with every other stated
    # setting as the book stated them.
    # Extraction states at most one; a
    # hand-built run carrying several gets
    # the first usable one in sorted order,
    # re-validated here to one allowlisted
    # keyword, lowercase however it was
    # cased or padded — a keyword beside
    # another, a keyword twice, and a
    # hostile kind are never emitted,
    # while each allowlisted value is
    # emitted as stated, ``fill`` — the
    # initial value a stated ``initial``
    # also states — included, and no CSS
    # text from the book reaches the page.
    # The declaration on the run carries
    # the value stated for the passage;
    # where it takes effect is the image
    # itself, stamped at extraction and
    # emitted on the ``<img>`` (see
    # ``_image_style``). It only governs
    # how the browser fits images the
    # reader already renders into their
    # box — no image is invented or
    # cropped here — so where the box
    # follows the image's own size and
    # shape it changes nothing shown.
    object_fit_settings = sorted(
        setting for entry in (emphasis
                              if isinstance(
                                  emphasis,
                                  (set, frozenset, list,
                                   tuple))
                              else ())
        if isinstance(entry, str)
        and entry.startswith("object-fit:")
        for setting in [
            normalize_object_fit(
                entry[len("object-fit:"):])]
        if setting)
    if object_fit_settings:
        escaped = (
            '<span style="object-fit: '
            f'{object_fit_settings[0]}">'
            f'{escaped}</span>')
    # A stated object-position value is
    # shown the same way, as the one
    # fixed ``object-position``
    # declaration it names, composing
    # with every other stated setting as
    # the book stated them. Extraction
    # states at most one; a hand-built
    # run carrying several gets the
    # first usable one in sorted order,
    # re-validated here to its canonical
    # form, lowercase however it was
    # cased or padded — lengths, the
    # offset forms, a keyword twice or
    # beside its opposite, and a hostile
    # kind are never emitted, while each
    # canonical placing is emitted as
    # stated, ``50% 50%`` — the initial
    # value a stated ``initial`` also
    # states — included, and no CSS
    # text from the book reaches the
    # page. The declaration on the run
    # carries the value stated for the
    # passage; where it takes effect is
    # the image itself, stamped at
    # extraction and emitted on the
    # ``<img>`` (see ``_image_style``).
    # It only governs where the browser
    # places images the reader already
    # renders inside their box — it
    # matters when ``object-fit`` crops
    # or letterboxes, and no image is
    # invented or cropped here — so at
    # an image's natural size it may
    # change nothing shown.
    object_position_settings = sorted(
        setting for entry in (emphasis
                              if isinstance(
                                  emphasis,
                                  (set, frozenset, list,
                                   tuple))
                              else ())
        if isinstance(entry, str)
        and entry.startswith("object-position:")
        for setting in [
            normalize_object_position(
                entry[len("object-position:"):])]
        if setting)
    if object_position_settings:
        escaped = (
            '<span style="object-position: '
            f'{object_position_settings[0]}">'
            f'{escaped}</span>')
    # A stated aspect-ratio value is
    # shown the same way, as the one
    # fixed ``aspect-ratio``
    # declaration it names, composing
    # with every other stated setting as
    # the book stated them. Extraction
    # states at most one; a hand-built
    # run carrying several gets the
    # first usable one in sorted order,
    # re-validated here to its canonical
    # form, lowercase however it was
    # cased or padded — a ratio stated
    # twice, ``auto`` twice or beside
    # anything but one ratio, a zero,
    # negative, or out-of-bounds side or
    # quotient, and a hostile kind are
    # never emitted, while each
    # canonical shape is emitted as
    # stated, ``auto`` — the initial
    # value a stated ``initial`` also
    # states — included, and no CSS
    # text from the book reaches the
    # page. The declaration on the run
    # carries the value stated for the
    # passage; where it takes effect is
    # the image itself, stamped at
    # extraction and emitted on the
    # ``<img>`` (see ``_image_style``).
    # It only governs the shape of the
    # box of images and passages the
    # reader already renders — no image
    # is invented or resized here, and
    # the container box itself is not
    # recreated — so where the box
    # follows the image's own size and
    # shape it may change nothing shown.
    aspect_ratio_settings = sorted(
        setting for entry in (emphasis
                              if isinstance(
                                  emphasis,
                                  (set, frozenset, list,
                                   tuple))
                              else ())
        if isinstance(entry, str)
        and entry.startswith("aspect-ratio:")
        for setting in [
            normalize_aspect_ratio(
                entry[len("aspect-ratio:"):])]
        if setting)
    if aspect_ratio_settings:
        escaped = (
            '<span style="aspect-ratio: '
            f'{aspect_ratio_settings[0]}">'
            f'{escaped}</span>')
    # A stated image-orientation value
    # is shown the same way, as the
    # one fixed ``image-orientation``
    # declaration it names, composing
    # with every other stated setting
    # as the book stated them.
    # Extraction states at most one; a
    # hand-built run carrying several
    # gets the first usable one in
    # sorted order, re-validated here
    # to one allowlisted keyword,
    # lowercase however it was cased
    # or padded — the deprecated
    # angle and flip forms, a keyword
    # beside another, a keyword twice,
    # and a hostile kind are never
    # emitted, while each allowlisted
    # value is emitted as stated,
    # ``from-image`` — the initial
    # value a stated ``initial`` also
    # states — included, and no CSS
    # text from the book reaches the
    # page. The declaration on the run
    # carries the value stated for the
    # passage; where it takes effect
    # is the image itself, stamped at
    # extraction and emitted on the
    # ``<img>`` (see ``_image_style``).
    # It only governs whether the
    # browser applies EXIF orientation
    # to images the reader already
    # renders — no image is invented
    # or rotated here — so an image
    # without EXIF orientation
    # metadata is unaffected.
    image_orientation_settings = sorted(
        setting for entry in (emphasis
                              if isinstance(
                                  emphasis,
                                  (set, frozenset, list,
                                   tuple))
                              else ())
        if isinstance(entry, str)
        and entry.startswith("image-orientation:")
        for setting in [
            normalize_image_orientation(
                entry[len("image-orientation:"):])]
        if setting)
    if image_orientation_settings:
        escaped = (
            '<span style="image-orientation: '
            f'{image_orientation_settings[0]}">'
            f'{escaped}</span>')
    # A stated box-sizing value is
    # shown the same way, as the one
    # fixed ``box-sizing`` declaration
    # it names, composing with every
    # other stated setting as the book
    # stated them. Extraction states
    # at most one; a hand-built run
    # carrying several gets the first
    # usable one in sorted order,
    # re-validated here to one
    # allowlisted keyword, lowercase
    # however it was cased or padded —
    # a keyword beside another, a
    # keyword twice, and a hostile
    # kind are never emitted, while
    # each allowlisted value is
    # emitted as stated,
    # ``content-box`` — the initial
    # value a stated ``initial`` also
    # states — included, and no CSS
    # text from the book reaches the
    # page. The declaration on the run
    # carries the value stated for the
    # passage; where it also takes
    # effect is the image itself,
    # stamped at extraction and
    # emitted on the ``<img>`` (see
    # ``_image_style``). It only
    # governs how a stated width or
    # height is counted for boxes the
    # reader already renders with
    # width, border, or padding — no
    # box, width, border, or padding
    # is invented here, and the
    # container box itself is not
    # recreated — so where a box
    # states no width or height, or
    # has no padding or border to
    # count, it may change nothing
    # shown.
    box_sizing_settings = sorted(
        setting for entry in (emphasis
                              if isinstance(
                                  emphasis,
                                  (set, frozenset, list,
                                   tuple))
                              else ())
        if isinstance(entry, str)
        and entry.startswith("box-sizing:")
        for setting in [
            normalize_box_sizing(
                entry[len("box-sizing:"):])]
        if setting)
    if box_sizing_settings:
        escaped = (
            '<span style="box-sizing: '
            f'{box_sizing_settings[0]}">'
            f'{escaped}</span>')
    # A stated text-size-adjust value
    # is shown the same way, as the
    # one fixed ``text-size-adjust``
    # declaration it names, composing
    # with every other stated setting
    # as the book stated them.
    # Extraction states at most one;
    # a hand-built run carrying
    # several gets the first usable
    # one in sorted order,
    # re-validated here to ``none``,
    # ``auto``, or the canonical
    # bounded percentage (0% to
    # 1000%), lowercase however it
    # was cased or padded — a value
    # beside another, a value twice,
    # and a hostile kind are never
    # emitted, while each bounded
    # value is emitted as stated,
    # ``auto`` — the initial value a
    # stated ``initial`` also states —
    # included, and no CSS text from
    # the book reaches the page. It
    # only governs mobile text
    # autosizing — no size is
    # invented here — so on a desktop
    # browser, which may ignore the
    # property, and where no
    # autosizing happens, it changes
    # nothing shown. Only the
    # unprefixed declaration is
    # emitted.
    text_size_adjust_settings = sorted(
        setting for entry in (emphasis
                              if isinstance(
                                  emphasis,
                                  (set, frozenset, list,
                                   tuple))
                              else ())
        if isinstance(entry, str)
        and entry.startswith("text-size-adjust:")
        for setting in [
            normalize_text_size_adjust(
                entry[len("text-size-adjust:"):])]
        if setting)
    if text_size_adjust_settings:
        escaped = (
            '<span style="text-size-adjust: '
            f'{text_size_adjust_settings[0]}">'
            f'{escaped}</span>')
    # A stated quotes value is shown
    # the same way, as the one fixed
    # ``quotes`` declaration its
    # canonical marks name, composing
    # with every other stated setting
    # as the book stated them — the
    # span wraps the run and any
    # ``<q>`` it carries, and
    # ``quotes`` inherits into that
    # ``<q>``, whose marks it sets.
    # Extraction states at most one; a
    # hand-built run carrying several
    # gets the first usable one in
    # sorted order, re-validated here
    # to ``none``, ``auto``, or one to
    # four pairs of marks from the
    # fixed quotation-character set,
    # joined by ``|`` — a mark outside
    # the set, an empty or longer
    # mark, an odd count or a fifth
    # pair, the book's quoted CSS
    # text, and a hostile kind are
    # never emitted, while each
    # allowlisted value is emitted as
    # stated, ``auto`` — the initial
    # value a stated ``initial`` also
    # states — included, and no CSS
    # text from the book reaches the
    # page: the declaration is rebuilt
    # from the marks alone, each mark
    # double-quoted (the delimiters
    # written as ``&quot;`` so they
    # sit inside the style attribute),
    # single-quoted when the mark is
    # itself a straight double quote,
    # and with that quote escaped
    # when a two-character mark holds
    # both straight quotes. It only
    # governs the marks a ``<q>``
    # shows — marks typed into the
    # text itself are the text — so
    # where a passage holds no
    # ``<q>``, it changes nothing
    # shown.
    quotes_settings = sorted(
        setting for entry in (emphasis
                              if isinstance(
                                  emphasis,
                                  (set, frozenset, list,
                                   tuple))
                              else ())
        if isinstance(entry, str)
        and entry.startswith("quotes:")
        for setting in [
            normalize_quotes(
                entry[len("quotes:"):])]
        if setting)
    if quotes_settings:
        setting = quotes_settings[0]
        if setting in ("none", "auto"):
            shown = setting
        else:
            shown = " ".join(
                f"&quot;{mark}&quot;"
                if '"' not in mark
                else f"'{mark}'"
                if "'" not in mark
                else "&quot;" + mark.replace(
                    '"', "\\&quot;") + "&quot;"
                for mark in setting.split("|"))
        escaped = (
            '<span style="quotes: '
            f'{shown}">'
            f'{escaped}</span>')
    # A stated forced-color-adjust value
    # is shown the same way, as the one
    # fixed ``forced-color-adjust``
    # declaration its allowlisted
    # keyword names, composing with
    # every other stated setting as the
    # book stated them — the span wraps
    # the run, and the property inherits
    # into anything it carries.
    # Extraction states at most one; a
    # hand-built run carrying several
    # gets the first usable one in
    # sorted order, re-validated here to
    # ``auto`` or ``none``, lowercase
    # however it was cased or padded — a
    # keyword beside another, a keyword
    # twice, the newer
    # ``preserve-parent-color`` keyword,
    # and a hostile kind are never
    # emitted, while each allowlisted
    # value is emitted as stated,
    # ``auto`` — the initial value a
    # stated ``initial`` also states —
    # included, and no CSS text from the
    # book reaches the page. It only
    # governs repainting in a forced-
    # colours mode — no colour is
    # invented here beyond what the
    # passage already states — so where
    # no forced-colours mode is active,
    # and in a browser without support
    # for the property, it changes
    # nothing shown.
    forced_color_adjust_settings = sorted(
        setting for entry in (emphasis
                              if isinstance(
                                  emphasis,
                                  (set, frozenset, list,
                                   tuple))
                              else ())
        if isinstance(entry, str)
        and entry.startswith(
            "forced-color-adjust:")
        for setting in [
            normalize_forced_color_adjust(
                entry[len(
                    "forced-color-adjust:"):])]
        if setting)
    if forced_color_adjust_settings:
        escaped = (
            '<span style="forced-color-adjust: '
            f'{forced_color_adjust_settings[0]}">'
            f'{escaped}</span>')
    # A stated print-color-adjust value
    # is shown the same way, as the one
    # fixed ``print-color-adjust``
    # declaration its allowlisted
    # keyword names, composing with
    # every other stated setting as the
    # book stated them — the span wraps
    # the run, and the property does
    # not inherit, so it governs the
    # run's own box alone.
    # Extraction states at most one; a
    # hand-built run carrying several
    # gets the first usable one in
    # sorted order, re-validated here to
    # ``auto``, ``economy``, or
    # ``exact``, lowercase however it
    # was cased or padded — a keyword
    # beside another, a keyword twice,
    # and a hostile kind are never
    # emitted, while each allowlisted
    # value is emitted as stated,
    # ``auto`` — the initial value a
    # stated ``initial``/``unset`` also
    # states, as the property does not
    # inherit — included, and no CSS
    # text from the book reaches the
    # page. It only governs color
    # adjustment when printing or
    # exporting to PDF — no color is
    # invented here beyond what the
    # passage already states, and the
    # reader's own print rules still
    # force black text on a
    # transparent background, which
    # ``exact`` does not undo — so on
    # screen, and in a browser without
    # support for the property, it
    # changes nothing shown.
    print_color_adjust_settings = sorted(
        setting for entry in (emphasis
                              if isinstance(
                                  emphasis,
                                  (set, frozenset, list,
                                   tuple))
                              else ())
        if isinstance(entry, str)
        and entry.startswith(
            "print-color-adjust:")
        for setting in [
            normalize_print_color_adjust(
                entry[len(
                    "print-color-adjust:"):])]
        if setting)
    if print_color_adjust_settings:
        escaped = (
            '<span style="print-color-adjust: '
            f'{print_color_adjust_settings[0]}">'
            f'{escaped}</span>')
    # A stated accent-color value is
    # shown the same way, as the one
    # fixed ``accent-color``
    # declaration its allowlisted
    # value names, composing with
    # every other stated setting as
    # the book stated them — the
    # span wraps the run, and the
    # property inherits, so it
    # governs the form controls
    # inside the run. Extraction
    # states at most one; a
    # hand-built run carrying
    # several gets the first usable
    # one in sorted order,
    # re-validated here to ``auto``
    # or one allowlisted colour, an
    # allowlisted named colour,
    # ``currentcolor``, or lowercase
    # ``#rrggbb``, however it was
    # cased or padded — a colour
    # beside another word, a colour
    # twice, ``transparent``, and a
    # hostile kind are never
    # emitted, while each
    # allowlisted value is emitted
    # as stated, ``auto`` — the
    # initial value a stated
    # ``initial`` also states —
    # included, and no CSS text
    # from the book reaches the
    # page. It only colours form
    # controls and progress bars
    # rendered inside the passage —
    # no colour is invented here
    # beyond what the book states,
    # and the reader's own controls
    # outside the passage are
    # unaffected — so where the
    # passage holds no such
    # control, and in a browser
    # without support for the
    # property, it changes nothing
    # shown.
    accent_color_settings = sorted(
        setting for entry in (emphasis
                              if isinstance(
                                  emphasis,
                                  (set, frozenset, list,
                                   tuple))
                              else ())
        if isinstance(entry, str)
        and entry.startswith(
            "accent-color:")
        for setting in [
            normalize_accent_color(
                entry[len(
                    "accent-color:"):])]
        if setting)
    if accent_color_settings:
        escaped = (
            '<span style="accent-color: '
            f'{accent_color_settings[0]}">'
            f'{escaped}</span>')
    # A stated color-scheme value is
    # shown the same way, as the one
    # fixed ``color-scheme``
    # declaration its allowlisted
    # value names, composing with
    # every other stated setting as
    # the book stated them — the
    # span wraps the run, and the
    # property inherits, so it
    # governs the browser-drawn
    # parts inside the run.
    # Extraction states at most one;
    # a hand-built run carrying
    # several gets the first usable
    # one in sorted order,
    # re-validated here to one
    # allowlisted value, ``normal``,
    # ``light``, ``dark``, ``light
    # dark``, ``dark light``,
    # ``only light``, or ``only
    # dark``, however it was cased
    # or spaced — a custom scheme
    # name, ``only`` alone or beside
    # both schemes, a scheme twice,
    # ``normal`` beside another
    # word, and a hostile kind are
    # never emitted, while each
    # allowlisted value is emitted
    # as stated, ``normal`` — the
    # initial value a stated
    # ``initial`` also states —
    # included, and no CSS text
    # from the book reaches the
    # page. It only tells the
    # browser which scheme to draw
    # the browser-drawn parts
    # inside the passage in — form
    # controls and system colours —
    # it does not itself recolour
    # the book's text or
    # background, no scheme is
    # invented here beyond what the
    # book states, and the reader's
    # own controls and theme
    # outside the passage are
    # unaffected — so where the
    # passage holds no such part,
    # and in a browser without
    # support for the property, it
    # changes nothing shown.
    color_scheme_settings = sorted(
        setting for entry in (emphasis
                              if isinstance(
                                  emphasis,
                                  (set, frozenset, list,
                                   tuple))
                              else ())
        if isinstance(entry, str)
        and entry.startswith(
            "color-scheme:")
        for setting in [
            normalize_color_scheme(
                entry[len(
                    "color-scheme:"):])]
        if setting)
    if color_scheme_settings:
        escaped = (
            '<span style="color-scheme: '
            f'{color_scheme_settings[0]}">'
            f'{escaped}</span>')
    # A stated caret-color value is
    # shown the same way, as the one
    # fixed ``caret-color``
    # declaration its allowlisted
    # value names, composing with
    # every other stated setting as
    # the book stated them — the
    # span wraps the run, and the
    # property inherits, so it
    # governs the text cursor in
    # the editable fields inside
    # the run. Extraction states
    # at most one; a hand-built run
    # carrying several gets the
    # first usable one in sorted
    # order, re-validated here to
    # ``auto`` or one allowlisted
    # colour, an allowlisted named
    # colour, ``currentcolor``, or
    # lowercase ``#rrggbb``,
    # however it was cased or
    # padded — a colour beside
    # another word, a colour
    # twice, ``transparent``, and a
    # hostile kind are never
    # emitted, while each
    # allowlisted value is emitted
    # as stated, ``auto`` — the
    # initial value a stated
    # ``initial`` also states —
    # included, and no CSS text
    # from the book reaches the
    # page. It only colours the
    # text cursor in editable
    # fields rendered inside the
    # passage — no colour is
    # invented here beyond what
    # the book states, and the
    # reader's own fields outside
    # the passage are unaffected
    # — so where the passage holds
    # no editable field, and in a
    # browser without support for
    # the property, it changes
    # nothing shown.
    caret_color_settings = sorted(
        setting for entry in (emphasis
                              if isinstance(
                                  emphasis,
                                  (set, frozenset, list,
                                   tuple))
                              else ())
        if isinstance(entry, str)
        and entry.startswith(
            "caret-color:")
        for setting in [
            normalize_caret_color(
                entry[len(
                    "caret-color:"):])]
        if setting)
    if caret_color_settings:
        escaped = (
            '<span style="caret-color: '
            f'{caret_color_settings[0]}">'
            f'{escaped}</span>')
    # Stated letter spacing is shown at one fixed spacing: the
    # book's stated length never reaches the page, only that
    # the words are spaced.
    if "spaced" in kinds:
        escaped = (f'<span style="letter-spacing: .15em">'
                   f"{escaped}</span>")
    # Stated word spacing is shown the same way, at one fixed
    # gap between words; the book's stated length never
    # reaches the page.
    if "word-spaced" in kinds:
        escaped = (f'<span style="word-spacing: .35em">'
                   f"{escaped}</span>")
    # A stated larger relative font size is shown at one fixed
    # step up; the book's stated size never reaches the page.
    # (A stated smaller size rides as ``small`` above.)
    if "large" in kinds:
        escaped = (f'<span style="font-size: 1.25em">'
                   f"{escaped}</span>")
    # A stated monospace family is shown at the reader's own
    # monospace; no font name from the book reaches the page.
    if "mono" in kinds:
        escaped = (f'<span style="font-family: monospace">'
                   f"{escaped}</span>")
    # A stated condensed/expanded width is shown at one fixed
    # step each way; the book's stated keyword/percentage
    # never reaches the page. Extraction states at most one;
    # a hand-built run carrying both gets the first here.
    for word in ("condensed", "expanded"):
        if word in kinds:
            escaped = (f'<span style="font-stretch: {word}">'
                       f"{escaped}</span>")
            break
    # A stated hyphenation is shown as the one fixed
    # declaration it names; no CSS text from the book
    # reaches the page. Extraction states at most one; a
    # hand-built run carrying both gets the first here.
    # ``hyphens: auto`` hyphenates only where the browser
    # knows the words' language; the read page states the
    # work's catalog language on the article when the records
    # agree on a usable tag (see ``_work_language``), and a
    # passage stating its own language carries it on the run
    # below, so it hyphenates as itself.
    for word, shown in (("hyphens-auto", "auto"),
                        ("hyphens-none", "none")):
        if word in kinds:
            escaped = (f'<span style="hyphens: {shown}">'
                       f"{escaped}</span>")
            break
    # A stated word breaking is shown as the one fixed
    # declaration each property names, so a long URL or
    # identifier the book set to break stays inside the
    # line on a narrow screen and text it set to keep
    # whole is not broken between characters; no CSS
    # text from the book reaches the page. Extraction
    # states at most one value of each property; a
    # hand-built run carrying both gets the first here.
    # The reader's own prose states no breaking of its
    # own (only ``pre`` breaks long words, in its base
    # style), so an unstated run keeps the usual
    # breaking and a stated ``normal`` needed no word.
    for word, shown in (
            ("overflow-wrap-break-word", "break-word"),
            ("overflow-wrap-anywhere", "anywhere")):
        if word in kinds:
            escaped = (
                f'<span style="overflow-wrap: {shown}">'
                f"{escaped}</span>")
            break
    for word, shown in (("word-break-all", "break-all"),
                        ("word-break-keep-all", "keep-all")):
        if word in kinds:
            escaped = (
                f'<span style="word-break: {shown}">'
                f"{escaped}</span>")
            break
    if "sub" in kinds:
        escaped = f"<sub>{escaped}</sub>"
    if "sup" in kinds:
        escaped = f"<sup>{escaped}</sup>"
    # A stated text direction wraps the whole run in one fixed
    # ``dir`` attribute, so a right-to-left passage (or a
    # left-to-right one nested inside it) is set in the
    # direction the book states; the browser's bidirectional
    # algorithm does the rest. Extraction states at most one;
    # a hand-built run carrying both gets ``rtl``.
    for word in ("rtl", "ltr"):
        if word in kinds:
            escaped = f'<span dir="{word}">{escaped}</span>'
            break
    # A stated language wraps the run in one ``lang``
    # attribute carrying only the normalized tag, so a
    # foreign passage hyphenates and is pronounced as its
    # own language, not the work's. Extraction already
    # reduces the claim to a short well-formed tag; this
    # re-validates it (the shared ``normalize_language_tag``)
    # so the attribute is uninjectable by construction,
    # whatever a hand-built run carries. A run stating the
    # language its block already states needs no wrapper.
    if isinstance(emphasis, (set, frozenset, list, tuple)):
        tags = sorted(
            tag for entry in emphasis
            if isinstance(entry, str)
            and entry.startswith("lang:")
            for tag in [normalize_language_tag(entry[5:])]
            if tag)
        if tags and tags[0] != suppress_language:
            escaped = f'<span lang="{tags[0]}">{escaped}</span>'
    # A stated text orientation sets the run's glyphs
    # in a vertical column upright, mixed, or sideways
    # from the one fixed declaration it names; no CSS
    # text from the book reaches the page. Extraction
    # states at most one; a hand-built run carrying
    # several gets the first in this fixed order. A run
    # stating the orientation its block/cell already
    # states needs no wrapper.
    for word, shown in (
            ("orientation-upright", "upright"),
            ("orientation-mixed", "mixed"),
            ("orientation-sideways", "sideways")):
        if word in kinds:
            if shown != suppress_text_orientation:
                escaped = (
                    '<span style="text-orientation:'
                    f'{shown}">{escaped}</span>')
            break
    # A stated text combine sets the run's short
    # words horizontally inside a vertical column
    # (tate-chu-yoko) from the one fixed declaration
    # it names; no CSS text from the book reaches the
    # page. Extraction states at most one; a
    # hand-built run carrying several gets the first
    # in this fixed order. A run stating the combine
    # its block/cell already states needs no wrapper.
    for word, shown in (
            ("combine-all", "all"),
            ("combine-none", "none"),
            ("combine-digits-2", "digits 2"),
            ("combine-digits-3", "digits 3"),
            ("combine-digits-4", "digits 4")):
        if word in kinds:
            if shown != suppress_text_combine:
                escaped = (
                    '<span style="text-combine-upright:'
                    f'{shown}">{escaped}</span>')
            break
    # A stated writing mode sets the run in vertical
    # columns (or back to horizontal lines inside a
    # vertical block) from the one fixed declaration it
    # names; no CSS text from the book reaches the page.
    # Extraction states at most one; a hand-built run
    # carrying several gets the first in this fixed order.
    # A run stating the mode its block/cell already states
    # needs no wrapper. The vertical declarations bound
    # the strip (see ``_writing_mode_declarations``), and
    # ``display:inline-block`` makes that bound apply to
    # an inline run in every browser, so a long vertical
    # passage wraps into further columns instead of one
    # strip taller than the screen.
    for word, shown in (
            ("writing-vertical-rl", "vertical-rl"),
            ("writing-vertical-lr", "vertical-lr"),
            ("writing-horizontal-tb", "horizontal-tb")):
        if word in kinds:
            if shown != suppress_writing_mode:
                if shown == "horizontal-tb":
                    escaped = (
                        '<span style="writing-mode:'
                        f'horizontal-tb">{escaped}</span>')
                else:
                    escaped = (
                        '<span style="writing-mode:'
                        f'{shown};display:inline-block;'
                        'max-height:70vh;overflow-x:auto">'
                        f"{escaped}</span>")
            break
    # A stated float sets the words apart at that side with
    # the following text wrapping around them — the drop cap,
    # the pull quote — at one fixed width and margin; the
    # book's stated width/margins never reach the page.
    # Extraction states at most one side; a hand-built run
    # carrying both gets the first in this fixed order.
    for word, shown in (
            ("float-left",
             "float:left;max-width:45%;margin:0 1em .5em 0"),
            ("float-right",
             "float:right;max-width:45%;margin:0 0 .5em 1em")):
        if word in kinds:
            escaped = f'<span style="{shown}">{escaped}</span>'
            break
    return escaped


def _segments_html(segments: list, _depth: int = 0,
                   suppress_language: str = "",
                   suppress_writing_mode: str = "",
                   suppress_text_orientation: str = "",
                   suppress_text_combine: str = "",
                   suppress_ruby_position: bool = False,
                   suppress_ruby_align: bool = False,
                   suppress_ruby_overhang: bool = False,
                   suppress_ruby_merge: bool = False) -> str:
    """Segments as HTML: every word escaped, emphasis rebuilt
    from its allowlist, a ruby group rebuilt as a
    ``<ruby>`` with its annotation parts in bare ``<rt>``
    elements (no attribute or style from the book beyond
    the fixed ``ruby-position``/``ruby-align``/
    ``ruby-overhang``/``ruby-merge``
    declarations a stated
    position/alignment/value names,
    re-validated from the base parts' carried settings
    — or the annotation's, for a group with no base —
    so the browser sets, spreads, bounds, and
    groups the annotation where and how the
    book stated it
    instead of at its
    own defaults, and the plain text's
    parentheses are not shown), and a link run clickable only
    when extraction vetted its target as a chapter of this
    book — the anchor is built from that chapter index, never
    from anything the book wrote. A run stating a language
    carries it as a ``lang`` wrapper (see
    ``_emphasized_html``), except one stating the language
    its block already states (``suppress_language``); a
    stated writing mode likewise, except one stating the
    mode its block/cell already states
    (``suppress_writing_mode``), a stated text
    orientation likewise (``suppress_text_orientation``),
    and a stated text combine likewise
    (``suppress_text_combine``)."""
    parts = []
    for segment in segments:
        if isinstance(segment, EpubRuby):
            if _depth >= 8 or not isinstance(
                    segment.parts, (list, tuple)):
                # Extraction never nests a ruby group; a
                # hand-built one past a sane depth (or carrying
                # junk) reads as its plain text, escaped.
                parts.append(_esc(segment.text))
                continue
            inner = []
            annotating = False
            for part in segment.parts:
                if not (isinstance(part, (list, tuple))
                        and len(part) == 2):
                    continue
                role, run = part
                rendered = _segments_html(
                    [run], _depth + 1, suppress_language,
                    suppress_writing_mode,
                    suppress_text_orientation,
                    suppress_text_combine,
                    suppress_ruby_position=True,
                    suppress_ruby_align=True,
                    suppress_ruby_overhang=True,
                    suppress_ruby_merge=True)
                if role == "annotation":
                    # Consecutive annotation parts (an emphasized
                    # syllable inside one reading) are one
                    # annotation over the base, as the plain
                    # text's one pair of parentheses states.
                    if not annotating:
                        inner.append("<rt>")
                        annotating = True
                    inner.append(rendered)
                else:
                    if annotating:
                        inner.append("</rt>")
                        annotating = False
                    inner.append(rendered)
            if annotating:
                inner.append("</rt>")
            # The group's stated ruby position,
            # alignment, overhang, and merge ride
            # the ``<ruby>`` element itself, the
            # element the properties place, spread,
            # bound, and group the annotation for:
            # the base parts carry the container's
            # inherited settings, so theirs are read
            # first, and a group with no base (a
            # stray annotation) falls back to the
            # annotation's. Re-validated here to the
            # allowlisted keywords in canonical
            # order, so a forged marker value never
            # reaches the page, and the initial
            # ``over``/``space-around``/``auto``
            # need no declaration (the merge's
            # initial ``auto`` likewise).
            ruby_declarations = []
            for prop, normalizer, initial in (
                    ("ruby-position",
                     normalize_ruby_position, "over"),
                    ("ruby-align",
                     normalize_ruby_align,
                     "space-around"),
                    ("ruby-overhang",
                     normalize_ruby_overhang,
                     "auto"),
                    ("ruby-merge",
                     normalize_ruby_merge,
                     "auto")):
                ruby_settings = []
                for wanted in ("base", "annotation"):
                    ruby_settings = sorted(
                        setting for part in segment.parts
                        if isinstance(part, (list, tuple))
                        and len(part) == 2
                        and part[0] == wanted
                        for entry in (
                            getattr(part[1], "emphasis", ())
                            if isinstance(
                                getattr(part[1], "emphasis", ()),
                                (set, frozenset, list, tuple))
                            else ())
                        if isinstance(entry, str)
                        and entry.startswith(f"{prop}:")
                        for setting in [
                            normalizer(
                                entry[len(prop) + 1:])]
                        if setting and setting != initial)
                    if ruby_settings:
                        break
                if ruby_settings:
                    ruby_declarations.append(
                        f"{prop}: {ruby_settings[0]}")
            ruby_style = (
                ' style="'
                + "; ".join(ruby_declarations) + '"'
                if ruby_declarations else "")
            parts.append(
                f"<ruby{ruby_style}>{''.join(inner)}</ruby>")
        elif isinstance(segment, EpubLink) and segment.chapter is not None:
            parts.append(
                f'<a href="#chapter-{segment.chapter}">'
                + _emphasized_html(
                    _esc(segment.text), segment.emphasis,
                    suppress_language, suppress_writing_mode,
                    suppress_text_orientation,
                    suppress_text_combine,
                    suppress_ruby_position,
                    suppress_ruby_align,
                    suppress_ruby_overhang,
                    suppress_ruby_merge)
                + "</a>")
        elif isinstance(segment, (EpubLink, EpubEmphasis)):
            parts.append(_emphasized_html(
                _esc(segment.text), segment.emphasis,
                suppress_language, suppress_writing_mode,
                suppress_text_orientation,
                suppress_text_combine,
                suppress_ruby_position,
                suppress_ruby_align,
                suppress_ruby_overhang,
                suppress_ruby_merge))
        else:
            parts.append(_esc(segment))
    return "".join(parts)


def _image_style(image: object) -> str:
    """The ``style`` attribute for one EPUB image
    the reader already renders: the reader's own
    ``max-width:100%``, plus the one fixed
    ``image-rendering`` declaration the book
    stated for the image (its own stated value,
    or the one inherited from the passage around
    it, stamped at extraction) and the one fixed
    ``object-fit`` declaration it stated (its own
    stated value, or the one carried from the
    passage around it, stamped at extraction),
    and the one fixed ``object-position``
    declaration it stated the same way, and
    the one fixed ``aspect-ratio``
    declaration it stated the same way, and
    the one fixed ``image-orientation``
    declaration it stated the same way, and
    the one fixed ``box-sizing``
    declaration it stated the same way, each
    when that value re-validates here as
    allowlisted or canonical — ``auto``,
    ``fill``, ``50% 50%``, ``auto`` again
    for the shape, and ``from-image``, the
    initial values a stated ``initial``
    also states, included, and
    ``content-box`` likewise, so an image
    stated back to ``auto`` inside a
    container stated ``pixelated``, back to
    ``fill`` inside one stated ``cover``,
    back to ``50% 50%`` inside one stated
    ``left top``, back to ``auto`` inside
    one stated ``4 / 3``, back to
    ``from-image`` inside one stated
    ``none``, or back to
    ``content-box`` inside one stated
    ``border-box``, keeps its own
    scaling, fitting, placing, shape,
    orientation handling, and sizing.
    A hand-built or
    mutated image carrying a keyword beside
    another, a keyword twice, a length or
    offset form, a ratio stated twice, a
    zero, negative, or out-of-bounds side
    or quotient, a deprecated angle or
    flip form, or a hostile value emits no
    such declaration, and no CSS text from
    the book reaches the page. The values
    only govern how the browser scales this
    image when it shows it larger or
    smaller than its own size, how it fits
    the image into its box, where inside
    that box it places it, the shape it
    gives that box, whether it applies
    the image's EXIF orientation metadata,
    and how a stated width or height is
    counted against the padding and
    border of the box it already renders;
    no image is invented, upscaled,
    cropped, resized, or rotated here, the
    container box itself is not recreated,
    and an image without EXIF orientation
    metadata is unaffected."""
    declarations = ["max-width:100%"]
    rendering = normalize_image_rendering(
        getattr(image, "image_rendering", ""))
    if rendering:
        declarations.append(
            f"image-rendering: {rendering}")
    fit = normalize_object_fit(
        getattr(image, "object_fit", ""))
    if fit:
        declarations.append(f"object-fit: {fit}")
    position = normalize_object_position(
        getattr(image, "object_position", ""))
    if position:
        declarations.append(
            f"object-position: {position}")
    ratio = normalize_aspect_ratio(
        getattr(image, "aspect_ratio", ""))
    if ratio:
        declarations.append(
            f"aspect-ratio: {ratio}")
    orientation = normalize_image_orientation(
        getattr(image, "image_orientation", ""))
    if orientation:
        declarations.append(
            f"image-orientation: {orientation}")
    sizing = normalize_box_sizing(
        getattr(image, "box_sizing", ""))
    if sizing:
        declarations.append(
            f"box-sizing: {sizing}")
    return ' style="' + ";".join(declarations) + '"'


def _paragraph_html(paragraph: EpubParagraph) -> str:
    # The block states its language, writing mode, text
    # orientation, and text combine once (see
    # ``_stated_lang_attr``/``_align_attr``); its runs
    # stating the same need no wrapper of their own.
    return _segments_html(
        paragraph.segments,
        suppress_language=normalize_language_tag(
            getattr(paragraph, "language", "")) or "",
        suppress_writing_mode=(
            getattr(paragraph, "writing_mode", "")
            if getattr(paragraph, "writing_mode", "") in (
                "vertical-rl", "vertical-lr",
                "horizontal-tb") else ""),
        suppress_text_orientation=(
            getattr(paragraph, "text_orientation", "")
            if getattr(paragraph, "text_orientation", "") in (
                "upright", "mixed", "sideways") else ""),
        suppress_text_combine=(
            getattr(paragraph, "text_combine", "")
            if getattr(paragraph, "text_combine", "") in (
                "all", "none", "digits 2", "digits 3",
                "digits 4") else ""))


def _row_html(block: object, inner: str) -> str:
    """One table row: header cells as ``th``, plain cells as
    ``td``, each cell's segments escaped and linked exactly as a
    paragraph's are, with the book's bounded colspan/rowspan
    kept so merged cells stay merged and a stated
    keep-together, line counts, and last-line alignment
    shown on the row and on each cell that states them. A row built by hand
    without cells renders its text as one plain cell."""
    cells = getattr(block, "cells", [])
    row_declarations = _break_inside_declarations(block)
    row_declarations.extend(
        _orphans_widows_declarations(block))
    row_declarations.extend(
        _align_last_declarations(block))
    row_style = (' style="' + ";".join(row_declarations) + '"'
                 if row_declarations else "")
    if not cells:
        return f"<tr{row_style}><td>{inner}</td></tr>"
    rendered = []
    for cell in cells:
        tag = "th" if cell.header else "td"
        # Spans render only as bounded integers, whatever a
        # hand-built cell carries: extraction already caps them,
        # and this keeps the attribute uninjectable by construction.
        attrs = ""
        for name, cap in (("colspan", 64), ("rowspan", 1000)):
            try:
                span = int(getattr(cell, name, 1))
            except (TypeError, ValueError):
                span = 1
            if span > 1:
                attrs += f' {name}="{min(cap, span)}"'
        # A cell whose author broke its lines with ``<br>``
        # shows them at one fixed ``white-space:pre-line``
        # around its escaped text, as a paragraph does; a
        # cell stating a keep-together, a writing mode
        # (or a text orientation, or a text combine)
        # shows it from the same fixed declarations a
        # block does.
        declarations = _break_inside_declarations(cell)
        declarations.extend(
            _orphans_widows_declarations(cell))
        declarations.extend(
            _align_last_declarations(cell))
        declarations.extend(_columns_declarations(cell))
        declarations.extend(_writing_mode_declarations(cell))
        declarations.extend(
            _text_orientation_declarations(cell))
        declarations.extend(
            _text_combine_declarations(cell))
        if "\n" in getattr(cell, "text", ""):
            declarations.append("white-space:pre-line")
        style = (' style="' + ";".join(declarations) + '"'
                 if declarations else "")
        rendered.append(
            f"<{tag}{_dir_attr(cell)}{_stated_lang_attr(cell)}"
            f"{attrs}{style}>"
            + _segments_html(
                cell.segments,
                suppress_language=normalize_language_tag(
                    getattr(cell, "language", "")) or "",
                suppress_writing_mode=(
                    getattr(cell, "writing_mode", "")
                    if getattr(cell, "writing_mode", "") in (
                        "vertical-rl", "vertical-lr",
                        "horizontal-tb") else ""),
                suppress_text_orientation=(
                    getattr(cell, "text_orientation", "")
                    if getattr(cell, "text_orientation", "")
                    in ("upright", "mixed", "sideways")
                    else ""),
                suppress_text_combine=(
                    getattr(cell, "text_combine", "")
                    if getattr(cell, "text_combine", "")
                    in ("all", "none", "digits 2",
                        "digits 3", "digits 4")
                    else ""))
            + f"</{tag}>")
    return f"<tr{row_style}>" + "".join(rendered) + "</tr>"


def _indent_declarations(block: object) -> list:
    """The block's stated first-line indent as fixed style
    declarations: "indent" (a stated positive ``text-indent``,
    the classic book paragraph) shows at one fixed indent and
    "hanging" (a stated negative one, the bibliography entry)
    as a fixed hanging indent. Extraction already reduces the
    indent to one of two words and never keeps the stated
    length; this checks again so the declarations are
    uninjectable by construction, whatever a hand-built block
    carries."""
    indent = getattr(block, "indent", "")
    if indent == "indent":
        return ["text-indent:1.5em"]
    if indent == "hanging":
        return ["padding-left:1.5em", "text-indent:-1.5em"]
    return []


def _break_declarations(block: object) -> list:
    """The block's author line breaks as one fixed style
    declaration: a preserved block (verse or code set by
    class) shows at ``white-space:pre-wrap``, so its breaks
    and indentation survive and long lines still wrap to the
    column; a block whose author broke its lines with
    ``<br>`` shows at ``white-space:pre-line``, so the breaks
    survive while space runs still collapse. A ``pre`` block
    needs no declaration, the page's own stylesheet already
    sets it. Extraction already reduces white-space to one of
    four preserved words; this checks again so the declaration
    is uninjectable by construction, whatever a hand-built
    block carries."""
    if getattr(block, "kind", "p") == "pre":
        return []
    if getattr(block, "white_space", "") in (
            "pre", "pre-wrap", "pre-line", "break-spaces"):
        return ["white-space:pre-wrap"]
    if "\n" in str(block):
        return ["white-space:pre-line"]
    return []


def _line_height_declarations(block: object) -> list:
    """The block's stated leading as one fixed style
    declaration: "tight" (verse set close by class) shows at
    one fixed tight leading and "loose" (large-print set open)
    at one fixed loose leading. Extraction already reduces
    the leading to one of two words and never keeps the stated
    value; this checks again so the declaration is
    uninjectable by construction, whatever a hand-built block
    carries."""
    line_height = getattr(block, "line_height", "")
    if line_height == "tight":
        return ["line-height:1.25"]
    if line_height == "loose":
        return ["line-height:1.9"]
    return []


def _inset_declarations(block: object) -> list:
    """The block's stated inset as fixed style declarations:
    a quotation or letter set in from the margin by class
    shows inset at one fixed margin on each side it states.
    Extraction already reduces the inset to one of three words
    and never keeps the stated length; this checks again so
    the declarations are uninjectable by construction,
    whatever a hand-built block carries."""
    inset = getattr(block, "inset", "")
    declarations = []
    if inset in ("left", "both"):
        declarations.append("margin-left:2em")
    if inset in ("right", "both"):
        declarations.append("margin-right:2em")
    return declarations


def _shaded_declarations(block: object) -> list:
    """The block's stated background wash as fixed style
    declarations: a sidebar or pull quote set apart by color
    shows at one fixed shading with padding, so the wash
    reads as a panel. Extraction already reduces the wash to
    one bit and never keeps the stated color; this checks
    again so the declarations are uninjectable by
    construction, whatever a hand-built block carries."""
    if getattr(block, "shaded", False) is True:
        return ["background:#f0ead8", "padding:.5rem .75rem"]
    return []


def _bordered_declarations(block: object) -> list:
    """The block's stated border as fixed style declarations:
    a sidebar or warning box set apart by a rule shows at
    one fixed border with padding, so the rule reads as a
    panel. Extraction already reduces the border to one bit
    and never keeps the stated width, style, color, or side;
    this checks again so the declarations are uninjectable
    by construction, whatever a hand-built block carries.
    A shaded block already carries the same padding."""
    if getattr(block, "bordered", False) is True:
        declarations = ["border:1px solid #b8a888"]
        if getattr(block, "shaded", False) is not True:
            declarations.append("padding:.5rem .75rem")
        return declarations
    return []


def _border_radius_declarations(block: object) -> list:
    """The block's stated corner radius as one fixed
    style declaration: a boxed aside's rounded corners
    round the panel its border or shading already
    shows, instead of flattening to the reader's square
    one. Extraction already reduces the radius to one
    bounded canonical value (each corner clamped to
    0–3em or 0–50% per axis, a container's radius
    already stamped on the blocks inside it); this
    re-checks it with the shared normalizer so the
    declaration is uninjectable by construction,
    whatever a hand-built block carries, and a stated
    zero/reset rides as nothing, leaving square
    corners. On a block with no border or shading the
    declaration rounds nothing visible, as in a
    browser."""
    radius = normalize_border_radius(
        getattr(block, "border_radius", ""))
    if radius:
        return [f"border-radius:{radius}"]
    return []


def _box_shadow_declarations(block: object) -> list:
    """The block's stated box shadow as one fixed
    style declaration: a boxed aside's shadow lifts
    the panel its border or shading already shows
    off the page, instead of flattening to the
    reader's flat one. Extraction already reduces the
    shadow to one bounded canonical value (one to
    three shadows, offsets clamped to ±2em, blur to
    0–2em, spread to ±1em, a bounded colour, the
    nearest container's shadow already stamped on
    the blocks inside it); this re-checks it with
    the shared normalizer so the declaration is
    uninjectable by construction, whatever a
    hand-built block carries, and a stated
    none/reset rides as nothing, leaving the panel
    flat. On a block with no border or shading the
    declaration shadows the block's own box, as in a
    browser."""
    shadow = normalize_box_shadow(
        getattr(block, "box_shadow", ""))
    if shadow:
        return [f"box-shadow:{shadow}"]
    return []


def _text_shadow_declarations(block: object) -> list:
    """The block's stated text shadow as one fixed
    style declaration: a display heading's glow or
    drop shadow shows on its words instead of
    flattening to the reader's plain ones.
    Extraction already reduces the shadow to one
    bounded canonical value (one to three shadows,
    offsets clamped to ±2em, blur to 0–2em, no
    spread or inset, a bounded colour, the nearest
    container's shadow already stamped on the
    blocks inside it); this re-checks it with the
    shared normalizer so the declaration is
    uninjectable by construction, whatever a
    hand-built block carries, and a stated
    none/reset rides as nothing, leaving the words
    plain. The print stylesheet's
    ``text-shadow:none!important`` still wins over
    this declaration, so paper stays shadowless."""
    shadow = normalize_text_shadow(
        getattr(block, "text_shadow", ""))
    if shadow:
        return [f"text-shadow:{shadow}"]
    return []


def _filter_declarations(block: object) -> list:
    """The block's stated filter as one fixed style
    declaration: an aged, dimmed, or softened
    passage shows with the treatment the book set
    it apart with instead of flattening to the
    reader's plain words. Extraction already
    reduces the filter to one bounded canonical
    value (one to three functions, each clamped to
    its bound, no ``drop-shadow()`` or ``url()``,
    the nearest container's filter already stamped
    on the blocks inside it); this re-checks it
    with the shared normalizer so the declaration
    is uninjectable by construction, whatever a
    hand-built block carries, and a stated
    none/reset rides as nothing, leaving the words
    plain. The print stylesheet's
    ``filter:none!important`` still wins over this
    declaration, so paper stays unfiltered."""
    stated = normalize_filter(
        getattr(block, "filter", ""))
    if stated:
        return [f"filter:{stated}"]
    return []


def _transform_declarations(block: object) -> list:
    """The block's stated transform as one fixed
    style declaration: a tilted callout, a scaled
    display passage, or a nudged aside shows with
    the stance the book set it apart with instead
    of flattening to the reader's plain column.
    Extraction already reduces the transform to one
    bounded canonical value (one to three flat
    functions, each clamped to its bound, no
    ``matrix()`` or three-dimensional function, the
    nearest container's transform already stamped
    on the blocks inside it); this re-checks it
    with the shared normalizer so the declaration
    is uninjectable by construction, whatever a
    hand-built block carries, and a stated
    none/reset rides as nothing, leaving the words
    plain. The print stylesheet's
    ``transform:none!important`` still wins over
    this declaration, so paper stays untilted."""
    stated = normalize_transform(
        getattr(block, "transform", ""))
    if stated:
        return [f"transform:{stated}"]
    return []


def _mix_blend_mode_declarations(block: object) -> list:
    """The block's stated blend mode as one fixed
    style declaration: an overprinted note box or
    a display passage laid over a shaded panel
    shows with the blend the book gave it instead
    of flattening to the reader's plain column.
    Extraction already reduces the blend mode to
    one canonical keyword (the nearest container's
    blend mode already stamped on the blocks
    inside it); this re-checks it with the shared
    normalizer so the declaration is uninjectable
    by construction, whatever a hand-built block
    carries, and a stated normal/reset rides as
    nothing, leaving the words plain. The print
    stylesheet's ``mix-blend-mode:normal!important``
    still wins over this declaration, so paper
    stays unblended."""
    stated = normalize_mix_blend_mode(
        getattr(block, "mix_blend_mode", ""))
    if stated:
        return [f"mix-blend-mode:{stated}"]
    return []


def _background_blend_mode_declarations(
        block: object) -> list:
    """The block's stated background blend mode as
    one fixed style declaration: a note box's
    layered backgrounds show with the blend the
    book gave them instead of flattening to the
    reader's plain column. Extraction already
    reduces the background blend mode to one
    canonical list (the nearest container's
    background blend mode already stamped on the
    blocks inside it); this re-checks it with the
    shared normalizer so the declaration is
    uninjectable by construction, whatever a
    hand-built block carries, and a stated
    all-normal/reset rides as nothing, leaving the
    words plain. The print stylesheet's
    ``background-blend-mode:normal!important``
    still wins over this declaration, so paper
    stays unblended."""
    stated = normalize_background_blend_mode(
        getattr(block, "background_blend_mode", ""))
    if stated:
        return [f"background-blend-mode:{stated}"]
    return []


def _isolation_declarations(block: object) -> list:
    """The block's stated isolation as one fixed
    style declaration: a blended note box keeps
    the stacking group the book wrapped it in, so
    its descendants blend only with each other
    instead of with the reader's page. Extraction
    already reduces the isolation to the one
    canonical keyword (the nearest container's
    isolation already stamped on the blocks inside
    it); this re-checks it with the shared
    normalizer so the declaration is uninjectable
    by construction, whatever a hand-built block
    carries, and a stated auto/reset rides as
    nothing, leaving the words plain. The print
    stylesheet's ``isolation:auto!important``
    still wins over this declaration, so paper
    stays ungrouped."""
    stated = normalize_isolation(
        getattr(block, "isolation", ""))
    if stated:
        return [f"isolation:{stated}"]
    return []


def _overflow_declarations(block: object) -> list:
    """The block's stated overflow as one fixed
    style declaration: a clipped note box or a
    scrolling panel keeps the bounds the book gave
    it instead of spilling into the reader's plain
    column. Extraction already reduces the
    overflow — the shorthand and its
    ``overflow-x``/``overflow-y`` longhands
    resolved axis by axis — to the canonical
    keyword or pair (the nearest container's
    overflow already stamped on the blocks inside
    it); this re-checks it
    with the shared normalizer so the declaration
    is uninjectable by construction, whatever a
    hand-built block carries, and a stated
    all-visible/reset rides as nothing, leaving
    the words plain. A stated ``hidden`` or
    ``clip`` can hide text visually where the box
    bounds it, but the words stay in the page and
    in search, and the print stylesheet's
    ``overflow:visible!important`` still wins over
    this declaration, so paper stays unclipped."""
    stated = normalize_overflow(
        getattr(block, "overflow", ""))
    if stated:
        return [f"overflow:{stated}"]
    return []


def _scroll_behavior_declarations(block: object) -> list:
    """The block's stated scroll behaviour as one
    fixed style declaration: a scrolling panel
    glides to a linked passage inside it instead
    of jumping, as the book asked. Extraction
    already reduces the scroll behaviour to the
    one canonical keyword (the nearest
    container's scroll behaviour already stamped
    on the blocks inside it); this re-checks it
    with the shared normalizer so the declaration
    is uninjectable by construction, whatever a
    hand-built block carries, and a stated
    auto/reset rides as nothing, leaving the
    words plain. The glide only shows where the
    block is a scroll container — a stated
    ``overflow: scroll`` or ``auto`` whose
    contents exceed its box — so a plain block
    changes nothing visible, and a reader's
    reduced-motion preference stays the
    browser's and the user's setting, never
    modeled or overridden here. The print
    stylesheet's ``scroll-behavior:auto!important``
    still wins over this declaration, so paper
    stays still."""
    stated = normalize_scroll_behavior(
        getattr(block, "scroll_behavior", ""))
    if stated:
        return [f"scroll-behavior:{stated}"]
    return []


def _overscroll_behavior_declarations(
        block: object) -> list:
    """The block's stated overscroll behaviour as
    one fixed style declaration: a scrolling
    panel keeps its scroll to itself at its edge
    instead of chaining the gesture to the page
    around it, as the book asked. Extraction
    already reduces the overscroll behaviour to
    the canonical keyword or pair (the nearest
    container's overscroll behaviour already
    stamped on the blocks inside it); this
    re-checks it with the shared normalizer so
    the declaration is uninjectable by
    construction, whatever a hand-built block
    carries, and a stated auto/reset rides as
    nothing, leaving the words plain. The
    containment only shows where the block is a
    scroll container — a stated ``overflow:
    scroll`` or ``auto`` whose contents exceed
    its box — so a plain block changes nothing
    visible. The print stylesheet's
    ``overscroll-behavior:auto!important`` still
    wins over this declaration, so paper stays
    still."""
    stated = normalize_overscroll_behavior(
        getattr(block, "overscroll_behavior", ""))
    if stated:
        return [f"overscroll-behavior:{stated}"]
    return []


def _scroll_snap_type_declarations(
        block: object) -> list:
    """The block's stated scroll snap type as
    one fixed style declaration: a scrolling
    panel or carousel settles on its snap
    positions instead of stopping between them,
    as the book asked. Extraction already
    reduces the scroll snap type to the
    canonical axis-and-strictness pair (the
    nearest container's scroll snap type
    already stamped on the blocks inside it);
    this re-checks it with the shared
    normalizer so the declaration is
    uninjectable by construction, whatever a
    hand-built block carries, and a stated
    none/reset rides as nothing, leaving the
    words plain. The snapping only shows where
    the block is a scroll container — a stated
    ``overflow: scroll`` or ``auto`` whose
    contents exceed its box — and where its
    contents state snap positions of their own
    (``scroll-snap-align``,
    ``scroll-snap-stop``, ``scroll-margin``, and
    ``scroll-padding``, carried beside this),
    so a plain
    block changes nothing visible. The print
    stylesheet's
    ``scroll-snap-type:none!important`` still
    wins over this declaration, so paper stays
    still."""
    stated = normalize_scroll_snap_type(
        getattr(block, "scroll_snap_type", ""))
    if stated:
        return [f"scroll-snap-type:{stated}"]
    return []


def _scroll_snap_align_declarations(
        block: object) -> list:
    """The block's stated scroll snap alignment
    as one fixed style declaration: a panel or
    page inside a snapping carousel settles at
    its start, its end, or its centre, as the
    book asked. Extraction already reduces the
    alignment to the canonical keyword or keyword
    pair (the nearest container's alignment
    already stamped on the blocks inside it);
    this re-checks it with the shared normalizer
    so the declaration is uninjectable by
    construction, whatever a hand-built block
    carries, and a stated none/reset rides as
    nothing, leaving the words plain. The
    alignment only shows where the block sits
    inside a scroll container that states a
    scroll snap type, so a plain block changes
    nothing visible. The print stylesheet's
    ``scroll-snap-align:none!important`` still
    wins over this declaration, so paper stays
    still."""
    stated = normalize_scroll_snap_align(
        getattr(block, "scroll_snap_align", ""))
    if stated:
        return [f"scroll-snap-align:{stated}"]
    return []


def _scroll_snap_stop_declarations(
        block: object) -> list:
    """The block's stated scroll snap stop as one
    fixed style declaration: a fast flick through
    a snapping carousel must stop at this panel
    or page instead of skipping over it, as the
    book asked. Extraction already reduces the
    stop to the canonical keyword (the nearest
    container's stop already stamped on the
    blocks inside it); this re-checks it with the
    shared normalizer so the declaration is
    uninjectable by construction, whatever a
    hand-built block carries, and a stated
    normal/reset rides as nothing, leaving the
    words plain. The stop only shows where the
    block sits inside a scroll container that
    states a scroll snap type and the block
    states a scroll snap alignment, so a plain
    block changes nothing visible. The print
    stylesheet's
    ``scroll-snap-stop:normal!important`` still
    wins over this declaration, so paper stays
    still."""
    stated = normalize_scroll_snap_stop(
        getattr(block, "scroll_snap_stop", ""))
    if stated:
        return [f"scroll-snap-stop:{stated}"]
    return []


def _scroll_margin_declarations(
        block: object) -> list:
    """The block's stated scroll margin as one
    fixed style declaration: the clear space the
    book asked to keep around the block when it
    is scrolled or snapped into view, so it does
    not land flush against the edge of its scroll
    container or under a fixed header.
    Extraction already reduces the margin — the
    shorthand and its longhands alike — to the
    bounded canonical shorthand (the nearest
    container's margin already stamped on the
    blocks inside it); this re-checks it with the
    shared normalizer so the declaration is
    uninjectable by construction, whatever a
    hand-built block carries, and a stated
    all-zero/reset rides as nothing, leaving the
    words plain. The margin only shows where the
    block is scrolled or snapped into view, so a
    plain block changes nothing visible at rest.
    The print stylesheet's
    ``scroll-margin:0!important`` still wins over
    this declaration, so paper keeps no clear
    space for a scroll that never happens."""
    stated = normalize_scroll_margin(
        getattr(block, "scroll_margin", ""))
    if stated:
        return [f"scroll-margin:{stated}"]
    return []


def _scroll_padding_declarations(
        block: object) -> list:
    """The block's stated scroll padding as one
    fixed style declaration: the clear space
    the book asked to keep inside the block's
    own edges when its contents are scrolled or
    snapped into view, so a snapped page does
    not land flush against the edge or under a
    fixed header inside the panel. Extraction
    already reduces the padding — the shorthand
    and its longhands alike — to the bounded
    canonical shorthand (the nearest
    container's padding already stamped on the
    blocks inside it); this re-checks it with
    the shared normalizer so the declaration is
    uninjectable by construction, whatever a
    hand-built block carries, and a stated
    all-``auto``/all-zero/reset rides as
    nothing, leaving the words plain. The
    padding only shows where the block is
    itself a scroll container and its contents
    are scrolled or snapped into view, so a
    plain block changes nothing visible at
    rest. The print stylesheet's
    ``scroll-padding:auto!important`` still
    wins over this declaration, so paper keeps
    no clear space for a scroll that never
    happens."""
    stated = normalize_scroll_padding(
        getattr(block, "scroll_padding", ""))
    if stated:
        return [f"scroll-padding:{stated}"]
    return []


def _scrollbar_width_declarations(
        block: object) -> list:
    """The block's stated scrollbar width as one
    fixed style declaration: the slim or hidden
    bar a scrolling panel or code block asked
    for, as the book stated it. Extraction
    already reduces the width to the canonical
    keyword (the nearest container's width
    already stamped on the blocks inside it);
    this re-checks it with the shared
    normalizer so the declaration is
    uninjectable by construction, whatever a
    hand-built block carries, and a stated
    auto/reset rides as nothing, leaving the
    words plain. The width only shows where
    the block is itself a scroll container — a
    stated ``overflow: scroll`` or ``auto``
    whose contents exceed its box — so a plain
    block changes nothing visible, and
    ``none`` hides the bar only there, never
    the words. The print stylesheet's
    ``scrollbar-width:auto!important`` still
    wins over this declaration, so paper keeps
    no bar at all."""
    stated = normalize_scrollbar_width(
        getattr(block, "scrollbar_width", ""))
    if stated:
        return [f"scrollbar-width:{stated}"]
    return []


def _scrollbar_color_declarations(
        block: object) -> list:
    """The block's stated scrollbar colours as
    one fixed style declaration: the thumb and
    track colours a scrolling panel or code
    block asked for, as the book stated them.
    Extraction already reduces the pair to two
    canonical colours (the nearest container's
    pair already stamped on the blocks inside
    it); this re-checks it with the shared
    normalizer so the declaration is
    uninjectable by construction, whatever a
    hand-built block carries, and a stated
    auto/reset rides as nothing, leaving the
    words plain. The colours only show where
    the block is itself a scroll container, so
    a plain block changes nothing visible and
    the words are never hidden. The print
    stylesheet's
    ``scrollbar-color:auto!important`` still
    wins over this declaration, so paper keeps
    no bar at all."""
    stated = normalize_scrollbar_color(
        getattr(block, "scrollbar_color", ""))
    if stated:
        return [f"scrollbar-color:{stated}"]
    return []


def _scrollbar_gutter_declarations(
        block: object) -> list:
    """The block's stated scrollbar gutter as
    one fixed style declaration: the reserved
    scrollbar space a scrolling panel or code
    block asked for, as the book stated it.
    Extraction already reduces the gutter to
    its canonical form (the nearest
    container's gutter already stamped on the
    blocks inside it); this re-checks it with
    the shared normalizer so the declaration
    is uninjectable by construction, whatever
    a hand-built block carries, and a stated
    auto/reset rides as nothing, leaving the
    words plain. The gutter only shows where
    the block is itself a scroll container,
    so a plain block changes nothing visible
    and the words are never hidden. The print
    stylesheet's
    ``scrollbar-gutter:auto!important`` still
    wins over this declaration, so paper
    reserves no space for a bar that never
    shows."""
    stated = normalize_scrollbar_gutter(
        getattr(block, "scrollbar_gutter", ""))
    if stated:
        return [f"scrollbar-gutter:{stated}"]
    return []


def _cursor_declarations(block: object) -> list:
    """The block's stated pointer shape as one
    fixed style declaration: the pointing
    hand, magnifier, or question mark an
    interactive panel or figure asked for,
    as the book stated it. Extraction
    already reduces the pointer to its
    canonical keyword (the nearest
    container's pointer already stamped on
    the blocks inside it); this re-checks
    it with the shared normalizer so the
    declaration is uninjectable by
    construction, whatever a hand-built
    block carries, and a stated auto/reset
    rides as nothing, leaving the reader's
    own pointer over the words. The pointer
    only changes its shape over the block;
    the words are never hidden or moved.
    The print stylesheet's
    ``cursor:auto!important`` still wins
    over this declaration, so paper carries
    no pointer at all."""
    stated = normalize_cursor(
        getattr(block, "cursor", ""))
    if stated:
        return [f"cursor:{stated}"]
    return []


def _user_select_declarations(block: object) -> list:
    """The block's stated text selection as
    one fixed style declaration: the
    unselectable label, one-click line, or
    contained selection the book asked
    for, as the book stated it. Extraction
    already reduces the selection to its
    canonical keyword (the nearest
    container's selection already stamped
    on the blocks inside it); this
    re-checks it with the shared
    normalizer so the declaration is
    uninjectable by construction, whatever
    a hand-built block carries, and a
    stated auto/reset rides as nothing,
    leaving the reader's own selection
    over the words. A stated ``none`` only
    stops the words being selected; they
    stay on the page and the reader's own
    controls outside the block are
    unaffected. The print stylesheet's
    ``user-select:auto!important`` still
    wins over this declaration, so printed
    words stay selectable and copyable."""
    stated = normalize_user_select(
        getattr(block, "user_select", ""))
    if stated:
        return [f"user-select:{stated}"]
    return []


def _touch_action_declarations(block: object) -> list:
    """The block's stated touch action as
    one fixed style declaration: the
    gestures the book asked the browser to
    handle itself over the block, or leave
    to the page, as the book stated them.
    Extraction already reduces the touch
    action to its canonical form (the
    nearest container's touch action
    already stamped on the blocks inside
    it); this re-checks it with the shared
    normalizer so the declaration is
    uninjectable by construction, whatever
    a hand-built block carries, and a
    stated auto/reset rides as nothing,
    leaving the browser's own handling of
    every gesture over the words. A stated
    ``none`` only changes which gestures
    the browser handles over that block;
    the words stay on the page and the
    reader's own controls outside the
    block are unaffected. The print
    stylesheet's
    ``touch-action:auto!important`` still
    wins over this declaration, so paper
    carries no touch action at all."""
    stated = normalize_touch_action(
        getattr(block, "touch_action", ""))
    if stated:
        return [f"touch-action:{stated}"]
    return []


def _font_feature_settings_declarations(
        block: object) -> list:
    """The block's stated font feature
    settings as one fixed style declaration:
    the OpenType switches the book asked
    the font to flip for the block's words,
    as the book stated them. Extraction
    already reduces the settings to their
    canonical list (the nearest container's
    settings already stamped on the blocks
    inside it); this re-checks them with
    the shared normalizer so the
    declaration is uninjectable by
    construction, whatever a hand-built
    block carries, and a stated
    normal/reset rides as nothing, leaving
    the font's own default features over
    the words. The settings only change
    which glyphs the font shows; the words
    stay on the page and the reader's own
    controls outside the block are
    unaffected. The print stylesheet's
    ``font-feature-settings:normal!important``
    still wins over this declaration, so
    paper carries the font's defaults."""
    stated = normalize_font_feature_settings(
        getattr(block, "font_feature_settings", ""))
    if stated:
        # Single quotes around each tag: the
        # declaration rides inside a
        # double-quoted style attribute, where
        # the canonical form's double quotes
        # would end the attribute and lose the
        # settings.
        return ["font-feature-settings:"
                + stated.replace('"', "'")]
    return []


def _font_variation_settings_declarations(
        block: object) -> list:
    """The block's stated font variation
    settings as one fixed style declaration:
    the variable-font axis positions the
    book asked for the block's words, as the
    book stated them. Extraction already
    reduces the settings to their canonical
    list (the nearest container's settings
    already stamped on the blocks inside
    it); this re-checks them with the shared
    normalizer so the declaration is
    uninjectable by construction, whatever a
    hand-built block carries, and a stated
    normal/reset rides as nothing, leaving
    the font's own default axis positions
    over the words. The settings only change
    which glyphs the font shows; the words
    stay on the page and the reader's own
    controls outside the block are
    unaffected. The print stylesheet's
    ``font-variation-settings:normal!important``
    still wins over this declaration, so
    paper carries the font's defaults."""
    stated = normalize_font_variation_settings(
        getattr(block, "font_variation_settings", ""))
    if stated:
        # Single quotes around each tag, as
        # with the feature settings, and the
        # three characters an axis tag may
        # carry that an attribute value would
        # otherwise read as markup or an entity
        # escaped, so the browser hands the
        # CSS parser the tag as stated.
        emitted = (stated.replace('"', "'")
                   .replace("&", "&amp;")
                   .replace("<", "&lt;")
                   .replace(">", "&gt;"))
        return [f"font-variation-settings:{emitted}"]
    return []


def _font_language_override_declarations(
        block: object) -> list:
    """The block's stated font language
    override as one fixed style
    declaration: the OpenType language
    system the book asked the font to use
    for the block's words, as the book
    stated it. Extraction already reduces
    the override to its canonical tag (the
    nearest container's override already
    stamped on the blocks inside it); this
    re-checks it with the shared
    normalizer so the declaration is
    uninjectable by construction, whatever
    a hand-built block carries, and a
    stated normal/reset rides as nothing,
    leaving the language system the
    passage's own language picks. The
    override only changes which glyphs the
    font shows; the words stay on the page
    and the reader's own controls outside
    the block are unaffected. The print
    stylesheet's
    ``font-language-override:normal!important``
    still wins over this declaration, so
    paper carries the passage's own
    language system."""
    stated = normalize_font_language_override(
        getattr(block, "font_language_override", ""))
    if stated:
        # Single quotes around the tag: the
        # declaration rides inside a
        # double-quoted style attribute,
        # where the canonical form's double
        # quotes would end the attribute and
        # lose the override.
        return ["font-language-override:"
                + stated.replace('"', "'")]
    return []


def _font_kerning_declarations(block: object) -> list:
    """The block's stated font kerning as
    one fixed style declaration: whether
    the font's own kerning pairs shape the
    block's words, as the book stated it.
    Extraction already reduces the kerning
    to its canonical keyword (the nearest
    container's kerning already stamped on
    the blocks inside it); this re-checks
    it with the shared normalizer so the
    declaration is uninjectable by
    construction, whatever a hand-built
    block carries, and a stated auto/reset
    rides as nothing, leaving the reader
    letting the font decide. The kerning
    only changes how closely the font fits
    the block's letters; the words stay on
    the page and the reader's own controls
    outside the block are unaffected. The
    print stylesheet's
    ``font-kerning:auto!important`` still
    wins over this declaration, so paper
    carries the font's own decision."""
    stated = normalize_font_kerning(
        getattr(block, "font_kerning", ""))
    if stated in ("normal", "none"):
        return [f"font-kerning:{stated}"]
    return []

def _box_decoration_break_declarations(
        block: object) -> list:
    """The block's stated box decoration
    break as one fixed style
    declaration: whether every fragment
    of the boxed block keeps the full
    border, padding, background, and
    shadow where the box breaks across
    lines or pages, as the book stated
    it. Extraction already reduces the
    break behaviour to the one
    canonical keyword (the nearest
    container's cloning already stamped
    on the blocks inside it); this
    re-checks it with the shared
    normalizer so the declaration is
    uninjectable by construction,
    whatever a hand-built block
    carries, and a stated slice/reset
    rides as nothing, leaving the
    reader cutting the decoration at
    the break. The keyword only shows
    where the block's decoration
    breaks; the words stay on the page
    and the reader's own controls
    outside the block are unaffected.
    The print stylesheet's
    ``box-decoration-break:slice!important``
    still wins over this declaration,
    so paper carries the plain sliced
    decoration."""
    stated = normalize_box_decoration_break(
        getattr(block, "box_decoration_break", ""))
    if stated:
        return [f"box-decoration-break:{stated}"]
    return []


def _hyphenate_character_declarations(
        block: object) -> list:
    """The block's stated hyphenation
    character as one fixed style
    declaration: the mark shown where a
    word breaks across lines, as the
    book stated it. Extraction already
    reduces the mark to its canonical
    quoted string (the nearest
    container's mark already stamped on
    the blocks inside it); this
    re-checks it with the shared
    normalizer so the declaration is
    uninjectable by construction,
    whatever a hand-built block
    carries, and a stated auto/reset
    rides as nothing, leaving the
    reader's own mark. The mark only
    shows where a word actually breaks;
    the words stay on the page and the
    reader's own controls outside the
    block are unaffected. The print
    stylesheet's
    ``hyphenate-character:auto!important``
    still wins over this declaration,
    so paper carries the reader's own
    mark."""
    stated = normalize_hyphenate_character(
        getattr(block, "hyphenate_character", ""))
    if stated:
        # Single quotes around the mark:
        # the declaration rides inside a
        # double-quoted style attribute,
        # where the canonical form's
        # double quotes would end the
        # attribute and lose the mark.
        return ["hyphenate-character:"
                + stated.replace('"', "'")]
    return []


def _initial_letter_declarations(
        block: object) -> list:
    """The block's stated initial letter
    as one fixed style declaration: how
    many lines the first letter spans
    and how far it sinks, as the book
    stated it. Extraction already
    reduces the size to its canonical
    form (the nearest container's size
    already stamped on the blocks inside
    it); this re-checks it with the
    shared normalizer so the declaration
    is uninjectable by construction,
    whatever a hand-built block carries,
    and a stated normal/reset rides as
    nothing, leaving the first letter at
    the text's own size. The size only
    ever sizes a first letter the book
    itself marks — no letter is
    invented or moved — and where the
    browser does not support the
    property the block reads plain; the
    words stay on the page and the
    reader's own controls outside the
    block are unaffected. The print
    stylesheet's
    ``initial-letter:normal!important``
    still wins over this declaration, so
    paper carries the plain first
    letter."""
    stated = normalize_initial_letter(
        getattr(block, "initial_letter", ""))
    if stated:
        return [f"initial-letter:{stated}"]
    return []


def _text_box_trim_declarations(
        block: object) -> list:
    """The block's stated text box trim
    as one fixed style declaration:
    whether the extra leading space
    above its first line, below its
    last, or both is trimmed away, as
    the book stated it. Extraction
    already reduces the trim to the one
    canonical keyword (the nearest
    container's trim already stamped on
    the blocks inside it); this
    re-checks it with the shared
    normalizer so the declaration is
    uninjectable by construction,
    whatever a hand-built block carries,
    and a stated none/reset rides as
    nothing, leaving the block with its
    full leading. The trim only ever
    takes leading space away — no word
    is moved or hidden — and where the
    browser does not support the
    property the block reads with its
    full leading; the words stay on the
    page and the reader's own controls
    outside the block are unaffected.
    The print stylesheet's
    ``text-box-trim:none!important``
    still wins over this declaration, so
    paper carries the full leading."""
    stated = normalize_text_box_trim(
        getattr(block, "text_box_trim", ""))
    if stated:
        return [f"text-box-trim:{stated}"]
    return []


def _text_box_edge_declarations(
        block: object) -> list:
    """The block's stated text box edge
    as one fixed style declaration:
    which edge of the text a trim aligns
    the block's box to — the over edge
    then the under, or the one keyword
    naming both — as the book stated it.
    Extraction already reduces the edge
    to its canonical form (the nearest
    container's edge already stamped on
    the blocks inside it); this
    re-checks it with the shared
    normalizer so the declaration is
    uninjectable by construction,
    whatever a hand-built block carries,
    and a stated auto/reset rides as
    nothing, leaving the browser to
    choose the edge. The edge only ever
    chooses where a trim aligns — no
    word is moved or hidden — and where
    the browser does not support the
    property (or no trim is stated) the
    block reads as before; the words
    stay on the page and the reader's
    own controls outside the block are
    unaffected. The print stylesheet's
    ``text-box-edge:auto!important``
    still wins over this declaration, so
    paper carries the browser's edge."""
    stated = normalize_text_box_edge(
        getattr(block, "text_box_edge", ""))
    if stated:
        return [f"text-box-edge:{stated}"]
    return []


def _margin_trim_declarations(
        block: object) -> list:
    """The block's stated margin trim as
    one fixed style declaration: which of
    the container's edges its children's
    margins are trimmed at — block-start,
    block-end, inline-start, inline-end,
    in canonical order — as the book
    stated it. Extraction already reduces
    the trim to the canonical combination
    (the nearest container's trim already
    stamped on the blocks inside it); this
    re-checks it with the shared
    normalizer so the declaration is
    uninjectable by construction, whatever
    a hand-built block carries, and a
    stated none/reset rides as nothing,
    leaving child margins standing. The
    trim only ever takes child margin
    space away at the container's edges —
    no word is moved or hidden — and
    where the browser does not support
    the property the block reads with its
    margins standing; the words stay on
    the page and the reader's own
    controls outside the block are
    unaffected. The print stylesheet's
    ``margin-trim:none!important`` still
    wins over this declaration, so paper
    carries the standing margins."""
    stated = normalize_margin_trim(
        getattr(block, "margin_trim", ""))
    if stated:
        return [f"margin-trim:{stated}"]
    return []


def _initial_letter_align_declarations(
        block: object) -> list:
    """The block's stated initial letter
    alignment as one fixed style
    declaration: how the drop cap the
    book set — the first letter sized by
    ``initial-letter`` — aligns against
    the text beside it, alphabetic,
    hanging, or ideographic, as the book
    stated it. Extraction already reduces
    the alignment to the one canonical
    keyword (the nearest container's
    alignment already stamped on the
    blocks inside it); this re-checks it
    with the shared normalizer so the
    declaration is uninjectable by
    construction, whatever a hand-built
    block carries, and a stated
    auto/reset rides as nothing, leaving
    the automatic alignment chosen from
    the letter's own script. The
    alignment only ever aligns a first
    letter the book itself marks — no
    letter is invented or moved — and
    where the browser does not support
    the property the block reads at the
    automatic alignment; the words stay
    on the page and the reader's own
    controls outside the block are
    unaffected. The print stylesheet's
    ``initial-letter-align:auto!important``
    still wins over this declaration, so
    paper carries the automatic
    alignment."""
    stated = normalize_initial_letter_align(
        getattr(block, "initial_letter_align", ""))
    if stated:
        return [f"initial-letter-align:{stated}"]
    return []


def _font_palette_declarations(
        block: object) -> list:
    """The block's stated font palette as
    one fixed style declaration: which
    palette of a colour font the text is
    drawn with — the font's own light or
    dark palette, or a custom palette
    name the book states — as the book
    stated it. Extraction already
    reduces the palette to the one
    canonical keyword or bounded custom
    name (the nearest container's
    palette already stamped on the
    blocks inside it, a stated ``normal``
    reset riding as itself); this
    re-checks it with the shared
    normalizer so the declaration is
    uninjectable by construction,
    whatever a hand-built block carries.
    The ``@font-palette-values``
    definitions that would define a
    custom name are not read, so the
    browser resolves a stated name only
    if it is defined there, and an
    undefined name leaves the font's own
    palette standing. The palette only
    ever chooses among the colour font's
    own palettes — no colour is invented
    and no word is moved or hidden — and
    where the browser or the font does
    not support the property the block
    reads in the font's own palette; the
    words stay on the page and the
    reader's own controls outside the
    block are unaffected. The print
    stylesheet's
    ``font-palette:normal!important``
    still wins over this declaration, so
    paper carries the font's own
    palette."""
    stated = normalize_font_palette(
        getattr(block, "font_palette", ""))
    if stated:
        return [f"font-palette:{stated}"]
    return []


def _overflow_anchor_declarations(
        block: object) -> list:
    """The block's stated scroll
    anchoring as one fixed style
    declaration: whether the browser
    may hold the scroll position
    against this block when content
    above it changes size — a stated
    ``none`` stilling that anchoring,
    as a chat-like or log-like
    passage a book sets so the view
    must not jump — as the book
    stated it. Extraction already
    reduces the anchoring to the one
    canonical keyword (the nearest
    container's ``none`` already
    stamped on the blocks inside it,
    a stated ``auto`` reset riding
    as nothing, leaving the
    browser's own anchoring
    standing); this re-checks it
    with the shared normalizer so
    the declaration is uninjectable
    by construction, whatever a
    hand-built block carries. The
    anchoring only ever tells the
    browser whether it may hold the
    scroll position against this
    block — no word is moved or
    hidden — and where the browser
    does not support the property
    the block anchors as before; the
    words stay on the page and the
    reader's own controls outside
    the block are unaffected. The
    print stylesheet's
    ``overflow-anchor:auto!important``
    still wins over this
    declaration, so paper carries
    the browser's own anchoring."""
    stated = normalize_overflow_anchor(
        getattr(block, "overflow_anchor", ""))
    if stated:
        return [f"overflow-anchor:{stated}"]
    return []


def _hyphenate_limit_chars_declarations(
        block: object) -> list:
    """The block's stated hyphenation
    limits as one fixed style
    declaration: how short a word may
    be and still break across lines,
    and how few characters may be left
    before and after the break, as the
    book stated them. Extraction
    already reduces the limits to the
    canonical one to three integers
    (the nearest container's limits
    already stamped on the blocks
    inside it, a stated ``auto`` reset
    riding as nothing, leaving the
    reader's own limits standing);
    this re-checks them with the
    shared normalizer so the
    declaration is uninjectable by
    construction, whatever a
    hand-built block carries. The
    limits only govern where a word
    may break — no word is moved or
    hidden — and where the browser
    does not support the property the
    block breaks by the browser's own
    limits; the words stay on the page
    and the reader's own controls
    outside the block are unaffected.
    The print stylesheet's
    ``hyphenate-limit-chars:auto!important``
    still wins over this declaration,
    so paper carries the reader's own
    limits."""
    stated = normalize_hyphenate_limit_chars(
        getattr(block, "hyphenate_limit_chars", ""))
    if stated:
        return [f"hyphenate-limit-chars:{stated}"]
    return []


def _hyphenate_limit_lines_declarations(
        block: object) -> list:
    """The block's stated
    consecutive-hyphenated-line limit
    as one fixed style declaration:
    how many lines in a row may end
    with a hyphen before the next
    line must break whole, as the
    book stated it. Extraction
    already reduces the limit to the
    canonical integer (the nearest
    container's limit already stamped
    on the blocks inside it, a stated
    ``no-limit`` reset riding as
    nothing, leaving no cap standing);
    this re-checks it with the shared
    normalizer so the declaration is
    uninjectable by construction,
    whatever a hand-built block
    carries. The limit only governs
    how many lines in a row may end
    hyphenated — no word is moved or
    hidden — and where the browser
    does not support the property the
    block breaks by the browser's own
    limit; the words stay on the page
    and the reader's own controls
    outside the block are unaffected.
    The print stylesheet's
    ``hyphenate-limit-lines:no-limit!important``
    still wins over this declaration,
    so paper carries no cap."""
    stated = normalize_hyphenate_limit_lines(
        getattr(block, "hyphenate_limit_lines", ""))
    if stated:
        return [f"hyphenate-limit-lines:{stated}"]
    return []


def _hyphenate_limit_zone_declarations(
        block: object) -> list:
    """The block's stated
    hyphenation zone as one fixed
    style declaration: the space at
    the end of a line within which
    hyphenation is avoided, as the
    book stated it. Extraction
    already reduces the zone to the
    bounded canonical length or
    percentage (the nearest
    container's zone already
    stamped on the blocks inside
    it, a stated zero reset riding
    as nothing, leaving no zone
    standing); this re-checks it
    with the shared normalizer so
    the declaration is uninjectable
    by construction, whatever a
    hand-built block carries. The
    zone only governs whether a
    word near the line's end may
    break — no word is moved or
    hidden — and where the browser
    does not support the property
    the block breaks by the
    browser's own zone; the words
    stay on the page and the
    reader's own controls outside
    the block are unaffected. The
    print stylesheet's
    ``hyphenate-limit-zone:0!important``
    still wins over this
    declaration, so paper carries
    no zone."""
    stated = normalize_hyphenate_limit_zone(
        getattr(block, "hyphenate_limit_zone", ""))
    if stated:
        return [f"hyphenate-limit-zone:{stated}"]
    return []


def _outline_declarations(block: object) -> list:
    """The block's stated outline as fixed style
    declarations: a boxed aside's ring shows around
    the panel its border or shading already shows,
    set off the box by its stated offset where one
    rides with it, instead of flattening to the
    reader's ringless one. Extraction already
    reduces the outline to one bounded canonical
    value (a width clamped to 0–0.5em or a width
    keyword, an allowlisted style, a bounded
    colour, an offset clamped to ±1em, the nearest
    container's outline already stamped on the
    blocks inside it); this re-checks both with the
    shared normalizers so the declarations are
    uninjectable by construction, whatever a
    hand-built block carries, and a stated
    none/reset rides as nothing, leaving no ring.
    An offset stated without a visible outline
    shows nothing and rides as nothing too. On a
    block with no border or shading the ring stands
    around the block's own box, as in a browser."""
    outline = normalize_outline(
        getattr(block, "outline", ""))
    if not outline:
        return []
    declarations = [f"outline:{outline}"]
    offset = normalize_outline_offset(
        getattr(block, "outline_offset", ""))
    if offset:
        declarations.append(
            f"outline-offset:{offset}")
    return declarations


def _clear_declarations(block: object) -> list:
    """The block's stated clear as one fixed style
    declaration: the heading after a pull quote starts below
    it instead of wrapping beside it. Extraction already
    reduces the clear to one of three words and never keeps
    any CSS text; this checks again so the declaration is
    uninjectable by construction, whatever a hand-built
    block carries."""
    clear = getattr(block, "clear", "")
    if clear in ("left", "right", "both"):
        return [f"clear:{clear}"]
    return []


def _width_declarations(block: object) -> list:
    """The block's stated width constraints as fixed style
    declarations: a poem set to a narrow measure keeps
    that measure instead of flattening to the reader's
    whole column, and a stanza asking for a least width
    keeps it where the column allows. Extraction already
    reduces each constraint to one bounded canonical
    length (a maximum clamped to 8–60em or 15–100%, a
    minimum to 0–32em or 0–100%; a logical size the book
    stated — ``inline-size`` in horizontal writing,
    ``block-size`` in vertical — already rides here as
    the physical width it names); this re-checks both
    with the shared normalizers so the declarations are
    uninjectable by construction, whatever a hand-built
    block carries. A minimum is further capped at the
    column it sits in — ``min(<value>,100%)`` — so it can
    never force horizontal overflow on a narrow screen,
    where a stated maximum simply gives way to the
    screen the same way."""
    declarations = []
    width = normalize_width(
        getattr(block, "width", ""))
    if width:
        declarations.append(
            f"width:min({width},100%)")
    max_width = normalize_max_width(
        getattr(block, "max_width", ""))
    if max_width:
        declarations.append(f"max-width:{max_width}")
    min_width = normalize_min_width(
        getattr(block, "min_width", ""))
    if min_width:
        declarations.append(
            f"min-width:min({min_width},100%)")
    return declarations


def _height_declarations(block: object) -> list:
    """The block's stated height constraints as fixed style
    declarations: a boxed panel keeps the height the book
    states instead of flattening to its words alone.
    Extraction already reduces each constraint to one
    bounded canonical length (an exact height clamped to
    2–40em or 10–100%, a maximum to 6–80em or 15–100%, a
    minimum to 0–24em or 0–100%; a logical size the book
    stated — ``block-size`` in horizontal writing,
    ``inline-size`` in vertical — already rides here as
    the physical height it names); this re-checks each
    with the shared normalizers so the declarations are
    uninjectable by construction, whatever a hand-built
    block carries. A stated exact height is shown as a
    floor — ``min-height`` — never as ``height`` itself,
    so a block whose words need more room grows instead
    of clipping them or spilling them over what follows;
    beside a stated minimum the larger floor stands, as
    in a browser. Either floor is further capped at
    60% of the viewport height, so no book can force a
    screenful of blank space. A stated maximum is
    further capped at 80% of the viewport height and
    shown with ``overflow:auto``, so words past the
    maximum scroll inside the panel instead of spilling
    over what follows or being clipped away."""
    declarations = []
    floors = []
    min_height = normalize_min_height(
        getattr(block, "min_height", ""))
    if min_height:
        floors.append(min_height)
    height = normalize_height(
        getattr(block, "height", ""))
    if height:
        floors.append(height)
    if len(floors) == 2:
        declarations.append(
            f"min-height:min(max({floors[0]},"
            f"{floors[1]}),60vh)")
    elif floors:
        declarations.append(
            f"min-height:min({floors[0]},60vh)")
    max_height = normalize_max_height(
        getattr(block, "max_height", ""))
    if max_height:
        declarations.append(
            f"max-height:min({max_height},80vh)")
        declarations.append("overflow:auto")
    return declarations


def _vertical_spacing_declarations(block: object) -> list:
    """The block's stated vertical spacing as fixed
    style declarations: a section set apart by a stated
    gap, a boxed aside's breathing room, keeps it
    instead of flattening to the reader's own paragraph
    spacing. Extraction already reduces each side to
    one bounded canonical length (a margin clamped to
    0–6em or 0–20%, a padding to 0–4em or 0–15%; the
    logical block spellings already ride here as the
    top/bottom they name, a container's spacing already
    stamped on its first/last block); this re-checks
    each with the shared normalizers so the
    declarations are uninjectable by construction,
    whatever a hand-built block carries, and a stated
    zero/reset rides as nothing, leaving the reader's
    own spacing in place. A stated page break's fixed
    gap still stands over a stated top margin (it is
    emitted after this), so a fresh page never starts
    flush in the continuous column."""
    declarations = []
    for prop, normalize in (
            ("margin-top", normalize_margin_top),
            ("margin-bottom", normalize_margin_bottom),
            ("padding-top", normalize_padding_top),
            ("padding-bottom", normalize_padding_bottom)):
        value = normalize(getattr(
            block, prop.replace("-", "_"), ""))
        if value:
            declarations.append(f"{prop}:{value}")
    return declarations


def _page_break_declarations(block: object) -> list:
    """The block's stated page break as fixed style
    declarations: the part title the book starts on a
    fresh page stands apart from what precedes it — a real
    page break where the reader is paged or printed, and
    one fixed gap in the continuous column, where
    ``break-before`` alone would show nothing. Extraction
    already reduces the break to one bit and never keeps
    any CSS text; this checks again (the bit itself, not
    mere truthiness) so the declarations are uninjectable
    by construction, whatever a hand-built block carries."""
    if getattr(block, "page_break_before", False) is True:
        return ["break-before:page", "margin-top:3em"]
    return []


# The only multi-column kinds a block or cell may carry,
# mirroring extraction's allowlist: a stated count of
# 2-4, a bucketed stated width, or both, with the
# stated rule between the columns after a colon when
# the book states a visible one and the stated gap
# step after a tilde when it states one other than
# this reader's default — or ``span``, the block the
# book sets across every column, which carries no
# declarations of its own and reads at the full
# width between the column boxes it interrupts.
_COLUMN_RULE_STYLES = (
    "solid", "dotted", "dashed", "double", "groove",
    "ridge", "inset", "outset")
_COLUMN_RULE_WIDTHS = ("thin", "medium", "thick")
_COLUMN_BASE_KINDS = (
    {str(count) for count in (2, 3, 4)}
    | {f"w{step}" for step in (10, 14, 18, 24)}
    | {f"{count}w{step}" for count in (2, 3, 4)
       for step in (10, 14, 18, 24)})
_COLUMN_GAP_STEPS = ("g0", "g05", "g1", "g3", "g4")
_COLUMN_GAP_EM = {"g0": "0", "g05": "0.5", "g1": "1",
                  "g3": "3", "g4": "4"}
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


def _columns_kind(block: object) -> str:
    """The block's stated multi-column kind, re-checked
    against the allowlist, or "" — extraction already
    reduces the book's ``column-count``/``column-width``/
    ``columns``, its ``column-rule``/``column-gap``/
    ``column-fill``, and its ``column-span`` to one
    kind and
    never keeps any CSS text; this checks again so the
    declarations below are uninjectable by construction,
    whatever a hand-built block carries."""
    kind = getattr(block, "columns", "")
    return kind if kind in _COLUMN_KINDS else ""


def _columns_declarations(block: object) -> list:
    """The block's (or cell's) stated multi-column
    layout as fixed style declarations: the stated
    count (or, for a width alone, at most four) with
    the stated width step as the least width a column
    may take — 14em when the book stated a count alone
    — so on a narrow screen the columns give way to
    fewer, wider ones instead of squeezing, the
    stated gap at its bucketed step (this reader's
    two-em default when the book states none, or
    states that step), and the stated rule between
    the columns at its bucketed width and style in
    the reader's own text color (the book's stated
    color is never kept) when the kind carries one,
    and the stated fill (``auto`` filling each column
    in turn, ``balance-all`` balancing even across a
    spanner; the initial ``balance`` is this reader's
    own default and rides unstated) when it carries
    one. Only the allowlisted kind is read, so the
    rule, gap, and fill show only where the columns
    themselves
    do, and a ``span`` block — set across the
    columns, not in them — carries none."""
    kind = _columns_kind(block)
    if not kind or kind == "span":
        return []
    kind, _, fill = kind.partition("=")
    kind, _, gap = kind.partition("~")
    gap_em = _COLUMN_GAP_EM.get(gap, "2")
    base, _, rule = kind.partition(":")
    if base.startswith("w"):
        declarations = ["column-count:4",
                        f"column-width:{base[1:]}em",
                        f"column-gap:{gap_em}em"]
    else:
        count, _, width = base.partition("w")
        declarations = [f"column-count:{count}",
                        f"column-width:{width or '14'}em",
                        f"column-gap:{gap_em}em"]
    if rule:
        rule_style, _, rule_width = rule.rpartition("-")
        if (rule_style in _COLUMN_RULE_STYLES
                and rule_width in _COLUMN_RULE_WIDTHS):
            declarations.append(
                f"column-rule:{rule_width} {rule_style} "
                "currentColor")
    if fill in _COLUMN_FILLS:
        declarations.append(f"column-fill:{fill}")
    return declarations


def _break_inside_declarations(block: object) -> list:
    """The block's (or cell's, or group's) stated
    keep-together as one fixed style declaration: the
    stanza, figure, quotation, row, or cell the book
    asks not to split stays whole where the reader is
    paged or printed, instead of breaking across the
    page or column. Extraction already reduces the
    value to one of three words and never keeps any
    CSS text; this checks again so the declaration is
    uninjectable by construction, whatever a hand-built
    block carries."""
    break_inside = getattr(block, "break_inside", "")
    if break_inside in ("avoid", "avoid-page",
                        "avoid-column"):
        return [f"break-inside:{break_inside}"]
    return []


def _orphans_widows_declarations(block: object) -> list:
    """The block's (or cell's, or group's) stated line
    counts as fixed style declarations: the paragraph
    the book asks not to strand one line at a page's
    or column's foot (``orphans``) or head
    (``widows``) keeps the fewest lines it states
    where the reader is paged or printed. Extraction
    already reduces each count to one allowlisted
    integer from 1 to 10 (a stated or inherited 2,
    the initial value, stamps nothing) and never
    keeps any CSS text; this checks again so the
    declarations are uninjectable by construction,
    whatever a hand-built block carries."""
    declarations = []
    for prop in ("orphans", "widows"):
        count = getattr(block, prop, "")
        if count in ("1", "3", "4", "5", "6", "7", "8",
                     "9", "10"):
            declarations.append(f"{prop}:{count}")
    return declarations


def _align_last_declarations(block: object) -> list:
    """The block's (or cell's, or group's) stated
    last-line alignment as one fixed style declaration:
    the justified paragraph whose last line the book
    centres, or the signature block whose last line it
    sets at the end, keeps that last line where the
    book set it instead of flattening to the reader's
    own. Extraction already reduces the value to one
    of six words (a stated or inherited ``auto``, the
    initial value, stamps nothing) and never keeps any
    CSS text; this checks again so the declaration is
    uninjectable by construction, whatever a hand-built
    block carries."""
    align_last = getattr(block, "align_last", "")
    if align_last in ("left", "right", "center",
                      "justify", "start", "end"):
        return [f"text-align-last:{align_last}"]
    return []


def _writing_mode_declarations(block: object) -> list:
    """The block's (or cell's) stated writing mode as fixed
    style declarations: a vertical block shows in
    vertical columns from the one fixed declaration its
    mode names, a stated horizontal block as horizontal
    lines (the reset a vertical container's nested
    passage needs). Extraction already reduces the mode
    to one of three words; this checks again so the
    declarations are uninjectable by construction,
    whatever a hand-built block carries. A vertical
    block also gets one fixed ``max-height`` and
    ``overflow-x:auto``: unbounded, a chapter-long
    vertical paragraph is a single strip taller than the
    screen inside the reader's horizontal column, while
    bounded at most of the viewport height its columns
    wrap sideways and scroll within the column instead
    of widening the page."""
    writing_mode = getattr(block, "writing_mode", "")
    if writing_mode in ("vertical-rl", "vertical-lr"):
        return [f"writing-mode:{writing_mode}",
                "max-height:70vh", "overflow-x:auto"]
    if writing_mode == "horizontal-tb":
        return ["writing-mode:horizontal-tb"]
    return []


def _text_orientation_declarations(block: object) -> list:
    """The block's (or cell's) stated text orientation
    as one fixed style declaration: a vertical block's
    glyphs show upright, mixed, or sideways as the book
    states (``mixed`` the reset a nested passage inside
    an upright or sideways container needs).
    Extraction already reduces the orientation to one
    of three words; this checks again so the
    declaration is uninjectable by construction,
    whatever a hand-built block carries."""
    text_orientation = getattr(block, "text_orientation", "")
    if text_orientation in ("upright", "mixed", "sideways"):
        return [f"text-orientation:{text_orientation}"]
    return []


def _text_combine_declarations(block: object) -> list:
    """The block's (or cell's) stated text combine
    as one fixed style declaration: a vertical
    block's short runs show combined horizontally
    inside the column (tate-chu-yoko) as the book
    states (``none`` the reset a nested passage
    inside a combined container needs).
    Extraction already reduces the combine to one
    of five values; this checks again so the
    declaration is uninjectable by construction,
    whatever a hand-built block carries."""
    text_combine = getattr(block, "text_combine", "")
    if text_combine in ("all", "none", "digits 2",
                        "digits 3", "digits 4"):
        return [f"text-combine-upright:{text_combine}"]
    return []


def _align_attr(block: object) -> str:
    """The block's stated alignment, last-line alignment,
    first-line indent, and preserved line breaks as one
    style attribute, or "".
    Extraction already reduces alignment to one of six words
    (the logical ``start``/``end`` included, set by the
    browser against the block's stated direction), indent to
    one of two, and white-space to one of four preserved
    words; this checks again so the attribute is uninjectable
    by construction, whatever a hand-built block carries; the
    line-break declaration is ``_break_declarations``' fixed
    one around the escaped text."""
    declarations = []
    align = getattr(block, "align", "")
    if align in ("left", "right", "center", "justify",
                 "start", "end"):
        declarations.append(f"text-align:{align}")
    declarations.extend(_align_last_declarations(block))
    declarations.extend(_indent_declarations(block))
    declarations.extend(_line_height_declarations(block))
    declarations.extend(_inset_declarations(block))
    declarations.extend(_shaded_declarations(block))
    declarations.extend(_bordered_declarations(block))
    declarations.extend(
        _border_radius_declarations(block))
    declarations.extend(_box_shadow_declarations(block))
    declarations.extend(_text_shadow_declarations(block))
    declarations.extend(_filter_declarations(block))
    declarations.extend(
        _transform_declarations(block))
    declarations.extend(
        _mix_blend_mode_declarations(block))
    declarations.extend(
        _background_blend_mode_declarations(block))
    declarations.extend(
        _isolation_declarations(block))
    declarations.extend(
        _box_decoration_break_declarations(block))
    declarations.extend(
        _hyphenate_character_declarations(block))
    declarations.extend(
        _initial_letter_declarations(block))
    declarations.extend(
        _text_box_trim_declarations(block))
    declarations.extend(
        _text_box_edge_declarations(block))
    declarations.extend(
        _margin_trim_declarations(block))
    declarations.extend(
        _initial_letter_align_declarations(block))
    declarations.extend(
        _font_palette_declarations(block))
    declarations.extend(
        _overflow_anchor_declarations(block))
    declarations.extend(
        _hyphenate_limit_chars_declarations(block))
    declarations.extend(
        _hyphenate_limit_lines_declarations(block))
    declarations.extend(
        _hyphenate_limit_zone_declarations(block))
    declarations.extend(
        _overflow_declarations(block))
    declarations.extend(
        _scroll_behavior_declarations(block))
    declarations.extend(
        _overscroll_behavior_declarations(block))
    declarations.extend(
        _scroll_snap_type_declarations(block))
    declarations.extend(
        _scroll_snap_align_declarations(block))
    declarations.extend(
        _scroll_snap_stop_declarations(block))
    declarations.extend(
        _scroll_margin_declarations(block))
    declarations.extend(
        _scroll_padding_declarations(block))
    declarations.extend(
        _scrollbar_width_declarations(block))
    declarations.extend(
        _scrollbar_color_declarations(block))
    declarations.extend(
        _scrollbar_gutter_declarations(block))
    declarations.extend(
        _cursor_declarations(block))
    declarations.extend(
        _user_select_declarations(block))
    declarations.extend(
        _touch_action_declarations(block))
    declarations.extend(
        _font_feature_settings_declarations(block))
    declarations.extend(
        _font_variation_settings_declarations(block))
    declarations.extend(
        _font_language_override_declarations(block))
    declarations.extend(
        _font_kerning_declarations(block))
    declarations.extend(_outline_declarations(block))
    declarations.extend(_clear_declarations(block))
    declarations.extend(_width_declarations(block))
    declarations.extend(_height_declarations(block))
    declarations.extend(
        _vertical_spacing_declarations(block))
    declarations.extend(_page_break_declarations(block))
    declarations.extend(_break_inside_declarations(block))
    declarations.extend(_orphans_widows_declarations(block))
    declarations.extend(_writing_mode_declarations(block))
    declarations.extend(
        _text_orientation_declarations(block))
    declarations.extend(
        _text_combine_declarations(block))
    declarations.extend(_break_declarations(block))
    if declarations:
        return ' style="' + ";".join(declarations) + '"'
    return ""


def _dir_attr(block: object) -> str:
    """The block's (or cell's) stated text direction as a
    ``dir`` attribute, or "". Extraction already reduces
    direction to one of two words; this re-checks it with
    the shared ``normalize_direction`` (a forged
    ``initial`` stating ``ltr`` again, ``inherit``/
    ``unset`` and every hostile value stating nothing) so
    the attribute is uninjectable by construction,
    whatever a hand-built block carries."""
    direction = normalize_direction(
        getattr(block, "direction", ""))
    if direction:
        return f' dir="{direction}"'
    return ""


def _stated_lang_attr(block: object) -> str:
    """The block's (or cell's) stated language as a
    ``lang`` attribute, or "". Extraction already reduces
    the book's ``lang``/``xml:lang`` claim to a short
    normalized tag; this re-validates it with the shared
    ``normalize_language_tag`` so the attribute is
    uninjectable by construction, whatever a hand-built
    block carries."""
    tag = normalize_language_tag(getattr(block, "language", ""))
    return f' lang="{tag}"' if tag else ""


def _block_html(block: object, inner: str) -> str:
    """One extracted block in the book's own structure: a heading
    below the chapter title's level, a quotation, a preformatted
    block, a scene break, or a plain paragraph, aligned as the
    book states. List items are grouped by the caller. The kind,
    alignment, direction, language, keep-together, writing
    mode, text orientation, and text combine are
    extraction's allowlists, never book markup."""
    kind = getattr(block, "kind", "p")
    if kind == "hr":
        # A scene break is a bare rule: its plain text
        # ("* * *", for search) is not shown, and no attribute
        # or style from the book rides along.
        return "<hr>"
    align = _align_attr(block)
    direction = _dir_attr(block)
    language = _stated_lang_attr(block)
    if kind in ("h1", "h2", "h3", "h4", "h5", "h6"):
        level = min(6, int(kind[1]) + 2)
        return (f"<h{level}{direction}{language}{align}>"
                f"{inner}</h{level}>")
    if kind == "blockquote":
        return (f"<blockquote{direction}{language}{align}>"
                f"<p>{inner}</p></blockquote>")
    if kind == "pre":
        return f"<pre{direction}{language}{align}>{inner}</pre>"
    return f"<p{direction}{language}{align}>{inner}</p>"


FOOTER_LINE = "LIV keeps, VOX speaks — copies live on volunteers' shelves."


def _page(title: str, body: str, body_class: str = "",
          language: str = "pt-BR") -> bytes:
    t = lambda source: translate(language, source)  # noqa: E731
    # body_class comes only from DisplaySettings.body_class(),
    # built from allowlisted words; escaped anyway so no caller
    # can smuggle an attribute through it.
    class_attr = f' class="{_esc(body_class)}"' if body_class else ""
    return (
        f"<!DOCTYPE html>\n<html lang=\"{language}\"><head>"
        "<meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
        "<meta name=\"color-scheme\" content=\"light dark\">"
        # The home page titles itself "LIV — Biblioteca" (the app
        # window's name); every other page names itself first.
        f"<title>{_esc(title)}"
        f"{'' if title.startswith('LIV — ') else ' — CypherLibrary'}"
        "</title>"
        # The window/taskbar icon, served by this shelf itself:
        # an emerald book with a brass spine, no external request.
        '<link rel="icon" href="/favicon.svg" type="image/svg+xml">'
        f"<style>{_STYLE}</style></head>"
        f"<body{class_attr}><a class=\"skip\" href=\"#main\">"
        f"{t('Skip to content')}</a>"
        "<header class=\"masthead\">"
        "<p class=\"brand\"><a href=\"/\">CypherLibrary "
        "<span class=\"liv\">(LIV)</span></a></p>"
        f"<p class=\"tagline\">{t('A library no one can burn.')}</p>"
        f"<nav aria-label=\"{t('Library')}\"><a href=\"/\">{t('Shelf')}</a>"
        f"<a href=\"/add\">{t('Add a book')}</a>"
        f"<a href=\"/write\">{t('Write')}</a>"
        f"<a href=\"/collections\">{t('Collections')}</a>"
        f"<a href=\"/following\">{t('Following')}</a>"
        f"<a href=\"/network\">{t('Network')}</a>"
        f"<a href=\"/display\">{t('Display')}</a>"
        f"<a href=\"/help\">{t('Help')}</a></nav></header>"
        f"<main id=\"main\" tabindex=\"-1\">{body}</main>"
        f"<footer>{t(FOOTER_LINE)}"
        "</footer></body></html>"
    ).encode("utf-8")


def _language_tag(value: object) -> str | None:
    """A catalog language as a browser-usable language tag, or None.

    The catalog field is free text a curator typed ("pt", "pt-BR",
    "Portuguese", or hostile markup), judged by the one shared
    rule (``normalize_language_tag`` in ``epub_text``, which
    also judges a book's per-passage ``lang`` claims): only a
    short well-formed tag is ever stated on a page, normalized
    the usual way (``PT-br`` -> ``pt-BR``); anything else
    states nothing, so no catalog text can ride into an
    attribute.
    """
    return normalize_language_tag(value)


def _work_language(records: list) -> str | None:
    """The one language every usable catalog claim agrees on.

    Records for a work come from different curators; when their
    stated tags disagree the reader states none rather than pick
    a winner, and a free-text claim ("Portuguese") is not a tag a
    browser can hyphenate or pronounce by, so it states nothing.
    """
    tags = {_language_tag(r.language) for r in records}
    tags.discard(None)
    return tags.pop() if len(tags) == 1 else None


def _lang_attr(records: list) -> str:
    tag = _work_language(records)
    return f' lang="{tag}"' if tag else ""


def _search_form(
    query: str = "", full_text: bool = False,
    filters: SearchFilters | None = None,
    language: str = "pt-BR",
) -> str:
    t = lambda source: translate(language, source)  # noqa: E731
    checked = " checked" if full_text else ""
    f = filters or SearchFilters()
    held = " checked" if f.held_only else ""

    def field(name: str, label: str, value: object,
              example: str = "") -> str:
        placeholder = (f' placeholder="{_esc(example)}"'
                       if example else "")
        return (f"<label>{label}<input type=\"text\" "
                f"name=\"{name}\" maxlength=\"200\"{placeholder} "
                f"value=\"{_esc(value)}\"></label>")

    return (
        "<form action=\"/search\" method=\"get\">"
        "<div class=\"search-row\">"
        f"<input type=\"search\" name=\"q\" maxlength=\"{MAX_QUERY_LENGTH}\" "
        f"value=\"{_esc(query)}\" "
        f"aria-label=\"{t('Search title, author, tags')}\" "
        f"placeholder=\"{t('Search title, author, tags…')}\">"
        f"<button type=\"submit\">{t('Search')}</button></div>"
        "<div class=\"filters\">"
        + field("lang", t("Language"), ", ".join(f.languages),
                t("e.g. pt"))
        + field("format", t("Format"), ", ".join(f.formats),
                t("e.g. epub, pdf"))
        + field("tag", t("Tag"), ", ".join(f.tags))
        + field("author", t("Author"), f.author)
        + field("year_from", t("Year from"),
                "" if f.year_from is None else f.year_from,
                t("e.g. 1900"))
        + field("year_to", t("Year to"),
                "" if f.year_to is None else f.year_to,
                t("e.g. 1950"))
        + f"<label class=\"check\"><input type=\"checkbox\" "
        f"name=\"full\" value=\"1\"{checked}> "
        f"{t('inside held works')}</label>"
        + f"<label class=\"check\"><input type=\"checkbox\" "
        f"name=\"held\" value=\"1\"{held}> "
        f"{t('only works held here')}</label></div></form>"
    )


def _page_from_params(params: dict, name: str = "page",
                      language: str = "pt-BR") -> int:
    """Listing page from the query string, 1-based. Absent
    means the first page; anything malformed (not a plain whole
    number, zero, negative) raises ValueError for the page to
    report, like a malformed search filter -- never a silent
    first page that looks like the one asked for. A whole number
    past the last page is not malformed: the listing clamps it to
    the last page, so a bookmark outlives a shrinking shelf. The
    digit count is capped before int() so an absurd digit string
    is just a page far past the end, never a crash. ``name`` is
    the query parameter: a page carrying two paged listings
    gives the second its own parameter ("Continue reading" as
    ``reading_page`` beside the home catalog's ``page``, a
    curator's collections as ``collections_page`` beside their
    works' ``page``, a work's other editions as
    ``editions_page`` beside its catalog records' ``page``)
    instead of colliding with the first, and the error names
    the parameter that was malformed."""
    raw = params.get(name, [""])[0].strip()
    if not raw:
        return 1
    if not (raw.isascii() and raw.isdigit()):
        raise ValueError(translate(language,
            "{0} must be a whole number, 1 or more").format(name))
    if len(raw) > 9:
        return 10 ** 9
    page = int(raw)
    if page < 1:
        raise ValueError(translate(language,
            "{0} must be a whole number, 1 or more").format(name))
    return page


def _filters_from_params(params: dict,
                         language: str = "pt-BR") -> SearchFilters:
    """Facet filters from the search form's query string. Comma-
    separated values repeat a facet; anything malformed raises
    ValueError for the page to report, never a silent empty shelf."""
    def values(name: str) -> tuple[str, ...]:
        raw = params.get(name, [""])[0][:500]
        return tuple(v.strip() for v in raw.split(",") if v.strip())

    def year(name: str) -> int | None:
        raw = params.get(name, [""])[0].strip()
        if not raw:
            return None
        try:
            return int(raw)
        except ValueError:
            raise ValueError(translate(language, "{0} must be a year")
                             .format(name.replace("_", " ")))

    return SearchFilters(
        languages=values("lang"), formats=values("format"),
        tags=values("tag"),
        author=params.get("author", [""])[0][:200],
        year_from=year("year_from"), year_to=year("year_to"),
        held_only=params.get("held", [""])[0] == "1")


def _record_line(node: Node, record: CatalogRecord,
                 language: str = "pt-BR",
                 available_on_network: bool = False) -> str:
    t = lambda source: translate(language, source)  # noqa: E731
    held = node.has_work(record.work_id)
    badges = []
    if record.work_id in node.pinned and held:
        badges.append(t("on your shelf"))
    elif held:
        badges.append(t("held here"))
    elif available_on_network:
        badges.append(t("available on the network — download to read"))
    else:
        badges.append(t("catalog only — sync from a peer to read"))
    year = f" ({record.year})" if record.year else ""
    fmt = f" · {_esc(record.format)}" if record.format else ""
    initials = "".join(
        word[0].upper() for word in record.title.split()[:2]
        if word and word[0].isalnum()) or "L"
    cover_class = sum(record.work_id.encode()) % 4
    if held and record.format in _READABLE_FORMATS:
        action = (f"<a class=\"work-action\" "
                  f"href=\"/read/{quote(record.work_id)}\">"
                  f"{t('Read here')}</a>")
    elif held:
        action = (f"<a class=\"work-action\" "
                  f"href=\"/work/{quote(record.work_id)}\">"
                  f"{t('Download verified copy')}</a>")
    elif available_on_network:
        action = (f"<a class=\"work-action\" "
                  f"href=\"/work/{quote(record.work_id)}\">"
                  f"{t('Download')}</a>")
    else:
        action = (f"<a class=\"work-action\" "
                  f"href=\"/work/{quote(record.work_id)}\">"
                  f"{t('See the record')}</a>")
    return (
        "<div class=\"work work-card\">"
        f"<div class=\"cover cover-{cover_class}\" "
        f"aria-hidden=\"true\">{_esc(initials)}</div>"
        "<div class=\"work-body\">"
        f"<div class=\"work-title\">"
        f"<a href=\"/work/{quote(record.work_id)}\">{_esc(record.title)}</a></div>"
        f"<div class=\"work-author\">"
        f"{_esc(record.author or t('unknown author'))}{year}{fmt}</div>"
        f"<span class=\"badge\">{_esc(badges[0])}</span>"
        f"<div class=\"meta\">{t('catalogued by ')}"
        f"<a href=\"/curator/{quote(record.curator)}\">{_esc(record.curator_pseudonym)}</a>"
        f"{' · ' + _esc(record.license) if record.license else ''}</div>"
        f"{action}</div></div>"
    )


def _dedupe_by_work(records: list[CatalogRecord]) -> list[CatalogRecord]:
    """One line per work on browse/search pages; every record for the
    work is still shown on its own page."""
    seen: dict[str, CatalogRecord] = {}
    for record in records:
        seen.setdefault(record.work_id, record)
    return list(seen.values())


def _slug(title: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9]+", "-", title).strip("-").lower()
    return slug[:80] or "work"


_STATUS_LABELS = {
    "want": "want to read",
    "reading": "reading",
    "finished": "finished",
}

_TEXT_SIZE_LABELS = {
    "small": "Small",
    "default": "Default",
    "large": "Large",
    "extra-large": "Extra large",
}

_TYPEFACE_LABELS = {
    "serif": "Serif",
    "sans": "Sans-serif",
}

_LINE_SPACING_LABELS = {
    "compact": "Compact",
    "default": "Default",
    "relaxed": "Relaxed",
}

_THEME_LABELS = {
    "system": "System",
    "light": "Light",
    "dark": "Dark",
}

_WIDTH_LABELS = {
    "narrow": "Narrow",
    "default": "Default",
    "wide": "Wide",
}

_ALIGNMENT_LABELS = {
    "left": "Left",
    "justified": "Justified",
}

_PARAGRAPH_SPACING_LABELS = {
    "compact": "Compact",
    "default": "Default",
    "relaxed": "Relaxed",
}



def _parse_multipart(content_type: str, body: bytes):
    """``(fields, filename, data)`` from one multipart/form-data body.

    Hand-parsed with hard bounds instead of a general MIME stack:
    at most a handful of parts, text fields capped like every other
    reader form, and exactly one file part. The filename is returned
    only so its suffix can name the format -- it is never a path.
    Anything malformed raises ValueError for a friendly page.
    """
    match = re.search(r'boundary=(?:"([^"]{1,200})"|([^;\s]{1,200}))',
                      content_type or "")
    if not match:
        raise ValueError("that upload did not arrive as a form")
    boundary = (match.group(1) or match.group(2)).encode("utf-8", "replace")
    parts = body.split(b"--" + boundary)
    if len(parts) < 3 or len(parts) > 24:
        raise ValueError("that upload did not arrive as a form")
    fields: dict[str, str] = {}
    filename = ""
    data: bytes | None = None
    for part in parts[1:-1]:
        if part.startswith(b"\r\n"):
            part = part[2:]
        if part.endswith(b"\r\n"):
            part = part[:-2]
        head, sep, payload = part.partition(b"\r\n\r\n")
        if not sep or len(head) > 4096:
            raise ValueError("that upload did not arrive as a form")
        disposition = head.decode("utf-8", "replace")
        name_match = re.search(r'name="([^"]{1,64})"', disposition)
        if not name_match:
            continue
        name = name_match.group(1)
        file_match = re.search(r'filename="([^"]*)"', disposition)
        if file_match is not None:
            if data is not None:
                raise ValueError("add one book at a time")
            filename = file_match.group(1)[:512]
            data = payload
        else:
            if len(payload) > MAX_FORM_BYTES:
                raise ValueError("one of the fields is too long")
            fields[name] = payload.decode("utf-8", "replace")
    if data is None:
        raise ValueError("choose the book file first")
    return fields, filename, data


class Reader:
    """Renders pages from one node. Split from the HTTP handler so the
    rendering rules (escaping, held vs catalog-only) are testable
    without sockets.

    Reading progress/bookmarks live in a :class:`ReadingState` beside
    the node (``reading.json``) and display settings (text size,
    typeface, line spacing, theme, reading width, text alignment,
    paragraph spacing) in a :class:`DisplaySettings`
    beside it
    (``display.json``) — personal, local, never synced. The
    state-changing routes (``POST /progress/<work>`` and
    ``POST /display``) require a per-process token embedded in the
    forms: the Host guard stops DNS rebinding, but any website can
    still *post* a form to 127.0.0.1, and it must not be able to
    rewrite someone's place in their books or their settings.
    """

    def __init__(self, node: Node, reading: ReadingState | None = None,
                 display: DisplaySettings | None = None,
                 data_dir: str | None = None,
                 network: NetworkService | None = None) -> None:
        self.node = node
        # The --data value this reader was started with, exactly as
        # typed, so example commands on the empty-shelf/help pages
        # stock this shelf and not the default one.  Falls back to
        # the node's own path; an in-memory node has neither and
        # its examples carry no --data.
        self.data_dir = data_dir if data_dir is not None else (
            str(node.path) if node.path is not None else None)
        self.reading = reading if reading is not None else ReadingState(node.path)
        self.display = display if display is not None \
            else DisplaySettings(node.path)
        self.form_token = secrets.token_hex(16)
        self._identity: Identity | None = None
        self._add_lock = threading.Lock()
        # The automatic network connection: constructed (reading
        # the persisted choice) but never started here — starting
        # is make_reader_server's job, and only when the reader
        # previously switched it on. Off means zero network.
        self.network = network if network is not None else \
            NetworkService(node, data_dir=self.data_dir)

    @property
    def lang(self) -> str:
        return self.display.language

    def _t(self, source: str) -> str:
        """One chrome string in the reader's language (see i18n)."""
        return translate(self.lang, source)

    def _tf(self, source: str, *args: object) -> str:
        """A chrome template, translated first, then formatted."""
        return self._t(source).format(*args)

    def _num(self, value: int) -> str:
        return format_number(self.lang, value)

    def _date(self, timestamp: float) -> str:
        return format_date(self.lang, timestamp)

    def _note_text(self, note: str) -> str:
        """An extraction note (chapter/page skipped) in the
        reader's language. The extractors state these in English
        with numbers inside; exact catalog entries cover the
        static ones and known fragments cover the rest, so a note
        is never shown half in each language without trying."""
        exact = self._t(note)
        if exact != note or self.lang != "pt-BR":
            return exact
        out = note
        for source, target in (
                ("chapter skipped: its markup nests more than ",
                 "capítulo pulado: a marcação dele aninha mais de "),
                (" elements deep, which is not read here",
                 " elementos de profundidade, o que não é lido aqui"),
                ("chapter skipped: unreadable or larger than ",
                 "capítulo pulado: ilegível ou maior que "),
                (" bytes", " bytes"),
                ("part of this page could not be read: ",
                 "parte desta página não pôde ser lida: "),
                ("a content stream is missing",
                 "falta um fluxo de conteúdo")):
            out = out.replace(source, target)
        return out

    def _friendly(self, error: object) -> str:
        """A refusal reason from deeper layers, in the reader's
        language. Exact catalog entries cover the static reasons;
        the two numeric ones are matched by shape so their counts
        format for the language too."""
        text = str(error)
        exact = self._t(text)
        if exact != text or self.lang != "pt-BR":
            return exact
        match = re.fullmatch(
            r"that note is longer than ([0-9]+) characters; "
            r"shorten it and post again", text)
        if match:
            return self._tf(
                "that note is longer than {0} characters; "
                "shorten it and post again",
                self._num(int(match.group(1))))
        match = re.fullmatch(
            r"this shelf already follows ([0-9]+) curators; "
            r"unfollow one first", text)
        if match:
            return self._tf(
                "this shelf already follows {0} curators; "
                "unfollow one first",
                self._num(int(match.group(1))))
        return text

    def _render(self, title: str, body: str) -> bytes:
        return _page(title, body, self.display.body_class(),
                     self.lang)

    def _progress_form(self, work_id: str, return_to: str = "work") -> str:
        entry = self.reading.get(work_id)
        status = entry.status if entry else "want"
        percent = entry.percent if entry else 0
        note = entry.note if entry else ""
        options = "".join(
            f"<option value=\"{s}\"{' selected' if s == status else ''}>"
            f"{self._t(_STATUS_LABELS[s])}</option>"
            for s in STATUSES
        )
        current = (
            "<p class=\"meta\">"
            + self._tf("Your progress: {0}, {1}%",
                       self._t(_STATUS_LABELS[status]), percent)
            + f"{' — ' + _esc(note) if note else ''}. "
            + self._t("Kept only on this machine; never synced.")
            + "</p>"
            if entry else
            "<p class=\"meta\">" + self._t("No progress saved yet. ")
            + self._t("Kept only on this machine; never synced.")
            + "</p>"
        )
        return (
            current
            + f"<form action=\"/progress/{quote(work_id)}\" method=\"post\">"
            f"<input type=\"hidden\" name=\"token\" value=\"{self.form_token}\">"
            f"<input type=\"hidden\" name=\"return_to\" value=\"{_esc(return_to)}\">"
            f"<label>{self._t('Status')} <select name=\"status\">{options}</select></label> "
            f"<label>{self._t('Percent')} <input type=\"number\" name=\"percent\" min=\"0\" "
            f"max=\"100\" value=\"{percent}\"></label> "
            f"<label>{self._t('Bookmark')} <input type=\"text\" name=\"note\" "
            f"maxlength=\"{MAX_NOTE_LENGTH}\" value=\"{_esc(note)}\" "
            f"placeholder=\"{self._t('chapter 12, page 340…')}\"></label> "
            f"<button type=\"submit\">{self._t('Save progress')}"
            "</button></form>"
        )

    def _continue_reading(
            self, reading_page: int = 1, catalog_page: int = 1,
            error: str = "") -> tuple[str, int]:
        """The "Continue reading" section and its clamped page.

        Entries whose work has no record on this shelf are
        skipped before slicing, like duplicate records are
        deduplicated before slicing in the other listings: an
        unresolvable entry never eats a slot, so pages are
        consecutive MAX_RESULTS slices of the resolvable entries
        in the same most-recent-first order, and the honest
        denominator is the resolvable count, not every entry.
        One entry exists per work, so a work catalogued twice is
        still one line and counts once. A page past the end
        clamps to the last page, whose note says which it is.
        Pager links carry the catalog's page when it is not the
        first, so paging this section never resets the catalog
        below it (and the catalog's links do the same in
        return). A malformed ``reading_page`` is reported in
        this section only -- the catalog was asked for correctly
        and still lists -- mirroring the curator page, where a
        malformed ``collections_page`` leaves the header and
        works up (and a malformed works ``page`` leaves the
        collections up).
        """
        if error:
            href = (f"/?page={catalog_page}"
                    if catalog_page > 1 else "/")
            return (
                f"<h2>{self._t('Continue reading')}</h2><p>"
                + self._tf(
                    "That page number does not work: {0}. "
                    "Nothing was listed here; ", _esc(error))
                + f"<a href=\"{href}\">"
                + self._t("go to the first page of Continue reading")
                + "</a>.</p>"), 1
        resolvable = []
        for entry in self.reading.by_status("reading"):
            records = self.node.records_for(entry.work_id)
            if records:
                resolvable.append((entry, records[0]))
        if not resolvable:
            return "", 1
        last_page = max(1, -(-len(resolvable) // MAX_RESULTS))
        reading_page = min(max(reading_page, 1), last_page)
        start = (reading_page - 1) * MAX_RESULTS
        shown = resolvable[start:start + MAX_RESULTS]
        parts = []
        for entry, record in shown:
            initials = "".join(
                word[0].upper() for word in record.title.split()[:2]
                if word and word[0].isalnum()) or "L"
            cover_class = sum(entry.work_id.encode()) % 4
            parts.append(
                "<div class=\"work work-card\">"
                f"<div class=\"cover cover-{cover_class}\" "
                f"aria-hidden=\"true\">{_esc(initials)}</div>"
                "<div class=\"work-body\">"
                f"<div class=\"work-title\">"
                f"<a href=\"/work/{quote(entry.work_id)}\">"
                f"{_esc(record.title)}</a></div>"
                f"<div class=\"work-author\">"
                f"{_esc(record.author or self._t('unknown author'))}</div>"
                f"<span class=\"badge\">"
                f"{self._tf('{0}% read', entry.percent)}</span>"
                f"{'<div class=\"meta\">' + _esc(entry.note) + '</div>' if entry.note else ''}"
                f"<br><a class=\"work-action\" "
                f"href=\"/read/{quote(entry.work_id)}\">"
                f"{self._t('Read here')}</a>"
                "</div></div>"
            )
        note = ""
        pager = ""
        if last_page > 1:
            note = (
                "<p class=\"meta\">"
                + self._tf(
                    "Showing {0}–{1} of {2} works you are reading "
                    "that are in this shelf's catalog, most recently "
                    "read first (page {3} of {4}); reading entries "
                    "with no catalog record here are skipped.",
                    self._num(start + 1),
                    self._num(start + len(shown)),
                    self._num(len(resolvable)),
                    reading_page, last_page)
                + "</p>")
            links = []
            for target, label in (
                    (reading_page - 1, "Previous page"),
                    (reading_page + 1, "Next page")):
                if not 1 <= target <= last_page:
                    continue
                href = f"/?reading_page={target}"
                if catalog_page > 1:
                    href = (f"/?page={catalog_page}"
                            f"&amp;reading_page={target}")
                links.append(f"<a href=\"{href}\">{self._t(label)}</a>")
            pager = ("<p class=\"meta\">" + " · ".join(links)
                     + "</p>")
        return (f"<h2>{self._t('Continue reading')}</h2>" + note
                + "".join(parts) + pager), reading_page


    def _command(self, rest: str) -> str:
        """An example CLI command that stocks *this* shelf.

        ``--data`` is a global option, so it goes before the
        subcommand, carrying the exact value this reader was
        started with (shell-quoted, then HTML-escaped like every
        other untrusted string on the page).  Without it, a reader
        started with ``--data ./shelf`` who copies an example
        literally stocks the default shelf instead and reloads to
        the same empty page, with no error anywhere.
        """
        prefix = "cypherlibrary"
        if self.data_dir:
            prefix += f" --data {shlex.quote(self.data_dir)}"
        return f"<code>{_esc(prefix)} {rest}</code>"

    def _starter_form(self) -> str:
        """The one-click starter-works button (form-token guarded).

        This replaces the old first-run instruction to run a
        terminal command: a person who installed the LIV as
        software must never need a terminal to stock the shelf.
        The click is the consent — seeding signs with this shelf's
        curator key, so it never happens silently on first open,
        and a shelf emptied on purpose is never reseeded behind
        the reader's back; the button simply waits to be asked.
        """
        return (
            '<form action="/starter-works" method="post">'
            f'<input type="hidden" name="token" '
            f'value="{self.form_token}">'
            + self._t(
                "<p><button class=\"primary\" type=\"submit\">Put the starter works "
                "on my shelf</button></p></form>")
        )

    def seed_starter_works(self) -> dict:
        """Stock this shelf with the bundled starter works.

        The same ``seed_starter`` the CLI's ``commons seed`` runs,
        signed with this shelf's curator key; idempotent, dials
        nobody. Raises ValueError with the refusal reason when it
        cannot honestly finish (nothing is half-seeded).
        """
        with self._add_lock:
            report = seed_starter(self.node, self._curator_identity())
        self.network.note_local_change()
        return report

    def _first_run_guide(self) -> str:
        """What an empty shelf shows instead of a dead end.

        No terminal, ever: the starter works are one button, a
        book file is the Add-a-book page, writing is the Write
        page. The equivalent terminal commands live on the help
        page's operator section, off the common path, for whoever
        runs a shelf that way. The reason there is no built-in
        catalogue to browse stays stated plainly: no central
        server holds one.
        """
        shelf_empty = not self.node.records and not self.node.manifests
        if shelf_empty:
            intro = self._t(
                "<p>This shelf is empty, and that is expected on a "
                "first run: CypherLibrary (LIV) has no central "
                "catalogue and no account to sign into, so nothing "
                "arrives until you bring works in one of these ways.</p>")
        else:
            intro = self._t(
                "<p>Works arrive on this shelf only when you bring "
                "them in: CypherLibrary (LIV) has no central "
                "catalogue and no account to sign into, so nothing "
                "is added until you use one of these ways.</p>")
        return (
            "<div class=\"empty-shelf\">"
            + self._t("<h2>Getting your first works</h2>")
            + intro
            + self._t(
                "<p><strong>Start with the starter works that come "
                "with the LIV</strong> — a few short works written "
                "for CypherLibrary and dedicated to the public "
                "domain (CC0, stated in each work). Nothing is "
                "accessed on the network; one click and they are "
                "here, ready to read. Seed works, not a great "
                "library yet.</p>")
            + self._starter_form()
            + self._t(
                "<p>Or bring your own: "
                "<a href=\"/add\">Add a book</a> you already have "
                "(EPUB, PDF, TXT, or MD) — pick the file, say what "
                "it is, done — or <a href=\"/write\">write your "
                "own text</a> and publish it onto your shelf like "
                "any book, signed and ready to replicate.</p>"
                "<p>Works marked <em>catalog only</em> are known to "
                "this shelf but their bytes are not here yet; works "
                "marked <em>on your shelf</em> read offline, with "
                "no network at all. More detail on the "
                "<a href=\"/help\">help page</a>.</p>")
            + self._t(
                "<p>Or <a href=\"/network\">connect to the "
                "network</a>: it is off until you switch it on, "
                "and then works other people put on their "
                "shelves appear in your catalog to download, "
                "while your shelf helps keep works alive.</p>")
            + "</div>"
        )

    def _operator_guide(self) -> str:
        """Terminal equivalents, help page only, off the common path.

        Nobody needs these to use the LIV — the button and pages
        above do the same work — but whoever operates a shelf
        from a terminal (syncing, importing, bulk adds) finds the
        exact commands here, carrying this shelf's ``--data``
        folder so they stock the shelf being looked at.
        """
        data_note = (
            self._t("The examples already carry this shelf's "
            "<code>--data</code> folder, so they stock the shelf you "
            "are looking at. ")
            if self.data_dir else
            self._t("Run them with the same <code>--data</code> folder this "
            "reader was started with. ")
        )
        return (
            self._t(
                "<h2>For whoever runs a shelf from a terminal</h2>"
                "<p>Nothing in this section is needed to use the "
                "LIV; it is here for operators. Run the commands "
                "in a terminal. ")
            + data_note
            + self._t(
                "If you run the single-file app, replace "
                "<code>cypherlibrary</code> with "
                "<code>python3 cypherlibrary.pyz</code>.</p><ul>"
                "<li>Starter works (the button above does this):<br>")
            + self._command("commons seed")
            + self._t(
                "</li><li>Add a book file:<br>")
            + self._command("add --use-epub-metadata book.epub")
            + self._t(
                "<br>For a PDF use <code>--use-pdf-metadata</code>; "
                "for a whole folder, ")
            + self._command("add-many folder")
            + self._t(
                " shows a plan first and signs nothing until you "
                "add <code>--apply</code>.</li>"
                "<li>Sync from another shelf whose address someone "
                "gave you:<br>")
            + self._command("sync https://shelf.example")
            + self._t(
                "<br>The reader's network page does this by "
                "itself once switched on; the command remains "
                "for operators. With the network off, opening "
                "this reader contacts no one.</li>"
                "<li>Import a file someone handed you — a catalog "
                "bundle or a starter-commons package:<br>")
            + self._command("import-catalog bundle.json")
            + self._t(" or ")
            + self._command("commons adopt commons.json")
            + self._t(
                "<br>Importing dials nobody; a later sync fetches "
                "the works themselves.</li></ul>")
        )

    # -- network ------------------------------------------------------
    def _datetime(self, timestamp: int) -> str:
        if not timestamp:
            return self._t("never")
        import datetime as _dt
        moment = _dt.datetime.fromtimestamp(timestamp)
        if self.lang == "pt-BR":
            return moment.strftime("%d/%m/%Y às %H:%M")
        return moment.strftime("%Y-%m-%d %H:%M")

    def _network_strip(self) -> str:
        status = self.network.status()
        if status["running"]:
            syncing = (self._t(" Syncing now…")
                       if status["syncing"] else "")
            return (
                "<p class=\"net-strip\">"
                + self._tf(
                    "Connected to the network · {0} peer shelf(s) "
                    "known · last sync {1} · {2} new work(s) from "
                    "the network on the last sync.",
                    self._num(status["peers_known"]),
                    self._datetime(status["last_sync_at"]),
                    self._num(status["last_new_works"]))
                + syncing
                + " <a href=\"/network\">"
                + self._t("Network page") + "</a></p>")
        if status["enabled"]:
            return (
                "<p class=\"net-strip\">"
                + self._t(
                    "The network is switched on but not connected "
                    "right now.")
                + " <a href=\"/network\">"
                + self._t("Network page") + "</a></p>")
        return (
            "<p class=\"net-strip\">"
            + self._t(
                "Network off — this shelf is local only, and "
                "nothing leaves this machine.")
            + " <a href=\"/network\">"
            + self._t("Connect to the network") + "</a></p>")

    def _network_form(self, action: str, label: str,
                      extra: str = "") -> str:
        return (
            f"<form action=\"/network/{action}\" method=\"post\">"
            f"<input type=\"hidden\" name=\"token\" "
            f"value=\"{self.form_token}\">{extra}"
            f"<button type=\"submit\""
            f"{' class=\"primary\"' if action in ('connect', 'disconnect', 'sync') else ''}"
            f">{self._t(label)}</button></form>")

    def network_page(self, error: str = "",
                     notice: str = "") -> bytes:
        status = self.network.status()
        parts = [self._t("<h1>Network</h1>")]
        if notice:
            parts.append(
                f"<p><strong>{_esc(self._t(notice))}</strong></p>")
        if error:
            parts.append(
                "<p>" + self._t("That did not work:") + " "
                + _esc(self._t(error)) + "</p>")
        # The explanation comes before the switch, always.
        parts.append(self._t(
            "<p>Connecting joins this shelf to the other LIV "
            "shelves: works other people put on their shelves "
            "appear in your catalog for you to download, and your "
            "shelf helps keep works alive. It is <strong>off "
            "until you switch it on</strong>, and switching it "
            "off stops everything.</p>"
            "<ul>"
            "<li>Your shelf becomes visible to other nodes, and "
            "your IP address is visible to the peers you talk to "
            "and to the meeting points that introduce you.</li>"
            "<li>The catalog synchronizes by itself, again and "
            "again while the LIV is open: each round talks to "
            "several shelves, and what one shelf learned from "
            "another travels onward, so the catalog keeps "
            "updating with no central server.</li>"
            "<li>Your shelf serves its catalog and the works it "
            "holds to whoever asks, within limits that protect "
            "your connection and your disk.</li>"
            "<li>Heavy content does not flood in: works download "
            "when you click to read or download them, or when "
            "they come from curators you follow. Everything "
            "downloaded is checked against its fingerprint.</li>"
            "<li>No account and no personal data: your shelf "
            "uses a pseudonym generated on this machine. Your "
            "reading progress and display choices never leave "
            "it.</li>"
            "<li>Shelf traffic travels as plain HTTP: peers and "
            "the path between you can see the catalog and the "
            "works being served. Signatures and fingerprints "
            "stop anyone from forging them, not from seeing "
            "them. Your system may also ask whether to allow "
            "the LIV through its firewall — allowing it is "
            "what lets other shelves reach yours.</li>"
            "</ul>"))
        if status["running"]:
            parts.append(
                "<p><strong>"
                + self._t("Connected to the network.")
                + "</strong> "
                + self._tf(
                    "{0} peer shelf(s) known; the last round "
                    "reached {1} of {2} tried; last sync {3}; "
                    "{4} new work(s) arrived on the last sync "
                    "({5} since you connected).",
                    self._num(status["peers_known"]),
                    self._num(status["peers_reached_last"]),
                    self._num(status["peers_tried_last"]),
                    self._datetime(status["last_sync_at"]),
                    self._num(status["last_new_works"]),
                    self._num(status["total_new_works"]))
                + (self._t(" Syncing now…")
                   if status["syncing"] else "")
                + "</p>")
            addresses = status["addresses"]
            shown = []
            if addresses.get("public"):
                shown.append(
                    self._t("on the internet: ")
                    + f"<code>{_esc(addresses['public'])}</code>")
            if addresses.get("lan"):
                shown.append(
                    self._t("on your local network: ")
                    + f"<code>{_esc(addresses['lan'])}</code>")
            shown.append(
                self._t("on this machine only (not an address "
                    "to hand to someone): ")
                + f"<code>{_esc(addresses['local'])}</code>")
            parts.append(
                "<p>" + self._t(
                    "Your shelf's address, to hand to someone: ")
                + " · ".join(shown) + "</p>")
            if status["mapping_note"]:
                parts.append(
                    "<p class=\"meta\">"
                    + _esc(self._t(status["mapping_note"]))
                    + "</p>")
            parts.append(self._network_form(
                "sync", "Sync now"))
            parts.append(self._network_form(
                "disconnect", "Disconnect from the network"))
        elif status["enabled"]:
            parts.append(
                "<p><strong>" + self._t(
                    "Switched on, but not connected right now.")
                + "</strong>"
                + ((" " + _esc(self._t(status["last_error"])))
                   if status["last_error"] else "")
                + "</p>")
            parts.append(self._network_form(
                "connect", "Try connecting again"))
            parts.append(self._network_form(
                "disconnect", "Switch the network off"))
        else:
            parts.append(
                "<p><strong>" + self._t("Network off.")
                + "</strong> " + self._t(
                    "This shelf is local only; nothing is "
                    "announced, served, or synchronized.")
                + "</p>")
            parts.append(self._network_form(
                "connect", "Connect to the network"))
        # Manual paths: a peer address, a meeting point, an invite.
        parts.append(self._t(
            "<h2>Find shelves by hand</h2>"
            "<p>Shelves also find each other by themselves, "
            "through public meeting points that anyone can "
            "replace and through introductions from shelves "
            "already known. If you know a shelf's address — "
            "someone handed it to you — add it here and it is "
            "used on every round. A meeting point is a shelf "
            "address, or the address of a signed directory file "
            "(ending in <code>.json</code>) listing shelves.</p>"))
        for kind, label, values in (
                ("peer", "Peer shelf address",
                 status["manual_peers"]),
                ("meeting", "Meeting point address",
                 status["meeting_points"])):
            items = "".join(
                "<li><code>" + _esc(value) + "</code> "
                + self._network_form(
                    f"remove-{kind}", "Remove",
                    f"<input type=\"hidden\" name=\"address\" "
                    f"value=\"{_esc(value)}\">")
                + "</li>"
                for value in values)
            if items:
                parts.append(f"<ul>{items}</ul>")
            parts.append(
                f"<form action=\"/network/add-{kind}\" "
                "method=\"post\">"
                f"<input type=\"hidden\" name=\"token\" "
                f"value=\"{self.form_token}\">"
                f"<label>{self._t(label)} "
                "<input type=\"text\" name=\"address\" size=\"40\" "
                "placeholder=\"http://192.168.0.10:8788\"></label> "
                f"<button type=\"submit\">{self._t('Add')}</button>"
                "</form>")
        parts.append(self._t(
            "<h2>Invite file</h2>"
            "<p>An invite is a small signed file naming your "
            "shelf and the shelves it knows. Hand it to someone "
            "(message, e-mail, pendrive): they import it here "
            "and their shelf can find yours. It carries your "
            "shelf's addresses, including its local-network "
            "address when it has one, so hand it to people you "
            "choose. Importing an invite learns addresses only; "
            "it downloads nothing by itself.</p>"))
        if status["running"]:
            parts.append(
                "<p><a href=\"/network/invite\">"
                + self._t("Download an invite for my shelf")
                + "</a></p>")
        parts.append(
            "<form action=\"/network/import\" method=\"post\" "
            "enctype=\"multipart/form-data\">"
            f"<input type=\"hidden\" name=\"token\" "
            f"value=\"{self.form_token}\">"
            "<label>" + self._t("Invite file")
            + " <input type=\"file\" name=\"invite\"></label> "
            f"<button type=\"submit\">"
            f"{self._t('Import invite')}</button></form>")
        # Options and limits.
        cap_gb = status["download_cap_bytes"] / 1024**3
        downloaded_gb = status["downloaded_bytes"] / 1024**3
        parts.append(self._t("<h2>Options and limits</h2>"))
        parts.append(
            "<p class=\"meta\">"
            + self._tf(
                "Downloaded from the network so far: {0} GiB of "
                "the {1} GiB limit. Each round also has its own "
                "limits — how many new curators, catalog items, "
                "and bytes one round may bring — so spam cannot "
                "flood your catalog or your disk.",
                f"{downloaded_gb:.2f}", f"{cap_gb:.0f}")
            + "</p>")
        parts.append(
            "<form action=\"/network/options\" method=\"post\">"
            f"<input type=\"hidden\" name=\"token\" "
            f"value=\"{self.form_token}\">"
            "<label><input type=\"checkbox\" name=\"allow_lan\" "
            f"value=\"1\"{' checked' if status['allow_lan'] else ''}> "
            + self._t(
                "Allow addresses on my local network learned "
                "from invites and other shelves (an address you "
                "type yourself above is always tried)")
            + "</label><br>"
            "<label><input type=\"checkbox\" "
            "name=\"try_port_mapping\" value=\"1\""
            f"{' checked' if status['try_port_mapping'] else ''}> "
            + self._t(
                "Ask my router to open the shelf port, so "
                "shelves on the internet can reach mine")
            + "</label><br>"
            "<label>" + self._t("Shelf port")
            + " <input type=\"number\" name=\"serve_port\" "
            f"min=\"1024\" max=\"65535\" "
            f"value=\"{status['serve_port']}\"></label> "
            "<label>" + self._t("Network download limit (GiB; 0 means no "
                    "cumulative limit)")
            + " <input type=\"number\" name=\"download_cap_gb\" "
            f"min=\"0\" step=\"1\" value=\"{cap_gb:.0f}\"></label> "
            f"<button type=\"submit\">"
            f"{self._t('Save options')}</button></form>")
        parts.append(self._t(
            "<h2>How the mesh stays up to date</h2>"
            "<p>While shelves stay connected, the catalog "
            "converges: a work put on one shelf reaches the "
            "others round by round, even through shelves that "
            "only know it from their catalog, and even after "
            "the first shelf switches off. The content itself "
            "downloads from whoever is online holding it — so "
            "a work can be in your catalog, marked available "
            "on the network, while its download waits for a "
            "holder to come back. If your internet provider "
            "puts your home behind its own NAT, other shelves "
            "may not reach yours directly; yours still "
            "downloads from reachable shelves, and shelves on "
            "your local network still sync with it.</p>"))
        return self._render(self._t("Network"), "".join(parts))

    def network_action(self, action: str, fields: dict,
                       file_data: bytes | None = None) -> str:
        """Run one network-page action; returns a notice source
        string. Raises NetworkError/ValueError with the reason."""
        if action == "connect":
            self.network.set_enabled(True)
            return "Connected. The first sync is running."
        if action == "disconnect":
            self.network.set_enabled(False)
            return ("Disconnected. Your shelf is local only "
                    "again.")
        if action == "sync":
            # A round may already be running (connecting and
            # adding a peer both start one). Wait briefly for it
            # instead of queueing a second round behind it or
            # hanging the page on a blackhole peer.
            import time as _time
            deadline = _time.monotonic() + 30
            while self.network.syncing \
                    and _time.monotonic() < deadline:
                _time.sleep(0.2)
            if self.network.syncing:
                return ("A sync is already running; this page "
                        "shows the result when it finishes.")
            report = self.network.sync_now()
            return self._tf(
                "Sync done: reached {0} shelf(s), {1} new "
                "work(s) in the catalog.",
                self._num(report["peers_reached"]),
                self._num(report["new_works"]))
        if action == "add-peer":
            self.network.add_manual_peer(fields.get("address", ""))
            return "Peer address saved."
        if action == "remove-peer":
            self.network.remove_manual_peer(
                fields.get("address", ""))
            return "Peer address removed."
        if action == "add-meeting":
            self.network.add_meeting_point(
                fields.get("address", ""))
            return "Meeting point saved."
        if action == "remove-meeting":
            self.network.remove_meeting_point(
                fields.get("address", ""))
            return "Meeting point removed."
        if action == "import":
            if not file_data:
                raise NetworkError("choose an invite file first")
            report = self.network.import_invite(file_data)
            return self._tf(
                "Invite imported: {0} shelf address(es) learned.",
                self._num(report["learned"]))
        if action == "options":
            try:
                serve_port = int(fields.get("serve_port", ""))
                cap_gb = float(fields.get("download_cap_gb", ""))
            except ValueError:
                raise NetworkError(
                    "the port and the download limit must be "
                    "numbers") from None
            self.network.update_options(
                allow_lan=fields.get("allow_lan") == "1",
                try_port_mapping=(
                    fields.get("try_port_mapping") == "1"),
                serve_port=serve_port,
                download_cap_gb=cap_gb)
            return "Options saved."
        raise NetworkError("unknown network action")

    def help_page(self) -> bytes:
        body = (
            self._t("<h1>Help</h1>"
            "<p>CypherLibrary (LIV) is a library kept on volunteers' "
            "own shelves. There is no central server, no account, and "
            "no delete switch: a work survives while at least one "
            "shelf keeps a copy, and every copy is verified against "
            "the work's content hash before it is read.</p>"
            "<h2>Finding and reading</h2>"
            "<p>Search above runs only over the catalog this shelf "
            "has already seen, on this machine — nothing you search "
            "for leaves it. Tick <em>inside held works</em> to search "
            "the words inside books held here. A work marked "
            "<em>on your shelf</em> opens in place (TXT, MD, EPUB, "
            "and PDF) and reads offline; a work marked "
            "<em>catalog only</em> is known by its signed catalog "
            "record, but its bytes are not on this shelf yet, so it "
            "cannot be opened until a sync fetches it from a peer "
            "that holds it. Printing a page prints the work itself "
            "in black on white, without the navigation or forms; "
            "open a folded section first if you want it on paper.</p>"
            "<h2>Bringing works in</h2>")
            + self._first_run_guide().split("</h2>", 1)[1]
            + self._t(
                "<h2>The network</h2>"
                "<p>The <a href=\"/network\">network page</a> "
                "connects this shelf to the other LIV shelves. "
                "It is off until you switch it on — off means "
                "nothing is announced, served, or synchronized, "
                "and an update never switches it on. Connected, "
                "the catalog synchronizes by itself every few "
                "minutes from several shelves, and what one "
                "shelf learned from another travels onward, so "
                "works keep arriving with no central server "
                "while shelves stay online. Works marked "
                "<em>available on the network</em> download "
                "when you click, verified chunk by chunk, from "
                "whoever is online holding them; if every "
                "holder is offline, the work waits in the "
                "catalog until one returns. Your shelf serves "
                "its catalog and held works within limits, your "
                "IP address is visible to peers and meeting "
                "points, and there is no account and no "
                "personal data. Disconnecting on the same page "
                "stops announcing, serving, and syncing.</p>")
            + self._operator_guide()
            + self._t("<h2>Your reading progress</h2>"
            "<p>Status, percent, and bookmark notes are kept only on "
            "this machine and are never synced or shared.</p>"
            "<h2>Display</h2>"
            "<p>Text size, typeface, line spacing, theme, reading "
            "width, text alignment, and paragraph spacing are "
            "set on the <a href=\"/display\">display page</a> and "
            "kept only on this machine; if a combination is hard "
            "to read, <em>Reset to defaults</em> on that page puts "
            "only those choices back. The theme follows your "
            "system unless you choose light or dark there. They "
            "style these pages and the text extracted from books; "
            "sizes, colors, line spacing, alignment, and "
            "paragraph margins a book states for "
            "itself remain the book's, and your browser's zoom "
            "still works on top.</p>"
            "<h2>If something looks wrong</h2>"
            "<p>") + self._command("doctor") + self._t(" audits this shelf "
            "read-only and names any problem with a suggested next "
            "step; ") + self._command("backup backup.zip")
            + self._t(" copies the shelf into one archive first. Neither "
            "dials anyone.</p>")
        )
        return self._render(self._t("Help"), body)

    def display_page(self) -> bytes:
        def options(values, labels, current):
            return "".join(
                f"<option value=\"{v}\"{' selected' if v == current else ''}>"
                f"{self._t(labels[v])}</option>"
                for v in values
            )

        language_options = "".join(
            f"<option value=\"{v}\""
            f"{' selected' if v == self.lang else ''}>{label}</option>"
            for v, label in (("pt-BR", "Português (Brasil)"),
                             ("en", "English"))
        )
        body = (
            self._t("<h1>Display</h1>")
            + self._t(
                "<p>Choose the interface language, text size, "
                "typeface, line spacing, theme, reading width, text "
                "alignment, and paragraph spacing for this shelf's "
                "reader. The choice is kept only on this machine and "
                "is never synced or shared; it belongs to the shelf, "
                "not to a person, because there are no accounts.</p>")
            + "<form action=\"/display\" method=\"post\">"
            f"<input type=\"hidden\" name=\"token\" "
            f"value=\"{self.form_token}\">"
            + self._t("<label>Interface language "
                      "<select name=\"language\">")
            + language_options
            + self._t("</select></label> <label>Text size "
                      "<select name=\"text_size\">")
            + options(TEXT_SIZES, _TEXT_SIZE_LABELS,
                      self.display.text_size)
            + self._t("</select></label> <label>Typeface "
                      "<select name=\"typeface\">")
            + options(TYPEFACES, _TYPEFACE_LABELS,
                      self.display.typeface)
            + self._t("</select></label> <label>Line spacing "
                      "<select name=\"line_spacing\">")
            + options(LINE_SPACINGS, _LINE_SPACING_LABELS,
                      self.display.line_spacing)
            + self._t("</select></label> <label>Theme "
                      "<select name=\"theme\">")
            + options(THEMES, _THEME_LABELS, self.display.theme)
            + self._t("</select></label> <label>Reading width "
                      "<select name=\"width\">")
            + options(READING_WIDTHS, _WIDTH_LABELS,
                      self.display.width)
            + self._t("</select></label> <label>Text alignment "
                      "<select name=\"alignment\">")
            + options(ALIGNMENTS, _ALIGNMENT_LABELS,
                      self.display.alignment)
            + self._t("</select></label> <label>Paragraph spacing "
                      "<select name=\"paragraph_spacing\">")
            + options(PARAGRAPH_SPACINGS,
                      _PARAGRAPH_SPACING_LABELS,
                      self.display.paragraph_spacing)
            + self._t("</select></label> <button type=\"submit\">"
                      "Save display settings</button></form>")
            + self._t("<h2>Start over</h2>")
            + self._t(
                "<p>Chosen a combination that is hard to read? "
                "Resetting only puts these display choices on this "
                "shelf back to their defaults; it does not change "
                "your books, your reading progress, or the "
                "interface language.</p>")
            + "<form action=\"/display\" method=\"post\">"
            f"<input type=\"hidden\" name=\"token\" "
            f"value=\"{self.form_token}\">"
            "<input type=\"hidden\" name=\"action\" value=\"reset\">"
            + self._t("<button type=\"submit\">Reset to defaults"
                      "</button></form>")
            + self._t(
                "<p class=\"sample\">The quick brown fox jumps over "
                "the lazy dog and keeps running across the wide open "
                "field while the morning light spreads slowly over "
                "the quiet hills — a sample at the current size, "
                "typeface, line spacing, theme, width, alignment, "
                "and paragraph spacing, so saving and reloading "
                "shows the change here first.</p>")
            + self._t(
                "<p class=\"sample\">This second sample paragraph "
                "sits below the first, so the gap between "
                "paragraphs — compact, default, or relaxed — shows "
                "here too.</p>")
            + self._t(
                "<p class=\"meta\">These settings style the "
                "reader's pages and the text extracted from books. "
                "Sizes, colors, line spacing, alignment, and "
                "paragraph margins a book states for itself remain "
                "the book's where they are stated on the block "
                "itself, and your browser's zoom still works on "
                "top. Alignment and paragraph spacing apply to the "
                "reading text, not the pages around it, and "
                "plain-text works stay left-aligned with their own "
                "spacing. Paragraph spacing is three fixed steps; "
                "the default is the paragraph gap this reader "
                "always had. A large or extra-large size also "
                "prints larger, and the line spacing, alignment, "
                "and paragraph spacing you choose apply when "
                "printing too; the theme and reading width do "
                "not — printing stays black on white at the "
                "paper's own width. On a phone every width is "
                "the screen.</p>")
        )
        return self._render(self._t("Display"), body)

    def add_page(self, error: str = "",
                 values: dict | None = None) -> bytes:
        """The Add a book form: pick a file, say what it is, done.

        The same signed catalog record the CLI ``add`` writes, made
        here so a non-technical owner never needs a terminal. Title
        and author may be left blank for an EPUB/PDF that states
        them; what the person types always wins.
        """
        v = values or {}

        def field(name, label, size=40, kind="text", extra=""):
            return (
                f"<p><label>{label}<br>"
                f"<input type=\"{kind}\" name=\"{name}\" size=\"{size}\" "
                f"maxlength=\"500\" value=\"{_esc(v.get(name, ''))}\"{extra}>"
                "</label></p>")

        body = (
            self._t("<h1>Add a book</h1>")
            + (f"<p><strong>{self._t('That did not work:')}</strong> "
               f"{_esc(error)}</p>" if error else "")
            + self._t(
                "<p>Pick a book file from this machine and it goes "
                "onto your shelf: stored by its content hash, "
                "catalogued with a record signed by your curator "
                "key, readable here and ready for other shelves to "
                "replicate. Nothing is uploaded to a server — there "
                "is none; the file moves from your browser to this "
                "shelf on this machine.</p>")
            + "<form action=\"/add\" method=\"post\" "
            "enctype=\"multipart/form-data\">"
            f"<input type=\"hidden\" name=\"token\" "
            f"value=\"{self.form_token}\">"
            + self._t("<p><label>Book file (EPUB, PDF, TXT, MD — "
                      "any file)<br>")
            + "<input type=\"file\" name=\"book\" required>"
            "</label></p>"
            + field("title", self._t("Title (blank: read it from the EPUB/PDF)"))
            + field("author", self._t("Author (blank: read it from the EPUB/PDF)"))
            + field("year", self._t("Year"), size=8, kind="number",
                    extra=' min="0" max="2100"')
            + field("language", self._t("Language (pt, en, es, fr…)"), size=12)
            + field("license", self._t("License / rights"))
            + field("tags", self._t("Tags, comma-separated"))
            + self._t("<p><button type=\"submit\">Add to my shelf"
                      "</button></p></form>")
            + "<p class=\"meta\">"
            + self._tf(
                "Up to {0} MiB per book here; a bigger work can "
                "still enter with the ",
                MAX_UPLOAD_BYTES // (1024 * 1024))
            + self._command("add big-book.pdf --title \"…\"")
            + self._t(" command on this machine. Only add works you have the "
            "right to share — the license field is your signed claim, "
            "and other shelves judge it for themselves.</p>")
        )
        return self._render(self._t("Add a book"), body)

    def _curator_identity(self) -> Identity:
        if self._identity is None:
            if self.node.path is not None:
                identity, _created = load_or_create_identity_file(
                    self.node.path / "curator.key")
                self._identity = identity
            else:
                self._identity = Identity.generate()
        return self._identity

    def add_upload(self, fields: dict, filename: str,
                   data: bytes) -> tuple[str, bool]:
        """Add one uploaded work; ``(work_id, already_held)``.

        The identical path the CLI ``add`` takes -- ``node.add_work``
        with this shelf's curator key -- so the work is the same
        content-addressed, signed, replicable object either way.
        The uploaded filename contributes only its suffix, as the
        format; it never touches the filesystem.
        """
        if not data:
            raise ValueError(self._t("that file is empty"))
        if len(data) > MAX_UPLOAD_BYTES:
            raise ValueError(self._tf(
                "that file is larger than {0} MiB; add it with "
                "the command line on this machine instead",
                MAX_UPLOAD_BYTES // (1024 * 1024)))
        suffix = ""
        if "." in filename:
            tail = filename.rsplit(".", 1)[1].lower()
            if tail.isalnum() and len(tail) <= 10:
                suffix = "." + tail
        title = fields.get("title", "").strip()
        author = fields.get("author", "").strip()
        language = fields.get("language", "").strip()
        license_text = fields.get("license", "").strip()
        tags = [t.strip() for t in fields.get("tags", "").split(",")
                if t.strip()]
        year_text = fields.get("year", "").strip()
        year = None
        if year_text:
            try:
                year = int(year_text)
            except ValueError:
                raise ValueError(self._t("the year must be a whole number"))
            if not 0 <= year <= 2100:
                raise ValueError(self._t("the year must be between 0 and 2100"))
        if suffix in (".epub", ".pdf") and not (title and author):
            extract = (extract_epub_metadata if suffix == ".epub"
                       else extract_pdf_metadata)
            try:
                found = extract(data)
            except MetadataError:
                found = None
            if found is not None:
                title = title or found.title
                author = author or found.author
                year = year if year is not None else found.year
                language = language or found.language
                license_text = license_text or found.rights
                tags = tags or found.tags
        if not title:
            raise ValueError(self._t(
                "give the work a title — this file does not state "
                "one the reader can read"))
        with self._add_lock:
            work_id = work_id_for(data)
            if self.node.has_work(work_id) \
                    and self.node.records_for(work_id):
                return work_id, True
            try:
                record = self.node.add_work(
                    data, self._curator_identity(), title=title,
                    author=author, year=year, language=language,
                    license=license_text, tags=tags, format=suffix)
            except (OSError, ValueError) as error:
                raise ValueError(self._friendly(error)) from error
        self.network.note_local_change()
        return record.work_id, False

    def write_page(self, error: str = "",
                   values: dict | None = None) -> bytes:
        """The Write form: publish your own text as a work.

        Stage 3 of the writing space the owner asked for: the text
        becomes a real work through the identical ``add_work``
        path an uploaded book takes. A validation failure
        redisplays the form with the draft intact -- the reader
        never eats someone's writing.
        """
        v = dict(values or {})
        if self._t("author") not in v:
            v[self._t("author")] = self._curator_identity().pseudonym
        license_choice = v.get("license_choice", WRITE_LICENSES[0])
        options = "".join(
            f"<option value=\"{_esc(name)}\""
            f"{' selected' if name == license_choice else ''}>"
            f"{_esc(name)}</option>"
            for name in WRITE_LICENSES)

        def field(name, label, size=40):
            return (
                f"<p><label>{label}<br>"
                f"<input type=\"text\" name=\"{name}\" size=\"{size}\" "
                f"maxlength=\"500\" value=\"{_esc(v.get(name, ''))}\">"
                "</label></p>")

        body = (
            self._t("<h1>Write</h1>")
            + (f"<p><strong>{self._t('That did not work:')}</strong> "
               f"{_esc(error)} "
               + self._t("Your text is still below, untouched.")
               + "</p>" if error else "")
            + self._t(
                "<p>Write a text and publish it onto your shelf. It "
                "becomes a work like any book here: stored by its "
                "content hash, catalogued with a record signed by "
                "your curator key, searchable, readable, and ready "
                "for other shelves to replicate. This publishes a "
                "work into the library — there is no feed, no "
                "subscription, and no server it is posted to.</p>")
            + self._t(
                "<p>Published works cannot be edited in place: "
                "changing the text makes a new work with a new "
                "hash, linked as a new edition of the old one, so "
                "every copy anyone already keeps stays exactly "
                "what it was.</p>")
            + "<form action=\"/write\" method=\"post\">"
            f"<input type=\"hidden\" name=\"token\" "
            f"value=\"{self.form_token}\">"
            + field("title", self._t("Title"))
            + field("author", self._t("Author (your shelf pseudonym, "
                    "unless you sign another name)"))
            + field("language", self._t("Language (pt, en, es, fr…)"), size=12)
            + self._t("<p><label>License / rights<br>")
            + f"<select name=\"license_choice\">{options}</select>"
            "</label></p>"
            + field("license_custom",
                    self._t("…or state your own license / rights")
)            + field("tags", self._t("Tags, comma-separated"))
            + field("edition_of",
                    self._t("New edition of (work ID, optional)"), size=60)
            + "<p><label>"
            + self._tf(
                "Your text (plain text or Markdown, up to {0} "
                "characters)", self._num(MAX_WRITE_TEXT_CHARS))
            + "<br><textarea name=\"text\" rows=\"24\" cols=\"72\">"
            f"{_esc(v.get('text', ''))}</textarea></label></p>"
            + self._t("<p><button type=\"submit\">Publish on my "
                      "shelf</button></p></form>")
            + self._t(
                "<p class=\"meta\">Only publish writing you have "
                "the right to share — the license is your signed "
                "claim, and other shelves judge it for themselves. "
                "Rich formats (EPUB, PDF) enter through Add a book "
                "instead.</p>")
        )
        return self._render(self._t("Write"), body)

    def publish_text(self, fields: dict) -> tuple[str, bool]:
        """Publish a written text; ``(work_id, already_held)``.

        The identical ``node.add_work`` path the CLI ``add`` and
        the upload form take, with the text stored as Markdown so
        first-class reading and full-text search apply. Raises
        ValueError with a friendly reason; the caller redisplays
        the draft.
        """
        title = fields.get("title", "").strip()
        if not title:
            raise ValueError(self._t("give your text a title"))
        # Browsers submit textarea lines as CRLF; the work is the
        # text with plain LF lines, so the same writing hashes
        # the same from any browser.
        text = fields.get("text", "").replace("\r\n", "\n") \
            .replace("\r", "\n")
        if not text.strip():
            raise ValueError(self._t("write something first — the text is empty"))
        if len(text) > MAX_WRITE_TEXT_CHARS:
            raise ValueError(self._tf(
                "that text is {0} characters; the Write page "
                "takes up to {1}. Publish it as a file through "
                "Add a book instead",
                self._num(len(text)),
                self._num(MAX_WRITE_TEXT_CHARS)))
        edition_of = fields.get("edition_of", "").strip()
        if edition_of:
            if not is_valid_work_id(edition_of) or (
                    not self.node.records_for(edition_of)
                    and edition_of not in self.node.manifests):
                raise ValueError(self._t(
                    "that edition link names no work this shelf "
                    "knows; clear it, or paste the work ID from the "
                    "earlier edition's page"))
        license_text = fields.get("license_custom", "").strip() or \
            fields.get("license_choice", "").strip()
        if license_text and license_text not in WRITE_LICENSES \
                and not fields.get("license_custom", "").strip():
            raise ValueError(self._t(
                "choose a license from the list, or state your own"))
        data = text.encode("utf-8")
        with self._add_lock:
            work_id = work_id_for(data)
            if work_id == edition_of:
                raise ValueError(self._t(
                    "that text is identical to the edition it would "
                    "replace — change something, or publish it "
                    "without the edition link"))
            if self.node.has_work(work_id) \
                    and self.node.records_for(work_id):
                return work_id, True
            try:
                record = self.node.add_work(
                    data, self._curator_identity(), title=title,
                    author=fields.get("author", "").strip(),
                    year=time.gmtime().tm_year,
                    language=fields.get("language", "").strip(),
                    license=license_text,
                    tags=[t.strip() for t in
                          fields.get("tags", "").split(",")
                          if t.strip()],
                    format=".md", edition_of=edition_of,
                    provenance="Written in the LIV reader")
            except (OSError, ValueError) as error:
                raise ValueError(self._friendly(error)) from error
        self.network.note_local_change()
        return record.work_id, False

    def add_note(self, work_id: str, fields: dict) -> None:
        """Sign a comment/review about a work with this shelf's
        curator key and keep it, ready to replicate. Raises
        ValueError with a friendly reason."""
        kind = fields.get("kind", "comment").strip() or "comment"
        rating_text = fields.get("rating", "").strip()
        rating = None
        if rating_text:
            try:
                rating = int(rating_text)
            except ValueError:
                raise ValueError(self._t("the rating must be 1 to 5 stars"))
            if not 1 <= rating <= 5:
                raise ValueError(self._t("the rating must be 1 to 5 stars"))
            kind = "review"
        with self._add_lock:
            self.node.publish_note(
                self._curator_identity(), work_id,
                fields.get("text", ""), kind=kind, rating=rating)

    def _follow_form(self, curator: str, return_to: str) -> str:
        """Follow/unfollow button for one curator key. Following
        is a local reader choice only — never published."""
        following = self.node.is_following(curator)
        action = "unfollow" if following else "follow"
        label = self._t("Unfollow") if following else self._t("Follow")
        badge = (" <strong>" + self._t("curator you follow") + "</strong>"
                 if following else "")
        return (
            f"{badge} <form action=\"/follow/{quote(curator)}\" "
            f"method=\"post\" style=\"display:inline\">"
            f"<input type=\"hidden\" name=\"token\" "
            f"value=\"{self.form_token}\">"
            f"<input type=\"hidden\" name=\"action\" "
            f"value=\"{action}\">"
            f"<input type=\"hidden\" name=\"return_to\" "
            f"value=\"{_esc(return_to)}\">"
            f"<button type=\"submit\">{label}</button></form>")

    def following_page(self) -> bytes:
        """Curators you follow, their recent signed notes across
        works, and their current collections. Chronological by
        claimed date; no ranking, no engagement metrics."""
        import time as _time

        followed = sorted(self.node.followed_curators)
        parts = [self._t("<h1>Curators you follow</h1>"),
                 self._t("<p class=\"meta\">Following is your choice on this "
                 "shelf only — it is never published, signed, or "
                 "shared. Notes and collections from curators you "
                 "follow are shown first on each work and replicate "
                 "preferentially within the same budgets as "
                 "everyone else.</p>")]
        if not followed:
            parts.append(
                self._t("<p>You do not follow any curator yet. Open a "
                "curator's page — from a work's catalog line or a "
                "note's byline — and choose Follow.</p>"))
            return self._render(self._t("Curators you follow"), "".join(parts))
        from .identity import pseudonym_for
        parts.append(self._t("<h2>Following</h2>"))
        for key in followed:
            parts.append(
                "<div class=\"work\"><div class=\"meta\">"
                f"<a href=\"/curator/{quote(key)}\">"
                f"{_esc(pseudonym_for(key))}</a>"
                + self._follow_form(key, "/following")
                + "</div></div>")
        notes = self.node.followed_notes()
        parts.append(self._t("<h2>Recent notes from curators you follow</h2>"))
        if not notes:
            parts.append(self._t("<p class=\"meta\">No signed notes from "
                         "them on this shelf yet.</p>"))
        for note in notes:
            when = self._date(note.created_at) \
                if note.created_at else self._t("undated")
            records = self.node.records_for(note.work_id)
            title = records[0].title if records else note.work_id
            label = self._t("Review") if note.kind == "review" else self._t("Comment")
            stars = ""
            if note.rating:
                stars = " " + "★" * note.rating + "☆" * (5 - note.rating)
            paragraphs = "".join(
                f"<p>{_esc(block).replace(chr(10), '<br>')}</p>"
                for block in note.text.split("\n\n") if block.strip())
            parts.append(
                "<div class=\"work\">"
                f"<div class=\"meta\">{label}{stars} · "
                f"<a href=\"/curator/{quote(note.curator)}\">"
                f"{_esc(note.curator_pseudonym)}</a> · {when} "
                "" + self._t("(claimed date, signed note) · on ") + ""
                f"<a href=\"/work/{quote(note.work_id)}\">"
                f"{_esc(title)}</a></div>"
                f"{paragraphs}</div>")
        collections = self.node.followed_collections()
        parts.append(self._t("<h2>Collections from curators you follow</h2>"))
        if not collections:
            parts.append(self._t("<p class=\"meta\">No current collections "
                         "from them on this shelf yet.</p>"))
        for collection_id, collection in collections:
            parts.append(
                "<div class=\"work\">"
                f"<div class=\"meta\"><a href=\"/collection/"
                f"{quote(collection_id)}\">"
                f"{_esc(collection.name)}</a> · " + self._t("by") + " "
                f"<a href=\"/curator/{quote(collection.curator)}\">"
                f"{_esc(collection.curator_pseudonym)}</a></div></div>")
        return self._render(self._t("Curators you follow"), "".join(parts))

    def _notes_html(self, work_id: str, error: str = "",
                    values: dict | None = None) -> str:
        """Signed comments/reviews about this work, and the form
        to write one. Notes are signed records replicated between
        shelves; there is no central moderation — this shelf shows
        what it kept, and curators you block are hidden."""
        import time as _time

        v = values or {}
        notes = self.node.notes_for(work_id)
        parts = [self._t("<h2>Notes from readers</h2>")]
        if error:
            parts.append(
                f"<p><strong>That note did not post:</strong> "
                f"{_esc(error)}</p>")
        if not notes:
            parts.append(
                self._t("<p class=\"meta\">No signed notes about this work "
                "on this shelf yet. Yours can be the first.</p>"))
        for note in notes:
            when = self._date(note.created_at) \
                if note.created_at else self._t("undated")
            label = self._t("Review") if note.kind == "review" else self._t("Comment")
            stars = ""
            if note.rating:
                stars = " " + "★" * note.rating + "☆" * (5 - note.rating)
            paragraphs = "".join(
                f"<p>{_esc(block).replace(chr(10), '<br>')}</p>"
                for block in note.text.split("\n\n") if block.strip())
            parts.append(
                "<div class=\"work\">"
                f"<div class=\"meta\">{label}{stars} · "
                f"<a href=\"/curator/{quote(note.curator)}\">"
                f"{_esc(note.curator_pseudonym)}</a> · {when} "
                "" + self._t("(claimed date, signed note)") + ""
                + self._follow_form(note.curator,
                                    f"/work/{work_id}")
                + "</div>"
                f"{paragraphs}</div>")
        kind = v.get("kind", "comment")
        rating = v.get("rating", "")
        kind_options = "".join(
            f"<option value=\"{k}\""
            f"{' selected' if kind == k else ''}>"
            f"{self._t(k.capitalize())}</option>"
            for k in ("comment", "review"))
        rating_options = self._t("<option value=\"\">no rating</option>") + "".join(
            f"<option value=\"{r}\""
            f"{' selected' if rating == str(r) else ''}>"
            f"{'★' * r}</option>"
            for r in range(1, 6))
        parts.append(
            self._t("<h3>Write a note</h3>")
            + self._t(
                "<p class=\"meta\">Signed with this shelf's "
                "curator key and replicated to other shelves like "
                "the catalog. There is no central moderation: each "
                "reader follows and blocks curators for "
                "themselves.</p>")
            + f"<form action=\"/note/{quote(work_id)}\" "
            "method=\"post\">"
            f"<input type=\"hidden\" name=\"token\" "
            f"value=\"{self.form_token}\">"
            f"<p><label>{self._t('Kind')} "
            f"<select name=\"kind\">{kind_options}"
            "</select></label> "
            f"<label>{self._t('Rating')} "
            f"<select name=\"rating\">"
            f"{rating_options}</select></label></p>"
            + self._t("<p><label>Your note<br>")
            + f"<textarea name=\"text\" rows=\"6\" cols=\"60\" "
            f"maxlength=\"{MAX_NOTE_TEXT}\" required>"
            f"{_esc(v.get('text', ''))}</textarea></label></p>"
            + self._t("<p><button type=\"submit\">Sign and post "
                      "note</button></p></form>"))
        return "".join(parts)

    def home(self, page: int = 1, error: str = "",
             reading_page: int = 1,
             reading_error: str = "",
             starter_notice: bool = False,
             starter_error: str = "") -> bytes:
        if error:
            body = (self._t("<h1>Your shelf</h1>")
                    + _search_form(language=self.lang)
                    + "<p>" + self._tf(
                        "That page number does not work: {0}. "
                        "Nothing was listed; ", _esc(error))
                    + "<a href=\"/\">"
                    + self._t("go to the first page of the catalog")
                    + "</a>.</p>")
            return self._render(self._t("LIV — Library"), body)
        # One line per distinct work, a page of MAX_RESULTS at a
        # time in the same title order the capped listing always
        # showed, so pages are consecutive slices with no gaps or
        # repeats; the header counts records, so the note counts
        # distinct works -- the denominator of what is listed. A
        # page past the end clamps to the last page (the note
        # says which page this is), never an empty catalog that
        # looks like an empty shelf.
        catalog = _dedupe_by_work(
            sorted(self.node.records.values(), key=lambda r: r.title.lower())
        )
        last_page = max(1, -(-len(catalog) // MAX_RESULTS))
        page = min(max(page, 1), last_page)
        start = (page - 1) * MAX_RESULTS
        records = catalog[start:start + MAX_RESULTS]
        # "Continue reading" pages independently above the
        # catalog (reading_page beside page); each listing's
        # pager carries the other's clamped page when it is not
        # the first, so paging one never resets the other. With
        # no reading paging in play the catalog hrefs are exactly
        # what they always were.
        continue_reading, reading_page = self._continue_reading(
            reading_page, catalog_page=page, error=reading_error)
        note = ""
        pager = ""
        if last_page > 1:
            note = (
                "<p class=\"meta\">"
                + self._tf(
                    "Showing {0}–{1} of {2} works in this shelf's "
                    "catalog, by title (page {3} of {4}).",
                    self._num(start + 1),
                    self._num(start + len(records)),
                    self._num(len(catalog)), page, last_page)
                + "</p>")
            suffix = (f"&amp;reading_page={reading_page}"
                      if reading_page > 1 else "")
            links = []
            if page > 1:
                links.append(
                    f"<a href=\"/?page={page - 1}{suffix}\">"
                    + self._t("Previous page") + "</a>")
            if page < last_page:
                links.append(
                    f"<a href=\"/?page={page + 1}{suffix}\">"
                    + self._t("Next page") + "</a>")
            pager = ("<p class=\"meta\">" + " · ".join(links)
                     + "</p>")
        stats = self.node.stats()
        body = (
            self._t("<h1>Your shelf</h1>")
            + "<p class=\"meta\">"
            + self._tf(
                "{0} catalog record(s), {1} work(s) held here, "
                "{2} collection(s). Search runs locally; nothing "
                "leaves this machine."
                if not self.network.running else
                "{0} catalog record(s), {1} work(s) held here, "
                "{2} collection(s). Search runs locally.",
                self._num(stats["records"]),
                self._num(stats["works_held"]),
                self._num(stats["collections"]))
            + "</p>"
            + self._network_strip()
            + _search_form(language=self.display.language)
            + (self._t(
                "<p><strong>The starter works are on your shelf "
                "now.</strong> Open one below and read — they are "
                "yours to keep, copy, and hand on.</p>")
               if starter_notice else "")
            + (("<p>" + self._t("That did not work:")
                + " " + _esc(starter_error) + "</p>")
               if starter_error else "")
            + continue_reading
            + self._t("<h2>Catalog</h2>") + note
            + ("".join(_record_line(self.node, r, self.display.language,
                       available_on_network=self.network.running) for r in records)
               or self._first_run_guide())
            + pager
        )
        return self._render(self._t("LIV — Library"), body)

    def search(
        self, query: str, full_text: bool = False,
        filters: SearchFilters | None = None, error: str = "",
        page: int = 1,
    ) -> bytes:
        query = query[:MAX_QUERY_LENGTH]
        if error:
            # The error may name a filter or the page number, so
            # the wording stays neutral about which it was.
            body = (self._t("<h1>Search</h1>")
                    + _search_form(query, language=self.lang)
                    + "<p>" + self._tf(
                        "That search does not work: {0}. Nothing "
                        "was searched; fix it and try again.",
                        _esc(error)) + "</p>")
            return self._render(self._t("Search"), body)
        if full_text:
            # The bounded scan already collects and ranks every
            # hit before its limit cuts the list, so asking for
            # all of them costs no extra scan and lets the pages
            # walk the hits in ranked order, like catalog search
            # below. Hits cannot outnumber held works, which
            # cannot outnumber manifests. A page past the end
            # clamps to the last page, like the other listings.
            report = self.node.search_full_text(
                query,
                limit=max(len(self.node.manifests), MAX_RESULTS))
            total = report.total_hits
            last_page = max(1, -(-total // MAX_RESULTS))
            page = min(max(page, 1), last_page)
            start = (page - 1) * MAX_RESULTS
            hits = report.hits[start:start + MAX_RESULTS]
            matched = (
                self._tf(
                    "Showing {0}–{1} of {2} held work(s) that "
                    "match inside their text (page {3} of {4})",
                    self._num(start + 1),
                    self._num(start + len(hits)),
                    self._num(total), page, last_page)
                if last_page > 1 else
                self._tf("{0} held work(s) match inside their text",
                         self._num(len(hits))))
            parts = [
                self._t("<h1>Search</h1>")
                + _search_form(query, full_text=True,
                               language=self.lang),
                f"<p class=\"meta\">{matched}; "
                + self._tf("{0} held work(s) searched",
                           self._num(report.scanned))
                + (self._tf(
                    ", {0} skipped (unparseable as claimed, "
                    "oversized, or unverifiable)",
                    self._num(report.skipped))
                   if report.skipped else "")
                + (self._t("; the scan stopped at its cap, so not "
                           "every held work was searched")
                   if report.truncated else "")
                + self._t(". Catalog-only works are never fetched "
                          "to search them.</p>"),
            ]
            for hit in hits:
                where = f" · {_esc(hit.location)}" if hit.location else ""
                parts.append(
                    _record_line(self.node, hit.record, self.display.language,
                             available_on_network=self.network.running)
                    + "<div class=\"meta\">"
                    + self._tf("{0} matching word(s)",
                               self._num(hit.occurrences))
                    + f"{where}</div><div>{_esc(hit.snippet)}</div>"
                )
            if not hits:
                parts.append(self._t("<p>No matches inside held works.</p>"))
            if last_page > 1:
                links = []
                if page > 1:
                    links.append(
                        "<a href=\"/search?"
                        + _esc(urlencode(
                            {"q": query, "full": "1",
                             "page": page - 1}))
                        + "\">" + self._t("Previous page") + "</a>")
                if page < last_page:
                    links.append(
                        "<a href=\"/search?"
                        + _esc(urlencode(
                            {"q": query, "full": "1",
                             "page": page + 1}))
                        + "\">" + self._t("Next page") + "</a>")
                parts.append(
                    "<p class=\"meta\">" + " · ".join(links) + "</p>")
            return self._render(self._t("Search"), "".join(parts))
        # The search already scores every record before its
        # limit cuts the list, so asking for all matches costs
        # no extra scan and lets the pages walk distinct
        # matching works in ranked order -- deduplicated before
        # slicing, so a work catalogued twice never eats two
        # slots or straddles a page boundary. A page past the
        # end clamps to the last page, like the other listings.
        matches = self.node.search(
            query, limit=max(len(self.node.records), MAX_RESULTS),
            filters=filters)
        works = _dedupe_by_work(matches)
        total = len(works)
        last_page = max(1, -(-total // MAX_RESULTS))
        page = min(max(page, 1), last_page)
        start = (page - 1) * MAX_RESULTS
        results = works[start:start + MAX_RESULTS]
        if last_page > 1:
            header = self._tf(
                "Showing {0}–{1} of {2} work(s) that match in the "
                "local catalog (page {3} of {4}).",
                self._num(start + 1),
                self._num(start + len(results)),
                self._num(total), page, last_page)
        else:
            header = self._tf(
                "{0} work(s) match in the local catalog.",
                self._num(total))
        pager = ""
        if last_page > 1:
            f = filters or SearchFilters()
            params = {"q": query}
            if f.languages:
                params["lang"] = ", ".join(f.languages)
            if f.formats:
                params["format"] = ", ".join(f.formats)
            if f.tags:
                params["tag"] = ", ".join(f.tags)
            if f.author:
                params["author"] = f.author
            if f.year_from is not None:
                params["year_from"] = f.year_from
            if f.year_to is not None:
                params["year_to"] = f.year_to
            if f.held_only:
                params["held"] = "1"
            links = []
            if page > 1:
                links.append(
                    "<a href=\"/search?"
                    + _esc(urlencode({**params, "page": page - 1}))
                    + "\">" + self._t("Previous page") + "</a>")
            if page < last_page:
                links.append(
                    "<a href=\"/search?"
                    + _esc(urlencode({**params, "page": page + 1}))
                    + "\">" + self._t("Next page") + "</a>")
            pager = ("<p class=\"meta\">" + " · ".join(links)
                     + "</p>")
        body = (
            self._t("<h1>Search</h1>")
            + _search_form(query, filters=filters,
                           language=self.lang)
            + f"<p class=\"meta\">{header}</p>"
            + ("".join(_record_line(self.node, r, self.lang,
                             available_on_network=self.network.running)
                       for r in results)
               or self._t(
                   "<p>No matches. You only find what this shelf "
                   "has seen — sync from more peers to widen the "
                   "catalog.</p>"))
            + pager
        )
        return self._render(self._t("Search"), body)

    def work_page(self, work_id: str, page: int = 1,
                  error: str = "", editions_page: int = 1,
                  editions_error: str = "",
                  notice: str = "", note_error: str = "",
                  note_values: dict | None = None,
                  network_error: str = "") -> bytes | None:
        records = self.node.records_for(work_id)
        if not records and work_id not in self.node.manifests:
            return None
        held = self.node.has_work(work_id)
        title = records[0].title if records else work_id
        # Both listings' clamped pages are settled before either
        # section renders: the catalog records page as ``page``
        # and the other editions independently below them
        # (``editions_page`` beside ``page``, mirroring a curator
        # page's collections beside their works), and each
        # section's pager carries the other's clamped page when
        # it is not the first, so paging one never resets the
        # other. A malformed page carries nothing into the other
        # section's links (page 1 here), and the other listing
        # still lists -- paged, if its own parameter was good --
        # beside its error; both malformed report both errors,
        # each in its own section, under the header. Editions
        # are deduplicated by work before slicing, as the capped
        # listing always did, so several records for one edition
        # never eat several slots.
        editions = _dedupe_by_work(self.node.editions_of(work_id))
        records_last_page = max(
            1, -(-len(records) // MAX_RESULTS))
        page = 1 if error else min(
            max(page, 1), records_last_page)
        editions_last_page = max(
            1, -(-len(editions) // MAX_RESULTS))
        editions_page = 1 if editions_error else min(
            max(editions_page, 1), editions_last_page)
        parts = [f"<h1{_lang_attr(records)}>{_esc(title)}</h1>"]
        if notice:
            parts.append(f"<p><strong>{_esc(self._t(notice))}</strong></p>")
        if network_error:
            parts.append(
                "<p>" + self._t("That did not work:") + " "
                + _esc(self._t(network_error)) + "</p>")
        if held:
            readable = any(r.format in _READABLE_FORMATS for r in records)
            if readable:
                parts.append(f"<p><a href=\"/read/{quote(work_id)}\">{self._t('Read here')}</a> · ")
            else:
                parts.append("<p>")
            parts.append(
                f"<a href=\"/download/{quote(work_id)}\">{self._t('Download verified copy')}</a> · "
                f"<a href=\"/write?edition_of={quote(work_id)}\">{self._t('Publish a new edition')}</a></p>"
                + self._t(
                    "<p class=\"meta\">Bytes are hash-verified "
                    "against the work ID before they are handed "
                    "over.</p>"))
        elif self.network.running:
            parts.append(self._t(
                "<p><span class=\"badge\">available on the "
                "network</span> This shelf knows the work but "
                "does not hold its chunks yet. Download it from "
                "the shelves serving it; every chunk is checked "
                "against its fingerprint, and an interrupted "
                "download resumes where it stopped.</p>"))
            parts.append(
                f"<form action=\"/network/fetch/{quote(work_id)}\" "
                "method=\"post\">"
                f"<input type=\"hidden\" name=\"token\" "
                f"value=\"{self.form_token}\">"
                "<button type=\"submit\">"
                + self._t("Download from the network and read")
                + "</button></form>")
        else:
            parts.append(self._t(
                "<p><span class=\"badge\">catalog only</span> This "
                "shelf knows the work but does not hold its chunks. "
                "Sync from a peer that pins it (<code>sync</code> / "
                "<code>sync-known</code>); opening this page never "
                "dials anyone.</p>"))
            parts.append(
                "<p><a href=\"/network\">"
                + self._t("Connect to the network to download it")
                + "</a></p>")
        # Paged like every other listing: anyone can sign a record
        # for the same work, and rendering each full metadata block
        # made this page megabytes on every reload, so pages are
        # consecutive MAX_RESULTS slices of the catalog order the
        # capped listing always showed; a page past the end clamps
        # to the last page, whose note says which it is (the clamp
        # happened above, before either section rendered). Title/
        # readable above still consider every record. A malformed
        # ``page`` is reported in this section only -- the header,
        # held/catalog-only state, progress form, and editions
        # were asked for correctly and still render -- even when
        # there are no records at all (a manifest-only work).
        if error:
            href = f"/work/{quote(work_id)}"
            if editions_page > 1:
                href += f"?editions_page={editions_page}"
            parts.append(
                "<p>" + self._tf(
                    "That page number does not work: {0}. "
                    "Nothing was listed here; ", _esc(error))
                + f"<a href=\"{href}\">"
                + self._t("go to the first page of this work's "
                          "catalog records")
                + "</a>.</p>")
        else:
            start = (page - 1) * MAX_RESULTS
            shown = records[start:start + MAX_RESULTS]
            if records_last_page > 1:
                parts.append(
                    "<p class=\"meta\">"
                    + self._tf(
                        "Showing {0}–{1} of {2} catalog records "
                        "for this work (page {3} of {4}).",
                        self._num(start + 1),
                        self._num(start + len(shown)),
                        self._num(len(records)), page,
                        records_last_page)
                    + "</p>")
            for record in shown:
                rows = [
                    ("Author", record.author), ("Year", record.year),
                    ("Language", record.language), ("Edition", record.edition),
                    ("Format", record.format), ("ISBN", record.isbn),
                    ("DOI", record.doi), ("License / rights", record.license),
                    ("Provenance", record.provenance),
                    ("Tags", ", ".join(record.tags)),
                    ("Size", self._tf("{0} bytes",
                                      self._num(record.size))
                     if record.size else ""),
                ]
                parts.append("<div class=\"work\">" + "".join(
                    f"<div><strong>{_esc(self._t(k))}:</strong> "
                    f"{_esc(v)}</div>"
                    for k, v in rows if v not in ("", None)
                ))
                parts.append(
                    f"<div class=\"meta\">{self._t('catalogued by ')}"
                    f"<a href=\"/curator/{quote(record.curator)}\">"
                    f"{_esc(record.curator_pseudonym)}</a></div></div>"
                )
            if records_last_page > 1:
                suffix = (
                    f"&amp;editions_page={editions_page}"
                    if editions_page > 1 else "")
                links = []
                if page > 1:
                    links.append(
                        f"<a href=\"/work/{quote(work_id)}"
                        f"?page={page - 1}{suffix}\">"
                        + self._t("Previous page") + "</a>")
                if page < records_last_page:
                    links.append(
                        f"<a href=\"/work/{quote(work_id)}"
                        f"?page={page + 1}{suffix}\">"
                        + self._t("Next page") + "</a>")
                parts.append(
                    "<p class=\"meta\">" + " · ".join(links)
                    + "</p>")
        parts.append(self._t("<h2>Your reading</h2>")
                     + self._progress_form(work_id))
        parts.append(self._notes_html(work_id, note_error, note_values))
        # The editions page the same way, in the order the capped
        # listing always showed; a malformed ``editions_page`` is
        # reported under its heading only, even when there are no
        # other editions to list, and its recovery link keeps the
        # records page.
        if editions_error:
            href = f"/work/{quote(work_id)}"
            if page > 1:
                href += f"?page={page}"
            parts.append(
                self._t("<h2>Other editions</h2>")
                + "<p>" + self._tf(
                    "That page number does not work: {0}. "
                    "Nothing was listed here; ",
                    _esc(editions_error))
                + f"<a href=\"{href}\">"
                + self._t("go to the first page of this work's "
                          "other editions")
                + "</a>.</p>")
        elif editions:
            start = (editions_page - 1) * MAX_RESULTS
            shown = editions[start:start + MAX_RESULTS]
            note = ""
            pager = ""
            if editions_last_page > 1:
                note = (
                    "<p class=\"meta\">"
                    + self._tf(
                        "Showing {0}–{1} of {2} other editions "
                        "(page {3} of {4}).",
                        self._num(start + 1),
                        self._num(start + len(shown)),
                        self._num(len(editions)), editions_page,
                        editions_last_page)
                    + "</p>")
                links = []
                for target, label in (
                        (editions_page - 1, "Previous page"),
                        (editions_page + 1, "Next page")):
                    if not 1 <= target <= editions_last_page:
                        continue
                    href = (f"/work/{quote(work_id)}"
                            f"?editions_page={target}")
                    if page > 1:
                        href = (f"/work/{quote(work_id)}"
                                f"?page={page}"
                                f"&amp;editions_page={target}")
                    links.append(
                        f"<a href=\"{href}\">{self._t(label)}</a>")
                pager = ("<p class=\"meta\">"
                         + " · ".join(links) + "</p>")
            parts.append(self._t("<h2>Other editions</h2>") + note
                         + "".join(
                             _record_line(self.node, r, self.lang,
                             available_on_network=self.network.running)
                             for r in shown)
                         + pager)
        parts.append(
            f"<p class=\"meta\">{self._t('Work ID:')} "
            f"<code>{_esc(work_id)}</code></p>")
        return self._render(title, "".join(parts))

    def read_page(self, work_id: str) -> bytes | None:
        """TXT/MD in place, escaped; EPUB/PDF in place as extracted
        plain text. Returns None when the work is not held or no
        record claims a readable format. A work claimed as EPUB or
        PDF whose bytes do not parse as one gets an honest page and
        the download, never a rendering of whatever the bytes
        actually are."""
        records = self.node.records_for(work_id)
        if not any(r.format in _READABLE_FORMATS for r in records):
            return None
        try:
            data = self.node.get_work(work_id)
        except (KeyError, IntegrityError):
            return None
        title = records[0].title
        lang = _lang_attr(records)
        header = (
            f"<h1{lang}>{_esc(title)}</h1>"
            f"<p class=\"meta\"><a href=\"/work/{quote(work_id)}\">{self._t('About this work')}</a> · "
            f"<a href=\"/download/{quote(work_id)}\">{self._t('Download verified copy')}</a></p>"
        )
        footer = self._t("<h2>Your reading</h2>") + self._progress_form(
            work_id, return_to="read"
        )
        if any(r.format == "epub" for r in records):
            return self._render(title, header + f"<article{lang}>" + self._epub_body(data, work_id) + "</article>" + footer)
        if any(r.format == "pdf" for r in records):
            return self._render(title, header + f"<article{lang}>" + self._pdf_body(data, work_id) + "</article>" + footer)
        text = data.decode("utf-8", errors="replace")
        truncated = len(text) > MAX_READ_CHARS
        body = (
            header
            + f"<article{lang}><pre>{_esc(text[:MAX_READ_CHARS])}</pre></article>"
            + (self._t("<p class=\"meta\">Shown in part; download "
                       "for the full verified text.</p>")
               if truncated else "")
            + footer
        )
        return self._render(title, body)

    def _summary_html(self, blocks, work_id: str,
                      state: dict, depth: int) -> str:
        """A section's label inside its ``<summary>``: the
        summary blocks' escaped segments in order (emphasis
        and vetted internal links as elsewhere), an image
        stated on the label shown on it, a nested section
        rebuilt inside it. No paragraph wrapper and no
        attribute or style from the book, beyond the
        label's stated language, keep-together, writing
        mode, text orientation, and text combine on one
        span —
        the label has no block element to carry them."""
        pieces = []
        for block in blocks:
            if isinstance(block, EpubDetails):
                pieces.append(self._details_html(
                    block, work_id, state, depth + 1))
            elif isinstance(block, EpubFigure):
                pieces.append(self._figure_html(
                    block, work_id, state, depth + 1))
            elif isinstance(block, str):
                if state["budget"] <= 0:
                    state["truncated"] = True
                    state["cut"] = True
                    break
                if (isinstance(block, EpubParagraph)
                        and len(block) <= state["budget"]
                        and getattr(block, "kind", "p") != "hr"):
                    piece = _paragraph_html(block)
                    language = _stated_lang_attr(block)
                    writing = _break_inside_declarations(block)
                    writing.extend(
                        _orphans_widows_declarations(block))
                    writing.extend(
                        _writing_mode_declarations(block))
                    writing.extend(
                        _text_orientation_declarations(block))
                    writing.extend(
                        _text_combine_declarations(block))
                    if language or writing:
                        style = (
                            ' style="' + ";".join(writing) + '"'
                            if writing else "")
                        piece = (f"<span{language}{style}>"
                                 f"{piece}</span>")
                    pieces.append(piece)
                else:
                    pieces.append(
                        _esc(block[:state["budget"]]))
                if len(block) > state["budget"]:
                    state["truncated"] = True
                    state["cut"] = True
                    state["budget"] = 0
                    break
                state["budget"] -= len(block)
            else:
                pieces.append(
                    f'<img src="/image/{quote(work_id)}/'
                    f'{block.index}" alt="{_esc(block.alt)}" '
                    f'loading="lazy"{_image_style(block)}>')
        return " ".join(piece for piece in pieces if piece)

    def _details_html(self, block: EpubDetails, work_id: str,
                      state: dict, depth: int = 0) -> str:
        """One collapsible section rebuilt bare: a
        ``<details>`` carrying only the book's stated
        ``open`` (present only when the book stated it)
        and stated keep-together, line counts, and
        last-line alignment as the fixed declarations
        they name, a
        bare ``<summary>`` around the escaped label when the
        book stated one (without one, the browser supplies
        its own default label), and the content blocks
        rendered as at chapter level. No other attribute or
        style from the book is read, and no script is needed:
        the browser's own disclosure folds the content, at
        the reader's own styling. The display budget counts
        the section's plain text, summary and content alike."""
        summary_blocks = getattr(block, "summary_blocks", [])
        content = getattr(block, "blocks", [])
        if not isinstance(summary_blocks, list):
            summary_blocks = []
        if not isinstance(content, list):
            content = []
        if not summary_blocks and not content:
            return ""
        if depth >= 16:
            # Extraction caps nesting far below this; a
            # hand-built section past it reads as its plain
            # text, escaped.
            shown = _esc(str(block)[:state["budget"]])
            if len(block) > state["budget"]:
                state["truncated"] = True
                state["cut"] = True
                state["budget"] = 0
            else:
                state["budget"] -= len(block)
            return f"<p>{shown}</p>" if shown else ""
        if state["budget"] <= 0 and len(block) > 0:
            state["truncated"] = True
            state["cut"] = True
            return ""
        budget_before = state["budget"]
        declarations = _break_inside_declarations(block)
        declarations.extend(
            _orphans_widows_declarations(block))
        declarations.extend(
            _align_last_declarations(block))
        style = (' style="' + ";".join(declarations) + '"'
                 if declarations else "")
        parts = [f"<details open{style}>"
                 if block.is_open is True
                 else f"<details{style}>"]
        if summary_blocks:
            # The label's own stated last-line alignment
            # rides the <summary> itself — a block
            # container, where the property applies; the
            # section's declaration above is inherited by
            # it where the label states none nearer, as
            # the summary block already carries the
            # effective value either way.
            summary_declarations = []
            for summary_block in summary_blocks:
                if isinstance(summary_block, EpubParagraph):
                    summary_declarations = (
                        _align_last_declarations(
                            summary_block))
                    break
            summary_style = (
                ' style="'
                + ";".join(summary_declarations) + '"'
                if summary_declarations else "")
            parts.append(
                f"<summary{summary_style}>"
                + self._summary_html(
                    summary_blocks, work_id, state, depth)
                + "</summary>")
        if not state["cut"]:
            parts.append(self._epub_blocks_html(
                content, work_id, state, depth + 1))
        parts.append("</details>")
        if len(block) > budget_before:
            state["truncated"] = True
            state["cut"] = True
            state["budget"] = 0
        elif not state["cut"]:
            state["budget"] = budget_before - len(block)
        return "".join(parts)

    def _figure_html(self, block: EpubFigure, work_id: str,
                     state: dict, depth: int = 0) -> str:
        """One captioned figure rebuilt bare: a ``<figure>``
        around the content blocks rendered as at chapter
        level, with a bare ``<figcaption>`` around the
        escaped caption where the book places it — before
        the content, after it, or between blocks,
        carrying the book's stated keep-together as the
        one fixed declaration it names and no other
        attribute or style. An
        image directly in the figure or its caption shows
        its alternative text only as alternative text: the
        book stated its caption, so none is invented from
        the alternative text beside it. A stated but empty
        or hidden caption renders no ``<figcaption>``. The
        display budget counts the figure's plain text,
        caption and content alike."""
        caption_blocks = getattr(block, "caption_blocks", [])
        content = getattr(block, "blocks", [])
        if not isinstance(caption_blocks, list):
            caption_blocks = []
        if not isinstance(content, list):
            content = []
        if not caption_blocks and not content:
            return ""
        caption_at = getattr(block, "caption_at", len(content))
        if (not isinstance(caption_at, int)
                or isinstance(caption_at, bool)):
            caption_at = len(content)
        caption_at = max(0, min(caption_at, len(content)))
        if depth >= 16:
            # Extraction caps nesting far below this; a
            # hand-built figure past it reads as its plain
            # text, escaped.
            shown = _esc(str(block)[:state["budget"]])
            if len(block) > state["budget"]:
                state["truncated"] = True
                state["cut"] = True
                state["budget"] = 0
            else:
                state["budget"] -= len(block)
            return f"<p>{shown}</p>" if shown else ""
        if state["budget"] <= 0 and len(block) > 0:
            state["truncated"] = True
            state["cut"] = True
            return ""
        budget_before = state["budget"]
        declarations = _break_inside_declarations(block)
        declarations.extend(
            _orphans_widows_declarations(block))
        declarations.extend(
            _align_last_declarations(block))
        style = (' style="' + ";".join(declarations) + '"'
                 if declarations else "")
        parts = [f"<figure{style}>"]
        parts.append(self._epub_blocks_html(
            content[:caption_at], work_id, state, depth + 1,
            in_figure=True))
        if caption_blocks and not state["cut"]:
            parts.append(
                "<figcaption>"
                + self._epub_blocks_html(
                    caption_blocks, work_id, state, depth + 1,
                    in_figure=True)
                + "</figcaption>")
        if not state["cut"]:
            parts.append(self._epub_blocks_html(
                content[caption_at:], work_id, state,
                depth + 1, in_figure=True))
        parts.append("</figure>")
        if len(block) > budget_before:
            state["truncated"] = True
            state["cut"] = True
            state["budget"] = 0
        elif not state["cut"]:
            state["budget"] = budget_before - len(block)
        return "".join(parts)

    def _epub_blocks_html(self, blocks, work_id: str,
                          state: dict, depth: int = 0,
                          in_figure: bool = False) -> str:
        """One block flow as HTML — a chapter's, a
        collapsible section's content, or a captioned
        figure's content or caption — with lists, tables,
        and definition lists grouped where they run together
        and consecutive blocks of one stated multi-column
        kind inside one fixed multi-column box.
        ``state`` carries the display budget across chapters
        and groups: text past it and everything placed
        after it stays out, and the cut is reported there.
        ``in_figure`` marks a figure's own blocks: an image
        there is shown bare, its alternative text staying
        alternative text beside the book's own caption,
        instead of gaining an invented one."""
        parts = []
        in_list = ""  # "ul"/"ol" while a list is open
        list_numbered = False  # an item carried its number
        in_table = False
        in_dl = False
        in_columns = ""  # the open multi-column kind, if any
        for block in blocks:
            is_item = (isinstance(block, str)
                       and getattr(block, "kind", "p") == "li")
            is_row = (isinstance(block, str)
                      and getattr(block, "kind", "p") == "tr")
            is_definition = (isinstance(block, str) and getattr(
                block, "kind", "p") in ("dt", "dd"))
            # Consecutive blocks stamped with one stated
            # multi-column kind read inside one fixed
            # multi-column box, balancing across its
            # columns as the book set them; a block of
            # another kind (or none) closes the box, the
            # list/table/definition list inside it first.
            # A ``span`` block — the heading or figure
            # the book sets across every column — is no
            # box of its own: it closes the columns,
            # reads at the full width, and the blocks
            # after it reopen their box.
            columns_kind = _columns_kind(block)
            if columns_kind == "span":
                columns_kind = ""
            if columns_kind != in_columns:
                if in_list:
                    parts.append(f"</{in_list}>")
                    in_list = ""
                    list_numbered = False
                if in_table:
                    parts.append("</table></div>")
                    in_table = False
                if in_dl:
                    parts.append("</dl>")
                    in_dl = False
                if in_columns:
                    parts.append("</div>")
                    in_columns = ""
                if columns_kind:
                    declarations = _columns_declarations(block)
                    parts.append(
                        '<div style="'
                        + ";".join(declarations) + '">')
                    in_columns = columns_kind
            if in_list and not is_item:
                parts.append(f"</{in_list}>")
                in_list = ""
                list_numbered = False
            if in_table and not is_row:
                parts.append("</table></div>")
                in_table = False
            if in_dl and not is_definition:
                parts.append("</dl>")
                in_dl = False
            if isinstance(block, EpubDetails):
                parts.append(self._details_html(
                    block, work_id, state, depth))
                if state["cut"]:
                    break
            elif isinstance(block, EpubFigure):
                parts.append(self._figure_html(
                    block, work_id, state, depth))
                if state["cut"]:
                    break
            elif isinstance(block, str):
                if state["budget"] <= 0:
                    if in_table:
                        parts.append("</table></div>")
                        in_table = False
                    if in_dl:
                        parts.append("</dl>")
                        in_dl = False
                    state["truncated"] = True
                    state["cut"] = True
                    break
                if (isinstance(block, EpubParagraph)
                        and len(block) <= state["budget"]):
                    inner = _paragraph_html(block)
                else:
                    inner = _esc(block[:state["budget"]])
                if is_row and len(block) <= state["budget"]:
                    # Consecutive rows are one table, wrapped
                    # so a wide one scrolls sideways on a
                    # small screen instead of breaking the page.
                    if not in_table:
                        parts.append(
                            '<div class="tablewrap"><table>')
                        in_table = True
                    parts.append(_row_html(block, inner))
                elif is_item:
                    # An ordered list keeps its numbers: the
                    # extraction counted each item (start,
                    # value, reversed), and the value rides
                    # here so a screen reader announces the
                    # book's own numbering. A continuation
                    # paragraph of a numbered item reads as a
                    # paragraph, never as a renumbered item.
                    list_kind = getattr(block, "list_kind", "")
                    if list_kind not in ("ul", "ol"):
                        list_kind = "ul"
                    value = getattr(block, "list_value", None)
                    if not isinstance(value, int) or isinstance(
                            value, bool):
                        value = None
                    if (list_kind == "ol" and value is None
                            and in_list == "ol" and list_numbered):
                        parts.append("</ol>")
                        in_list = ""
                        list_numbered = False
                        parts.append(
                            f"<p{_dir_attr(block)}{_stated_lang_attr(block)}"
                            f"{_align_attr(block)}>{inner}</p>")
                    else:
                        if in_list and (in_list != list_kind
                                        or getattr(block,
                                                   "list_new",
                                                   False)):
                            parts.append(f"</{in_list}>")
                            in_list = ""
                            list_numbered = False
                        if not in_list:
                            parts.append(f"<{list_kind}>")
                            in_list = list_kind
                        marker = (f' value="{value}"'
                                  if list_kind == "ol"
                                  and value is not None else "")
                        if value is not None:
                            list_numbered = True
                        # The book's marker style (letters,
                        # roman numerals, a bullet shape),
                        # re-checked against the allowlist so
                        # no book CSS text reaches the page;
                        # combined with any stated alignment
                        # in one style attribute.
                        declarations = []
                        align = getattr(block, "align", "")
                        if align in ("left", "right", "center",
                                     "justify", "start",
                                     "end"):
                            declarations.append(
                                f"text-align:{align}")
                        declarations.extend(
                            _align_last_declarations(block))
                        declarations.extend(
                            _indent_declarations(block))
                        declarations.extend(
                            _line_height_declarations(block))
                        declarations.extend(
                            _inset_declarations(block))
                        declarations.extend(
                            _shaded_declarations(block))
                        declarations.extend(
                            _bordered_declarations(block))
                        declarations.extend(
                            _border_radius_declarations(
                                block))
                        declarations.extend(
                            _box_shadow_declarations(
                                block))
                        declarations.extend(
                            _text_shadow_declarations(
                                block))
                        declarations.extend(
                            _filter_declarations(
                                block))
                        declarations.extend(
                            _transform_declarations(
                                block))
                        declarations.extend(
                            _mix_blend_mode_declarations(
                                block))
                        declarations.extend(
                            _background_blend_mode_declarations(
                                block))
                        declarations.extend(
                            _isolation_declarations(
                                block))
                        declarations.extend(
                            _box_decoration_break_declarations(
                                block))
                        declarations.extend(
                            _hyphenate_character_declarations(
                                block))
                        declarations.extend(
                            _initial_letter_declarations(
                                block))
                        declarations.extend(
                            _text_box_trim_declarations(
                                block))
                        declarations.extend(
                            _text_box_edge_declarations(
                                block))
                        declarations.extend(
                            _margin_trim_declarations(
                                block))
                        declarations.extend(
                            _initial_letter_align_declarations(
                                block))
                        declarations.extend(
                            _font_palette_declarations(
                                block))
                        declarations.extend(
                            _overflow_anchor_declarations(
                                block))
                        declarations.extend(
                            _hyphenate_limit_chars_declarations(
                                block))
                        declarations.extend(
                            _hyphenate_limit_lines_declarations(
                                block))
                        declarations.extend(
                            _hyphenate_limit_zone_declarations(
                                block))
                        declarations.extend(
                            _overflow_declarations(
                                block))
                        declarations.extend(
                            _scroll_behavior_declarations(
                                block))
                        declarations.extend(
                            _overscroll_behavior_declarations(
                                block))
                        declarations.extend(
                            _scroll_snap_type_declarations(
                                block))
                        declarations.extend(
                            _scroll_snap_align_declarations(
                                block))
                        declarations.extend(
                            _scroll_snap_stop_declarations(
                                block))
                        declarations.extend(
                            _scroll_margin_declarations(
                                block))
                        declarations.extend(
                            _scroll_padding_declarations(
                                block))
                        declarations.extend(
                            _scrollbar_width_declarations(
                                block))
                        declarations.extend(
                            _scrollbar_color_declarations(
                                block))
                        declarations.extend(
                            _scrollbar_gutter_declarations(
                                block))
                        declarations.extend(
                            _cursor_declarations(block))
                        declarations.extend(
                            _user_select_declarations(block))
                        declarations.extend(
                            _touch_action_declarations(
                                block))
                        declarations.extend(
                            _font_feature_settings_declarations(
                                block))
                        declarations.extend(
                            _font_variation_settings_declarations(
                                block))
                        declarations.extend(
                            _font_language_override_declarations(
                                block))
                        declarations.extend(
                            _font_kerning_declarations(
                                block))
                        declarations.extend(
                            _outline_declarations(
                                block))
                        declarations.extend(
                            _clear_declarations(block))
                        declarations.extend(
                            _width_declarations(block))
                        declarations.extend(
                            _height_declarations(block))
                        declarations.extend(
                            _vertical_spacing_declarations(
                                block))
                        declarations.extend(
                            _page_break_declarations(block))
                        declarations.extend(
                            _break_inside_declarations(block))
                        declarations.extend(
                            _orphans_widows_declarations(
                                block))
                        declarations.extend(
                            _writing_mode_declarations(block))
                        declarations.extend(
                            _text_orientation_declarations(
                                block))
                        declarations.extend(
                            _text_combine_declarations(
                                block))
                        declarations.extend(
                            _break_declarations(block))
                        list_style = getattr(
                            block, "list_style", "")
                        if list_style in (
                                "decimal",
                                "decimal-leading-zero",
                                "lower-alpha", "upper-alpha",
                                "lower-roman", "upper-roman",
                                "disc", "circle", "square",
                                "none"):
                            declarations.append(
                                "list-style-type:" + list_style)
                        style = (' style="' + ";".join(declarations)
                                 + '"' if declarations else "")
                        parts.append(
                            f"<li{marker}{_dir_attr(block)}"
                            f"{_stated_lang_attr(block)}"
                            f"{style}>{inner}</li>")
                elif is_definition:
                    # A glossary keeps its term/definition
                    # pairing: consecutive terms and
                    # descriptions are one definition list, so
                    # a screen reader announces which
                    # definition belongs to which term. The
                    # kind is extraction's allowlist (dt/dd),
                    # never book markup.
                    if not in_dl:
                        parts.append("<dl>")
                        in_dl = True
                    kind = block.kind
                    parts.append(
                        f"<{kind}{_dir_attr(block)}{_stated_lang_attr(block)}"
                        f"{_align_attr(block)}>"
                        f"{inner}</{kind}>")
                else:
                    # A row the state["budget"] cuts mid-way reads as
                    # its escaped plain text, never as half a
                    # table row.
                    if in_table:
                        parts.append("</table></div>")
                        in_table = False
                    parts.append(_block_html(block, inner))
                if len(block) > state["budget"]:
                    state["truncated"] = True
                    state["cut"] = True
                    state["budget"] = 0
                    break
                state["budget"] -= len(block)
            else:
                image = block
                img = (
                    f'<img src="/image/{quote(work_id)}/'
                    f'{image.index}" alt="{_esc(image.alt)}" '
                    f'loading="lazy"{_image_style(image)}>')
                if in_figure:
                    # The book's own caption stands beside
                    # it; the alternative text is not shown
                    # again as an invented caption.
                    parts.append(img)
                else:
                    caption = (
                        f"<figcaption>{_esc(image.alt)}"
                        "</figcaption>" if image.alt else ""
                    )
                    parts.append(
                        f"<figure>{img}{caption}</figure>")

        if in_list:
            parts.append(f"</{in_list}>")
        if in_table:
            parts.append("</table></div>")
        if in_dl:
            parts.append("</dl>")
        if in_columns:
            parts.append("</div>")
        return "".join(parts)


    def _epub_body(self, data: bytes, work_id: str) -> str:
        """Chapters as escaped plain text, with the images
        each chapter embeds shown where the chapter places them in
        reading order, collapsible sections rebuilt as bare
        ``<details>``/``<summary>`` the browser folds without
        script, captioned figures rebuilt as bare
        ``<figure>``/``<figcaption>`` with the book's own
        caption attached, a contents list, and the book's
        internal
        links (footnotes, cross-references) jumping between
        chapters. The book's markup was parsed only to recover its
        words, image references, and link targets (``epub_text``);
        script, style, and layout never reach this page, a
        link pointing outside the book is plain text here, and an
        image is addressed by its index in the book, never by a
        path the book or the requester chooses."""
        try:
            book = extract_epub_text(data)
        except EpubTextError as error:
            return (
                "<p>" + self._tf(
                    "This work is catalogued as an EPUB, but its "
                    "bytes could not be opened as one here ({0}). "
                    "Download the verified copy to open it in a "
                    "local reader app.", _esc(error)) + "</p>")
        parts = [self._t(
            "<p class=\"meta\">Read here as plain text extracted "
            "from the EPUB: chapters in reading order, with the "
            "images each chapter embeds shown where the chapter "
            "places them. Links inside the book jump between "
            "chapters; links pointing outside it are shown as "
            "text only. Download the verified copy for the full "
            "book.</p>")]
        if len(book.chapters) > 1:
            items = "".join(
                f'<li><a href="#chapter-{position}">'
                f"{_esc(chapter.title)}</a></li>"
                for position, chapter in enumerate(book.chapters)
            )
            parts.append(
                f"<h2>{self._t('Contents')}</h2><ol>{items}</ol>")
        state = {"budget": MAX_READ_CHARS,
                 "truncated": book.truncated, "cut": False}
        for position, chapter in enumerate(book.chapters):
            if state["budget"] <= 0:
                state["truncated"] = True
                break
            parts.append(
                f'<h2 id="chapter-{position}">'
                f"{_esc(chapter.title)}</h2>")
            if chapter.note:
                parts.append(f"<p class=\"meta\">{_esc(self._note_text(chapter.note))}</p>")
            # The flow in order: figures where the chapter places
            # them. The display budget cuts the flow the same way
            # the extraction cap does — text past the budget and
            # everything placed after it stays out.
            parts.append(self._epub_blocks_html(
                chapter.blocks, work_id, state))
            if state["cut"]:
                break

        if state["truncated"]:
            parts.append(
                self._t("<p class=\"meta\">Shown in part; "
                        "download for the full verified book.</p>")
            )
        return "".join(parts)

    def _pdf_body(self, data: bytes, work_id: str) -> str:
        """Pages as escaped plain text with the raster images each
        page paints shown where the page paints them, in
        content-stream order, a contents list from the document
        outline, and each page's internal links listed by target
        page. Only the strings and pictures the pages show, the
        outline titles, and vetted in-book jump targets were
        recovered (``pdf_text``): layout and actions never reach
        this page, an anchor is built from the vetted page number
        alone (a link pointing outside the book was dropped with
        its target, so there is nothing here to render clickable),
        outline titles are escaped like catalog metadata, and an
        image is addressed by its index in the book. A scanned PDF
        has no shown text but reads as its page images; one with
        neither text, images, outline, nor internal links says so
        instead of pretending."""
        try:
            book = extract_pdf_text(data)
        except PdfTextError as error:
            return (
                "<p>" + self._tf(
                    "This work is catalogued as a PDF, but its "
                    "bytes could not be opened as one here ({0}). "
                    "Download the verified copy to open it in a "
                    "local reader app.", _esc(error)) + "</p>")
        if not book.has_text and not book.images and not book.outline \
                and not any(page.links for page in book.pages):
            return self._t(
                "<p>No text or page images could be extracted "
                "from this PDF here — its pages may be scanned in "
                "an image codec, or use fonts, this reader cannot "
                "decode. Download the verified copy to open it in "
                "a local reader app.</p>")
        if book.has_text:
            intro = self._t(
                "Read here as plain text extracted from the PDF: "
                "pages in reading order, with the raster images each "
                "page paints shown where the page paints them, "
                "without layout."
            )
        elif book.images:
            intro = self._t(
                "No text could be extracted from this PDF — it reads "
                "here as the page images it paints, without layout."
            )
        else:
            intro = self._t(
                "No text or page images could be extracted from "
                "this PDF — only its outline and internal links "
                "could be read here."
            )
        intro += self._t(
            " The book's outline and the links that jump inside "
            "the book lead to the target page; a link annotation "
            "carries no text, so a page's links are listed by "
            "target page rather than shown where the book places "
            "them, and links pointing outside the book are never "
            "clickable here.")
        parts = [
            f"<p class=\"meta\">{intro} "
            + self._t("Download the verified copy for the full "
                      "book.</p>")]
        if book.outline:
            items = "".join(
                f'<li style="margin-left:{entry.depth * 1.5:g}em">'
                f'<a href="#page-{entry.page}">'
                f"{_esc(entry.title)}</a></li>"
                for entry in book.outline
            )
            parts.append(f"<h2>{self._t('Contents')}</h2><ol>{items}</ol>")
        budget = MAX_READ_CHARS
        shown_truncated = book.truncated
        for page in book.pages:
            if budget <= 0:
                shown_truncated = True
                break
            parts.append(
                f'<h2 id="page-{page.number}">'
                f"{self._tf('Page {0}', page.number)}</h2>")
            if page.note:
                parts.append(f"<p class=\"meta\">{_esc(self._note_text(page.note))}</p>")
            # The flow in order: figures where the page paints
            # them. The display budget cuts the flow the same way
            # the EPUB reader's does — text past the budget and
            # everything painted after it stays out.
            cut = False
            for block in page.blocks:
                if isinstance(block, str):
                    if budget <= 0:
                        shown_truncated = True
                        cut = True
                        break
                    parts.append(f"<p>{_esc(block[:budget])}</p>")
                    if len(block) > budget:
                        shown_truncated = True
                        cut = True
                        budget = 0
                        break
                    budget -= len(block)
                else:
                    image = block
                    alt = self._tf(
                        "Image on page {0} ({1}×{2})",
                        page.number, image.width, image.height)
                    parts.append(
                        f'<figure><img src="/image/{quote(work_id)}/'
                        f'{image.index}" alt="{_esc(alt)}" '
                        'loading="lazy" style="max-width:100%">'
                        "</figure>"
                    )
            if page.links:
                targets = ", ".join(
                    f'<a href="#page-{link.target_page}">'
                    f"{self._tf('page {0}', link.target_page)}</a>"
                    for link in page.links
                )
                parts.append(
                    f"<p class=\"meta\">{self._t('Links on this page:')} "
                    f"{targets}.</p>")
            if cut:
                break
        if shown_truncated:
            parts.append(
                self._t("<p class=\"meta\">Shown in part; "
                        "download for the full verified book.</p>")
            )
        return "".join(parts)

    def download(self, work_id: str) -> tuple[bytes, str, str] | None:
        """(verified bytes, content type, filename) or None. The
        filename and type come from a whitelist, never raw metadata:
        a hostile title must not become a path or a header."""
        records = self.node.records_for(work_id)
        try:
            data = self.node.get_work(work_id)
        except (KeyError, IntegrityError):
            return None
        fmt = next((r.format for r in records if r.format in _CONTENT_TYPES), "")
        title = records[0].title if records else "work"
        return data, _CONTENT_TYPES.get(fmt, "application/octet-stream"), \
            f"{_slug(title)}.{fmt or 'bin'}"

    def epub_image(
        self, work_id: str, index: int
    ) -> tuple[bytes, str] | None:
        """One embedded image of a held EPUB work, verified
        like the work itself (``get_work`` re-checks the chunks) and
        vetted in ``extract_epub_image`` (magic bytes for raster
        types, sanitized rebuild for SVG). None
        when the work is not held, not catalogued as EPUB, or the
        index names no vetted image."""
        records = self.node.records_for(work_id)
        if not any(r.format == "epub" for r in records):
            return None
        try:
            data = self.node.get_work(work_id)
        except (KeyError, IntegrityError):
            return None
        return extract_epub_image(data, index)

    def pdf_image(
        self, work_id: str, index: int
    ) -> tuple[bytes, str] | None:
        """One painted raster image of a held PDF work, verified
        like the work itself and decoded under dimension/pixel/
        size caps in ``extract_pdf_image``. None when the work is
        not held, not catalogued as PDF, or the index names no
        listed image."""
        records = self.node.records_for(work_id)
        if not any(r.format == "pdf" for r in records):
            return None
        try:
            data = self.node.get_work(work_id)
        except (KeyError, IntegrityError):
            return None
        return extract_pdf_image(data, index)

    def collections_page(self, page: int = 1,
                         error: str = "") -> bytes:
        if error:
            body = (self._t("<h1>Collections</h1>")
                    + "<p>" + self._tf(
                        "That page number does not work: {0}. "
                        "Nothing was listed; ", _esc(error))
                    + "<a href=\"/collections\">"
                    + self._t("go to the first page of collections")
                    + "</a>.</p>")
            return self._render(self._t("Collections"), body)
        # Current version of each series only: older versions are
        # history on the collection's own page, not rival lists.
        # IDs come from the node's dict keys, never re-hashed from
        # each shown collection's whole work list (see Node).
        # Pages are consecutive MAX_RESULTS slices of the same
        # name order, like the home catalog; a page past the end
        # clamps to the last page, whose note says which it is.
        current = sorted(
            self.node.current_collection_items(),
            key=lambda item: item[1].name.lower())
        last_page = max(1, -(-len(current) // MAX_RESULTS))
        page = min(max(page, 1), last_page)
        start = (page - 1) * MAX_RESULTS
        collections = current[start:start + MAX_RESULTS]
        items = ""
        pager = ""
        if last_page > 1:
            items = (
                "<p class=\"meta\">"
                + self._tf(
                    "Showing {0}–{1} of {2} collections by name "
                    "(page {3} of {4}).",
                    self._num(start + 1),
                    self._num(start + len(collections)),
                    self._num(len(current)), page, last_page)
                + "</p>")
            links = []
            if page > 1:
                links.append(
                    f"<a href=\"/collections?page={page - 1}\">"
                    "" + self._t("Previous page") + "</a>")
            if page < last_page:
                links.append(
                    f"<a href=\"/collections?page={page + 1}\">"
                    "" + self._t("Next page") + "</a>")
            pager = ("<p class=\"meta\">" + " · ".join(links)
                     + "</p>")
        items += "".join(
            "<div class=\"work\">"
            f"<a href=\"/collection/{quote(cid)}\">{_esc(c.name)}</a>"
            f" <span class=\"meta\">"
            + self._tf("{0} work(s)", self._num(len(c.work_ids)))
            + (self._tf(", version {0}", c.version)
               if c.series else "")
            + ", " + self._t("by") + " "
            f"<a href=\"/curator/{quote(c.curator)}\">{_esc(c.curator_pseudonym)}</a></span>"
            f"{'<div>' + _esc(c.description) + '</div>' if c.description else ''}</div>"
            for cid, c in collections
        )
        # Forked series are capped like every other listing: a
        # hostile curator can fork thousands of series (and sign
        # thousands of leaders at one version), and rendering
        # them all made this page megabytes on every reload.
        # Forked series are not part of the paged current list;
        # they stay on the first page so paging the current
        # collections never repeats them, and later pages say
        # where they are instead of hiding them silently.
        forks = self.node.collection_fork_items()
        for leaders in (forks[:MAX_RESULTS] if page == 1 else []):
            links = ", ".join(
                f"<a href=\"/collection/{quote(cid)}\">"
                f"v{c.version} ("
                + self._tf("{0} work(s)",
                           self._num(len(c.work_ids)))
                + ")</a>"
                for cid, c in leaders[:MAX_RESULTS]
            )
            if len(leaders) > MAX_RESULTS:
                links += self._tf(
                    ", and {0} more signed at this version",
                    self._num(len(leaders) - MAX_RESULTS))
            items += (
                "<div class=\"work\">"
                f"{_esc(leaders[0][1].name)} "
                + self._t("<span class=\"badge\">forked</span>")
                + self._t(
                    "<div class=\"meta\">Two different signed "
                    "versions claim to be the newest; neither is "
                    "shown as current. ")
                + f"{links}</div></div>"
            )
        if page == 1 and len(forks) > MAX_RESULTS:
            items += (
                "<p class=\"meta\">"
                + self._tf(
                    "Showing the first {0} of {1} forked series.",
                    self._num(MAX_RESULTS),
                    self._num(len(forks)))
                + "</p>")
        if page > 1 and forks:
            items += (
                "<p class=\"meta\">"
                + self._tf("{0} forked series are listed on the ",
                           self._num(len(forks)))
                + "<a href=\"/collections\">"
                + self._t("first page") + "</a>.</p>")
        items += pager
        return self._render(self._t("Collections"),
                     self._t("<h1>Collections</h1><p class=\"meta\">Signed reading lists. "
                     "Following one is your choice; none is canonical.</p>")
                     + (items or self._t("<p>No collections on this shelf yet. Collections arrive "
                     "with the works — see <a href=\"/help\">help</a> for "
                     "the ways works get here.</p>")))

    def collection_page(self, collection_id: str, page: int = 1,
                        error: str = "") -> bytes | None:
        collection: Collection | None = self.node.collections.get(collection_id)
        if collection is None:
            return None
        parts = [f"<h1>{_esc(collection.name)}</h1>"]
        if collection.description:
            parts.append(f"<p>{_esc(collection.description)}</p>")
        version = (
            self._tf(" · version {0}", collection.version)
            if collection.series
            else self._t(" · unversioned (signed before collection updates)")
        )
        parts.append(
            f"<p class=\"meta\">{self._t('by')} "
            f"<a href=\"/curator/{quote(collection.curator)}\">"
            f"{_esc(collection.curator_pseudonym)}</a> · "
            + self._tf("{0} work(s)",
                       self._num(len(collection.work_ids)))
            + f"{version}</p>"
        )
        if collection.series:
            history = self.node.collection_history_items(
                collection.curator, collection.series)
            leaders = [
                item for item in history
                if item[1].version == history[-1][1].version
            ]
            current = leaders[0] if len(leaders) == 1 else None
            if current is None:
                parts.append(
                    self._t("<p class=\"meta\">This list is <strong>forked</strong>: "
                    "another signed version claims the same newest "
                    "version, so neither counts as current.</p>"))
            elif current[0] != collection_id:
                parts.append(
                    self._t("<p class=\"meta\">This is an older "
                            "version. ")
                    + f"<a href=\"/collection/{quote(current[0])}\">"
                    + self._tf("Version {0}", current[1].version)
                    + "</a> " + self._t("is current.") + "</p>")
            if len(history) > 1:
                # Latest versions only past the cap: a series can
                # accumulate unbounded signed versions, and linking
                # every one made this page grow without bound.
                shown = history[-MAX_RESULTS:]
                links = ", ".join(
                    f"<a href=\"/collection/{quote(cid)}\">"
                    f"v{c.version}</a>"
                    for cid, c in shown
                )
                label = (
                    self._tf(
                        "History (latest {0} of {1} versions)",
                        self._num(len(shown)),
                        self._num(len(history)))
                    if len(history) > MAX_RESULTS
                    else self._t("History"))
                parts.append(
                    f"<p class=\"meta\">{label}: {links}. "
                    f"{self._t('Series:')} "
                    f"<code>{_esc(collection.series)}</code></p>")
        if error:
            parts.append(
                "<p>" + self._tf(
                    "That page number does not work: {0}. "
                    "Nothing was listed; ", _esc(error))
                + f"<a href=\"/collection/{quote(collection_id)}\">"
                + self._t("go to the first page of this collection")
                + "</a>.</p>")
            return self._render(collection.name, "".join(parts))
        # Pages are consecutive MAX_RESULTS slices of the order
        # the curator listed the works in, like the home catalog
        # and the collections list; a page past the end clamps to
        # the last page, whose note says which it is. The total
        # counts every listed entry, works with no local catalog
        # record included: they are listed too, as not in the
        # local catalog, so the denominator is what is listed.
        last_page = max(
            1, -(-len(collection.work_ids) // MAX_RESULTS))
        page = min(max(page, 1), last_page)
        start = (page - 1) * MAX_RESULTS
        work_ids = collection.work_ids[start:start + MAX_RESULTS]
        pager = ""
        if last_page > 1:
            parts.append(
                "<p class=\"meta\">"
                + self._tf(
                    "Showing {0}–{1} of {2} works in this "
                    "collection, in the order the curator listed "
                    "them (page {3} of {4}).",
                    self._num(start + 1),
                    self._num(start + len(work_ids)),
                    self._num(len(collection.work_ids)), page,
                    last_page)
                + "</p>")
            links = []
            if page > 1:
                links.append(
                    f"<a href=\"/collection/{quote(collection_id)}"
                    f"?page={page - 1}\">"
                    "" + self._t("Previous page") + "</a>")
            if page < last_page:
                links.append(
                    f"<a href=\"/collection/{quote(collection_id)}"
                    f"?page={page + 1}\">"
                    "" + self._t("Next page") + "</a>")
            pager = ("<p class=\"meta\">" + " · ".join(links)
                     + "</p>")
        for work_id in work_ids:
            records = self.node.records_for(work_id)
            if records:
                parts.append(_record_line(self.node, records[0], self.lang,
                                       available_on_network=self.network.running))
            else:
                parts.append(
                    f"<div class=\"work\"><code>{_esc(work_id)}</code> "
                    + self._t("<span class=\"badge\">not in local "
                            "catalog</span></div>")
                )
        if pager:
            parts.append(pager)
        return self._render(collection.name, "".join(parts))

    def _curator_collections(
            self, curator: str, collections: list,
            collections_page: int = 1, works_page: int = 1,
            error: str = "") -> tuple[str, int]:
        """The curator page's "Collections" section and its
        clamped page.

        Pages are consecutive MAX_RESULTS slices of the same
        name order the capped listing always showed, so no
        collection is skipped or repeated between pages, and
        the note counts every collection this curator has
        current here. A page past the end clamps to the last
        page, whose note says which it is. Pager links carry
        the works listing's page when it is not the first, so
        paging the collections never resets the works below
        them (and the works links do the same in return); with
        no works paging in play the hrefs carry only
        ``collections_page``. A malformed ``collections_page``
        is reported in this section only -- the header, key
        statement, and works were asked for correctly and
        still list -- mirroring "Continue reading" on the home
        page. ``works_page`` is the works listing's clamped
        page, or 1 when its own parameter was malformed, so a
        bad works page is never carried into these links.
        """
        if error:
            href = f"/curator/{quote(curator)}"
            if works_page > 1:
                href += f"?page={works_page}"
            return (
                self._t("<h2>Collections</h2>")
                + "<p>" + self._tf(
                    "That page number does not work: {0}. "
                    "Nothing was listed here; ", _esc(error))
                + f"<a href=\"{href}\">"
                + self._t("go to the first page of this curator's "
                          "collections")
                + "</a>.</p>"), 1
        if not collections:
            return "", 1
        ordered = sorted(
            collections, key=lambda item: item[1].name.lower())
        last_page = max(1, -(-len(ordered) // MAX_RESULTS))
        collections_page = min(
            max(collections_page, 1), last_page)
        start = (collections_page - 1) * MAX_RESULTS
        shown = ordered[start:start + MAX_RESULTS]
        note = ""
        pager = ""
        if last_page > 1:
            note = (
                "<p class=\"meta\">"
                + self._tf(
                    "Showing {0}–{1} of {2} collections by name "
                    "(page {3} of {4}).",
                    self._num(start + 1),
                    self._num(start + len(shown)),
                    self._num(len(ordered)), collections_page,
                    last_page)
                + "</p>")
            links = []
            for target, label in (
                    (collections_page - 1, "Previous page"),
                    (collections_page + 1, "Next page")):
                if not 1 <= target <= last_page:
                    continue
                href = (f"/curator/{quote(curator)}"
                        f"?collections_page={target}")
                if works_page > 1:
                    href = (f"/curator/{quote(curator)}"
                            f"?page={works_page}"
                            f"&amp;collections_page={target}")
                links.append(f"<a href=\"{href}\">{self._t(label)}</a>")
            pager = ("<p class=\"meta\">" + " · ".join(links)
                     + "</p>")
        return (self._t("<h2>Collections</h2>") + note + "".join(
            f"<div class=\"work\"><a href=\"/collection/{quote(cid)}\">"
            f"{_esc(c.name)}</a></div>" for cid, c in shown
        ) + pager), collections_page

    def curator_page(self, curator: str, page: int = 1,
                     error: str = "", collections_page: int = 1,
                     collections_error: str = "") -> bytes | None:
        records = self.node.records_for_curator(curator)
        # From the curator index, not a whole-shelf scan deriving
        # every fork to find this curator's lists (see Node).
        collections = self.node.current_collection_items_for_curator(
            curator)
        if not collections:
            # A curator whose only list is forked still has a page.
            collections = self.node.collection_items_for_curator(
                curator)[:1]
        statement = self.node.key_statement_for(curator)
        own_notes = [n for n in self.node.notes.values()
                     if n.curator.lower() == curator.lower()
                     and not self.node.trust_list.is_blocked(
                         n.curator)]
        if not records and not collections and statement is None \
                and not own_notes:
            return None
        pseudonym = (
            records[0].curator_pseudonym if records
            else collections[0][1].curator_pseudonym if collections
            else own_notes[0].curator_pseudonym if own_notes
            else statement.curator_pseudonym
        )
        parts = [
            f"<h1>{_esc(pseudonym)}</h1>",
            self._t("<p class=\"meta\">A pseudonymous curator key. Following a curator "
            "means trusting their judgement, not an account or a name.</p>"),
            f"<p class=\"meta\">{self._t('Curator key:')} "
            f"<code>{_esc(curator)}</code></p>",
            self._t("<p class=\"meta\">Following is local to this shelf "
            "and never published.")
            + self._follow_form(curator, f"/curator/{curator}")
            + "</p>",
        ]
        if statement is not None:
            # The reason is signer-asserted text: escaped like every
            # other catalog field, never rendered as markup.
            if statement.kind == "revoke":
                banner = (
                    self._t("This curator key has been <strong>revoked</strong> "
                    "by a statement signed with the key itself. This "
                    "shelf refuses and no longer shows anything it "
                    "signed; treat new material under this key as "
                    "untrusted.")
                )
            else:
                banner = (
                    self._t("This curator key has <strong>rotated</strong> to a "
                    "successor. Material it signed before the rotation "
                    "is shown below; anything dated later is refused "
                    "by this shelf.")
                )
            if statement.successor:
                banner += (
                    " " + self._t("Follow instead:")
                    + f" <a href=\"/curator/{quote(statement.successor)}\">"
                    f"{_esc(statement.successor_pseudonym)}</a>.")
            if statement.reason:
                banner += (f" {self._t('Reason given:')} "
                           f"{_esc(statement.reason)}")
            parts.append(f"<p class=\"meta\">{banner}</p>")
        # The works listing's clamped page is settled before
        # either section renders: the collections page
        # independently above the works (collections_page
        # beside page), and each section's pager carries the
        # other's clamped page when it is not the first, so
        # paging one never resets the other. A malformed works
        # page carries nothing into the collections links (page
        # 1 here), and the collections still list -- paged, if
        # their own parameter was good -- above its error; a
        # malformed collections_page likewise leaves the works
        # listing, and both malformed report both errors, each
        # in its own section, under the header.
        works = _dedupe_by_work(
            sorted(records, key=lambda r: r.title.lower()))
        works_last_page = max(1, -(-len(works) // MAX_RESULTS))
        page = 1 if error else min(
            max(page, 1), works_last_page)
        collections_html, collections_page = \
            self._curator_collections(
                curator, collections, collections_page,
                works_page=page, error=collections_error)
        parts.append(collections_html)
        if error:
            href = f"/curator/{quote(curator)}"
            if collections_page > 1:
                href += f"?collections_page={collections_page}"
            parts.append(
                "<p>" + self._tf(
                    "That page number does not work: {0}. "
                    "Nothing was listed here; ", _esc(error))
                + f"<a href=\"{href}\">"
                + self._t("go to the first page of this curator")
                + "</a>.</p>")
            return self._render(pseudonym, "".join(parts))
        if records:
            # One line per distinct work, paged like a
            # collection's works; the note counts distinct works,
            # not this curator's records, and deduplication
            # happens before slicing so a work catalogued twice
            # never eats two slots. Pages are consecutive
            # MAX_RESULTS slices of the same title order; a page
            # past the end clamps to the last page, whose note
            # says which it is (the clamp happened above, before
            # the collections rendered). Pager links carry the
            # collections page when it is not the first; with no
            # collections paging in play the hrefs are exactly
            # what they always were.
            last_page = works_last_page
            start = (page - 1) * MAX_RESULTS
            shown = works[start:start + MAX_RESULTS]
            note = ""
            pager = ""
            if last_page > 1:
                note = (
                    "<p class=\"meta\">"
                    + self._tf(
                        "Showing {0}–{1} of {2} works catalogued "
                        "by this curator, by title (page {3} of "
                        "{4}).",
                        self._num(start + 1),
                        self._num(start + len(shown)),
                        self._num(len(works)), page, last_page)
                    + "</p>")
                suffix = (
                    f"&amp;collections_page={collections_page}"
                    if collections_page > 1 else "")
                links = []
                if page > 1:
                    links.append(
                        f"<a href=\"/curator/{quote(curator)}"
                        f"?page={page - 1}{suffix}\">"
                        + self._t("Previous page") + "</a>")
                if page < last_page:
                    links.append(
                        f"<a href=\"/curator/{quote(curator)}"
                        f"?page={page + 1}{suffix}\">"
                        + self._t("Next page") + "</a>")
                pager = ("<p class=\"meta\">" + " · ".join(links)
                         + "</p>")
            parts.append(self._t("<h2>Catalogued works</h2>") + note + "".join(
                _record_line(self.node, r, self.lang,
                             available_on_network=self.network.running) for r in shown
            ) + pager)
        return self._render(pseudonym, "".join(parts))


def _is_loopback_name(host: str) -> bool:
    """True only for a name/address that *is* loopback, judged whole.

    A prefix test is not enough: ``127.evil.example`` and
    ``127.0.0.1.evil.example`` are public DNS names an attacker can
    register and rebind to 127.0.0.1, yet both start with ``127.``.
    The whole host is judged instead — ``localhost`` (trailing dot
    included, and its special-use subdomains, which no one can
    register) or a literal address, in every spelling the resolver
    accepts (``127.1``, ``2130706433``), that lies in loopback space.
    """
    name = host.strip().lower().rstrip(".")
    if name == "localhost" or name.endswith(".localhost"):
        return True
    ip = literal_ip_for_host(name)
    return ip is not None and ip.is_loopback


def _is_loopback_bind(host: str) -> bool:
    return _is_loopback_name(host)


def _host_header_is_loopback(header: str | None) -> bool:
    if not header:
        return False
    host = header.strip().lower()
    if host.startswith("["):  # [::1]:8789 — nothing may follow the ]
        closing = host.find("]")
        if closing < 0:
            return False
        rest = host[closing + 1:]
        if rest and not (rest.startswith(":") and rest[1:].isdigit()):
            return False
        return _is_loopback_name(host[1:closing])
    if host.count(":") > 1:  # bare IPv6 without brackets is not a Host
        return False
    name, colon, port = host.partition(":")
    if colon and not port.isdigit():
        return False
    return _is_loopback_name(name)


# Simultaneous reader connections, partial requests included (see
# httpserver.py).  The reader is normally one person on loopback;
# the cap is what keeps a hostile page or a beyond-loopback bind
# from pinning unbounded threads with half-sent requests.
MAX_CONCURRENT_REQUESTS = 32


def make_reader_server(
    node: Node, host: str = "127.0.0.1", port: int = 0,
    max_concurrent_requests: int = MAX_CONCURRENT_REQUESTS,
    data_dir: str | None = None,
) -> ThreadingHTTPServer:
    if isinstance(max_concurrent_requests, bool) \
            or not isinstance(max_concurrent_requests, int) \
            or max_concurrent_requests < 1:
        raise ValueError("max_concurrent_requests must be at least 1")
    reader = Reader(node, data_dir=data_dir)
    loopback_only = _is_loopback_bind(host)

    class Handler(BaseHTTPRequestHandler):
        timeout = HANDLER_TIMEOUT_SECONDS

        def log_message(self, *args):  # keep output clean
            pass

        def _send(self, body: bytes, content_type: str, status: int = 200,
                  extra: dict | None = None):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Cache-Control", "no-store")
            for key, value in (extra or {}).items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body)

        def _html(self, body: bytes | None, status: int = 200):
            if body is None:
                body = _page(
                    reader._t("Not found"),
                    reader._t("<h1>Not found</h1>"
                              "<p>That is not on this shelf.</p>"),
                    reader.display.body_class(), reader.lang)
                self._send(body, "text/html; charset=utf-8", status=404,
                           extra={"Content-Security-Policy": _PAGE_CSP})
            else:
                self._send(body, "text/html; charset=utf-8",
                           status=status,
                           extra={"Content-Security-Policy": _PAGE_CSP})

        def _host_ok(self) -> bool:
            if loopback_only and not _host_header_is_loopback(self.headers.get("Host")):
                # DNS-rebinding guard: a public hostname resolving to
                # loopback must not read the shelf through the browser.
                self._send(reader._t("forbidden host").encode("utf-8"), "text/plain; charset=utf-8", status=403)
                return False
            return True

        def do_POST(self):
            if not self._host_ok():
                return
            path = urlparse(self.path).path
            if path == "/add":
                # Adding a book changes the shelf, so it carries the
                # same per-process form token as progress/display:
                # another website can post a form at 127.0.0.1 but
                # cannot read the token off our pages, so it cannot
                # stock someone else's shelf.
                try:
                    length = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    length = -1
                if length < 0 or length > MAX_UPLOAD_FORM_BYTES:
                    self._html(reader.add_page(error=reader._tf(
                        "that file is too large for this form "
                        "(over {0} MiB); add it with the command "
                        "line on this machine instead",
                        MAX_UPLOAD_BYTES // (1024 * 1024))),
                        status=413)
                    return
                body = self.rfile.read(length)
                try:
                    fields, filename, data = _parse_multipart(
                        self.headers.get("Content-Type", ""), body)
                except ValueError as error:
                    self._html(reader.add_page(
                        error=reader._friendly(error)), status=400)
                    return
                if not secrets.compare_digest(
                        fields.get("token", ""), reader.form_token):
                    self._send(reader._t("bad form token").encode("utf-8"),
                               "text/plain; charset=utf-8", status=403)
                    return
                try:
                    work_id, already = reader.add_upload(
                        fields, filename, data)
                except ValueError as error:
                    self._html(reader.add_page(
                        error=str(error), values=fields), status=400)
                    return
                flag = "already=1" if already else "added=1"
                self._send(b"", "text/plain; charset=utf-8", status=303,
                           extra={"Location":
                                  f"/work/{quote(work_id)}?{flag}"})
                return
            if path.startswith("/network/"):
                # Every network action changes this shelf's
                # exposure or state, so it carries the same
                # per-process form token as add/write: another
                # website can post a form at 127.0.0.1 but cannot
                # read the token off our pages, so it cannot switch
                # someone's shelf onto the network.
                action = path.removeprefix("/network/")
                try:
                    length = int(
                        self.headers.get("Content-Length") or 0)
                except ValueError:
                    length = -1
                if length < 0 or length > MAX_UPLOAD_FORM_BYTES:
                    self._send(reader._t("form too large").encode("utf-8"),
                               "text/plain; charset=utf-8",
                               status=413)
                    return
                body = self.rfile.read(length)
                file_data = None
                if action == "import":
                    try:
                        fields, _filename, file_data = \
                            _parse_multipart(
                                self.headers.get("Content-Type", ""),
                                body)
                    except ValueError as error:
                        self._html(reader.network_page(
                            error=reader._friendly(error)),
                            status=400)
                        return
                else:
                    fields = {
                        key: values[0] for key, values in parse_qs(
                            body.decode("utf-8", "replace"),
                            keep_blank_values=True,
                            max_num_fields=32).items()
                    }
                if not secrets.compare_digest(
                        fields.get("token", ""), reader.form_token):
                    self._send(reader._t("bad form token").encode("utf-8"),
                               "text/plain; charset=utf-8",
                               status=403)
                    return
                if action.startswith("fetch/"):
                    work_id = action.removeprefix("fetch/")
                    if not is_valid_work_id(work_id):
                        self._html(None)
                        return
                    try:
                        reader.network.fetch_work(work_id)
                    except (NetworkError, ValueError) as error:
                        self._html(reader.work_page(
                            work_id,
                            network_error=str(error)), status=400)
                        return
                    self._send(b"", "text/plain; charset=utf-8",
                               status=303,
                               extra={"Location":
                                      f"/work/{quote(work_id)}"
                                      "?fetched=1"})
                    return
                try:
                    notice = reader.network_action(
                        action, fields, file_data)
                except (NetworkError, ValueError) as error:
                    self._html(reader.network_page(
                        error=str(error)), status=400)
                    return
                self._html(reader.network_page(notice=notice))
                return
            if path == "/starter-works":
                # Stocking the shelf signs with the curator key, so
                # it carries the same per-process form token as
                # add/write: another website can post a form at
                # 127.0.0.1 but cannot read the token off our
                # pages, so it cannot stock someone else's shelf.
                try:
                    length = int(
                        self.headers.get("Content-Length") or 0)
                except ValueError:
                    length = -1
                if length < 0 or length > MAX_FORM_BYTES:
                    self._send(reader._t("form too large").encode("utf-8"),
                               "text/plain; charset=utf-8",
                               status=413)
                    return
                fields = {
                    key: values[0] for key, values in parse_qs(
                        self.rfile.read(length).decode(
                            "utf-8", "replace")).items()
                }
                if not secrets.compare_digest(
                        fields.get("token", ""), reader.form_token):
                    self._send(reader._t("bad form token").encode("utf-8"),
                               "text/plain; charset=utf-8",
                               status=403)
                    return
                try:
                    reader.seed_starter_works()
                except ValueError as error:
                    self._html(reader.home(
                        starter_error=reader._friendly(error)),
                        status=400)
                    return
                self._send(b"", "text/plain; charset=utf-8",
                           status=303,
                           extra={"Location": "/?starter=1"})
                return
            if path == "/write":
                # Publishing signs a work onto this shelf, so it
                # carries the same per-process form token as
                # add/note/progress/display.
                try:
                    length = int(
                        self.headers.get("Content-Length") or 0)
                except ValueError:
                    length = -1
                if length < 0 or length > MAX_WRITE_FORM_BYTES:
                    self._html(reader.write_page(error=reader._tf(
                        "that text is too large for this form "
                        "(over {0} characters); publish it as a "
                        "file through Add a book instead",
                        reader._num(MAX_WRITE_TEXT_CHARS))),
                        status=413)
                    return
                try:
                    fields = {
                        key: values[0] for key, values in parse_qs(
                            self.rfile.read(length).decode(
                                "utf-8", "replace"),
                            keep_blank_values=True,
                            max_num_fields=32).items()
                    }
                except ValueError:
                    self._send(reader._t("form too large").encode("utf-8"),
                               "text/plain; charset=utf-8",
                               status=413)
                    return
                if not secrets.compare_digest(
                        fields.get("token", ""), reader.form_token):
                    self._send(reader._t("bad form token").encode("utf-8"),
                               "text/plain; charset=utf-8",
                               status=403)
                    return
                try:
                    work_id, already = reader.publish_text(fields)
                except ValueError as error:
                    # The draft comes back with the refusal: the
                    # reader never eats someone's writing.
                    self._html(reader.write_page(
                        error=str(error), values=fields), status=400)
                    return
                flag = "already=1" if already else "published=1"
                self._send(b"", "text/plain; charset=utf-8", status=303,
                           extra={"Location":
                                  f"/work/{quote(work_id)}?{flag}"})
                return
            if path.startswith("/follow/"):
                # Following changes local reader state, so it
                # carries the same per-process form token.
                curator = path.removeprefix("/follow/")
                if not is_hex(curator, 64):
                    self._html(None)
                    return
                try:
                    length = int(
                        self.headers.get("Content-Length") or 0)
                except ValueError:
                    length = -1
                if length < 0 or length > MAX_FORM_BYTES:
                    self._send(reader._t("form too large").encode("utf-8"),
                               "text/plain; charset=utf-8",
                               status=413)
                    return
                fields = {
                    key: values[0] for key, values in parse_qs(
                        self.rfile.read(length).decode(
                            "utf-8", "replace")).items()
                }
                if not secrets.compare_digest(
                        fields.get("token", ""), reader.form_token):
                    self._send(reader._t("bad form token").encode("utf-8"),
                               "text/plain; charset=utf-8",
                               status=403)
                    return
                try:
                    if fields.get("action") == "follow":
                        reader.node.follow_curator(curator)
                    elif fields.get("action") == "unfollow":
                        reader.node.unfollow_curator(curator)
                    else:
                        raise ValueError(reader._t("unknown follow action"))
                except ValueError as error:
                    self._send(reader._friendly(error).encode("utf-8"),
                               "text/plain; charset=utf-8",
                               status=400)
                    return
                # Return target is allowlisted, never an open
                # redirect: only this shelf's own pages.
                target = fields.get("return_to", "")
                if target != "/following" and not (
                        target.startswith("/curator/")
                        and is_hex(
                            target.removeprefix("/curator/"), 64)
                        or target.startswith("/work/")
                        and is_valid_work_id(
                            target.removeprefix("/work/"))):
                    target = "/following"
                self._send(b"", "text/plain; charset=utf-8",
                           status=303,
                           extra={"Location": target})
                return
            if path.startswith("/note/"):
                # Signing a note changes what this shelf publishes,
                # so it carries the same per-process form token as
                # add/progress/display.
                work_id = path.removeprefix("/note/")
                if not is_valid_work_id(work_id) or (
                    not reader.node.records_for(work_id)
                    and work_id not in reader.node.manifests
                ):
                    self._html(None)
                    return
                try:
                    length = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    length = -1
                if length < 0 or length > MAX_NOTE_FORM_BYTES:
                    self._send(reader._t("note form too large").encode("utf-8"),
                               "text/plain; charset=utf-8", status=413)
                    return
                fields = {
                    key: values[0] for key, values in parse_qs(
                        self.rfile.read(length).decode(
                            "utf-8", "replace")).items()
                }
                if not secrets.compare_digest(
                        fields.get("token", ""), reader.form_token):
                    self._send(reader._t("bad form token").encode("utf-8"),
                               "text/plain; charset=utf-8", status=403)
                    return
                try:
                    reader.add_note(work_id, fields)
                except ValueError as error:
                    body = reader.work_page(
                        work_id,
                        note_error=reader._friendly(error),
                        note_values=fields)
                    self._html(body, status=400)
                    return
                self._send(b"", "text/plain; charset=utf-8", status=303,
                           extra={"Location":
                                  f"/work/{quote(work_id)}?noted=1#notes"})
                return
            if path != "/display" and not path.startswith("/progress/"):
                self._html(None)
                return
            work_id = path.removeprefix("/progress/")
            # Progress only for works this shelf knows; the form token
            # stops other websites posting here (they can reach
            # 127.0.0.1, but they cannot read the token off our pages).
            # The same token guards the display settings.
            if path != "/display" and (
                not is_valid_work_id(work_id) or (
                    not reader.node.records_for(work_id)
                    and work_id not in reader.node.manifests
                )
            ):
                self._html(None)
                return
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = -1
            if length < 0 or length > MAX_FORM_BYTES:
                self._send(reader._t("form too large").encode("utf-8"), "text/plain; charset=utf-8",
                           status=413)
                return
            fields = parse_qs(self.rfile.read(length).decode("utf-8", "replace"))
            token = fields.get("token", [""])[0]
            if not secrets.compare_digest(token, reader.form_token):
                self._send(reader._t("bad form token").encode("utf-8"), "text/plain; charset=utf-8",
                           status=403)
                return
            if path == "/display":
                # Reset rides the same route, so it gets the same
                # form-token guard and body cap as saving above;
                # the action field is the only thing that tells
                # the two apart, and any other action is refused
                # rather than guessed at.
                if fields.get("action") == ["reset"]:
                    try:
                        reader.display.reset()
                    except OSError:
                        self._send(reader._t("could not reset display settings").encode("utf-8"),
                                   "text/plain; charset=utf-8",
                                   status=500)
                        return
                    self._send(b"", "text/plain; charset=utf-8",
                               status=303,
                               extra={"Location": "/display"})
                    return
                if "action" in fields:
                    self._send(reader._t("invalid display settings").encode("utf-8"),
                               "text/plain; charset=utf-8", status=400)
                    return
                try:
                    reader.display.set(
                        fields.get("text_size", [""])[0],
                        fields.get("typeface", [""])[0],
                        fields.get("line_spacing", [""])[0],
                        fields.get("theme", [""])[0],
                        fields.get("width", [""])[0],
                        fields.get("alignment", [""])[0],
                        fields.get("paragraph_spacing", [""])[0],
                        language=fields.get(
                            "language", [reader.lang])[0],
                    )
                except ValueError:
                    self._send(reader._t("invalid display settings").encode("utf-8"),
                               "text/plain; charset=utf-8", status=400)
                    return
                except OSError:
                    self._send(reader._t("could not save display settings").encode("utf-8"),
                               "text/plain; charset=utf-8", status=500)
                    return
                self._send(b"", "text/plain; charset=utf-8", status=303,
                           extra={"Location": "/display"})
                return
            try:
                percent = int(fields.get("percent", ["0"])[0])
                reader.reading.set(
                    work_id,
                    fields.get("status", ["reading"])[0],
                    percent,
                    fields.get("note", [""])[0],
                )
            except ValueError:
                self._send(reader._t("invalid progress").encode("utf-8"), "text/plain; charset=utf-8",
                           status=400)
                return
            target = "read" if fields.get("return_to", [""])[0] == "read" else "work"
            self._send(b"", "text/plain; charset=utf-8", status=303,
                       extra={"Location": f"/{target}/{quote(work_id)}"})

        def do_GET(self):
            if not self._host_ok():
                return
            parsed = urlparse(self.path)
            path = parsed.path
            if path == "/":
                params = parse_qs(parsed.query)
                try:
                    page = _page_from_params(params, language=reader.lang)
                except ValueError as error:
                    self._html(reader.home(error=str(error)))
                else:
                    try:
                        reading_page = _page_from_params(
                            params, "reading_page", reader.lang)
                    except ValueError as error:
                        self._html(reader.home(
                            page, reading_error=str(error)))
                    else:
                        self._html(reader.home(
                            page, reading_page=reading_page,
                            starter_notice=params.get(
                                "starter", [""])[0] == "1"))
            elif path == "/favicon.svg":
                self._send(_FAVICON_SVG, "image/svg+xml")
            elif path == "/search":
                params = parse_qs(parsed.query)
                query = params.get("q", [""])[0]
                full = params.get("full", [""])[0] == "1"
                try:
                    page = _page_from_params(params, language=reader.lang)
                    filters = _filters_from_params(params, reader.lang)
                    if full and filters.active:
                        raise ValueError(reader._t(
                            "facet filters narrow the catalog "
                            "search; 'inside held works' does not "
                            "take them"))
                except ValueError as error:
                    self._html(reader.search(query, error=str(error)))
                else:
                    self._html(reader.search(
                        query, full_text=full, filters=filters,
                        page=page))
            elif path == "/add":
                self._html(reader.add_page())
            elif path == "/write":
                edition_of = parse_qs(parsed.query).get(
                    "edition_of", [""])[0]
                values = {}
                if edition_of and is_valid_work_id(edition_of):
                    records = reader.node.records_for(edition_of)
                    if records:
                        first = records[0]
                        values = {
                            "title": first.title,
                            "author": first.author,
                            "language": first.language,
                            "tags": ", ".join(first.tags),
                            "edition_of": edition_of,
                        }
                self._html(reader.write_page(values=values))
            elif path == "/network":
                self._html(reader.network_page())
            elif path == "/network/invite":
                try:
                    data = reader.network.invite_bytes()
                except (NetworkError, ValueError) as error:
                    self._html(reader.network_page(
                        error=str(error)), status=400)
                else:
                    self._send(
                        data, "application/json", extra={
                            "Content-Disposition":
                                'attachment; '
                                'filename="liv-invite.json"',
                            "Content-Security-Policy": "sandbox",
                        })
            elif path == "/help":
                self._html(reader.help_page())
            elif path == "/display":
                self._html(reader.display_page())
            elif path == "/following":
                self._html(reader.following_page())
            elif path == "/collections":
                try:
                    page = _page_from_params(parse_qs(parsed.query), language=reader.lang)
                except ValueError as error:
                    self._html(reader.collections_page(
                        error=str(error)))
                else:
                    self._html(reader.collections_page(page))
            elif path.startswith("/work/"):
                work_id = path.removeprefix("/work/")
                if not is_valid_work_id(work_id):
                    self._html(None)
                else:
                    # The two listings page independently, so
                    # their parameters are parsed independently
                    # and their errors reported separately,
                    # each in its own section; neither bad
                    # number suppresses the other listing.
                    params = parse_qs(parsed.query)
                    page, error = 1, ""
                    try:
                        page = _page_from_params(params, language=reader.lang)
                    except ValueError as exc:
                        error = str(exc)
                    editions_page, editions_error = 1, ""
                    try:
                        editions_page = _page_from_params(
                            params, "editions_page", reader.lang)
                    except ValueError as exc:
                        editions_error = str(exc)
                    notice = (
                        "Added to your shelf. It is stored by its "
                        "content hash, signed into the catalog, and "
                        "ready for other shelves to replicate."
                        if params.get("added") == ["1"] else
                        "That exact file is already on your shelf — "
                        "same content, same work, nothing duplicated."
                        if params.get("already") == ["1"] else
                        "Published on your shelf. Your text is now "
                        "a work like any book: stored by its content "
                        "hash, signed into the catalog, and ready "
                        "for other shelves to replicate."
                        if params.get("published") == ["1"] else
                        "Downloaded from the network and verified "
                        "against its fingerprint. It is on your "
                        "shelf now and reads offline."
                        if params.get("fetched") == ["1"] else
                        "Your note was signed with this shelf's "
                        "curator key and is ready to replicate to "
                        "other shelves."
                        if params.get("noted") == ["1"] else "")
                    self._html(reader.work_page(
                        work_id, page, error=error,
                        editions_page=editions_page,
                        editions_error=editions_error,
                        notice=notice))
            elif path.startswith("/read/"):
                work_id = path.removeprefix("/read/")
                self._html(reader.read_page(work_id)
                           if is_valid_work_id(work_id) else None)
            elif path.startswith("/download/"):
                work_id = path.removeprefix("/download/")
                result = reader.download(work_id) if is_valid_work_id(work_id) else None
                if result is None:
                    self._html(None)
                else:
                    data, content_type, filename = result
                    self._send(data, content_type, extra={
                        "Content-Disposition": f'attachment; filename="{filename}"',
                        # Even if a viewer ignores the attachment, the
                        # bytes get no origin privileges.
                        "Content-Security-Policy": "sandbox",
                    })
            elif path.startswith("/image/"):
                # /image/<work-id>/<index>: the index names an image
                # the book embeds or paints, vetted in epub_text /
                # pdf_text; no path or object number from the
                # request ever reaches the book.
                rest = path.removeprefix("/image/")
                work_id, _, index_text = rest.partition("/")
                result = None
                if is_valid_work_id(work_id) and index_text.isdigit():
                    result = reader.epub_image(work_id, int(index_text)) \
                        or reader.pdf_image(work_id, int(index_text))
                if result is None:
                    self._html(None)
                else:
                    data, content_type = result
                    self._send(data, content_type, extra={
                        "Content-Security-Policy": "sandbox",
                    })
            elif path.startswith("/collection/"):
                collection_id = path.removeprefix("/collection/")
                try:
                    page = _page_from_params(parse_qs(parsed.query), language=reader.lang)
                except ValueError as error:
                    self._html(reader.collection_page(
                        collection_id, error=str(error)))
                else:
                    self._html(reader.collection_page(
                        collection_id, page))
            elif path.startswith("/curator/"):
                curator = path.removeprefix("/curator/")
                if not is_hex(curator, 64):
                    self._html(None)
                else:
                    # The two listings page independently, so
                    # their parameters are parsed independently
                    # and their errors reported separately,
                    # each in its own section; neither bad
                    # number suppresses the other listing.
                    params = parse_qs(parsed.query)
                    page, error = 1, ""
                    try:
                        page = _page_from_params(params, language=reader.lang)
                    except ValueError as exc:
                        error = str(exc)
                    collections_page, collections_error = 1, ""
                    try:
                        collections_page = _page_from_params(
                            params, "collections_page", reader.lang)
                    except ValueError as exc:
                        collections_error = str(exc)
                    self._html(reader.curator_page(
                        curator, page, error=error,
                        collections_page=collections_page,
                        collections_error=collections_error))
            else:
                self._html(None)

    server = BoundedThreadingHTTPServer(
        (host, port), Handler,
        max_connections=max_concurrent_requests,
        busy_error=reader._t("reader busy"),
    )
    # The network connection lives and dies with the reader: it
    # starts here only when the reader previously switched it on
    # (off by default means zero network), and closing the reader
    # stops announcing, serving, and syncing while keeping the
    # choice for the next open.
    reader.network.start_if_enabled()
    server.reader = reader  # type: ignore[attr-defined]
    _close = server.server_close

    def server_close() -> None:
        reader.network.shutdown()
        _close()

    server.server_close = server_close  # type: ignore[method-assign]
    return server


def serve_reader(node: Node, host: str = "127.0.0.1", port: int = 8789,
                 data_dir: str | None = None) -> None:
    server = make_reader_server(node, host, port, data_dir=data_dir)
    # flush: when stdout is a pipe or a log file it is block-buffered,
    # and an unflushed startup line leaves the person staring at a
    # silent terminal that looks hung.  The address shown is the one
    # that works from this machine (wildcard -> loopback, IPv6 in
    # brackets), with the port actually bound.
    print(f"Reader at {display_url(host, server.server_address[1])} "
          "— Ctrl+C to stop", flush=True)
    if not _is_loopback_bind(host):
        print("Warning: bound beyond loopback — anyone who can reach this "
              "port can read every work held here. Use `serve` for peers.",
              flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def serve_reader_in_thread(node: Node, host: str = "127.0.0.1", port: int = 0,
                           data_dir: str | None = None):
    """Start the reader in a background thread (tests/demo)."""
    server = make_reader_server(node, host, port, data_dir=data_dir)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, display_url(host, server.server_address[1])
