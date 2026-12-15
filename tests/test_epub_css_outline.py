"""EPUB CSS outline: the ring a book draws around a
boxed aside or callout (``.callout { border: 1px
solid #999; outline: 2px dashed #888;
outline-offset: 3px; }``) used to flatten to the
reader's ringless panel; the border, its rounded
corners, and its shadow rode, the outline did not.
The reader now reads the ``outline`` shorthand and
its ``outline-width``/``outline-style``/
``outline-color`` longhands, with ``outline-offset``
beside them, from inline styles and the chapter's
stylesheets under the same cascade as the border,
each component cascading on its own in declaration
order and reduced to a bounded canonical form (a
width keyword or a length clamped to 0–0.5em, an
allowlisted style, a bounded colour, an offset
clamped to ±1em), and no CSS text reaches the page.
The shorthand resets the components it omits and
names no offset. An outline does not inherit, and
the reader has no container box, so a container's
outline is stamped on each text block inside it, as
its border is — the nearest stated visible outline
winning whole with its offset. A ``none`` style, a
zero width, a stated ``initial``/``unset`` reset
winning its cascade, and ``inherit`` taking the
enclosing container's stamped outline state no ring
of their own, and none of them undoes an outlined
container. A negative or unitless nonzero width, a
percentage, a functional or viewport-unit value, an
``auto``/``invert`` style or colour, and an outline
on the page frame, an inline element, a table, or a
cell state nothing, and the plain text and search
never see it.
"""

from types import SimpleNamespace

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import (
    EpubParagraph, normalize_outline,
    normalize_outline_offset)
from cypherlibrary.reader import (
    _block_html, _outline_declarations,
    _segments_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def outlines(found):
    return [(str(block), block.outline,
             block.outline_offset) for block in found]


def test_inline_and_stylesheet_outline_rings_the_panel():
    book = linked(
        '<p class="callout">quadro lateral</p>'
        '<p style="border: 1px solid #999; '
        'outline: 4px solid #888; '
        'outline-offset: 4px">citação</p>'
        "<p>prosa comum</p>",
        ".callout { border: 1px solid #999999; "
        "outline: 0.25em dashed #888888; "
        "outline-offset: 0.25em; }")
    found = book.chapters[0].blocks
    assert outlines(found) == [
        ("quadro lateral", "0.25em dashed #888888",
         "0.25em"),
        # Pixels convert as the sibling lengths do, and
        # a short hex colour is re-emitted in full.
        ("citação", "0.25em solid #888888", "0.25em"),
        ("prosa comum", "", ""),
    ]
    html = _block_html(found[0], _segments_html(found[0].segments))
    assert html == (
        '<p style="border:1px solid #b8a888;'
        'padding:.5rem .75rem;'
        'outline:0.25em dashed #888888;'
        'outline-offset:0.25em">'
        "quadro lateral</p>")
    # The book's stated outline never reaches the page
    # as written.
    assert "999999" not in html


def test_widths_styles_and_clamping():
    found = blocks(
        '<p style="outline: thin solid">fina</p>'
        '<p style="outline: medium dotted">média</p>'
        '<p style="outline: thick double">grossa</p>'
        '<p style="outline: 0.1em groove">sulco</p>'
        '<p style="outline: 99em ridge; '
        'outline-offset: 99em">limitada</p>'
        '<p style="outline: solid; '
        'outline-offset: -99em">para dentro</p>'
        '<p style="outline-style: inset">interna</p>'
        '<p style="outline-style: outset">externa</p>')
    assert outlines(found) == [
        ("fina", "thin solid", ""),
        ("média", "medium dotted", ""),
        ("grossa", "thick double", ""),
        ("sulco", "0.1em groove", ""),
        # The width clamps to 0.5em and the offset to
        # 1em, each to its own bound.
        ("limitada", "0.5em ridge", "1em"),
        # A negative offset draws the ring inside the
        # box and clamps the same way.
        ("para dentro", "medium solid", "-1em"),
        # A style stated alone takes the initial
        # width and no stated colour.
        ("interna", "medium inset", ""),
        ("externa", "medium outset", ""),
    ]


def test_colour_forms():
    found = blocks(
        '<p style="outline: red solid">cor antes</p>'
        '<p style="outline: solid currentcolor">'
        "cor do texto</p>"
        '<p style="outline: solid transparent">'
        "transparente</p>"
        '<p style="outline: solid #A0B0C0">hex</p>'
        '<p style="outline: solid rebeccapurple">'
        "nomeada</p>"
        '<p style="outline: solid rgb(255, 0, 0)">'
        "funcional</p>"
        '<p style="outline: solid #ff000080">alfa</p>')
    assert outlines(found) == [
        # The colour may stand at either end; the
        # canonical form states it last.
        ("cor antes", "medium solid red", ""),
        ("cor do texto", "medium solid currentcolor", ""),
        ("transparente", "medium solid transparent", ""),
        ("hex", "medium solid #a0b0c0", ""),
        ("nomeada", "medium solid rebeccapurple", ""),
        # Functional colours and alpha hex forms are
        # not read, as with the decoration colour.
        ("funcional", "", ""),
        ("alfa", "", ""),
    ]


def test_shorthand_and_longhands_cascade_per_component():
    found = blocks(
        '<p style="outline-color: red; outline: solid">'
        "cor reiniciada</p>"
        '<p style="outline: solid; outline-color: red">'
        "cor depois</p>"
        '<p style="outline-width: thick; '
        'outline: dashed blue">largura reiniciada</p>'
        '<p style="outline: thick dashed; '
        'outline-width: thin">largura depois</p>'
        '<p style="outline-offset: 0.5em; '
        'outline: solid">deslocamento fica</p>'
        '<p style="outline: solid; '
        'outline-offset: -0.25em">deslocamento depois</p>'
        '<p style="outline: solid; outline: bogus">'
        "inválida depois</p>"
        '<p style="outline-style: solid; '
        'outline-style: auto">estilo automático</p>')
    assert outlines(found) == [
        # The shorthand resets the components it
        # omits, so an earlier colour longhand does
        # not survive it; a later longhand overrides
        # the shorthand's component beside it.
        ("cor reiniciada", "medium solid", ""),
        ("cor depois", "medium solid red", ""),
        ("largura reiniciada", "medium dashed blue", ""),
        ("largura depois", "thin dashed", ""),
        # The shorthand names no offset, so a stated
        # offset stands beside it either way round.
        ("deslocamento fica", "medium solid", "0.5em"),
        ("deslocamento depois", "medium solid",
         "-0.25em"),
        # Within one block the last valid statement
        # wins; an unread one states nothing and the
        # earlier outline stands.
        ("inválida depois", "medium solid", ""),
        ("estilo automático", "medium solid", ""),
    ]


def test_cascade_specificity_and_important():
    book = linked(
        '<p class="x" style="outline: none">um</p>'
        '<p class="y" style="outline: none">dois</p>'
        '<p class="y" style="outline: none !important">'
        "três</p>"
        '<p id="z" class="x">quatro</p>'
        '<p class="c" style="outline-color: blue">'
        "cinco</p>"
        '<p class="d" style="outline: thin solid blue">'
        "seis</p>",
        ".x { outline: thick solid red; }"
        ".y { outline: thick solid !important; }"
        "#z { outline: thin dashed; }"
        ".c { outline: thick solid red; "
        "outline-offset: 0.5em; }"
        ".d { outline-color: red !important; "
        "outline-style: dashed; }")
    assert outlines(book.chapters[0].blocks) == [
        # A stated none overrides the stylesheet
        # outline.
        ("um", "", ""),
        # A stylesheet !important beats a normal
        # inline none; an inline !important beats
        # everything.
        ("dois", "thick solid", ""),
        ("três", "", ""),
        # An id rule beats a class rule.
        ("quatro", "thin dashed", ""),
        # The components cascade on their own: an
        # inline colour longhand repaints the
        # stylesheet's ring and leaves its width,
        # style, and offset standing.
        ("cinco", "thick solid blue", "0.5em"),
        # A stylesheet !important colour beats the
        # inline shorthand's colour alone; the
        # shorthand's width and style still win their
        # own components.
        ("seis", "thin solid red", ""),
    ]


def test_resets_and_inherit():
    found = blocks(
        '<div style="outline: thick solid red; '
        'outline-offset: 0.5em">'
        '<p style="outline: inherit">herda</p>'
        '<p style="outline: initial">reinicia</p>'
        '<p style="outline: unset">desfaz</p>'
        '<p style="outline: none">nenhum</p>'
        '<p style="outline-width: 0">largura zero</p>'
        '<p style="outline-style: none">estilo nenhum</p>'
        "</div>"
        '<p style="outline: inherit">sem pai</p>')
    assert outlines(found) == [
        # An outline does not inherit, but the
        # container's ring encloses every block inside
        # it, as its border does: inherit takes that
        # stamped outline with its offset, and a
        # stated reset removes only the block's own
        # outline, not the container's.
        ("herda", "thick solid red", "0.5em"),
        ("reinicia", "thick solid red", "0.5em"),
        ("desfaz", "thick solid red", "0.5em"),
        ("nenhum", "thick solid red", "0.5em"),
        ("largura zero", "thick solid red", "0.5em"),
        ("estilo nenhum", "thick solid red", "0.5em"),
        ("sem pai", "", ""),
    ]


def test_container_outline_nearest_stated_wins():
    book = linked(
        '<div class="box"><p>dentro um</p>'
        '<p style="outline: thin solid blue">'
        "próprio</p>"
        '<div style="outline: 0.25em dashed; '
        'outline-offset: 0.25em">'
        "<p>aninhado</p></div></div>"
        "<p>fora</p>",
        ".box { outline: thick solid red; "
        "outline-offset: 0.5em; }")
    assert outlines(book.chapters[0].blocks) == [
        ("dentro um", "thick solid red", "0.5em"),
        # The nearest stated visible outline wins
        # whole, as with the box shadow: the block's
        # own ring is the one shown, and the
        # container's offset does not ride with it.
        ("próprio", "thin solid blue", ""),
        ("aninhado", "0.25em dashed", "0.25em"),
        ("fora", "", ""),
    ]


def test_list_items_carry_the_list_outline():
    book = linked(
        '<ul class="box"><li>item um</li>'
        '<li style="outline: thin solid">item dois</li>'
        "</ul><p>fora</p>",
        ".box { outline: thick solid; "
        "outline-offset: 0.5em; }")
    found = book.chapters[0].blocks
    assert [(block.kind, str(block), block.outline,
             block.outline_offset)
            for block in found] == [
        ("li", "item um", "thick solid", "0.5em"),
        ("li", "item dois", "thin solid", ""),
        ("p", "fora", "", ""),
    ]


def test_details_and_figure_inner_blocks():
    found = blocks(
        '<details style="outline: thick solid">'
        "<summary>rótulo</summary><p>dentro</p></details>"
        '<figure style="outline: thin dashed; '
        'outline-offset: 0.25em">'
        "<figcaption>legenda</figcaption></figure>")
    inner = []
    for block in found:
        for group in (getattr(block, "summary_blocks", []),
                      getattr(block, "blocks", []),
                      getattr(block, "ordered_blocks", [])):
            inner.extend(
                (str(part), part.outline,
                 part.outline_offset)
                for part in group
                if isinstance(part, EpubParagraph))
    assert inner == [
        ("rótulo", "thick solid", ""),
        ("dentro", "thick solid", ""),
        ("legenda", "thin dashed", "0.25em"),
    ]


def test_hostile_and_unread_values_state_nothing():
    found = blocks(
        '<p style="outline: -1em solid">negativa</p>'
        '<p style="outline: 8 solid">sem unidade</p>'
        '<p style="outline: 10% solid">percentual</p>'
        '<p style="outline: calc(1em) solid">'
        "calculada</p>"
        '<p style="outline: var(--o) solid">variável</p>'
        '<p style="outline: url(x) solid">endereço</p>'
        '<p style="outline: 10vw solid">janela</p>'
        '<p style="-webkit-outline: solid">prefixo</p>'
        '<p style="outline-style: auto">automático</p>'
        '<p style="outline-style: invert">invertido</p>'
        '<p style="outline: solid auto">cor automática</p>'
        '<p style="outline-color: invert; '
        'outline-style: solid">cor invertida</p>'
        '<p style="outline: solid dashed">dois estilos</p>'
        '<p style="outline: thin thick solid">'
        "duas larguras</p>"
        '<p style="outline: solid red blue">duas cores</p>'
        '<p style="outline: solid bogus">desconhecida</p>'
        '<p style="outline-offset: 10%">só desloca</p>'
        '<p style="outline-color: red">só cor</p>'
        '<p>antes <span style="outline: solid">meio'
        "</span> depois</p>"
        '<table style="outline: solid"><tr>'
        '<td style="outline: solid">célula</td>'
        "</tr></table>")
    assert outlines(found) == [
        ("negativa", "", ""),
        ("sem unidade", "", ""),
        ("percentual", "", ""),
        ("calculada", "", ""),
        ("variável", "", ""),
        ("endereço", "", ""),
        ("janela", "", ""),
        ("prefixo", "", ""),
        ("automático", "", ""),
        ("invertido", "", ""),
        ("cor automática", "", ""),
        # An unread colour longhand states nothing;
        # the stated style still rings, colourless.
        ("cor invertida", "medium solid", ""),
        ("dois estilos", "", ""),
        ("duas larguras", "", ""),
        ("duas cores", "", ""),
        # One invalid component invalidates the whole
        # declaration, as in CSS.
        ("desconhecida", "", ""),
        # An offset or a colour stated without a
        # visible style shows no ring.
        ("só desloca", "", ""),
        ("só cor", "", ""),
        # An outline on an inline element, a table,
        # or a cell is not read, as with the border.
        ("antes meio depois", "", ""),
        ("célula", "", ""),
    ]


def test_page_frame_is_not_read():
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'style="outline: thick solid"><head>'
        "<title>Capítulo</title></head>"
        '<body style="outline: thick dashed"><p>prosa</p>'
        '<p style="outline: thin solid">quadro</p>'
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", xhtml)]))
    assert outlines(book.chapters[0].blocks) == [
        # The page's own frame is the reader's to choose.
        ("prosa", "", ""),
        ("quadro", "thin solid", ""),
    ]


def test_reader_revalidates_a_forged_block_value():
    assert normalize_outline(
        "4px dashed #888") == "0.25em dashed #888888"
    assert normalize_outline("solid") == "medium solid"
    assert normalize_outline("none") == ""
    assert normalize_outline("red") == ""
    assert normalize_outline("initial") == ""
    assert normalize_outline("inherit") == ""
    assert normalize_outline(
        "solid; background:url(x)") == ""
    assert normalize_outline_offset("99em") == "1em"
    assert normalize_outline_offset("-0.5em") == "-0.5em"
    assert normalize_outline_offset("initial") == ""
    assert normalize_outline_offset("bogus") == ""
    assert _outline_declarations(
        EpubParagraph(
            "x", outline="thick solid red",
            outline_offset="0.5em")) == [
                "outline:thick solid red",
                "outline-offset:0.5em"]
    assert _outline_declarations(
        EpubParagraph("x")) == []
    # A hand-built block carrying hostile text can only
    # ever produce bounded canonical declarations.
    forged = SimpleNamespace(
        outline="solid; } body { display:none",
        outline_offset="0.5em")
    assert _outline_declarations(forged) == []
    forged = SimpleNamespace(
        outline="99em solid", outline_offset="99em")
    assert _outline_declarations(forged) == [
        "outline:0.5em solid", "outline-offset:1em"]
    # An offset without a visible outline shows
    # nothing and rides as nothing.
    forged = SimpleNamespace(
        outline="", outline_offset="0.5em")
    assert _outline_declarations(forged) == []


def test_plain_text_and_search_are_unchanged():
    found = blocks(
        '<p style="border: 1px solid #999; '
        'outline: thick solid">palavra procurada</p>')
    assert [str(block) for block in found] == [
        "palavra procurada"]
    assert found[0].outline == "thick solid"


def test_html_fallback_reads_outline_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        "<style>.box { outline: thick solid; "
        "outline-offset: 0.5em; }</style>"
        "</head><body>"
        '<p class="box">quadro solto'
        '<div style="outline:0.25em dashed">'
        "<p>dentro"
        '<p style="outline:thin solid">próprio</div>'
        '<div style="outline:thick double">'
        '<ul style="outline:0.25em dotted">'
        "<li>item aninhado</ul></div>"
        '<ul style="outline:thin dashed"><li>item solto'
        "<li>outro item</ul>"
        "<p>fora</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block), block.outline,
             block.outline_offset)
            for block in book.chapters[0].blocks] == [
        ("p", "quadro solto", "thick solid", "0.5em"),
        ("p", "dentro", "0.25em dashed", ""),
        ("p", "próprio", "thin solid", ""),
        # The list inside the container is the nearer
        # stated outline, so it wins over the div's.
        ("li", "item aninhado", "0.25em dotted", ""),
        ("li", "item solto", "thin dashed", ""),
        ("li", "outro item", "thin dashed", ""),
        ("p", "fora", "", ""),
    ]
