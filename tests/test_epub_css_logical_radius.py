"""EPUB CSS logical corner radius: the rounded corner a
book names by the flow of its text
(``.callout { border-start-start-radius: 0.75em; }``)
used to flatten to the reader's square panel; the
physical corner longhands rode, their logical kin did
not. The reader now reads the four logical longhands
(``border-start-start-radius``,
``border-start-end-radius``, ``border-end-end-radius``,
``border-end-start-radius``) from inline styles and the
chapter's stylesheets, resolving each to the physical
corner the element's writing mode and direction give
it — start-start is the top-left in horizontal
left-to-right text, the top-right right-to-left or in
``vertical-rl``, the top-left again in ``vertical-lr``
— and cascading it against that corner's physical name
and the ``border-radius`` shorthand as one property, in
declaration order within a block or rule and by
specificity and source order between rules, as a
browser does. Each corner is reduced to the same
bounded canonical length or percentage per axis as the
physical longhands, clamped the same way, the stated
pair itself never turned, and no CSS text reaches the
page. Radius does not inherit, and the reader has no
container box, so a container's logical radius is
stamped on each text block inside it, as its physical
radius is. A stated zero, ``initial``, or ``unset``
resets its corner square, winning its cascade;
``inherit`` takes the enclosing container's radius
where that is stamped, and neither undoes a rounded
container. A negative, unitless nonzero, functional,
or viewport-unit value, and a radius on the page
frame, an inline element, a table, or a cell, state
nothing, and the plain text and search never see it.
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


def test_inline_and_stylesheet_logical_corners_round():
    book = linked(
        '<p class="callout">quadro lateral</p>'
        '<p style="border: 1px solid #999; '
        'border-start-end-radius: 8px; '
        'border-end-start-radius: 8px">citação</p>'
        "<p>prosa comum</p>",
        ".callout { border: 1px solid #999999; "
        "border-start-start-radius: 0.75em; "
        "border-end-end-radius: 0.25em; }")
    found = book.chapters[0].blocks
    assert radii(found) == [
        # Left-to-right horizontal text: start-start is
        # the top-left corner, end-end the bottom-right.
        ("quadro lateral", "0.75em 0em 0.25em"),
        # 8px converts as the sibling lengths do; the
        # top-right and bottom-left corners round.
        ("citação", "0em 0.5em"),
        ("prosa comum", ""),
    ]
    html = _block_html(found[0], _segments_html(found[0].segments))
    assert html == (
        '<p style="border:1px solid #b8a888;'
        'padding:.5rem .75rem;'
        'border-radius:0.75em 0em 0.25em">'
        "quadro lateral</p>")
    # The book's stated radius never reaches the page
    # as written, under either name.
    assert "999999" not in html
    assert "start-start" not in html


def test_direction_says_which_corner_is_start():
    book = linked(
        '<p dir="rtl" style="border-start-start-radius: 1em">'
        "atributo</p>"
        '<p style="direction: rtl; '
        'border-start-start-radius: 1em">css</p>'
        '<p class="rtl" '
        'style="border-start-start-radius: 1em">classe</p>'
        '<div dir="rtl"><p '
        'style="border-start-start-radius: 1em">herdado</p>'
        '<p dir="ltr" '
        'style="border-start-start-radius: 1em">aninhado</p>'
        "</div>"
        '<p dir="ltr" style="direction: rtl; '
        'border-start-start-radius: 1em">css vence</p>'
        '<p dir="rtl" style="direction: ltr; '
        'border-start-start-radius: 1em">css volta</p>',
        ".rtl { direction: rtl; }")
    assert radii(book.chapters[0].blocks) == [
        # Right-to-left: the inline start is the right,
        # so start-start rounds the top-right corner,
        # however the direction was stated or inherited.
        ("atributo", "0em 1em 0em 0em"),
        ("css", "0em 1em 0em 0em"),
        ("classe", "0em 1em 0em 0em"),
        ("herdado", "0em 1em 0em 0em"),
        # A nested passage stated back to left-to-right
        # rounds its own top-left again.
        ("aninhado", "1em 0em 0em"),
        # A stated CSS direction beats the dir hint
        # beside it, either way.
        ("css vence", "0em 1em 0em 0em"),
        ("css volta", "1em 0em 0em"),
    ]


def test_writing_mode_says_which_corner_is_start():
    book = linked(
        '<p style="writing-mode: vertical-rl; '
        'border-start-start-radius: 1em">vertical rl</p>'
        '<p style="writing-mode: vertical-lr; '
        'border-start-start-radius: 1em; '
        'border-start-end-radius: 0.5em">vertical lr</p>'
        '<p dir="rtl" style="writing-mode: vertical-rl; '
        'border-start-start-radius: 1em">vertical rtl</p>'
        '<div style="writing-mode: vertical-rl"><p '
        'style="border-start-start-radius: 1em">herdado</p>'
        '<p style="writing-mode: horizontal-tb; '
        'border-start-start-radius: 1em">horizontal</p>'
        "</div>"
        '<p class="vertical" '
        'style="border-start-start-radius: 1em">classe</p>',
        ".vertical { writing-mode: vertical-rl; }")
    assert radii(book.chapters[0].blocks) == [
        # vertical-rl: blocks stack right to left and
        # lines run top to bottom, so start-start is
        # the top-right corner.
        ("vertical rl", "0em 1em 0em 0em"),
        # vertical-lr: blocks stack left to right, so
        # start-start is the top-left and start-end —
        # the inline end, the bottom — the bottom-left.
        ("vertical lr", "1em 0em 0em 0.5em"),
        # Right-to-left in vertical-rl runs the inline
        # axis bottom to top: start-start is the
        # bottom-right corner.
        ("vertical rtl", "0em 0em 1em"),
        ("herdado", "0em 1em 0em 0em"),
        # A nested horizontal passage rounds by the
        # horizontal axes again.
        ("horizontal", "1em 0em 0em"),
        ("classe", "0em 1em 0em 0em"),
    ]


def test_logical_and_physical_cascade_as_one_corner():
    found = blocks(
        '<p style="border-start-start-radius: 1em; '
        'border-top-left-radius: 2em">físico depois</p>'
        '<p style="border-top-left-radius: 2em; '
        'border-start-start-radius: 1em">lógico depois</p>'
        '<p style="border-radius: 1em; '
        'border-start-start-radius: 0">forma curta antes</p>'
        '<p style="border-start-start-radius: 2em; '
        'border-radius: 1em">forma curta depois</p>'
        '<p style="border-start-start-radius: 1em '
        '!important; border-top-left-radius: 2em">'
        "importante lógico</p>"
        '<p style="border-top-left-radius: 2em '
        '!important; border-start-start-radius: 1em">'
        "importante físico</p>"
        '<p dir="rtl" style="border-start-start-radius: 1em; '
        'border-top-left-radius: 2em">cantos distintos</p>')
    assert radii(found) == [
        # In left-to-right text the two names state one
        # corner, so declaration order decides between
        # them, and the shorthand resets the corner
        # whichever name stated it before.
        ("físico depois", "2em 0em 0em"),
        ("lógico depois", "1em 0em 0em"),
        ("forma curta antes", "0em 1em 1em"),
        ("forma curta depois", "1em"),
        # An !important declaration wins wherever it
        # sits, under either name.
        ("importante lógico", "1em 0em 0em"),
        ("importante físico", "2em 0em 0em"),
        # Right-to-left, the names state different
        # corners and both stand.
        ("cantos distintos", "2em 1em 0em 0em"),
    ]


def test_stylesheet_cascade_between_the_names():
    book = linked(
        '<p class="a">regra depois</p>'
        '<p class="b">lógico depois</p>'
        '<p class="c">mesma regra</p>'
        '<p class="d">mesma regra invertida</p>'
        '<p id="z" class="e">id vence</p>'
        '<p id="y" class="f">importante vence</p>'
        '<p class="g" '
        'style="border-start-start-radius: 0">zero em linha</p>'
        '<p class="h" '
        'style="border-top-left-radius: 0">folha importante</p>'
        '<p class="h" style="border-start-start-radius: 0 '
        '!important">linha importante</p>',
        ".a { border-start-start-radius: 1em; }"
        ".a { border-top-left-radius: 2em; }"
        ".b { border-top-left-radius: 2em; }"
        ".b { border-start-start-radius: 1em; }"
        ".c { border-start-start-radius: 1em; "
        "border-top-left-radius: 2em; }"
        ".d { border-top-left-radius: 2em; "
        "border-start-start-radius: 1em; }"
        ".e { border-top-left-radius: 1em; }"
        "#z { border-start-start-radius: 0.25em; }"
        ".f { border-start-start-radius: 1em !important; }"
        "#y { border-top-left-radius: 0.25em; }"
        ".g { border-top-left-radius: 1em; }"
        ".h { border-start-start-radius: 1em !important; }")
    assert radii(book.chapters[0].blocks) == [
        # Between rules stating the corner under its two
        # names, source order decides at equal
        # specificity, as declaration order does within
        # one rule.
        ("regra depois", "2em 0em 0em"),
        ("lógico depois", "1em 0em 0em"),
        ("mesma regra", "2em 0em 0em"),
        ("mesma regra invertida", "1em 0em 0em"),
        # An id rule beats a class rule under either
        # name; a stylesheet !important beats both.
        ("id vence", "0.25em 0em 0em"),
        ("importante vence", "1em 0em 0em"),
        # A stated zero inline overrides the sheet's
        # corner under the other name; a sheet
        # !important beats a normal inline zero, and an
        # inline !important beats everything.
        ("zero em linha", ""),
        ("folha importante", "1em 0em 0em"),
        ("linha importante", ""),
    ]


def test_resets_inherit_and_container_stamping():
    found = blocks(
        '<div style="border-start-start-radius: 1em">'
        '<p style="border-start-start-radius: inherit">'
        "herda</p>"
        '<p style="border-start-start-radius: initial">'
        "reinicia</p>"
        '<p style="border-start-start-radius: unset">'
        "desfaz</p>"
        '<p style="border-start-start-radius: 0">zero</p>'
        "</div>"
        '<div dir="rtl" '
        'style="border-start-start-radius: 1em">'
        "<p>dentro rtl</p></div>"
        '<p style="border-start-start-radius: inherit">'
        "sem pai</p>")
    assert radii(found) == [
        # Radius does not inherit, but the container's
        # rounded box encloses every block inside it:
        # inherit takes that stamped radius, and a
        # stated reset squares only the block's own
        # corner, not the container's.
        ("herda", "1em 0em 0em"),
        ("reinicia", "1em 0em 0em"),
        ("desfaz", "1em 0em 0em"),
        ("zero", "1em 0em 0em"),
        # The container's own direction says which
        # corner its logical longhand rounds.
        ("dentro rtl", "0em 1em 0em 0em"),
        ("sem pai", ""),
    ]


def test_list_items_carry_the_list_logical_radius():
    book = linked(
        '<ul class="box"><li>item um</li>'
        "<li>item dois</li></ul><p>fora</p>",
        ".box { border-start-start-radius: 1em; }")
    found = book.chapters[0].blocks
    assert [(block.kind, str(block), block.border_radius)
            for block in found] == [
        ("li", "item um", "1em 0em 0em"),
        ("li", "item dois", "1em 0em 0em"),
        ("p", "fora", ""),
    ]


def test_elliptical_pair_and_clamps_ride_unchanged():
    found = blocks(
        '<p style="border-start-start-radius: 1em 2em">'
        "elíptico</p>"
        '<p style="writing-mode: vertical-rl; '
        'border-start-start-radius: 1em 2em">'
        "elíptico vertical</p>"
        '<p style="border-start-start-radius: 99em">'
        "limitado</p>"
        '<p style="border-start-end-radius: 80%">'
        "limitado %</p>")
    assert radii(found) == [
        # A longhand's second value states the vertical
        # axis of an elliptical corner, under the
        # logical name as under the physical.
        ("elíptico", "1em 0em 0em / 2em 0em 0em"),
        # The pair itself is not turned with the axes:
        # the logical longhand maps to the physical
        # corner, horizontal component first, as in a
        # browser.
        ("elíptico vertical",
         "0em 1em 0em 0em / 0em 2em 0em 0em"),
        ("limitado", "3em 0em 0em"),
        ("limitado %", "0em 50% 0em 0em"),
    ]


def test_hostile_and_unread_values_state_nothing():
    found = blocks(
        '<p style="border-start-start-radius: -1em">'
        "negativo</p>"
        '<p style="border-start-start-radius: 8">'
        "sem unidade</p>"
        '<p style="border-start-start-radius: '
        'calc(1em + 2px)">calculado</p>'
        '<p style="border-start-start-radius: var(--r)">'
        "variável</p>"
        '<p style="border-start-start-radius: url(x)">'
        "endereço</p>"
        '<p style="border-start-start-radius: 10vw">'
        "janela</p>"
        '<p style="border-start-start-radius: 1em bogus">'
        "desconhecido</p>"
        '<p style="border-start-start-radius: '
        '1em 2em 3em">três</p>'
        '<p style="-webkit-border-start-start-radius: 1em">'
        "prefixado</p>"
        '<p>antes <span '
        'style="border-start-start-radius: 1em">meio'
        "</span> depois</p>"
        '<table style="border-start-start-radius: 1em"><tr>'
        '<td style="border-start-start-radius: 1em">célula'
        "</td></tr></table>")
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
        ("três", ""),
        ("prefixado", ""),
        # A radius on an inline element, a table, or a
        # cell is not read, as with the border.
        ("antes meio depois", ""),
        ("célula", ""),
    ]


def test_page_frame_is_not_read():
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'style="border-start-start-radius: 2em"><head>'
        "<title>Capítulo</title></head>"
        '<body dir="rtl" '
        'style="border-start-start-radius: 1em"><p '
        'style="border-start-start-radius: 0.5em">quadro</p>'
        "<p>prosa</p></body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", xhtml)]))
    assert radii(book.chapters[0].blocks) == [
        # The page's own frame is the reader's to choose,
        # but its stated direction still says which
        # corner a block's logical longhand names.
        ("quadro", "0em 0.5em 0em 0em"),
        ("prosa", ""),
    ]


def test_reader_revalidates_a_forged_block_value():
    assert normalize_border_radius("8px") == "0.5em"
    assert _border_radius_declarations(
        EpubParagraph("x", border_radius="1em 0em 0em")) == [
            "border-radius:1em 0em 0em"]
    # A hand-built block carrying hostile text can only
    # ever produce a bounded canonical declaration.
    forged = SimpleNamespace(
        border_radius="1em; } body { display:none")
    assert _border_radius_declarations(forged) == []
    forged = SimpleNamespace(
        border_radius="border-start-start-radius:99em")
    assert _border_radius_declarations(forged) == []


def test_plain_text_and_search_are_unchanged():
    found = blocks(
        '<p style="border: 1px solid #999; '
        'border-start-start-radius: 1em">'
        "palavra procurada</p>")
    assert [str(block) for block in found] == [
        "palavra procurada"]
    assert found[0].border_radius == "1em 0em 0em"


def test_html_fallback_reads_logical_corners_the_same():
    sloppy = (
        "<html><head><title>Solto</title>"
        "<style>.box { border-start-start-radius: 1em; }"
        "</style></head><body>"
        '<p class="box">quadro solto'
        '<div dir="rtl" '
        'style="border-start-start-radius:0.5em">'
        "<p>dentro"
        '<p style="border-start-start-radius:0.25em">'
        "ainda dentro</div>"
        '<ul style="writing-mode:vertical-rl; '
        'border-start-start-radius:0.25em"><li>item solto'
        "<li>outro item</ul>"
        "<p>fora</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block), block.border_radius)
            for block in book.chapters[0].blocks] == [
        ("p", "quadro solto", "1em 0em 0em"),
        # The container's direction resolves its logical
        # corner to the top-right, stamped inside it.
        ("p", "dentro", "0em 0.5em 0em 0em"),
        # The block's own logical corner inherits the
        # container's direction too, and combines with
        # the container's stamped radius by the rounder
        # corner.
        ("p", "ainda dentro", "0em 0.5em 0em 0em"),
        ("li", "item solto", "0em 0.25em 0em 0em"),
        ("li", "outro item", "0em 0.25em 0em 0em"),
        ("p", "fora", ""),
    ]
