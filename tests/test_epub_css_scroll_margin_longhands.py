"""EPUB CSS scroll-margin longhands: the clear
space a panel, page, or anchored heading asks
to keep around one edge only
(``.page { scroll-margin-top: 1em; }``, so it
does not land under a fixed header), or around
one edge beside a shorthand
(``scroll-margin: 1em; scroll-margin-top: 4em``),
used to flatten to the reader's plain column —
the shorthand rode, its ``scroll-margin-top``/
``-right``/``-bottom``/``-left`` longhands did
not. The reader now reads the longhands inline
and from the chapter's stylesheets as one
property family with the shorthand, each side
cascading on its own under the same cascade as
the scroll snap stop: the shorthand states all
four sides, a longhand its one side — the other
sides keeping their initial zero where nothing
states them — declaration order deciding within
a block, specificity and source order across
rules, and ``!important`` winning its side under
either name, so a later longhand overrides the
shorthand's side beside it and a later
shorthand overrides every side. The four sides
ride reduced to the canonical shorthand, each
side a length canonicalized to em and clamped
to 0-6em, and no CSS text reaches the page. A
longhand reset (a stated zero, ``initial``, or
``unset``) wins its side beside the other
sides' stated lengths, and every side ending
zero states no margin; a longhand ``inherit``
takes only its side of the enclosing
container's stamped margin. A percentage
component is not a scroll margin value in CSS,
and neither are a negative or unitless nonzero
length, more than one component in a longhand,
``auto``, ``none``, a global keyword beside
another, ``revert``, ``url()``, ``var()``,
``calc()``, or any other value: it states
nothing, an earlier valid statement standing.
The margin still rides at block level, as the
scroll snap stop does — a container's
side-resolved margin is stamped on each text
block inside it, the nearest stated margin
winning whole, and a margin stated on an inline
element, an image, the page frame, a table, or
a cell states nothing; a reset meant to free
one block inside a margined container still
does not ride, the margin only shows where the
block is scrolled or snapped into view, the
plain text and search never see it, and the
print stylesheet's reset still wins over the
emitted declaration.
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


def test_inline_and_stylesheet_longhands():
    book = linked(
        '<p class="page">página</p>'
        '<p style="scroll-margin-right: 2em">'
        "direita</p>"
        '<p style="scroll-margin-bottom: 2em; '
        'scroll-margin-left: 3em">embaixo</p>'
        "<p>prosa comum</p>",
        ".page { scroll-margin-top: 1em; }")
    found = book.chapters[0].blocks
    assert margins(found) == [
        # A longhand states its one side, the
        # other sides keeping their initial zero
        # beside the stated side.
        ("página", "1em 0em 0em"),
        ("direita", "0em 2em 0em 0em"),
        ("embaixo", "0em 0em 2em 3em"),
        ("prosa comum", ""),
    ]
    html = _block_html(found[0], _segments_html(found[0].segments))
    assert html == (
        '<p style="scroll-margin:1em 0em 0em">'
        "página</p>")


def test_longhands_ride_canonically():
    found = blocks(
        '<p style="SCROLL-MARGIN-TOP: 1EM">'
        "maiúsculas</p>"
        '<p style="scroll-margin-top: 32px; '
        'scroll-margin-right: 10em; '
        'scroll-margin-bottom: 1em; '
        'scroll-margin-left: 0">limitado</p>'
        '<p style="scroll-margin-top: 1em; '
        'scroll-margin-right: 2em; '
        'scroll-margin-bottom: 1em; '
        'scroll-margin-left: 2em">pares</p>'
        '<p style="scroll-margin-top: 2em; '
        'scroll-margin-right: 2em; '
        'scroll-margin-bottom: 2em; '
        'scroll-margin-left: 2em">iguais</p>')
    assert margins(found) == [
        # Names and units are case-insensitive in
        # CSS and ride in canonical lowercase.
        ("maiúsculas", "1em 0em 0em"),
        # Lengths convert to em and clamp to 6em,
        # and a stated zero rides as the zero
        # length it is.
        ("limitado", "2em 6em 1em 0em"),
        # The four sides collapse as CSS collapses
        # the shorthand they rebuild.
        ("pares", "1em 2em"),
        ("iguais", "2em"),
    ]


def test_declaration_order_shorthand_vs_longhand():
    found = blocks(
        '<p style="scroll-margin: 1em; '
        'scroll-margin-top: 4em">depois lado</p>'
        '<p style="scroll-margin-top: 4em; '
        'scroll-margin: 1em">depois forma</p>'
        '<p style="scroll-margin-left: 3em; '
        'scroll-margin: 1em 2em">forma vence</p>'
        '<p style="scroll-margin: 1em 2em; '
        'scroll-margin-left: 3em">lado vence</p>'
        '<p style="scroll-margin: 1em; '
        'scroll-margin-top: bogus">inválido depois</p>'
        '<p style="scroll-margin-top: 1em; '
        'scroll-margin: bogus">forma inválida</p>'
        '<p style="scroll-margin: 1em; '
        'scroll-margin-top: -2em">negativo depois</p>'
        '<p style="scroll-margin: 1em; '
        'scroll-margin-top: 10%">porcentagem depois</p>')
    assert margins(found) == [
        # Within one block the shorthand and the
        # longhands cascade in declaration order:
        # a later longhand overrides only its
        # side, a later shorthand overrides every
        # side.
        ("depois lado", "4em 1em 1em"),
        ("depois forma", "1em"),
        ("forma vence", "1em 2em"),
        ("lado vence", "1em 2em 1em 3em"),
        # An unread value states nothing and the
        # earlier valid statement stands, under
        # either name; a percentage is not a
        # scroll margin value at all.
        ("inválido depois", "1em"),
        ("forma inválida", "1em 0em 0em"),
        ("negativo depois", "1em"),
        ("porcentagem depois", "1em"),
    ]


def test_stylesheet_specificity_and_source_order():
    book = linked(
        '<p class="a b">um</p>'
        '<p class="c d">dois</p>'
        '<p id="z" class="a">três</p>'
        '<p class="late">quatro</p>'
        '<p class="early">cinco</p>'
        '<p class="a" style="scroll-margin-top: '
        '4em">seis</p>'
        '<p class="a" style="scroll-margin: 0">'
        "sete</p>"
        '<p class="b" style="scroll-margin: 1em">'
        "oito</p>",
        ".a { scroll-margin: 1em; }"
        ".b { scroll-margin-top: 4em; }"
        ".c { scroll-margin-top: 4em; }"
        ".d { scroll-margin: 1em; }"
        "#z { scroll-margin-top: 0; }"
        ".late { scroll-margin-top: 0; }"
        ".late { scroll-margin: 1em; }"
        ".early { scroll-margin: 1em; }"
        ".early { scroll-margin-top: 0; }")
    assert margins(book.chapters[0].blocks) == [
        # Equal specificity across rules: source
        # order decides each side, so the later
        # longhand overrides the shorthand's side
        # and the later shorthand overrides every
        # side.
        ("um", "4em 1em 1em"),
        ("dois", "1em"),
        # An id longhand beats a class shorthand
        # on its side; the other sides keep the
        # class shorthand's lengths.
        ("três", "0em 1em 1em"),
        ("quatro", "1em"),
        ("cinco", "0em 1em 1em"),
        # A normal inline longhand beats the
        # stylesheet shorthand on its side alone;
        # a normal inline shorthand beats the
        # stylesheet on every side.
        ("seis", "4em 1em 1em"),
        ("sete", ""),
        ("oito", "1em"),
    ]


def test_important_wins_its_side_under_either_name():
    book = linked(
        '<p class="x" style="scroll-margin-top: '
        '4em">um</p>'
        '<p class="x" style="scroll-margin-top: '
        '4em !important">dois</p>'
        '<p class="y" style="scroll-margin: 1em">'
        "três</p>"
        '<p class="y" style="scroll-margin: 1em '
        '!important">quatro</p>'
        '<p class="z">cinco</p>'
        '<p class="w">seis</p>'
        '<p style="scroll-margin-top: 4em '
        '!important; scroll-margin: 1em">sete</p>'
        '<p style="scroll-margin: 1em; '
        'scroll-margin-top: 4em !important; '
        'scroll-margin-top: 3em">oito</p>',
        ".x { scroll-margin: 1em !important; }"
        ".y { scroll-margin-top: 4em !important; }"
        ".z { scroll-margin: 1em; "
        "scroll-margin-top: 4em !important; }"
        ".w { scroll-margin-top: 4em !important; "
        "scroll-margin: 1em; }")
    assert margins(book.chapters[0].blocks) == [
        # A stylesheet !important shorthand beats
        # a normal inline longhand on every side;
        # an inline !important longhand takes its
        # side back, the others keeping the
        # stylesheet's.
        ("um", "1em"),
        ("dois", "4em 1em 1em"),
        # A stylesheet !important longhand beats
        # a normal inline shorthand on its side;
        # an inline !important shorthand beats it
        # on every side.
        ("três", "4em 1em 1em"),
        ("quatro", "1em"),
        # Within one rule an !important longhand
        # wins its side wherever it sits.
        ("cinco", "4em 1em 1em"),
        ("seis", "4em 1em 1em"),
        # Within one inline block the same: the
        # !important side stands over a later
        # shorthand and a later longhand alike.
        ("sete", "4em 1em 1em"),
        ("oito", "4em 1em 1em"),
    ]


def test_longhand_resets_win_their_side():
    book = linked(
        '<p style="scroll-margin: 1em; '
        'scroll-margin-top: 0">um</p>'
        '<p style="scroll-margin: 1em; '
        'scroll-margin-right: initial">dois</p>'
        '<p style="scroll-margin: 1em; '
        'scroll-margin-bottom: unset">três</p>'
        '<p style="scroll-margin: 1em; '
        'scroll-margin-left: 0px">quatro</p>'
        '<p style="scroll-margin-top: 0; '
        'scroll-margin-right: initial">cinco</p>'
        '<p style="scroll-margin-top: initial">'
        "seis</p>"
        '<p class="note" style="scroll-margin-top: '
        '0">sete</p>'
        '<p class="imp" style="scroll-margin-top: '
        '0">oito</p>'
        '<p style="scroll-margin: 1em; '
        'scroll-margin-top: auto">nove</p>',
        ".note { scroll-margin: 1em; }"
        ".imp { scroll-margin: 1em !important; }")
    assert margins(book.chapters[0].blocks) == [
        # A longhand reset — a stated zero,
        # initial, or unset — sets its side to no
        # clear space beside the other sides'
        # stated lengths, winning its cascade
        # side-wise.
        ("um", "0em 1em 1em"),
        ("dois", "1em 0em 1em 1em"),
        ("três", "1em 1em 0em"),
        ("quatro", "1em 1em 1em 0em"),
        # Every side ending zero states no
        # margin, as the all-zero shorthand does.
        ("cinco", ""),
        ("seis", ""),
        # A reset longhand beats the stylesheet
        # shorthand on its side, but not a
        # stylesheet !important.
        ("sete", "0em 1em 1em"),
        ("oito", "1em"),
        # Auto is not a scroll margin value, so
        # it resets nothing: the shorthand's side
        # stands.
        ("nove", "1em"),
    ]


def test_longhand_inherit_takes_its_side():
    found = blocks(
        '<div style="scroll-margin: 1em 2em 3em 4em">'
        '<p style="scroll-margin-top: inherit">'
        "herda topo</p>"
        '<p style="scroll-margin-right: inherit">'
        "herda direita</p>"
        '<p style="scroll-margin-top: inherit; '
        'scroll-margin-bottom: 5em">herda e fica</p>'
        '<p style="scroll-margin: inherit">'
        "herda tudo</p>"
        '<p style="scroll-margin-top: inherit; '
        'scroll-margin-right: inherit; '
        'scroll-margin-bottom: inherit; '
        'scroll-margin-left: inherit">herda lados</p>'
        '<p style="scroll-margin: inherit; '
        'scroll-margin-top: 5em">forma herda</p>'
        "</div>"
        '<p style="scroll-margin-top: inherit; '
        'scroll-margin-bottom: 1em">sem pai</p>'
        '<p style="scroll-margin-top: inherit">'
        "órfão</p>")
    assert margins(found) == [
        # A longhand inherit takes only its side
        # of the container's stamped margin; the
        # other sides keep their own stated
        # lengths, or their initial zero where
        # nothing states them.
        ("herda topo", "1em 0em 0em"),
        ("herda direita", "0em 2em 0em 0em"),
        ("herda e fica", "1em 0em 5em"),
        ("herda tudo", "1em 2em 3em 4em"),
        ("herda lados", "1em 2em 3em 4em"),
        ("forma herda", "5em 2em 3em 4em"),
        # With no container to take from, an
        # inherited side is the initial zero.
        ("sem pai", "0em 0em 1em"),
        ("órfão", ""),
    ]


def test_nested_inherit_and_reset_inside_container():
    found = blocks(
        '<div style="scroll-margin: 1em 2em">'
        '<div style="scroll-margin-top: inherit">'
        "<p>aninhado</p></div>"
        '<div style="scroll-margin: inherit">'
        "<p>aninhado tudo</p></div>"
        "</div>"
        '<div style="scroll-margin: 1em">'
        '<div style="scroll-margin: 0 2em">'
        '<p style="scroll-margin-top: inherit">'
        "resolvido</p>"
        "</div></div>"
        '<div style="scroll-margin: 1em">'
        '<p style="scroll-margin-top: 0">'
        "reinicia</p>"
        '<p style="scroll-margin-top: 0; '
        'scroll-margin-bottom: 2em">próprio</p>'
        "</div>")
    assert margins(found) == [
        # A container's own inherited side
        # resolves against the container around it
        # before it stamps the blocks inside.
        ("aninhado", "1em 0em 0em"),
        ("aninhado tudo", "1em 2em"),
        # An inherited side resolved to zero
        # beside zero sides states no margin, and
        # the outer container does not stamp over
        # the nearest one's answer.
        ("resolvido", ""),
        # A reset longhand alone does not undo a
        # margined container, as the shorthand
        # reset does not; a stated margin of its
        # own wins whole.
        ("reinicia", "1em"),
        ("próprio", "0em 0em 2em"),
    ]


def test_container_longhands_stamp_inner_blocks():
    book = linked(
        '<div class="pages"><p>dentro um</p>'
        '<p style="scroll-margin-bottom: 2em">'
        "próprio</p>"
        '<div style="scroll-margin-left: 3em">'
        "<p>aninhado</p></div></div>"
        "<p>fora</p>",
        ".pages { scroll-margin-top: 1em; }")
    assert margins(book.chapters[0].blocks) == [
        # A container's side-resolved margin is
        # stamped on each block inside it, the
        # nearest stated margin winning whole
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
        '<ul style="scroll-margin-top: 1em">'
        "<li>item um</li>"
        '<li style="scroll-margin-bottom: 2em">'
        "item dois</li>"
        "</ul>"
        '<details style="scroll-margin-left: 3em">'
        "<summary>rótulo</summary><p>dentro</p>"
        "</details>"
        '<figure style="scroll-margin-right: 2em">'
        "<figcaption>legenda</figcaption></figure>")
    items = [(block.kind, str(block),
              block.scroll_margin)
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
                (str(part), part.scroll_margin)
                for part in group
                if isinstance(part, EpubParagraph))
    assert inner == [
        ("rótulo", "0em 0em 0em 3em"),
        ("dentro", "0em 0em 0em 3em"),
        ("legenda", "0em 2em 0em 0em"),
    ]


def test_hostile_and_unread_longhands_state_nothing():
    found = blocks(
        '<p style="scroll-margin-top: 10%">'
        "porcentagem</p>"
        '<p style="scroll-margin-right: -1em">'
        "negativo</p>"
        '<p style="scroll-margin-bottom: 1">'
        "sem unidade</p>"
        '<p style="scroll-margin-left: auto">'
        "automático</p>"
        '<p style="scroll-margin-left: none">'
        "nenhum</p>"
        '<p style="scroll-margin-top: 1em 2em">'
        "dois componentes</p>"
        '<p style="scroll-margin-top: 1em, 2em">'
        "vírgula</p>"
        '<p style="scroll-margin-top: url(#b)">'
        "referência</p>"
        '<p style="scroll-margin-right: var(--a)">'
        "variável</p>"
        '<p style="scroll-margin-bottom: '
        'calc(1em)">calculado</p>'
        '<p style="-webkit-scroll-margin-top: 1em">'
        "prefixo</p>"
        '<p style="scroll-margin-top: ">vazio</p>'
        '<p style="scroll-margin-top: bogus">'
        "desconhecido</p>"
        '<p style="scroll-margin-top: revert">'
        "revertido</p>"
        '<p style="scroll-margin-top: inherit 1em">'
        "herda junto</p>"
        '<p style="scroll-margin-top: initial 1em">'
        "inicial junto</p>"
        '<p style="scroll-margin-inline-start: '
        '1em">lógico</p>'
        '<p style="scroll-margin-top: 1em; '
        'scroll-margin-top: none">nenhum depois</p>'
        '<p style="scroll-margin: 1em; '
        'scroll-margin-top: var(--a)">'
        "variável depois</p>")
    assert margins(found) == [
        # A percentage, a negative or unitless
        # nonzero length, and auto and none are
        # not scroll margin values, a longhand
        # naming two components or a global
        # keyword beside another is invalid, and
        # functional, prefixed, empty, unknown,
        # revert, and logical values state
        # nothing.
        ("porcentagem", ""),
        ("negativo", ""),
        ("sem unidade", ""),
        ("automático", ""),
        ("nenhum", ""),
        ("dois componentes", ""),
        ("vírgula", ""),
        ("referência", ""),
        ("variável", ""),
        ("calculado", ""),
        ("prefixo", ""),
        ("vazio", ""),
        ("desconhecido", ""),
        ("revertido", ""),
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
        '<p>antes <span style="scroll-margin-top: '
        '1em">meio</span> depois</p>'
        '<p>antes <img src="x.png" alt="figura" '
        'style="scroll-margin-top: 1em"/> depois</p>'
        '<table style="scroll-margin-top: 1em"><tr>'
        '<td style="scroll-margin-top: 1em">'
        "célula</td>"
        "</tr></table>")
    assert margins(found) == [
        # A longhand on an inline element alone,
        # an image, a table, or a cell is not
        # read: the margin rides at block level,
        # as the scroll snap stop does.
        ("antes meio depois", ""),
        ("antes", ""),
        ("depois", ""),
        ("célula", ""),
    ]
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'style="scroll-margin-top: 1em"><head>'
        "<title>Capítulo</title></head>"
        '<body style="scroll-margin-bottom: 1em">'
        "<p>prosa</p>"
        '<p style="scroll-margin-top: 1em">'
        "quadro</p>"
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", xhtml)]))
    assert margins(book.chapters[0].blocks) == [
        # The page's own frame is the reader's to
        # choose, under either name.
        ("prosa", ""),
        ("quadro", "1em 0em 0em"),
    ]


def test_reader_revalidates_a_forged_block_value():
    assert normalize_scroll_margin(
        "1em 0em 0em") == "1em 0em 0em"
    assert normalize_scroll_margin(
        "0em 2em 0em 0em") == "0em 2em 0em 0em"
    assert _scroll_margin_declarations(
        EpubParagraph(
            "x", scroll_margin="1em 0em 0em")) == [
                "scroll-margin:1em 0em 0em"]
    # A hand-built block carrying hostile text,
    # or an unresolved inherit side, can only
    # ever produce the bounded canonical
    # shorthand.
    forged = SimpleNamespace(
        scroll_margin="1em; } body { display:none")
    assert _scroll_margin_declarations(forged) == []
    forged = SimpleNamespace(
        scroll_margin="inherit 1em 1em 1em")
    assert _scroll_margin_declarations(forged) == []
    forged = SimpleNamespace(scroll_margin="inherit")
    assert _scroll_margin_declarations(forged) == []
    forged = SimpleNamespace(
        scroll_margin="32PX 10em")
    assert _scroll_margin_declarations(forged) == [
        "scroll-margin:2em 6em"]
    # The print stylesheet still resets every
    # scroll margin, so the emitted declaration
    # never reaches paper.
    print_block = _STYLE.split("@media print{", 1)[1]
    assert "scroll-margin:0!important" in print_block


def test_plain_text_and_search_are_unchanged():
    found = blocks(
        '<p style="scroll-margin-top: 1em; '
        'scroll-margin-bottom: 2em">'
        "palavra procurada</p>")
    assert [str(block) for block in found] == [
        "palavra procurada"]
    assert found[0].scroll_margin == "1em 0em 2em"


def test_html_fallback_reads_longhands_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        "<style>.page { scroll-margin-top: 1em; }"
        "</style>"
        "</head><body>"
        '<p class="page">quadro solto'
        '<div style="scroll-margin-bottom:2em">'
        "<p>dentro"
        '<p style="scroll-margin-left:3em">próprio'
        "</div>"
        '<div style="scroll-margin:1em 2em 3em 4em">'
        '<p style="scroll-margin-top:inherit">'
        "herda topo"
        '<p style="scroll-margin-right:inherit;'
        'scroll-margin-bottom:5em">herda direita'
        "</div>"
        '<ul style="scroll-margin-top:1em">'
        "<li>item solto"
        "<li>outro item</ul>"
        "<p>fora</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block),
             block.scroll_margin)
            for block in book.chapters[0].blocks] == [
        ("p", "quadro solto", "1em 0em 0em"),
        ("p", "dentro", "0em 0em 2em"),
        ("p", "próprio", "0em 0em 0em 3em"),
        # An inherited side takes that side of
        # the enclosing container's margin in the
        # fallback too.
        ("p", "herda topo", "1em 0em 0em"),
        ("p", "herda direita", "0em 2em 5em 0em"),
        ("li", "item solto", "1em 0em 0em"),
        ("li", "outro item", "1em 0em 0em"),
        ("p", "fora", ""),
    ]
