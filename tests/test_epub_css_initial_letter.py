"""EPUB CSS initial-letter: the drop cap a
chapter opening sets (``.cap { initial-letter:
3 2; }``, the first letter sized to span three
lines and sunk two) used to flatten to the
reader's plain first letter; the words rode,
the size did not. The reader now reads
``initial-letter`` from inline styles and the
chapter's stylesheets under the same cascade
as the box decoration break, reduced to its
canonical form — a plain decimal size above
zero and at most ten, optionally followed by
an integer sink of one to ten — and no CSS
text reaches the page. ``normal`` is the
initial value and sizes nothing, so it rides
as the reset it is, as ``initial`` and
``unset`` do (the property does not inherit,
so ``unset`` is the initial value); ``none``
and ``auto`` are not values of this property
in CSS, so a stated one is an invalid
declaration that takes no part in the
cascade, and a zero, negative, or over-ten
size, a non-integer or out-of-range sink, a
third value, a signed, exponent, or
leading-dot spelling, a quoted value,
``url()``, ``var()``, ``calc()``, a
vendor-prefixed spelling, and any other value
likewise state nothing. In a browser the
property does not inherit and applies to a
block container (or its ``::first-letter``);
this reader carries it at block level, as it
carries the box decoration break — a
container's size is stamped on each text
block inside it, the nearest stated size
winning whole, a block's own over its
container's, and a size stated on an inline
element, an image, or a ``::first-letter``
rule alone is not read. A stated ``normal``,
``initial``, or ``unset`` resets the size
away, winning its cascade; ``inherit`` takes
the enclosing container's size where that is
stamped, and neither undoes a sized
container. The size only ever sizes a first
letter the book itself marks — no letter is
invented, moved, or taken from the text, and
where the browser does not support the
property the block reads plain; a size on the
page frame, an inline element, an image, a
table, or a cell states nothing, the plain
text and search never see it, and the print
stylesheet's reset still wins over the
emitted declaration.
"""

from types import SimpleNamespace

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import (
    EpubParagraph, normalize_initial_letter)
from cypherlibrary.reader import (
    _STYLE, _block_html,
    _initial_letter_declarations,
    _segments_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def sizes(found):
    return [(str(block), block.initial_letter)
            for block in found]


def test_inline_and_stylesheet_drop_cap():
    book = linked(
        '<p class="cap">Era uma vez</p>'
        '<p style="initial-letter: 2">abertura</p>'
        "<p>prosa comum</p>",
        ".cap { initial-letter: 3 2; }")
    found = book.chapters[0].blocks
    assert sizes(found) == [
        ("Era uma vez", "3 2"),
        ("abertura", "2"),
        ("prosa comum", ""),
    ]
    html = _block_html(found[0], _segments_html(found[0].segments))
    assert html == (
        '<p style="initial-letter:3 2">'
        "Era uma vez</p>")


def test_size_rides_canonically_and_resets_alone():
    found = blocks(
        '<p style="initial-letter: 2.5">fracionado</p>'
        '<p style="initial-letter:  03.50   02  ">'
        "espaços</p>"
        '<p style="initial-letter: 0.5">menor</p>'
        '<p style="initial-letter: 10 10">máximo</p>'
        '<p style="initial-letter: NORMAL">normal</p>'
        '<p style="initial-letter: initial">inicial</p>'
        '<p style="initial-letter: unset">desfeito</p>')
    assert sizes(found) == [
        # A fractional size rides as stated;
        # leading zeros, trailing fraction
        # zeros, and extra spaces canonicalize.
        ("fracionado", "2.5"),
        ("espaços", "3.5 2"),
        ("menor", "0.5"),
        ("máximo", "10 10"),
        # Normal is the initial value: it sizes
        # nothing and rides as none, as initial
        # and unset do.
        ("normal", ""),
        ("inicial", ""),
        ("desfeito", ""),
    ]


def test_cascade_specificity_source_order_and_important():
    book = linked(
        '<p class="x" '
        'style="initial-letter: normal">um</p>'
        '<p class="y" '
        'style="initial-letter: normal">dois</p>'
        '<p class="y" '
        'style="initial-letter: normal '
        '!important">três</p>'
        '<p id="z" class="x">quatro</p>'
        '<p class="late">cinco</p>'
        '<p class="early">seis</p>'
        '<p style="initial-letter: 3; '
        'initial-letter: normal">sete</p>'
        '<p style="initial-letter: 3; '
        'initial-letter: bogus">oito</p>'
        '<p style="initial-letter: 3; '
        'initial-letter: none">nove</p>',
        ".x { initial-letter: 3; }"
        ".y { initial-letter: 3 !important; }"
        "#z { initial-letter: normal; }"
        ".late { initial-letter: normal; }"
        ".late { initial-letter: 4; }"
        ".early { initial-letter: 4; }"
        ".early { initial-letter: normal; }")
    assert sizes(book.chapters[0].blocks) == [
        # A stated normal overrides the
        # stylesheet size.
        ("um", ""),
        # A stylesheet !important beats a normal
        # inline reset; an inline !important
        # beats everything.
        ("dois", "3"),
        ("três", ""),
        # An id rule beats a class rule.
        ("quatro", ""),
        # Equal specificity: the later rule in
        # source order wins, reset included.
        ("cinco", "4"),
        ("seis", ""),
        # Within one block the last valid
        # statement wins; an unread one states
        # nothing and the earlier size stands.
        # A stated none is not a value of this
        # property, so it states nothing the
        # same way.
        ("sete", ""),
        ("oito", "3"),
        ("nove", "3"),
    ]


def test_resets_and_inherit():
    found = blocks(
        '<div style="initial-letter: 3">'
        '<p style="initial-letter: inherit">'
        "herda</p>"
        '<p style="initial-letter: initial">'
        "reinicia</p>"
        '<p style="initial-letter: unset">'
        "desfaz</p>"
        '<p style="initial-letter: normal">'
        "normaliza</p>"
        "</div>"
        '<p style="initial-letter: inherit">'
        "sem pai</p>")
    assert sizes(found) == [
        # The size is carried at block level,
        # as the box decoration break is:
        # inherit takes the container's stamped
        # size, and a stated reset removes only
        # the block's own size, not the
        # container's.
        ("herda", "3"),
        ("reinicia", "3"),
        ("desfaz", "3"),
        ("normaliza", "3"),
        ("sem pai", ""),
    ]


def test_container_size_stamps_inner_blocks():
    book = linked(
        '<div class="cap"><p>dentro um</p>'
        '<p style="initial-letter: 5">'
        "próprio</p>"
        '<div style="initial-letter: 2">'
        "<p>aninhado</p></div></div>"
        "<p>fora</p>",
        ".cap { initial-letter: 3 2; }")
    assert sizes(book.chapters[0].blocks) == [
        # A container's size is stamped on each
        # block inside it, the nearest stated
        # size winning whole where containers
        # nest, a block's own over its
        # container's, as with the box
        # decoration break.
        ("dentro um", "3 2"),
        ("próprio", "5"),
        ("aninhado", "2"),
        ("fora", ""),
    ]


def test_list_items_carry_the_list_size():
    book = linked(
        '<ul class="cap"><li>item um</li>'
        '<li style="initial-letter: 2">'
        "item dois</li>"
        "</ul><p>fora</p>",
        ".cap { initial-letter: 3; }")
    found = book.chapters[0].blocks
    assert [(block.kind, str(block),
             block.initial_letter)
            for block in found] == [
        ("li", "item um", "3"),
        ("li", "item dois", "2"),
        ("p", "fora", ""),
    ]


def test_details_and_figure_inner_blocks():
    found = blocks(
        '<details style="initial-letter: 3">'
        "<summary>rótulo</summary><p>dentro</p>"
        "</details>"
        '<figure style="initial-letter: 2">'
        "<figcaption>legenda</figcaption></figure>")
    inner = []
    for block in found:
        for group in (getattr(block, "summary_blocks", []),
                      getattr(block, "blocks", []),
                      getattr(block, "ordered_blocks", [])):
            inner.extend(
                (str(part), part.initial_letter)
                for part in group
                if isinstance(part, EpubParagraph))
    assert inner == [
        ("rótulo", "3"),
        ("dentro", "3"),
        ("legenda", "2"),
    ]


def test_hostile_and_unread_values_state_nothing():
    found = blocks(
        '<p style="initial-letter: none">'
        "nenhum</p>"
        '<p style="initial-letter: auto">'
        "automático</p>"
        '<p style="initial-letter: 0">zero</p>'
        '<p style="initial-letter: -3">negativo</p>'
        '<p style="initial-letter: +3">sinal</p>'
        '<p style="initial-letter: 11">grande</p>'
        '<p style="initial-letter: 10.5">'
        "grande fracionado</p>"
        '<p style="initial-letter: 3 0">'
        "afundamento zero</p>"
        '<p style="initial-letter: 3 11">'
        "afundamento grande</p>"
        '<p style="initial-letter: 3 2.5">'
        "afundamento fracionado</p>"
        '<p style="initial-letter: 3 2 1">'
        "três valores</p>"
        '<p style="initial-letter: .5">'
        "ponto inicial</p>"
        '<p style="initial-letter: 3.">'
        "ponto final</p>"
        '<p style="initial-letter: 1e2">'
        "expoente</p>"
        '<p style="initial-letter: \'3\'">'
        "citado</p>"
        '<p style="initial-letter: url(#b)">'
        "referência</p>"
        '<p style="initial-letter: var(--a)">'
        "variável</p>"
        '<p style="initial-letter: calc(3)">'
        "calculado</p>"
        '<p style="initial-letter: \\33 ">'
        "escape</p>"
        '<p style="-webkit-initial-letter: 3">'
        "prefixo</p>"
        '<p style="initial-letter: revert">'
        "revertido</p>"
        '<p style="initial-letter: ">vazio</p>'
        '<p style="initial-letter: bogus">'
        "desconhecido</p>"
        '<p>antes <span '
        'style="initial-letter: 3">'
        "meio</span> depois</p>"
        '<p>antes <img src="x.png" alt="figura" '
        'style="initial-letter: 3"/> '
        "depois</p>"
        '<table style="initial-letter: 3">'
        "<tr>"
        '<td style="initial-letter: 3">'
        "célula</td>"
        "</tr></table>")
    assert sizes(found) == [
        ("nenhum", ""),
        ("automático", ""),
        ("zero", ""),
        ("negativo", ""),
        ("sinal", ""),
        ("grande", ""),
        ("grande fracionado", ""),
        ("afundamento zero", ""),
        ("afundamento grande", ""),
        ("afundamento fracionado", ""),
        # One invalid component invalidates
        # the whole declaration, as in CSS.
        ("três valores", ""),
        ("ponto inicial", ""),
        ("ponto final", ""),
        ("expoente", ""),
        ("citado", ""),
        ("referência", ""),
        ("variável", ""),
        ("calculado", ""),
        ("escape", ""),
        ("prefixo", ""),
        ("revertido", ""),
        ("vazio", ""),
        ("desconhecido", ""),
        # A size on an inline element alone,
        # an image, a table, or a cell is not
        # read: it rides at block level, as
        # the box decoration break does.
        ("antes meio depois", ""),
        ("antes", ""),
        ("depois", ""),
        ("célula", ""),
    ]


def test_first_letter_rule_is_not_read():
    book = linked(
        '<p class="cap">Era uma vez</p>',
        ".cap::first-letter { initial-letter: 3; }")
    assert sizes(book.chapters[0].blocks) == [
        # The size rides on the block the book
        # states it on; a ::first-letter rule
        # alone states nothing here, and no
        # letter is invented for it.
        ("Era uma vez", ""),
    ]


def test_page_frame_is_not_read():
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'style="initial-letter: 3"><head>'
        "<title>Capítulo</title></head>"
        '<body style="initial-letter: 3">'
        "<p>prosa</p>"
        '<p style="initial-letter: 3">'
        "capitular</p>"
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", xhtml)]))
    assert sizes(book.chapters[0].blocks) == [
        # The page's own frame is the reader's
        # to choose.
        ("prosa", ""),
        ("capitular", "3"),
    ]


def test_reader_revalidates_a_forged_block_value():
    assert normalize_initial_letter("3") == "3"
    assert normalize_initial_letter(" 3 2 ") == "3 2"
    assert normalize_initial_letter("2.50") == "2.5"
    assert normalize_initial_letter("normal") == ""
    assert normalize_initial_letter("none") == ""
    assert normalize_initial_letter("auto") == ""
    assert normalize_initial_letter("initial") == ""
    assert normalize_initial_letter("unset") == ""
    assert normalize_initial_letter("inherit") == ""
    assert normalize_initial_letter("0") == ""
    assert normalize_initial_letter("-3") == ""
    assert normalize_initial_letter("11") == ""
    assert normalize_initial_letter("3 2.5") == ""
    assert normalize_initial_letter("url(x)") == ""
    assert normalize_initial_letter(
        "3; background:url(x)") == ""
    assert normalize_initial_letter(None) == ""
    assert _initial_letter_declarations(
        EpubParagraph(
            "x", initial_letter="3 2")) == [
                "initial-letter:3 2"]
    assert _initial_letter_declarations(
        EpubParagraph("x")) == []
    # A hand-built block carrying hostile text
    # can only ever produce the canonical size.
    forged = SimpleNamespace(
        initial_letter="3; } body { display:none")
    assert _initial_letter_declarations(forged) == []
    forged = SimpleNamespace(initial_letter="03.50 02")
    assert _initial_letter_declarations(
        forged) == ["initial-letter:3.5 2"]
    # The print stylesheet still resets every
    # size, so the emitted declaration never
    # reaches paper.
    print_block = _STYLE.split("@media print{", 1)[1]
    assert "initial-letter:normal!important" \
        in print_block


def test_plain_text_and_search_are_unchanged():
    found = blocks(
        '<p style="initial-letter: 3 2">'
        "palavra procurada</p>")
    assert [str(block) for block in found] == [
        "palavra procurada"]
    assert found[0].initial_letter == "3 2"


def test_html_fallback_reads_size_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        "<style>.cap { initial-letter: 3; }"
        "</style>"
        "</head><body>"
        '<p class="cap">capitular solta'
        '<div style="initial-letter:2">'
        "<p>dentro"
        '<p style="initial-letter:5">'
        "próprio</div>"
        '<div style="initial-letter:2">'
        '<ul style="initial-letter:4">'
        "<li>item aninhado</ul></div>"
        '<ul style="initial-letter:4">'
        "<li>item solto"
        "<li>outro item</ul>"
        "<p>fora</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block),
             block.initial_letter)
            for block in book.chapters[0].blocks] == [
        ("p", "capitular solta", "3"),
        ("p", "dentro", "2"),
        ("p", "próprio", "5"),
        # The list inside the container is the
        # nearer stated size, so it wins over
        # the div's.
        ("li", "item aninhado", "4"),
        ("li", "item solto", "4"),
        ("li", "outro item", "4"),
        ("p", "fora", ""),
    ]
