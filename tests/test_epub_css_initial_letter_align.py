"""EPUB CSS initial-letter-align: how the
drop cap a chapter opening sets aligns
against the text beside it (``.cap {
initial-letter: 3 2; initial-letter-align:
hanging; }``) used to flatten to the reader's
automatic alignment; the words rode, the
alignment did not. The reader now reads
``initial-letter-align`` from inline styles
and the chapter's stylesheets under the same
cascade as the initial letter, reduced to
the one canonical keyword — ``alphabetic``,
``hanging``, or ``ideographic`` — and no CSS
text reaches the page. ``auto`` is the
initial value, the alignment chosen from the
script of the letter itself, so it rides as
the reset it is, as ``initial`` and ``unset``
do (the property does not inherit, so
``unset`` is the initial value); ``normal``,
``none``, and ``revert`` are not values of
this property in CSS, so a stated one is an
invalid declaration that takes no part in
the cascade, and a second keyword, a quoted
value, ``url()``, ``var()``, ``calc()``, a
vendor-prefixed spelling, and any other value
likewise state nothing. In a browser the
property does not inherit and applies to a
block container (or its ``::first-letter``);
this reader carries it at block level, as it
carries the initial letter — a container's
alignment is stamped on each text block
inside it, the nearest stated keyword
winning whole, a block's own over its
container's, and an alignment stated on an
inline element, an image, or a
``::first-letter`` rule alone is not read. A
stated ``auto``, ``initial``, or ``unset``
resets the alignment away, winning its
cascade; ``inherit`` takes the enclosing
container's alignment where that is stamped,
and neither undoes an aligned container. The
alignment only ever aligns a first letter the
book itself marks — no letter is invented,
moved, or taken from the text, and where the
browser does not support the property the
block reads at the automatic alignment; an
alignment on the page frame, an inline
element, an image, a table, or a cell states
nothing, the plain text and search never see
it, and the print stylesheet's reset still
wins over the emitted declaration.
"""

from types import SimpleNamespace

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import (
    EpubParagraph, normalize_initial_letter_align)
from cypherlibrary.reader import (
    _STYLE, _block_html,
    _initial_letter_align_declarations,
    _segments_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def aligns(found):
    return [(str(block), block.initial_letter_align)
            for block in found]


def test_inline_and_stylesheet_alignment():
    book = linked(
        '<p class="cap">Era uma vez</p>'
        '<p style="initial-letter-align: ideographic">'
        "abertura</p>"
        "<p>prosa comum</p>",
        ".cap { initial-letter: 3 2; "
        "initial-letter-align: hanging; }")
    found = book.chapters[0].blocks
    assert aligns(found) == [
        ("Era uma vez", "hanging"),
        ("abertura", "ideographic"),
        ("prosa comum", ""),
    ]
    # The alignment composes with the drop cap
    # size it aligns; neither property reads
    # the other's declaration.
    assert found[0].initial_letter == "3 2"
    assert found[1].initial_letter == ""
    html = _block_html(found[0], _segments_html(found[0].segments))
    assert html == (
        '<p style="initial-letter:3 2;'
        'initial-letter-align:hanging">'
        "Era uma vez</p>")


def test_keywords_ride_and_resets_alone():
    found = blocks(
        '<p style="initial-letter-align: alphabetic">'
        "alfabético</p>"
        '<p style="initial-letter-align: HANGING ">'
        "pendente</p>"
        '<p style="initial-letter-align: ideographic">'
        "ideográfico</p>"
        '<p style="initial-letter-align: AUTO">'
        "automático</p>"
        '<p style="initial-letter-align: initial">'
        "inicial</p>"
        '<p style="initial-letter-align: unset">'
        "desfeito</p>")
    assert aligns(found) == [
        ("alfabético", "alphabetic"),
        # Case and surrounding space canonicalize.
        ("pendente", "hanging"),
        ("ideográfico", "ideographic"),
        # Auto is the initial value: it aligns
        # nothing of its own and rides as none,
        # as initial and unset do.
        ("automático", ""),
        ("inicial", ""),
        ("desfeito", ""),
    ]


def test_cascade_specificity_source_order_and_important():
    book = linked(
        '<p class="x" '
        'style="initial-letter-align: auto">um</p>'
        '<p class="y" '
        'style="initial-letter-align: auto">dois</p>'
        '<p class="y" '
        'style="initial-letter-align: auto '
        '!important">três</p>'
        '<p id="z" class="x">quatro</p>'
        '<p class="late">cinco</p>'
        '<p class="early">seis</p>'
        '<p style="initial-letter-align: hanging; '
        'initial-letter-align: auto">sete</p>'
        '<p style="initial-letter-align: hanging; '
        'initial-letter-align: bogus">oito</p>'
        '<p style="initial-letter-align: hanging; '
        'initial-letter-align: normal">nove</p>',
        ".x { initial-letter-align: hanging; }"
        ".y { initial-letter-align: hanging "
        "!important; }"
        "#z { initial-letter-align: auto; }"
        ".late { initial-letter-align: auto; }"
        ".late { initial-letter-align: alphabetic; }"
        ".early { initial-letter-align: alphabetic; }"
        ".early { initial-letter-align: auto; }")
    assert aligns(book.chapters[0].blocks) == [
        # A stated auto overrides the stylesheet
        # alignment.
        ("um", ""),
        # A stylesheet !important beats a normal
        # inline reset; an inline !important
        # beats everything.
        ("dois", "hanging"),
        ("três", ""),
        # An id rule beats a class rule.
        ("quatro", ""),
        # Equal specificity: the later rule in
        # source order wins, reset included.
        ("cinco", "alphabetic"),
        ("seis", ""),
        # Within one block the last valid
        # statement wins; an unread one states
        # nothing and the earlier alignment
        # stands. A stated normal is not a value
        # of this property, so it states nothing
        # the same way.
        ("sete", ""),
        ("oito", "hanging"),
        ("nove", "hanging"),
    ]


def test_resets_and_inherit():
    found = blocks(
        '<div style="initial-letter-align: hanging">'
        '<p style="initial-letter-align: inherit">'
        "herda</p>"
        '<p style="initial-letter-align: initial">'
        "reinicia</p>"
        '<p style="initial-letter-align: unset">'
        "desfaz</p>"
        '<p style="initial-letter-align: auto">'
        "automatiza</p>"
        "</div>"
        '<p style="initial-letter-align: inherit">'
        "sem pai</p>")
    assert aligns(found) == [
        # The alignment is carried at block
        # level, as the initial letter is:
        # inherit takes the container's stamped
        # alignment, and a stated reset removes
        # only the block's own alignment, not
        # the container's.
        ("herda", "hanging"),
        ("reinicia", "hanging"),
        ("desfaz", "hanging"),
        ("automatiza", "hanging"),
        ("sem pai", ""),
    ]


def test_container_alignment_stamps_inner_blocks():
    book = linked(
        '<div class="cap"><p>dentro um</p>'
        '<p style="initial-letter-align: alphabetic">'
        "próprio</p>"
        '<div style="initial-letter-align: ideographic">'
        "<p>aninhado</p></div></div>"
        "<p>fora</p>",
        ".cap { initial-letter-align: hanging; }")
    assert aligns(book.chapters[0].blocks) == [
        # A container's alignment is stamped on
        # each block inside it, the nearest
        # stated keyword winning whole where
        # containers nest, a block's own over
        # its container's, as with the initial
        # letter.
        ("dentro um", "hanging"),
        ("próprio", "alphabetic"),
        ("aninhado", "ideographic"),
        ("fora", ""),
    ]


def test_list_items_carry_the_list_alignment():
    book = linked(
        '<ul class="cap"><li>item um</li>'
        '<li style="initial-letter-align: alphabetic">'
        "item dois</li>"
        "</ul><p>fora</p>",
        ".cap { initial-letter-align: hanging; }")
    found = book.chapters[0].blocks
    assert [(block.kind, str(block),
             block.initial_letter_align)
            for block in found] == [
        ("li", "item um", "hanging"),
        ("li", "item dois", "alphabetic"),
        ("p", "fora", ""),
    ]


def test_details_and_figure_inner_blocks():
    found = blocks(
        '<details style="initial-letter-align: hanging">'
        "<summary>rótulo</summary><p>dentro</p>"
        "</details>"
        '<figure style="initial-letter-align: alphabetic">'
        "<figcaption>legenda</figcaption></figure>")
    inner = []
    for block in found:
        for group in (getattr(block, "summary_blocks", []),
                      getattr(block, "blocks", []),
                      getattr(block, "ordered_blocks", [])):
            inner.extend(
                (str(part), part.initial_letter_align)
                for part in group
                if isinstance(part, EpubParagraph))
    assert inner == [
        ("rótulo", "hanging"),
        ("dentro", "hanging"),
        ("legenda", "alphabetic"),
    ]


def test_hostile_and_unread_values_state_nothing():
    found = blocks(
        '<p style="initial-letter-align: normal">'
        "normal</p>"
        '<p style="initial-letter-align: none">'
        "nenhum</p>"
        '<p style="initial-letter-align: revert">'
        "revertido</p>"
        '<p style="initial-letter-align: hanging hanging">'
        "repetido</p>"
        '<p style="initial-letter-align: hanging alphabetic">'
        "dois valores</p>"
        '<p style="initial-letter-align: auto hanging">'
        "automático junto</p>"
        "<p style=\"initial-letter-align: 'hanging'\">"
        "citado</p>"
        '<p style="initial-letter-align: url(#b)">'
        "referência</p>"
        '<p style="initial-letter-align: var(--a)">'
        "variável</p>"
        '<p style="initial-letter-align: calc(1)">'
        "calculado</p>"
        '<p style="initial-letter-align: \\68 anging">'
        "escape</p>"
        '<p style="-webkit-initial-letter-align: hanging">'
        "prefixo</p>"
        '<p style="initial-letter-align: ">vazio</p>'
        '<p style="initial-letter-align: bogus">'
        "desconhecido</p>"
        '<p>antes <span '
        'style="initial-letter-align: hanging">'
        "meio</span> depois</p>"
        '<p>antes <img src="x.png" alt="figura" '
        'style="initial-letter-align: hanging"/> '
        "depois</p>"
        '<table style="initial-letter-align: hanging">'
        "<tr>"
        '<td style="initial-letter-align: hanging">'
        "célula</td>"
        "</tr></table>")
    assert aligns(found) == [
        ("normal", ""),
        ("nenhum", ""),
        ("revertido", ""),
        # A second keyword invalidates the whole
        # declaration, as in CSS.
        ("repetido", ""),
        ("dois valores", ""),
        ("automático junto", ""),
        ("citado", ""),
        ("referência", ""),
        ("variável", ""),
        ("calculado", ""),
        ("escape", ""),
        ("prefixo", ""),
        ("vazio", ""),
        ("desconhecido", ""),
        # An alignment on an inline element
        # alone, an image, a table, or a cell is
        # not read: it rides at block level, as
        # the initial letter does.
        ("antes meio depois", ""),
        ("antes", ""),
        ("depois", ""),
        ("célula", ""),
    ]


def test_first_letter_rule_is_not_read():
    book = linked(
        '<p class="cap">Era uma vez</p>',
        ".cap::first-letter { "
        "initial-letter-align: hanging; }")
    assert aligns(book.chapters[0].blocks) == [
        # The alignment rides on the block the
        # book states it on; a ::first-letter
        # rule alone states nothing here, and no
        # letter is invented for it.
        ("Era uma vez", ""),
    ]


def test_page_frame_is_not_read():
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'style="initial-letter-align: hanging"><head>'
        "<title>Capítulo</title></head>"
        '<body style="initial-letter-align: hanging">'
        "<p>prosa</p>"
        '<p style="initial-letter-align: hanging">'
        "capitular</p>"
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", xhtml)]))
    assert aligns(book.chapters[0].blocks) == [
        # The page's own frame is the reader's
        # to choose.
        ("prosa", ""),
        ("capitular", "hanging"),
    ]


def test_reader_revalidates_a_forged_block_value():
    assert normalize_initial_letter_align(
        "hanging") == "hanging"
    assert normalize_initial_letter_align(
        " Alphabetic ") == "alphabetic"
    assert normalize_initial_letter_align(
        "ideographic") == "ideographic"
    assert normalize_initial_letter_align("auto") == ""
    assert normalize_initial_letter_align("normal") == ""
    assert normalize_initial_letter_align("none") == ""
    assert normalize_initial_letter_align("initial") == ""
    assert normalize_initial_letter_align("unset") == ""
    assert normalize_initial_letter_align("inherit") == ""
    assert normalize_initial_letter_align(
        "hanging alphabetic") == ""
    assert normalize_initial_letter_align("url(x)") == ""
    assert normalize_initial_letter_align(
        "hanging; background:url(x)") == ""
    assert normalize_initial_letter_align(None) == ""
    assert _initial_letter_align_declarations(
        EpubParagraph(
            "x", initial_letter_align="hanging")) == [
                "initial-letter-align:hanging"]
    assert _initial_letter_align_declarations(
        EpubParagraph("x")) == []
    # A hand-built block carrying hostile text
    # can only ever produce the canonical keyword.
    forged = SimpleNamespace(
        initial_letter_align="hanging; } body { display:none")
    assert _initial_letter_align_declarations(forged) == []
    forged = SimpleNamespace(
        initial_letter_align=" HANGING ")
    assert _initial_letter_align_declarations(
        forged) == ["initial-letter-align:hanging"]
    # The print stylesheet still resets every
    # alignment, so the emitted declaration
    # never reaches paper.
    print_block = _STYLE.split("@media print{", 1)[1]
    assert "initial-letter-align:auto!important" \
        in print_block


def test_plain_text_and_search_are_unchanged():
    found = blocks(
        '<p style="initial-letter-align: hanging">'
        "palavra procurada</p>")
    assert [str(block) for block in found] == [
        "palavra procurada"]
    assert found[0].initial_letter_align == "hanging"


def test_html_fallback_reads_alignment_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        "<style>.cap { initial-letter-align: hanging; }"
        "</style>"
        "</head><body>"
        '<p class="cap">capitular solta'
        '<div style="initial-letter-align:ideographic">'
        "<p>dentro"
        '<p style="initial-letter-align:alphabetic">'
        "próprio</div>"
        '<div style="initial-letter-align:ideographic">'
        '<ul style="initial-letter-align:hanging">'
        "<li>item aninhado</ul></div>"
        '<ul style="initial-letter-align:hanging">'
        "<li>item solto"
        "<li>outro item</ul>"
        "<p>fora</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block),
             block.initial_letter_align)
            for block in book.chapters[0].blocks] == [
        ("p", "capitular solta", "hanging"),
        ("p", "dentro", "ideographic"),
        ("p", "próprio", "alphabetic"),
        # The list inside the container is the
        # nearer stated alignment, so it wins
        # over the div's.
        ("li", "item aninhado", "hanging"),
        ("li", "item solto", "hanging"),
        ("li", "outro item", "hanging"),
        ("p", "fora", ""),
    ]
