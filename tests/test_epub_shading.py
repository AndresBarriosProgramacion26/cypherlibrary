"""EPUB CSS block shading: a sidebar, pull quote, or warning
box set apart by a wash of color by class
(``.sidebar { background: #eee; }``) used to flatten into the
prose in the reader. The reader now reads a stated
``background-color`` — and a color or gradient stated in the
``background`` shorthand, which resets the color in
declaration order — from inline styles and the chapter's
stylesheets under the same cascade as ``text-align``, reduced
to one bit: whether a wash that would show against the page
is stated. The stated color itself is never kept, shown at
one fixed shading. A transparent, near-white, or
almost-no-alpha wash is stated, not absent, so it overrides
a stylesheet shading; shading does not inherit, but a
container's background shows behind everything inside it, so
a block carries its containers' shading and a stated
transparent inside a shaded container does not unshade it.
The html/body page color, an inline element's, a table's, or
a cell's wash, ``background-image`` alone, ``var()``, and an
unrecognized color word are not read, and no CSS text
reaches the page."""

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import EpubParagraph
from cypherlibrary.reader import (
    _block_html, _segments_html, _shaded_declarations)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def shaded(found):
    return [(str(block), block.shaded) for block in found]


def test_inline_and_stylesheet_shading_shown_not_kept():
    book = linked(
        '<p class="sidebar">quadro lateral</p>'
        '<p style="background-color: #dde">nota azul</p>'
        '<p style="background: lightyellow">aviso</p>'
        "<p>prosa comum</p>",
        ".sidebar { background: #eeeeee; }")
    found = book.chapters[0].blocks
    assert shaded(found) == [
        ("quadro lateral", True),
        ("nota azul", True),
        ("aviso", True),
        ("prosa comum", False),
    ]
    html = _block_html(found[0], _segments_html(found[0].segments))
    assert html == (
        '<p style="background:#f0ead8;padding:.5rem .75rem">'
        "quadro lateral</p>")
    # The book's stated colors never reach the page.
    assert "eeeeee" not in html and "dde" not in html


def test_container_shading_shows_behind_blocks_inside_it():
    found = blocks(
        '<div style="background-color: #eee"><p>dentro um</p>'
        '<p style="background-color: transparent">'
        "transparente não apaga</p></div>"
        "<p>fora</p>")
    assert shaded(found) == [
        ("dentro um", True),
        # A stated transparent lets the container's wash
        # show through, as in a browser.
        ("transparente não apaga", True),
        ("fora", False),
    ]


def test_shorthand_resets_in_declaration_order():
    found = blocks(
        '<p style="background-color: #eee; background: none">'
        "resetado</p>"
        '<p style="background: none; background-color: #eee">'
        "depois</p>"
        '<p style="background: url(papel.png) repeat">'
        "só imagem</p>"
        '<p style="background: linear-gradient(#eee, #ccc)">'
        "gradiente</p>"
        '<p style="background: #eee url(papel.png)">'
        "cor e imagem</p>"
        '<p style="background: rgb(238, 238, 238)">rgb</p>')
    assert shaded(found) == [
        ("resetado", False),
        ("depois", True),
        # An image is not read and states no wash.
        ("só imagem", False),
        ("gradiente", True),
        ("cor e imagem", True),
        ("rgb", True),
    ]


def test_plain_washes_and_cascade():
    book = linked(
        '<p class="x" style="background-color: white">um</p>'
        '<p class="y" style="background-color: transparent">'
        "dois</p>"
        '<p class="y" style="background-color: #fff !important">'
        "três</p>"
        '<p style="background-color: rgba(0, 0, 0, 0.05)">'
        "quase nada</p>"
        '<p style="background-color: hsl(40, 80%, 97%)">'
        "quase branco</p>"
        '<p style="background-color: #00000000">alfa zero</p>',
        ".x { background-color: #eee; }"
        ".y { background-color: #eee !important; }")
    assert shaded(book.chapters[0].blocks) == [
        # A stated near-white wash overrides the stylesheet.
        ("um", False),
        # A stylesheet !important beats a normal inline plain;
        # an inline !important beats everything.
        ("dois", True),
        ("três", False),
        ("quase nada", False),
        ("quase branco", False),
        ("alfa zero", False),
    ]


def test_unread_values_and_places():
    found = blocks(
        '<p style="background-color: var(--wash)">variável</p>'
        '<p style="background-color: bogus">desconhecida</p>'
        '<p style="background-image: url(papel.png)">imagem</p>'
        '<p>antes <span style="background-color: #eee">meio'
        "</span> depois</p>"
        '<table style="background-color: #eee"><tr>'
        '<td style="background-color: #eee">célula</td>'
        "</tr></table>")
    assert shaded(found) == [
        ("variável", False),
        ("desconhecida", False),
        ("imagem", False),
        # A wash on an inline element, a table, or a cell
        # is not read.
        ("antes meio depois", False),
        ("célula", False),
    ]


def test_page_color_is_not_read():
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'style="background-color: #eee"><head>'
        "<title>Capítulo</title></head>"
        '<body style="background: #ddd"><p>prosa</p>'
        '<p style="background-color: #ccc">quadro</p>'
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", xhtml)]))
    assert shaded(book.chapters[0].blocks) == [
        # The page's own color is the reader's to choose.
        ("prosa", False),
        ("quadro", True),
    ]


def test_list_items_carry_the_list_shading():
    book = linked(
        '<ul class="box"><li>item um</li><li>item dois</li></ul>'
        "<p>fora</p>",
        ".box { background-color: #eee; }")
    found = book.chapters[0].blocks
    assert [(block.kind, str(block), block.shaded)
            for block in found] == [
        ("li", "item um", True),
        ("li", "item dois", True),
        ("p", "fora", False),
    ]
    assert _shaded_declarations(found[0]) == [
        "background:#f0ead8", "padding:.5rem .75rem"]


def test_hand_built_block_shading_is_one_bit():
    assert EpubParagraph("x", shaded=True).shaded is True
    assert EpubParagraph("x").shaded is False
    assert _shaded_declarations(EpubParagraph("x")) == []


def test_html_fallback_reads_shading_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        "<style>.box { background: #eee; }</style></head><body>"
        '<p class="box">quadro solto'
        '<div style="background-color:#ddd"><p>dentro'
        "<p>ainda dentro</div>"
        '<ul style="background-color:#ccc"><li>item solto'
        "<li>outro item</ul>"
        "<p>fora</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block), block.shaded)
            for block in book.chapters[0].blocks] == [
        ("p", "quadro solto", True),
        ("p", "dentro", True),
        ("p", "ainda dentro", True),
        ("li", "item solto", True),
        ("li", "outro item", True),
        ("p", "fora", False),
    ]
