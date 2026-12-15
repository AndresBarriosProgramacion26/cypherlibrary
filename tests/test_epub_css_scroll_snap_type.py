"""EPUB CSS scroll-snap-type: the snapping
scroll a book asks of a scrolling panel or
carousel (``.carousel { overflow: auto;
scroll-snap-type: x mandatory; }``, so the
scroll settles on the panel's snap positions
instead of stopping between them) used to
flatten to the reader's plain column; the
overflow rode, the snap type did not. The
reader now reads ``scroll-snap-type`` from
inline styles and the chapter's stylesheets
under the same cascade as the isolation,
reduced to the canonical axis-and-strictness
pair — a bare axis riding with the
``proximity`` it states in CSS — and no CSS
text reaches the page. ``none`` is the initial
value and snaps nothing, so it rides as the
reset it is; a strictness alone, an axis
twice, a strictness before its axis, ``none``
beside a strictness, more than two keywords,
``revert``, ``url()``, ``var()``, ``calc()``,
and any other value are invalid declarations
that take no part in the cascade. In a browser
the property does not inherit and applies to
inline elements and images too; this reader
carries it at block level all the same, as it
carries the isolation — a container's scroll
snap type is stamped on each text block
inside it, the nearest stated scroll snap type
winning whole, a block's own over its
container's, and a scroll snap type stated on
an inline element or an image alone is not
read. A stated ``none``, ``initial``, or
``unset`` resets the scroll snap type away,
winning its cascade; ``inherit`` takes the
enclosing container's scroll snap type where
that is stamped, and neither undoes a snapping
container. The snapping only shows where the
block is a scroll container — a stated
``overflow: scroll`` or ``auto`` whose
contents exceed the box the reader gives it —
and where its contents state snap positions of
their own (``scroll-snap-align`` and
``scroll-snap-stop``, read beside this; their kin
state nothing here), so a scroll snap
type on a
plain block changes nothing visible; a scroll
snap type on the page frame, an inline
element, an image, a table, or a cell states
nothing, the plain text and search never see
it, and the print stylesheet's reset still
wins over the emitted declaration.
"""

from types import SimpleNamespace

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import (
    EpubParagraph, normalize_scroll_snap_type)
from cypherlibrary.reader import (
    _STYLE, _block_html,
    _scroll_snap_type_declarations, _segments_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def snap_types(found):
    return [(str(block), block.scroll_snap_type)
            for block in found]


def test_inline_and_stylesheet_scroll_snap_type():
    book = linked(
        '<p class="carousel">carrossel</p>'
        '<p style="scroll-snap-type: y mandatory">'
        "destaque</p>"
        "<p>prosa comum</p>",
        ".carousel { overflow: auto; "
        "scroll-snap-type: x mandatory; }")
    found = book.chapters[0].blocks
    assert snap_types(found) == [
        ("carrossel", "x mandatory"),
        ("destaque", "y mandatory"),
        ("prosa comum", ""),
    ]
    # The carousel keeps the overflow that makes
    # it a scroll container beside the snap type.
    assert found[0].overflow == "auto"
    html = _block_html(found[1], _segments_html(found[1].segments))
    assert html == (
        '<p style="scroll-snap-type:y mandatory">'
        "destaque</p>")


def test_values_ride_canonically_and_resets_alone():
    found = blocks(
        '<p style="scroll-snap-type: X MANDATORY">'
        "maiúsculas</p>"
        '<p style="scroll-snap-type:  y   proximity  ">'
        "espaços</p>"
        '<p style="scroll-snap-type: x">'
        "eixo solto</p>"
        '<p style="scroll-snap-type: both">'
        "ambos</p>"
        '<p style="scroll-snap-type: block mandatory">'
        "bloco</p>"
        '<p style="scroll-snap-type: inline">'
        "em linha</p>"
        '<p style="scroll-snap-type: none">'
        "nenhum</p>"
        '<p style="scroll-snap-type: initial">'
        "inicial</p>"
        '<p style="scroll-snap-type: unset">'
        "desfeito</p>")
    assert snap_types(found) == [
        # Keywords are case-insensitive in CSS and
        # ride in their canonical lowercase form.
        ("maiúsculas", "x mandatory"),
        ("espaços", "y proximity"),
        # A bare axis states proximity in CSS, so
        # it rides in that explicit form.
        ("eixo solto", "x proximity"),
        ("ambos", "both proximity"),
        ("bloco", "block mandatory"),
        ("em linha", "inline proximity"),
        # None is the initial value: it snaps
        # nothing and rides as none, as initial
        # and unset do.
        ("nenhum", ""),
        ("inicial", ""),
        ("desfeito", ""),
    ]


def test_cascade_specificity_source_order_and_important():
    book = linked(
        '<p class="x" style="scroll-snap-type: none">'
        "um</p>"
        '<p class="y" style="scroll-snap-type: none">'
        "dois</p>"
        '<p class="y" style="scroll-snap-type: none '
        '!important">três</p>'
        '<p id="z" class="x">quatro</p>'
        '<p class="late">cinco</p>'
        '<p class="early">seis</p>'
        '<p style="scroll-snap-type: x mandatory; '
        'scroll-snap-type: y proximity">sete</p>'
        '<p style="scroll-snap-type: x mandatory; '
        'scroll-snap-type: bogus">oito</p>'
        '<p style="scroll-snap-type: x mandatory; '
        'scroll-snap-type: mandatory">nove</p>'
        '<p class="imp" style="scroll-snap-type: '
        'y mandatory">dez</p>',
        ".x { scroll-snap-type: x mandatory; }"
        ".y { scroll-snap-type: x mandatory !important; }"
        "#z { scroll-snap-type: y proximity; }"
        ".late { scroll-snap-type: y proximity; }"
        ".late { scroll-snap-type: x mandatory; }"
        ".early { scroll-snap-type: x mandatory; }"
        ".early { scroll-snap-type: none; }"
        ".imp { scroll-snap-type: both proximity "
        "!important; }")
    assert snap_types(book.chapters[0].blocks) == [
        # A stated none overrides the stylesheet
        # scroll snap type.
        ("um", ""),
        # A stylesheet !important beats a normal
        # inline none; an inline !important beats
        # everything.
        ("dois", "x mandatory"),
        ("três", ""),
        # An id rule beats a class rule.
        ("quatro", "y proximity"),
        # Equal specificity: the later rule in
        # source order wins, reset included.
        ("cinco", "x mandatory"),
        ("seis", ""),
        # Within one block the last valid statement
        # wins; an unread one states nothing and
        # the earlier scroll snap type stands. A
        # strictness alone is not a value of this
        # property, so it states nothing the same
        # way.
        ("sete", "y proximity"),
        ("oito", "x mandatory"),
        ("nove", "x mandatory"),
        # A stylesheet !important beats a normal
        # inline scroll snap type too.
        ("dez", "both proximity"),
    ]


def test_resets_and_inherit():
    found = blocks(
        '<div style="scroll-snap-type: x mandatory">'
        '<p style="scroll-snap-type: inherit">'
        "herda</p>"
        '<p style="scroll-snap-type: initial">'
        "reinicia</p>"
        '<p style="scroll-snap-type: unset">'
        "desfaz</p>"
        '<p style="scroll-snap-type: none">'
        "nenhum</p>"
        "</div>"
        '<p style="scroll-snap-type: inherit">'
        "sem pai</p>")
    assert snap_types(found) == [
        # The scroll snap type is carried at block
        # level, as the isolation is: inherit takes
        # the container's stamped scroll snap type,
        # and a stated reset removes only the
        # block's own scroll snap type, not the
        # container's.
        ("herda", "x mandatory"),
        ("reinicia", "x mandatory"),
        ("desfaz", "x mandatory"),
        ("nenhum", "x mandatory"),
        ("sem pai", ""),
    ]


def test_nested_inherit_and_own_value_inside_container():
    found = blocks(
        '<div style="scroll-snap-type: x mandatory">'
        '<div style="scroll-snap-type: inherit">'
        "<p>aninhado</p></div>"
        '<div style="scroll-snap-type: y proximity">'
        '<p style="scroll-snap-type: inherit">'
        "herda perto</p>"
        '<p style="scroll-snap-type: both mandatory">'
        "próprio</p>"
        "</div></div>")
    assert snap_types(found) == [
        # A container's own inherit resolves
        # against the container around it before it
        # stamps the blocks inside.
        ("aninhado", "x mandatory"),
        # The nearest stated scroll snap type wins
        # whole where containers nest, and a
        # block's own over its container's.
        ("herda perto", "y proximity"),
        ("próprio", "both mandatory"),
    ]


def test_container_stamps_inner_blocks():
    book = linked(
        '<div class="carousel"><p>dentro um</p>'
        '<p style="scroll-snap-type: y proximity">'
        "próprio</p>"
        '<div style="scroll-snap-type: both mandatory">'
        "<p>aninhado</p></div></div>"
        "<p>fora</p>",
        ".carousel { scroll-snap-type: x mandatory; }")
    assert snap_types(book.chapters[0].blocks) == [
        # A container's scroll snap type is stamped
        # on each block inside it, the nearest
        # stated scroll snap type winning whole
        # where containers nest, as with the
        # isolation.
        ("dentro um", "x mandatory"),
        ("próprio", "y proximity"),
        ("aninhado", "both mandatory"),
        ("fora", ""),
    ]


def test_list_details_and_figure():
    found = blocks(
        '<ul style="scroll-snap-type: x mandatory">'
        "<li>item um</li>"
        '<li style="scroll-snap-type: y proximity">'
        "item dois</li>"
        "</ul>"
        '<details style="scroll-snap-type: both proximity">'
        "<summary>rótulo</summary><p>dentro</p>"
        "</details>"
        '<figure style="scroll-snap-type: block mandatory">'
        "<figcaption>legenda</figcaption></figure>")
    items = [(block.kind, str(block),
              block.scroll_snap_type)
             for block in found
             if block.kind == "li"]
    assert items == [
        ("li", "item um", "x mandatory"),
        ("li", "item dois", "y proximity"),
    ]
    inner = []
    for block in found:
        for group in (getattr(block, "summary_blocks", []),
                      getattr(block, "blocks", []),
                      getattr(block, "ordered_blocks", [])):
            inner.extend(
                (str(part), part.scroll_snap_type)
                for part in group
                if isinstance(part, EpubParagraph))
    assert inner == [
        ("rótulo", "both proximity"),
        ("dentro", "both proximity"),
        ("legenda", "block mandatory"),
    ]


def test_hostile_and_unread_values_state_nothing():
    found = blocks(
        '<p style="scroll-snap-type: mandatory">'
        "firmeza solta</p>"
        '<p style="scroll-snap-type: proximity">'
        "proximidade solta</p>"
        '<p style="scroll-snap-type: x y">'
        "dois eixos</p>"
        '<p style="scroll-snap-type: x x">'
        "eixo repetido</p>"
        '<p style="scroll-snap-type: mandatory x">'
        "firmeza antes</p>"
        '<p style="scroll-snap-type: none mandatory">'
        "nenhum firme</p>"
        '<p style="scroll-snap-type: x mandatory '
        'proximity">três palavras</p>'
        '<p style="scroll-snap-type: inherit mandatory">'
        "global ao lado</p>"
        '<p style="scroll-snap-type: revert">'
        "revertido</p>"
        '<p style="scroll-snap-type: url(#b)">'
        "referência</p>"
        '<p style="scroll-snap-type: var(--a)">'
        "variável</p>"
        '<p style="scroll-snap-type: calc(x)">'
        "calculado</p>"
        '<p style="-webkit-scroll-snap-type: x mandatory">'
        "prefixo</p>"
        '<p style="scroll-snap-align: start">'
        "alinhamento</p>"
        '<p style="scroll-snap-type: ">vazio</p>'
        '<p style="scroll-snap-type: bogus">'
        "desconhecido</p>"
        '<p style="scroll-snap-type: x mandatory; '
        'scroll-snap-type: mandatory">antes válido</p>'
        '<p>antes <span style="scroll-snap-type: '
        'x mandatory">meio</span> depois</p>'
        '<p>antes <img src="x.png" alt="figura" '
        'style="scroll-snap-type: x mandatory"/> depois</p>'
        '<table style="scroll-snap-type: x mandatory"><tr>'
        '<td style="scroll-snap-type: x mandatory">'
        "célula</td>"
        "</tr></table>")
    assert snap_types(found) == [
        # A strictness alone, an axis twice, a
        # strictness before its axis, and none
        # beside a strictness are not values of
        # this property, so they state nothing and
        # take no part in the cascade.
        ("firmeza solta", ""),
        ("proximidade solta", ""),
        ("dois eixos", ""),
        ("eixo repetido", ""),
        ("firmeza antes", ""),
        ("nenhum firme", ""),
        # One invalid component invalidates the
        # whole declaration, as in CSS.
        ("três palavras", ""),
        ("global ao lado", ""),
        ("revertido", ""),
        ("referência", ""),
        ("variável", ""),
        ("calculado", ""),
        ("prefixo", ""),
        # The snap positions of the contents are
        # read beside this; they state no type.
        ("alinhamento", ""),
        ("vazio", ""),
        ("desconhecido", ""),
        ("antes válido", "x mandatory"),
        # A scroll snap type on an inline element
        # alone, an image, a table, or a cell is
        # not read: it rides at block level, as
        # the isolation does.
        ("antes meio depois", ""),
        ("antes", ""),
        ("depois", ""),
        ("célula", ""),
    ]


def test_page_frame_is_not_read():
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'style="scroll-snap-type: x mandatory"><head>'
        "<title>Capítulo</title></head>"
        '<body style="scroll-snap-type: x mandatory">'
        "<p>prosa</p>"
        '<p style="scroll-snap-type: x mandatory">'
        "quadro</p>"
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", xhtml)]))
    assert snap_types(book.chapters[0].blocks) == [
        # The page's own frame is the reader's to
        # choose.
        ("prosa", ""),
        ("quadro", "x mandatory"),
    ]


def test_reader_revalidates_a_forged_block_value():
    assert normalize_scroll_snap_type(
        "x mandatory") == "x mandatory"
    assert normalize_scroll_snap_type(
        " X  MANDATORY ") == "x mandatory"
    # A bare axis canonicalizes to the proximity
    # it states.
    assert normalize_scroll_snap_type(
        "y") == "y proximity"
    assert normalize_scroll_snap_type(
        "both proximity") == "both proximity"
    assert normalize_scroll_snap_type("none") == ""
    assert normalize_scroll_snap_type(
        "none mandatory") == ""
    assert normalize_scroll_snap_type(
        "mandatory") == ""
    assert normalize_scroll_snap_type("x y") == ""
    assert normalize_scroll_snap_type(
        "mandatory x") == ""
    assert normalize_scroll_snap_type(
        "x mandatory proximity") == ""
    assert normalize_scroll_snap_type("initial") == ""
    assert normalize_scroll_snap_type("unset") == ""
    assert normalize_scroll_snap_type("inherit") == ""
    assert normalize_scroll_snap_type("revert") == ""
    assert normalize_scroll_snap_type("url(x)") == ""
    assert normalize_scroll_snap_type(
        "x mandatory; background:url(x)") == ""
    assert normalize_scroll_snap_type(None) == ""
    assert _scroll_snap_type_declarations(
        EpubParagraph(
            "x", scroll_snap_type="x mandatory")) == [
                "scroll-snap-type:x mandatory"]
    # A hand-built block carrying a bare axis
    # emits the canonical pair.
    assert _scroll_snap_type_declarations(
        EpubParagraph(
            "x", scroll_snap_type="y")) == [
                "scroll-snap-type:y proximity"]
    assert _scroll_snap_type_declarations(
        EpubParagraph("x")) == []
    # A hand-built block carrying hostile text can
    # only ever produce the canonical keywords.
    forged = SimpleNamespace(
        scroll_snap_type="x mandatory; } body { display:none")
    assert _scroll_snap_type_declarations(forged) == []
    forged = SimpleNamespace(
        scroll_snap_type="X MANDATORY")
    assert _scroll_snap_type_declarations(forged) == [
        "scroll-snap-type:x mandatory"]
    forged = SimpleNamespace(scroll_snap_type="none")
    assert _scroll_snap_type_declarations(forged) == []
    # The print stylesheet still resets every
    # scroll snap type, so the emitted
    # declaration never reaches paper.
    print_block = _STYLE.split("@media print{", 1)[1]
    assert "scroll-snap-type:none!important" in print_block


def test_plain_text_and_search_are_unchanged():
    found = blocks(
        '<p style="scroll-snap-type: x mandatory">'
        "palavra procurada</p>")
    assert [str(block) for block in found] == [
        "palavra procurada"]
    assert found[0].scroll_snap_type == "x mandatory"


def test_html_fallback_reads_it_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        "<style>.carousel { scroll-snap-type: "
        "x mandatory; }"
        "</style>"
        "</head><body>"
        '<p class="carousel">quadro solto'
        '<div style="scroll-snap-type:y proximity"><p>dentro'
        '<p style="scroll-snap-type:inherit">'
        "herda</div>"
        '<div style="scroll-snap-type:x mandatory">'
        '<ul style="scroll-snap-type:both proximity">'
        "<li>item aninhado</ul></div>"
        '<ul style="scroll-snap-type:inline mandatory">'
        "<li>item solto"
        "<li>outro item</ul>"
        "<p>fora</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block),
             block.scroll_snap_type)
            for block in book.chapters[0].blocks] == [
        ("p", "quadro solto", "x mandatory"),
        ("p", "dentro", "y proximity"),
        # An inherit in the fallback takes the
        # container's scroll snap type the same
        # way.
        ("p", "herda", "y proximity"),
        # The list inside the container is the
        # nearer stated scroll snap type, so it
        # wins over the div's.
        ("li", "item aninhado", "both proximity"),
        ("li", "item solto", "inline mandatory"),
        ("li", "outro item", "inline mandatory"),
        ("p", "fora", ""),
    ]
