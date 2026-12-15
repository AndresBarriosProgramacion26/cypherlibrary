"""EPUB CSS vertical margin/padding: the gap a book
states before a section heading or after a verse stanza
(``margin-top``/``margin-bottom``) and the breathing
room inside a boxed aside (``padding-top``/
``padding-bottom``) used to flatten to the reader's own
paragraph spacing; only the inline sides rode, as the
fixed inset. The reader now reads all four vertical
sides from inline styles and the chapter's stylesheets
under the same cascade as the inset — the logical
``margin-block-start``/``margin-block-end`` and
``padding-block-start``/``padding-block-end`` spellings
as the top/bottom they name, and the ``margin``/
``padding`` and ``margin-block``/``padding-block``
shorthands expanded in declaration order beside the
inline sides — each reduced to one bounded canonical
length in em or one bounded percentage, clamped so a
hostile book cannot push a block a screenful away, and
no CSS text reaches the page. None of them inherits,
and the reader has no container box, so a container's
top spacing is stamped on the first text block inside
it and its bottom spacing on the last, combined with
that block's own (the larger margin, as adjoining
margins collapse; padding summed, capped). A stated
zero, ``auto``, ``initial``, or ``unset`` resets its
side to the reader's own spacing, winning its cascade;
a negative margin states no pull-up and resets the
same way, a negative padding is not a CSS value. A
value on an inline element, an image, a scene break,
or inside a table is not read, and the plain text and
search never see it.
"""

from types import SimpleNamespace

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import (
    EpubParagraph, normalize_margin_bottom,
    normalize_margin_top, normalize_padding_bottom,
    normalize_padding_top)
from cypherlibrary.reader import (
    _align_attr, _block_html, _segments_html,
    _vertical_spacing_declarations)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def spacing(book):
    return [(str(block), block.kind, block.margin_top,
             block.margin_bottom, block.padding_top,
             block.padding_bottom)
            for block in book.chapters[0].blocks]


def test_inline_and_stylesheet_blocks():
    book = linked(
        '<p style="margin-top: 3em; margin-bottom: 2em; '
        'padding-top: 1em; padding-bottom: .5em">Um.</p>'
        '<p class="gap">Dois.</p>'
        '<h2 style="margin-block-start: 2.5em">Título</h2>'
        "<p>Normal.</p>",
        ".gap { margin-block: 2em 1em; "
        "padding-block-end: .75em; }")
    assert spacing(book) == [
        ("Um.", "p", "3em", "2em", "1em", "0.5em"),
        ("Dois.", "p", "2em", "1em", "", "0.75em"),
        ("Título", "h2", "2.5em", "", "", ""),
        ("Normal.", "p", "", "", "", ""),
    ]
    html = _block_html(book.chapters[0].blocks[0],
                       _segments_html(
                           book.chapters[0].blocks[0].segments))
    assert html == (
        '<p style="margin-top:3em;margin-bottom:2em;'
        'padding-top:1em;padding-bottom:0.5em">Um.</p>')


def test_shorthands_expand_beside_the_inline_inset():
    book = linked(
        '<p style="margin: 2em 1em">Dois valores.</p>'
        '<p style="margin: 1em 2em 3em">Três valores.</p>'
        '<p style="padding: .5em 1em 1.5em 2em">'
        "Quatro valores.</p>"
        '<p style="margin-top: 5em; margin: 1em 0">'
        "Shorthand depois.</p>"
        '<p style="margin: 1em 0; margin-top: 5em">'
        "Longhand depois.</p>"
        '<p style="margin-block-start: 4em; '
        'margin-top: 1em">Físico depois.</p>'
        '<p style="margin-top: 1em; '
        'margin-block-start: 4em">Lógico depois.</p>', "")
    assert spacing(book) == [
        ("Dois valores.", "p", "2em", "2em", "", ""),
        ("Três valores.", "p", "1em", "3em", "", ""),
        ("Quatro valores.", "p", "", "", "0.5em", "1.5em"),
        ("Shorthand depois.", "p", "1em", "1em", "", ""),
        ("Longhand depois.", "p", "5em", "1em", "", ""),
        ("Físico depois.", "p", "1em", "", "", ""),
        ("Lógico depois.", "p", "4em", "", "", ""),
    ]
    # The same shorthand still states the inline inset:
    # one expansion, both readings.
    assert [block.inset for block in book.chapters[0].blocks] == [
        "both", "both", "both", "", "", "", ""]


def test_container_first_and_last_only():
    book = linked(
        '<div class="section"><p>Primeiro.</p>'
        '<p style="margin-top: 5em">Meio.</p>'
        "<p>Último.</p></div>"
        '<ul class="list"><li>Item um</li>'
        "<li>Item dois</li></ul>"
        "<p>Depois.</p>",
        "body { margin-top: 1.5em; }"
        ".section { margin: 4em 0; padding-block: 1em; }"
        ".list { margin-bottom: 3em; }")
    # The body's top margin and the section's land on
    # the first block only (the larger stands), the
    # section's bottom on its last, the list's bottom
    # on its last item; the middle block keeps only its
    # own stated margin.
    assert spacing(book) == [
        ("Primeiro.", "p", "4em", "", "1em", ""),
        ("Meio.", "p", "5em", "", "", ""),
        ("Último.", "p", "", "4em", "", "1em"),
        ("Item um", "li", "", "", "", ""),
        ("Item dois", "li", "", "3em", "", ""),
        ("Depois.", "p", "", "", "", ""),
    ]
    assert _align_attr(book.chapters[0].blocks[3]) == ""


def test_container_combine_collapse_and_padding_sum():
    book = linked(
        '<div style="margin-top: 2em; padding-top: 1em; '
        'margin-bottom: 2em; padding-bottom: 1em">'
        '<p style="margin-top: 3em; padding-top: .5em; '
        'margin-bottom: 1em; padding-bottom: .5em">'
        "Só.</p></div>", "")
    # Adjoining margins collapse to the larger; padding
    # on both boxes stands, so it sums.
    assert spacing(book) == [
        ("Só.", "p", "3em", "2em", "1.5em", "1.5em")]


def test_cascade_and_resets():
    book = linked(
        '<p class="x" style="margin-top: 0">Um.</p>'
        '<p class="y" style="margin-top: 0">Dois.</p>'
        '<p class="y" style="margin-top: 0 !important">'
        "Três.</p>"
        '<p class="z" style="padding-top: initial">'
        "Quatro.</p>"
        '<p class="w" style="margin-bottom: auto">'
        "Cinco.</p>"
        '<p class="v" style="margin-top: unset">Seis.</p>'
        '<div style="margin-top: 3em">'
        '<p style="margin-top: inherit">Sete.</p>'
        "<p>Oito.</p></div>",
        ".x { margin-top: 3em; }"
        ".y { margin-top: 3em !important; }"
        ".z { padding-top: 2em; }"
        ".w { margin-bottom: 2em; }"
        ".v { margin-top: 3em; }")
    # A stated zero/auto/initial/unset wins its cascade
    # and resets the side to the reader's own spacing
    # (Um, Quatro, Cinco, Seis); sheet !important beats
    # a normal inline reset (Dois), inline !important
    # beats everything (Três); inherit on the first
    # block takes the container's stamped margin (Sete)
    # and does not space the block after it (Oito).
    assert spacing(book) == [
        ("Um.", "p", "", "", "", ""),
        ("Dois.", "p", "3em", "", "", ""),
        ("Três.", "p", "", "", "", ""),
        ("Quatro.", "p", "", "", "", ""),
        ("Cinco.", "p", "", "", "", ""),
        ("Seis.", "p", "", "", "", ""),
        ("Sete.", "p", "3em", "", "", ""),
        ("Oito.", "p", "", "", "", ""),
    ]


def test_canonical_lengths_and_clamps():
    assert normalize_margin_top("48px") == "3em"
    assert normalize_margin_top("2.50EM") == "2.5em"
    assert normalize_margin_top("999em") == "6em"
    assert normalize_margin_top("50%") == "20%"
    assert normalize_margin_top("0") == ""
    assert normalize_margin_top("auto") == ""
    assert normalize_margin_bottom("1in") == "6em"
    assert normalize_padding_top("999em") == "4em"
    assert normalize_padding_top("50%") == "15%"
    assert normalize_padding_top("0%") == ""
    assert normalize_padding_bottom("12pt") == "1em"
    book = linked(
        '<p style="margin-top: 20em; padding-top: 20em">'
        "Exagerado.</p>", "")
    assert spacing(book) == [
        ("Exagerado.", "p", "6em", "", "4em", "")]


def test_hostile_and_unread_values():
    book = linked(
        '<p class="x" style="margin-top: -3em">Um.</p>'
        '<p style="padding-top: -1em">Dois.</p>'
        '<p style="margin-top: calc(2em)">Três.</p>'
        '<p style="margin-top: var(--gap)">Quatro.</p>'
        '<p style="padding-top: url(https://example.invalid/x)">'
        "Cinco.</p>"
        '<p style="margin-top: 20vh">Seis.</p>'
        '<p style="margin-top: 3">Sete.</p>'
        '<p style="padding-top: auto">Oito.</p>'
        '<p style="margin: 1em bogus">Nove.</p>'
        '<p style="margin-top: 2em; '
        'background: url(https://example.invalid/x)">'
        "Dez.</p>"
        '<p>a <span style="margin-top: 2em">inline</span> '
        "fim.</p>",
        ".x { margin-top: 4em; }")
    # A negative margin states no pull-up: it resets
    # its side, beating the stylesheet gap (Um). A
    # negative/auto padding, functional, viewport, and
    # unitless values state nothing, and a shorthand
    # with an invalid component states nothing whole
    # (Dois–Nove); the valid declaration beside a
    # hostile one counts (Dez); a margin on an inline
    # element states nothing.
    assert spacing(book) == [
        ("Um.", "p", "", "", "", ""),
        ("Dois.", "p", "", "", "", ""),
        ("Três.", "p", "", "", "", ""),
        ("Quatro.", "p", "", "", "", ""),
        ("Cinco.", "p", "", "", "", ""),
        ("Seis.", "p", "", "", "", ""),
        ("Sete.", "p", "", "", "", ""),
        ("Oito.", "p", "", "", "", ""),
        ("Nove.", "p", "", "", "", ""),
        ("Dez.", "p", "2em", "", "", ""),
        ("a inline fim.", "p", "", "", "", ""),
    ]
    html = _block_html(book.chapters[0].blocks[9],
                       _segments_html(
                           book.chapters[0].blocks[9].segments))
    assert "example.invalid" not in html and "url(" not in html


def test_spacing_inside_a_table_is_not_read():
    book = linked(
        '<table style="margin-top: 3em">'
        '<caption style="margin-top: 2em">Legenda</caption>'
        '<tr><td><p style="margin-top: 2em">célula</p>'
        "</td></tr></table>"
        '<p style="margin-top: 2em">Depois.</p>', "")
    assert [(str(block), block.margin_top)
            for block in book.chapters[0].blocks] == [
        ("Legenda", ""), ("célula", ""), ("Depois.", "2em")]


def test_details_and_figure_edge_blocks():
    book = linked(
        '<details style="margin-top: 2em; '
        'margin-bottom: 3em">'
        "<summary>Resumo</summary><p>Conteúdo.</p></details>"
        '<figure style="padding-block: 1em"><p>Figura.</p>'
        "<figcaption>Legenda.</figcaption></figure>", "")
    details, figure = book.chapters[0].blocks
    # The section's top margin lands before its label,
    # its bottom after its content; the figure's
    # padding inside its first and last blocks.
    assert [(str(block), block.margin_top,
             block.margin_bottom)
            for block in details.summary_blocks
            + details.blocks] == [
        ("Resumo", "2em", ""), ("Conteúdo.", "", "3em")]
    assert [(str(block), block.padding_top,
             block.padding_bottom)
            for block in figure.ordered_blocks] == [
        ("Figura.", "1em", ""), ("Legenda.", "", "1em")]


def test_html_fallback():
    html = (
        "<html><head><title>Capítulo</title>"
        "<style>.gap { margin-block: 2em 1em; }</style>"
        '</head><body style="margin-top: 1.5em">'
        '<p class="gap">Com gap html.'
        '<div style="margin: 4em 0; padding-block: 1em">'
        "<p>Dentro um.<p>Dentro dois.</div>"
        '<ul style="margin-bottom: 3em"><li>Item um'
        "<li>Item dois</ul>"
        "<p>Normal html."
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", html)]))
    # The body's top margin lands on the first block
    # only, collapsed with its own larger one; the
    # container's edges and the list's bottom land as
    # in the XML path, unclosed tags and all.
    assert spacing(book) == [
        ("Com gap html.", "p", "2em", "1em", "", ""),
        ("Dentro um.", "p", "4em", "", "1em", ""),
        ("Dentro dois.", "p", "", "4em", "", "1em"),
        ("Item um", "li", "", "", "", ""),
        ("Item dois", "li", "", "3em", "", ""),
        ("Normal html.", "p", "", "", "", ""),
    ]


def test_plain_text_unchanged_and_reader_recheck():
    styled = linked(
        '<p style="margin-top: 3em">O vão guardado.</p>', "")
    plain = extract_epub_text(make_book([(
        "c1", "cap1.xhtml",
        chapter("Capítulo", "<p>O vão guardado.</p>"))]))
    assert styled.chapters[0].paragraphs == \
        plain.chapters[0].paragraphs == ["O vão guardado."]
    assert _vertical_spacing_declarations(SimpleNamespace(
        margin_top="3em}body{display:none")) == []
    assert _vertical_spacing_declarations(SimpleNamespace(
        margin_top="999em", padding_bottom="999em")) == [
            "margin-top:6em", "padding-bottom:4em"]
    assert _vertical_spacing_declarations(SimpleNamespace(
        margin_top="auto", margin_bottom="inherit",
        padding_top="0em", padding_bottom="-1em")) == []
    assert _vertical_spacing_declarations(SimpleNamespace(
        margin_top=3)) == []
    forged = EpubParagraph(
        "Texto.", margin_top="999em", padding_top="-1em")
    assert (forged.margin_top, forged.padding_top) == (
        "6em", "")
