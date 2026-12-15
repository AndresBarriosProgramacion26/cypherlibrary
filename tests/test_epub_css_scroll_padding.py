"""EPUB CSS scroll-padding: the clear space a
scrolling panel or carousel asks to keep inside
its own edges when its contents are scrolled or
snapped into view (``.panel { scroll-padding:
1em; }``, so a snapped page does not land flush
against the edge or under a fixed header inside
the panel) used to flatten to the reader's plain
column; the container's scroll snap type, the
pages' alignment and stop, and their scroll
margin rode, the panel's padding did not. The
reader now reads the ``scroll-padding``
shorthand from inline styles and the chapter's
stylesheets under the same cascade as the scroll
margin, reduced to one to four canonical
components collapsed as CSS collapses the
shorthand, and no CSS text reaches the page.
Unlike a scroll margin, a component may be a
length (canonicalized to em, clamped to 0-6em),
a percentage (kept as a percentage of the scroll
container, clamped to 0-100%), or ``auto``, the
initial value: an all-``auto`` or all-zero
padding rides as the reset it is, and an
``auto`` side beside stated sides collapses to
the zero it asks for. A negative or unitless
nonzero component, more than four components,
any other keyword component, ``none``,
``revert``, ``url()``, ``var()``, ``calc()``, or
any other value states nothing: one invalid
component invalidates the whole declaration,
which takes no part in the cascade. The
``scroll-padding-top`` and kin longhands are
read beside it, each side cascading on its
own. In a browser the property does not inherit
and applies to scroll containers; this reader
carries it at block level all the same, as it
carries the scroll margin — a container's
padding is stamped on each text block inside it,
the nearest stated padding winning whole, a
block's own over its container's, and a padding
stated on an inline element or an image alone is
not read. A stated all-``auto`` or all-zero
padding, ``initial``, or ``unset`` resets the
padding away, winning its cascade; ``inherit``
takes the enclosing container's padding where
that is stamped, and neither undoes a padded
container. The padding only shows where the
block is itself a scroll container and its
contents are scrolled or snapped into view, so a
padding on a plain block changes nothing visible
at rest; a padding on the page frame, an inline
element, an image, a table, or a cell states
nothing, the plain text and search never see it,
and the print stylesheet's reset still wins over
the emitted declaration.
"""

from types import SimpleNamespace

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import (
    EpubParagraph, normalize_scroll_padding)
from cypherlibrary.reader import (
    _STYLE, _block_html,
    _scroll_padding_declarations,
    _segments_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def paddings(found):
    return [(str(block), block.scroll_padding)
            for block in found]


def test_inline_and_stylesheet_scroll_padding():
    book = linked(
        '<div style="overflow: auto; '
        'scroll-snap-type: x mandatory">'
        '<p class="panel" '
        'style="scroll-snap-align: start">'
        "painel um</p>"
        '<p style="scroll-snap-align: center; '
        'scroll-snap-stop: always; '
        'scroll-margin: 1em; '
        'scroll-padding: 1em 10%">'
        "destaque</p>"
        "<p>prosa comum</p></div>",
        ".panel { scroll-padding: 1.5em; }")
    found = book.chapters[0].blocks
    assert paddings(found) == [
        ("painel um", "1.5em"),
        ("destaque", "1em 10%"),
        ("prosa comum", ""),
    ]
    # The pages keep the container's scroll snap
    # type, their own alignment, stop, and margin
    # beside the padding.
    assert found[0].scroll_snap_type == "x mandatory"
    assert found[0].scroll_snap_align == "start"
    assert found[1].scroll_snap_stop == "always"
    assert found[1].scroll_margin == "1em"
    html = _block_html(found[1], _segments_html(found[1].segments))
    assert "scroll-padding:1em 10%" in html


def test_values_ride_canonically_and_collapse():
    found = blocks(
        '<p style="scroll-padding: 1EM">'
        "maiúsculas</p>"
        '<p style="scroll-padding:  1em   2em  ">'
        "espaços</p>"
        '<p style="scroll-padding: 1em 2em 3em">'
        "três lados</p>"
        '<p style="scroll-padding: 1em 2em 3em 4em">'
        "quatro lados</p>"
        '<p style="scroll-padding: 1em 2em 1em 2em">'
        "pares opostos</p>"
        '<p style="scroll-padding: 1em 2em 3em 2em">'
        "laterais iguais</p>"
        '<p style="scroll-padding: 2em 2em 2em 2em">'
        "todos iguais</p>"
        '<p style="scroll-padding: 1em 0">'
        "zero ao lado</p>"
        '<p style="scroll-padding: 32px">'
        "pixels</p>"
        '<p style="scroll-padding: 10em">'
        "exagerado</p>"
        '<p style="scroll-padding: 10%">'
        "porcentagem</p>"
        '<p style="scroll-padding: 1em 10%">'
        "misto</p>"
        '<p style="scroll-padding: 1em 10% 1em 10%">'
        "misto oposto</p>"
        '<p style="scroll-padding: 150%">'
        "porcentagem exagerada</p>"
        '<p style="scroll-padding: auto 1em">'
        "auto ao lado</p>"
        '<p style="scroll-padding: 1em auto">'
        "auto depois</p>"
        '<p style="scroll-padding: auto 10%">'
        "auto com porcentagem</p>"
        '<p style="scroll-padding: auto auto 1em auto">'
        "auto em volta</p>"
        '<p style="scroll-padding: 0% 1em">'
        "zero por cento ao lado</p>"
        '<p style="scroll-padding: 0">zero</p>'
        '<p style="scroll-padding: 0px 0%">'
        "zeros</p>"
        '<p style="scroll-padding: auto">'
        "automático</p>"
        '<p style="scroll-padding: auto auto">'
        "automáticos</p>"
        '<p style="scroll-padding: initial">'
        "inicial</p>"
        '<p style="scroll-padding: unset">'
        "desfeito</p>")
    assert paddings(found) == [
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
        # Unlike a scroll margin, a percentage
        # side is a scroll padding value in CSS:
        # it rides as a percentage of the scroll
        # container, beside lengths where stated,
        # clamped to the whole container.
        ("porcentagem", "10%"),
        ("misto", "1em 10%"),
        ("misto oposto", "1em 10%"),
        ("porcentagem exagerada", "100%"),
        # An auto side is the initial value and
        # asks for no stated clear space, so
        # beside stated sides it collapses to the
        # zero it asks for.
        ("auto ao lado", "0em 1em"),
        ("auto depois", "1em 0em"),
        ("auto com porcentagem", "0em 10%"),
        ("auto em volta", "0em 0em 1em"),
        # A zero percentage is the same clear
        # space as a zero length and rides as one.
        ("zero por cento ao lado", "0em 1em"),
        # An all-zero or all-auto padding is the
        # initial value: it asks for no stated
        # clear space and rides as no padding, as
        # initial and unset do.
        ("zero", ""),
        ("zeros", ""),
        ("automático", ""),
        ("automáticos", ""),
        ("inicial", ""),
        ("desfeito", ""),
    ]


def test_cascade_specificity_source_order_and_important():
    book = linked(
        '<p class="x" style="scroll-padding: auto">'
        "um</p>"
        '<p class="y" style="scroll-padding: 0">'
        "dois</p>"
        '<p class="y" style="scroll-padding: auto '
        '!important">três</p>'
        '<p id="z" class="x">quatro</p>'
        '<p class="late">cinco</p>'
        '<p class="early">seis</p>'
        '<p style="scroll-padding: 1em; '
        'scroll-padding: auto">sete</p>'
        '<p style="scroll-padding: 1em; '
        'scroll-padding: bogus">oito</p>'
        '<p style="scroll-padding: 1em; '
        'scroll-padding: 1em -5%">nove</p>'
        '<p class="imp" style="scroll-padding: '
        'auto">dez</p>',
        ".x { scroll-padding: 1em; }"
        ".y { scroll-padding: 2em !important; }"
        "#z { scroll-padding: auto; }"
        ".late { scroll-padding: auto; }"
        ".late { scroll-padding: 10%; }"
        ".early { scroll-padding: 1em; }"
        ".early { scroll-padding: auto; }"
        ".imp { scroll-padding: 2em "
        "!important; }")
    assert paddings(book.chapters[0].blocks) == [
        # A stated all-auto padding overrides the
        # stylesheet padding.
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
        ("cinco", "10%"),
        ("seis", ""),
        # Within one block the last valid
        # statement wins; an unread one states
        # nothing and the earlier padding stands.
        # A negative component invalidates the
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
        '<div style="scroll-padding: 1em 10%">'
        '<p style="scroll-padding: inherit">'
        "herda</p>"
        '<p style="scroll-padding: initial">'
        "reinicia</p>"
        '<p style="scroll-padding: unset">'
        "desfaz</p>"
        '<p style="scroll-padding: auto">'
        "automático</p>"
        '<p style="scroll-padding: 0">'
        "zero</p>"
        '<p style="scroll-padding: 3em">'
        "próprio</p>"
        "</div>"
        '<p style="scroll-padding: inherit">'
        "sem pai</p>")
    assert paddings(found) == [
        # The padding is carried at block level,
        # as the scroll margin is: inherit takes
        # the container's stamped padding, and a
        # stated reset removes only the block's
        # own padding, not the container's.
        ("herda", "1em 10%"),
        ("reinicia", "1em 10%"),
        ("desfaz", "1em 10%"),
        ("automático", "1em 10%"),
        ("zero", "1em 10%"),
        ("próprio", "3em"),
        ("sem pai", ""),
    ]


def test_nested_inherit_and_own_value_inside_container():
    found = blocks(
        '<div style="scroll-padding: 1em">'
        '<div style="scroll-padding: inherit">'
        "<p>aninhado</p></div>"
        '<div style="scroll-padding: auto">'
        '<p style="scroll-padding: inherit">'
        "herda perto</p>"
        '<p style="scroll-padding: 2em">'
        "próprio</p>"
        "</div></div>")
    assert paddings(found) == [
        # A container's own inherit resolves
        # against the container around it before
        # it stamps the blocks inside.
        ("aninhado", "1em"),
        # A nearer container stating only the
        # reset states no padding of its own, so
        # the outer container's padding still
        # stamps the blocks inside it, and a
        # block's own padding stands beside it.
        ("herda perto", "1em"),
        ("próprio", "2em"),
    ]


def test_container_stamps_inner_blocks():
    book = linked(
        '<div class="panels"><p>dentro um</p>'
        '<p style="scroll-padding: auto">'
        "próprio</p>"
        '<div style="scroll-padding: 2em">'
        "<p>aninhado</p></div></div>"
        "<p>fora</p>",
        ".panels { scroll-padding: 1em; }")
    assert paddings(book.chapters[0].blocks) == [
        # A container's padding is stamped on each
        # block inside it, as with the scroll
        # margin; a block's own reset removes only
        # its own padding, not the container's,
        # and the nearest stated padding wins
        # whole.
        ("dentro um", "1em"),
        ("próprio", "1em"),
        ("aninhado", "2em"),
        ("fora", ""),
    ]


def test_list_details_and_figure():
    found = blocks(
        '<ul style="scroll-padding: 1em">'
        "<li>item um</li>"
        '<li style="scroll-padding: auto">'
        "item dois</li>"
        "</ul>"
        '<details style="scroll-padding: 1em">'
        "<summary>rótulo</summary><p>dentro</p>"
        "</details>"
        '<figure style="scroll-padding: 1em">'
        "<figcaption>legenda</figcaption></figure>")
    items = [(block.kind, str(block),
              block.scroll_padding)
             for block in found
             if block.kind == "li"]
    assert items == [
        ("li", "item um", "1em"),
        # The item's own reset removes only its
        # own padding, not the list's.
        ("li", "item dois", "1em"),
    ]
    inner = []
    for block in found:
        for group in (getattr(block, "summary_blocks", []),
                      getattr(block, "blocks", []),
                      getattr(block, "ordered_blocks", [])):
            inner.extend(
                (str(part), part.scroll_padding)
                for part in group
                if isinstance(part, EpubParagraph))
    assert inner == [
        ("rótulo", "1em"),
        ("dentro", "1em"),
        ("legenda", "1em"),
    ]


def test_hostile_and_unread_values_state_nothing():
    found = blocks(
        '<p style="scroll-padding: -1em">'
        "negativo</p>"
        '<p style="scroll-padding: -5%">'
        "porcentagem negativa</p>"
        '<p style="scroll-padding: 1">'
        "sem unidade</p>"
        '<p style="scroll-padding: 1em 2em 3em '
        '4em 5em">cinco lados</p>'
        '<p style="scroll-padding: none">'
        "nenhum</p>"
        '<p style="scroll-padding: inherit 1em">'
        "global ao lado</p>"
        '<p style="scroll-padding: revert">'
        "revertido</p>"
        '<p style="scroll-padding: url(#b)">'
        "referência</p>"
        '<p style="scroll-padding: var(--a)">'
        "variável</p>"
        '<p style="scroll-padding: calc(1em)">'
        "calculado</p>"
        '<p style="-webkit-scroll-padding: 1em">'
        "prefixo</p>"
        '<p style="scroll-padding-top: 1em">'
        "lado longo</p>"
        '<p style="scroll-margin: 1em">'
        "margem</p>"
        '<p style="scroll-padding: ">vazio</p>'
        '<p style="scroll-padding: bogus">'
        "desconhecido</p>"
        '<p style="scroll-padding: 1em; '
        'scroll-padding: bogus">antes válido</p>'
        '<p>antes <span style="scroll-padding: '
        '1em">meio</span> depois</p>'
        '<p>antes <img src="x.png" alt="figura" '
        'style="scroll-padding: 1em"/> depois</p>'
        '<table style="scroll-padding: 1em"><tr>'
        '<td style="scroll-padding: 1em">'
        "célula</td>"
        "</tr></table>")
    assert paddings(found) == [
        # One invalid component invalidates the
        # whole declaration, as in CSS; a negative
        # length or percentage and none are not
        # scroll padding values at all.
        ("negativo", ""),
        ("porcentagem negativa", ""),
        ("sem unidade", ""),
        ("cinco lados", ""),
        ("nenhum", ""),
        ("global ao lado", ""),
        ("revertido", ""),
        ("referência", ""),
        ("variável", ""),
        ("calculado", ""),
        ("prefixo", ""),
        # The longhands are read beside the
        # shorthand; the scroll margin states no
        # padding.
        ("lado longo", "1em 0em 0em"),
        ("margem", ""),
        ("vazio", ""),
        ("desconhecido", ""),
        ("antes válido", "1em"),
        # A padding on an inline element alone,
        # an image, a table, or a cell is not
        # read: it rides at block level, as the
        # scroll margin does.
        ("antes meio depois", ""),
        ("antes", ""),
        ("depois", ""),
        ("célula", ""),
    ]


def test_page_frame_is_not_read():
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'style="scroll-padding: 1em"><head>'
        "<title>Capítulo</title></head>"
        '<body style="scroll-padding: 1em">'
        "<p>prosa</p>"
        '<p style="scroll-padding: 1em">'
        "quadro</p>"
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", xhtml)]))
    assert paddings(book.chapters[0].blocks) == [
        # The page's own frame is the reader's to
        # choose.
        ("prosa", ""),
        ("quadro", "1em"),
    ]


def test_reader_revalidates_a_forged_block_value():
    assert normalize_scroll_padding("1em") == "1em"
    assert normalize_scroll_padding(
        " 1EM  10% ") == "1em 10%"
    assert normalize_scroll_padding(
        "1em 10% 1em 10%") == "1em 10%"
    assert normalize_scroll_padding("10em") == "6em"
    assert normalize_scroll_padding("150%") == "100%"
    assert normalize_scroll_padding("32px") == "2em"
    assert normalize_scroll_padding("0") == ""
    assert normalize_scroll_padding("0px 0%") == ""
    assert normalize_scroll_padding("10%") == "10%"
    assert normalize_scroll_padding(
        "auto 1em") == "0em 1em"
    assert normalize_scroll_padding(
        "1em auto") == "1em 0em"
    assert normalize_scroll_padding("auto") == ""
    assert normalize_scroll_padding(
        "auto auto auto auto") == ""
    assert normalize_scroll_padding("-1em") == ""
    assert normalize_scroll_padding("-5%") == ""
    assert normalize_scroll_padding("1") == ""
    assert normalize_scroll_padding(
        "1em 2em 3em 4em 5em") == ""
    assert normalize_scroll_padding("none") == ""
    assert normalize_scroll_padding("initial") == ""
    assert normalize_scroll_padding("unset") == ""
    assert normalize_scroll_padding("inherit") == ""
    assert normalize_scroll_padding("revert") == ""
    assert normalize_scroll_padding("url(x)") == ""
    assert normalize_scroll_padding(
        "1em; background:url(x)") == ""
    assert normalize_scroll_padding(None) == ""
    assert _scroll_padding_declarations(
        EpubParagraph(
            "x", scroll_padding="1em 10%")) == [
                "scroll-padding:1em 10%"]
    assert _scroll_padding_declarations(
        EpubParagraph("x")) == []
    # A hand-built block carrying hostile text
    # can only ever produce the bounded canonical
    # shorthand.
    forged = SimpleNamespace(
        scroll_padding="1em; } body { display:none")
    assert _scroll_padding_declarations(forged) == []
    forged = SimpleNamespace(
        scroll_padding="32PX 150%")
    assert _scroll_padding_declarations(forged) == [
        "scroll-padding:2em 100%"]
    forged = SimpleNamespace(scroll_padding="auto")
    assert _scroll_padding_declarations(forged) == []
    # The print stylesheet still resets every
    # scroll padding, so the emitted declaration
    # never reaches paper.
    print_block = _STYLE.split("@media print{", 1)[1]
    assert "scroll-padding:auto!important" in print_block


def test_plain_text_and_search_are_unchanged():
    found = blocks(
        '<p style="scroll-padding: 1em">'
        "palavra procurada</p>")
    assert [str(block) for block in found] == [
        "palavra procurada"]
    assert found[0].scroll_padding == "1em"


def test_html_fallback_reads_it_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        "<style>.panel { scroll-padding: "
        "1em; }"
        "</style>"
        "</head><body>"
        '<p class="panel">quadro solto'
        '<div style="scroll-padding:1em"><p>dentro'
        '<p style="scroll-padding:inherit">'
        "herda</div>"
        '<div style="scroll-padding:auto">'
        '<ul style="scroll-padding:2em">'
        "<li>item aninhado</ul></div>"
        '<ul style="scroll-padding:1em">'
        "<li>item solto"
        "<li>outro item</ul>"
        "<p>fora</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block),
             block.scroll_padding)
            for block in book.chapters[0].blocks] == [
        ("p", "quadro solto", "1em"),
        ("p", "dentro", "1em"),
        # An inherit in the fallback takes the
        # container's padding the same way.
        ("p", "herda", "1em"),
        # The list inside the container states
        # the padding the container's reset does
        # not, so the item carries it.
        ("li", "item aninhado", "2em"),
        ("li", "item solto", "1em"),
        ("li", "outro item", "1em"),
        ("p", "fora", ""),
    ]
