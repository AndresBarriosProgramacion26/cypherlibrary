"""EPUB CSS box-shadow: the soft shadow a book lifts a
boxed aside or callout off the page with
(``.callout { border: 1px solid #999;
box-shadow: 0.25em 0.25em 0.5em #888; }``) used to
flatten to the reader's flat panel; the border and its
rounded corners rode, the shadow did not. The reader
now reads ``box-shadow`` from inline styles and the
chapter's stylesheets under the same cascade as the
border, one to three shadows each reduced to bounded
canonical lengths in em (offsets clamped to ±2em, blur
to 0–2em, spread to ±1em) with an optional ``inset``
and an optional bounded colour, and no CSS text
reaches the page. A shadow does not inherit, and the
reader has no container box, so a container's shadow
is stamped on each text block inside it, as its border
is — the nearest stated shadow winning whole, a
block's own over its container's. A stated ``none``,
``initial``, or ``unset`` resets the shadow away,
winning its cascade; ``inherit`` takes the enclosing
container's shadow where that is stamped, and neither
undoes a shadowed container. A negative blur, a
unitless nonzero length, a percentage, a functional
or viewport-unit value, a fourth shadow, and a shadow
on the page frame, an inline element, a table, or a
cell state nothing, and the plain text and search
never see it.
"""

from types import SimpleNamespace

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import (
    EpubParagraph, normalize_box_shadow)
from cypherlibrary.reader import (
    _block_html, _box_shadow_declarations,
    _segments_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def shadows(found):
    return [(str(block), block.box_shadow)
            for block in found]


def test_inline_and_stylesheet_shadow_lifts_the_panel():
    book = linked(
        '<p class="callout">quadro lateral</p>'
        '<p style="border: 1px solid #999; '
        'box-shadow: 4px 4px 8px #888">citação</p>'
        "<p>prosa comum</p>",
        ".callout { border: 1px solid #999999; "
        "box-shadow: 0.25em 0.25em 0.5em #888888; }")
    found = book.chapters[0].blocks
    assert shadows(found) == [
        ("quadro lateral", "0.25em 0.25em 0.5em #888888"),
        # Pixels convert as the sibling lengths do, and
        # a short hex colour is re-emitted in full.
        ("citação", "0.25em 0.25em 0.5em #888888"),
        ("prosa comum", ""),
    ]
    html = _block_html(found[0], _segments_html(found[0].segments))
    assert html == (
        '<p style="border:1px solid #b8a888;'
        'padding:.5rem .75rem;'
        'box-shadow:0.25em 0.25em 0.5em #888888">'
        "quadro lateral</p>")
    # The book's stated shadow never reaches the page
    # as written.
    assert "999999" not in html


def test_lengths_inset_and_clamping():
    found = blocks(
        '<p style="box-shadow: -0.5em -0.25em">negativa</p>'
        '<p style="box-shadow: 0.25em 0.25em 0.5em -0.1em">'
        "espalha</p>"
        '<p style="box-shadow: inset 0 0 1em">interna</p>'
        '<p style="box-shadow: 0 0 1em inset">interna depois</p>'
        '<p style="box-shadow: 99em -99em 99em 99em">'
        "limitada</p>"
        '<p style="box-shadow: 0 0">invisível</p>')
    assert shadows(found) == [
        ("negativa", "-0.5em -0.25em"),
        ("espalha", "0.25em 0.25em 0.5em -0.1em"),
        # ``inset`` may stand at either end; the
        # canonical form states it first.
        ("interna", "inset 0em 0em 1em"),
        ("interna depois", "inset 0em 0em 1em"),
        # Each length clamps to its own bound.
        ("limitada", "2em -2em 2em 1em"),
        # An all-zero shadow shows nothing and rides
        # as none, as a square radius does.
        ("invisível", ""),
    ]


def test_multiple_shadows_up_to_three():
    found = blocks(
        '<p style="box-shadow: 1em 1em red, '
        'inset 0 0 0.5em blue">duas</p>'
        '<p style="box-shadow: 1em 0, 0 1em, -1em 0">'
        "três</p>"
        '<p style="box-shadow: 1em 0, 0 1em, -1em 0, '
        '0 -1em">quatro</p>')
    assert shadows(found) == [
        ("duas", "1em 1em red, inset 0em 0em 0.5em blue"),
        ("três", "1em 0em, 0em 1em, -1em 0em"),
        # A fourth shadow refuses the whole
        # declaration, as one invalid component does.
        ("quatro", ""),
    ]


def test_colour_forms():
    found = blocks(
        '<p style="box-shadow: red 1em 1em">cor antes</p>'
        '<p style="box-shadow: 1em 1em currentcolor">'
        "cor do texto</p>"
        '<p style="box-shadow: 1em 1em transparent">'
        "transparente</p>"
        '<p style="box-shadow: 1em 1em #A0B0C0">hex</p>'
        '<p style="box-shadow: 1em 1em rebeccapurple">'
        "nomeada</p>"
        '<p style="box-shadow: 1em 1em rgb(255, 0, 0)">'
        "funcional</p>"
        '<p style="box-shadow: 1em 1em #ff000080">alfa</p>')
    assert shadows(found) == [
        # The colour may stand at either end; the
        # canonical form states it last.
        ("cor antes", "1em 1em red"),
        ("cor do texto", "1em 1em currentcolor"),
        ("transparente", "1em 1em transparent"),
        ("hex", "1em 1em #a0b0c0"),
        ("nomeada", "1em 1em rebeccapurple"),
        # Functional colours and alpha hex forms are
        # not read, as with the decoration colour.
        ("funcional", ""),
        ("alfa", ""),
    ]


def test_cascade_specificity_and_important():
    book = linked(
        '<p class="x" style="box-shadow: none">um</p>'
        '<p class="y" style="box-shadow: none">dois</p>'
        '<p class="y" style="box-shadow: none !important">'
        "três</p>"
        '<p id="z" class="x">quatro</p>'
        '<p style="box-shadow: 1em 1em; '
        'box-shadow: 0.5em 0.5em">cinco</p>'
        '<p style="box-shadow: 1em 1em; '
        'box-shadow: bogus">seis</p>',
        ".x { box-shadow: 1em 1em; }"
        ".y { box-shadow: 1em 1em !important; }"
        "#z { box-shadow: 0.25em 0.25em; }")
    assert shadows(book.chapters[0].blocks) == [
        # A stated none overrides the stylesheet shadow.
        ("um", ""),
        # A stylesheet !important beats a normal inline
        # none; an inline !important beats everything.
        ("dois", "1em 1em"),
        ("três", ""),
        # An id rule beats a class rule.
        ("quatro", "0.25em 0.25em"),
        # Within one block the last valid statement
        # wins; an unread one states nothing and the
        # earlier shadow stands.
        ("cinco", "0.5em 0.5em"),
        ("seis", "1em 1em"),
    ]


def test_resets_and_inherit():
    found = blocks(
        '<div style="box-shadow: 1em 1em">'
        '<p style="box-shadow: inherit">herda</p>'
        '<p style="box-shadow: initial">reinicia</p>'
        '<p style="box-shadow: unset">desfaz</p>'
        '<p style="box-shadow: none">nenhuma</p></div>'
        '<p style="box-shadow: inherit">sem pai</p>'
        '<p class="x" style="box-shadow: initial">'
        "reinicia folha</p>")
    assert shadows(found) == [
        # A shadow does not inherit, but the
        # container's shadowed box encloses every block
        # inside it, as its border does: inherit takes
        # that stamped shadow, and a stated reset
        # removes only the block's own shadow, not the
        # container's.
        ("herda", "1em 1em"),
        ("reinicia", "1em 1em"),
        ("desfaz", "1em 1em"),
        ("nenhuma", "1em 1em"),
        ("sem pai", ""),
        ("reinicia folha", ""),
    ]


def test_container_shadow_nearest_stated_wins():
    book = linked(
        '<div class="box"><p>dentro um</p>'
        '<p style="box-shadow: 0.5em 0.5em blue">'
        "própria</p>"
        '<div style="box-shadow: 0.25em 0.25em">'
        "<p>aninhado</p></div></div>"
        "<p>fora</p>",
        ".box { box-shadow: 1em 1em red; }")
    assert shadows(book.chapters[0].blocks) == [
        ("dentro um", "1em 1em red"),
        # Unlike the radius, which combines by the
        # rounder corner, the nearest stated shadow
        # wins whole: the block's own is the one its
        # box casts, and showing the container's too
        # would double-darken every nested aside.
        ("própria", "0.5em 0.5em blue"),
        ("aninhado", "0.25em 0.25em"),
        ("fora", ""),
    ]


def test_list_items_carry_the_list_shadow():
    book = linked(
        '<ul class="box"><li>item um</li>'
        '<li style="box-shadow: 0.5em 0.5em">item dois</li>'
        "</ul><p>fora</p>",
        ".box { box-shadow: 1em 1em; }")
    found = book.chapters[0].blocks
    assert [(block.kind, str(block), block.box_shadow)
            for block in found] == [
        ("li", "item um", "1em 1em"),
        ("li", "item dois", "0.5em 0.5em"),
        ("p", "fora", ""),
    ]


def test_details_and_figure_inner_blocks():
    found = blocks(
        '<details style="box-shadow: 1em 1em">'
        "<summary>rótulo</summary><p>dentro</p></details>"
        '<figure style="box-shadow: 0.5em 0.5em">'
        "<figcaption>legenda</figcaption></figure>")
    inner = []
    for block in found:
        for group in (getattr(block, "summary_blocks", []),
                      getattr(block, "blocks", []),
                      getattr(block, "ordered_blocks", [])):
            inner.extend(
                (str(part), part.box_shadow)
                for part in group
                if isinstance(part, EpubParagraph))
    assert inner == [
        ("rótulo", "1em 1em"),
        ("dentro", "1em 1em"),
        ("legenda", "0.5em 0.5em"),
    ]


def test_hostile_and_unread_values_state_nothing():
    found = blocks(
        '<p style="box-shadow: 1em 1em -1em">desfoque '
        "negativo</p>"
        '<p style="box-shadow: 8 8">sem unidade</p>'
        '<p style="box-shadow: 10% 10%">percentual</p>'
        '<p style="box-shadow: calc(1em) 1em">calculada</p>'
        '<p style="box-shadow: var(--s) 1em">variável</p>'
        '<p style="box-shadow: url(x) 1em">endereço</p>'
        '<p style="box-shadow: 10vw 1em">janela</p>'
        '<p style="-webkit-box-shadow: 1em 1em">prefixo</p>'
        '<p style="box-shadow: 1em">uma só</p>'
        '<p style="box-shadow: 1em 1em 1em 1em 1em">'
        "cinco</p>"
        '<p style="box-shadow: inset inset 1em 1em">'
        "interna dupla</p>"
        '<p style="box-shadow: red blue 1em 1em">'
        "duas cores</p>"
        '<p style="box-shadow: 1em 1em bogus">'
        "desconhecida</p>"
        '<p>antes <span style="box-shadow: 1em 1em">meio'
        "</span> depois</p>"
        '<table style="box-shadow: 1em 1em"><tr>'
        '<td style="box-shadow: 1em 1em">célula</td>'
        "</tr></table>")
    assert shadows(found) == [
        ("desfoque negativo", ""),
        ("sem unidade", ""),
        ("percentual", ""),
        ("calculada", ""),
        ("variável", ""),
        ("endereço", ""),
        ("janela", ""),
        ("prefixo", ""),
        ("uma só", ""),
        ("cinco", ""),
        ("interna dupla", ""),
        ("duas cores", ""),
        # One invalid component invalidates the whole
        # declaration, as in CSS.
        ("desconhecida", ""),
        # A shadow on an inline element, a table, or a
        # cell is not read, as with the border.
        ("antes meio depois", ""),
        ("célula", ""),
    ]


def test_page_frame_is_not_read():
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'style="box-shadow: 2em 2em"><head>'
        "<title>Capítulo</title></head>"
        '<body style="box-shadow: 1em 1em"><p>prosa</p>'
        '<p style="box-shadow: 0.5em 0.5em">quadro</p>'
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", xhtml)]))
    assert shadows(book.chapters[0].blocks) == [
        # The page's own frame is the reader's to choose.
        ("prosa", ""),
        ("quadro", "0.5em 0.5em"),
    ]


def test_reader_revalidates_a_forged_block_value():
    assert normalize_box_shadow("8px 8px") == "0.5em 0.5em"
    assert normalize_box_shadow("none") == ""
    assert normalize_box_shadow("initial") == ""
    assert normalize_box_shadow("inherit") == ""
    assert normalize_box_shadow(
        "1em 1em; background:url(x)") == ""
    assert _box_shadow_declarations(
        EpubParagraph(
            "x", box_shadow="inset 1em 1em red")) == [
                "box-shadow:inset 1em 1em red"]
    assert _box_shadow_declarations(
        EpubParagraph("x")) == []
    # A hand-built block carrying hostile text can only
    # ever produce a bounded canonical declaration.
    forged = SimpleNamespace(
        box_shadow="1em 1em; } body { display:none")
    assert _box_shadow_declarations(forged) == []
    forged = SimpleNamespace(box_shadow="99em 99em")
    assert _box_shadow_declarations(forged) == [
        "box-shadow:2em 2em"]


def test_plain_text_and_search_are_unchanged():
    found = blocks(
        '<p style="border: 1px solid #999; '
        'box-shadow: 1em 1em">palavra procurada</p>')
    assert [str(block) for block in found] == [
        "palavra procurada"]
    assert found[0].box_shadow == "1em 1em"


def test_html_fallback_reads_shadow_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        "<style>.box { box-shadow: 1em 1em; }</style>"
        "</head><body>"
        '<p class="box">quadro solto'
        '<div style="box-shadow:0.5em 0.5em"><p>dentro'
        '<p style="box-shadow:0.25em 0.25em">própria</div>'
        '<div style="box-shadow:2em 2em">'
        '<ul style="box-shadow:0.75em 0.75em">'
        "<li>item aninhado</ul></div>"
        '<ul style="box-shadow:0.25em 0.25em"><li>item solto'
        "<li>outro item</ul>"
        "<p>fora</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block), block.box_shadow)
            for block in book.chapters[0].blocks] == [
        ("p", "quadro solto", "1em 1em"),
        ("p", "dentro", "0.5em 0.5em"),
        ("p", "própria", "0.25em 0.25em"),
        # The list inside the container is the nearer
        # stated shadow, so it wins over the div's.
        ("li", "item aninhado", "0.75em 0.75em"),
        ("li", "item solto", "0.25em 0.25em"),
        ("li", "outro item", "0.25em 0.25em"),
        ("p", "fora", ""),
    ]
