"""EPUB CSS hyphenate-limit-lines: the
cap a book sets on how many lines in a
row may end with a hyphen
(``.prose { hyphenate-limit-lines: 2; }``,
so two lines in a row may end
hyphenated and no third, instead of the
hyphens forming a ladder down the
margin of a narrow column) used to
flatten to no cap at all; the
``hyphens`` setting, the
``hyphenate-character`` mark, and the
``hyphenate-limit-chars`` limits rode,
the chosen cap did not. The reader now
reads ``hyphenate-limit-lines`` from
inline styles and the chapter's
stylesheets under the same cascade as
the hyphenate character, reduced to one
integer from 1 to 100, and no CSS text
reaches the page. ``no-limit`` is the
initial value and caps nothing, so it
rides as the reset it is, as ``initial``
and ``unset`` do; ``none``, ``normal``,
``auto``, and ``revert`` are not values
of this property in CSS, so a stated one
is an invalid declaration that takes no
part in the cascade, and a second
integer, a zero, negative, fractional,
or over-100 value, a unit or
percentage, a quoted value, ``url()``,
``var()``, ``calc()``, a backslash
escape, a vendor-prefixed spelling, and
any other value likewise state nothing.
In a browser the property inherits and
applies to text, inline elements
included; this reader carries it at
block level, as it carries the
hyphenate character — a container's cap
is stamped on each text block inside
it, the nearest stated cap winning
whole, a block's own over its
container's, and a cap stated on an
inline element or an image alone is not
read. A stated ``no-limit``,
``initial``, or ``unset`` resets the
block's own cap, winning its cascade;
``inherit`` takes the enclosing
container's cap where that is stamped,
and neither undoes a limited container.
The cap only governs how many lines in
a row may end hyphenated; a cap on the
page frame, an inline element, an
image, a table, or a cell states
nothing, the plain text and search
never see it, and the print
stylesheet's reset still wins over the
emitted declaration.
"""

from types import SimpleNamespace

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import (
    EpubParagraph, normalize_hyphenate_limit_lines)
from cypherlibrary.reader import (
    _STYLE, _block_html,
    _hyphenate_limit_lines_declarations,
    _segments_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def limits(found):
    return [(str(block), block.hyphenate_limit_lines)
            for block in found]


def test_inline_and_stylesheet_limits():
    book = linked(
        '<p class="prose">prosa limitada</p>'
        '<p style="hyphenate-limit-lines: 3">'
        "destaque</p>"
        "<p>prosa comum</p>",
        ".prose { hyphenate-limit-lines: 2; }")
    found = book.chapters[0].blocks
    assert limits(found) == [
        ("prosa limitada", "2"),
        ("destaque", "3"),
        ("prosa comum", ""),
    ]
    html = _block_html(found[1], _segments_html(found[1].segments))
    assert html == (
        '<p style="hyphenate-limit-lines:3">'
        "destaque</p>")


def test_limits_ride_canonically_and_reset_alone():
    found = blocks(
        '<p style="hyphenate-limit-lines: 02">'
        "zero à esquerda</p>"
        '<p style="hyphenate-limit-lines: +4">'
        "sinal</p>"
        '<p style="hyphenate-limit-lines:   5  ">'
        "espaços</p>"
        '<p style="hyphenate-limit-lines: 1">'
        "uma linha</p>"
        '<p style="hyphenate-limit-lines: NO-LIMIT">'
        "sem limite</p>"
        '<p style="hyphenate-limit-lines: initial">'
        "inicial</p>"
        '<p style="hyphenate-limit-lines: unset">'
        "desfeito</p>")
    assert limits(found) == [
        # A leading zero, a leading plus, and
        # extra spacing ride in the one
        # canonical form.
        ("zero à esquerda", "2"),
        ("sinal", "4"),
        ("espaços", "5"),
        ("uma linha", "1"),
        # No-limit is the initial value: it
        # caps nothing and rides as none, as
        # initial and unset do.
        ("sem limite", ""),
        ("inicial", ""),
        ("desfeito", ""),
    ]


def test_cascade_specificity_source_order_and_important():
    book = linked(
        '<p class="x" '
        'style="hyphenate-limit-lines: no-limit">um</p>'
        '<p class="y" '
        'style="hyphenate-limit-lines: no-limit">dois</p>'
        '<p class="y" '
        'style="hyphenate-limit-lines: no-limit '
        '!important">três</p>'
        '<p id="z" class="x">quatro</p>'
        '<p class="late">cinco</p>'
        '<p class="early">seis</p>'
        '<p style="hyphenate-limit-lines: 2; '
        'hyphenate-limit-lines: no-limit">sete</p>'
        '<p style="hyphenate-limit-lines: 2; '
        'hyphenate-limit-lines: bogus">oito</p>'
        '<p style="hyphenate-limit-lines: 2; '
        'hyphenate-limit-lines: none">nove</p>',
        ".x { hyphenate-limit-lines: 2; }"
        ".y { hyphenate-limit-lines: 3 !important; }"
        "#z { hyphenate-limit-lines: no-limit; }"
        ".late { hyphenate-limit-lines: no-limit; }"
        ".late { hyphenate-limit-lines: 4; }"
        ".early { hyphenate-limit-lines: 4; }"
        ".early { hyphenate-limit-lines: no-limit; }")
    assert limits(book.chapters[0].blocks) == [
        # A stated no-limit overrides the
        # stylesheet cap.
        ("um", ""),
        # A stylesheet !important beats a normal
        # inline no-limit; an inline !important
        # beats everything.
        ("dois", "3"),
        ("três", ""),
        # An id rule beats a class rule.
        ("quatro", ""),
        # Equal specificity: the later rule in
        # source order wins, reset included.
        ("cinco", "4"),
        ("seis", ""),
        # Within one block the last valid statement
        # wins; an unread one states nothing and the
        # earlier cap stands. A stated none
        # is not a value of this property, so it
        # states nothing the same way.
        ("sete", ""),
        ("oito", "2"),
        ("nove", "2"),
    ]


def test_resets_and_inherit():
    found = blocks(
        '<div style="hyphenate-limit-lines: 2">'
        '<p style="hyphenate-limit-lines: inherit">'
        "herda</p>"
        '<p style="hyphenate-limit-lines: initial">'
        "reinicia</p>"
        '<p style="hyphenate-limit-lines: unset">'
        "desfaz</p>"
        '<p style="hyphenate-limit-lines: no-limit">'
        "sem limite</p>"
        "</div>"
        '<p style="hyphenate-limit-lines: inherit">'
        "sem pai</p>")
    assert limits(found) == [
        # The cap is carried at block level,
        # as the hyphenate character is:
        # inherit takes the container's
        # stamped cap, and a stated reset
        # removes only the block's own cap,
        # not the container's.
        ("herda", "2"),
        ("reinicia", "2"),
        ("desfaz", "2"),
        ("sem limite", "2"),
        ("sem pai", ""),
    ]


def test_container_limits_stamp_inner_blocks():
    book = linked(
        '<div class="prose"><p>dentro um</p>'
        '<p style="hyphenate-limit-lines: 4">'
        "próprio</p>"
        '<div style="hyphenate-limit-lines: 3">'
        "<p>aninhado</p></div></div>"
        "<p>fora</p>",
        ".prose { hyphenate-limit-lines: 2; }")
    assert limits(book.chapters[0].blocks) == [
        # A container's cap is stamped on
        # each block inside it, the nearest
        # stated cap winning whole where
        # containers nest, as with the
        # hyphenate character.
        ("dentro um", "2"),
        ("próprio", "4"),
        ("aninhado", "3"),
        ("fora", ""),
    ]


def test_list_items_carry_the_list_limits():
    book = linked(
        '<ul class="prose"><li>item um</li>'
        '<li style="hyphenate-limit-lines: 4">'
        "item dois</li>"
        "</ul><p>fora</p>",
        ".prose { hyphenate-limit-lines: 2; }")
    found = book.chapters[0].blocks
    assert [(block.kind, str(block),
             block.hyphenate_limit_lines)
            for block in found] == [
        ("li", "item um", "2"),
        ("li", "item dois", "4"),
        ("p", "fora", ""),
    ]


def test_details_and_figure_inner_blocks():
    found = blocks(
        '<details style="hyphenate-limit-lines: 2">'
        "<summary>rótulo</summary><p>dentro</p>"
        "</details>"
        '<figure style="hyphenate-limit-lines: 3">'
        "<figcaption>legenda</figcaption></figure>")
    inner = []
    for block in found:
        for group in (getattr(block, "summary_blocks", []),
                      getattr(block, "blocks", []),
                      getattr(block, "ordered_blocks", [])):
            inner.extend(
                (str(part), part.hyphenate_limit_lines)
                for part in group
                if isinstance(part, EpubParagraph))
    assert inner == [
        ("rótulo", "2"),
        ("dentro", "2"),
        ("legenda", "3"),
    ]


def test_limits_ride_beside_the_hyphenate_character():
    found = blocks(
        '<p style="hyphenate-character: \'—\'; '
        'hyphenate-limit-chars: 6 3 2; '
        'hyphenate-limit-lines: 2">'
        "marca e limites</p>")
    assert limits(found) == [("marca e limites", "2")]
    assert found[0].hyphenate_character == '"—"'
    assert found[0].hyphenate_limit_chars == "6 3 2"


def test_hostile_and_unread_values_state_nothing():
    found = blocks(
        '<p style="hyphenate-limit-lines: none">'
        "nenhum</p>"
        '<p style="hyphenate-limit-lines: normal">'
        "normal</p>"
        '<p style="hyphenate-limit-lines: auto">'
        "automático</p>"
        '<p style="hyphenate-limit-lines: revert">'
        "revertido</p>"
        '<p style="hyphenate-limit-lines: 2 3">'
        "dois valores</p>"
        '<p style="hyphenate-limit-lines: 0">'
        "zero</p>"
        '<p style="hyphenate-limit-lines: -2">'
        "negativo</p>"
        '<p style="hyphenate-limit-lines: 2.5">'
        "fracionário</p>"
        '<p style="hyphenate-limit-lines: 2px">'
        "unidade</p>"
        '<p style="hyphenate-limit-lines: 2%">'
        "porcentagem</p>"
        '<p style="hyphenate-limit-lines: 101">'
        "acima do limite</p>"
        '<p style="hyphenate-limit-lines: \'2\'">'
        "citado</p>"
        '<p style="hyphenate-limit-lines: no-limit 2">'
        "sem limite acompanhado</p>"
        '<p style="hyphenate-limit-lines: 2 no-limit">'
        "número acompanhado</p>"
        '<p style="hyphenate-limit-lines: url(#b)">'
        "referência</p>"
        '<p style="hyphenate-limit-lines: var(--a)">'
        "variável</p>"
        '<p style="hyphenate-limit-lines: calc(2)">'
        "calculado</p>"
        '<p style="hyphenate-limit-lines: \\32 ">'
        "escape</p>"
        '<p style="-webkit-hyphenate-limit-lines: '
        '2">prefixo</p>'
        '<p style="hyphenate-limit-lines: ">vazio</p>'
        '<p style="hyphenate-limit-lines: bogus">'
        "desconhecido</p>"
        '<p>antes <span '
        'style="hyphenate-limit-lines: 2">'
        "meio</span> depois</p>"
        '<p>antes <img src="x.png" alt="figura" '
        'style="hyphenate-limit-lines: 2"/> '
        "depois</p>"
        '<table style="hyphenate-limit-lines: 2">'
        "<tr>"
        '<td style="hyphenate-limit-lines: 2">'
        "célula</td>"
        "</tr></table>")
    assert limits(found) == [
        ("nenhum", ""),
        ("normal", ""),
        ("automático", ""),
        ("revertido", ""),
        # The cap is one plain integer from 1
        # to 100: a second value, a zero, a
        # negative, a fraction, a unit, a
        # percentage, an over-bound value, a
        # quoted spelling, and a keyword
        # beside a number state nothing this
        # reader honours.
        ("dois valores", ""),
        ("zero", ""),
        ("negativo", ""),
        ("fracionário", ""),
        ("unidade", ""),
        ("porcentagem", ""),
        ("acima do limite", ""),
        ("citado", ""),
        ("sem limite acompanhado", ""),
        ("número acompanhado", ""),
        ("referência", ""),
        ("variável", ""),
        ("calculado", ""),
        ("escape", ""),
        ("prefixo", ""),
        ("vazio", ""),
        ("desconhecido", ""),
        # A cap on an inline element alone, an
        # image, a table, or a cell is not
        # read: it rides at block level, as
        # the hyphenate character does.
        ("antes meio depois", ""),
        ("antes", ""),
        ("depois", ""),
        ("célula", ""),
    ]


def test_page_frame_is_not_read():
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'style="hyphenate-limit-lines: 2"><head>'
        "<title>Capítulo</title></head>"
        '<body style="hyphenate-limit-lines: 2">'
        "<p>prosa</p>"
        '<p style="hyphenate-limit-lines: 2">'
        "quadro</p>"
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", xhtml)]))
    assert limits(book.chapters[0].blocks) == [
        # The page's own frame is the reader's to
        # choose.
        ("prosa", ""),
        ("quadro", "2"),
    ]


def test_reader_revalidates_a_forged_block_value():
    assert normalize_hyphenate_limit_lines("2") == "2"
    assert normalize_hyphenate_limit_lines(" 02 ") == "2"
    assert normalize_hyphenate_limit_lines("+3") == "3"
    assert normalize_hyphenate_limit_lines("100") == "100"
    assert normalize_hyphenate_limit_lines(
        "no-limit") == ""
    assert normalize_hyphenate_limit_lines("none") == ""
    assert normalize_hyphenate_limit_lines(
        "normal") == ""
    assert normalize_hyphenate_limit_lines("auto") == ""
    assert normalize_hyphenate_limit_lines(
        "revert") == ""
    assert normalize_hyphenate_limit_lines(
        "initial") == ""
    assert normalize_hyphenate_limit_lines("unset") == ""
    assert normalize_hyphenate_limit_lines(
        "inherit") == ""
    assert normalize_hyphenate_limit_lines("0") == ""
    assert normalize_hyphenate_limit_lines("-2") == ""
    assert normalize_hyphenate_limit_lines("101") == ""
    assert normalize_hyphenate_limit_lines("2 3") == ""
    assert normalize_hyphenate_limit_lines("url(x)") == ""
    assert normalize_hyphenate_limit_lines(
        "2; background:url(x)") == ""
    assert normalize_hyphenate_limit_lines(None) == ""
    assert _hyphenate_limit_lines_declarations(
        EpubParagraph(
            "x", hyphenate_limit_lines="02")) == [
                "hyphenate-limit-lines:2"]
    assert _hyphenate_limit_lines_declarations(
        EpubParagraph("x")) == []
    # A hand-built block carrying hostile text can
    # only ever produce the canonical integer.
    forged = SimpleNamespace(
        hyphenate_limit_lines="2; } body { "
        "display:none")
    assert _hyphenate_limit_lines_declarations(
        forged) == []
    forged = SimpleNamespace(
        hyphenate_limit_lines="3")
    assert _hyphenate_limit_lines_declarations(
        forged) == ["hyphenate-limit-lines:3"]
    # The print stylesheet still resets every
    # cap, so the emitted declaration never
    # reaches paper.
    print_block = _STYLE.split("@media print{", 1)[1]
    assert "hyphenate-limit-lines:no-limit!important" \
        in print_block


def test_plain_text_and_search_are_unchanged():
    found = blocks(
        '<p style="hyphenate-limit-lines: 2">'
        "palavra procurada</p>")
    assert [str(block) for block in found] == [
        "palavra procurada"]
    assert found[0].hyphenate_limit_lines == "2"


def test_html_fallback_reads_limits_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        "<style>.prose { hyphenate-limit-lines: 2; }"
        "</style>"
        "</head><body>"
        '<p class="prose">quadro solto'
        '<div style="hyphenate-limit-lines:3">'
        "<p>dentro"
        '<p style="hyphenate-limit-lines:4">'
        "próprio</div>"
        '<div style="hyphenate-limit-lines:2">'
        '<ul style="hyphenate-limit-lines:3">'
        "<li>item aninhado</ul></div>"
        '<ul style="hyphenate-limit-lines:2">'
        "<li>item solto"
        "<li>outro item</ul>"
        "<p>fora</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block),
             block.hyphenate_limit_lines)
            for block in book.chapters[0].blocks] == [
        ("p", "quadro solto", "2"),
        ("p", "dentro", "3"),
        ("p", "próprio", "4"),
        # The list inside the container is the
        # nearer stated cap, so it wins over
        # the div's.
        ("li", "item aninhado", "3"),
        ("li", "item solto", "2"),
        ("li", "outro item", "2"),
        ("p", "fora", ""),
    ]
