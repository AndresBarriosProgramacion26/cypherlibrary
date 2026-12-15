"""EPUB CSS scrollbar-width: the slim or
hidden scrollbar a book asks of a scrolling
panel or code block (``.panel {
scrollbar-width: thin; }``, so the panel's
bar stays slim instead of taking the usual
width, or ``none`` where the book hides it)
used to flatten to the reader's plain
column; the panel's overflow and scroll
padding rode, its scrollbar width did not.
The reader now reads ``scrollbar-width``
from inline styles and the chapter's
stylesheets under the same cascade as the
scroll padding, reduced to the one
canonical keyword ``thin`` or ``none``, and
no CSS text reaches the page. ``auto`` is
the initial value and leaves the bar the
browser's usual width, so it rides as the
reset it is; a length, more than one
keyword, ``revert``, ``url()``, ``var()``,
``calc()``, and any other value are invalid
declarations that take no part in the
cascade. In a browser the property
inherits and applies to inline elements and
images too; this reader carries it at block
level all the same, as it carries the
scroll padding — a container's width is
stamped on each text block inside it, the
nearest stated width winning whole, a
block's own over its container's, and a
width stated on an inline element or an
image alone is not read. A stated ``auto``
or ``initial`` resets the width away,
winning its cascade; ``inherit`` — or
``unset``, which states the same for an
inherited property — takes the enclosing
container's width where that is stamped,
and neither undoes a slim-barred container.
The width only shows where the block is
itself a scroll container, so a width on a
plain block changes nothing visible and
``none`` hides the bar only there, never
the words; a width on the page frame, an
inline element, an image, a table, or a
cell states nothing, the plain text and
search never see it, and the print
stylesheet's reset still wins over the
emitted declaration.
"""

from types import SimpleNamespace

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import (
    EpubParagraph, normalize_scrollbar_width)
from cypherlibrary.reader import (
    _STYLE, _block_html,
    _scrollbar_width_declarations,
    _segments_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def widths(found):
    return [(str(block), block.scrollbar_width)
            for block in found]


def test_inline_and_stylesheet_scrollbar_width():
    book = linked(
        '<div style="overflow: auto">'
        '<p class="panel">painel fino</p>'
        '<p style="scrollbar-width: none">'
        "sem barra</p>"
        "<p>prosa comum</p></div>",
        ".panel { scrollbar-width: thin; }")
    found = book.chapters[0].blocks
    assert widths(found) == [
        ("painel fino", "thin"),
        ("sem barra", "none"),
        ("prosa comum", ""),
    ]
    # The panel keeps the container's overflow
    # beside its scrollbar width.
    assert found[0].overflow == "auto"
    html = _block_html(found[0], _segments_html(found[0].segments))
    assert "scrollbar-width:thin" in html
    html = _block_html(found[1], _segments_html(found[1].segments))
    assert "scrollbar-width:none" in html


def test_values_ride_canonically_and_resets_alone():
    found = blocks(
        '<p style="scrollbar-width: THIN">'
        "maiúsculas</p>"
        '<p style="scrollbar-width:  none  ">'
        "espaços</p>"
        '<p style="scrollbar-width: auto">'
        "comum</p>"
        '<p style="scrollbar-width: initial">'
        "inicial</p>"
        '<p style="scrollbar-width: unset">'
        "desfeito</p>")
    assert widths(found) == [
        # The keyword is case-insensitive in CSS
        # and rides in its canonical lowercase
        # form.
        ("maiúsculas", "thin"),
        ("espaços", "none"),
        # Auto is the initial value: it leaves
        # the usual bar and rides as no width,
        # as initial does; unset states inherit
        # for this inherited property and, with
        # no container stating a width, rides
        # as none either.
        ("comum", ""),
        ("inicial", ""),
        ("desfeito", ""),
    ]


def test_cascade_specificity_source_order_and_important():
    book = linked(
        '<p class="x" style="scrollbar-width: auto">'
        "um</p>"
        '<p class="y" style="scrollbar-width: auto">'
        "dois</p>"
        '<p class="y" style="scrollbar-width: auto '
        '!important">três</p>'
        '<p id="z" class="x">quatro</p>'
        '<p class="late">cinco</p>'
        '<p class="early">seis</p>'
        '<p style="scrollbar-width: thin; '
        'scrollbar-width: none">sete</p>'
        '<p style="scrollbar-width: thin; '
        'scrollbar-width: bogus">oito</p>'
        '<p style="scrollbar-width: thin; '
        'scrollbar-width: thin none">nove</p>'
        '<p class="imp" style="scrollbar-width: '
        'auto">dez</p>',
        ".x { scrollbar-width: thin; }"
        ".y { scrollbar-width: thin !important; }"
        "#z { scrollbar-width: none; }"
        ".late { scrollbar-width: auto; }"
        ".late { scrollbar-width: thin; }"
        ".early { scrollbar-width: thin; }"
        ".early { scrollbar-width: auto; }"
        ".imp { scrollbar-width: none "
        "!important; }")
    assert widths(book.chapters[0].blocks) == [
        # A stated auto overrides the stylesheet
        # width.
        ("um", ""),
        # A stylesheet !important beats a normal
        # inline auto; an inline !important
        # beats everything.
        ("dois", "thin"),
        ("três", ""),
        # An id rule beats a class rule.
        ("quatro", "none"),
        # Equal specificity: the later rule in
        # source order wins, reset included.
        ("cinco", "thin"),
        ("seis", ""),
        # Within one block the last valid
        # statement wins; an unread one states
        # nothing and the earlier width stands.
        # Two keywords are not a value of this
        # property, so they state nothing the
        # same way.
        ("sete", "none"),
        ("oito", "thin"),
        ("nove", "thin"),
        # A stylesheet !important beats a normal
        # inline reset too.
        ("dez", "none"),
    ]


def test_resets_and_inherit():
    found = blocks(
        '<div style="scrollbar-width: thin">'
        '<p style="scrollbar-width: inherit">'
        "herda</p>"
        '<p style="scrollbar-width: unset">'
        "desfaz</p>"
        '<p style="scrollbar-width: initial">'
        "reinicia</p>"
        '<p style="scrollbar-width: auto">'
        "comum</p>"
        '<p style="scrollbar-width: none">'
        "próprio</p>"
        "</div>"
        '<p style="scrollbar-width: inherit">'
        "sem pai</p>")
    assert widths(found) == [
        # The width is carried at block level,
        # as the scroll padding is: inherit —
        # and unset, which states the same for
        # an inherited property — takes the
        # container's stamped width, and a
        # stated reset removes only the block's
        # own width, not the container's.
        ("herda", "thin"),
        ("desfaz", "thin"),
        ("reinicia", "thin"),
        ("comum", "thin"),
        ("próprio", "none"),
        ("sem pai", ""),
    ]


def test_nested_inherit_and_own_value_inside_container():
    found = blocks(
        '<div style="scrollbar-width: thin">'
        '<div style="scrollbar-width: inherit">'
        "<p>aninhado</p></div>"
        '<div style="scrollbar-width: auto">'
        '<p style="scrollbar-width: inherit">'
        "herda perto</p>"
        '<p style="scrollbar-width: none">'
        "próprio</p>"
        "</div></div>")
    assert widths(found) == [
        # A container's own inherit resolves
        # against the container around it before
        # it stamps the blocks inside.
        ("aninhado", "thin"),
        # A nearer container stating only the
        # reset states no width of its own, so
        # the outer container's width still
        # stamps the blocks inside it, and a
        # block's own width stands beside it.
        ("herda perto", "thin"),
        ("próprio", "none"),
    ]


def test_container_stamps_inner_blocks():
    book = linked(
        '<div class="panels"><p>dentro um</p>'
        '<p style="scrollbar-width: auto">'
        "próprio</p>"
        '<div style="scrollbar-width: none">'
        "<p>aninhado</p></div></div>"
        "<p>fora</p>",
        ".panels { scrollbar-width: thin; }")
    assert widths(book.chapters[0].blocks) == [
        # A container's width is stamped on each
        # block inside it, as with the scroll
        # padding; a block's own reset removes
        # only its own width, not the
        # container's, and the nearest stated
        # width wins whole.
        ("dentro um", "thin"),
        ("próprio", "thin"),
        ("aninhado", "none"),
        ("fora", ""),
    ]


def test_list_details_and_figure():
    found = blocks(
        '<ul style="scrollbar-width: thin">'
        "<li>item um</li>"
        '<li style="scrollbar-width: auto">'
        "item dois</li>"
        "</ul>"
        '<details style="scrollbar-width: none">'
        "<summary>rótulo</summary><p>dentro</p>"
        "</details>"
        '<figure style="scrollbar-width: thin">'
        "<figcaption>legenda</figcaption></figure>")
    items = [(block.kind, str(block),
              block.scrollbar_width)
             for block in found
             if block.kind == "li"]
    assert items == [
        ("li", "item um", "thin"),
        # The item's own reset removes only its
        # own width, not the list's.
        ("li", "item dois", "thin"),
    ]
    inner = []
    for block in found:
        for group in (getattr(block, "summary_blocks", []),
                      getattr(block, "blocks", []),
                      getattr(block, "ordered_blocks", [])):
            inner.extend(
                (str(part), part.scrollbar_width)
                for part in group
                if isinstance(part, EpubParagraph))
    assert inner == [
        ("rótulo", "none"),
        ("dentro", "none"),
        ("legenda", "thin"),
    ]


def test_hostile_and_unread_values_state_nothing():
    found = blocks(
        '<p style="scrollbar-width: thin none">'
        "duas palavras</p>"
        '<p style="scrollbar-width: inherit thin">'
        "global ao lado</p>"
        '<p style="scrollbar-width: 2px">'
        "comprimento</p>"
        '<p style="scrollbar-width: 0">'
        "zero</p>"
        '<p style="scrollbar-width: revert">'
        "revertido</p>"
        '<p style="scrollbar-width: url(#b)">'
        "referência</p>"
        '<p style="scrollbar-width: var(--a)">'
        "variável</p>"
        '<p style="scrollbar-width: calc(thin)">'
        "calculado</p>"
        '<p style="-webkit-scrollbar-width: thin">'
        "prefixo</p>"
        '<p style="scrollbar-color: red blue">'
        "cor</p>"
        '<p style="scrollbar-width: ">vazio</p>'
        '<p style="scrollbar-width: bogus">'
        "desconhecido</p>"
        '<p style="scrollbar-width: thin; '
        'scrollbar-width: bogus">antes válido</p>'
        '<p>antes <span style="scrollbar-width: '
        'thin">meio</span> depois</p>'
        '<p>antes <img src="x.png" alt="figura" '
        'style="scrollbar-width: thin"/> depois</p>'
        '<table style="scrollbar-width: thin"><tr>'
        '<td style="scrollbar-width: thin">'
        "célula</td>"
        "</tr></table>")
    assert widths(found) == [
        # One invalid component invalidates the
        # whole declaration, as in CSS; a length
        # is not a value of this property at
        # all.
        ("duas palavras", ""),
        ("global ao lado", ""),
        ("comprimento", ""),
        ("zero", ""),
        ("revertido", ""),
        ("referência", ""),
        ("variável", ""),
        ("calculado", ""),
        ("prefixo", ""),
        # The scrollbar colour is not read; only
        # the width is.
        ("cor", ""),
        ("vazio", ""),
        ("desconhecido", ""),
        ("antes válido", "thin"),
        # A width on an inline element alone, an
        # image, a table, or a cell is not read:
        # it rides at block level, as the scroll
        # padding does.
        ("antes meio depois", ""),
        ("antes", ""),
        ("depois", ""),
        ("célula", ""),
    ]


def test_page_frame_is_not_read():
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'style="scrollbar-width: thin"><head>'
        "<title>Capítulo</title></head>"
        '<body style="scrollbar-width: thin">'
        "<p>prosa</p>"
        '<p style="scrollbar-width: thin">'
        "quadro</p>"
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", xhtml)]))
    assert widths(book.chapters[0].blocks) == [
        # The page's own frame is the reader's
        # to choose.
        ("prosa", ""),
        ("quadro", "thin"),
    ]


def test_reader_revalidates_a_forged_block_value():
    assert normalize_scrollbar_width(
        "thin") == "thin"
    assert normalize_scrollbar_width(
        " NONE ") == "none"
    assert normalize_scrollbar_width("auto") == ""
    assert normalize_scrollbar_width("2px") == ""
    assert normalize_scrollbar_width(
        "thin none") == ""
    assert normalize_scrollbar_width("initial") == ""
    assert normalize_scrollbar_width("unset") == ""
    assert normalize_scrollbar_width("inherit") == ""
    assert normalize_scrollbar_width("revert") == ""
    assert normalize_scrollbar_width("url(x)") == ""
    assert normalize_scrollbar_width(
        "thin; background:url(x)") == ""
    assert normalize_scrollbar_width(None) == ""
    assert _scrollbar_width_declarations(
        EpubParagraph(
            "x", scrollbar_width="thin")) == [
                "scrollbar-width:thin"]
    assert _scrollbar_width_declarations(
        EpubParagraph("x")) == []
    # A hand-built block carrying hostile text
    # can only ever produce the canonical
    # keyword.
    forged = SimpleNamespace(
        scrollbar_width="thin; } body { display:none")
    assert _scrollbar_width_declarations(forged) == []
    forged = SimpleNamespace(
        scrollbar_width="NONE")
    assert _scrollbar_width_declarations(forged) == [
        "scrollbar-width:none"]
    forged = SimpleNamespace(scrollbar_width="auto")
    assert _scrollbar_width_declarations(forged) == []
    # The print stylesheet still resets every
    # scrollbar width, so the emitted
    # declaration never reaches paper.
    print_block = _STYLE.split("@media print{", 1)[1]
    assert "scrollbar-width:auto!important" in print_block


def test_plain_text_and_search_are_unchanged():
    found = blocks(
        '<p style="scrollbar-width: none">'
        "palavra procurada</p>")
    assert [str(block) for block in found] == [
        "palavra procurada"]
    assert found[0].scrollbar_width == "none"


def test_html_fallback_reads_it_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        "<style>.panel { scrollbar-width: "
        "thin; }"
        "</style>"
        "</head><body>"
        '<p class="panel">quadro solto'
        '<div style="scrollbar-width:none"><p>dentro'
        '<p style="scrollbar-width:inherit">'
        "herda</div>"
        '<div style="scrollbar-width:auto">'
        '<ul style="scrollbar-width:thin">'
        "<li>item aninhado</ul></div>"
        '<ul style="scrollbar-width:none">'
        "<li>item solto"
        "<li>outro item</ul>"
        "<p>fora</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block),
             block.scrollbar_width)
            for block in book.chapters[0].blocks] == [
        ("p", "quadro solto", "thin"),
        ("p", "dentro", "none"),
        # An inherit in the fallback takes the
        # container's width the same way.
        ("p", "herda", "none"),
        # The list inside the container states
        # the width the container's reset does
        # not, so the item carries it.
        ("li", "item aninhado", "thin"),
        ("li", "item solto", "none"),
        ("li", "outro item", "none"),
        ("p", "fora", ""),
    ]
