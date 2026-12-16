"""EPUB CSS touch-action: which gestures the
browser itself handles over a block and
which are left to the page (``.panel
{ touch-action: none; }`` over a panel that
handles its own dragging, ``manipulation``
where panning and pinch-zoom stay but
double-tap zoom goes, ``pan-x``/``pan-y``
and their one-direction kin where only one
axis scrolls, ``pinch-zoom`` where only the
pinch zooms) used to flatten to the
browser's own handling of every gesture;
the panel's text selection rode, its touch
action did not. The reader now reads
``touch-action`` from inline styles and the
chapter's stylesheets under the same
cascade as the text selection, reduced to
its canonical form, and no CSS text reaches
the page. ``auto`` is the initial value, the
browser's own handling, so it rides as the
reset it is; ``auto``, ``none``, and
``manipulation`` each stand alone, while
the pan and pinch keywords combine — at
most one x pan and one y pan beside an
optional ``pinch-zoom`` — and a combination
rides in canonical order (x pan, y pan,
``pinch-zoom``) however the book ordered
it. A ``url()``, a length, a duplicate or
conflicting pan such as ``pan-x pan-left``,
a standalone keyword beside another,
``revert``, ``var()``, ``calc()``, a
vendor-prefixed spelling, and any other
value are invalid declarations that take no
part in the cascade — nothing is fetched.
The property does not inherit in a browser:
the gestures allowed over a block are the
intersection of the values on it and its
ancestors up to the scrolling box. This
reader carries it at block level all the
same — a container's touch action is
stamped on each text block inside it, the
nearest stated value winning whole, a
block's own over its container's, and a
touch action stated on an inline element
or an image alone is not read. A stated
``auto``, ``initial``, or ``unset`` —
``unset`` states the initial value here,
as the property does not inherit — resets
the touch action away, winning its cascade,
and neither undoes a container around the
block; ``inherit`` takes the enclosing
container's touch action where that is
stamped. A stated ``none`` only changes
which gestures the browser handles over
that block in the reader; the words stay
on the page, in search, and in the plain
text, the reader's own controls outside
the block are unaffected, a touch action
on the page frame, an inline element, an
image, a table, or a cell states nothing,
and the print stylesheet resets it to
``auto``.
"""

from types import SimpleNamespace

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import (
    EpubParagraph, normalize_touch_action)
from cypherlibrary.reader import (
    _STYLE, _block_html,
    _touch_action_declarations, _segments_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def actions(found):
    return [(str(block), block.touch_action)
            for block in found]


def test_inline_and_stylesheet_touch_action():
    book = linked(
        '<div style="user-select: none">'
        '<p class="panel">painel arrastável</p>'
        '<p style="touch-action: manipulation">'
        "sem zoom duplo</p>"
        "<p>prosa comum</p></div>",
        ".panel { touch-action: none; }")
    found = book.chapters[0].blocks
    assert actions(found) == [
        ("painel arrastável", "none"),
        ("sem zoom duplo", "manipulation"),
        ("prosa comum", ""),
    ]
    # The panel keeps the container's text
    # selection beside its touch action.
    assert found[0].user_select == "none"
    html = _block_html(found[0], _segments_html(found[0].segments))
    assert "touch-action:none" in html
    html = _block_html(found[1], _segments_html(found[1].segments))
    assert "touch-action:manipulation" in html


def test_values_ride_canonically_and_resets_alone():
    found = blocks(
        '<p style="touch-action: NONE">maiúsculas</p>'
        '<p style="touch-action:  pan-x  ">horizontal</p>'
        '<p style="touch-action: pinch-zoom">pinça</p>'
        '<p style="touch-action: auto">comum</p>'
        '<p style="touch-action: initial">inicial</p>'
        '<p style="touch-action: unset">desfeito</p>')
    assert actions(found) == [
        # The keywords are case-insensitive in
        # CSS and ride in their canonical
        # lowercase form.
        ("maiúsculas", "none"),
        ("horizontal", "pan-x"),
        ("pinça", "pinch-zoom"),
        # Auto is the initial value: the
        # browser's own handling, riding as
        # no stated touch action, as initial
        # does; unset states the initial
        # value too, as the property does not
        # inherit, so it rides as none either.
        ("comum", ""),
        ("inicial", ""),
        ("desfeito", ""),
    ]


def test_combinations_normalize_to_canonical_order():
    found = blocks(
        '<p style="touch-action: pinch-zoom pan-y '
        'pan-left">reordenado</p>'
        '<p style="touch-action: pan-down pan-right">'
        "dois eixos</p>"
        '<p style="touch-action: pan-x pan-y '
        'pinch-zoom">completo</p>'
        '<p style="touch-action: PAN-UP">para cima</p>')
    assert actions(found) == [
        # A combination rides x pan, y pan,
        # pinch-zoom however the book ordered
        # it.
        ("reordenado", "pan-left pan-y pinch-zoom"),
        ("dois eixos", "pan-right pan-down"),
        # The full combination rides as
        # stated, not folded into the
        # manipulation keyword.
        ("completo", "pan-x pan-y pinch-zoom"),
        ("para cima", "pan-up"),
    ]
    html = _block_html(found[0], _segments_html(found[0].segments))
    assert "touch-action:pan-left pan-y pinch-zoom" in html


def test_cascade_specificity_source_order_and_important():
    book = linked(
        '<p class="x" style="touch-action: auto">um</p>'
        '<p class="y" style="touch-action: auto">dois</p>'
        '<p class="y" style="touch-action: auto '
        '!important">três</p>'
        '<p id="z" class="x">quatro</p>'
        '<p class="late">cinco</p>'
        '<p class="early">seis</p>'
        '<p style="touch-action: none; '
        'touch-action: pan-x">sete</p>'
        '<p style="touch-action: none; '
        'touch-action: bogus">oito</p>'
        '<p style="touch-action: none; '
        'touch-action: pan-x pan-left">nove</p>'
        '<p class="imp" style="touch-action: auto">dez</p>',
        ".x { touch-action: none; }"
        ".y { touch-action: pan-y !important; }"
        "#z { touch-action: manipulation; }"
        ".late { touch-action: auto; }"
        ".late { touch-action: none; }"
        ".early { touch-action: none; }"
        ".early { touch-action: auto; }"
        ".imp { touch-action: pinch-zoom !important; }")
    assert actions(book.chapters[0].blocks) == [
        # A stated auto overrides the stylesheet
        # touch action.
        ("um", ""),
        # A stylesheet !important beats a normal
        # inline auto; an inline !important
        # beats everything.
        ("dois", "pan-y"),
        ("três", ""),
        # An id rule beats a class rule.
        ("quatro", "manipulation"),
        # Equal specificity: the later rule in
        # source order wins, reset included.
        ("cinco", "none"),
        ("seis", ""),
        # Within one block the last valid
        # statement wins; an unread one states
        # nothing and the earlier touch action
        # stands.
        ("sete", "pan-x"),
        ("oito", "none"),
        ("nove", "none"),
        # A stylesheet !important beats a normal
        # inline reset too.
        ("dez", "pinch-zoom"),
    ]


def test_resets_and_inherit():
    found = blocks(
        '<div style="touch-action: none">'
        '<p style="touch-action: inherit">herda</p>'
        '<p style="touch-action: unset">desfaz</p>'
        '<p style="touch-action: initial">reinicia</p>'
        '<p style="touch-action: auto">comum</p>'
        '<p style="touch-action: pan-x">próprio</p>'
        "</div>"
        '<p style="touch-action: inherit">sem pai</p>')
    assert actions(found) == [
        # The touch action is carried at block
        # level: inherit takes the container's
        # stamped value; a stated reset
        # removes only the block's own value,
        # not the container's, unset stating
        # the initial auto here as the
        # property does not inherit.
        ("herda", "none"),
        ("desfaz", "none"),
        ("reinicia", "none"),
        ("comum", "none"),
        # A block's own value escapes the none
        # container whole.
        ("próprio", "pan-x"),
        ("sem pai", ""),
    ]


def test_nested_inherit_and_own_value_inside_container():
    found = blocks(
        '<div style="touch-action: none">'
        '<div style="touch-action: inherit">'
        "<p>aninhado</p></div>"
        '<div style="touch-action: auto">'
        '<p style="touch-action: inherit">herda perto</p>'
        '<p style="touch-action: pan-y">próprio</p>'
        "</div></div>")
    assert actions(found) == [
        # A container's own inherit resolves
        # against the container around it
        # before it stamps the blocks inside.
        ("aninhado", "none"),
        # A nearer container stating only the
        # reset states no touch action of its
        # own, so the outer container's value
        # still stamps the blocks inside it,
        # and a block's own value stands
        # beside it.
        ("herda perto", "none"),
        ("próprio", "pan-y"),
    ]


def test_container_stamps_inner_blocks():
    book = linked(
        '<div class="panels"><p>dentro um</p>'
        '<p style="touch-action: auto">próprio</p>'
        '<div style="touch-action: pan-x pinch-zoom">'
        "<p>aninhado</p></div></div>"
        "<p>fora</p>",
        ".panels { touch-action: none; }")
    assert actions(book.chapters[0].blocks) == [
        # A container's touch action is stamped
        # on each block inside it; a block's
        # own reset removes only its own
        # value, not the container's, and the
        # nearest stated value wins whole.
        ("dentro um", "none"),
        ("próprio", "none"),
        ("aninhado", "pan-x pinch-zoom"),
        ("fora", ""),
    ]


def test_list_details_and_figure():
    found = blocks(
        '<ul style="touch-action: none">'
        "<li>item um</li>"
        '<li style="touch-action: auto">item dois</li>'
        "</ul>"
        '<details style="touch-action: manipulation">'
        "<summary>rótulo</summary><p>dentro</p>"
        "</details>"
        '<figure style="touch-action: pan-y">'
        "<figcaption>legenda</figcaption></figure>")
    items = [(block.kind, str(block), block.touch_action)
             for block in found
             if block.kind == "li"]
    assert items == [
        ("li", "item um", "none"),
        # The item's own reset removes only its
        # own value, not the list's.
        ("li", "item dois", "none"),
    ]
    inner = []
    for block in found:
        for group in (getattr(block, "summary_blocks", []),
                      getattr(block, "blocks", []),
                      getattr(block, "ordered_blocks", [])):
            inner.extend(
                (str(part), part.touch_action)
                for part in group
                if isinstance(part, EpubParagraph))
    assert inner == [
        ("rótulo", "manipulation"),
        ("dentro", "manipulation"),
        ("legenda", "pan-y"),
    ]


def test_hostile_and_unread_values_state_nothing():
    found = blocks(
        '<p style="touch-action: url(x)">imagem</p>'
        '<p style="touch-action: pan-x pan-left">'
        "conflito x</p>"
        '<p style="touch-action: pan-y pan-up">'
        "conflito y</p>"
        '<p style="touch-action: pan-x pan-x">'
        "duplicado</p>"
        '<p style="touch-action: pinch-zoom '
        'pinch-zoom">pinça dupla</p>'
        '<p style="touch-action: auto pan-x">'
        "auto ao lado</p>"
        '<p style="touch-action: none pan-x">'
        "none ao lado</p>"
        '<p style="touch-action: manipulation '
        'pinch-zoom">manipulação ao lado</p>'
        '<p style="touch-action: inherit pan-x">'
        "global ao lado</p>"
        '<p style="touch-action: 2px">comprimento</p>'
        '<p style="touch-action: revert">revertido</p>'
        '<p style="touch-action: var(--a)">variável</p>'
        '<p style="touch-action: calc(pan-x)">'
        "calculado</p>"
        '<p style="-ms-touch-action: none">prefixo</p>'
        '<p style="user-select: none">seleção</p>'
        '<p style="touch-action: ">vazio</p>'
        '<p style="touch-action: bogus">desconhecido</p>'
        '<p style="touch-action: none; '
        'touch-action: bogus">antes válido</p>'
        '<p>antes <span style="touch-action: none">'
        "meio</span> depois</p>"
        '<p>antes <img src="x.png" alt="figura" '
        'style="touch-action: none"/> depois</p>'
        '<table style="touch-action: none"><tr>'
        '<td style="touch-action: none">célula</td>'
        "</tr></table>")
    assert actions(found) == [
        # One invalid component invalidates the
        # whole declaration, as in CSS; a
        # vendor-prefixed spelling is not read
        # either, and nothing is fetched.
        ("imagem", ""),
        ("conflito x", ""),
        ("conflito y", ""),
        ("duplicado", ""),
        ("pinça dupla", ""),
        ("auto ao lado", ""),
        ("none ao lado", ""),
        ("manipulação ao lado", ""),
        ("global ao lado", ""),
        ("comprimento", ""),
        ("revertido", ""),
        ("variável", ""),
        ("calculado", ""),
        ("prefixo", ""),
        # The text selection is not read here;
        # only the touch action is.
        ("seleção", ""),
        ("vazio", ""),
        ("desconhecido", ""),
        ("antes válido", "none"),
        # A touch action on an inline element
        # alone, an image, a table, or a cell
        # is not read: it rides at block
        # level.
        ("antes meio depois", ""),
        ("antes", ""),
        ("depois", ""),
        ("célula", ""),
    ]


def test_page_frame_is_not_read():
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'style="touch-action: none"><head>'
        "<title>Capítulo</title></head>"
        '<body style="touch-action: none">'
        "<p>prosa</p>"
        '<p style="touch-action: none">quadro</p>'
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", xhtml)]))
    assert actions(book.chapters[0].blocks) == [
        # The page's own frame is the reader's
        # to choose: a book cannot take over
        # every gesture in the chapter from
        # the frame.
        ("prosa", ""),
        ("quadro", "none"),
    ]


def test_reader_revalidates_a_forged_block_value():
    assert normalize_touch_action("none") == "none"
    assert normalize_touch_action(
        " MANIPULATION ") == "manipulation"
    assert normalize_touch_action(
        "pinch-zoom pan-left") == "pan-left pinch-zoom"
    assert normalize_touch_action("auto") == ""
    assert normalize_touch_action("initial") == ""
    assert normalize_touch_action("unset") == ""
    assert normalize_touch_action("inherit") == ""
    assert normalize_touch_action("revert") == ""
    assert normalize_touch_action("pan-x pan-right") == ""
    assert normalize_touch_action("none pan-x") == ""
    assert normalize_touch_action(
        "none; background:url(x)") == ""
    assert normalize_touch_action(None) == ""
    assert _touch_action_declarations(
        EpubParagraph("x", touch_action="none")) == [
            "touch-action:none"]
    assert _touch_action_declarations(
        EpubParagraph("x")) == []
    # A hand-built block carrying hostile text
    # can only ever produce the canonical
    # form.
    forged = SimpleNamespace(
        touch_action="none; } body { display:none")
    assert _touch_action_declarations(forged) == []
    forged = SimpleNamespace(
        touch_action="PINCH-ZOOM PAN-Y")
    assert _touch_action_declarations(forged) == [
        "touch-action:pan-y pinch-zoom"]
    forged = SimpleNamespace(touch_action="auto")
    assert _touch_action_declarations(forged) == []
    # The print stylesheet still resets every
    # touch action, so the emitted
    # declaration never reaches paper.
    print_block = _STYLE.split("@media print{", 1)[1]
    assert "touch-action:auto!important" in print_block


def test_plain_text_and_search_are_unchanged():
    found = blocks(
        '<p style="touch-action: none">'
        "palavra procurada</p>")
    assert [str(block) for block in found] == [
        "palavra procurada"]
    assert found[0].touch_action == "none"


def test_html_fallback_reads_it_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        "<style>.panel { touch-action: none; }"
        "</style>"
        "</head><body>"
        '<p class="panel">quadro solto'
        '<div style="touch-action:pan-x pinch-zoom">'
        "<p>dentro"
        '<p style="touch-action:inherit">herda</div>'
        '<div style="touch-action:auto">'
        '<ul style="touch-action:manipulation">'
        "<li>item aninhado</ul></div>"
        '<ul style="touch-action:none">'
        "<li>item solto"
        "<li>outro item</ul>"
        "<p>fora</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block), block.touch_action)
            for block in book.chapters[0].blocks] == [
        ("p", "quadro solto", "none"),
        ("p", "dentro", "pan-x pinch-zoom"),
        # An inherit in the fallback takes the
        # container's touch action the same
        # way.
        ("p", "herda", "pan-x pinch-zoom"),
        # The list inside the container states
        # the touch action the container's
        # reset does not, so the item carries
        # it.
        ("li", "item aninhado", "manipulation"),
        ("li", "item solto", "none"),
        ("li", "outro item", "none"),
        ("p", "fora", ""),
    ]
