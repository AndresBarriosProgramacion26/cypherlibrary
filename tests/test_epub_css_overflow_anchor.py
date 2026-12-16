"""EPUB CSS overflow-anchor: the
scroll anchoring a passage is set
with (``.log { overflow-anchor:
none; }`` for a chat-like or
log-like block where the view must
not jump when content above it
changes size) used to flatten to
the browser's own anchoring; the
words rode, the stillness did not.
The reader now reads
``overflow-anchor`` from inline
styles and the chapter's
stylesheets under the same cascade
as the margin trim, reduced to the
one canonical keyword ``none``,
lowercased however the book
spelled it, and no other CSS text
reaches the page. ``auto`` is the
initial value, anchoring left to
the browser, so it rides as the
reset it is, as ``initial`` and
``unset`` do; ``normal`` and
``revert`` are not values of this
property in CSS, so a stated one
is an invalid declaration that
takes no part in the cascade, and
a second keyword beside the
first, a global keyword beside
another value, a quoted value,
``url()``, ``var()``, ``calc()``,
a backslash escape, a
vendor-prefixed spelling, and any
other value likewise state
nothing. In a browser the
property does not inherit and
applies to every element; this
reader carries it at block level,
as it carries the margin trim — a
container's ``none`` is stamped
on each text block inside it, the
nearest stated ``none`` winning
whole, a block's own over its
container's, and a ``none``
stated on an inline element or an
image alone is not read. A stated
``auto``, ``initial``, or
``unset`` wins its own cascade,
but because the property does not
inherit it does not undo a
container's stamp, as a stated
reset does not for the other
non-inherited settings this reader
carries; ``inherit`` takes the
enclosing container's ``none``
where that is stamped. The
anchoring only ever tells the
browser whether it may hold the
scroll position against this
block — no word is moved, hidden,
or taken from the text, and where
the browser does not support the
property the block anchors as
before; an anchoring on the page
frame, an inline element, an
image, a scene break, a table, or
a cell states nothing, the plain
text and search never see it, and
the print stylesheet's reset
still wins over the emitted
declaration.
"""

from types import SimpleNamespace

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import (
    EpubParagraph, normalize_overflow_anchor)
from cypherlibrary.reader import (
    _STYLE, _block_html,
    _overflow_anchor_declarations,
    _segments_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def anchors(found):
    return [(str(block), block.overflow_anchor)
            for block in found]


def test_inline_and_stylesheet_anchor():
    book = linked(
        '<p class="log">registro parado</p>'
        '<p style="overflow-anchor: none">'
        "quieto</p>"
        '<p style="overflow-anchor: auto">'
        "ancorado</p>"
        "<p>prosa comum</p>",
        ".log { overflow-anchor: none; }")
    found = book.chapters[0].blocks
    assert anchors(found) == [
        ("registro parado", "none"),
        ("quieto", "none"),
        # Auto is the initial value, the
        # browser's own anchoring: it
        # needs no stating and rides as
        # nothing.
        ("ancorado", ""),
        ("prosa comum", ""),
    ]
    html = _block_html(found[0], _segments_html(found[0].segments))
    assert html == (
        '<p style="overflow-anchor:none">'
        "registro parado</p>")


def test_keyword_rides_canonically_and_resets_alone():
    found = blocks(
        '<p style="overflow-anchor:  NONE  ">'
        "maiúscula</p>"
        '<p style="overflow-anchor: NoNe">'
        "misturada</p>"
        '<p style="overflow-anchor: AUTO">'
        "automática</p>"
        '<p style="overflow-anchor: initial">'
        "inicial</p>"
        '<p style="overflow-anchor: unset">'
        "desfeito</p>")
    assert anchors(found) == [
        # The keyword rides lowercased
        # however the book spelled it.
        ("maiúscula", "none"),
        ("misturada", "none"),
        # Auto is the initial value: it
        # rides as the stated reset it
        # is, as initial and unset do,
        # stating no stilling of its own.
        ("automática", ""),
        ("inicial", ""),
        ("desfeito", ""),
    ]


def test_cascade_specificity_source_order_and_important():
    book = linked(
        '<p class="x" '
        'style="overflow-anchor: auto">um</p>'
        '<p class="y" '
        'style="overflow-anchor: auto">dois</p>'
        '<p class="y" '
        'style="overflow-anchor: auto '
        '!important">três</p>'
        '<p id="z" class="x">quatro</p>'
        '<p id="w" class="a">cinco</p>'
        '<p class="late">seis</p>'
        '<p class="early">sete</p>'
        '<p style="overflow-anchor: none; '
        'overflow-anchor: auto">oito</p>'
        '<p style="overflow-anchor: none; '
        'overflow-anchor: bogus">nove</p>'
        '<p style="overflow-anchor: none; '
        'overflow-anchor: normal">dez</p>',
        ".x { overflow-anchor: none; }"
        ".y { overflow-anchor: none !important; }"
        "#z { overflow-anchor: auto; }"
        ".a { overflow-anchor: auto; }"
        "#w { overflow-anchor: none; }"
        ".late { overflow-anchor: auto; }"
        ".late { overflow-anchor: none; }"
        ".early { overflow-anchor: none; }"
        ".early { overflow-anchor: auto; }")
    assert anchors(book.chapters[0].blocks) == [
        # A stated auto reset overrides
        # the stylesheet stilling.
        ("um", ""),
        # A stylesheet !important beats a
        # normal inline reset; an inline
        # !important beats everything.
        ("dois", "none"),
        ("três", ""),
        # An id rule beats a class rule,
        # reset and stilling alike.
        ("quatro", ""),
        ("cinco", "none"),
        # Equal specificity: the later rule
        # in source order wins, reset
        # included.
        ("seis", "none"),
        ("sete", ""),
        # Within one block the last valid
        # statement wins; an unread one
        # states nothing and the earlier
        # stilling stands. A stated normal
        # is not a value of this property,
        # so it states nothing the same
        # way.
        ("oito", ""),
        ("nove", "none"),
        ("dez", "none"),
    ]


def test_resets_and_inherit():
    found = blocks(
        '<div style="overflow-anchor: none">'
        '<p style="overflow-anchor: inherit">'
        "herda</p>"
        '<p style="overflow-anchor: initial">'
        "reinicia</p>"
        '<p style="overflow-anchor: unset">'
        "desfaz</p>"
        '<p style="overflow-anchor: auto">'
        "reancora</p>"
        "<p>sem declarar</p>"
        "</div>"
        '<p style="overflow-anchor: inherit">'
        "sem pai</p>")
    assert anchors(found) == [
        # Inherit and an unstated block
        # take the container's stamped
        # none. A stated reset wins its
        # own cascade, but the property
        # does not inherit, so it does
        # not undo the container's stamp:
        # the honest cost of carrying the
        # anchoring at block level, as
        # with the margin trim.
        ("herda", "none"),
        ("reinicia", "none"),
        ("desfaz", "none"),
        ("reancora", "none"),
        ("sem declarar", "none"),
        ("sem pai", ""),
    ]


def test_container_anchor_stamps_inner_blocks():
    book = linked(
        '<div class="log"><p>dentro um</p>'
        '<p style="overflow-anchor: none">'
        "próprio</p>"
        '<div style="overflow-anchor: auto">'
        "<p>aninhado</p></div></div>"
        '<div style="overflow-anchor: auto">'
        "<p>só reinício</p></div>"
        "<p>fora</p>",
        ".log { overflow-anchor: none; }")
    assert anchors(book.chapters[0].blocks) == [
        # A container's none is stamped on
        # each block inside it, the
        # nearest stated none winning
        # whole where containers nest, a
        # block's own over its
        # container's, as with the margin
        # trim; an auto container states
        # no stilling of its own and does
        # not undo the outer stamp.
        ("dentro um", "none"),
        ("próprio", "none"),
        ("aninhado", "none"),
        ("só reinício", ""),
        ("fora", ""),
    ]


def test_list_items_carry_the_list_anchor():
    book = linked(
        '<ul class="log"><li>item um</li>'
        '<li style="overflow-anchor: none">'
        "item dois</li>"
        "</ul><p>fora</p>",
        ".log { overflow-anchor: none; }")
    found = book.chapters[0].blocks
    assert [(block.kind, str(block),
             block.overflow_anchor)
            for block in found] == [
        ("li", "item um", "none"),
        ("li", "item dois", "none"),
        ("p", "fora", ""),
    ]


def test_details_and_figure_inner_blocks():
    found = blocks(
        '<details style="overflow-anchor: none">'
        "<summary>rótulo</summary><p>dentro</p>"
        "</details>"
        '<figure style="overflow-anchor: none">'
        "<figcaption>legenda</figcaption></figure>")
    inner = []
    for block in found:
        for group in (getattr(block, "summary_blocks", []),
                      getattr(block, "blocks", []),
                      getattr(block, "ordered_blocks", [])):
            inner.extend(
                (str(part), part.overflow_anchor)
                for part in group
                if isinstance(part, EpubParagraph))
    assert inner == [
        ("rótulo", "none"),
        ("dentro", "none"),
        ("legenda", "none"),
    ]


def test_hostile_and_unread_values_state_nothing():
    found = blocks(
        '<p style="overflow-anchor: normal">'
        "normal</p>"
        '<p style="overflow-anchor: revert">'
        "revertida</p>"
        '<p style="overflow-anchor: revert-layer">'
        "camada</p>"
        '<p style="overflow-anchor: none auto">'
        "duas</p>"
        '<p style="overflow-anchor: auto none">'
        "duas ao contrário</p>"
        '<p style="overflow-anchor: initial none">'
        "global junto</p>"
        '<p style="overflow-anchor: inherit none">'
        "herda junto</p>"
        "<p style=\"overflow-anchor: 'none'\">"
        "citada</p>"
        '<p style="overflow-anchor: url(#b)">'
        "referência</p>"
        '<p style="overflow-anchor: var(--a)">'
        "variável</p>"
        '<p style="overflow-anchor: calc(1)">'
        "calculada</p>"
        '<p style="overflow-anchor: no\\ne">'
        "escape</p>"
        '<p style="-webkit-overflow-anchor: none">'
        "prefixo</p>"
        '<p style="overflow-anchor: --none">'
        "nome próprio</p>"
        '<p style="overflow-anchor: ">vazia</p>'
        '<p style="overflow-anchor: bogus">'
        "desconhecida</p>")
    assert anchors(found) == [
        ("normal", ""),
        ("revertida", ""),
        ("camada", ""),
        # One invalid component invalidates
        # the whole declaration, as in CSS:
        # a second keyword, and a global
        # keyword beside another value,
        # state nothing.
        ("duas", ""),
        ("duas ao contrário", ""),
        ("global junto", ""),
        ("herda junto", ""),
        ("citada", ""),
        ("referência", ""),
        ("variável", ""),
        ("calculada", ""),
        ("escape", ""),
        ("prefixo", ""),
        ("nome próprio", ""),
        ("vazia", ""),
        ("desconhecida", ""),
    ]


def test_inline_image_table_and_scene_break_state_nothing():
    found = blocks(
        '<p>antes <span '
        'style="overflow-anchor: none">'
        "meio</span> depois</p>"
        '<p>antes <img src="x.png" alt="figura" '
        'style="overflow-anchor: none"/> '
        "depois</p>"
        '<hr style="overflow-anchor: none"/>'
        '<table style="overflow-anchor: none">'
        "<tr>"
        '<td style="overflow-anchor: none">'
        "célula</td>"
        "</tr></table>")
    # An anchoring on an inline element
    # alone, an image, a scene break, a
    # table, or a cell is not read: it
    # rides at block level, as the margin
    # trim does.
    assert [(block.kind, str(block),
             block.overflow_anchor)
            for block in found] == [
        ("p", "antes meio depois", ""),
        ("p", "antes", ""),
        ("p", "depois", ""),
        ("hr", "* * *", ""),
        ("tr", "célula", ""),
    ]


def test_page_frame_is_not_read():
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'style="overflow-anchor: none"><head>'
        "<title>Capítulo</title></head>"
        '<body style="overflow-anchor: none">'
        "<p>prosa</p>"
        '<p style="overflow-anchor: none">'
        "quieto</p>"
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", xhtml)]))
    assert anchors(book.chapters[0].blocks) == [
        # The page's own frame is the
        # reader's to choose.
        ("prosa", ""),
        ("quieto", "none"),
    ]


def test_reader_revalidates_a_forged_block_value():
    assert normalize_overflow_anchor("none") == "none"
    assert normalize_overflow_anchor(
        " NONE ") == "none"
    assert normalize_overflow_anchor("auto") == ""
    assert normalize_overflow_anchor("initial") == ""
    assert normalize_overflow_anchor("unset") == ""
    assert normalize_overflow_anchor("normal") == ""
    assert normalize_overflow_anchor("revert") == ""
    assert normalize_overflow_anchor("revert-layer") == ""
    assert normalize_overflow_anchor("inherit") == ""
    assert normalize_overflow_anchor("none auto") == ""
    assert normalize_overflow_anchor("initial none") == ""
    assert normalize_overflow_anchor("url(x)") == ""
    assert normalize_overflow_anchor(
        "none; background:url(x)") == ""
    assert normalize_overflow_anchor(None) == ""
    assert _overflow_anchor_declarations(
        EpubParagraph(
            "x", overflow_anchor="none")) == [
                "overflow-anchor:none"]
    assert _overflow_anchor_declarations(
        EpubParagraph("x")) == []
    # A hand-built block carrying hostile
    # text can only ever produce the one
    # canonical keyword.
    forged = SimpleNamespace(
        overflow_anchor="none; } body { display:none")
    assert _overflow_anchor_declarations(forged) == []
    forged = SimpleNamespace(
        overflow_anchor=" NONE ")
    assert _overflow_anchor_declarations(
        forged) == ["overflow-anchor:none"]
    # The print stylesheet still resets
    # every anchoring, so the emitted
    # declaration never reaches paper.
    print_block = _STYLE.split("@media print{", 1)[1]
    assert "overflow-anchor:auto!important" \
        in print_block


def test_plain_text_and_search_are_unchanged():
    found = blocks(
        '<p style="overflow-anchor: none">'
        "palavra procurada</p>")
    assert [str(block) for block in found] == [
        "palavra procurada"]
    assert found[0].overflow_anchor == "none"


def test_html_fallback_reads_anchor_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        "<style>.log { overflow-anchor: none; }"
        "</style>"
        "</head><body>"
        '<p class="log">quieto solto'
        '<div style="overflow-anchor:none">'
        "<p>dentro"
        '<p style="overflow-anchor:auto">'
        "reiniciado</div>"
        '<div style="overflow-anchor:none">'
        '<ul style="overflow-anchor:auto">'
        "<li>item aninhado</ul></div>"
        '<ul style="overflow-anchor:none">'
        "<li>item solto"
        "<li>outro item</ul>"
        "<p>fora</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block),
             block.overflow_anchor)
            for block in book.chapters[0].blocks] == [
        ("p", "quieto solto", "none"),
        ("p", "dentro", "none"),
        # A stated auto reset inside a
        # stilled container does not undo
        # the container's stamp, as in the
        # XML path.
        ("p", "reiniciado", "none"),
        # The list's auto states no
        # stilling of its own, so the
        # div's none still reaches the
        # item.
        ("li", "item aninhado", "none"),
        ("li", "item solto", "none"),
        ("li", "outro item", "none"),
        ("p", "fora", ""),
    ]
