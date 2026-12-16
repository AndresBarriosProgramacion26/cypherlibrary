"""EPUB CSS text-box-trim: the flush
leading a heading or a caption is set
with (``.flush { text-box-trim:
trim-both; }``, the extra half-leading
space above the first line and below
the last trimmed away) used to flatten
to the reader's full leading; the words
rode, the trim did not. The reader now
reads ``text-box-trim`` from inline
styles and the chapter's stylesheets
under the same cascade as the initial
letter, reduced to the one canonical
keyword — ``trim-start``, ``trim-end``,
or ``trim-both`` — and no CSS text
reaches the page. ``none`` is the
initial value and trims nothing, so it
rides as the reset it is, as ``initial``
and ``unset`` do (the property does not
inherit, so ``unset`` is the initial
value); ``auto`` and ``normal`` are not
values of this property in CSS, so a
stated one is an invalid declaration
that takes no part in the cascade, and
``trim`` alone, a second keyword, a
quoted value, ``url()``, ``var()``,
``calc()``, a vendor-prefixed spelling,
and any other value likewise state
nothing. In a browser the property does
not inherit and applies to a block
container; this reader carries it at
block level, as it carries the initial
letter — a container's trim is stamped
on each text block inside it, the
nearest stated keyword winning whole, a
block's own over its container's, and a
trim stated on an inline element or an
image alone is not read. A stated
``none``, ``initial``, or ``unset``
resets the trim away, winning its
cascade; ``inherit`` takes the
enclosing container's trim where that
is stamped, and neither undoes a
trimmed container. The trim only ever
takes leading space away — no word is
moved, hidden, or taken from the text,
and where the browser does not support
the property the block reads with its
full leading; a trim on the page frame,
an inline element, an image, a table,
or a cell states nothing, the plain
text and search never see it, and the
print stylesheet's reset still wins
over the emitted declaration.
"""

from types import SimpleNamespace

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import (
    EpubParagraph, normalize_text_box_trim)
from cypherlibrary.reader import (
    _STYLE, _block_html,
    _segments_html,
    _text_box_trim_declarations)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def trims(found):
    return [(str(block), block.text_box_trim)
            for block in found]


def test_inline_and_stylesheet_trim():
    book = linked(
        '<p class="flush">Título justo</p>'
        '<p style="text-box-trim: trim-start">'
        "abertura</p>"
        "<p>prosa comum</p>",
        ".flush { text-box-trim: trim-both; }")
    found = book.chapters[0].blocks
    assert trims(found) == [
        ("Título justo", "trim-both"),
        ("abertura", "trim-start"),
        ("prosa comum", ""),
    ]
    html = _block_html(found[0], _segments_html(found[0].segments))
    assert html == (
        '<p style="text-box-trim:trim-both">'
        "Título justo</p>")


def test_keywords_ride_canonically_and_reset_alone():
    found = blocks(
        '<p style="text-box-trim: trim-start">'
        "início</p>"
        '<p style="text-box-trim: trim-end">fim</p>'
        '<p style="text-box-trim:  TRIM-BOTH  ">'
        "ambos</p>"
        '<p style="text-box-trim: NONE">nenhum</p>'
        '<p style="text-box-trim: initial">'
        "inicial</p>"
        '<p style="text-box-trim: unset">'
        "desfeito</p>")
    assert trims(found) == [
        # Each keyword rides as stated, case
        # and surrounding space canonicalized.
        ("início", "trim-start"),
        ("fim", "trim-end"),
        ("ambos", "trim-both"),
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
        'style="text-box-trim: none">um</p>'
        '<p class="y" '
        'style="text-box-trim: none">dois</p>'
        '<p class="y" '
        'style="text-box-trim: none '
        '!important">três</p>'
        '<p id="z" class="x">quatro</p>'
        '<p class="late">cinco</p>'
        '<p class="early">seis</p>'
        '<p style="text-box-trim: trim-both; '
        'text-box-trim: none">sete</p>'
        '<p style="text-box-trim: trim-both; '
        'text-box-trim: bogus">oito</p>'
        '<p style="text-box-trim: trim-both; '
        'text-box-trim: auto">nove</p>',
        ".x { text-box-trim: trim-both; }"
        ".y { text-box-trim: trim-both !important; }"
        "#z { text-box-trim: none; }"
        ".late { text-box-trim: none; }"
        ".late { text-box-trim: trim-end; }"
        ".early { text-box-trim: trim-end; }"
        ".early { text-box-trim: none; }")
    assert trims(book.chapters[0].blocks) == [
        # A stated none overrides the
        # stylesheet trim.
        ("um", ""),
        # A stylesheet !important beats a normal
        # inline reset; an inline !important
        # beats everything.
        ("dois", "trim-both"),
        ("três", ""),
        # An id rule beats a class rule.
        ("quatro", ""),
        # Equal specificity: the later rule in
        # source order wins, reset included.
        ("cinco", "trim-end"),
        ("seis", ""),
        # Within one block the last valid
        # statement wins; an unread one states
        # nothing and the earlier trim stands.
        # A stated auto is not a value of this
        # property, so it states nothing the
        # same way.
        ("sete", ""),
        ("oito", "trim-both"),
        ("nove", "trim-both"),
    ]


def test_resets_and_inherit():
    found = blocks(
        '<div style="text-box-trim: trim-both">'
        '<p style="text-box-trim: inherit">'
        "herda</p>"
        '<p style="text-box-trim: initial">'
        "reinicia</p>"
        '<p style="text-box-trim: unset">'
        "desfaz</p>"
        '<p style="text-box-trim: none">'
        "anula</p>"
        "</div>"
        '<p style="text-box-trim: inherit">'
        "sem pai</p>")
    assert trims(found) == [
        # The trim is carried at block level,
        # as the initial letter is: inherit
        # takes the container's stamped trim,
        # and a stated reset removes only the
        # block's own trim, not the
        # container's.
        ("herda", "trim-both"),
        ("reinicia", "trim-both"),
        ("desfaz", "trim-both"),
        ("anula", "trim-both"),
        ("sem pai", ""),
    ]


def test_container_trim_stamps_inner_blocks():
    book = linked(
        '<div class="flush"><p>dentro um</p>'
        '<p style="text-box-trim: trim-end">'
        "próprio</p>"
        '<div style="text-box-trim: trim-start">'
        "<p>aninhado</p></div></div>"
        "<p>fora</p>",
        ".flush { text-box-trim: trim-both; }")
    assert trims(book.chapters[0].blocks) == [
        # A container's trim is stamped on each
        # block inside it, the nearest stated
        # keyword winning whole where containers
        # nest, a block's own over its
        # container's, as with the initial
        # letter.
        ("dentro um", "trim-both"),
        ("próprio", "trim-end"),
        ("aninhado", "trim-start"),
        ("fora", ""),
    ]


def test_list_items_carry_the_list_trim():
    book = linked(
        '<ul class="flush"><li>item um</li>'
        '<li style="text-box-trim: trim-end">'
        "item dois</li>"
        "</ul><p>fora</p>",
        ".flush { text-box-trim: trim-both; }")
    found = book.chapters[0].blocks
    assert [(block.kind, str(block),
             block.text_box_trim)
            for block in found] == [
        ("li", "item um", "trim-both"),
        ("li", "item dois", "trim-end"),
        ("p", "fora", ""),
    ]


def test_details_and_figure_inner_blocks():
    found = blocks(
        '<details style="text-box-trim: trim-both">'
        "<summary>rótulo</summary><p>dentro</p>"
        "</details>"
        '<figure style="text-box-trim: trim-end">'
        "<figcaption>legenda</figcaption></figure>")
    inner = []
    for block in found:
        for group in (getattr(block, "summary_blocks", []),
                      getattr(block, "blocks", []),
                      getattr(block, "ordered_blocks", [])):
            inner.extend(
                (str(part), part.text_box_trim)
                for part in group
                if isinstance(part, EpubParagraph))
    assert inner == [
        ("rótulo", "trim-both"),
        ("dentro", "trim-both"),
        ("legenda", "trim-end"),
    ]


def test_hostile_and_unread_values_state_nothing():
    found = blocks(
        '<p style="text-box-trim: auto">'
        "automático</p>"
        '<p style="text-box-trim: normal">'
        "normal</p>"
        '<p style="text-box-trim: trim">'
        "só trim</p>"
        '<p style="text-box-trim: start">'
        "só start</p>"
        '<p style="text-box-trim: both">'
        "só both</p>"
        '<p style="text-box-trim: '
        'trim-start trim-end">duas palavras</p>'
        '<p style="text-box-trim: '
        'trim-both cap">palavra a mais</p>'
        '<p style="text-box-trim: \'trim-both\'">'
        "citado</p>"
        '<p style="text-box-trim: url(#b)">'
        "referência</p>"
        '<p style="text-box-trim: var(--a)">'
        "variável</p>"
        '<p style="text-box-trim: calc(1)">'
        "calculado</p>"
        '<p style="text-box-trim: trim\\-both">'
        "escape</p>"
        '<p style="-webkit-text-box-trim: '
        'trim-both">prefixo</p>'
        '<p style="text-box-trim: revert">'
        "revertido</p>"
        '<p style="text-box-trim: ">vazio</p>'
        '<p style="text-box-trim: bogus">'
        "desconhecido</p>"
        '<p>antes <span '
        'style="text-box-trim: trim-both">'
        "meio</span> depois</p>"
        '<p>antes <img src="x.png" alt="figura" '
        'style="text-box-trim: trim-both"/> '
        "depois</p>"
        '<table style="text-box-trim: trim-both">'
        "<tr>"
        '<td style="text-box-trim: trim-both">'
        "célula</td>"
        "</tr></table>")
    assert trims(found) == [
        ("automático", ""),
        ("normal", ""),
        ("só trim", ""),
        ("só start", ""),
        ("só both", ""),
        # One invalid component invalidates
        # the whole declaration, as in CSS.
        ("duas palavras", ""),
        ("palavra a mais", ""),
        ("citado", ""),
        ("referência", ""),
        ("variável", ""),
        ("calculado", ""),
        ("escape", ""),
        ("prefixo", ""),
        ("revertido", ""),
        ("vazio", ""),
        ("desconhecido", ""),
        # A trim on an inline element alone,
        # an image, a table, or a cell is not
        # read: it rides at block level, as
        # the initial letter does.
        ("antes meio depois", ""),
        ("antes", ""),
        ("depois", ""),
        ("célula", ""),
    ]


def test_text_box_shorthand_is_not_read():
    found = blocks(
        '<p style="text-box: trim-both cap '
        'alphabetic">atalho</p>'
        '<p style="text-box-trim: trim-end">'
        "forma longa</p>")
    assert trims(found) == [
        # Only the longhand is read; the
        # ``text-box`` shorthand, which also
        # names the edges trimmed to, states
        # nothing here.
        ("atalho", ""),
        ("forma longa", "trim-end"),
    ]


def test_page_frame_is_not_read():
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'style="text-box-trim: trim-both"><head>'
        "<title>Capítulo</title></head>"
        '<body style="text-box-trim: trim-both">'
        "<p>prosa</p>"
        '<p style="text-box-trim: trim-both">'
        "justo</p>"
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", xhtml)]))
    assert trims(book.chapters[0].blocks) == [
        # The page's own frame is the reader's
        # to choose.
        ("prosa", ""),
        ("justo", "trim-both"),
    ]


def test_reader_revalidates_a_forged_block_value():
    assert normalize_text_box_trim(
        "trim-start") == "trim-start"
    assert normalize_text_box_trim(
        " TRIM-END ") == "trim-end"
    assert normalize_text_box_trim(
        "trim-both") == "trim-both"
    assert normalize_text_box_trim("none") == ""
    assert normalize_text_box_trim("auto") == ""
    assert normalize_text_box_trim("normal") == ""
    assert normalize_text_box_trim("initial") == ""
    assert normalize_text_box_trim("unset") == ""
    assert normalize_text_box_trim("inherit") == ""
    assert normalize_text_box_trim("trim") == ""
    assert normalize_text_box_trim(
        "trim-start trim-end") == ""
    assert normalize_text_box_trim("url(x)") == ""
    assert normalize_text_box_trim(
        "trim-both; background:url(x)") == ""
    assert normalize_text_box_trim(None) == ""
    assert _text_box_trim_declarations(
        EpubParagraph(
            "x", text_box_trim="trim-both")) == [
                "text-box-trim:trim-both"]
    assert _text_box_trim_declarations(
        EpubParagraph("x")) == []
    # A hand-built block carrying hostile text
    # can only ever produce a canonical keyword.
    forged = SimpleNamespace(
        text_box_trim="trim-both; } body { display:none")
    assert _text_box_trim_declarations(forged) == []
    forged = SimpleNamespace(
        text_box_trim=" TRIM-START ")
    assert _text_box_trim_declarations(
        forged) == ["text-box-trim:trim-start"]
    # The print stylesheet still resets every
    # trim, so the emitted declaration never
    # reaches paper.
    print_block = _STYLE.split("@media print{", 1)[1]
    assert "text-box-trim:none!important" \
        in print_block


def test_plain_text_and_search_are_unchanged():
    found = blocks(
        '<p style="text-box-trim: trim-both">'
        "palavra procurada</p>")
    assert [str(block) for block in found] == [
        "palavra procurada"]
    assert found[0].text_box_trim == "trim-both"


def test_html_fallback_reads_trim_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        "<style>.flush { text-box-trim: "
        "trim-both; }"
        "</style>"
        "</head><body>"
        '<p class="flush">justo solto'
        '<div style="text-box-trim:trim-start">'
        "<p>dentro"
        '<p style="text-box-trim:trim-end">'
        "próprio</div>"
        '<div style="text-box-trim:trim-start">'
        '<ul style="text-box-trim:trim-both">'
        "<li>item aninhado</ul></div>"
        '<ul style="text-box-trim:trim-both">'
        "<li>item solto"
        "<li>outro item</ul>"
        "<p>fora</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block),
             block.text_box_trim)
            for block in book.chapters[0].blocks] == [
        ("p", "justo solto", "trim-both"),
        ("p", "dentro", "trim-start"),
        ("p", "próprio", "trim-end"),
        # The list inside the container is the
        # nearer stated trim, so it wins over
        # the div's.
        ("li", "item aninhado", "trim-both"),
        ("li", "item solto", "trim-both"),
        ("li", "outro item", "trim-both"),
        ("p", "fora", ""),
    ]
