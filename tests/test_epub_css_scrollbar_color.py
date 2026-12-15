"""EPUB CSS scrollbar-color: the thumb and
track colours a book asks of a scrolling panel
(``.panel { scrollbar-color: red blue; }``)
used to flatten to the reader's plain column;
the panel's overflow and scrollbar width rode,
its scrollbar colours did not. The reader now
reads ``scrollbar-color`` from inline styles
and stylesheets under the same cascade as the
scrollbar width, reduced to two canonical
colours (allowlisted named, ``transparent``,
``currentcolor``, or lowercase ``#rrggbb``),
and no CSS text reaches the page. ``auto`` is
the initial value and rides as the reset it
is; one or three colours, functional/system
colours, alpha hex, and ``revert`` take no
part in the cascade. The property inherits in
a browser; here a container's pair is stamped
on each text block inside it, nearest stated
pair winning whole, and colours on the page
frame, an inline element, an image, a table,
or a cell state nothing. Plain text and
search never see it, and the print
stylesheet's reset still wins.
"""

from types import SimpleNamespace

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import (
    EpubParagraph, normalize_scrollbar_color)
from cypherlibrary.reader import (
    _STYLE, _block_html,
    _scrollbar_color_declarations,
    _segments_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def colors(found):
    return [(str(block), block.scrollbar_color)
            for block in found]


def test_inline_and_stylesheet_scrollbar_color():
    book = linked(
        '<div style="overflow: auto">'
        '<p class="panel">painel colorido</p>'
        '<p style="scrollbar-color: #abc transparent">'
        "trilha vazia</p>"
        "<p>prosa comum</p></div>",
        ".panel { scrollbar-color: red blue; }")
    found = book.chapters[0].blocks
    assert colors(found) == [
        ("painel colorido", "red blue"),
        ("trilha vazia", "#aabbcc transparent"),
        ("prosa comum", ""),
    ]
    assert found[0].overflow == "auto"
    html = _block_html(found[0], _segments_html(found[0].segments))
    assert "scrollbar-color:red blue" in html


def test_values_ride_canonically_and_resets_alone():
    found = blocks(
        '<p style="scrollbar-color: RED #A1B2C3">'
        "maiúsculas</p>"
        '<p style="scrollbar-color: currentcolor blue">'
        "atual</p>"
        '<p style="scrollbar-color: auto">comum</p>'
        '<p style="scrollbar-color: initial">inicial</p>'
        '<p style="scrollbar-color: unset">desfeito</p>')
    assert colors(found) == [
        ("maiúsculas", "red #a1b2c3"),
        ("atual", "currentcolor blue"),
        ("comum", ""),
        ("inicial", ""),
        ("desfeito", ""),
    ]


def test_invalid_values_take_no_part_in_cascade():
    found = blocks(
        '<p style="scrollbar-color: red">uma só</p>'
        '<p style="scrollbar-color: red blue green">'
        "três</p>"
        '<p style="scrollbar-color: rgb(1,2,3) blue">'
        "funcional</p>"
        '<p style="scrollbar-color: #abcd blue">alfa</p>'
        '<p style="scrollbar-color: red blue; '
        'scrollbar-color: var(--x)">válida fica</p>'
        '<p style="scrollbar-color: revert">reverte</p>')
    assert colors(found) == [
        ("uma só", ""),
        ("três", ""),
        ("funcional", ""),
        ("alfa", ""),
        ("válida fica", "red blue"),
        ("reverte", ""),
    ]


def test_cascade_specificity_order_and_important():
    book = linked(
        '<p class="a b">ordem</p>'
        '<p class="a" style="scrollbar-color: green gold">'
        "inline</p>"
        '<p class="imp" style="scrollbar-color: green gold">'
        "importante</p>"
        '<p class="imp" '
        'style="scrollbar-color: green gold !important">'
        "inline importante</p>",
        ".a { scrollbar-color: red blue; }"
        ".b { scrollbar-color: black white; }"
        ".imp { scrollbar-color: red blue !important; }")
    assert colors(book.chapters[0].blocks) == [
        ("ordem", "black white"),
        ("inline", "green gold"),
        ("importante", "red blue"),
        ("inline importante", "green gold"),
    ]


def test_reset_wins_its_cascade():
    book = linked(
        '<p class="panel" style="scrollbar-color: auto">'
        "reset inline</p>"
        '<p class="panel reset">reset folha</p>',
        ".panel { scrollbar-color: red blue; }"
        ".reset { scrollbar-color: initial; }")
    assert colors(book.chapters[0].blocks) == [
        ("reset inline", ""),
        ("reset folha", ""),
    ]


def test_container_stamps_and_nearest_wins():
    found = blocks(
        '<div style="scrollbar-color: red blue">'
        "<p>dentro</p>"
        '<p style="scrollbar-color: inherit">herda</p>'
        '<div style="scrollbar-color: black white">'
        "<p>aninhado</p></div>"
        '<p style="scrollbar-color: green gold">'
        "próprio</p></div>"
        "<p>fora</p>")
    assert colors(found) == [
        ("dentro", "red blue"),
        ("herda", "red blue"),
        ("aninhado", "black white"),
        ("próprio", "green gold"),
        ("fora", ""),
    ]


def test_inline_image_table_and_cell_state_nothing():
    found = blocks(
        '<p>antes <span style="scrollbar-color: red blue">'
        "trecho</span> depois</p>"
        "<table><tr>"
        '<td style="scrollbar-color: red blue">célula</td>'
        "</tr></table>")
    assert all(not block.scrollbar_color for block in found)


def test_page_frame_states_nothing():
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml">'
        "<head><title>Capítulo</title></head>"
        '<body style="scrollbar-color: red blue">'
        "<p>prosa</p>"
        '<p style="scrollbar-color: green gold">quadro</p>'
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", xhtml)]))
    assert colors(book.chapters[0].blocks) == [
        ("prosa", ""),
        ("quadro", "green gold"),
    ]


def test_reader_revalidates_a_forged_block_value():
    assert normalize_scrollbar_color("red #abc") == "red #aabbcc"
    assert normalize_scrollbar_color(" RED  BLUE ") == "red blue"
    assert normalize_scrollbar_color("auto") == ""
    assert normalize_scrollbar_color("red") == ""
    assert normalize_scrollbar_color("red blue green") == ""
    assert normalize_scrollbar_color("initial blue") == ""
    assert normalize_scrollbar_color("url(x) blue") == ""
    assert normalize_scrollbar_color(None) == ""
    assert _scrollbar_color_declarations(
        EpubParagraph(
            "x", scrollbar_color="red blue")) == [
                "scrollbar-color:red blue"]
    assert _scrollbar_color_declarations(
        EpubParagraph("x")) == []
    forged = SimpleNamespace(
        scrollbar_color="red blue; } body { display:none")
    assert _scrollbar_color_declarations(forged) == []
    forged = SimpleNamespace(scrollbar_color="RED BLUE")
    assert _scrollbar_color_declarations(forged) == [
        "scrollbar-color:red blue"]
    forged = SimpleNamespace(scrollbar_color="auto")
    assert _scrollbar_color_declarations(forged) == []
    print_block = _STYLE.split("@media print{", 1)[1]
    assert "scrollbar-color:auto!important" in print_block


def test_plain_text_and_search_are_unchanged():
    found = blocks(
        '<p style="scrollbar-color: red blue">'
        "palavra procurada</p>")
    assert [str(block) for block in found] == [
        "palavra procurada"]
    assert found[0].scrollbar_color == "red blue"


def test_html_fallback_reads_it_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        "<style>.panel { scrollbar-color: "
        "red blue; }"
        "</style>"
        "</head><body>"
        '<p class="panel">quadro solto'
        '<div style="scrollbar-color:black white"><p>dentro'
        '<p style="scrollbar-color:inherit">'
        "herda</div>"
        '<div style="scrollbar-color:auto">'
        '<ul style="scrollbar-color:green gold">'
        "<li>item aninhado</ul></div>"
        '<ul style="scrollbar-color:red blue">'
        "<li>item solto"
        "<li>outro item</ul>"
        "<p>fora</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block),
             block.scrollbar_color)
            for block in book.chapters[0].blocks] == [
        ("p", "quadro solto", "red blue"),
        ("p", "dentro", "black white"),
        ("p", "herda", "black white"),
        ("li", "item aninhado", "green gold"),
        ("li", "item solto", "red blue"),
        ("li", "outro item", "red blue"),
        ("p", "fora", ""),
    ]


def test_width_and_color_ride_together():
    found = blocks(
        '<p style="overflow:auto; scrollbar-width:thin; '
        'scrollbar-color:red blue">painel</p>')
    assert found[0].scrollbar_width == "thin"
    assert found[0].scrollbar_color == "red blue"
    html = _block_html(found[0], _segments_html(found[0].segments))
    assert "scrollbar-width:thin" in html
    assert "scrollbar-color:red blue" in html
