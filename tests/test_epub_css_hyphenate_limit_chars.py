"""EPUB CSS hyphenate-limit-chars: the
limits a book sets on where a word may
break across lines
(``.prose { hyphenate-limit-chars: 6 3 2; }``,
so no word under six characters breaks
and at least three characters stay before
the hyphen and two after it, instead of a
break stranding a syllable in a narrow
column) used to flatten to the reader's
own limits; the ``hyphens`` setting and
the ``hyphenate-character`` mark rode, the
chosen limits did not. The reader now
reads ``hyphenate-limit-chars`` from
inline styles and the chapter's
stylesheets under the same cascade as the
hyphenate character, reduced to one to
three space-separated integers, each from
1 to 100, and no CSS text reaches the
page. ``auto`` is the initial value and
leaves the limits to the reader and
language, so it rides as the reset it is,
as ``initial`` and ``unset`` do; ``none``,
``normal``, and ``revert`` are not values
of this property in CSS, so a stated one
is an invalid declaration that takes no
part in the cascade, and a fourth
integer, a zero, negative, fractional, or
over-100 value, a unit or percentage, a
quoted value, ``url()``, ``var()``,
``calc()``, a backslash escape, a
vendor-prefixed spelling, and any other
value likewise state nothing. In a
browser the property inherits and applies
to text, inline elements included; this
reader carries it at block level, as it
carries the hyphenate character — a
container's limits are stamped on each
text block inside it, the nearest stated
limits winning whole, a block's own over
its container's, and limits stated on an
inline element or an image alone are not
read. A stated ``auto``, ``initial``, or
``unset`` resets the block's own limits,
winning its cascade; ``inherit`` takes
the enclosing container's limits where
those are stamped, and neither undoes a
limited container. The limits only govern
where a word may break; limits on the
page frame, an inline element, an image,
a table, or a cell state nothing, the
plain text and search never see them, and
the print stylesheet's reset still wins
over the emitted declaration.
"""

from types import SimpleNamespace

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import (
    EpubParagraph, normalize_hyphenate_limit_chars)
from cypherlibrary.reader import (
    _STYLE, _block_html,
    _hyphenate_limit_chars_declarations,
    _segments_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def limits(found):
    return [(str(block), block.hyphenate_limit_chars)
            for block in found]


def test_inline_and_stylesheet_limits():
    book = linked(
        '<p class="prose">prosa limitada</p>'
        '<p style="hyphenate-limit-chars: 8 2 2">'
        "destaque</p>"
        "<p>prosa comum</p>",
        ".prose { hyphenate-limit-chars: 6 3 2; }")
    found = book.chapters[0].blocks
    assert limits(found) == [
        ("prosa limitada", "6 3 2"),
        ("destaque", "8 2 2"),
        ("prosa comum", ""),
    ]
    html = _block_html(found[1], _segments_html(found[1].segments))
    assert html == (
        '<p style="hyphenate-limit-chars:8 2 2">'
        "destaque</p>")


def test_limits_ride_canonically_and_reset_alone():
    found = blocks(
        '<p style="hyphenate-limit-chars: 06 03 02">'
        "zeros</p>"
        '<p style="hyphenate-limit-chars: +7">'
        "sinal</p>"
        '<p style="hyphenate-limit-chars: 5 2">'
        "dois valores</p>"
        '<p style="hyphenate-limit-chars:   9    4   4  ">'
        "espaços</p>"
        '<p style="hyphenate-limit-chars: AUTO">'
        "automático</p>"
        '<p style="hyphenate-limit-chars: initial">'
        "inicial</p>"
        '<p style="hyphenate-limit-chars: unset">'
        "desfeito</p>")
    assert limits(found) == [
        # Leading zeros, a leading plus, and
        # extra spacing ride in the one
        # canonical form, and the count of
        # values rides as stated: one value
        # names the shortest word that may
        # break, two add the characters kept
        # before the hyphen.
        ("zeros", "6 3 2"),
        ("sinal", "7"),
        ("dois valores", "5 2"),
        ("espaços", "9 4 4"),
        # Auto is the initial value: it leaves
        # the limits to the reader and rides as
        # none, as initial and unset do.
        ("automático", ""),
        ("inicial", ""),
        ("desfeito", ""),
    ]


def test_cascade_specificity_source_order_and_important():
    book = linked(
        '<p class="x" '
        'style="hyphenate-limit-chars: auto">um</p>'
        '<p class="y" '
        'style="hyphenate-limit-chars: auto">dois</p>'
        '<p class="y" '
        'style="hyphenate-limit-chars: auto '
        '!important">três</p>'
        '<p id="z" class="x">quatro</p>'
        '<p class="late">cinco</p>'
        '<p class="early">seis</p>'
        '<p style="hyphenate-limit-chars: 6 3 2; '
        'hyphenate-limit-chars: auto">sete</p>'
        '<p style="hyphenate-limit-chars: 6 3 2; '
        'hyphenate-limit-chars: bogus">oito</p>'
        '<p style="hyphenate-limit-chars: 6 3 2; '
        'hyphenate-limit-chars: none">nove</p>',
        ".x { hyphenate-limit-chars: 6 3 2; }"
        ".y { hyphenate-limit-chars: 8 2 2 !important; }"
        "#z { hyphenate-limit-chars: auto; }"
        ".late { hyphenate-limit-chars: auto; }"
        ".late { hyphenate-limit-chars: 5 2; }"
        ".early { hyphenate-limit-chars: 5 2; }"
        ".early { hyphenate-limit-chars: auto; }")
    assert limits(book.chapters[0].blocks) == [
        # A stated auto overrides the stylesheet
        # limits.
        ("um", ""),
        # A stylesheet !important beats a normal
        # inline auto; an inline !important beats
        # everything.
        ("dois", "8 2 2"),
        ("três", ""),
        # An id rule beats a class rule.
        ("quatro", ""),
        # Equal specificity: the later rule in
        # source order wins, reset included.
        ("cinco", "5 2"),
        ("seis", ""),
        # Within one block the last valid statement
        # wins; an unread one states nothing and the
        # earlier limits stand. A stated none
        # is not a value of this property, so it
        # states nothing the same way.
        ("sete", ""),
        ("oito", "6 3 2"),
        ("nove", "6 3 2"),
    ]


def test_resets_and_inherit():
    found = blocks(
        '<div style="hyphenate-limit-chars: 6 3 2">'
        '<p style="hyphenate-limit-chars: inherit">'
        "herda</p>"
        '<p style="hyphenate-limit-chars: initial">'
        "reinicia</p>"
        '<p style="hyphenate-limit-chars: unset">'
        "desfaz</p>"
        '<p style="hyphenate-limit-chars: auto">'
        "automático</p>"
        "</div>"
        '<p style="hyphenate-limit-chars: inherit">'
        "sem pai</p>")
    assert limits(found) == [
        # The limits are carried at block level,
        # as the hyphenate character is: inherit
        # takes the container's stamped limits,
        # and a stated reset removes only the
        # block's own limits, not the
        # container's.
        ("herda", "6 3 2"),
        ("reinicia", "6 3 2"),
        ("desfaz", "6 3 2"),
        ("automático", "6 3 2"),
        ("sem pai", ""),
    ]


def test_container_limits_stamp_inner_blocks():
    book = linked(
        '<div class="prose"><p>dentro um</p>'
        '<p style="hyphenate-limit-chars: 5 2">'
        "próprio</p>"
        '<div style="hyphenate-limit-chars: 8 2 2">'
        "<p>aninhado</p></div></div>"
        "<p>fora</p>",
        ".prose { hyphenate-limit-chars: 6 3 2; }")
    assert limits(book.chapters[0].blocks) == [
        # A container's limits are stamped on
        # each block inside it, the nearest
        # stated limits winning whole where
        # containers nest, as with the
        # hyphenate character.
        ("dentro um", "6 3 2"),
        ("próprio", "5 2"),
        ("aninhado", "8 2 2"),
        ("fora", ""),
    ]


def test_list_items_carry_the_list_limits():
    book = linked(
        '<ul class="prose"><li>item um</li>'
        '<li style="hyphenate-limit-chars: 5 2">'
        "item dois</li>"
        "</ul><p>fora</p>",
        ".prose { hyphenate-limit-chars: 6 3 2; }")
    found = book.chapters[0].blocks
    assert [(block.kind, str(block),
             block.hyphenate_limit_chars)
            for block in found] == [
        ("li", "item um", "6 3 2"),
        ("li", "item dois", "5 2"),
        ("p", "fora", ""),
    ]


def test_details_and_figure_inner_blocks():
    found = blocks(
        '<details style="hyphenate-limit-chars: 6 3 2">'
        "<summary>rótulo</summary><p>dentro</p>"
        "</details>"
        '<figure style="hyphenate-limit-chars: 8 2 2">'
        "<figcaption>legenda</figcaption></figure>")
    inner = []
    for block in found:
        for group in (getattr(block, "summary_blocks", []),
                      getattr(block, "blocks", []),
                      getattr(block, "ordered_blocks", [])):
            inner.extend(
                (str(part), part.hyphenate_limit_chars)
                for part in group
                if isinstance(part, EpubParagraph))
    assert inner == [
        ("rótulo", "6 3 2"),
        ("dentro", "6 3 2"),
        ("legenda", "8 2 2"),
    ]


def test_limits_ride_beside_the_hyphenate_character():
    found = blocks(
        '<p style="hyphenate-character: \'—\'; '
        'hyphenate-limit-chars: 6 3 2">'
        "marca e limites</p>")
    assert limits(found) == [("marca e limites", "6 3 2")]
    assert found[0].hyphenate_character == '"—"'


def test_hostile_and_unread_values_state_nothing():
    found = blocks(
        '<p style="hyphenate-limit-chars: none">'
        "nenhum</p>"
        '<p style="hyphenate-limit-chars: normal">'
        "normal</p>"
        '<p style="hyphenate-limit-chars: revert">'
        "revertido</p>"
        '<p style="hyphenate-limit-chars: 6 3 2 1">'
        "quatro valores</p>"
        '<p style="hyphenate-limit-chars: 0">'
        "zero</p>"
        '<p style="hyphenate-limit-chars: -6 3 2">'
        "negativo</p>"
        '<p style="hyphenate-limit-chars: 6.5">'
        "fracionário</p>"
        '<p style="hyphenate-limit-chars: 6px">'
        "unidade</p>"
        '<p style="hyphenate-limit-chars: 6%">'
        "porcentagem</p>"
        '<p style="hyphenate-limit-chars: 101">'
        "acima do limite</p>"
        '<p style="hyphenate-limit-chars: \'6 3 2\'">'
        "citado</p>"
        '<p style="hyphenate-limit-chars: auto 6">'
        "auto acompanhado</p>"
        '<p style="hyphenate-limit-chars: 6 auto">'
        "número acompanhado</p>"
        '<p style="hyphenate-limit-chars: url(#b)">'
        "referência</p>"
        '<p style="hyphenate-limit-chars: var(--a)">'
        "variável</p>"
        '<p style="hyphenate-limit-chars: calc(6)">'
        "calculado</p>"
        '<p style="hyphenate-limit-chars: \\36 ">'
        "escape</p>"
        '<p style="-webkit-hyphenate-limit-chars: '
        '6 3 2">prefixo</p>'
        '<p style="hyphenate-limit-chars: ">vazio</p>'
        '<p style="hyphenate-limit-chars: bogus">'
        "desconhecido</p>"
        '<p>antes <span '
        'style="hyphenate-limit-chars: 6 3 2">'
        "meio</span> depois</p>"
        '<p>antes <img src="x.png" alt="figura" '
        'style="hyphenate-limit-chars: 6 3 2"/> '
        "depois</p>"
        '<table style="hyphenate-limit-chars: 6 3 2">'
        "<tr>"
        '<td style="hyphenate-limit-chars: 6 3 2">'
        "célula</td>"
        "</tr></table>")
    assert limits(found) == [
        ("nenhum", ""),
        ("normal", ""),
        ("revertido", ""),
        # The limits are one to three plain
        # integers from 1 to 100: a fourth
        # value, a zero, a negative, a
        # fraction, a unit, a percentage, an
        # over-bound value, a quoted spelling,
        # and a keyword beside a number state
        # nothing this reader honours.
        ("quatro valores", ""),
        ("zero", ""),
        ("negativo", ""),
        ("fracionário", ""),
        ("unidade", ""),
        ("porcentagem", ""),
        ("acima do limite", ""),
        ("citado", ""),
        ("auto acompanhado", ""),
        ("número acompanhado", ""),
        ("referência", ""),
        ("variável", ""),
        ("calculado", ""),
        ("escape", ""),
        ("prefixo", ""),
        ("vazio", ""),
        ("desconhecido", ""),
        # Limits on an inline element alone, an
        # image, a table, or a cell are not
        # read: they ride at block level, as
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
        'style="hyphenate-limit-chars: 6 3 2"><head>'
        "<title>Capítulo</title></head>"
        '<body style="hyphenate-limit-chars: 6 3 2">'
        "<p>prosa</p>"
        '<p style="hyphenate-limit-chars: 6 3 2">'
        "quadro</p>"
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", xhtml)]))
    assert limits(book.chapters[0].blocks) == [
        # The page's own frame is the reader's to
        # choose.
        ("prosa", ""),
        ("quadro", "6 3 2"),
    ]


def test_reader_revalidates_a_forged_block_value():
    assert normalize_hyphenate_limit_chars(
        "6 3 2") == "6 3 2"
    assert normalize_hyphenate_limit_chars(
        " 06 03 ") == "6 3"
    assert normalize_hyphenate_limit_chars("7") == "7"
    assert normalize_hyphenate_limit_chars(
        "100 100 100") == "100 100 100"
    assert normalize_hyphenate_limit_chars("auto") == ""
    assert normalize_hyphenate_limit_chars("none") == ""
    assert normalize_hyphenate_limit_chars(
        "normal") == ""
    assert normalize_hyphenate_limit_chars(
        "revert") == ""
    assert normalize_hyphenate_limit_chars(
        "initial") == ""
    assert normalize_hyphenate_limit_chars("unset") == ""
    assert normalize_hyphenate_limit_chars(
        "inherit") == ""
    assert normalize_hyphenate_limit_chars("0") == ""
    assert normalize_hyphenate_limit_chars("-6") == ""
    assert normalize_hyphenate_limit_chars("101") == ""
    assert normalize_hyphenate_limit_chars(
        "6 3 2 1") == ""
    assert normalize_hyphenate_limit_chars("url(x)") == ""
    assert normalize_hyphenate_limit_chars(
        "6; background:url(x)") == ""
    assert normalize_hyphenate_limit_chars(None) == ""
    assert _hyphenate_limit_chars_declarations(
        EpubParagraph(
            "x", hyphenate_limit_chars="06 03 02")) == [
                "hyphenate-limit-chars:6 3 2"]
    assert _hyphenate_limit_chars_declarations(
        EpubParagraph("x")) == []
    # A hand-built block carrying hostile text can
    # only ever produce the canonical integers.
    forged = SimpleNamespace(
        hyphenate_limit_chars="6 3 2; } body { "
        "display:none")
    assert _hyphenate_limit_chars_declarations(
        forged) == []
    forged = SimpleNamespace(
        hyphenate_limit_chars="8 2 2")
    assert _hyphenate_limit_chars_declarations(
        forged) == ["hyphenate-limit-chars:8 2 2"]
    # The print stylesheet still resets every
    # limit, so the emitted declaration never
    # reaches paper.
    print_block = _STYLE.split("@media print{", 1)[1]
    assert "hyphenate-limit-chars:auto!important" \
        in print_block


def test_plain_text_and_search_are_unchanged():
    found = blocks(
        '<p style="hyphenate-limit-chars: 6 3 2">'
        "palavra procurada</p>")
    assert [str(block) for block in found] == [
        "palavra procurada"]
    assert found[0].hyphenate_limit_chars == "6 3 2"


def test_html_fallback_reads_limits_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        "<style>.prose { hyphenate-limit-chars: 6 3 2; }"
        "</style>"
        "</head><body>"
        '<p class="prose">quadro solto'
        '<div style="hyphenate-limit-chars:8 2 2">'
        "<p>dentro"
        '<p style="hyphenate-limit-chars:5 2">'
        "próprio</div>"
        '<div style="hyphenate-limit-chars:6 3 2">'
        '<ul style="hyphenate-limit-chars:8 2 2">'
        "<li>item aninhado</ul></div>"
        '<ul style="hyphenate-limit-chars:6 3 2">'
        "<li>item solto"
        "<li>outro item</ul>"
        "<p>fora</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block),
             block.hyphenate_limit_chars)
            for block in book.chapters[0].blocks] == [
        ("p", "quadro solto", "6 3 2"),
        ("p", "dentro", "8 2 2"),
        ("p", "próprio", "5 2"),
        # The list inside the container is the
        # nearer stated limits, so they win over
        # the div's.
        ("li", "item aninhado", "8 2 2"),
        ("li", "item solto", "6 3 2"),
        ("li", "outro item", "6 3 2"),
        ("p", "fora", ""),
    ]
