"""EPUB CSS overflow longhands: the clipped note
box a book bounds on one axis only
(``.note { overflow-x: hidden; }``), or scrolls
on one axis beside a shorthand
(``overflow: hidden; overflow-y: auto``), used
to flatten to the reader's plain column — the
shorthand rode, its ``overflow-x``/``overflow-y``
longhands did not. The reader now reads the
longhands inline and from the chapter's
stylesheets as one property family with the
shorthand, each axis cascading on its own under
the same cascade as the isolation: the shorthand
states both axes, a longhand its one axis — the
other keeping its initial ``visible`` where
nothing states it — declaration order deciding
within a block, specificity and source order
across rules, and ``!important`` winning its
axis under either name, so a later longhand
overrides the shorthand's axis beside it and a
later shorthand overrides both axes. The pair
rides reduced to one canonical keyword, or two —
the horizontal and vertical keywords — and no
CSS text reaches the page. A longhand reset
(``visible``, ``initial``, or ``unset``) wins
its axis beside the other axis's keyword, and
both axes ending ``visible`` state no overflow;
a longhand ``inherit`` takes only its axis of
the enclosing container's stamped overflow.
``none`` is not a value of this property, so a
stated ``none`` is an invalid declaration that
takes no part in the cascade, and ``url()``,
``var()``, ``calc()``, more than one keyword in
a longhand, and any other value likewise state
nothing, an earlier valid statement standing.
The overflow still rides at block level, as the
isolation does — a container's axis-resolved
overflow is stamped on each text block inside
it, the nearest stated overflow winning whole,
and an overflow stated on an inline element, an
image, the page frame, a table, or a cell states
nothing; a reset meant to unclip one block
inside an overflowed container still does not
ride, a stated ``visible`` axis beside a stated
other axis rides as stated (the browser's
computed-value adjustment of such a pair is not
modeled), the plain text and search never see
it, and the print stylesheet's reset still wins
over the emitted declaration.
"""

from types import SimpleNamespace

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import (
    EpubParagraph, normalize_overflow)
from cypherlibrary.reader import (
    _STYLE, _block_html, _overflow_declarations,
    _segments_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def overflows(found):
    return [(str(block), block.overflow)
            for block in found]


def test_inline_and_stylesheet_longhands():
    book = linked(
        '<p class="note">nota cortada</p>'
        '<p style="overflow-y: auto">destaque</p>'
        '<p style="overflow-x: clip; '
        'overflow-y: scroll">ambos</p>'
        "<p>prosa comum</p>",
        ".note { overflow-x: hidden; }")
    found = book.chapters[0].blocks
    assert overflows(found) == [
        # A longhand states its one axis, the other
        # keeping its initial visible.
        ("nota cortada", "hidden visible"),
        ("destaque", "visible auto"),
        ("ambos", "clip scroll"),
        ("prosa comum", ""),
    ]
    html = _block_html(found[0], _segments_html(found[0].segments))
    assert html == (
        '<p style="overflow:hidden visible">'
        "nota cortada</p>")


def test_longhands_ride_canonically():
    found = blocks(
        '<p style="OVERFLOW-X: HIDDEN">maiúsculas</p>'
        '<p style="overflow-x:  hidden  ; '
        'overflow-y:   hidden ">iguais</p>'
        '<p style="overflow-x: visible; '
        'overflow-y: hidden">misto</p>'
        '<p style="overflow-y: AUTO">vertical</p>')
    assert overflows(found) == [
        # Names and keywords are case-insensitive
        # in CSS and ride in canonical lowercase,
        # the horizontal keyword before the
        # vertical.
        ("maiúsculas", "hidden visible"),
        # Two equal axes ride as the one keyword
        # they name.
        ("iguais", "hidden"),
        # A visible axis beside a stated one is
        # kept as stated.
        ("misto", "visible hidden"),
        ("vertical", "visible auto"),
    ]


def test_declaration_order_shorthand_vs_longhand():
    found = blocks(
        '<p style="overflow: hidden; '
        'overflow-y: auto">depois eixo</p>'
        '<p style="overflow-y: auto; '
        'overflow: hidden">depois forma</p>'
        '<p style="overflow-x: clip; '
        'overflow: hidden auto">forma vence</p>'
        '<p style="overflow: hidden auto; '
        'overflow-x: clip">eixo vence</p>'
        '<p style="overflow-x: hidden; '
        'overflow-y: auto; overflow: scroll">'
        "forma final</p>"
        '<p style="overflow: scroll; '
        'overflow-x: hidden; overflow-y: auto">'
        "eixos finais</p>"
        '<p style="overflow: hidden; '
        'overflow-x: bogus">inválido depois</p>'
        '<p style="overflow-x: hidden; '
        'overflow: bogus">forma inválida</p>')
    assert overflows(found) == [
        # Within one block the shorthand and the
        # longhands cascade in declaration order: a
        # later longhand overrides only its axis, a
        # later shorthand overrides both.
        ("depois eixo", "hidden auto"),
        ("depois forma", "hidden"),
        ("forma vence", "hidden auto"),
        ("eixo vence", "clip auto"),
        ("forma final", "scroll"),
        ("eixos finais", "hidden auto"),
        # An unread value states nothing and the
        # earlier valid statement stands, under
        # either name.
        ("inválido depois", "hidden"),
        ("forma inválida", "hidden visible"),
    ]


def test_stylesheet_specificity_and_source_order():
    book = linked(
        '<p class="a b">um</p>'
        '<p class="c d">dois</p>'
        '<p id="z" class="a">três</p>'
        '<p class="late">quatro</p>'
        '<p class="early">cinco</p>'
        '<p class="a" style="overflow-y: scroll">'
        "seis</p>"
        '<p class="a" style="overflow: visible">'
        "sete</p>"
        '<p class="b" style="overflow: hidden">'
        "oito</p>",
        ".a { overflow: hidden; }"
        ".b { overflow-x: auto; }"
        ".c { overflow-x: auto; }"
        ".d { overflow: hidden; }"
        "#z { overflow-x: visible; }"
        ".late { overflow-x: visible; }"
        ".late { overflow: hidden; }"
        ".early { overflow: hidden; }"
        ".early { overflow-x: visible; }")
    assert overflows(book.chapters[0].blocks) == [
        # Equal specificity across rules: source
        # order decides each axis, so the later
        # longhand overrides the shorthand's axis
        # and the later shorthand overrides both.
        ("um", "auto hidden"),
        ("dois", "hidden"),
        # An id longhand beats a class shorthand on
        # its axis; the other axis keeps the class
        # shorthand's keyword.
        ("três", "visible hidden"),
        ("quatro", "hidden"),
        ("cinco", "visible hidden"),
        # A normal inline longhand beats the
        # stylesheet shorthand on its axis alone; a
        # normal inline shorthand beats the
        # stylesheet on both.
        ("seis", "hidden scroll"),
        ("sete", ""),
        ("oito", "hidden"),
    ]


def test_important_wins_its_axis_under_either_name():
    book = linked(
        '<p class="x" style="overflow-x: hidden">'
        "um</p>"
        '<p class="x" style="overflow-x: hidden '
        '!important">dois</p>'
        '<p class="y" style="overflow: hidden">'
        "três</p>"
        '<p class="y" style="overflow: hidden '
        '!important">quatro</p>'
        '<p class="z">cinco</p>'
        '<p class="w">seis</p>'
        '<p style="overflow-x: hidden !important; '
        'overflow: auto">sete</p>'
        '<p style="overflow: auto; '
        'overflow-x: hidden !important; '
        'overflow-x: clip">oito</p>',
        ".x { overflow: auto !important; }"
        ".y { overflow-x: auto !important; }"
        ".z { overflow: hidden; "
        "overflow-y: auto !important; }"
        ".w { overflow-y: auto !important; "
        "overflow: hidden; }")
    assert overflows(book.chapters[0].blocks) == [
        # A stylesheet !important shorthand beats a
        # normal inline longhand on both axes; an
        # inline !important longhand takes its axis
        # back, the other keeping the stylesheet's.
        ("um", "auto"),
        ("dois", "hidden auto"),
        # A stylesheet !important longhand beats a
        # normal inline shorthand on its axis; an
        # inline !important shorthand beats it on
        # both.
        ("três", "auto hidden"),
        ("quatro", "hidden"),
        # Within one rule an !important longhand
        # wins its axis wherever it sits.
        ("cinco", "hidden auto"),
        ("seis", "hidden auto"),
        # Within one inline block the same: the
        # !important axis stands over a later
        # shorthand and a later longhand alike.
        ("sete", "hidden auto"),
        ("oito", "hidden auto"),
    ]


def test_longhand_resets_win_their_axis():
    book = linked(
        '<p style="overflow: hidden; '
        'overflow-x: visible">um</p>'
        '<p style="overflow: hidden; '
        'overflow-y: initial">dois</p>'
        '<p style="overflow: auto; '
        'overflow-x: unset">três</p>'
        '<p style="overflow-x: initial; '
        'overflow-y: hidden">quatro</p>'
        '<p style="overflow-x: visible; '
        'overflow-y: visible">cinco</p>'
        '<p style="overflow-x: initial">seis</p>'
        '<p class="note" style="overflow-x: visible">'
        "sete</p>"
        '<p class="note" style="overflow-y: unset">'
        "oito</p>"
        '<p class="imp" style="overflow-x: visible">'
        "nove</p>",
        ".note { overflow: hidden; }"
        ".imp { overflow: hidden !important; }")
    assert overflows(book.chapters[0].blocks) == [
        # A longhand reset — visible, initial, or
        # unset — sets its axis visible beside the
        # other axis's stated keyword, winning its
        # cascade axis-wise.
        ("um", "visible hidden"),
        ("dois", "hidden visible"),
        ("três", "visible auto"),
        ("quatro", "visible hidden"),
        # Both axes ending visible state no
        # overflow, as the all-visible shorthand
        # does.
        ("cinco", ""),
        ("seis", ""),
        # A reset longhand beats the stylesheet
        # shorthand on its axis, but not a
        # stylesheet !important.
        ("sete", "visible hidden"),
        ("oito", "hidden visible"),
        ("nove", "hidden"),
    ]


def test_longhand_inherit_takes_its_axis():
    found = blocks(
        '<div style="overflow: hidden auto">'
        '<p style="overflow-x: inherit">herda x</p>'
        '<p style="overflow-y: inherit">herda y</p>'
        '<p style="overflow-x: inherit; '
        'overflow-y: scroll">herda e rola</p>'
        '<p style="overflow-x: clip; '
        'overflow-y: inherit">corta e herda</p>'
        '<p style="overflow: inherit">herda tudo</p>'
        '<p style="overflow-x: inherit; '
        'overflow-y: inherit">herda eixos</p>'
        '<p style="overflow: inherit; '
        'overflow-y: scroll">forma herda</p>'
        "</div>"
        '<p style="overflow-x: inherit; '
        'overflow-y: hidden">sem pai</p>'
        '<p style="overflow-y: inherit">órfão</p>')
    assert overflows(found) == [
        # A longhand inherit takes only its axis of
        # the container's stamped overflow; the
        # other axis keeps its own stated keyword,
        # or its initial visible where nothing
        # states it.
        ("herda x", "hidden visible"),
        ("herda y", "visible auto"),
        ("herda e rola", "hidden scroll"),
        ("corta e herda", "clip auto"),
        ("herda tudo", "hidden auto"),
        ("herda eixos", "hidden auto"),
        ("forma herda", "hidden scroll"),
        # With no container to take from, an
        # inherited axis is the initial visible.
        ("sem pai", "visible hidden"),
        ("órfão", ""),
    ]


def test_nested_inherit_and_reset_inside_container():
    found = blocks(
        '<div style="overflow: hidden auto">'
        '<div style="overflow-x: inherit">'
        "<p>aninhado</p></div>"
        '<div style="overflow: inherit">'
        "<p>aninhado tudo</p></div>"
        "</div>"
        '<div style="overflow: clip scroll">'
        '<div style="overflow: visible hidden">'
        '<p style="overflow-x: inherit; '
        'overflow-y: visible">resolvido</p>'
        "</div></div>"
        '<div style="overflow: clip">'
        '<p style="overflow-x: visible">reinicia</p>'
        '<p style="overflow-x: visible; '
        'overflow-y: scroll">próprio</p>'
        "</div>")
    assert overflows(found) == [
        # A container's own inherited axis resolves
        # against the container around it before it
        # stamps the blocks inside.
        ("aninhado", "hidden visible"),
        ("aninhado tudo", "hidden auto"),
        # An inherited axis resolved to visible
        # beside a visible axis states no overflow,
        # and the outer container does not stamp
        # over the nearest one's answer.
        ("resolvido", ""),
        # A reset longhand alone does not undo an
        # overflowed container, as the shorthand
        # reset does not; a stated pair of its own
        # wins whole.
        ("reinicia", "clip"),
        ("próprio", "visible scroll"),
    ]


def test_container_longhands_stamp_inner_blocks():
    book = linked(
        '<div class="note"><p>dentro um</p>'
        '<p style="overflow-y: auto">próprio</p>'
        '<div style="overflow-y: clip">'
        "<p>aninhado</p></div></div>"
        "<p>fora</p>",
        ".note { overflow-x: hidden; }")
    assert overflows(book.chapters[0].blocks) == [
        # A container's axis-resolved overflow is
        # stamped on each block inside it, the
        # nearest stated overflow winning whole
        # where containers nest, and a block's own
        # over its container's — the container's
        # other axis does not leak into a block
        # stating its own.
        ("dentro um", "hidden visible"),
        ("próprio", "visible auto"),
        ("aninhado", "visible clip"),
        ("fora", ""),
    ]


def test_list_details_and_figure_longhands():
    found = blocks(
        '<ul style="overflow-y: auto">'
        "<li>item um</li>"
        '<li style="overflow-x: hidden">item dois</li>'
        "</ul>"
        '<details style="overflow-x: hidden">'
        "<summary>rótulo</summary><p>dentro</p>"
        "</details>"
        '<figure style="overflow-y: auto">'
        "<figcaption>legenda</figcaption></figure>")
    items = [(block.kind, str(block), block.overflow)
             for block in found
             if block.kind == "li"]
    assert items == [
        ("li", "item um", "visible auto"),
        ("li", "item dois", "hidden visible"),
    ]
    inner = []
    for block in found:
        for group in (getattr(block, "summary_blocks", []),
                      getattr(block, "blocks", []),
                      getattr(block, "ordered_blocks", [])):
            inner.extend(
                (str(part), part.overflow)
                for part in group
                if isinstance(part, EpubParagraph))
    assert inner == [
        ("rótulo", "hidden visible"),
        ("dentro", "hidden visible"),
        ("legenda", "visible auto"),
    ]


def test_hostile_and_unread_longhands_state_nothing():
    found = blocks(
        '<p style="overflow-x: none">nenhum x</p>'
        '<p style="overflow-y: none">nenhum y</p>'
        '<p style="overflow-x: hidden auto">'
        "duas palavras</p>"
        '<p style="overflow-x: hidden, auto">'
        "vírgula</p>"
        '<p style="overflow-x: url(#b)">referência</p>'
        '<p style="overflow-y: var(--a)">variável</p>'
        '<p style="overflow-x: calc(hidden)">'
        "calculado</p>"
        '<p style="-webkit-overflow-x: hidden">'
        "prefixo</p>"
        '<p style="overflow-x: ">vazio</p>'
        '<p style="overflow-y: bogus">desconhecido</p>'
        '<p style="overflow-x: inherit hidden">'
        "herda junto</p>"
        '<p style="overflow-x: initial hidden">'
        "inicial junto</p>"
        '<p style="overflow-x: hidden; '
        'overflow-x: none">nenhum depois</p>'
        '<p style="overflow: hidden; '
        'overflow-y: var(--a)">variável depois</p>')
    assert overflows(found) == [
        # none is not a value of this property, a
        # longhand naming two keywords or a global
        # keyword beside another is invalid, and
        # functional, prefixed, empty, and unknown
        # values state nothing.
        ("nenhum x", ""),
        ("nenhum y", ""),
        ("duas palavras", ""),
        ("vírgula", ""),
        ("referência", ""),
        ("variável", ""),
        ("calculado", ""),
        ("prefixo", ""),
        ("vazio", ""),
        ("desconhecido", ""),
        ("herda junto", ""),
        ("inicial junto", ""),
        # An invalid longhand takes no part in the
        # cascade: the earlier valid statement
        # stands.
        ("nenhum depois", "hidden visible"),
        ("variável depois", "hidden"),
    ]


def test_scope_exclusions_and_page_frame():
    found = blocks(
        '<p>antes <span style="overflow-x: hidden">'
        "meio</span> depois</p>"
        '<p>antes <img src="x.png" alt="figura" '
        'style="overflow-y: hidden"/> depois</p>'
        '<table style="overflow-x: hidden"><tr>'
        '<td style="overflow-y: hidden">célula</td>'
        "</tr></table>")
    assert overflows(found) == [
        # A longhand on an inline element alone, an
        # image, a table, or a cell is not read: the
        # overflow rides at block level, as the
        # isolation does.
        ("antes meio depois", ""),
        ("antes", ""),
        ("depois", ""),
        ("célula", ""),
    ]
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'style="overflow-x: hidden"><head>'
        "<title>Capítulo</title></head>"
        '<body style="overflow-y: hidden">'
        "<p>prosa</p>"
        '<p style="overflow-x: hidden">quadro</p>'
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", xhtml)]))
    assert overflows(book.chapters[0].blocks) == [
        # The page's own frame is the reader's to
        # choose, under either name.
        ("prosa", ""),
        ("quadro", "hidden visible"),
    ]


def test_reader_revalidates_a_forged_block_value():
    assert normalize_overflow("hidden visible") == (
        "hidden visible")
    assert normalize_overflow("visible auto") == (
        "visible auto")
    assert _overflow_declarations(
        EpubParagraph("x", overflow="hidden visible")) == [
            "overflow:hidden visible"]
    assert _overflow_declarations(
        EpubParagraph("x", overflow="visible auto")) == [
            "overflow:visible auto"]
    # A hand-built block carrying hostile text, or
    # an unresolved inherit axis, can only ever
    # produce the canonical keywords.
    forged = SimpleNamespace(
        overflow="hidden visible; } body { display:none")
    assert _overflow_declarations(forged) == []
    forged = SimpleNamespace(overflow="inherit hidden")
    assert _overflow_declarations(forged) == []
    forged = SimpleNamespace(overflow="HIDDEN VISIBLE")
    assert _overflow_declarations(forged) == [
        "overflow:hidden visible"]
    # The print stylesheet still resets every
    # overflow, so the emitted declaration never
    # reaches paper and clipped text prints.
    print_block = _STYLE.split("@media print{", 1)[1]
    assert "overflow:visible!important" in print_block


def test_plain_text_and_search_are_unchanged():
    found = blocks(
        '<p style="overflow-x: hidden; '
        'overflow-y: auto">palavra procurada</p>')
    assert [str(block) for block in found] == [
        "palavra procurada"]
    assert found[0].overflow == "hidden auto"


def test_html_fallback_reads_longhands_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        "<style>.note { overflow-x: hidden; }"
        "</style>"
        "</head><body>"
        '<p class="note">quadro solto'
        '<div style="overflow-y:clip"><p>dentro'
        '<p style="overflow-x:auto">próprio</div>'
        '<div style="overflow:hidden auto">'
        '<p style="overflow-x:inherit">herda x'
        '<p style="overflow-x:clip;'
        'overflow-y:inherit">herda y</div>'
        '<ul style="overflow-y:scroll">'
        "<li>item solto"
        "<li>outro item</ul>"
        "<p>fora</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block), block.overflow)
            for block in book.chapters[0].blocks] == [
        ("p", "quadro solto", "hidden visible"),
        ("p", "dentro", "visible clip"),
        ("p", "próprio", "auto visible"),
        # An inherited axis takes that axis of the
        # enclosing container's overflow in the
        # fallback too.
        ("p", "herda x", "hidden visible"),
        ("p", "herda y", "clip auto"),
        ("li", "item solto", "visible scroll"),
        ("li", "outro item", "visible scroll"),
        ("p", "fora", ""),
    ]
