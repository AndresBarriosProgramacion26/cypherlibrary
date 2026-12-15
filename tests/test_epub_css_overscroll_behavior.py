"""EPUB CSS overscroll-behavior: the contained
scroll a book asks of a scrolling panel
(``.panel { overflow: auto;
overscroll-behavior: contain; }``, so reaching
the panel's edge does not chain the gesture to
the page around it) and its
``overscroll-behavior-x``/
``overscroll-behavior-y`` longhands used to
flatten to the reader's plain column; the
overflow and the scroll behaviour rode, the
overscroll behaviour did not. The reader now
reads the shorthand and the longhands inline and
from the chapter's stylesheets as one property
family under the same cascade as the isolation,
each axis cascading on its own: the shorthand
states both axes, a longhand its one axis — the
other keeping its initial ``auto`` where nothing
states it — declaration order deciding within a
block, specificity and source order across
rules, and ``!important`` winning its axis under
either name, so a later longhand overrides the
shorthand's axis beside it and a later shorthand
overrides both axes. The pair rides reduced to
one canonical keyword, or two — the horizontal
and vertical keywords, each ``auto``,
``contain``, or ``none`` — and no CSS text
reaches the page. ``auto`` is the initial value
and chains as usual, so an all-``auto`` value
rides as the reset it is; a longhand reset
(``auto``, ``initial``, or ``unset``) wins its
axis beside the other axis's keyword, and both
axes ending ``auto`` state no overscroll
behaviour; a longhand ``inherit`` takes only its
axis of the enclosing container's stamped
overscroll behaviour. ``smooth`` is not a value
of this property in CSS, so a stated ``smooth``
is an invalid declaration that takes no part in
the cascade, and ``url()``, ``var()``,
``calc()``, more than two keywords in the
shorthand, more than one in a longhand, and any
other value likewise state nothing, an earlier
valid statement standing. In a browser the
property does not inherit and applies to inline
elements and images too; this reader carries it
at block level all the same, as it carries the
isolation — a container's overscroll behaviour
is stamped on each text block inside it, the
nearest stated overscroll behaviour winning
whole, a block's own over its container's, and
an overscroll behaviour stated on an inline
element, an image, the page frame, a table, or
a cell states nothing; a reset meant to let one
block inside a contained panel chain again does
not ride, the containment only shows where the
block is a scroll container — a stated
``overflow: scroll`` or ``auto`` whose contents
exceed the box the reader gives it — so an
overscroll behaviour on a plain block changes
nothing visible, the plain text and search never
see it, and the print stylesheet's reset still
wins over the emitted declaration.
"""

from types import SimpleNamespace

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import (
    EpubParagraph, normalize_overscroll_behavior)
from cypherlibrary.reader import (
    _STYLE, _block_html,
    _overscroll_behavior_declarations,
    _segments_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def behaviours(found):
    return [(str(block), block.overscroll_behavior)
            for block in found]


def test_inline_and_stylesheet_overscroll_behavior():
    book = linked(
        '<p class="panel">painel contido</p>'
        '<p style="overscroll-behavior: none">'
        "destaque</p>"
        '<p style="overscroll-behavior-y: contain">'
        "vertical</p>"
        "<p>prosa comum</p>",
        ".panel { overflow: auto; "
        "overscroll-behavior: contain; }")
    found = book.chapters[0].blocks
    assert behaviours(found) == [
        ("painel contido", "contain"),
        ("destaque", "none"),
        # A longhand states its one axis, the
        # other keeping its initial auto.
        ("vertical", "auto contain"),
        ("prosa comum", ""),
    ]
    # The panel keeps the overflow that makes it a
    # scroll container beside the containment.
    assert found[0].overflow == "auto"
    html = _block_html(found[1], _segments_html(found[1].segments))
    assert html == (
        '<p style="overscroll-behavior:none">'
        "destaque</p>")


def test_values_ride_canonically_and_resets_alone():
    found = blocks(
        '<p style="overscroll-behavior: CONTAIN">'
        "maiúsculas</p>"
        '<p style="overscroll-behavior:  contain   none  ">'
        "espaços</p>"
        '<p style="overscroll-behavior-x: none; '
        'overscroll-behavior-y: none">iguais</p>'
        '<p style="overscroll-behavior-x: auto; '
        'overscroll-behavior-y: contain">misto</p>'
        '<p style="overscroll-behavior: auto">'
        "automático</p>"
        '<p style="overscroll-behavior: initial">'
        "inicial</p>"
        '<p style="overscroll-behavior: unset">'
        "desfeito</p>")
    assert behaviours(found) == [
        # Keywords are case-insensitive in CSS and
        # ride in their canonical lowercase form,
        # the horizontal keyword before the
        # vertical.
        ("maiúsculas", "contain"),
        ("espaços", "contain none"),
        # Two equal axes ride as the one keyword
        # they name.
        ("iguais", "none"),
        # An auto axis beside a stated one is kept
        # as stated.
        ("misto", "auto contain"),
        # Auto is the initial value: it chains as
        # usual and rides as none, as initial and
        # unset do.
        ("automático", ""),
        ("inicial", ""),
        ("desfeito", ""),
    ]


def test_declaration_order_shorthand_vs_longhand():
    found = blocks(
        '<p style="overscroll-behavior: contain; '
        'overscroll-behavior-y: none">depois eixo</p>'
        '<p style="overscroll-behavior-y: none; '
        'overscroll-behavior: contain">depois forma</p>'
        '<p style="overscroll-behavior-x: none; '
        'overscroll-behavior: contain auto">'
        "forma vence</p>"
        '<p style="overscroll-behavior: contain auto; '
        'overscroll-behavior-x: none">eixo vence</p>'
        '<p style="overscroll-behavior-x: contain; '
        'overscroll-behavior-y: none; '
        'overscroll-behavior: auto">forma final</p>'
        '<p style="overscroll-behavior: auto; '
        'overscroll-behavior-x: contain; '
        'overscroll-behavior-y: none">eixos finais</p>'
        '<p style="overscroll-behavior: contain; '
        'overscroll-behavior-x: bogus">'
        "inválido depois</p>"
        '<p style="overscroll-behavior-x: contain; '
        'overscroll-behavior: bogus">forma inválida</p>')
    assert behaviours(found) == [
        # Within one block the shorthand and the
        # longhands cascade in declaration order: a
        # later longhand overrides only its axis, a
        # later shorthand overrides both.
        ("depois eixo", "contain none"),
        ("depois forma", "contain"),
        ("forma vence", "contain auto"),
        ("eixo vence", "none auto"),
        ("forma final", ""),
        ("eixos finais", "contain none"),
        # An unread value states nothing and the
        # earlier valid statement stands, under
        # either name.
        ("inválido depois", "contain"),
        ("forma inválida", "contain auto"),
    ]


def test_stylesheet_specificity_and_source_order():
    book = linked(
        '<p class="a b">um</p>'
        '<p class="c d">dois</p>'
        '<p id="z" class="a">três</p>'
        '<p class="late">quatro</p>'
        '<p class="early">cinco</p>'
        '<p class="a" style="overscroll-behavior-y: none">'
        "seis</p>"
        '<p class="a" style="overscroll-behavior: auto">'
        "sete</p>"
        '<p class="b" style="overscroll-behavior: contain">'
        "oito</p>",
        ".a { overscroll-behavior: contain; }"
        ".b { overscroll-behavior-x: none; }"
        ".c { overscroll-behavior-x: none; }"
        ".d { overscroll-behavior: contain; }"
        "#z { overscroll-behavior-x: auto; }"
        ".late { overscroll-behavior-x: auto; }"
        ".late { overscroll-behavior: contain; }"
        ".early { overscroll-behavior: contain; }"
        ".early { overscroll-behavior-x: auto; }")
    assert behaviours(book.chapters[0].blocks) == [
        # Equal specificity across rules: source
        # order decides each axis, so the later
        # longhand overrides the shorthand's axis
        # and the later shorthand overrides both.
        ("um", "none contain"),
        ("dois", "contain"),
        # An id longhand beats a class shorthand on
        # its axis; the other axis keeps the class
        # shorthand's keyword.
        ("três", "auto contain"),
        ("quatro", "contain"),
        ("cinco", "auto contain"),
        # A normal inline longhand beats the
        # stylesheet shorthand on its axis alone; a
        # normal inline shorthand beats the
        # stylesheet on both.
        ("seis", "contain none"),
        ("sete", ""),
        ("oito", "contain"),
    ]


def test_important_wins_its_axis_under_either_name():
    book = linked(
        '<p class="x" style="overscroll-behavior-x: contain">'
        "um</p>"
        '<p class="x" style="overscroll-behavior-x: contain '
        '!important">dois</p>'
        '<p class="y" style="overscroll-behavior: contain">'
        "três</p>"
        '<p class="y" style="overscroll-behavior: contain '
        '!important">quatro</p>'
        '<p class="z">cinco</p>'
        '<p class="w">seis</p>'
        '<p style="overscroll-behavior-x: contain !important; '
        'overscroll-behavior: none">sete</p>'
        '<p style="overscroll-behavior: none; '
        'overscroll-behavior-x: contain !important; '
        'overscroll-behavior-x: auto">oito</p>',
        ".x { overscroll-behavior: none !important; }"
        ".y { overscroll-behavior-x: none !important; }"
        ".z { overscroll-behavior: contain; "
        "overscroll-behavior-y: none !important; }"
        ".w { overscroll-behavior-y: none !important; "
        "overscroll-behavior: contain; }")
    assert behaviours(book.chapters[0].blocks) == [
        # A stylesheet !important shorthand beats a
        # normal inline longhand on both axes; an
        # inline !important longhand takes its axis
        # back, the other keeping the stylesheet's.
        ("um", "none"),
        ("dois", "contain none"),
        # A stylesheet !important longhand beats a
        # normal inline shorthand on its axis; an
        # inline !important shorthand beats it on
        # both.
        ("três", "none contain"),
        ("quatro", "contain"),
        # Within one rule an !important longhand
        # wins its axis wherever it sits.
        ("cinco", "contain none"),
        ("seis", "contain none"),
        # Within one inline block the same: the
        # !important axis stands over a later
        # shorthand and a later longhand alike.
        ("sete", "contain none"),
        ("oito", "contain none"),
    ]


def test_longhand_resets_win_their_axis():
    book = linked(
        '<p style="overscroll-behavior: contain; '
        'overscroll-behavior-x: auto">um</p>'
        '<p style="overscroll-behavior: contain; '
        'overscroll-behavior-y: initial">dois</p>'
        '<p style="overscroll-behavior: none; '
        'overscroll-behavior-x: unset">três</p>'
        '<p style="overscroll-behavior-x: initial; '
        'overscroll-behavior-y: contain">quatro</p>'
        '<p style="overscroll-behavior-x: auto; '
        'overscroll-behavior-y: auto">cinco</p>'
        '<p style="overscroll-behavior-x: initial">seis</p>'
        '<p class="note" style="overscroll-behavior-x: auto">'
        "sete</p>"
        '<p class="note" style="overscroll-behavior-y: unset">'
        "oito</p>"
        '<p class="imp" style="overscroll-behavior-x: auto">'
        "nove</p>",
        ".note { overscroll-behavior: contain; }"
        ".imp { overscroll-behavior: contain !important; }")
    assert behaviours(book.chapters[0].blocks) == [
        # A longhand reset — auto, initial, or
        # unset — sets its axis auto beside the
        # other axis's stated keyword, winning its
        # cascade axis-wise.
        ("um", "auto contain"),
        ("dois", "contain auto"),
        ("três", "auto none"),
        ("quatro", "auto contain"),
        # Both axes ending auto state no overscroll
        # behaviour, as the all-auto shorthand
        # does.
        ("cinco", ""),
        ("seis", ""),
        # A reset longhand beats the stylesheet
        # shorthand on its axis, but not a
        # stylesheet !important.
        ("sete", "auto contain"),
        ("oito", "contain auto"),
        ("nove", "contain"),
    ]


def test_longhand_inherit_takes_its_axis():
    found = blocks(
        '<div style="overscroll-behavior: contain none">'
        '<p style="overscroll-behavior-x: inherit">'
        "herda x</p>"
        '<p style="overscroll-behavior-y: inherit">'
        "herda y</p>"
        '<p style="overscroll-behavior-x: inherit; '
        'overscroll-behavior-y: auto">herda e solta</p>'
        '<p style="overscroll-behavior-x: none; '
        'overscroll-behavior-y: inherit">trava e herda</p>'
        '<p style="overscroll-behavior: inherit">'
        "herda tudo</p>"
        '<p style="overscroll-behavior-x: inherit; '
        'overscroll-behavior-y: inherit">herda eixos</p>'
        '<p style="overscroll-behavior: inherit; '
        'overscroll-behavior-y: auto">forma herda</p>'
        "</div>"
        '<p style="overscroll-behavior-x: inherit; '
        'overscroll-behavior-y: contain">sem pai</p>'
        '<p style="overscroll-behavior-y: inherit">órfão</p>')
    assert behaviours(found) == [
        # A longhand inherit takes only its axis of
        # the container's stamped overscroll
        # behaviour; the other axis keeps its own
        # stated keyword, or its initial auto where
        # nothing states it.
        ("herda x", "contain auto"),
        ("herda y", "auto none"),
        ("herda e solta", "contain auto"),
        ("trava e herda", "none"),
        ("herda tudo", "contain none"),
        ("herda eixos", "contain none"),
        ("forma herda", "contain auto"),
        # With no container to take from, an
        # inherited axis is the initial auto.
        ("sem pai", "auto contain"),
        ("órfão", ""),
    ]


def test_nested_inherit_and_reset_inside_container():
    found = blocks(
        '<div style="overscroll-behavior: contain none">'
        '<div style="overscroll-behavior-x: inherit">'
        "<p>aninhado</p></div>"
        '<div style="overscroll-behavior: inherit">'
        "<p>aninhado tudo</p></div>"
        "</div>"
        '<div style="overscroll-behavior: none contain">'
        '<div style="overscroll-behavior: auto none">'
        '<p style="overscroll-behavior-x: inherit; '
        'overscroll-behavior-y: auto">resolvido</p>'
        "</div></div>"
        '<div style="overscroll-behavior: contain">'
        '<p style="overscroll-behavior-x: auto">'
        "reinicia</p>"
        '<p style="overscroll-behavior-x: auto; '
        'overscroll-behavior-y: none">próprio</p>'
        "</div>")
    assert behaviours(found) == [
        # A container's own inherited axis resolves
        # against the container around it before it
        # stamps the blocks inside.
        ("aninhado", "contain auto"),
        ("aninhado tudo", "contain none"),
        # An inherited axis resolved to auto beside
        # an auto axis states no overscroll
        # behaviour, and the outer container does
        # not stamp over the nearest one's answer.
        ("resolvido", ""),
        # A reset longhand alone does not undo a
        # contained container, as the shorthand
        # reset does not; a stated pair of its own
        # wins whole.
        ("reinicia", "contain"),
        ("próprio", "auto none"),
    ]


def test_container_stamps_inner_blocks():
    book = linked(
        '<div class="panel"><p>dentro um</p>'
        '<p style="overscroll-behavior-y: none">'
        "próprio</p>"
        '<div style="overscroll-behavior-y: none">'
        "<p>aninhado</p></div></div>"
        "<p>fora</p>",
        ".panel { overscroll-behavior-x: contain; }")
    assert behaviours(book.chapters[0].blocks) == [
        # A container's axis-resolved overscroll
        # behaviour is stamped on each block inside
        # it, the nearest stated overscroll
        # behaviour winning whole where containers
        # nest, and a block's own over its
        # container's — the container's other axis
        # does not leak into a block stating its
        # own.
        ("dentro um", "contain auto"),
        ("próprio", "auto none"),
        ("aninhado", "auto none"),
        ("fora", ""),
    ]


def test_list_details_and_figure():
    found = blocks(
        '<ul style="overscroll-behavior-y: none">'
        "<li>item um</li>"
        '<li style="overscroll-behavior-x: contain">'
        "item dois</li>"
        "</ul>"
        '<details style="overscroll-behavior-x: contain">'
        "<summary>rótulo</summary><p>dentro</p>"
        "</details>"
        '<figure style="overscroll-behavior-y: none">'
        "<figcaption>legenda</figcaption></figure>")
    items = [(block.kind, str(block),
              block.overscroll_behavior)
             for block in found
             if block.kind == "li"]
    assert items == [
        ("li", "item um", "auto none"),
        ("li", "item dois", "contain auto"),
    ]
    inner = []
    for block in found:
        for group in (getattr(block, "summary_blocks", []),
                      getattr(block, "blocks", []),
                      getattr(block, "ordered_blocks", [])):
            inner.extend(
                (str(part), part.overscroll_behavior)
                for part in group
                if isinstance(part, EpubParagraph))
    assert inner == [
        ("rótulo", "contain auto"),
        ("dentro", "contain auto"),
        ("legenda", "auto none"),
    ]


def test_hostile_and_unread_values_state_nothing():
    found = blocks(
        '<p style="overscroll-behavior: smooth">'
        "desliza</p>"
        '<p style="overscroll-behavior: contain none auto">'
        "três palavras</p>"
        '<p style="overscroll-behavior-x: contain none">'
        "eixo duplo</p>"
        '<p style="overscroll-behavior: inherit contain">'
        "global ao lado</p>"
        '<p style="overscroll-behavior: url(#b)">'
        "referência</p>"
        '<p style="overscroll-behavior: var(--a)">'
        "variável</p>"
        '<p style="overscroll-behavior: calc(contain)">'
        "calculado</p>"
        '<p style="-webkit-overscroll-behavior: contain">'
        "prefixo</p>"
        '<p style="overscroll-behavior-block: contain">'
        "lógico</p>"
        '<p style="overscroll-behavior: ">vazio</p>'
        '<p style="overscroll-behavior: bogus">'
        "desconhecido</p>"
        '<p style="overscroll-behavior: contain; '
        'overscroll-behavior: smooth">antes válido</p>'
        '<p>antes <span style="overscroll-behavior: '
        'contain">meio</span> depois</p>'
        '<p>antes <img src="x.png" alt="figura" '
        'style="overscroll-behavior: contain"/> depois</p>'
        '<table style="overscroll-behavior: contain"><tr>'
        '<td style="overscroll-behavior: contain">'
        "célula</td>"
        "</tr></table>")
    assert behaviours(found) == [
        # Smooth is not a value of this property,
        # so it states nothing and takes no part in
        # the cascade.
        ("desliza", ""),
        # One invalid component invalidates the
        # whole declaration, as in CSS.
        ("três palavras", ""),
        ("eixo duplo", ""),
        ("global ao lado", ""),
        ("referência", ""),
        ("variável", ""),
        ("calculado", ""),
        ("prefixo", ""),
        # The logical longhands are not read.
        ("lógico", ""),
        ("vazio", ""),
        ("desconhecido", ""),
        ("antes válido", "contain"),
        # An overscroll behaviour on an inline
        # element alone, an image, a table, or a
        # cell is not read: it rides at block
        # level, as the isolation does.
        ("antes meio depois", ""),
        ("antes", ""),
        ("depois", ""),
        ("célula", ""),
    ]


def test_page_frame_is_not_read():
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'style="overscroll-behavior: contain"><head>'
        "<title>Capítulo</title></head>"
        '<body style="overscroll-behavior: contain">'
        "<p>prosa</p>"
        '<p style="overscroll-behavior: contain">'
        "quadro</p>"
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", xhtml)]))
    assert behaviours(book.chapters[0].blocks) == [
        # The page's own frame is the reader's to
        # choose.
        ("prosa", ""),
        ("quadro", "contain"),
    ]


def test_reader_revalidates_a_forged_block_value():
    assert normalize_overscroll_behavior(
        "contain") == "contain"
    assert normalize_overscroll_behavior(
        " CONTAIN  NONE ") == "contain none"
    assert normalize_overscroll_behavior(
        "none none") == "none"
    assert normalize_overscroll_behavior(
        "auto contain") == "auto contain"
    assert normalize_overscroll_behavior("auto") == ""
    assert normalize_overscroll_behavior(
        "auto auto") == ""
    assert normalize_overscroll_behavior("smooth") == ""
    assert normalize_overscroll_behavior("initial") == ""
    assert normalize_overscroll_behavior("unset") == ""
    assert normalize_overscroll_behavior("inherit") == ""
    assert normalize_overscroll_behavior(
        "contain none auto") == ""
    assert normalize_overscroll_behavior("url(x)") == ""
    assert normalize_overscroll_behavior(
        "contain; background:url(x)") == ""
    assert normalize_overscroll_behavior(None) == ""
    assert _overscroll_behavior_declarations(
        EpubParagraph(
            "x", overscroll_behavior="contain none")) == [
                "overscroll-behavior:contain none"]
    assert _overscroll_behavior_declarations(
        EpubParagraph("x")) == []
    # A hand-built block carrying hostile text can
    # only ever produce the canonical keywords.
    forged = SimpleNamespace(
        overscroll_behavior="contain; } body { display:none")
    assert _overscroll_behavior_declarations(forged) == []
    forged = SimpleNamespace(
        overscroll_behavior="CONTAIN")
    assert _overscroll_behavior_declarations(forged) == [
        "overscroll-behavior:contain"]
    # The print stylesheet still resets every
    # overscroll behaviour, so the emitted
    # declaration never reaches paper.
    print_block = _STYLE.split("@media print{", 1)[1]
    assert "overscroll-behavior:auto!important" in print_block


def test_plain_text_and_search_are_unchanged():
    found = blocks(
        '<p style="overscroll-behavior: contain">'
        "palavra procurada</p>")
    assert [str(block) for block in found] == [
        "palavra procurada"]
    assert found[0].overscroll_behavior == "contain"


def test_html_fallback_reads_it_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        "<style>.panel { overscroll-behavior: contain; }"
        "</style>"
        "</head><body>"
        '<p class="panel">quadro solto'
        '<div style="overscroll-behavior:contain none">'
        "<p>dentro"
        '<p style="overscroll-behavior-x:inherit">'
        "herda</div>"
        '<div style="overscroll-behavior:contain">'
        '<ul style="overscroll-behavior:none">'
        "<li>item aninhado</ul></div>"
        '<ul style="overscroll-behavior-y:none">'
        "<li>item solto"
        "<li>outro item</ul>"
        "<p>fora</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block),
             block.overscroll_behavior)
            for block in book.chapters[0].blocks] == [
        ("p", "quadro solto", "contain"),
        ("p", "dentro", "contain none"),
        # A longhand inherit in the fallback takes
        # its axis of the container's overscroll
        # behaviour the same way.
        ("p", "herda", "contain auto"),
        # The list inside the container is the
        # nearer stated overscroll behaviour, so it
        # wins over the div's.
        ("li", "item aninhado", "none"),
        ("li", "item solto", "auto none"),
        ("li", "outro item", "auto none"),
        ("p", "fora", ""),
    ]
