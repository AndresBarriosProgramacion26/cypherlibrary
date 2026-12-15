"""EPUB CSS scroll-padding longhands: the clear
space a scrolling panel asks to keep inside one
edge only (``.panel { scroll-padding-top: 1em;
}``, so a snapped page does not land under a
fixed header inside the panel), or inside one
edge beside a shorthand (``scroll-padding: 1em;
scroll-padding-top: 10%``), used to flatten to
the reader's plain column — the shorthand rode,
its ``scroll-padding-top``/``-right``/
``-bottom``/``-left`` longhands did not. The
reader now reads the longhands inline and from
the chapter's stylesheets as one property
family with the shorthand, each side cascading
on its own under the same cascade as the scroll
margin: the shorthand states all four sides, a
longhand its one side — the other sides keeping
their initial ``auto`` where nothing states
them — declaration order deciding within a
block, specificity and source order across
rules, and ``!important`` winning its side under
either name, so a later longhand overrides the
shorthand's side beside it and a later
shorthand overrides every side. The four sides
ride reduced to the canonical shorthand, each
component a length canonicalized to em and
clamped to 0-6em, a percentage kept and clamped
to 0-100%, or the ``auto`` that collapses to
the zero it asks for beside stated sides, and
no CSS text reaches the page. A longhand reset
(``auto``, a stated zero, ``initial``, or
``unset``) wins its side beside the other
sides' stated components, and every side ending
``auto`` or zero states no padding; a longhand
``inherit`` takes only its side of the
enclosing container's stamped padding. A
negative or unitless nonzero component, more
than one component in a longhand, ``none``, a
global keyword beside another, ``revert``,
``url()``, ``var()``, ``calc()``, or any other
value states nothing, an earlier valid statement
standing. The padding still rides at block
level, as the scroll margin does — a
container's side-resolved padding is stamped on
each text block inside it, the nearest stated
padding winning whole, and a padding stated on
an inline element, an image, the page frame, a
table, or a cell states nothing; a reset meant
to free one block inside a padded container
still does not ride, the padding only shows
where the block is itself a scroll container
and its contents are scrolled or snapped into
view, the plain text and search never see it,
and the print stylesheet's reset still wins
over the emitted declaration.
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


def test_inline_and_stylesheet_longhands():
    book = linked(
        '<p class="panel">painel</p>'
        '<p style="scroll-padding-right: 10%">'
        "direita</p>"
        '<p style="scroll-padding-bottom: 2em; '
        'scroll-padding-left: 3em">embaixo</p>'
        "<p>prosa comum</p>",
        ".panel { scroll-padding-top: 1em; }")
    found = book.chapters[0].blocks
    assert paddings(found) == [
        # A longhand states its one side, the
        # other sides keeping their initial auto,
        # which collapses to the zero it asks for
        # beside the stated side.
        ("painel", "1em 0em 0em"),
        ("direita", "0em 10% 0em 0em"),
        ("embaixo", "0em 0em 2em 3em"),
        ("prosa comum", ""),
    ]
    html = _block_html(found[0], _segments_html(found[0].segments))
    assert html == (
        '<p style="scroll-padding:1em 0em 0em">'
        "painel</p>")


def test_longhands_ride_canonically():
    found = blocks(
        '<p style="SCROLL-PADDING-TOP: 1EM">'
        "maiúsculas</p>"
        '<p style="scroll-padding-top: 32px; '
        'scroll-padding-right: 150%; '
        'scroll-padding-bottom: 10em; '
        'scroll-padding-left: 0%">limitado</p>'
        '<p style="scroll-padding-top: 1em; '
        'scroll-padding-right: 2em; '
        'scroll-padding-bottom: 1em; '
        'scroll-padding-left: 2em">pares</p>'
        '<p style="scroll-padding-top: 2em; '
        'scroll-padding-right: 2em; '
        'scroll-padding-bottom: 2em; '
        'scroll-padding-left: 2em">iguais</p>')
    assert paddings(found) == [
        # Names and units are case-insensitive in
        # CSS and ride in canonical lowercase.
        ("maiúsculas", "1em 0em 0em"),
        # Lengths convert to em and clamp to 6em,
        # percentages keep and clamp to the whole
        # container, and a zero percentage rides
        # as the zero length it is.
        ("limitado", "2em 100% 6em 0em"),
        # The four sides collapse as CSS collapses
        # the shorthand they rebuild.
        ("pares", "1em 2em"),
        ("iguais", "2em"),
    ]


def test_declaration_order_shorthand_vs_longhand():
    found = blocks(
        '<p style="scroll-padding: 1em; '
        'scroll-padding-top: 10%">depois lado</p>'
        '<p style="scroll-padding-top: 10%; '
        'scroll-padding: 1em">depois forma</p>'
        '<p style="scroll-padding-left: 3em; '
        'scroll-padding: 1em 2em">forma vence</p>'
        '<p style="scroll-padding: 1em 2em; '
        'scroll-padding-left: 3em">lado vence</p>'
        '<p style="scroll-padding: 1em; '
        'scroll-padding-top: bogus">inválido depois</p>'
        '<p style="scroll-padding-top: 1em; '
        'scroll-padding: bogus">forma inválida</p>'
        '<p style="scroll-padding: 1em; '
        'scroll-padding-top: -5%">negativo depois</p>')
    assert paddings(found) == [
        # Within one block the shorthand and the
        # longhands cascade in declaration order:
        # a later longhand overrides only its
        # side, a later shorthand overrides every
        # side.
        ("depois lado", "10% 1em 1em"),
        ("depois forma", "1em"),
        ("forma vence", "1em 2em"),
        ("lado vence", "1em 2em 1em 3em"),
        # An unread value states nothing and the
        # earlier valid statement stands, under
        # either name.
        ("inválido depois", "1em"),
        ("forma inválida", "1em 0em 0em"),
        ("negativo depois", "1em"),
    ]


def test_stylesheet_specificity_and_source_order():
    book = linked(
        '<p class="a b">um</p>'
        '<p class="c d">dois</p>'
        '<p id="z" class="a">três</p>'
        '<p class="late">quatro</p>'
        '<p class="early">cinco</p>'
        '<p class="a" style="scroll-padding-top: '
        '10%">seis</p>'
        '<p class="a" style="scroll-padding: auto">'
        "sete</p>"
        '<p class="b" style="scroll-padding: 1em">'
        "oito</p>",
        ".a { scroll-padding: 1em; }"
        ".b { scroll-padding-top: 10%; }"
        ".c { scroll-padding-top: 10%; }"
        ".d { scroll-padding: 1em; }"
        "#z { scroll-padding-top: auto; }"
        ".late { scroll-padding-top: auto; }"
        ".late { scroll-padding: 1em; }"
        ".early { scroll-padding: 1em; }"
        ".early { scroll-padding-top: auto; }")
    assert paddings(book.chapters[0].blocks) == [
        # Equal specificity across rules: source
        # order decides each side, so the later
        # longhand overrides the shorthand's side
        # and the later shorthand overrides every
        # side.
        ("um", "10% 1em 1em"),
        ("dois", "1em"),
        # An id longhand beats a class shorthand
        # on its side; the other sides keep the
        # class shorthand's components.
        ("três", "0em 1em 1em"),
        ("quatro", "1em"),
        ("cinco", "0em 1em 1em"),
        # A normal inline longhand beats the
        # stylesheet shorthand on its side alone;
        # a normal inline shorthand beats the
        # stylesheet on every side.
        ("seis", "10% 1em 1em"),
        ("sete", ""),
        ("oito", "1em"),
    ]


def test_important_wins_its_side_under_either_name():
    book = linked(
        '<p class="x" style="scroll-padding-top: '
        '10%">um</p>'
        '<p class="x" style="scroll-padding-top: '
        '10% !important">dois</p>'
        '<p class="y" style="scroll-padding: 1em">'
        "três</p>"
        '<p class="y" style="scroll-padding: 1em '
        '!important">quatro</p>'
        '<p class="z">cinco</p>'
        '<p class="w">seis</p>'
        '<p style="scroll-padding-top: 10% '
        '!important; scroll-padding: 1em">sete</p>'
        '<p style="scroll-padding: 1em; '
        'scroll-padding-top: 10% !important; '
        'scroll-padding-top: 3em">oito</p>',
        ".x { scroll-padding: 1em !important; }"
        ".y { scroll-padding-top: 10% !important; }"
        ".z { scroll-padding: 1em; "
        "scroll-padding-top: 10% !important; }"
        ".w { scroll-padding-top: 10% !important; "
        "scroll-padding: 1em; }")
    assert paddings(book.chapters[0].blocks) == [
        # A stylesheet !important shorthand beats
        # a normal inline longhand on every side;
        # an inline !important longhand takes its
        # side back, the others keeping the
        # stylesheet's.
        ("um", "1em"),
        ("dois", "10% 1em 1em"),
        # A stylesheet !important longhand beats
        # a normal inline shorthand on its side;
        # an inline !important shorthand beats it
        # on every side.
        ("três", "10% 1em 1em"),
        ("quatro", "1em"),
        # Within one rule an !important longhand
        # wins its side wherever it sits.
        ("cinco", "10% 1em 1em"),
        ("seis", "10% 1em 1em"),
        # Within one inline block the same: the
        # !important side stands over a later
        # shorthand and a later longhand alike.
        ("sete", "10% 1em 1em"),
        ("oito", "10% 1em 1em"),
    ]


def test_longhand_resets_win_their_side():
    book = linked(
        '<p style="scroll-padding: 1em; '
        'scroll-padding-top: auto">um</p>'
        '<p style="scroll-padding: 1em; '
        'scroll-padding-right: initial">dois</p>'
        '<p style="scroll-padding: 1em; '
        'scroll-padding-bottom: unset">três</p>'
        '<p style="scroll-padding: 1em; '
        'scroll-padding-left: 0">quatro</p>'
        '<p style="scroll-padding-top: auto; '
        'scroll-padding-right: 0">cinco</p>'
        '<p style="scroll-padding-top: initial">'
        "seis</p>"
        '<p class="note" style="scroll-padding-top: '
        'auto">sete</p>'
        '<p class="imp" style="scroll-padding-top: '
        'auto">oito</p>',
        ".note { scroll-padding: 1em; }"
        ".imp { scroll-padding: 1em !important; }")
    assert paddings(book.chapters[0].blocks) == [
        # A longhand reset — auto, initial, unset,
        # or a stated zero — sets its side to no
        # clear space beside the other sides'
        # stated components, winning its cascade
        # side-wise.
        ("um", "0em 1em 1em"),
        ("dois", "1em 0em 1em 1em"),
        ("três", "1em 1em 0em"),
        ("quatro", "1em 1em 1em 0em"),
        # Every side ending auto or zero states no
        # padding, as the all-auto shorthand does.
        ("cinco", ""),
        ("seis", ""),
        # A reset longhand beats the stylesheet
        # shorthand on its side, but not a
        # stylesheet !important.
        ("sete", "0em 1em 1em"),
        ("oito", "1em"),
    ]


def test_longhand_inherit_takes_its_side():
    found = blocks(
        '<div style="scroll-padding: 1em 10% 2em 3em">'
        '<p style="scroll-padding-top: inherit">'
        "herda topo</p>"
        '<p style="scroll-padding-right: inherit">'
        "herda direita</p>"
        '<p style="scroll-padding-top: inherit; '
        'scroll-padding-bottom: 4em">herda e fica</p>'
        '<p style="scroll-padding: inherit">'
        "herda tudo</p>"
        '<p style="scroll-padding-top: inherit; '
        'scroll-padding-right: inherit; '
        'scroll-padding-bottom: inherit; '
        'scroll-padding-left: inherit">herda lados</p>'
        '<p style="scroll-padding: inherit; '
        'scroll-padding-top: 10%">forma herda</p>'
        "</div>"
        '<p style="scroll-padding-top: inherit; '
        'scroll-padding-bottom: 1em">sem pai</p>'
        '<p style="scroll-padding-top: inherit">'
        "órfão</p>")
    assert paddings(found) == [
        # A longhand inherit takes only its side
        # of the container's stamped padding; the
        # other sides keep their own stated
        # components, or their initial auto where
        # nothing states them.
        ("herda topo", "1em 0em 0em"),
        ("herda direita", "0em 10% 0em 0em"),
        ("herda e fica", "1em 0em 4em"),
        ("herda tudo", "1em 10% 2em 3em"),
        ("herda lados", "1em 10% 2em 3em"),
        ("forma herda", "10% 10% 2em 3em"),
        # With no container to take from, an
        # inherited side is the initial auto.
        ("sem pai", "0em 0em 1em"),
        ("órfão", ""),
    ]


def test_nested_inherit_and_reset_inside_container():
    found = blocks(
        '<div style="scroll-padding: 1em 10%">'
        '<div style="scroll-padding-top: inherit">'
        "<p>aninhado</p></div>"
        '<div style="scroll-padding: inherit">'
        "<p>aninhado tudo</p></div>"
        "</div>"
        '<div style="scroll-padding: 1em">'
        '<div style="scroll-padding: auto 2em">'
        '<p style="scroll-padding-top: inherit">'
        "resolvido</p>"
        "</div></div>"
        '<div style="scroll-padding: 1em">'
        '<p style="scroll-padding-top: auto">'
        "reinicia</p>"
        '<p style="scroll-padding-top: auto; '
        'scroll-padding-bottom: 2em">próprio</p>'
        "</div>")
    assert paddings(found) == [
        # A container's own inherited side
        # resolves against the container around it
        # before it stamps the blocks inside.
        ("aninhado", "1em 0em 0em"),
        ("aninhado tudo", "1em 10%"),
        # An inherited side resolved to auto
        # beside auto sides states no padding, and
        # the outer container does not stamp over
        # the nearest one's answer.
        ("resolvido", ""),
        # A reset longhand alone does not undo a
        # padded container, as the shorthand reset
        # does not; a stated padding of its own
        # wins whole.
        ("reinicia", "1em"),
        ("próprio", "0em 0em 2em"),
    ]


def test_container_longhands_stamp_inner_blocks():
    book = linked(
        '<div class="panel"><p>dentro um</p>'
        '<p style="scroll-padding-bottom: 2em">'
        "próprio</p>"
        '<div style="scroll-padding-left: 3em">'
        "<p>aninhado</p></div></div>"
        "<p>fora</p>",
        ".panel { scroll-padding-top: 1em; }")
    assert paddings(book.chapters[0].blocks) == [
        # A container's side-resolved padding is
        # stamped on each block inside it, the
        # nearest stated padding winning whole
        # where containers nest, and a block's own
        # over its container's — the container's
        # other sides do not leak into a block
        # stating its own.
        ("dentro um", "1em 0em 0em"),
        ("próprio", "0em 0em 2em"),
        ("aninhado", "0em 0em 0em 3em"),
        ("fora", ""),
    ]


def test_list_details_and_figure_longhands():
    found = blocks(
        '<ul style="scroll-padding-top: 1em">'
        "<li>item um</li>"
        '<li style="scroll-padding-bottom: 2em">'
        "item dois</li>"
        "</ul>"
        '<details style="scroll-padding-left: 3em">'
        "<summary>rótulo</summary><p>dentro</p>"
        "</details>"
        '<figure style="scroll-padding-right: 10%">'
        "<figcaption>legenda</figcaption></figure>")
    items = [(block.kind, str(block),
              block.scroll_padding)
             for block in found
             if block.kind == "li"]
    assert items == [
        ("li", "item um", "1em 0em 0em"),
        ("li", "item dois", "0em 0em 2em"),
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
        ("rótulo", "0em 0em 0em 3em"),
        ("dentro", "0em 0em 0em 3em"),
        ("legenda", "0em 10% 0em 0em"),
    ]


def test_hostile_and_unread_longhands_state_nothing():
    found = blocks(
        '<p style="scroll-padding-top: -1em">'
        "negativo</p>"
        '<p style="scroll-padding-right: -5%">'
        "porcentagem negativa</p>"
        '<p style="scroll-padding-bottom: 1">'
        "sem unidade</p>"
        '<p style="scroll-padding-left: none">'
        "nenhum</p>"
        '<p style="scroll-padding-top: 1em 2em">'
        "dois componentes</p>"
        '<p style="scroll-padding-top: 1em, 2em">'
        "vírgula</p>"
        '<p style="scroll-padding-top: url(#b)">'
        "referência</p>"
        '<p style="scroll-padding-right: var(--a)">'
        "variável</p>"
        '<p style="scroll-padding-bottom: '
        'calc(1em)">calculado</p>'
        '<p style="-webkit-scroll-padding-top: 1em">'
        "prefixo</p>"
        '<p style="scroll-padding-top: ">vazio</p>'
        '<p style="scroll-padding-top: bogus">'
        "desconhecido</p>"
        '<p style="scroll-padding-top: inherit 1em">'
        "herda junto</p>"
        '<p style="scroll-padding-top: initial 1em">'
        "inicial junto</p>"
        '<p style="scroll-padding-inline-start: '
        '1em">lógico</p>'
        '<p style="scroll-padding-top: 1em; '
        'scroll-padding-top: none">nenhum depois</p>'
        '<p style="scroll-padding: 1em; '
        'scroll-padding-top: var(--a)">'
        "variável depois</p>")
    assert paddings(found) == [
        # A negative or unitless nonzero component
        # and none are not scroll padding values,
        # a longhand naming two components or a
        # global keyword beside another is
        # invalid, and functional, prefixed,
        # empty, unknown, and logical values state
        # nothing.
        ("negativo", ""),
        ("porcentagem negativa", ""),
        ("sem unidade", ""),
        ("nenhum", ""),
        ("dois componentes", ""),
        ("vírgula", ""),
        ("referência", ""),
        ("variável", ""),
        ("calculado", ""),
        ("prefixo", ""),
        ("vazio", ""),
        ("desconhecido", ""),
        ("herda junto", ""),
        ("inicial junto", ""),
        ("lógico", ""),
        # An invalid longhand takes no part in
        # the cascade: the earlier valid statement
        # stands.
        ("nenhum depois", "1em 0em 0em"),
        ("variável depois", "1em"),
    ]


def test_scope_exclusions_and_page_frame():
    found = blocks(
        '<p>antes <span style="scroll-padding-top: '
        '1em">meio</span> depois</p>'
        '<p>antes <img src="x.png" alt="figura" '
        'style="scroll-padding-top: 1em"/> depois</p>'
        '<table style="scroll-padding-top: 1em"><tr>'
        '<td style="scroll-padding-top: 1em">'
        "célula</td>"
        "</tr></table>")
    assert paddings(found) == [
        # A longhand on an inline element alone,
        # an image, a table, or a cell is not
        # read: the padding rides at block level,
        # as the scroll margin does.
        ("antes meio depois", ""),
        ("antes", ""),
        ("depois", ""),
        ("célula", ""),
    ]
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'style="scroll-padding-top: 1em"><head>'
        "<title>Capítulo</title></head>"
        '<body style="scroll-padding-bottom: 1em">'
        "<p>prosa</p>"
        '<p style="scroll-padding-top: 1em">'
        "quadro</p>"
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", xhtml)]))
    assert paddings(book.chapters[0].blocks) == [
        # The page's own frame is the reader's to
        # choose, under either name.
        ("prosa", ""),
        ("quadro", "1em 0em 0em"),
    ]


def test_reader_revalidates_a_forged_block_value():
    assert normalize_scroll_padding(
        "1em 0em 0em") == "1em 0em 0em"
    assert normalize_scroll_padding(
        "0em 10% 0em 0em") == "0em 10% 0em 0em"
    assert _scroll_padding_declarations(
        EpubParagraph(
            "x", scroll_padding="1em 0em 0em")) == [
                "scroll-padding:1em 0em 0em"]
    # A hand-built block carrying hostile text,
    # or an unresolved inherit side, can only
    # ever produce the bounded canonical
    # shorthand.
    forged = SimpleNamespace(
        scroll_padding="1em; } body { display:none")
    assert _scroll_padding_declarations(forged) == []
    forged = SimpleNamespace(
        scroll_padding="inherit 1em 1em 1em")
    assert _scroll_padding_declarations(forged) == []
    forged = SimpleNamespace(
        scroll_padding="32PX 150%")
    assert _scroll_padding_declarations(forged) == [
        "scroll-padding:2em 100%"]
    # The print stylesheet still resets every
    # scroll padding, so the emitted declaration
    # never reaches paper.
    print_block = _STYLE.split("@media print{", 1)[1]
    assert "scroll-padding:auto!important" in print_block


def test_plain_text_and_search_are_unchanged():
    found = blocks(
        '<p style="scroll-padding-top: 1em; '
        'scroll-padding-bottom: 10%">'
        "palavra procurada</p>")
    assert [str(block) for block in found] == [
        "palavra procurada"]
    assert found[0].scroll_padding == "1em 0em 10%"


def test_html_fallback_reads_longhands_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        "<style>.panel { scroll-padding-top: 1em; }"
        "</style>"
        "</head><body>"
        '<p class="panel">quadro solto'
        '<div style="scroll-padding-bottom:2em">'
        "<p>dentro"
        '<p style="scroll-padding-left:3em">próprio'
        "</div>"
        '<div style="scroll-padding:1em 10% 2em 3em">'
        '<p style="scroll-padding-top:inherit">'
        "herda topo"
        '<p style="scroll-padding-right:inherit;'
        'scroll-padding-bottom:4em">herda direita'
        "</div>"
        '<ul style="scroll-padding-top:1em">'
        "<li>item solto"
        "<li>outro item</ul>"
        "<p>fora</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block),
             block.scroll_padding)
            for block in book.chapters[0].blocks] == [
        ("p", "quadro solto", "1em 0em 0em"),
        ("p", "dentro", "0em 0em 2em"),
        ("p", "próprio", "0em 0em 0em 3em"),
        # An inherited side takes that side of
        # the enclosing container's padding in
        # the fallback too.
        ("p", "herda topo", "1em 0em 0em"),
        ("p", "herda direita", "0em 10% 4em 0em"),
        ("li", "item solto", "1em 0em 0em"),
        ("li", "outro item", "1em 0em 0em"),
        ("p", "fora", ""),
    ]
