"""EPUB CSS scroll-margin: the clear space a
panel, page, or anchored heading asks to keep
around itself when it is scrolled or snapped
into view (``.page { scroll-margin: 1em; }``,
so it does not land flush against the edge of
its scroll container or under a fixed header)
used to flatten to the reader's plain column;
the container's scroll snap type, the pages'
alignment, and their stop rode, the pages'
margin did not. The reader now reads the
``scroll-margin`` shorthand from inline styles
and the chapter's stylesheets under the same
cascade as the scroll snap stop, reduced to
one to four canonical lengths in em, each
clamped to 0-6em and collapsed as CSS
collapses the shorthand, and no CSS text
reaches the page. A stated all-zero margin is
the initial value and asks for no clear space,
so it rides as the reset it is. A percentage
component is not a scroll margin value in CSS,
and neither are a negative or unitless nonzero
length, more than four components, a keyword
component, ``auto``, ``none``, ``revert``,
``url()``, ``var()``, ``calc()``, or any other
value: one invalid component invalidates the
whole declaration, which takes no part in the
cascade. The ``scroll-margin-top`` and kin
longhands are read as one family with the
shorthand, each side cascading on its own; the
``scroll-padding`` shorthand and its longhands
are read beside it. In a browser
the property does not inherit and applies to inline elements and
images too; this reader carries it at block
level all the same, as it carries the scroll
snap stop — a container's margin is stamped on
each text block inside it, the nearest stated
margin winning whole, a block's own over its
container's, and a margin stated on an inline
element or an image alone is not read. A stated
all-zero margin, ``initial``, or ``unset``
resets the margin away, winning its cascade;
``inherit`` takes the enclosing container's
margin where that is stamped, and neither
undoes a margined container. The margin only
shows where the block is scrolled or snapped
into view, so a margin on a plain block
changes nothing visible at rest; a margin on
the page frame, an inline element, an image, a
table, or a cell states nothing, the plain
text and search never see it, and the print
stylesheet's reset still wins over the emitted
declaration.
"""

from types import SimpleNamespace

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import (
    EpubParagraph, normalize_scroll_margin)
from cypherlibrary.reader import (
    _STYLE, _block_html,
    _scroll_margin_declarations,
    _segments_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def margins(found):
    return [(str(block), block.scroll_margin)
            for block in found]


def test_inline_and_stylesheet_scroll_margin():
    book = linked(
        '<div style="overflow: auto; '
        'scroll-snap-type: x mandatory">'
        '<p class="page" '
        'style="scroll-snap-align: start">'
        "página um</p>"
        '<p style="scroll-snap-align: center; '
        'scroll-snap-stop: always; '
        'scroll-margin: 1em 2em">'
        "destaque</p>"
        "<p>prosa comum</p></div>",
        ".page { scroll-margin: 1.5em; }")
    found = book.chapters[0].blocks
    assert margins(found) == [
        ("página um", "1.5em"),
        ("destaque", "1em 2em"),
        ("prosa comum", ""),
    ]
    # The pages keep the container's scroll snap
    # type, their own alignment, and their stop
    # beside the margin.
    assert found[0].scroll_snap_type == "x mandatory"
    assert found[0].scroll_snap_align == "start"
    assert found[1].scroll_snap_stop == "always"
    html = _block_html(found[1], _segments_html(found[1].segments))
    assert "scroll-margin:1em 2em" in html


def test_values_ride_canonically_and_collapse():
    found = blocks(
        '<p style="scroll-margin: 1EM">'
        "maiúsculas</p>"
        '<p style="scroll-margin:  1em   2em  ">'
        "espaços</p>"
        '<p style="scroll-margin: 1em 2em 3em">'
        "três lados</p>"
        '<p style="scroll-margin: 1em 2em 3em 4em">'
        "quatro lados</p>"
        '<p style="scroll-margin: 1em 2em 1em 2em">'
        "pares opostos</p>"
        '<p style="scroll-margin: 1em 2em 3em 2em">'
        "laterais iguais</p>"
        '<p style="scroll-margin: 2em 2em 2em 2em">'
        "todos iguais</p>"
        '<p style="scroll-margin: 1em 0">'
        "zero ao lado</p>"
        '<p style="scroll-margin: 32px">'
        "pixels</p>"
        '<p style="scroll-margin: 10em">'
        "exagerado</p>"
        '<p style="scroll-margin: 0">zero</p>'
        '<p style="scroll-margin: 0px 0em">'
        "zeros</p>"
        '<p style="scroll-margin: initial">'
        "inicial</p>"
        '<p style="scroll-margin: unset">'
        "desfeito</p>")
    assert margins(found) == [
        # Units are case-insensitive in CSS and
        # ride in their canonical lowercase form.
        ("maiúsculas", "1em"),
        ("espaços", "1em 2em"),
        ("três lados", "1em 2em 3em"),
        ("quatro lados", "1em 2em 3em 4em"),
        # The shorthand collapses as CSS
        # collapses it: the left dropped where it
        # equals the right, then the bottom where
        # it equals the top, then the right where
        # it equals the top.
        ("pares opostos", "1em 2em"),
        ("laterais iguais", "1em 2em 3em"),
        ("todos iguais", "2em"),
        ("zero ao lado", "1em 0em"),
        # Other length units convert to em, and
        # no side asks for more than 6em of clear
        # space.
        ("pixels", "2em"),
        ("exagerado", "6em"),
        # An all-zero margin is the initial value:
        # it asks for no clear space and rides as
        # no margin, as initial and unset do.
        ("zero", ""),
        ("zeros", ""),
        ("inicial", ""),
        ("desfeito", ""),
    ]


def test_cascade_specificity_source_order_and_important():
    book = linked(
        '<p class="x" style="scroll-margin: 0">'
        "um</p>"
        '<p class="y" style="scroll-margin: 0">'
        "dois</p>"
        '<p class="y" style="scroll-margin: 0 '
        '!important">três</p>'
        '<p id="z" class="x">quatro</p>'
        '<p class="late">cinco</p>'
        '<p class="early">seis</p>'
        '<p style="scroll-margin: 1em; '
        'scroll-margin: 0">sete</p>'
        '<p style="scroll-margin: 1em; '
        'scroll-margin: bogus">oito</p>'
        '<p style="scroll-margin: 1em; '
        'scroll-margin: 1em 10%">nove</p>'
        '<p class="imp" style="scroll-margin: '
        '0">dez</p>',
        ".x { scroll-margin: 1em; }"
        ".y { scroll-margin: 2em !important; }"
        "#z { scroll-margin: 0; }"
        ".late { scroll-margin: 0; }"
        ".late { scroll-margin: 1em; }"
        ".early { scroll-margin: 1em; }"
        ".early { scroll-margin: 0; }"
        ".imp { scroll-margin: 2em "
        "!important; }")
    assert margins(book.chapters[0].blocks) == [
        # A stated all-zero margin overrides the
        # stylesheet margin.
        ("um", ""),
        # A stylesheet !important beats a normal
        # inline reset; an inline !important
        # beats everything.
        ("dois", "2em"),
        ("três", ""),
        # An id rule beats a class rule.
        ("quatro", ""),
        # Equal specificity: the later rule in
        # source order wins, reset included.
        ("cinco", "1em"),
        ("seis", ""),
        # Within one block the last valid
        # statement wins; an unread one states
        # nothing and the earlier margin stands.
        # A percentage component invalidates the
        # whole declaration, so it states nothing
        # the same way.
        ("sete", ""),
        ("oito", "1em"),
        ("nove", "1em"),
        # A stylesheet !important beats a normal
        # inline reset too.
        ("dez", "2em"),
    ]


def test_resets_and_inherit():
    found = blocks(
        '<div style="scroll-margin: 1em 2em">'
        '<p style="scroll-margin: inherit">'
        "herda</p>"
        '<p style="scroll-margin: initial">'
        "reinicia</p>"
        '<p style="scroll-margin: unset">'
        "desfaz</p>"
        '<p style="scroll-margin: 0">'
        "zero</p>"
        '<p style="scroll-margin: 3em">'
        "próprio</p>"
        "</div>"
        '<p style="scroll-margin: inherit">'
        "sem pai</p>")
    assert margins(found) == [
        # The margin is carried at block level,
        # as the scroll snap stop is: inherit
        # takes the container's stamped margin,
        # and a stated reset removes only the
        # block's own margin, not the container's.
        ("herda", "1em 2em"),
        ("reinicia", "1em 2em"),
        ("desfaz", "1em 2em"),
        ("zero", "1em 2em"),
        ("próprio", "3em"),
        ("sem pai", ""),
    ]


def test_nested_inherit_and_own_value_inside_container():
    found = blocks(
        '<div style="scroll-margin: 1em">'
        '<div style="scroll-margin: inherit">'
        "<p>aninhado</p></div>"
        '<div style="scroll-margin: 0">'
        '<p style="scroll-margin: inherit">'
        "herda perto</p>"
        '<p style="scroll-margin: 2em">'
        "próprio</p>"
        "</div></div>")
    assert margins(found) == [
        # A container's own inherit resolves
        # against the container around it before
        # it stamps the blocks inside.
        ("aninhado", "1em"),
        # A nearer container stating only the
        # reset states no margin of its own, so
        # the outer container's margin still
        # stamps the blocks inside it, and a
        # block's own margin stands beside it.
        ("herda perto", "1em"),
        ("próprio", "2em"),
    ]


def test_container_stamps_inner_blocks():
    book = linked(
        '<div class="pages"><p>dentro um</p>'
        '<p style="scroll-margin: 0">'
        "próprio</p>"
        '<div style="scroll-margin: 2em">'
        "<p>aninhado</p></div></div>"
        "<p>fora</p>",
        ".pages { scroll-margin: 1em; }")
    assert margins(book.chapters[0].blocks) == [
        # A container's margin is stamped on each
        # block inside it, as with the scroll snap
        # stop; a block's own reset removes only
        # its own margin, not the container's, and
        # the nearest stated margin wins whole.
        ("dentro um", "1em"),
        ("próprio", "1em"),
        ("aninhado", "2em"),
        ("fora", ""),
    ]


def test_list_details_and_figure():
    found = blocks(
        '<ul style="scroll-margin: 1em">'
        "<li>item um</li>"
        '<li style="scroll-margin: 0">'
        "item dois</li>"
        "</ul>"
        '<details style="scroll-margin: 1em">'
        "<summary>rótulo</summary><p>dentro</p>"
        "</details>"
        '<figure style="scroll-margin: 1em">'
        "<figcaption>legenda</figcaption></figure>")
    items = [(block.kind, str(block),
              block.scroll_margin)
             for block in found
             if block.kind == "li"]
    assert items == [
        ("li", "item um", "1em"),
        # The item's own reset removes only its
        # own margin, not the list's.
        ("li", "item dois", "1em"),
    ]
    inner = []
    for block in found:
        for group in (getattr(block, "summary_blocks", []),
                      getattr(block, "blocks", []),
                      getattr(block, "ordered_blocks", [])):
            inner.extend(
                (str(part), part.scroll_margin)
                for part in group
                if isinstance(part, EpubParagraph))
    assert inner == [
        ("rótulo", "1em"),
        ("dentro", "1em"),
        ("legenda", "1em"),
    ]


def test_hostile_and_unread_values_state_nothing():
    found = blocks(
        '<p style="scroll-margin: 10%">'
        "porcentagem</p>"
        '<p style="scroll-margin: 1em 10%">'
        "porcentagem ao lado</p>"
        '<p style="scroll-margin: -1em">'
        "negativo</p>"
        '<p style="scroll-margin: 1">'
        "sem unidade</p>"
        '<p style="scroll-margin: 1em 2em 3em '
        '4em 5em">cinco lados</p>'
        '<p style="scroll-margin: auto">'
        "automático</p>"
        '<p style="scroll-margin: none">'
        "nenhum</p>"
        '<p style="scroll-margin: inherit 1em">'
        "global ao lado</p>"
        '<p style="scroll-margin: revert">'
        "revertido</p>"
        '<p style="scroll-margin: url(#b)">'
        "referência</p>"
        '<p style="scroll-margin: var(--a)">'
        "variável</p>"
        '<p style="scroll-margin: calc(1em)">'
        "calculado</p>"
        '<p style="-webkit-scroll-margin: 1em">'
        "prefixo</p>"
        '<p style="scroll-margin-top: 1em">'
        "lado longo</p>"
        '<p style="scroll-padding: 1em">'
        "preenchimento</p>"
        '<p style="scroll-margin: ">vazio</p>'
        '<p style="scroll-margin: bogus">'
        "desconhecido</p>"
        '<p style="scroll-margin: 1em; '
        'scroll-margin: bogus">antes válido</p>'
        '<p>antes <span style="scroll-margin: '
        '1em">meio</span> depois</p>'
        '<p>antes <img src="x.png" alt="figura" '
        'style="scroll-margin: 1em"/> depois</p>'
        '<table style="scroll-margin: 1em"><tr>'
        '<td style="scroll-margin: 1em">'
        "célula</td>"
        "</tr></table>")
    assert margins(found) == [
        # One invalid component invalidates the
        # whole declaration, as in CSS; a
        # percentage is not a scroll margin value
        # at all, and neither are auto or none.
        ("porcentagem", ""),
        ("porcentagem ao lado", ""),
        ("negativo", ""),
        ("sem unidade", ""),
        ("cinco lados", ""),
        ("automático", ""),
        ("nenhum", ""),
        ("global ao lado", ""),
        ("revertido", ""),
        ("referência", ""),
        ("variável", ""),
        ("calculado", ""),
        ("prefixo", ""),
        # A longhand states its one side, the
        # other sides keeping their initial zero;
        # the scroll padding states no margin.
        ("lado longo", "1em 0em 0em"),
        ("preenchimento", ""),
        ("vazio", ""),
        ("desconhecido", ""),
        ("antes válido", "1em"),
        # A margin on an inline element alone, an
        # image, a table, or a cell is not read:
        # it rides at block level, as the scroll
        # snap stop does.
        ("antes meio depois", ""),
        ("antes", ""),
        ("depois", ""),
        ("célula", ""),
    ]


def test_page_frame_is_not_read():
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'style="scroll-margin: 1em"><head>'
        "<title>Capítulo</title></head>"
        '<body style="scroll-margin: 1em">'
        "<p>prosa</p>"
        '<p style="scroll-margin: 1em">'
        "quadro</p>"
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", xhtml)]))
    assert margins(book.chapters[0].blocks) == [
        # The page's own frame is the reader's to
        # choose.
        ("prosa", ""),
        ("quadro", "1em"),
    ]


def test_reader_revalidates_a_forged_block_value():
    assert normalize_scroll_margin("1em") == "1em"
    assert normalize_scroll_margin(
        " 1EM  2em ") == "1em 2em"
    assert normalize_scroll_margin(
        "1em 2em 1em 2em") == "1em 2em"
    assert normalize_scroll_margin("10em") == "6em"
    assert normalize_scroll_margin("32px") == "2em"
    assert normalize_scroll_margin("0") == ""
    assert normalize_scroll_margin("0px 0em") == ""
    assert normalize_scroll_margin("10%") == ""
    assert normalize_scroll_margin("1em 10%") == ""
    assert normalize_scroll_margin("-1em") == ""
    assert normalize_scroll_margin("1") == ""
    assert normalize_scroll_margin(
        "1em 2em 3em 4em 5em") == ""
    assert normalize_scroll_margin("auto") == ""
    assert normalize_scroll_margin("none") == ""
    assert normalize_scroll_margin("initial") == ""
    assert normalize_scroll_margin("unset") == ""
    assert normalize_scroll_margin("inherit") == ""
    assert normalize_scroll_margin("revert") == ""
    assert normalize_scroll_margin("url(x)") == ""
    assert normalize_scroll_margin(
        "1em; background:url(x)") == ""
    assert normalize_scroll_margin(None) == ""
    assert _scroll_margin_declarations(
        EpubParagraph(
            "x", scroll_margin="1em 2em")) == [
                "scroll-margin:1em 2em"]
    assert _scroll_margin_declarations(
        EpubParagraph("x")) == []
    # A hand-built block carrying hostile text
    # can only ever produce the bounded canonical
    # shorthand.
    forged = SimpleNamespace(
        scroll_margin="1em; } body { display:none")
    assert _scroll_margin_declarations(forged) == []
    forged = SimpleNamespace(
        scroll_margin="32PX 10em")
    assert _scroll_margin_declarations(forged) == [
        "scroll-margin:2em 6em"]
    forged = SimpleNamespace(scroll_margin="0")
    assert _scroll_margin_declarations(forged) == []
    # The print stylesheet still resets every
    # scroll margin, so the emitted declaration
    # never reaches paper.
    print_block = _STYLE.split("@media print{", 1)[1]
    assert "scroll-margin:0!important" in print_block


def test_plain_text_and_search_are_unchanged():
    found = blocks(
        '<p style="scroll-margin: 1em">'
        "palavra procurada</p>")
    assert [str(block) for block in found] == [
        "palavra procurada"]
    assert found[0].scroll_margin == "1em"


def test_html_fallback_reads_it_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        "<style>.page { scroll-margin: "
        "1em; }"
        "</style>"
        "</head><body>"
        '<p class="page">quadro solto'
        '<div style="scroll-margin:1em"><p>dentro'
        '<p style="scroll-margin:inherit">'
        "herda</div>"
        '<div style="scroll-margin:0">'
        '<ul style="scroll-margin:2em">'
        "<li>item aninhado</ul></div>"
        '<ul style="scroll-margin:1em">'
        "<li>item solto"
        "<li>outro item</ul>"
        "<p>fora</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block),
             block.scroll_margin)
            for block in book.chapters[0].blocks] == [
        ("p", "quadro solto", "1em"),
        ("p", "dentro", "1em"),
        # An inherit in the fallback takes the
        # container's margin the same way.
        ("p", "herda", "1em"),
        # The list inside the container states
        # the margin the container's reset does
        # not, so the item carries it.
        ("li", "item aninhado", "2em"),
        ("li", "item solto", "1em"),
        ("li", "outro item", "1em"),
        ("p", "fora", ""),
    ]
