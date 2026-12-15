"""EPUB CSS scroll-snap-stop: the mandatory
stop a book asks of a panel or page inside a
snapping carousel (``.page { scroll-snap-stop:
always; }``, so a fast flick through the pages
must stop at each one instead of skipping over
it) used to flatten to the reader's plain
column; the container's scroll snap type and
the pages' alignment rode, the pages' stop did
not. The reader now reads ``scroll-snap-stop``
from inline styles and the chapter's
stylesheets under the same cascade as the
scroll snap alignment, reduced to the one
canonical keyword ``always``, and no CSS text
reaches the page. ``normal`` is the initial
value and lets the scroll pass by, so it rides
as the reset it is; ``none``, more than one
keyword, ``revert``, ``url()``, ``var()``,
``calc()``, and any other value are invalid
declarations that take no part in the cascade.
In a browser the property does not inherit and
applies to inline elements and images too; this
reader carries it at block level all the same,
as it carries the scroll snap alignment — a
container's stop is stamped on each text block
inside it, the nearest stated stop winning
whole, a block's own over its container's, and
a stop stated on an inline element or an image
alone is not read. A stated ``normal``,
``initial``, or ``unset`` resets the stop away,
winning its cascade; ``inherit`` takes the
enclosing container's stop where that is
stamped, and neither undoes a stopping
container. The stop only shows where the block
sits inside a scroll container that states a
scroll snap type and the block states a scroll
snap alignment, so a stop on a plain block
changes nothing visible; a stop on the page
frame, an inline element, an image, a table,
or a cell states nothing, the plain text and
search never see it, and the print
stylesheet's reset still wins over the emitted
declaration.
"""

from types import SimpleNamespace

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import (
    EpubParagraph, normalize_scroll_snap_stop)
from cypherlibrary.reader import (
    _STYLE, _block_html,
    _scroll_snap_stop_declarations,
    _segments_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def stops(found):
    return [(str(block), block.scroll_snap_stop)
            for block in found]


def test_inline_and_stylesheet_scroll_snap_stop():
    book = linked(
        '<div style="overflow: auto; '
        'scroll-snap-type: x mandatory">'
        '<p class="page" '
        'style="scroll-snap-align: start">'
        "página um</p>"
        '<p style="scroll-snap-align: center; '
        'scroll-snap-stop: always">'
        "destaque</p>"
        "<p>prosa comum</p></div>",
        ".page { scroll-snap-stop: always; }")
    found = book.chapters[0].blocks
    assert stops(found) == [
        ("página um", "always"),
        ("destaque", "always"),
        ("prosa comum", ""),
    ]
    # The pages keep the container's scroll snap
    # type and their own alignment beside the
    # stop.
    assert found[0].scroll_snap_type == "x mandatory"
    assert found[0].scroll_snap_align == "start"
    html = _block_html(found[1], _segments_html(found[1].segments))
    assert "scroll-snap-stop:always" in html


def test_values_ride_canonically_and_resets_alone():
    found = blocks(
        '<p style="scroll-snap-stop: ALWAYS">'
        "maiúsculas</p>"
        '<p style="scroll-snap-stop:  always  ">'
        "espaços</p>"
        '<p style="scroll-snap-stop: normal">'
        "comum</p>"
        '<p style="scroll-snap-stop: initial">'
        "inicial</p>"
        '<p style="scroll-snap-stop: unset">'
        "desfeito</p>")
    assert stops(found) == [
        # The keyword is case-insensitive in CSS
        # and rides in its canonical lowercase
        # form.
        ("maiúsculas", "always"),
        ("espaços", "always"),
        # Normal is the initial value: it lets the
        # scroll pass by and rides as no stop, as
        # initial and unset do.
        ("comum", ""),
        ("inicial", ""),
        ("desfeito", ""),
    ]


def test_cascade_specificity_source_order_and_important():
    book = linked(
        '<p class="x" style="scroll-snap-stop: normal">'
        "um</p>"
        '<p class="y" style="scroll-snap-stop: normal">'
        "dois</p>"
        '<p class="y" style="scroll-snap-stop: normal '
        '!important">três</p>'
        '<p id="z" class="x">quatro</p>'
        '<p class="late">cinco</p>'
        '<p class="early">seis</p>'
        '<p style="scroll-snap-stop: always; '
        'scroll-snap-stop: normal">sete</p>'
        '<p style="scroll-snap-stop: always; '
        'scroll-snap-stop: bogus">oito</p>'
        '<p style="scroll-snap-stop: always; '
        'scroll-snap-stop: always always">nove</p>'
        '<p class="imp" style="scroll-snap-stop: '
        'normal">dez</p>',
        ".x { scroll-snap-stop: always; }"
        ".y { scroll-snap-stop: always !important; }"
        "#z { scroll-snap-stop: normal; }"
        ".late { scroll-snap-stop: normal; }"
        ".late { scroll-snap-stop: always; }"
        ".early { scroll-snap-stop: always; }"
        ".early { scroll-snap-stop: normal; }"
        ".imp { scroll-snap-stop: always "
        "!important; }")
    assert stops(book.chapters[0].blocks) == [
        # A stated normal overrides the stylesheet
        # stop.
        ("um", ""),
        # A stylesheet !important beats a normal
        # inline normal; an inline !important
        # beats everything.
        ("dois", "always"),
        ("três", ""),
        # An id rule beats a class rule.
        ("quatro", ""),
        # Equal specificity: the later rule in
        # source order wins, reset included.
        ("cinco", "always"),
        ("seis", ""),
        # Within one block the last valid statement
        # wins; an unread one states nothing and
        # the earlier stop stands. Two keywords
        # are not a value of this property, so
        # they state nothing the same way.
        ("sete", ""),
        ("oito", "always"),
        ("nove", "always"),
        # A stylesheet !important beats a normal
        # inline reset too.
        ("dez", "always"),
    ]


def test_resets_and_inherit():
    found = blocks(
        '<div style="scroll-snap-stop: always">'
        '<p style="scroll-snap-stop: inherit">'
        "herda</p>"
        '<p style="scroll-snap-stop: initial">'
        "reinicia</p>"
        '<p style="scroll-snap-stop: unset">'
        "desfaz</p>"
        '<p style="scroll-snap-stop: normal">'
        "comum</p>"
        "</div>"
        '<p style="scroll-snap-stop: inherit">'
        "sem pai</p>")
    assert stops(found) == [
        # The stop is carried at block level, as
        # the scroll snap alignment is: inherit
        # takes the container's stamped stop, and
        # a stated reset removes only the block's
        # own stop, not the container's.
        ("herda", "always"),
        ("reinicia", "always"),
        ("desfaz", "always"),
        ("comum", "always"),
        ("sem pai", ""),
    ]


def test_nested_inherit_and_own_value_inside_container():
    found = blocks(
        '<div style="scroll-snap-stop: always">'
        '<div style="scroll-snap-stop: inherit">'
        "<p>aninhado</p></div>"
        '<div style="scroll-snap-stop: normal">'
        '<p style="scroll-snap-stop: inherit">'
        "herda perto</p>"
        '<p style="scroll-snap-stop: always">'
        "próprio</p>"
        "</div></div>")
    assert stops(found) == [
        # A container's own inherit resolves
        # against the container around it before it
        # stamps the blocks inside.
        ("aninhado", "always"),
        # A nearer container stating only the
        # reset states no stop of its own, so the
        # outer container's stop still stamps the
        # blocks inside it, and a block's own
        # stop stands beside it.
        ("herda perto", "always"),
        ("próprio", "always"),
    ]


def test_container_stamps_inner_blocks():
    book = linked(
        '<div class="pages"><p>dentro um</p>'
        '<p style="scroll-snap-stop: normal">'
        "próprio</p>"
        '<div style="scroll-snap-stop: always">'
        "<p>aninhado</p></div></div>"
        "<p>fora</p>",
        ".pages { scroll-snap-stop: always; }")
    assert stops(book.chapters[0].blocks) == [
        # A container's stop is stamped on each
        # block inside it, as with the scroll snap
        # alignment; a block's own reset removes
        # only its own stop, not the container's.
        ("dentro um", "always"),
        ("próprio", "always"),
        ("aninhado", "always"),
        ("fora", ""),
    ]


def test_list_details_and_figure():
    found = blocks(
        '<ul style="scroll-snap-stop: always">'
        "<li>item um</li>"
        '<li style="scroll-snap-stop: normal">'
        "item dois</li>"
        "</ul>"
        '<details style="scroll-snap-stop: always">'
        "<summary>rótulo</summary><p>dentro</p>"
        "</details>"
        '<figure style="scroll-snap-stop: always">'
        "<figcaption>legenda</figcaption></figure>")
    items = [(block.kind, str(block),
              block.scroll_snap_stop)
             for block in found
             if block.kind == "li"]
    assert items == [
        ("li", "item um", "always"),
        # The item's own reset removes only its
        # own stop, not the list's.
        ("li", "item dois", "always"),
    ]
    inner = []
    for block in found:
        for group in (getattr(block, "summary_blocks", []),
                      getattr(block, "blocks", []),
                      getattr(block, "ordered_blocks", [])):
            inner.extend(
                (str(part), part.scroll_snap_stop)
                for part in group
                if isinstance(part, EpubParagraph))
    assert inner == [
        ("rótulo", "always"),
        ("dentro", "always"),
        ("legenda", "always"),
    ]


def test_hostile_and_unread_values_state_nothing():
    found = blocks(
        '<p style="scroll-snap-stop: always always">'
        "duas palavras</p>"
        '<p style="scroll-snap-stop: inherit always">'
        "global ao lado</p>"
        '<p style="scroll-snap-stop: none">'
        "nenhum</p>"
        '<p style="scroll-snap-stop: revert">'
        "revertido</p>"
        '<p style="scroll-snap-stop: url(#b)">'
        "referência</p>"
        '<p style="scroll-snap-stop: var(--a)">'
        "variável</p>"
        '<p style="scroll-snap-stop: calc(always)">'
        "calculado</p>"
        '<p style="-webkit-scroll-snap-stop: always">'
        "prefixo</p>"
        '<p style="scroll-padding: 1em">'
        "margem</p>"
        '<p style="scroll-snap-stop: ">vazio</p>'
        '<p style="scroll-snap-stop: bogus">'
        "desconhecido</p>"
        '<p style="scroll-snap-stop: always; '
        'scroll-snap-stop: bogus">antes válido</p>'
        '<p>antes <span style="scroll-snap-stop: '
        'always">meio</span> depois</p>'
        '<p>antes <img src="x.png" alt="figura" '
        'style="scroll-snap-stop: always"/> depois</p>'
        '<table style="scroll-snap-stop: always"><tr>'
        '<td style="scroll-snap-stop: always">'
        "célula</td>"
        "</tr></table>")
    assert stops(found) == [
        # One invalid component invalidates the
        # whole declaration, as in CSS; none is
        # not a value of this property at all.
        ("duas palavras", ""),
        ("global ao lado", ""),
        ("nenhum", ""),
        ("revertido", ""),
        ("referência", ""),
        ("variável", ""),
        ("calculado", ""),
        ("prefixo", ""),
        # The scroll padding of the contents is not
        # read; only the stop is.
        ("margem", ""),
        ("vazio", ""),
        ("desconhecido", ""),
        ("antes válido", "always"),
        # A stop on an inline element alone, an
        # image, a table, or a cell is not read:
        # it rides at block level, as the scroll
        # snap alignment does.
        ("antes meio depois", ""),
        ("antes", ""),
        ("depois", ""),
        ("célula", ""),
    ]


def test_page_frame_is_not_read():
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'style="scroll-snap-stop: always"><head>'
        "<title>Capítulo</title></head>"
        '<body style="scroll-snap-stop: always">'
        "<p>prosa</p>"
        '<p style="scroll-snap-stop: always">'
        "quadro</p>"
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", xhtml)]))
    assert stops(book.chapters[0].blocks) == [
        # The page's own frame is the reader's to
        # choose.
        ("prosa", ""),
        ("quadro", "always"),
    ]


def test_reader_revalidates_a_forged_block_value():
    assert normalize_scroll_snap_stop(
        "always") == "always"
    assert normalize_scroll_snap_stop(
        " ALWAYS ") == "always"
    assert normalize_scroll_snap_stop("normal") == ""
    assert normalize_scroll_snap_stop("none") == ""
    assert normalize_scroll_snap_stop(
        "always always") == ""
    assert normalize_scroll_snap_stop("initial") == ""
    assert normalize_scroll_snap_stop("unset") == ""
    assert normalize_scroll_snap_stop("inherit") == ""
    assert normalize_scroll_snap_stop("revert") == ""
    assert normalize_scroll_snap_stop("url(x)") == ""
    assert normalize_scroll_snap_stop(
        "always; background:url(x)") == ""
    assert normalize_scroll_snap_stop(None) == ""
    assert _scroll_snap_stop_declarations(
        EpubParagraph(
            "x", scroll_snap_stop="always")) == [
                "scroll-snap-stop:always"]
    assert _scroll_snap_stop_declarations(
        EpubParagraph("x")) == []
    # A hand-built block carrying hostile text can
    # only ever produce the canonical keyword.
    forged = SimpleNamespace(
        scroll_snap_stop="always; } body { display:none")
    assert _scroll_snap_stop_declarations(forged) == []
    forged = SimpleNamespace(
        scroll_snap_stop="ALWAYS")
    assert _scroll_snap_stop_declarations(forged) == [
        "scroll-snap-stop:always"]
    forged = SimpleNamespace(scroll_snap_stop="normal")
    assert _scroll_snap_stop_declarations(forged) == []
    # The print stylesheet still resets every
    # scroll snap stop, so the emitted
    # declaration never reaches paper.
    print_block = _STYLE.split("@media print{", 1)[1]
    assert "scroll-snap-stop:normal!important" in print_block


def test_plain_text_and_search_are_unchanged():
    found = blocks(
        '<p style="scroll-snap-stop: always">'
        "palavra procurada</p>")
    assert [str(block) for block in found] == [
        "palavra procurada"]
    assert found[0].scroll_snap_stop == "always"


def test_html_fallback_reads_it_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        "<style>.page { scroll-snap-stop: "
        "always; }"
        "</style>"
        "</head><body>"
        '<p class="page">quadro solto'
        '<div style="scroll-snap-stop:always"><p>dentro'
        '<p style="scroll-snap-stop:inherit">'
        "herda</div>"
        '<div style="scroll-snap-stop:normal">'
        '<ul style="scroll-snap-stop:always">'
        "<li>item aninhado</ul></div>"
        '<ul style="scroll-snap-stop:always">'
        "<li>item solto"
        "<li>outro item</ul>"
        "<p>fora</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block),
             block.scroll_snap_stop)
            for block in book.chapters[0].blocks] == [
        ("p", "quadro solto", "always"),
        ("p", "dentro", "always"),
        # An inherit in the fallback takes the
        # container's stop the same way.
        ("p", "herda", "always"),
        # The list inside the container states the
        # stop the container's reset does not, so
        # the item carries it.
        ("li", "item aninhado", "always"),
        ("li", "item solto", "always"),
        ("li", "outro item", "always"),
        ("p", "fora", ""),
    ]
