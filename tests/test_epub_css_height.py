"""EPUB CSS height/max-height/min-height: the exact height
a book sets a sidebar or title block to, the most height a
boxed panel asks for, and the least height a panel asks
for, flattened to the block's words alone. The reader now
reads all three from inline styles and the chapter's
stylesheets under the same cascade as ``width``, each
reduced to one bounded canonical length in em or one
bounded percentage — clamped so a hostile book cannot
squeeze a block to a sliver or force a screenful of blank
space — and no CSS text reaches the page. None of them
inherits, and the reader has no container box, so a
container's constraint is stamped on each text block
inside it, combined with the block's own (the tighter
maximum, the larger minimum, the narrower stated height);
a stated ``none``/``auto``/``initial``/``unset`` inside a
constrained container does not free the block from it, as
in a browser, and ``inherit`` takes the enclosing
constraint the same way. The reader shows a stated exact
height as a floor the block may grow past, capped at part
of the viewport, and a stated maximum capped likewise
with scrolling inside it, so words are never clipped or
spilled over what follows. A height on an inline element,
an image, a scene break, or inside a table is not read,
and the plain text and search never see it.
"""

from types import SimpleNamespace

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import (
    EpubParagraph, normalize_height, normalize_max_height,
    normalize_min_height)
from cypherlibrary.reader import (
    _align_attr, _block_html, _height_declarations,
    _segments_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def heights(book):
    return [(str(block), block.kind, block.height,
             block.max_height, block.min_height)
            for block in book.chapters[0].blocks]


def test_inline_and_stylesheet_blocks():
    book = linked(
        '<p class="panel">Painel.</p>'
        '<h2 style="height: 6em">Título alto</h2>'
        '<blockquote style="max-height: 50%">'
        "<p>Citação.</p></blockquote>"
        '<p style="min-height: 8em">Assinatura.</p>'
        "<p>Normal.</p>",
        ".panel { height: 12em; }")
    assert heights(book) == [
        ("Painel.", "p", "12em", "", ""),
        ("Título alto", "h2", "6em", "", ""),
        ("Citação.", "blockquote", "", "50%", ""),
        ("Assinatura.", "p", "", "", "8em"),
        ("Normal.", "p", "", "", ""),
    ]
    html = _block_html(book.chapters[0].blocks[0],
                       _segments_html(
                           book.chapters[0].blocks[0].segments))
    # A stated exact height is a floor the block may grow
    # past, capped at part of the viewport, so its words
    # are never clipped or spilled over what follows.
    assert html == (
        '<p style="min-height:min(12em,60vh)">Painel.</p>')


def test_container_list_and_body():
    book = linked(
        '<div class="side"><p>Dentro.</p>'
        '<p class="tall">Alto dentro.</p>'
        '<p class="short">Baixo dentro.</p></div>'
        '<ul class="list"><li>Item um</li>'
        "<li>Item dois</li></ul>"
        "<p>Depois.</p>",
        "body { height: 30em; }"
        ".side { height: 20em; }"
        ".tall { height: 36em; }"
        ".short { height: 10em; }"
        ".list { height: 18em; }")
    # The body's height sizes every block, a container's
    # the blocks inside it; a block's own taller height
    # does not grow it past either, a shorter own height
    # stands, and a list's height rides its items.
    assert heights(book) == [
        ("Dentro.", "p", "20em", "", ""),
        ("Alto dentro.", "p", "20em", "", ""),
        ("Baixo dentro.", "p", "10em", "", ""),
        ("Item um", "li", "18em", "", ""),
        ("Item dois", "li", "18em", "", ""),
        ("Depois.", "p", "30em", "", ""),
    ]
    assert _align_attr(book.chapters[0].blocks[3]) == (
        ' style="min-height:min(18em,60vh)"')
    # A container's maximum and minimum combine with the
    # block's own the same way: the tighter maximum and
    # the larger minimum stand.
    book = linked(
        '<div style="max-height: 18em; min-height: 8em">'
        '<p style="max-height: 30em; min-height: 4em">'
        "Um.</p>"
        '<p style="max-height: 10em; min-height: 12em">'
        "Dois.</p></div>", "")
    assert heights(book) == [
        ("Um.", "p", "", "18em", "8em"),
        ("Dois.", "p", "", "10em", "12em"),
    ]


def test_cascade_and_resets():
    book = linked(
        '<p class="x" style="height: auto">Um.</p>'
        '<p class="y" style="height: auto">Dois.</p>'
        '<p class="y" style="height: auto !important">'
        "Três.</p>"
        '<p class="z" style="max-height: none">'
        "Quatro.</p>"
        '<p class="w" style="min-height: 0">Cinco.</p>'
        '<div style="height: 16em">'
        '<p style="height: auto">Seis.</p>'
        '<p style="height: inherit">Sete.</p>'
        '<p style="height: initial">Oito.</p>'
        '<p style="height: unset">Nove.</p></div>',
        ".x { height: 12em; }"
        ".y { height: 12em !important; }"
        ".z { max-height: 20em; }"
        ".w { min-height: 9em; }")
    # Inline auto beats the normal rule (Um); sheet
    # !important beats a normal inline (Dois); inline
    # !important beats everything (Três); a stated none
    # and a stated zero reset their own property (Quatro,
    # Cinco); inside a sized container, auto/initial/
    # unset do not free the block from it and inherit
    # takes its height (Seis–Nove).
    assert heights(book) == [
        ("Um.", "p", "", "", ""),
        ("Dois.", "p", "12em", "", ""),
        ("Três.", "p", "", "", ""),
        ("Quatro.", "p", "", "", ""),
        ("Cinco.", "p", "", "", ""),
        ("Seis.", "p", "16em", "", ""),
        ("Sete.", "p", "16em", "", ""),
        ("Oito.", "p", "16em", "", ""),
        ("Nove.", "p", "16em", "", ""),
    ]


def test_height_beside_max_and_min():
    book = linked(
        '<p style="height: 12em; max-height: 20em; '
        'min-height: 6em">Medido.</p>', "")
    block = book.chapters[0].blocks[0]
    assert (block.height, block.max_height,
            block.min_height) == ("12em", "20em", "6em")
    # All three ride the block; the larger floor stands,
    # the maximum caps the panel at most of the viewport,
    # and words past it scroll inside instead of spilling.
    assert _height_declarations(block) == [
        "min-height:min(max(6em,12em),60vh)",
        "max-height:min(20em,80vh)", "overflow:auto"]


def test_canonical_lengths_and_clamps():
    assert normalize_height("192px") == "12em"
    assert normalize_height("5cm") == "11.81em"
    assert normalize_height("24ch") == "12em"
    assert normalize_height(" 12.50EM ") == "12.5em"
    assert normalize_height("1em") == "2em"
    assert normalize_height("0") == "2em"
    assert normalize_height("999em") == "40em"
    assert normalize_height("1%") == "10%"
    assert normalize_height("200%") == "100%"
    assert normalize_height("auto") == ""
    assert normalize_max_height("1em") == "6em"
    assert normalize_max_height("999em") == "80em"
    assert normalize_max_height("1%") == "15%"
    assert normalize_max_height("none") == ""
    assert normalize_min_height("999em") == "24em"
    assert normalize_min_height("0") == ""
    assert normalize_min_height("0%") == ""
    book = linked('<p style="height: 1em">Apertado.</p>', "")
    assert heights(book) == [("Apertado.", "p", "2em", "", "")]


def test_hostile_and_unread_values():
    book = linked(
        '<p style="height: -5em">Um.</p>'
        '<p style="height: calc(100% - 2em)">Dois.</p>'
        '<p style="height: var(--altura)">Três.</p>'
        '<p style="height: url(https://example.invalid/x)">'
        "Quatro.</p>"
        '<p style="height: 90vh">Cinco.</p>'
        '<p style="height: fit-content">Seis.</p>'
        '<p style="height: 12">Sete.</p>'
        '<p style="height: none">Oito.</p>'
        '<p style="inline-size: 12em">Nove.</p>'
        '<p style="height: 11em; '
        'background: url(https://example.invalid/x)">'
        "Dez.</p>"
        '<p>a <span style="height: 6em">inline</span> '
        "fim.</p>", "")
    # Negative, functional, viewport, intrinsic, unitless,
    # and none state nothing (the logical ``inline-size``
    # spelling states a width, not a height); the
    # valid declaration beside a hostile one counts (Dez);
    # a height on an inline element states nothing.
    assert heights(book) == [
        ("Um.", "p", "", "", ""), ("Dois.", "p", "", "", ""),
        ("Três.", "p", "", "", ""), ("Quatro.", "p", "", "", ""),
        ("Cinco.", "p", "", "", ""), ("Seis.", "p", "", "", ""),
        ("Sete.", "p", "", "", ""), ("Oito.", "p", "", "", ""),
        ("Nove.", "p", "", "", ""),
        ("Dez.", "p", "11em", "", ""),
        ("a inline fim.", "p", "", "", ""),
    ]
    html = _block_html(book.chapters[0].blocks[9],
                       _segments_html(
                           book.chapters[0].blocks[9].segments))
    assert "example.invalid" not in html and "url(" not in html


def test_height_inside_a_table_is_not_read():
    book = linked(
        '<table style="height: 10em">'
        '<caption style="height: 6em">Legenda</caption>'
        '<tr><td><p style="height: 5em">célula</p>'
        "</td></tr></table>"
        '<p style="height: 11em">Depois.</p>', "")
    assert [(str(block), block.height)
            for block in book.chapters[0].blocks] == [
        ("Legenda", ""), ("célula", ""), ("Depois.", "11em")]


def test_details_and_figure_inner_blocks():
    book = linked(
        '<details style="height: 14em">'
        "<summary>Resumo</summary><p>Conteúdo.</p></details>"
        '<figure style="max-height: 18em"><p>Figura.</p>'
        "<figcaption>Legenda.</figcaption></figure>", "")
    details, figure = book.chapters[0].blocks
    assert [(str(block), block.height)
            for block in details.summary_blocks
            + details.blocks] == [
        ("Resumo", "14em"), ("Conteúdo.", "14em")]
    assert [(str(block), block.max_height)
            for block in figure.ordered_blocks] == [
        ("Figura.", "18em"), ("Legenda.", "18em")]


def test_html_fallback():
    html = (
        "<html><head><title>Capítulo</title>"
        "<style>.panel { height: 12em; }</style></head>"
        '<body style="max-height: 28em">'
        '<p class="panel">Painel html.</p>'
        '<div style="height: 16em"><p>Dentro html.</p></div>'
        '<ul style="min-height: 7em"><li>Item html</li></ul>'
        "<p>Normal html.</p>"
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", html)]))
    assert heights(book) == [
        ("Painel html.", "p", "12em", "28em", ""),
        ("Dentro html.", "p", "16em", "28em", ""),
        ("Item html", "li", "", "28em", "7em"),
        ("Normal html.", "p", "", "28em", ""),
    ]


def test_plain_text_unchanged_and_reader_recheck():
    styled = linked(
        '<p style="height: 12em">O painel guardado.</p>', "")
    plain = extract_epub_text(make_book([(
        "c1", "cap1.xhtml",
        chapter("Capítulo", "<p>O painel guardado.</p>"))]))
    assert styled.chapters[0].paragraphs == \
        plain.chapters[0].paragraphs == ["O painel guardado."]
    assert _height_declarations(SimpleNamespace(
        height="12em}body{display:none")) == []
    assert _height_declarations(SimpleNamespace(
        height="999em")) == ["min-height:min(40em,60vh)"]
    assert _height_declarations(SimpleNamespace(
        max_height="999em")) == [
            "max-height:min(80em,80vh)", "overflow:auto"]
    assert _height_declarations(SimpleNamespace(
        min_height="999em")) == ["min-height:min(24em,60vh)"]
    assert _height_declarations(SimpleNamespace(
        height="auto", max_height="none",
        min_height="0em")) == []
    assert _height_declarations(SimpleNamespace(
        height=12)) == []
    forged = EpubParagraph(
        "Texto.", height="1em", max_height="1em",
        min_height="999em")
    assert (forged.height, forged.max_height,
            forged.min_height) == ("2em", "6em", "24em")
