"""EPUB CSS margin-trim: the trimmed
child margins a boxed aside or a
pull quote is set with (``.boxed {
margin-trim: block-start block-end; }``,
the first child's top margin and the
last child's bottom margin trimmed
where they meet the container's edges)
used to flatten to the reader's
standing margins; the words rode, the
trim did not. The reader now reads
``margin-trim`` from inline styles and
the chapter's stylesheets under the
same cascade as the text box trim,
reduced to the canonical combination —
any of ``block-start``, ``block-end``,
``inline-start``, and ``inline-end``,
each at most once, single-spaced in
that order however the book stated
them — and no CSS text reaches the
page. ``none`` is the initial value and
trims nothing, so it rides as the reset
it is, as ``initial`` and ``unset`` do
(the property does not inherit, so
``unset`` is the initial value);
``auto``, ``normal``, and ``revert``
are not values of this property in CSS,
so a stated one is an invalid
declaration that takes no part in the
cascade, and a repeated token, ``none``
beside another token, a quoted value,
``url()``, ``var()``, ``calc()``, a
backslash escape, a vendor-prefixed
spelling, and any other value likewise
state nothing. In a browser the
property does not inherit and applies
to a block container; this reader
carries it at block level, as it
carries the text box trim — a
container's trim is stamped on each
text block inside it, the nearest
stated combination winning whole, a
block's own over its container's, and a
trim stated on an inline element or an
image alone is not read. A stated
``none``, ``initial``, or ``unset``
resets the trim away, winning its
cascade; ``inherit`` takes the
enclosing container's trim where that
is stamped, and neither undoes a
trimmed container. The trim only ever
takes child margin space away at the
container's edges — no word is moved,
hidden, or taken from the text, and
where the browser does not support the
property the block reads with its
margins standing; a trim on the page
frame, an inline element, an image, a
scene break, a table, or a cell states
nothing, the plain text and search
never see it, and the print
stylesheet's reset still wins over the
emitted declaration.
"""

from types import SimpleNamespace

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import (
    EpubParagraph, normalize_margin_trim)
from cypherlibrary.reader import (
    _STYLE, _block_html,
    _margin_trim_declarations,
    _segments_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def trims(found):
    return [(str(block), block.margin_trim)
            for block in found]


def test_inline_and_stylesheet_trim():
    book = linked(
        '<p class="boxed">Caixa justa</p>'
        '<p style="margin-trim: block-start">'
        "abertura</p>"
        "<p>prosa comum</p>",
        ".boxed { margin-trim: "
        "block-start block-end; }")
    found = book.chapters[0].blocks
    assert trims(found) == [
        ("Caixa justa", "block-start block-end"),
        ("abertura", "block-start"),
        ("prosa comum", ""),
    ]
    html = _block_html(found[0], _segments_html(found[0].segments))
    assert html == (
        '<p style="margin-trim:'
        'block-start block-end">'
        "Caixa justa</p>")


def test_combinations_ride_canonically_and_reset_alone():
    found = blocks(
        '<p style="margin-trim: inline-end '
        'block-start">ordem trocada</p>'
        '<p style="margin-trim:  INLINE-START   '
        'inline-end block-end block-start  ">'
        "todas</p>"
        '<p style="margin-trim: block-end">fim</p>'
        '<p style="margin-trim: NONE">nenhum</p>'
        '<p style="margin-trim: initial">'
        "inicial</p>"
        '<p style="margin-trim: unset">'
        "desfeito</p>")
    assert trims(found) == [
        # Each combination rides in canonical
        # order, case and spacing canonicalized,
        # however the book stated the tokens.
        ("ordem trocada", "block-start inline-end"),
        ("todas", "block-start block-end "
         "inline-start inline-end"),
        ("fim", "block-end"),
        # None is the initial value: it trims
        # nothing and rides as none, as initial
        # and unset do.
        ("nenhum", ""),
        ("inicial", ""),
        ("desfeito", ""),
    ]


def test_cascade_specificity_source_order_and_important():
    book = linked(
        '<p class="x" '
        'style="margin-trim: none">um</p>'
        '<p class="y" '
        'style="margin-trim: none">dois</p>'
        '<p class="y" '
        'style="margin-trim: none '
        '!important">três</p>'
        '<p id="z" class="x">quatro</p>'
        '<p class="late">cinco</p>'
        '<p class="early">seis</p>'
        '<p style="margin-trim: block-start; '
        'margin-trim: none">sete</p>'
        '<p style="margin-trim: block-start; '
        'margin-trim: bogus">oito</p>'
        '<p style="margin-trim: block-start; '
        'margin-trim: auto">nove</p>',
        ".x { margin-trim: block-start block-end; }"
        ".y { margin-trim: block-start !important; }"
        "#z { margin-trim: none; }"
        ".late { margin-trim: none; }"
        ".late { margin-trim: inline-end; }"
        ".early { margin-trim: inline-end; }"
        ".early { margin-trim: none; }")
    assert trims(book.chapters[0].blocks) == [
        # A stated none overrides the
        # stylesheet trim.
        ("um", ""),
        # A stylesheet !important beats a normal
        # inline reset; an inline !important
        # beats everything.
        ("dois", "block-start"),
        ("três", ""),
        # An id rule beats a class rule.
        ("quatro", ""),
        # Equal specificity: the later rule in
        # source order wins, reset included.
        ("cinco", "inline-end"),
        ("seis", ""),
        # Within one block the last valid
        # statement wins; an unread one states
        # nothing and the earlier trim stands.
        # A stated auto is not a value of this
        # property, so it states nothing the
        # same way.
        ("sete", ""),
        ("oito", "block-start"),
        ("nove", "block-start"),
    ]


def test_resets_and_inherit():
    found = blocks(
        '<div style="margin-trim: '
        'block-start block-end">'
        '<p style="margin-trim: inherit">'
        "herda</p>"
        '<p style="margin-trim: initial">'
        "reinicia</p>"
        '<p style="margin-trim: unset">'
        "desfaz</p>"
        '<p style="margin-trim: none">'
        "anula</p>"
        "</div>"
        '<p style="margin-trim: inherit">'
        "sem pai</p>")
    assert trims(found) == [
        # The trim is carried at block level,
        # as the text box trim is: inherit
        # takes the container's stamped trim,
        # and a stated reset removes only the
        # block's own trim, not the
        # container's.
        ("herda", "block-start block-end"),
        ("reinicia", "block-start block-end"),
        ("desfaz", "block-start block-end"),
        ("anula", "block-start block-end"),
        ("sem pai", ""),
    ]


def test_container_trim_stamps_inner_blocks():
    book = linked(
        '<div class="boxed"><p>dentro um</p>'
        '<p style="margin-trim: inline-end">'
        "próprio</p>"
        '<div style="margin-trim: block-start">'
        "<p>aninhado</p></div></div>"
        "<p>fora</p>",
        ".boxed { margin-trim: "
        "block-start block-end; }")
    assert trims(book.chapters[0].blocks) == [
        # A container's trim is stamped on each
        # block inside it, the nearest stated
        # combination winning whole where
        # containers nest, a block's own over
        # its container's, as with the text
        # box trim.
        ("dentro um", "block-start block-end"),
        ("próprio", "inline-end"),
        ("aninhado", "block-start"),
        ("fora", ""),
    ]


def test_list_items_carry_the_list_trim():
    book = linked(
        '<ul class="boxed"><li>item um</li>'
        '<li style="margin-trim: block-end">'
        "item dois</li>"
        "</ul><p>fora</p>",
        ".boxed { margin-trim: block-start; }")
    found = book.chapters[0].blocks
    assert [(block.kind, str(block),
             block.margin_trim)
            for block in found] == [
        ("li", "item um", "block-start"),
        ("li", "item dois", "block-end"),
        ("p", "fora", ""),
    ]


def test_details_and_figure_inner_blocks():
    found = blocks(
        '<details style="margin-trim: '
        'block-start block-end">'
        "<summary>rótulo</summary><p>dentro</p>"
        "</details>"
        '<figure style="margin-trim: inline-start">'
        "<figcaption>legenda</figcaption></figure>")
    inner = []
    for block in found:
        for group in (getattr(block, "summary_blocks", []),
                      getattr(block, "blocks", []),
                      getattr(block, "ordered_blocks", [])):
            inner.extend(
                (str(part), part.margin_trim)
                for part in group
                if isinstance(part, EpubParagraph))
    assert inner == [
        ("rótulo", "block-start block-end"),
        ("dentro", "block-start block-end"),
        ("legenda", "inline-start"),
    ]


def test_hostile_and_unread_values_state_nothing():
    found = blocks(
        '<p style="margin-trim: auto">'
        "automático</p>"
        '<p style="margin-trim: normal">'
        "normal</p>"
        '<p style="margin-trim: revert">'
        "revertido</p>"
        '<p style="margin-trim: block-start '
        'block-start">repetido</p>'
        '<p style="margin-trim: none '
        'block-start">none junto</p>'
        '<p style="margin-trim: block-start '
        'none">none depois</p>'
        '<p style="margin-trim: start">'
        "só start</p>"
        '<p style="margin-trim: block">'
        "só block</p>"
        '<p style="margin-trim: '
        'block-start bogus">palavra a mais</p>'
        '<p style="margin-trim: '
        "'block-start'\">citado</p>"
        '<p style="margin-trim: url(#b)">'
        "referência</p>"
        '<p style="margin-trim: var(--a)">'
        "variável</p>"
        '<p style="margin-trim: calc(1)">'
        "calculado</p>"
        '<p style="margin-trim: block\\-start">'
        "escape</p>"
        '<p style="-webkit-margin-trim: '
        'block-start">prefixo</p>'
        '<p style="margin-trim: ">vazio</p>'
        '<p style="margin-trim: bogus">'
        "desconhecido</p>")
    assert trims(found) == [
        ("automático", ""),
        ("normal", ""),
        ("revertido", ""),
        # One invalid component invalidates
        # the whole declaration, as in CSS: a
        # repeated token, and none beside
        # another token, state nothing.
        ("repetido", ""),
        ("none junto", ""),
        ("none depois", ""),
        ("só start", ""),
        ("só block", ""),
        ("palavra a mais", ""),
        ("citado", ""),
        ("referência", ""),
        ("variável", ""),
        ("calculado", ""),
        ("escape", ""),
        ("prefixo", ""),
        ("vazio", ""),
        ("desconhecido", ""),
    ]


def test_inline_image_table_and_scene_break_state_nothing():
    found = blocks(
        '<p>antes <span '
        'style="margin-trim: block-start">'
        "meio</span> depois</p>"
        '<p>antes <img src="x.png" alt="figura" '
        'style="margin-trim: block-start"/> '
        "depois</p>"
        '<hr style="margin-trim: block-start"/>'
        '<table style="margin-trim: block-start">'
        "<tr>"
        '<td style="margin-trim: block-start">'
        "célula</td>"
        "</tr></table>")
    # A trim on an inline element alone, an
    # image, a scene break, a table, or a
    # cell is not read: it rides at block
    # level, as the text box trim does.
    assert [(block.kind, str(block),
             block.margin_trim)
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
        'style="margin-trim: block-start"><head>'
        "<title>Capítulo</title></head>"
        '<body style="margin-trim: block-start">'
        "<p>prosa</p>"
        '<p style="margin-trim: block-start">'
        "justo</p>"
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", xhtml)]))
    assert trims(book.chapters[0].blocks) == [
        # The page's own frame is the reader's
        # to choose.
        ("prosa", ""),
        ("justo", "block-start"),
    ]


def test_reader_revalidates_a_forged_block_value():
    assert normalize_margin_trim(
        "block-start") == "block-start"
    assert normalize_margin_trim(
        " INLINE-END block-start ") == (
            "block-start inline-end")
    assert normalize_margin_trim(
        "block-start block-end inline-start "
        "inline-end") == (
            "block-start block-end inline-start "
            "inline-end")
    assert normalize_margin_trim("none") == ""
    assert normalize_margin_trim("auto") == ""
    assert normalize_margin_trim("normal") == ""
    assert normalize_margin_trim("revert") == ""
    assert normalize_margin_trim("initial") == ""
    assert normalize_margin_trim("unset") == ""
    assert normalize_margin_trim("inherit") == ""
    assert normalize_margin_trim(
        "block-start block-start") == ""
    assert normalize_margin_trim(
        "none block-start") == ""
    assert normalize_margin_trim("url(x)") == ""
    assert normalize_margin_trim(
        "block-start; background:url(x)") == ""
    assert normalize_margin_trim(None) == ""
    assert _margin_trim_declarations(
        EpubParagraph(
            "x", margin_trim="inline-end block-start")) == [
                "margin-trim:block-start inline-end"]
    assert _margin_trim_declarations(
        EpubParagraph("x")) == []
    # A hand-built block carrying hostile text
    # can only ever produce a canonical
    # combination.
    forged = SimpleNamespace(
        margin_trim="block-start; } body { display:none")
    assert _margin_trim_declarations(forged) == []
    forged = SimpleNamespace(
        margin_trim=" INLINE-END ")
    assert _margin_trim_declarations(
        forged) == ["margin-trim:inline-end"]
    # The print stylesheet still resets every
    # trim, so the emitted declaration never
    # reaches paper.
    print_block = _STYLE.split("@media print{", 1)[1]
    assert "margin-trim:none!important" \
        in print_block


def test_plain_text_and_search_are_unchanged():
    found = blocks(
        '<p style="margin-trim: '
        'block-start block-end">'
        "palavra procurada</p>")
    assert [str(block) for block in found] == [
        "palavra procurada"]
    assert found[0].margin_trim == (
        "block-start block-end")


def test_html_fallback_reads_trim_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        "<style>.boxed { margin-trim: "
        "block-start block-end; }"
        "</style>"
        "</head><body>"
        '<p class="boxed">justo solto'
        '<div style="margin-trim:inline-start">'
        "<p>dentro"
        '<p style="margin-trim:inline-end">'
        "próprio</div>"
        '<div style="margin-trim:inline-start">'
        '<ul style="margin-trim:block-start">'
        "<li>item aninhado</ul></div>"
        '<ul style="margin-trim:block-end">'
        "<li>item solto"
        "<li>outro item</ul>"
        "<p>fora</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block),
             block.margin_trim)
            for block in book.chapters[0].blocks] == [
        ("p", "justo solto", "block-start block-end"),
        ("p", "dentro", "inline-start"),
        ("p", "próprio", "inline-end"),
        # The list inside the container is the
        # nearer stated trim, so it wins over
        # the div's.
        ("li", "item aninhado", "block-start"),
        ("li", "item solto", "block-end"),
        ("li", "outro item", "block-end"),
        ("p", "fora", ""),
    ]
