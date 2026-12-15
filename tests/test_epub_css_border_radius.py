"""EPUB CSS border-radius: the rounded corners a book
gives a boxed aside or callout
(``.callout { border: 1px solid #999;
border-radius: 8px; }``) used to flatten to the
reader's square panel; the border rode, its corners did
not. The reader now reads ``border-radius`` and its
four corner longhands from inline styles and the
chapter's stylesheets under the same cascade as the
border, each corner reduced to one bounded canonical
length in em or one bounded percentage per axis,
clamped so a hostile book cannot round a block into a
pill, and no CSS text reaches the page. The shorthand's
one-to-four values expand to the corners as CSS states
them, the slash form and a longhand's second value
state an elliptical corner's vertical axis, and the
corners cascade on their own in declaration order.
Radius does not inherit, and the reader has no
container box, so a container's radius is stamped on
each text block inside it, as its border is, combined
with the block's own by the rounder corner. A stated
zero, ``initial``, or ``unset`` resets its corners
square, winning its cascade; ``inherit`` takes the
enclosing container's radius where that is stamped,
and neither undoes a rounded container. A negative,
unitless nonzero, functional, or viewport-unit value,
and a radius on the page frame, an inline element, a
table, or a cell, state nothing, and the plain text
and search never see it.
"""

from types import SimpleNamespace

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import (
    EpubParagraph, normalize_border_radius)
from cypherlibrary.reader import (
    _block_html, _border_radius_declarations,
    _segments_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def radii(found):
    return [(str(block), block.border_radius)
            for block in found]


def test_inline_and_stylesheet_radius_rounds_the_panel():
    book = linked(
        '<p class="callout">quadro lateral</p>'
        '<p style="border: 1px solid #999; '
        'border-radius: 8px">citação</p>'
        "<p>prosa comum</p>",
        ".callout { border: 1px solid #999999; "
        "border-radius: 0.75em; }")
    found = book.chapters[0].blocks
    assert radii(found) == [
        ("quadro lateral", "0.75em"),
        # 8px converts as the sibling lengths do.
        ("citação", "0.5em"),
        ("prosa comum", ""),
    ]
    html = _block_html(found[0], _segments_html(found[0].segments))
    assert html == (
        '<p style="border:1px solid #b8a888;'
        'padding:.5rem .75rem;border-radius:0.75em">'
        "quadro lateral</p>")
    # The book's stated radius never reaches the page
    # as written.
    assert "999999" not in html


def test_shorthand_expands_to_the_corners():
    found = blocks(
        '<p style="border-radius: 1em 2em">dois</p>'
        '<p style="border-radius: 1em 2em 0.5em">três</p>'
        '<p style="border-radius: 1em 2em 0.5em 0.25em">'
        "quatro</p>"
        '<p style="border-radius: 25%">percentual</p>'
        '<p style="border-radius: 99em">limitado</p>'
        '<p style="border-radius: 80%">limitado %</p>')
    assert radii(found) == [
        # Two values round opposite pairs, three leave
        # the bottom-left to the top-right's value; the
        # canonical form keeps as few as state them.
        ("dois", "1em 2em"),
        ("três", "1em 2em 0.5em"),
        ("quatro", "1em 2em 0.5em 0.25em"),
        ("percentual", "25%"),
        ("limitado", "3em"),
        ("limitado %", "50%"),
    ]


def test_longhands_and_elliptical_corners():
    found = blocks(
        '<p style="border-top-left-radius: 1em; '
        'border-bottom-right-radius: 2em">diagonal</p>'
        '<p style="border-radius: 1em / 2em">elíptico</p>'
        '<p style="border-top-left-radius: 1em 2em">'
        "canto elíptico</p>"
        '<p style="border-radius: 1em; '
        'border-top-left-radius: 0">um canto reto</p>'
        '<p style="border-top-left-radius: 2em; '
        'border-radius: 1em">forma curta depois</p>')
    assert radii(found) == [
        ("diagonal", "1em 0em 2em"),
        ("elíptico", "1em / 2em"),
        ("canto elíptico", "1em 0em 0em / 2em 0em 0em"),
        # A later longhand overrides the shorthand's
        # corner beside it; a later shorthand resets
        # every corner it states together.
        ("um canto reto", "0em 1em 1em"),
        ("forma curta depois", "1em"),
    ]


def test_cascade_specificity_and_important():
    book = linked(
        '<p class="x" style="border-radius: 0">um</p>'
        '<p class="y" style="border-radius: 0">dois</p>'
        '<p class="y" style="border-radius: 0 !important">'
        "três</p>"
        '<p id="z" class="x">quatro</p>'
        '<p class="x" style="border-top-left-radius: 2em">'
        "cinco</p>",
        ".x { border-radius: 1em; }"
        ".y { border-radius: 1em !important; }"
        "#z { border-radius: 0.25em; }")
    assert radii(book.chapters[0].blocks) == [
        # A stated zero overrides the stylesheet radius.
        ("um", ""),
        # A stylesheet !important beats a normal inline
        # zero; an inline !important beats everything.
        ("dois", "1em"),
        ("três", ""),
        # An id rule beats a class rule.
        ("quatro", "0.25em"),
        # Corners cascade on their own: the inline
        # longhand wins its corner, the sheet keeps the
        # rest.
        ("cinco", "2em 1em 1em"),
    ]


def test_resets_and_inherit():
    found = blocks(
        '<div style="border-radius: 1em">'
        '<p style="border-radius: inherit">herda</p>'
        '<p style="border-radius: initial">reinicia</p>'
        '<p style="border-radius: unset">desfaz</p>'
        '<p style="border-radius: 0">zero</p></div>'
        '<p style="border-radius: inherit">sem pai</p>')
    assert radii(found) == [
        # Radius does not inherit, but the container's
        # rounded box encloses every block inside it, as
        # its border does: inherit takes that stamped
        # radius, and a stated reset squares only the
        # block's own corners, not the container's.
        ("herda", "1em"),
        ("reinicia", "1em"),
        ("desfaz", "1em"),
        ("zero", "1em"),
        ("sem pai", ""),
    ]


def test_container_radius_encloses_blocks_inside_it():
    book = linked(
        '<div class="box"><p>dentro um</p>'
        '<p style="border-radius: 2em">mais redondo</p>'
        '<p style="border-top-left-radius: 0.25em">'
        "canto próprio</p></div>"
        "<p>fora</p>",
        ".box { border-radius: 1em 0.5em; }")
    assert radii(book.chapters[0].blocks) == [
        ("dentro um", "1em 0.5em"),
        # The block's own box and the container's both
        # stand; the flattened block shows the rounder
        # corner on each axis.
        ("mais redondo", "2em"),
        ("canto próprio", "1em 0.5em"),
        ("fora", ""),
    ]


def test_list_items_carry_the_list_radius():
    book = linked(
        '<ul class="box"><li>item um</li>'
        "<li>item dois</li></ul><p>fora</p>",
        ".box { border-radius: 1em; }")
    found = book.chapters[0].blocks
    assert [(block.kind, str(block), block.border_radius)
            for block in found] == [
        ("li", "item um", "1em"),
        ("li", "item dois", "1em"),
        ("p", "fora", ""),
    ]


def test_hostile_and_unread_values_state_nothing():
    found = blocks(
        '<p style="border-radius: -1em">negativo</p>'
        '<p style="border-radius: 8">sem unidade</p>'
        '<p style="border-radius: calc(1em + 2px)">'
        "calculado</p>"
        '<p style="border-radius: var(--r)">variável</p>'
        '<p style="border-radius: url(x)">endereço</p>'
        '<p style="border-radius: 10vw">janela</p>'
        '<p style="border-radius: 1em bogus">'
        "desconhecido</p>"
        '<p style="border-radius: 1em 2em 3em 4em 5em">'
        "cinco</p>"
        '<p style="border-radius: 1em / bogus">'
        "elíptico inválido</p>"
        '<p>antes <span style="border-radius: 1em">meio'
        "</span> depois</p>"
        '<table style="border-radius: 1em"><tr>'
        '<td style="border-radius: 1em">célula</td>'
        "</tr></table>")
    assert radii(found) == [
        ("negativo", ""),
        ("sem unidade", ""),
        ("calculado", ""),
        ("variável", ""),
        ("endereço", ""),
        ("janela", ""),
        # One invalid component invalidates the whole
        # declaration, as in CSS.
        ("desconhecido", ""),
        ("cinco", ""),
        ("elíptico inválido", ""),
        # A radius on an inline element, a table, or a
        # cell is not read, as with the border.
        ("antes meio depois", ""),
        ("célula", ""),
    ]


def test_page_frame_is_not_read():
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'style="border-radius: 2em"><head>'
        "<title>Capítulo</title></head>"
        '<body style="border-radius: 1em"><p>prosa</p>'
        '<p style="border-radius: 0.5em">quadro</p>'
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", xhtml)]))
    assert radii(book.chapters[0].blocks) == [
        # The page's own frame is the reader's to choose.
        ("prosa", ""),
        ("quadro", "0.5em"),
    ]


def test_reader_revalidates_a_forged_block_value():
    assert normalize_border_radius("8px") == "0.5em"
    assert normalize_border_radius("0") == ""
    assert normalize_border_radius("initial") == ""
    assert normalize_border_radius("inherit") == ""
    assert normalize_border_radius(
        "1em; background:url(x)") == ""
    assert _border_radius_declarations(
        EpubParagraph("x", border_radius="1em 2em")) == [
            "border-radius:1em 2em"]
    assert _border_radius_declarations(
        EpubParagraph("x")) == []
    # A hand-built block carrying hostile text can only
    # ever produce a bounded canonical declaration.
    forged = SimpleNamespace(
        border_radius="1em; } body { display:none")
    assert _border_radius_declarations(forged) == []
    forged = SimpleNamespace(border_radius="99em")
    assert _border_radius_declarations(forged) == [
        "border-radius:3em"]


def test_plain_text_and_search_are_unchanged():
    found = blocks(
        '<p style="border: 1px solid #999; '
        'border-radius: 1em">palavra procurada</p>')
    assert [str(block) for block in found] == [
        "palavra procurada"]
    assert found[0].border_radius == "1em"


def test_html_fallback_reads_radius_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        "<style>.box { border-radius: 1em; }</style>"
        "</head><body>"
        '<p class="box">quadro solto'
        '<div style="border-radius:0.5em"><p>dentro'
        "<p>ainda dentro</div>"
        '<ul style="border-radius:0.25em"><li>item solto'
        "<li>outro item</ul>"
        "<p>fora</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block), block.border_radius)
            for block in book.chapters[0].blocks] == [
        ("p", "quadro solto", "1em"),
        ("p", "dentro", "0.5em"),
        ("p", "ainda dentro", "0.5em"),
        ("li", "item solto", "0.25em"),
        ("li", "outro item", "0.25em"),
        ("p", "fora", ""),
    ]
