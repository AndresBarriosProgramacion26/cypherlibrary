"""EPUB CSS text-box-edge: the edge a
trimmed heading or caption aligns to
(``.flush { text-box-trim: trim-both;
text-box-edge: cap alphabetic; }``, the
box trimmed to the cap height above and
the alphabetic baseline below) used to
flatten to the browser's chosen edge;
the words and the trim rode, the edge
did not. The reader now reads
``text-box-edge`` from inline styles and
the chapter's stylesheets under the same
cascade as the text box trim, reduced to
its canonical form — one keyword of
``text``, ``cap``, ``ex``,
``alphabetic``, ``ideographic``, or
``ideographic-ink`` naming both the over
and under edges, or two naming the over
edge then the under, two equal keywords
riding as the one they name — and no CSS
text reaches the page. ``auto`` is the
initial value and lets the browser
choose, so it rides as the reset it is,
as ``initial`` and ``unset`` do (the
property does not inherit, so ``unset``
is the initial value); ``none`` and
``normal`` are not values of this
property in CSS, so a stated one is an
invalid declaration that takes no part
in the cascade, and ``auto`` beside a
keyword, a third keyword, a quoted
value, ``url()``, ``var()``, ``calc()``,
a vendor-prefixed spelling, and any
other value likewise state nothing.
The ``text-box`` shorthand naming trim
and edges together is read beside the
longhands. In a
browser the property does not inherit
and applies to a block container; this
reader carries it at block level, as it
carries the trim — a container's edge is
stamped on each text block inside it,
the nearest stated edge winning whole, a
block's own over its container's, and an
edge stated on an inline element or an
image alone is not read. A stated
``auto``, ``initial``, or ``unset``
resets the edge away, winning its
cascade; ``inherit`` takes the enclosing
container's edge where that is stamped,
and neither undoes an edged container.
The edge only ever chooses where a trim
aligns — no word is moved, hidden, or
taken from the text, and where the
browser does not support the property
(or no trim is stated) the block reads
as before; an edge on the page frame, an
inline element, an image, a table, or a
cell states nothing, the plain text and
search never see it, and the print
stylesheet's reset still wins over the
emitted declaration.
"""

from types import SimpleNamespace

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import (
    EpubParagraph, normalize_text_box_edge)
from cypherlibrary.reader import (
    _STYLE, _block_html,
    _segments_html,
    _text_box_edge_declarations)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def edges(found):
    return [(str(block), block.text_box_edge)
            for block in found]


def test_inline_and_stylesheet_edge():
    book = linked(
        '<p class="flush">Título justo</p>'
        '<p style="text-box-edge: cap">'
        "abertura</p>"
        "<p>prosa comum</p>",
        ".flush { text-box-trim: trim-both;"
        " text-box-edge: cap alphabetic; }")
    found = book.chapters[0].blocks
    assert edges(found) == [
        ("Título justo", "cap alphabetic"),
        ("abertura", "cap"),
        ("prosa comum", ""),
    ]
    # The trim and its edge ride together,
    # trim first, as the book stated them.
    assert found[0].text_box_trim == "trim-both"
    html = _block_html(found[0], _segments_html(found[0].segments))
    assert html == (
        '<p style="text-box-trim:trim-both;'
        'text-box-edge:cap alphabetic">'
        "Título justo</p>")


def test_keywords_ride_canonically_and_reset_alone():
    found = blocks(
        '<p style="text-box-edge: text">texto</p>'
        '<p style="text-box-edge: cap">caixa alta</p>'
        '<p style="text-box-edge: ex">xis</p>'
        '<p style="text-box-edge: alphabetic">'
        "alfabética</p>"
        '<p style="text-box-edge: ideographic">'
        "ideográfica</p>"
        '<p style="text-box-edge: ideographic-ink">'
        "tinta</p>"
        '<p style="text-box-edge: cap alphabetic">'
        "par</p>"
        '<p style="text-box-edge: cap cap">'
        "par igual</p>"
        '<p style="text-box-edge:  CAP   Alphabetic  ">'
        "caixa e espaço</p>"
        '<p style="text-box-edge: AUTO">automática</p>'
        '<p style="text-box-edge: initial">'
        "inicial</p>"
        '<p style="text-box-edge: unset">'
        "desfeita</p>")
    assert edges(found) == [
        # Each keyword rides as stated, case
        # and surrounding space canonicalized;
        # one keyword names both edges, two
        # name the over edge then the under,
        # and two equal keywords ride as the
        # one they name.
        ("texto", "text"),
        ("caixa alta", "cap"),
        ("xis", "ex"),
        ("alfabética", "alphabetic"),
        ("ideográfica", "ideographic"),
        ("tinta", "ideographic-ink"),
        ("par", "cap alphabetic"),
        ("par igual", "cap"),
        ("caixa e espaço", "cap alphabetic"),
        # Auto is the initial value: the
        # browser chooses and it rides as
        # none, as initial and unset do.
        ("automática", ""),
        ("inicial", ""),
        ("desfeita", ""),
    ]


def test_cascade_specificity_source_order_and_important():
    book = linked(
        '<p class="x" '
        'style="text-box-edge: auto">um</p>'
        '<p class="y" '
        'style="text-box-edge: auto">dois</p>'
        '<p class="y" '
        'style="text-box-edge: auto '
        '!important">três</p>'
        '<p id="z" class="x">quatro</p>'
        '<p class="late">cinco</p>'
        '<p class="early">seis</p>'
        '<p style="text-box-edge: cap; '
        'text-box-edge: auto">sete</p>'
        '<p style="text-box-edge: cap; '
        'text-box-edge: bogus">oito</p>'
        '<p style="text-box-edge: cap; '
        'text-box-edge: none">nove</p>'
        '<p style="text-box-edge: cap; '
        'text-box-edge: auto alphabetic">dez</p>',
        ".x { text-box-edge: cap alphabetic; }"
        ".y { text-box-edge: cap alphabetic"
        " !important; }"
        "#z { text-box-edge: auto; }"
        ".late { text-box-edge: auto; }"
        ".late { text-box-edge: ex; }"
        ".early { text-box-edge: ex; }"
        ".early { text-box-edge: auto; }")
    assert edges(book.chapters[0].blocks) == [
        # A stated auto overrides the
        # stylesheet edge.
        ("um", ""),
        # A stylesheet !important beats a normal
        # inline reset; an inline !important
        # beats everything.
        ("dois", "cap alphabetic"),
        ("três", ""),
        # An id rule beats a class rule.
        ("quatro", ""),
        # Equal specificity: the later rule in
        # source order wins, reset included.
        ("cinco", "ex"),
        ("seis", ""),
        # Within one block the last valid
        # statement wins; an unread one states
        # nothing and the earlier edge stands.
        # A stated none is not a value of this
        # property, and auto beside a keyword
        # is invalid, so both state nothing
        # the same way.
        ("sete", ""),
        ("oito", "cap"),
        ("nove", "cap"),
        ("dez", "cap"),
    ]


def test_resets_and_inherit():
    found = blocks(
        '<div style="text-box-edge: cap alphabetic">'
        '<p style="text-box-edge: inherit">'
        "herda</p>"
        '<p style="text-box-edge: initial">'
        "reinicia</p>"
        '<p style="text-box-edge: unset">'
        "desfaz</p>"
        '<p style="text-box-edge: auto">'
        "anula</p>"
        "</div>"
        '<p style="text-box-edge: inherit">'
        "sem pai</p>")
    assert edges(found) == [
        # The edge is carried at block level,
        # as the trim is: inherit takes the
        # container's stamped edge, and a
        # stated reset removes only the
        # block's own edge, not the
        # container's.
        ("herda", "cap alphabetic"),
        ("reinicia", "cap alphabetic"),
        ("desfaz", "cap alphabetic"),
        ("anula", "cap alphabetic"),
        ("sem pai", ""),
    ]


def test_container_edge_stamps_inner_blocks():
    book = linked(
        '<div class="flush"><p>dentro um</p>'
        '<p style="text-box-edge: ex">'
        "próprio</p>"
        '<div style="text-box-edge: text">'
        "<p>aninhado</p></div></div>"
        "<p>fora</p>",
        ".flush { text-box-edge: cap alphabetic; }")
    assert edges(book.chapters[0].blocks) == [
        # A container's edge is stamped on each
        # block inside it, the nearest stated
        # edge winning whole where containers
        # nest, a block's own over its
        # container's, as with the trim.
        ("dentro um", "cap alphabetic"),
        ("próprio", "ex"),
        ("aninhado", "text"),
        ("fora", ""),
    ]


def test_list_items_carry_the_list_edge():
    book = linked(
        '<ul class="flush"><li>item um</li>'
        '<li style="text-box-edge: ex">'
        "item dois</li>"
        "</ul><p>fora</p>",
        ".flush { text-box-edge: cap alphabetic; }")
    found = book.chapters[0].blocks
    assert [(block.kind, str(block),
             block.text_box_edge)
            for block in found] == [
        ("li", "item um", "cap alphabetic"),
        ("li", "item dois", "ex"),
        ("p", "fora", ""),
    ]


def test_details_and_figure_inner_blocks():
    found = blocks(
        '<details style="text-box-edge: cap alphabetic">'
        "<summary>rótulo</summary><p>dentro</p>"
        "</details>"
        '<figure style="text-box-edge: ex">'
        "<figcaption>legenda</figcaption></figure>")
    inner = []
    for block in found:
        for group in (getattr(block, "summary_blocks", []),
                      getattr(block, "blocks", []),
                      getattr(block, "ordered_blocks", [])):
            inner.extend(
                (str(part), part.text_box_edge)
                for part in group
                if isinstance(part, EpubParagraph))
    assert inner == [
        ("rótulo", "cap alphabetic"),
        ("dentro", "cap alphabetic"),
        ("legenda", "ex"),
    ]


def test_hostile_and_unread_values_state_nothing():
    found = blocks(
        '<p style="text-box-edge: none">'
        "nenhuma</p>"
        '<p style="text-box-edge: normal">'
        "normal</p>"
        '<p style="text-box-edge: trim-both">'
        "aparo</p>"
        '<p style="text-box-edge: over">'
        "acima</p>"
        '<p style="text-box-edge: under">'
        "abaixo</p>"
        '<p style="text-box-edge: baseline">'
        "base</p>"
        '<p style="text-box-edge: auto cap">'
        "auto com palavra</p>"
        '<p style="text-box-edge: cap auto">'
        "palavra com auto</p>"
        '<p style="text-box-edge: cap ex text">'
        "três palavras</p>"
        '<p style="text-box-edge: cap, alphabetic">'
        "vírgula</p>"
        '<p style="text-box-edge: \'cap\'">'
        "citado</p>"
        '<p style="text-box-edge: url(#b)">'
        "referência</p>"
        '<p style="text-box-edge: var(--a)">'
        "variável</p>"
        '<p style="text-box-edge: calc(1)">'
        "calculado</p>"
        '<p style="text-box-edge: '
        'ideographic\\-ink">escape</p>'
        '<p style="-webkit-text-box-edge: cap">'
        "prefixo</p>"
        '<p style="text-box-edge: revert">'
        "revertido</p>"
        '<p style="text-box-edge: ">vazio</p>'
        '<p style="text-box-edge: bogus">'
        "desconhecido</p>"
        '<p>antes <span '
        'style="text-box-edge: cap">'
        "meio</span> depois</p>"
        '<p>antes <img src="x.png" alt="figura" '
        'style="text-box-edge: cap"/> '
        "depois</p>"
        '<table style="text-box-edge: cap">'
        "<tr>"
        '<td style="text-box-edge: cap">'
        "célula</td>"
        "</tr></table>")
    assert edges(found) == [
        ("nenhuma", ""),
        ("normal", ""),
        ("aparo", ""),
        ("acima", ""),
        ("abaixo", ""),
        ("base", ""),
        # One invalid component invalidates
        # the whole declaration, as in CSS.
        ("auto com palavra", ""),
        ("palavra com auto", ""),
        ("três palavras", ""),
        ("vírgula", ""),
        ("citado", ""),
        ("referência", ""),
        ("variável", ""),
        ("calculado", ""),
        ("escape", ""),
        ("prefixo", ""),
        ("revertido", ""),
        ("vazio", ""),
        ("desconhecido", ""),
        # An edge on an inline element alone,
        # an image, a table, or a cell is not
        # read: it rides at block level, as
        # the trim does.
        ("antes meio depois", ""),
        ("antes", ""),
        ("depois", ""),
        ("célula", ""),
    ]


def test_text_box_shorthand_is_read():
    found = blocks(
        '<p style="text-box: trim-both cap '
        'alphabetic">atalho</p>'
        '<p style="text-box-edge: ex">'
        "forma longa</p>")
    assert edges(found) == [
        # The ``text-box`` shorthand names
        # the edges beside the trim, and
        # both ride.
        ("atalho", "cap alphabetic"),
        ("forma longa", "ex"),
    ]


def test_page_frame_is_not_read():
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'style="text-box-edge: cap"><head>'
        "<title>Capítulo</title></head>"
        '<body style="text-box-edge: cap">'
        "<p>prosa</p>"
        '<p style="text-box-edge: cap">'
        "justo</p>"
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", xhtml)]))
    assert edges(book.chapters[0].blocks) == [
        # The page's own frame is the reader's
        # to choose.
        ("prosa", ""),
        ("justo", "cap"),
    ]


def test_reader_revalidates_a_forged_block_value():
    assert normalize_text_box_edge("cap") == "cap"
    assert normalize_text_box_edge(
        " CAP  Alphabetic ") == "cap alphabetic"
    assert normalize_text_box_edge(
        "cap cap") == "cap"
    assert normalize_text_box_edge(
        "ideographic-ink") == "ideographic-ink"
    assert normalize_text_box_edge("auto") == ""
    assert normalize_text_box_edge("none") == ""
    assert normalize_text_box_edge("normal") == ""
    assert normalize_text_box_edge("initial") == ""
    assert normalize_text_box_edge("unset") == ""
    assert normalize_text_box_edge("inherit") == ""
    assert normalize_text_box_edge("auto cap") == ""
    assert normalize_text_box_edge(
        "cap ex text") == ""
    assert normalize_text_box_edge("url(x)") == ""
    assert normalize_text_box_edge(
        "cap; background:url(x)") == ""
    assert normalize_text_box_edge(None) == ""
    assert _text_box_edge_declarations(
        EpubParagraph(
            "x", text_box_edge="cap alphabetic")) == [
                "text-box-edge:cap alphabetic"]
    assert _text_box_edge_declarations(
        EpubParagraph("x")) == []
    # A hand-built block carrying hostile text
    # can only ever produce canonical keywords.
    forged = SimpleNamespace(
        text_box_edge="cap; } body { display:none")
    assert _text_box_edge_declarations(forged) == []
    forged = SimpleNamespace(
        text_box_edge=" CAP  CAP ")
    assert _text_box_edge_declarations(
        forged) == ["text-box-edge:cap"]
    # The print stylesheet still resets every
    # edge, so the emitted declaration never
    # reaches paper.
    print_block = _STYLE.split("@media print{", 1)[1]
    assert "text-box-edge:auto!important" \
        in print_block


def test_plain_text_and_search_are_unchanged():
    found = blocks(
        '<p style="text-box-edge: cap alphabetic">'
        "palavra procurada</p>")
    assert [str(block) for block in found] == [
        "palavra procurada"]
    assert found[0].text_box_edge == "cap alphabetic"


def test_html_fallback_reads_edge_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        "<style>.flush { text-box-edge: "
        "cap alphabetic; }"
        "</style>"
        "</head><body>"
        '<p class="flush">justo solto'
        '<div style="text-box-edge:text">'
        "<p>dentro"
        '<p style="text-box-edge:ex">'
        "próprio</div>"
        '<div style="text-box-edge:text">'
        '<ul style="text-box-edge:cap alphabetic">'
        "<li>item aninhado</ul></div>"
        '<ul style="text-box-edge:cap alphabetic">'
        "<li>item solto"
        "<li>outro item</ul>"
        "<p>fora</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block),
             block.text_box_edge)
            for block in book.chapters[0].blocks] == [
        ("p", "justo solto", "cap alphabetic"),
        ("p", "dentro", "text"),
        ("p", "próprio", "ex"),
        # The list inside the container is the
        # nearer stated edge, so it wins over
        # the div's.
        ("li", "item aninhado", "cap alphabetic"),
        ("li", "item solto", "cap alphabetic"),
        ("li", "outro item", "cap alphabetic"),
        ("p", "fora", ""),
    ]
