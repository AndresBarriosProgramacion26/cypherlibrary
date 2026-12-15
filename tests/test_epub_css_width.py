"""EPUB CSS width: the exact measure a book sets a poem, a
letter, or a sidebar to (``.poem { width: 24em; }``), and
the whole chapter's measure stated on the body, flattened
to the reader's whole column. The reader now reads
``width`` from inline styles and the chapter's stylesheets
under the same cascade as ``text-align``, reduced to one
bounded canonical length in em or one bounded percentage
— clamped so a hostile book cannot squeeze a block to a
sliver or force it past the reader's column — and no CSS
text reaches the page. It does not inherit, and the reader
has no container box, so a container's width is stamped on
each text block inside it, combined with the block's own
(the narrower stands: a block wider than its container is
held to the container's measure); a stated ``auto``/
``initial``/``unset`` inside a sized container does not
widen the block past it, as in a browser, and ``inherit``
takes the enclosing width the same way. A width on an
inline element, an image, a scene break, or inside a table
is not read, and the plain text and search never see it.
"""

from types import SimpleNamespace

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import EpubParagraph, normalize_width
from cypherlibrary.reader import (
    _align_attr, _block_html, _segments_html,
    _width_declarations)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def widths(book):
    return [(str(block), block.kind, block.width)
            for block in book.chapters[0].blocks]


def test_inline_and_stylesheet_blocks():
    book = linked(
        '<p class="poem">Verso um.</p>'
        '<h2 style="width: 18em">Título curto</h2>'
        '<blockquote style="width: 50%"><p>Citação.</p>'
        "</blockquote>"
        "<p>Normal.</p>",
        ".poem { width: 24em; }")
    assert widths(book) == [
        ("Verso um.", "p", "24em"),
        ("Título curto", "h2", "18em"),
        ("Citação.", "blockquote", "50%"),
        ("Normal.", "p", ""),
    ]
    html = _block_html(book.chapters[0].blocks[0],
                       _segments_html(
                           book.chapters[0].blocks[0].segments))
    assert html == (
        '<p style="width:min(24em,100%)">Verso um.</p>')


def test_container_list_and_body():
    book = linked(
        '<div class="side"><p>Dentro.</p>'
        '<p class="wide">Largo dentro.</p>'
        '<p class="narrow">Estreito dentro.</p></div>'
        '<ul class="list"><li>Item um</li>'
        "<li>Item dois</li></ul>"
        "<p>Depois.</p>",
        "body { width: 34em; }"
        ".side { width: 30em; }"
        ".wide { width: 40em; }"
        ".narrow { width: 20em; }"
        ".list { width: 22em; }")
    # The body's measure sizes every block, a container's
    # the blocks inside it; a block's own wider width does
    # not widen it past either, a narrower own width
    # stands, and a list's width rides its items.
    assert widths(book) == [
        ("Dentro.", "p", "30em"),
        ("Largo dentro.", "p", "30em"),
        ("Estreito dentro.", "p", "20em"),
        ("Item um", "li", "22em"),
        ("Item dois", "li", "22em"),
        ("Depois.", "p", "34em"),
    ]
    assert _align_attr(book.chapters[0].blocks[3]) == (
        ' style="width:min(22em,100%)"')


def test_cascade_and_resets():
    book = linked(
        '<p class="x" style="width: auto">Um.</p>'
        '<p class="y" style="width: auto">Dois.</p>'
        '<p class="y" style="width: auto !important">'
        "Três.</p>"
        '<div style="width: 26em">'
        '<p style="width: auto">Quatro.</p>'
        '<p style="width: inherit">Cinco.</p>'
        '<p style="width: initial">Seis.</p>'
        '<p style="width: unset">Sete.</p></div>',
        ".x { width: 20em; }"
        ".y { width: 20em !important; }")
    # Inline auto beats the normal rule (Um); sheet
    # !important beats a normal inline (Dois); inline
    # !important beats everything (Três); inside a sized
    # container, auto/initial/unset do not widen past it
    # and inherit takes its measure (Quatro–Sete).
    assert widths(book) == [
        ("Um.", "p", ""), ("Dois.", "p", "20em"),
        ("Três.", "p", ""), ("Quatro.", "p", "26em"),
        ("Cinco.", "p", "26em"), ("Seis.", "p", "26em"),
        ("Sete.", "p", "26em"),
    ]


def test_width_beside_max_and_min():
    book = linked(
        '<p style="width: 24em; max-width: 20em; '
        'min-width: 12em">Medido.</p>', "")
    block = book.chapters[0].blocks[0]
    assert (block.width, block.max_width,
            block.min_width) == ("24em", "20em", "12em")
    # All three ride the block; the browser applies the
    # maximum and minimum over the stated width, as in
    # the book.
    assert _width_declarations(block) == [
        "width:min(24em,100%)", "max-width:20em",
        "min-width:min(12em,100%)"]


def test_canonical_lengths_and_clamps():
    assert normalize_width("384px") == "24em"
    assert normalize_width("10cm") == "23.62em"
    assert normalize_width("60ch") == "30em"
    assert normalize_width(" 24.50EM ") == "24.5em"
    assert normalize_width("2em") == "8em"
    assert normalize_width("0") == "8em"
    assert normalize_width("999em") == "60em"
    assert normalize_width("1%") == "15%"
    assert normalize_width("200%") == "100%"
    assert normalize_width("auto") == ""
    book = linked('<p style="width: 1em">Apertado.</p>', "")
    assert widths(book) == [("Apertado.", "p", "8em")]


def test_hostile_and_unread_values():
    book = linked(
        '<p style="width: -5em">Um.</p>'
        '<p style="width: calc(100% - 2em)">Dois.</p>'
        '<p style="width: var(--medida)">Três.</p>'
        '<p style="width: url(https://example.invalid/x)">'
        "Quatro.</p>"
        '<p style="width: 90vw">Cinco.</p>'
        '<p style="width: fit-content">Seis.</p>'
        '<p style="width: 24">Sete.</p>'
        '<p style="width: none">Oito.</p>'
        '<p style="width: 22em; '
        'background: url(https://example.invalid/x)">'
        "Nove.</p>"
        '<p>a <span style="width: 10em">inline</span> '
        "fim.</p>", "")
    # Negative, functional, viewport, intrinsic, unitless,
    # and none state nothing; the valid declaration beside
    # a hostile one counts (Nove); a width on an inline
    # element states nothing.
    assert widths(book) == [
        ("Um.", "p", ""), ("Dois.", "p", ""),
        ("Três.", "p", ""), ("Quatro.", "p", ""),
        ("Cinco.", "p", ""), ("Seis.", "p", ""),
        ("Sete.", "p", ""), ("Oito.", "p", ""),
        ("Nove.", "p", "22em"),
        ("a inline fim.", "p", ""),
    ]
    html = _block_html(book.chapters[0].blocks[8],
                       _segments_html(
                           book.chapters[0].blocks[8].segments))
    assert "example.invalid" not in html and "url(" not in html


def test_width_inside_a_table_is_not_read():
    book = linked(
        '<table style="width: 10em">'
        '<caption style="width: 12em">Legenda</caption>'
        '<tr><td><p style="width: 10em">célula</p>'
        "</td></tr></table>"
        '<p style="width: 22em">Depois.</p>', "")
    assert [(str(block), block.width)
            for block in book.chapters[0].blocks] == [
        ("Legenda", ""), ("célula", ""), ("Depois.", "22em")]


def test_details_and_figure_inner_blocks():
    book = linked(
        '<details style="width: 25em">'
        "<summary>Resumo</summary><p>Conteúdo.</p></details>"
        '<figure style="width: 28em"><p>Figura.</p>'
        "<figcaption>Legenda.</figcaption></figure>", "")
    details, figure = book.chapters[0].blocks
    assert [(str(block), block.width)
            for block in details.summary_blocks
            + details.blocks] == [
        ("Resumo", "25em"), ("Conteúdo.", "25em")]
    assert [(str(block), block.width)
            for block in figure.ordered_blocks] == [
        ("Figura.", "28em"), ("Legenda.", "28em")]


def test_html_fallback():
    html = (
        "<html><head><title>Capítulo</title>"
        "<style>.poem { width: 22em; }</style></head>"
        "<body>"
        '<p class="poem">Verso html.</p>'
        '<div style="width: 28em"><p>Dentro html.</p></div>'
        '<ul style="width: 20em"><li>Item html</li></ul>'
        "<p>Normal html.</p>"
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", html)]))
    assert widths(book) == [
        ("Verso html.", "p", "22em"),
        ("Dentro html.", "p", "28em"),
        ("Item html", "li", "20em"),
        ("Normal html.", "p", ""),
    ]


def test_plain_text_unchanged_and_reader_recheck():
    styled = linked(
        '<p style="width: 24em">O verso guardado.</p>', "")
    plain = extract_epub_text(make_book([(
        "c1", "cap1.xhtml",
        chapter("Capítulo", "<p>O verso guardado.</p>"))]))
    assert styled.chapters[0].paragraphs == \
        plain.chapters[0].paragraphs == ["O verso guardado."]
    assert _width_declarations(SimpleNamespace(
        width="24em}body{display:none")) == []
    assert _width_declarations(SimpleNamespace(
        width="999em")) == ["width:min(60em,100%)"]
    assert _width_declarations(SimpleNamespace(
        width="auto")) == []
    assert _width_declarations(SimpleNamespace(
        width=24)) == []
    forged = EpubParagraph("Texto.", width="1em")
    assert forged.width == "8em"
