"""EPUB CSS logical sizes: ``inline-size``/``block-size``
and their ``max-``/``min-`` forms, the size a book states
without naming a physical side. The reader reads all six
from inline styles and the chapter's stylesheets under
the same cascade as ``width``/``height`` — each logical
spelling is the same property as the physical one it
names under the element's own writing mode (its stated
``writing-mode``, else the inherited one): inline is the
width and block the height in horizontal writing, the
other way round in vertical writing. The two names
cascade together in declaration order, the value is
reduced to one bounded canonical length in em or one
bounded percentage under the physical family's bounds —
clamped so a hostile book cannot squeeze a block to a
sliver or force it past the reader's column or a
screenful of blank space — and only the physical
width/height rides the block, re-validated by the reader
before it emits a declaration; no CSS text reaches the
page. None of them inherits, and the reader has no
container box, so a container's constraint is stamped on
each text block inside it, combined with the block's own
exactly as a physical constraint is; a stated
``none``/``auto``/``initial``/``unset`` inside a
constrained container does not free the block from it, as
in a browser, and ``inherit`` takes the enclosing
constraint the same way. A logical size on an inline
element, an image, a scene break, or inside a table is
not read, and the plain text and search never see it.
"""

from types import SimpleNamespace

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import (
    normalize_block_size, normalize_inline_size,
    normalize_max_block_size, normalize_max_inline_size,
    normalize_min_block_size, normalize_min_inline_size)
from cypherlibrary.reader import (
    _align_attr, _block_html, _height_declarations,
    _segments_html, _width_declarations)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def sizes(book):
    return [(str(block), block.kind, block.width,
             block.max_width, block.min_width, block.height,
             block.max_height, block.min_height)
            for block in book.chapters[0].blocks]


def test_inline_and_stylesheet_blocks():
    book = linked(
        '<p class="panel">Painel.</p>'
        '<h2 style="inline-size: 24em">Título medido</h2>'
        '<blockquote style="max-block-size: 50%">'
        "<p>Citação.</p></blockquote>"
        '<p style="min-inline-size: 12em; '
        'min-block-size: 6em">Assinatura.</p>'
        "<p>Normal.</p>",
        ".panel { inline-size: 28em; block-size: 12em;"
        " max-inline-size: 32em; }")
    # Horizontal writing: inline is the width family,
    # block the height family.
    assert sizes(book) == [
        ("Painel.", "p", "28em", "32em", "", "12em", "",
         ""),
        ("Título medido", "h2", "24em", "", "", "", "",
         ""),
        ("Citação.", "blockquote", "", "", "", "", "50%",
         ""),
        ("Assinatura.", "p", "", "", "12em", "", "",
         "6em"),
        ("Normal.", "p", "", "", "", "", "", ""),
    ]
    html = _block_html(book.chapters[0].blocks[0],
                       _segments_html(
                           book.chapters[0].blocks[0].segments))
    # Only the physical declarations the reader already
    # shows reach the page, never the logical names.
    assert html == (
        '<p style="width:min(28em,100%);max-width:32em;'
        'min-height:min(12em,60vh)">Painel.</p>')


def test_vertical_writing_swaps_the_families():
    book = linked(
        '<p style="writing-mode: vertical-rl; '
        'inline-size: 14em; block-size: 22em; '
        'max-inline-size: 18em; min-block-size: 10em">'
        "Vertical.</p>"
        '<div style="writing-mode: vertical-lr">'
        '<p style="inline-size: 9em; block-size: 26em">'
        "Herdado.</p>"
        '<p style="writing-mode: horizontal-tb; '
        'inline-size: 20em; block-size: 8em">'
        "Deitado de novo.</p></div>", "")
    # Vertical writing: inline is the height family,
    # block the width family — by the element's own
    # stated mode, by the container's inherited one, and
    # back again where a nested passage states
    # horizontal-tb.
    assert sizes(book) == [
        ("Vertical.", "p", "22em", "", "10em", "14em",
         "18em", ""),
        ("Herdado.", "p", "26em", "", "", "9em", "", ""),
        ("Deitado de novo.", "p", "20em", "", "", "8em",
         "", ""),
    ]
    assert _align_attr(book.chapters[0].blocks[0]) == (
        ' style="width:min(22em,100%);'
        "min-width:min(10em,100%);"
        "min-height:min(14em,60vh);"
        "max-height:min(18em,80vh);overflow:auto;"
        'writing-mode:vertical-rl;'
        'max-height:70vh;overflow-x:auto"')


def test_container_list_and_body():
    book = linked(
        '<div class="side"><p>Dentro.</p>'
        '<p class="wide">Largo dentro.</p>'
        '<p class="narrow">Estreito dentro.</p></div>'
        '<ul class="list"><li>Item um</li>'
        "<li>Item dois</li></ul>"
        "<p>Depois.</p>",
        "body { max-inline-size: 40em; }"
        ".side { inline-size: 24em; block-size: 20em; }"
        ".wide { inline-size: 36em; }"
        ".narrow { inline-size: 16em; }"
        ".list { min-block-size: 7em; }")
    # The body's maximum sizes every block, a container's
    # size the blocks inside it, combined with the
    # block's own as a physical constraint combines, and
    # a list's minimum rides its items.
    assert sizes(book) == [
        ("Dentro.", "p", "24em", "40em", "", "20em", "",
         ""),
        ("Largo dentro.", "p", "24em", "40em", "", "20em",
         "", ""),
        ("Estreito dentro.", "p", "16em", "40em", "",
         "20em", "", ""),
        ("Item um", "li", "", "40em", "", "", "", "7em"),
        ("Item dois", "li", "", "40em", "", "", "",
         "7em"),
        ("Depois.", "p", "", "40em", "", "", "", ""),
    ]


def test_physical_and_logical_cascade_together():
    book = linked(
        '<p style="width: 30em; inline-size: 20em">Um.</p>'
        '<p style="inline-size: 20em; width: 30em">'
        "Dois.</p>"
        '<p class="a">Três.</p>'
        '<p class="b">Quatro.</p>'
        '<p class="c" style="width: 30em">Cinco.</p>'
        '<p class="d" style="inline-size: auto">Seis.</p>'
        '<p id="e" class="f">Sete.</p>'
        '<p style="writing-mode: vertical-rl; '
        'height: 30em; inline-size: 12em; '
        'block-size: 18em; width: 26em">Oito.</p>',
        ".a { width: 30em; inline-size: 20em; }"
        ".b { inline-size: 20em; width: 30em; }"
        ".c { inline-size: 20em !important; }"
        ".d { inline-size: 20em; }"
        "#e { width: 28em; } .f { inline-size: 20em; }")
    # One property under two names: the last valid
    # declaration wins within one importance, inline and
    # stylesheet alike (Um–Quatro); a stylesheet
    # !important logical size beats a normal inline
    # physical one (Cinco); an inline auto resets the
    # stylesheet's logical size (Seis); specificity
    # decides across the names (Sete); and in vertical
    # writing the pairs swap (Oito).
    assert sizes(book) == [
        ("Um.", "p", "20em", "", "", "", "", ""),
        ("Dois.", "p", "30em", "", "", "", "", ""),
        ("Três.", "p", "20em", "", "", "", "", ""),
        ("Quatro.", "p", "30em", "", "", "", "", ""),
        ("Cinco.", "p", "20em", "", "", "", "", ""),
        ("Seis.", "p", "", "", "", "", "", ""),
        ("Sete.", "p", "28em", "", "", "", "", ""),
        ("Oito.", "p", "26em", "", "", "12em", "", ""),
    ]


def test_resets_and_inherit():
    book = linked(
        '<p class="x" style="max-inline-size: none">'
        "Um.</p>"
        '<p class="y" style="min-block-size: 0">Dois.</p>'
        '<div style="inline-size: 24em; block-size: 16em">'
        '<p style="inline-size: auto">Três.</p>'
        '<p style="block-size: inherit">Quatro.</p>'
        '<p style="inline-size: initial">Cinco.</p>'
        '<p style="block-size: unset">Seis.</p></div>',
        ".x { max-inline-size: 20em; }"
        ".y { min-block-size: 9em; }")
    # A stated none and a stated zero reset their own
    # property (Um, Dois); inside a sized container,
    # auto/initial/unset do not free the block from it
    # and inherit takes its size (Três–Seis).
    assert sizes(book) == [
        ("Um.", "p", "", "", "", "", "", ""),
        ("Dois.", "p", "", "", "", "", "", ""),
        ("Três.", "p", "24em", "", "", "16em", "", ""),
        ("Quatro.", "p", "24em", "", "", "16em", "", ""),
        ("Cinco.", "p", "24em", "", "", "16em", "", ""),
        ("Seis.", "p", "24em", "", "", "16em", "", ""),
    ]


def test_canonical_lengths_and_clamps():
    # The normalizers state the horizontal reading:
    # inline under the width bounds, block under the
    # height bounds.
    assert normalize_inline_size("192px") == "12em"
    assert normalize_inline_size("1em") == "8em"
    assert normalize_inline_size("999em") == "60em"
    assert normalize_inline_size("1%") == "15%"
    assert normalize_inline_size("auto") == ""
    assert normalize_max_inline_size("1em") == "8em"
    assert normalize_max_inline_size("none") == ""
    assert normalize_min_inline_size("999em") == "32em"
    assert normalize_min_inline_size("0") == ""
    assert normalize_block_size("192px") == "12em"
    assert normalize_block_size("1em") == "2em"
    assert normalize_block_size("999em") == "40em"
    assert normalize_block_size("1%") == "10%"
    assert normalize_max_block_size("1em") == "6em"
    assert normalize_max_block_size("999em") == "80em"
    assert normalize_min_block_size("999em") == "24em"
    assert normalize_min_block_size("0%") == ""
    # A stylesheet rule is reduced before any element's
    # writing mode is known, so the same rule bounds by
    # the family it names on each element it reaches.
    book = linked(
        '<p class="x">Um.</p>'
        '<p class="x" style="writing-mode: vertical-rl">'
        "Dois.</p>"
        '<p class="y">Três.</p>'
        '<p class="y" style="writing-mode: vertical-lr">'
        "Quatro.</p>"
        '<p class="z">Cinco.</p>'
        '<p class="z" style="writing-mode: vertical-rl">'
        "Seis.</p>",
        ".x { inline-size: 1em; }"
        ".y { block-size: 50em; }"
        ".z { inline-size: 5%; }")
    assert sizes(book) == [
        ("Um.", "p", "8em", "", "", "", "", ""),
        ("Dois.", "p", "", "", "", "2em", "", ""),
        ("Três.", "p", "", "", "", "40em", "", ""),
        ("Quatro.", "p", "50em", "", "", "", "", ""),
        ("Cinco.", "p", "15%", "", "",
         "", "", ""),
        ("Seis.", "p", "", "", "", "10%", "", ""),
    ]


def test_hostile_and_unread_values():
    book = linked(
        '<p style="inline-size: -5em">Um.</p>'
        '<p style="block-size: calc(100% - 2em)">Dois.</p>'
        '<p style="inline-size: var(--medida)">Três.</p>'
        '<p style="block-size: url(https://example.invalid/x)">'
        "Quatro.</p>"
        '<p style="inline-size: 90vw">Cinco.</p>'
        '<p style="block-size: 90vh">Seis.</p>'
        '<p style="inline-size: fit-content">Sete.</p>'
        '<p style="block-size: 12">Oito.</p>'
        '<p style="inline-size: none">Nove.</p>'
        '<p style="max-block-size: auto">Dez.</p>'
        '<p style="inline-size: 22em; '
        'background: url(https://example.invalid/x)">'
        "Onze.</p>"
        '<p>a <span style="inline-size: 6em">inline</span> '
        "fim.</p>", "")
    # Negative, functional, viewport, intrinsic,
    # unitless, and the wrong reset keyword state
    # nothing; the valid declaration beside a hostile
    # one counts (Onze); a logical size on an inline
    # element states nothing.
    assert sizes(book) == [
        (text, "p", "", "", "", "", "", "")
        for text in ("Um.", "Dois.", "Três.", "Quatro.",
                     "Cinco.", "Seis.", "Sete.", "Oito.",
                     "Nove.", "Dez.")] + [
        ("Onze.", "p", "22em", "", "", "", "", ""),
        ("a inline fim.", "p", "", "", "", "", "", ""),
    ]
    html = _block_html(book.chapters[0].blocks[10],
                       _segments_html(
                           book.chapters[0].blocks[10]
                           .segments))
    assert "example.invalid" not in html and "url(" not in html


def test_logical_size_inside_a_table_is_not_read():
    book = linked(
        '<table style="inline-size: 20em">'
        '<caption style="block-size: 6em">Legenda</caption>'
        '<tr><td><p style="inline-size: 18em">célula</p>'
        "</td></tr></table>"
        '<p style="inline-size: 22em">Depois.</p>', "")
    assert [(str(block), block.width, block.height)
            for block in book.chapters[0].blocks] == [
        ("Legenda", "", ""), ("célula", "", ""),
        ("Depois.", "22em", "")]


def test_details_and_figure_inner_blocks():
    book = linked(
        '<details style="inline-size: 24em">'
        "<summary>Resumo</summary><p>Conteúdo.</p></details>"
        '<figure style="max-block-size: 18em"><p>Figura.</p>'
        "<figcaption>Legenda.</figcaption></figure>", "")
    details, figure = book.chapters[0].blocks
    assert [(str(block), block.width)
            for block in details.summary_blocks
            + details.blocks] == [
        ("Resumo", "24em"), ("Conteúdo.", "24em")]
    assert [(str(block), block.max_height)
            for block in figure.ordered_blocks] == [
        ("Figura.", "18em"), ("Legenda.", "18em")]


def test_html_fallback():
    html = (
        "<html><head><title>Capítulo</title>"
        "<style>.panel { inline-size: 24em; "
        "block-size: 12em; }</style></head>"
        '<body style="max-inline-size: 40em">'
        '<p class="panel">Painel html.</p>'
        '<div style="block-size: 16em">'
        "<p>Dentro html.</p></div>"
        '<ul style="min-inline-size: 12em">'
        "<li>Item html</li></ul>"
        '<div style="writing-mode: vertical-rl">'
        '<p style="inline-size: 9em; block-size: 26em">'
        "Vertical html.</p></div>"
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", html)]))
    assert sizes(book) == [
        ("Painel html.", "p", "24em", "40em", "", "12em",
         "", ""),
        ("Dentro html.", "p", "", "40em", "", "16em", "",
         ""),
        ("Item html", "li", "", "40em", "12em", "", "",
         ""),
        ("Vertical html.", "p", "26em", "40em", "", "9em",
         "", ""),
    ]
    # A vertical body swaps the families for the whole
    # chapter, its own logical maximum included.
    html = (
        "<html><head><title>Capítulo</title></head>"
        '<body style="writing-mode: vertical-rl; '
        'max-inline-size: 20em">'
        '<p style="inline-size: 9em; block-size: 26em">'
        "Vertical.</p>"
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", html)]))
    assert sizes(book) == [
        ("Vertical.", "p", "26em", "", "", "9em", "20em",
         "")]


def test_plain_text_unchanged_and_reader_recheck():
    styled = linked(
        '<p style="inline-size: 24em; block-size: 12em">'
        "O painel guardado.</p>", "")
    plain = extract_epub_text(make_book([(
        "c1", "cap1.xhtml",
        chapter("Capítulo", "<p>O painel guardado.</p>"))]))
    assert styled.chapters[0].paragraphs == \
        plain.chapters[0].paragraphs == ["O painel guardado."]
    # The logical size rides only as the physical width
    # and height, which the reader re-validates with the
    # shared normalizers before emitting, so a forged
    # block value never reaches the page as CSS text.
    assert _width_declarations(SimpleNamespace(
        width="24em}body{display:none")) == []
    assert _width_declarations(SimpleNamespace(
        width="999em")) == ["width:min(60em,100%)"]
    assert _height_declarations(SimpleNamespace(
        height="12em}body{display:none")) == []
    assert _height_declarations(SimpleNamespace(
        max_height="999em")) == [
            "max-height:min(80em,80vh)", "overflow:auto"]
