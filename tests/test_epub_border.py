"""EPUB CSS block border: a sidebar, warning box, or pull
quote set apart by a rule by class
(``.sidebar { border: 1px solid #999; }``), or a quotation
ruled down one side, used to flatten into the prose in the
reader. The reader now reads a stated ``border`` (and its
side/component longhands) from inline styles and the
chapter's stylesheets under the same cascade as
``text-align``, reduced to one bit: whether a rule that
would show is stated. The stated width, style, color, and
side are never kept, shown as one fixed border. A stated
``none``/``hidden`` style, zero width, or transparent
color is stated, not absent, so it overrides a stylesheet
border; a shorthand resets the components it does not
state. A border does not inherit, but a container's box
encloses everything inside it, so a block carries its
containers' border and a stated ``border: none`` inside a
bordered container does not remove the container's rule.
The html/body page frame, an inline element's, a table's,
or a cell's border, images, ``var()``, and an
unrecognized token are not read, and no CSS text reaches
the page. The corner radii beside the border are read on
their own (see ``tests/test_epub_css_border_radius.py``):
a radius alone states no border."""

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import EpubParagraph
from cypherlibrary.reader import (
    _block_html, _bordered_declarations, _segments_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def bordered(found):
    return [(str(block), block.bordered) for block in found]


def test_inline_and_stylesheet_border_shown_not_kept():
    book = linked(
        '<p class="sidebar">quadro lateral</p>'
        '<p style="border-left: 3px solid #999">citação</p>'
        '<p style="border-style: dashed">tracejado</p>'
        "<p>prosa comum</p>",
        ".sidebar { border: 1px solid #999999; }")
    found = book.chapters[0].blocks
    assert bordered(found) == [
        ("quadro lateral", True),
        ("citação", True),
        ("tracejado", True),
        ("prosa comum", False),
    ]
    html = _block_html(found[0], _segments_html(found[0].segments))
    assert html == (
        '<p style="border:1px solid #b8a888;'
        'padding:.5rem .75rem">quadro lateral</p>')
    # The book's stated border never reaches the page.
    assert "999999" not in html and "3px" not in html


def test_container_border_encloses_blocks_inside_it():
    found = blocks(
        '<div style="border: 1px solid #999"><p>dentro um</p>'
        '<p style="border: none">sem borda própria</p></div>'
        "<p>fora</p>")
    assert bordered(found) == [
        ("dentro um", True),
        # A stated none removes only its own rule, not the
        # container's box around it, as in a browser.
        ("sem borda própria", True),
        ("fora", False),
    ]


def test_shorthand_resets_and_longhands_win_their_side():
    found = blocks(
        '<p style="border: 1px">só largura</p>'
        '<p style="border: solid">só estilo</p>'
        '<p style="border: 1px solid; border-style: none">'
        "desligado</p>"
        '<p style="border-style: none; '
        'border-top: 2px dotted red">topo</p>'
        '<p style="border-width: 0; border-style: solid">'
        "largura zero</p>"
        '<p style="border: 1px solid transparent">'
        "transparente</p>"
        '<p style="border-color: red">só cor</p>')
    assert bordered(found) == [
        # A shorthand stating no style resets it to none.
        ("só largura", False),
        ("só estilo", True),
        ("desligado", False),
        ("topo", True),
        ("largura zero", False),
        ("transparente", False),
        # Color alone states no style, so nothing shows.
        ("só cor", False),
    ]


def test_plain_borders_and_cascade():
    book = linked(
        '<p class="x" style="border: none">um</p>'
        '<p class="y" style="border: none">dois</p>'
        '<p class="y" style="border: none !important">três</p>'
        '<p style="border: 0 solid #999">zero</p>'
        '<p style="border-style: hidden">oculto</p>',
        ".x { border: 1px solid #999; }"
        ".y { border: 1px solid #999 !important; }")
    assert bordered(book.chapters[0].blocks) == [
        # A stated none overrides the stylesheet border.
        ("um", False),
        # A stylesheet !important beats a normal inline none;
        # an inline !important beats everything.
        ("dois", True),
        ("três", False),
        ("zero", False),
        ("oculto", False),
    ]


def test_unread_values_and_places():
    found = blocks(
        '<p style="border: var(--rule)">variável</p>'
        '<p style="border: 1px bogus">desconhecido</p>'
        '<p style="border-radius: 8px">canto</p>'
        '<p>antes <span style="border: 1px solid #999">meio'
        "</span> depois</p>"
        '<table style="border: 1px solid #999"><tr>'
        '<td style="border: 1px solid #999">célula</td>'
        "</tr></table>")
    assert bordered(found) == [
        ("variável", False),
        ("desconhecido", False),
        ("canto", False),
        # A border on an inline element, a table, or a cell
        # is not read.
        ("antes meio depois", False),
        ("célula", False),
    ]


def test_page_frame_is_not_read():
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'style="border: 1px solid #999"><head>'
        "<title>Capítulo</title></head>"
        '<body style="border: 2px solid #888"><p>prosa</p>'
        '<p style="border: 1px solid #777">quadro</p>'
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", xhtml)]))
    assert bordered(book.chapters[0].blocks) == [
        # The page's own frame is the reader's to choose.
        ("prosa", False),
        ("quadro", True),
    ]


def test_list_items_carry_the_list_border():
    book = linked(
        '<ul class="box"><li>item um</li><li>item dois</li></ul>'
        "<p>fora</p>",
        ".box { border: 1px solid #999; }")
    found = book.chapters[0].blocks
    assert [(block.kind, str(block), block.bordered)
            for block in found] == [
        ("li", "item um", True),
        ("li", "item dois", True),
        ("p", "fora", False),
    ]
    assert _bordered_declarations(found[0]) == [
        "border:1px solid #b8a888", "padding:.5rem .75rem"]


def test_hand_built_block_border_is_one_bit():
    assert EpubParagraph("x", bordered=True).bordered is True
    assert EpubParagraph("x").bordered is False
    assert _bordered_declarations(EpubParagraph("x")) == []
    # A shaded, bordered panel carries the padding once.
    both = EpubParagraph("x", shaded=True, bordered=True)
    assert _bordered_declarations(both) == [
        "border:1px solid #b8a888"]


def test_html_fallback_reads_border_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        "<style>.box { border: 1px solid #999; }</style>"
        "</head><body>"
        '<p class="box">quadro solto'
        '<div style="border:1px solid #888"><p>dentro'
        "<p>ainda dentro</div>"
        '<ul style="border:1px solid #777"><li>item solto'
        "<li>outro item</ul>"
        "<p>fora</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block), block.bordered)
            for block in book.chapters[0].blocks] == [
        ("p", "quadro solto", True),
        ("p", "dentro", True),
        ("p", "ainda dentro", True),
        ("li", "item solto", True),
        ("li", "outro item", True),
        ("p", "fora", False),
    ]
