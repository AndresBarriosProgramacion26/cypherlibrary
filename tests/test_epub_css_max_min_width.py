"""EPUB CSS max-width/min-width: the poem set to a narrow
measure (``.poem { max-width: 24em; }``), the sidebar a
book constrains, the stanza asking for a least width, and
the whole chapter's measure stated on the body all
flattened to the reader's whole column. The reader now
reads ``max-width`` and ``min-width`` from inline styles
and the chapter's stylesheets under the same cascade as
``text-align``, each reduced to one bounded canonical
length in em or one bounded percentage — clamped so a
hostile book cannot squeeze a block to a sliver or force
it past the reader's column — and no CSS text reaches the
page. Neither property inherits, and the reader has no
container box, so a container's constraint is stamped on
each text block inside it, combined with the block's own
(the tighter maximum, the larger minimum); a stated
``none``/``auto``/``initial``/``unset`` inside a
constrained container does not widen the block past it,
as in a browser, and ``inherit`` takes the enclosing
constraint the same way. A width on an inline element, an
image, a scene break, or inside a table is not read, and
the plain text and search never see any of it."""

from types import SimpleNamespace

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import (
    EpubParagraph, normalize_max_width, normalize_min_width)
from cypherlibrary.reader import (
    _align_attr, _block_html, _segments_html,
    _width_declarations)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def widths(book):
    return [(str(block), block.kind, block.max_width,
             block.min_width)
            for block in book.chapters[0].blocks]


def test_inline_and_stylesheet_blocks():
    book = linked(
        '<p class="poem">Verso um.</p>'
        '<h2 style="max-width: 18em">Título curto</h2>'
        '<blockquote style="max-width: 50%; '
        'min-width: 12em"><p>Citação.</p></blockquote>'
        "<p>Normal.</p>",
        ".poem { max-width: 24em; min-width: 10em; }")
    assert widths(book) == [
        ("Verso um.", "p", "24em", "10em"),
        ("Título curto", "h2", "18em", ""),
        ("Citação.", "blockquote", "50%", "12em"),
        ("Normal.", "p", "", ""),
    ]
    html = _block_html(book.chapters[0].blocks[0],
                       _segments_html(
                           book.chapters[0].blocks[0].segments))
    assert html == (
        '<p style="max-width:24em;'
        'min-width:min(10em,100%)">Verso um.</p>')


def test_container_list_section_and_body():
    book = linked(
        '<div class="side"><p>Dentro.</p>'
        '<p class="wide">Largo dentro.</p></div>'
        '<ul class="narrow"><li>Item um</li>'
        "<li>Item dois</li></ul>"
        '<section style="min-width: 20em">'
        "<p>Seção.</p></section>"
        "<p>Depois.</p>",
        "body { max-width: 34em; }"
        ".side { max-width: 30em; }"
        ".wide { max-width: 40em; }"
        ".narrow { max-width: 20em; }")
    # The body's measure constrains every block, a
    # container's measure the blocks inside it, and a
    # block's own wider maximum does not widen it past
    # either container; a list's measure rides its items.
    assert widths(book) == [
        ("Dentro.", "p", "30em", ""),
        ("Largo dentro.", "p", "30em", ""),
        ("Item um", "li", "20em", ""),
        ("Item dois", "li", "20em", ""),
        ("Seção.", "p", "34em", "20em"),
        ("Depois.", "p", "34em", ""),
    ]
    assert _align_attr(book.chapters[0].blocks[2]) == (
        ' style="max-width:20em"')


def test_min_width_combines_to_the_larger():
    book = linked(
        '<div style="min-width: 18em">'
        '<p style="min-width: 12em">Um.</p>'
        '<p style="min-width: 24em">Dois.</p>'
        '<p style="min-width: auto">Três.</p></div>'
        "<p>Fora.</p>", "")
    # A container's least width holds its blocks to at
    # least that, a block's own larger minimum stands,
    # and a stated auto inside it does not drop the
    # container's floor, as in a browser.
    assert widths(book) == [
        ("Um.", "p", "", "18em"),
        ("Dois.", "p", "", "24em"),
        ("Três.", "p", "", "18em"),
        ("Fora.", "p", "", ""),
    ]


def test_cascade_and_resets():
    book = linked(
        '<p class="x" style="max-width: none">Um.</p>'
        '<p class="y" style="max-width: none">Dois.</p>'
        '<p class="y" style="max-width: none '
        '!important">Três.</p>'
        '<p class="x" style="min-width: 0">Quatro.</p>'
        '<div style="max-width: 26em">'
        '<p style="max-width: none">Cinco.</p>'
        '<p style="max-width: inherit">Seis.</p>'
        '<p style="max-width: initial">Sete.</p>'
        '<p style="max-width: unset">Oito.</p></div>',
        ".x { max-width: 20em; min-width: 14em; }"
        ".y { max-width: 20em !important; }")
    # Inline none beats the normal rule (Um); sheet
    # !important beats a normal inline (Dois); inline
    # !important beats everything (Três); a stated zero
    # minimum resets the sheet's (Quatro); inside a
    # constrained container, none/initial/unset do not
    # widen past it and inherit takes its measure
    # (Cinco–Oito).
    assert widths(book) == [
        ("Um.", "p", "", "14em"),
        ("Dois.", "p", "20em", ""),
        ("Três.", "p", "", ""),
        ("Quatro.", "p", "20em", ""),
        ("Cinco.", "p", "26em", ""),
        ("Seis.", "p", "26em", ""),
        ("Sete.", "p", "26em", ""),
        ("Oito.", "p", "26em", ""),
    ]


def test_canonical_lengths_and_clamps():
    # Lengths convert approximately to em, percentages
    # stay percentages of the column, and every value
    # clamps to its bounds: a maximum never below a
    # readable 8em/15% and never past the widest column,
    # a minimum never past 32em or the whole column.
    assert normalize_max_width("384px") == "24em"
    assert normalize_max_width("10cm") == "23.62em"
    assert normalize_max_width("60ch") == "30em"
    assert normalize_max_width(" 24.50EM ") == "24.5em"
    assert normalize_max_width("2em") == "8em"
    assert normalize_max_width("0") == "8em"
    assert normalize_max_width("999em") == "60em"
    assert normalize_max_width("1%") == "15%"
    assert normalize_max_width("200%") == "100%"
    assert normalize_min_width("12em") == "12em"
    assert normalize_min_width("999em") == "32em"
    assert normalize_min_width("200%") == "100%"
    assert normalize_min_width("0px") == ""
    book = linked(
        '<p style="max-width: 1em; min-width: 999em">'
        "Apertado.</p>", "")
    assert widths(book) == [("Apertado.", "p", "8em", "32em")]


def test_hostile_and_unread_values():
    book = linked(
        '<p style="max-width: -5em">Um.</p>'
        '<p style="max-width: calc(100% - 2em)">Dois.</p>'
        '<p style="max-width: var(--medida)">Três.</p>'
        '<p style="max-width: url(https://example.invalid/x)">'
        "Quatro.</p>"
        '<p style="max-width: 90vw; min-width: fit-content">'
        "Cinco.</p>"
        '<p style="max-width: 24; min-width: none">Seis.</p>'
        '<p style="max-width: 22em; '
        'background: url(https://example.invalid/x)">Sete.</p>'
        '<p>a <span style="max-width: 10em">inline</span> '
        "fim.</p>", "")
    # Negative, functional, viewport, intrinsic, and
    # unitless values state nothing; the valid
    # declaration beside a hostile one counts (Sete); a
    # width on an inline element states nothing.
    assert widths(book) == [
        ("Um.", "p", "", ""), ("Dois.", "p", "", ""),
        ("Três.", "p", "", ""), ("Quatro.", "p", "", ""),
        ("Cinco.", "p", "", ""), ("Seis.", "p", "", ""),
        ("Sete.", "p", "22em", ""),
        ("a inline fim.", "p", "", ""),
    ]
    html = _block_html(book.chapters[0].blocks[6],
                       _segments_html(
                           book.chapters[0].blocks[6].segments))
    assert "example.invalid" not in html and "url(" not in html


def test_width_inside_a_table_is_not_read():
    book = linked(
        '<table style="max-width: 10em">'
        '<caption style="max-width: 12em">Legenda</caption>'
        '<tr><td><p style="max-width: 10em">célula</p>'
        "</td></tr></table>"
        '<p style="max-width: 22em">Depois.</p>', "")
    row = book.chapters[0].blocks[1]
    assert [(str(block), block.max_width)
            for block in book.chapters[0].blocks] == [
        ("Legenda", ""), ("célula", ""), ("Depois.", "22em")]
    assert row.kind == "tr"


def test_details_and_figure_inner_blocks():
    book = linked(
        '<details style="max-width: 25em">'
        "<summary>Resumo</summary><p>Conteúdo.</p></details>"
        '<figure style="max-width: 28em"><p>Figura.</p>'
        "<figcaption>Legenda.</figcaption></figure>", "")
    details, figure = book.chapters[0].blocks
    assert [(str(block), block.max_width)
            for block in details.summary_blocks
            + details.blocks] == [
        ("Resumo", "25em"), ("Conteúdo.", "25em")]
    assert [(str(block), block.max_width)
            for block in figure.ordered_blocks] == [
        ("Figura.", "28em"), ("Legenda.", "28em")]


def test_html_fallback():
    html = (
        "<html><head><title>Capítulo</title>"
        "<style>.poem { max-width: 22em; }</style></head>"
        "<body>"
        '<p class="poem">Verso html.</p>'
        '<div style="max-width: 28em; min-width: 16em">'
        "<p>Dentro html.</p></div>"
        '<ul style="max-width: 20em"><li>Item html</li></ul>'
        "<p>Normal html.</p>"
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", html)]))
    assert widths(book) == [
        ("Verso html.", "p", "22em", ""),
        ("Dentro html.", "p", "28em", "16em"),
        ("Item html", "li", "20em", ""),
        ("Normal html.", "p", "", ""),
    ]


def test_plain_text_unchanged_and_reader_recheck():
    styled = linked(
        '<p style="max-width: 24em; min-width: 12em">'
        "O verso guardado.</p>", "")
    plain = extract_epub_text(make_book([(
        "c1", "cap1.xhtml",
        chapter("Capítulo", "<p>O verso guardado.</p>"))]))
    # Layout only: the extracted text search reads is the
    # same with and without the stated widths.
    assert styled.chapters[0].paragraphs == \
        plain.chapters[0].paragraphs == ["O verso guardado."]
    # A hand-built block can only ever produce bounded
    # canonical declarations, however hostile its values.
    assert _width_declarations(SimpleNamespace(
        max_width="24em}body{display:none",
        min_width="url(https://example.invalid/x)")) == []
    assert _width_declarations(SimpleNamespace(
        max_width="999em", min_width="999em")) == [
        "max-width:60em", "min-width:min(32em,100%)"]
    assert _width_declarations(SimpleNamespace(
        max_width="none", min_width="auto")) == []
    assert _width_declarations(SimpleNamespace(
        max_width=24, min_width=None)) == []
    forged = EpubParagraph("Texto.", max_width="1em",
                           min_width="999em")
    assert (forged.max_width, forged.min_width) == (
        "8em", "32em")
