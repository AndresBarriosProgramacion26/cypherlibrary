"""EPUB CSS scrollbar-gutter: the reserved
scrollbar space a book asks of a scrolling
panel or code block (``.panel {
scrollbar-gutter: stable; }``, so the
panel's words do not shift when its bar
appears, or ``stable both-edges`` where
the space is reserved on both edges so the
words stay centred) used to flatten to the
reader's plain column; the panel's
overflow, scrollbar width, and scrollbar
colours rode, its scrollbar gutter did
not. The reader now reads
``scrollbar-gutter`` from inline styles
and the chapter's stylesheets under the
same cascade as the scrollbar colours,
reduced to the canonical ``stable`` or
``stable both-edges``, and no CSS text
reaches the page. ``auto`` is the initial
value and reserves no space, so it rides
as the reset it is; ``both-edges`` alone,
``stable`` twice, ``auto`` beside another
keyword, a length, ``revert``, ``url()``,
``var()``, ``calc()``, and any other value
are invalid declarations that take no part
in the cascade. In a browser the property
does not inherit, unlike the scrollbar
width and colours beside it; this reader
carries it at block level all the same, as
it carries the overflow — a container's
gutter is stamped on each text block
inside it, the nearest stated gutter
winning whole, a block's own over its
container's, and a gutter stated on an
inline element or an image alone is not
read. A stated ``auto``, ``initial``, or
``unset`` resets the gutter away, winning
its cascade — ``unset`` states the initial
value for a property that does not
inherit — and ``inherit`` takes the
enclosing container's gutter where that is
stamped, and neither undoes a
stable-guttered container. The gutter only
shows where the block is itself a scroll
container, so a gutter on a plain block
changes nothing visible and it only ever
reserves space beside the words, never
hides them; a gutter on the page frame, an
inline element, an image, a table, or a
cell states nothing, the plain text and
search never see it, and the print
stylesheet's reset still wins over the
emitted declaration.
"""

from types import SimpleNamespace

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import (
    EpubParagraph, normalize_scrollbar_gutter)
from cypherlibrary.reader import (
    _STYLE, _block_html,
    _scrollbar_gutter_declarations,
    _segments_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def gutters(found):
    return [(str(block), block.scrollbar_gutter)
            for block in found]


def test_inline_and_stylesheet_scrollbar_gutter():
    book = linked(
        '<div style="overflow: auto">'
        '<p class="panel">painel estável</p>'
        '<p style="scrollbar-gutter: '
        'stable both-edges">ambas as bordas</p>'
        "<p>prosa comum</p></div>",
        ".panel { scrollbar-gutter: stable; }")
    found = book.chapters[0].blocks
    assert gutters(found) == [
        ("painel estável", "stable"),
        ("ambas as bordas", "stable both-edges"),
        ("prosa comum", ""),
    ]
    # The panel keeps the container's overflow
    # beside its scrollbar gutter.
    assert found[0].overflow == "auto"
    html = _block_html(found[0], _segments_html(found[0].segments))
    assert "scrollbar-gutter:stable" in html
    html = _block_html(found[1], _segments_html(found[1].segments))
    assert "scrollbar-gutter:stable both-edges" in html


def test_values_ride_canonically_and_resets_alone():
    found = blocks(
        '<p style="scrollbar-gutter: STABLE">'
        "maiúsculas</p>"
        '<p style="scrollbar-gutter:  both-edges'
        '   stable  ">reordenado</p>'
        '<p style="scrollbar-gutter: auto">'
        "comum</p>"
        '<p style="scrollbar-gutter: initial">'
        "inicial</p>"
        '<p style="scrollbar-gutter: unset">'
        "desfeito</p>")
    assert gutters(found) == [
        # The keywords are case-insensitive in
        # CSS and ride in their canonical
        # lowercase form, ``stable`` first
        # however the book ordered them.
        ("maiúsculas", "stable"),
        ("reordenado", "stable both-edges"),
        # Auto is the initial value: it reserves
        # no space and rides as no gutter, as
        # initial does; unset states the initial
        # value too, as the property does not
        # inherit, so it rides as none either.
        ("comum", ""),
        ("inicial", ""),
        ("desfeito", ""),
    ]


def test_cascade_specificity_source_order_and_important():
    book = linked(
        '<p class="x" style="scrollbar-gutter: auto">'
        "um</p>"
        '<p class="y" style="scrollbar-gutter: auto">'
        "dois</p>"
        '<p class="y" style="scrollbar-gutter: auto '
        '!important">três</p>'
        '<p id="z" class="x">quatro</p>'
        '<p class="late">cinco</p>'
        '<p class="early">seis</p>'
        '<p style="scrollbar-gutter: stable; '
        'scrollbar-gutter: stable both-edges">sete</p>'
        '<p style="scrollbar-gutter: stable; '
        'scrollbar-gutter: bogus">oito</p>'
        '<p style="scrollbar-gutter: stable; '
        'scrollbar-gutter: both-edges">nove</p>'
        '<p class="imp" style="scrollbar-gutter: '
        'auto">dez</p>',
        ".x { scrollbar-gutter: stable; }"
        ".y { scrollbar-gutter: stable !important; }"
        "#z { scrollbar-gutter: stable both-edges; }"
        ".late { scrollbar-gutter: auto; }"
        ".late { scrollbar-gutter: stable; }"
        ".early { scrollbar-gutter: stable; }"
        ".early { scrollbar-gutter: auto; }"
        ".imp { scrollbar-gutter: stable both-edges "
        "!important; }")
    assert gutters(book.chapters[0].blocks) == [
        # A stated auto overrides the stylesheet
        # gutter.
        ("um", ""),
        # A stylesheet !important beats a normal
        # inline auto; an inline !important
        # beats everything.
        ("dois", "stable"),
        ("três", ""),
        # An id rule beats a class rule.
        ("quatro", "stable both-edges"),
        # Equal specificity: the later rule in
        # source order wins, reset included.
        ("cinco", "stable"),
        ("seis", ""),
        # Within one block the last valid
        # statement wins; an unread one states
        # nothing and the earlier gutter stands.
        # ``both-edges`` alone is not a value of
        # this property, so it states nothing
        # the same way.
        ("sete", "stable both-edges"),
        ("oito", "stable"),
        ("nove", "stable"),
        # A stylesheet !important beats a normal
        # inline reset too.
        ("dez", "stable both-edges"),
    ]


def test_resets_and_inherit():
    found = blocks(
        '<div style="scrollbar-gutter: '
        'stable both-edges">'
        '<p style="scrollbar-gutter: inherit">'
        "herda</p>"
        '<p style="scrollbar-gutter: unset">'
        "desfaz</p>"
        '<p style="scrollbar-gutter: initial">'
        "reinicia</p>"
        '<p style="scrollbar-gutter: auto">'
        "comum</p>"
        '<p style="scrollbar-gutter: stable">'
        "próprio</p>"
        "</div>"
        '<p style="scrollbar-gutter: inherit">'
        "sem pai</p>")
    assert gutters(found) == [
        # The gutter is carried at block level,
        # as the overflow is: inherit takes the
        # container's stamped gutter, and a
        # stated reset — unset included, which
        # states the initial value for this
        # property that does not inherit —
        # removes only the block's own gutter,
        # not the container's.
        ("herda", "stable both-edges"),
        ("desfaz", "stable both-edges"),
        ("reinicia", "stable both-edges"),
        ("comum", "stable both-edges"),
        ("próprio", "stable"),
        ("sem pai", ""),
    ]


def test_nested_inherit_and_own_value_inside_container():
    found = blocks(
        '<div style="scrollbar-gutter: stable">'
        '<div style="scrollbar-gutter: inherit">'
        "<p>aninhado</p></div>"
        '<div style="scrollbar-gutter: auto">'
        '<p style="scrollbar-gutter: inherit">'
        "herda perto</p>"
        '<p style="scrollbar-gutter: '
        'stable both-edges">próprio</p>'
        "</div></div>")
    assert gutters(found) == [
        # A container's own inherit resolves
        # against the container around it before
        # it stamps the blocks inside.
        ("aninhado", "stable"),
        # A nearer container stating only the
        # reset states no gutter of its own, so
        # the outer container's gutter still
        # stamps the blocks inside it, and a
        # block's own gutter stands beside it.
        ("herda perto", "stable"),
        ("próprio", "stable both-edges"),
    ]


def test_container_stamps_inner_blocks():
    book = linked(
        '<div class="panels"><p>dentro um</p>'
        '<p style="scrollbar-gutter: auto">'
        "próprio</p>"
        '<div style="scrollbar-gutter: '
        'stable both-edges">'
        "<p>aninhado</p></div></div>"
        "<p>fora</p>",
        ".panels { scrollbar-gutter: stable; }")
    assert gutters(book.chapters[0].blocks) == [
        # A container's gutter is stamped on
        # each block inside it, as with the
        # overflow, although the property does
        # not inherit in a browser; a block's
        # own reset removes only its own
        # gutter, not the container's, and the
        # nearest stated gutter wins whole.
        ("dentro um", "stable"),
        ("próprio", "stable"),
        ("aninhado", "stable both-edges"),
        ("fora", ""),
    ]


def test_list_details_and_figure():
    found = blocks(
        '<ul style="scrollbar-gutter: stable">'
        "<li>item um</li>"
        '<li style="scrollbar-gutter: auto">'
        "item dois</li>"
        "</ul>"
        '<details style="scrollbar-gutter: '
        'stable both-edges">'
        "<summary>rótulo</summary><p>dentro</p>"
        "</details>"
        '<figure style="scrollbar-gutter: stable">'
        "<figcaption>legenda</figcaption></figure>")
    items = [(block.kind, str(block),
              block.scrollbar_gutter)
             for block in found
             if block.kind == "li"]
    assert items == [
        ("li", "item um", "stable"),
        # The item's own reset removes only its
        # own gutter, not the list's.
        ("li", "item dois", "stable"),
    ]
    inner = []
    for block in found:
        for group in (getattr(block, "summary_blocks", []),
                      getattr(block, "blocks", []),
                      getattr(block, "ordered_blocks", [])):
            inner.extend(
                (str(part), part.scrollbar_gutter)
                for part in group
                if isinstance(part, EpubParagraph))
    assert inner == [
        ("rótulo", "stable both-edges"),
        ("dentro", "stable both-edges"),
        ("legenda", "stable"),
    ]


def test_hostile_and_unread_values_state_nothing():
    found = blocks(
        '<p style="scrollbar-gutter: both-edges">'
        "sozinho</p>"
        '<p style="scrollbar-gutter: stable stable">'
        "duas vezes</p>"
        '<p style="scrollbar-gutter: auto stable">'
        "auto ao lado</p>"
        '<p style="scrollbar-gutter: inherit stable">'
        "global ao lado</p>"
        '<p style="scrollbar-gutter: 2px">'
        "comprimento</p>"
        '<p style="scrollbar-gutter: revert">'
        "revertido</p>"
        '<p style="scrollbar-gutter: url(#b)">'
        "referência</p>"
        '<p style="scrollbar-gutter: var(--a)">'
        "variável</p>"
        '<p style="scrollbar-gutter: calc(stable)">'
        "calculado</p>"
        '<p style="-webkit-scrollbar-gutter: stable">'
        "prefixo</p>"
        '<p style="scrollbar-width: thin">'
        "largura</p>"
        '<p style="scrollbar-gutter: ">vazio</p>'
        '<p style="scrollbar-gutter: bogus">'
        "desconhecido</p>"
        '<p style="scrollbar-gutter: stable; '
        'scrollbar-gutter: bogus">antes válido</p>'
        '<p>antes <span style="scrollbar-gutter: '
        'stable">meio</span> depois</p>'
        '<p>antes <img src="x.png" alt="figura" '
        'style="scrollbar-gutter: stable"/> depois</p>'
        '<table style="scrollbar-gutter: stable"><tr>'
        '<td style="scrollbar-gutter: stable">'
        "célula</td>"
        "</tr></table>")
    assert gutters(found) == [
        # One invalid component invalidates the
        # whole declaration, as in CSS;
        # ``both-edges`` alone and ``stable``
        # twice are not values of this property
        # at all.
        ("sozinho", ""),
        ("duas vezes", ""),
        ("auto ao lado", ""),
        ("global ao lado", ""),
        ("comprimento", ""),
        ("revertido", ""),
        ("referência", ""),
        ("variável", ""),
        ("calculado", ""),
        ("prefixo", ""),
        # The scrollbar width is not read; only
        # the gutter is.
        ("largura", ""),
        ("vazio", ""),
        ("desconhecido", ""),
        ("antes válido", "stable"),
        # A gutter on an inline element alone,
        # an image, a table, or a cell is not
        # read: it rides at block level, as the
        # overflow does.
        ("antes meio depois", ""),
        ("antes", ""),
        ("depois", ""),
        ("célula", ""),
    ]


def test_page_frame_is_not_read():
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'style="scrollbar-gutter: stable"><head>'
        "<title>Capítulo</title></head>"
        '<body style="scrollbar-gutter: stable">'
        "<p>prosa</p>"
        '<p style="scrollbar-gutter: stable">'
        "quadro</p>"
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", xhtml)]))
    assert gutters(book.chapters[0].blocks) == [
        # The page's own frame is the reader's
        # to choose.
        ("prosa", ""),
        ("quadro", "stable"),
    ]


def test_reader_revalidates_a_forged_block_value():
    assert normalize_scrollbar_gutter(
        "stable") == "stable"
    assert normalize_scrollbar_gutter(
        " BOTH-EDGES   STABLE ") == "stable both-edges"
    assert normalize_scrollbar_gutter("auto") == ""
    assert normalize_scrollbar_gutter("both-edges") == ""
    assert normalize_scrollbar_gutter(
        "stable stable") == ""
    assert normalize_scrollbar_gutter("initial") == ""
    assert normalize_scrollbar_gutter("unset") == ""
    assert normalize_scrollbar_gutter("inherit") == ""
    assert normalize_scrollbar_gutter("revert") == ""
    assert normalize_scrollbar_gutter("url(x)") == ""
    assert normalize_scrollbar_gutter(
        "stable; background:url(x)") == ""
    assert normalize_scrollbar_gutter(None) == ""
    assert _scrollbar_gutter_declarations(
        EpubParagraph(
            "x", scrollbar_gutter="stable")) == [
                "scrollbar-gutter:stable"]
    assert _scrollbar_gutter_declarations(
        EpubParagraph("x")) == []
    # A hand-built block carrying hostile text
    # can only ever produce the canonical
    # gutter.
    forged = SimpleNamespace(
        scrollbar_gutter="stable; } body { display:none")
    assert _scrollbar_gutter_declarations(forged) == []
    forged = SimpleNamespace(
        scrollbar_gutter="BOTH-EDGES STABLE")
    assert _scrollbar_gutter_declarations(forged) == [
        "scrollbar-gutter:stable both-edges"]
    forged = SimpleNamespace(scrollbar_gutter="auto")
    assert _scrollbar_gutter_declarations(forged) == []
    # The print stylesheet still resets every
    # scrollbar gutter, so the emitted
    # declaration never reaches paper.
    print_block = _STYLE.split("@media print{", 1)[1]
    assert "scrollbar-gutter:auto!important" in print_block


def test_plain_text_and_search_are_unchanged():
    found = blocks(
        '<p style="scrollbar-gutter: stable">'
        "palavra procurada</p>")
    assert [str(block) for block in found] == [
        "palavra procurada"]
    assert found[0].scrollbar_gutter == "stable"


def test_html_fallback_reads_it_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        "<style>.panel { scrollbar-gutter: "
        "stable; }"
        "</style>"
        "</head><body>"
        '<p class="panel">quadro solto'
        '<div style="scrollbar-gutter:stable both-edges">'
        "<p>dentro"
        '<p style="scrollbar-gutter:inherit">'
        "herda</div>"
        '<div style="scrollbar-gutter:auto">'
        '<ul style="scrollbar-gutter:stable">'
        "<li>item aninhado</ul></div>"
        '<ul style="scrollbar-gutter:stable both-edges">'
        "<li>item solto"
        "<li>outro item</ul>"
        "<p>fora</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block),
             block.scrollbar_gutter)
            for block in book.chapters[0].blocks] == [
        ("p", "quadro solto", "stable"),
        ("p", "dentro", "stable both-edges"),
        # An inherit in the fallback takes the
        # container's gutter the same way.
        ("p", "herda", "stable both-edges"),
        # The list inside the container states
        # the gutter the container's reset does
        # not, so the item carries it.
        ("li", "item aninhado", "stable"),
        ("li", "item solto", "stable both-edges"),
        ("li", "outro item", "stable both-edges"),
        ("p", "fora", ""),
    ]
