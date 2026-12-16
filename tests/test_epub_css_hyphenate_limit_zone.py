"""EPUB CSS hyphenate-limit-zone: the
space at the end of a line within
which a book asks hyphenation to be
avoided
(``.prose { hyphenate-limit-zone: 8%; }``,
so a word near the line's end stays
whole unless breaking it would leave
more than that much of the line
empty, instead of a short last word
being split for a ragged edge) used
to flatten to no zone at all; the
``hyphens`` setting, the
``hyphenate-character`` mark, the
``hyphenate-limit-chars`` limits, and
the ``hyphenate-limit-lines`` cap
rode, the chosen zone did not. The
reader now reads
``hyphenate-limit-zone`` from inline
styles and the chapter's stylesheets
under the same cascade as the
hyphenate character, reduced to one
bounded canonical length or
percentage — lengths in the units the
width conversion already reckons
converted approximately to em and
clamped to 0-10em, a percentage kept
as a percentage of the line and
clamped to 0-50%, at most two
decimal places — and no CSS text
reaches the page. ``0`` is the
initial value and zones nothing, so
a stated zero in any unit rides as
the reset it is, as ``initial`` and
``unset`` do; ``none``, ``normal``,
``auto``, ``no-limit``, and
``revert`` are not values of this
property in CSS, so a stated one is
an invalid declaration that takes no
part in the cascade, and a negative
or unitless nonzero value, a second
value, a viewport unit, a quoted
value, ``url()``, ``var()``,
``calc()``, a backslash escape, a
vendor-prefixed spelling, and any
other value likewise state nothing.
In a browser the property inherits
and applies to text, inline elements
included; this reader carries it at
block level, as it carries the
hyphenate character — a container's
zone is stamped on each text block
inside it, the nearest stated zone
winning whole, a block's own over its
container's, and a zone stated on an
inline element or an image alone is
not read. A stated zero, ``initial``,
or ``unset`` resets the block's own
zone, winning its cascade;
``inherit`` takes the enclosing
container's zone where that is
stamped, and neither undoes a zoned
container. The zone only governs
whether a word near the line's end
may break; a zone on the page frame,
an inline element, an image, a
table, or a cell states nothing, the
plain text and search never see it,
and the print stylesheet's reset
still wins over the emitted
declaration.
"""

from types import SimpleNamespace

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import (
    EpubParagraph, normalize_hyphenate_limit_zone)
from cypherlibrary.reader import (
    _STYLE, _block_html,
    _hyphenate_limit_zone_declarations,
    _segments_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def zones(found):
    return [(str(block), block.hyphenate_limit_zone)
            for block in found]


def test_inline_and_stylesheet_zones():
    book = linked(
        '<p class="prose">prosa com zona</p>'
        '<p style="hyphenate-limit-zone: 2em">'
        "destaque</p>"
        "<p>prosa comum</p>",
        ".prose { hyphenate-limit-zone: 8%; }")
    found = book.chapters[0].blocks
    assert zones(found) == [
        ("prosa com zona", "8%"),
        ("destaque", "2em"),
        ("prosa comum", ""),
    ]
    html = _block_html(found[1], _segments_html(found[1].segments))
    assert html == (
        '<p style="hyphenate-limit-zone:2em">'
        "destaque</p>")


def test_zones_ride_canonically_and_reset_alone():
    found = blocks(
        '<p style="hyphenate-limit-zone: 32px">'
        "pixels</p>"
        '<p style="hyphenate-limit-zone: .5em">'
        "meio em</p>"
        '<p style="hyphenate-limit-zone:   8.333%  ">'
        "espaços</p>"
        '<p style="hyphenate-limit-zone: 80%">'
        "acima do teto</p>"
        '<p style="hyphenate-limit-zone: 20em">'
        "comprimento acima</p>"
        '<p style="hyphenate-limit-zone: 0">'
        "zero</p>"
        '<p style="hyphenate-limit-zone: 0px">'
        "zero com unidade</p>"
        '<p style="hyphenate-limit-zone: initial">'
        "inicial</p>"
        '<p style="hyphenate-limit-zone: unset">'
        "desfeito</p>")
    assert zones(found) == [
        # Lengths ride converted to em, a
        # percentage kept as a percentage,
        # each in the one canonical form
        # and clamped to its bound.
        ("pixels", "2em"),
        ("meio em", "0.5em"),
        ("espaços", "8.33%"),
        ("acima do teto", "50%"),
        ("comprimento acima", "10em"),
        # Zero is the initial value: it
        # zones nothing and rides as none,
        # as initial and unset do.
        ("zero", ""),
        ("zero com unidade", ""),
        ("inicial", ""),
        ("desfeito", ""),
    ]


def test_cascade_specificity_source_order_and_important():
    book = linked(
        '<p class="x" '
        'style="hyphenate-limit-zone: 0">um</p>'
        '<p class="y" '
        'style="hyphenate-limit-zone: 0">dois</p>'
        '<p class="y" '
        'style="hyphenate-limit-zone: 0 '
        '!important">três</p>'
        '<p id="z" class="x">quatro</p>'
        '<p class="late">cinco</p>'
        '<p class="early">seis</p>'
        '<p style="hyphenate-limit-zone: 8%; '
        'hyphenate-limit-zone: 0">sete</p>'
        '<p style="hyphenate-limit-zone: 8%; '
        'hyphenate-limit-zone: bogus">oito</p>'
        '<p style="hyphenate-limit-zone: 8%; '
        'hyphenate-limit-zone: none">nove</p>',
        ".x { hyphenate-limit-zone: 8%; }"
        ".y { hyphenate-limit-zone: 2em !important; }"
        "#z { hyphenate-limit-zone: 0; }"
        ".late { hyphenate-limit-zone: 0; }"
        ".late { hyphenate-limit-zone: 4em; }"
        ".early { hyphenate-limit-zone: 4em; }"
        ".early { hyphenate-limit-zone: 0; }")
    assert zones(book.chapters[0].blocks) == [
        # A stated zero overrides the
        # stylesheet zone.
        ("um", ""),
        # A stylesheet !important beats a normal
        # inline zero; an inline !important
        # beats everything.
        ("dois", "2em"),
        ("três", ""),
        # An id rule beats a class rule.
        ("quatro", ""),
        # Equal specificity: the later rule in
        # source order wins, reset included.
        ("cinco", "4em"),
        ("seis", ""),
        # Within one block the last valid statement
        # wins; an unread one states nothing and the
        # earlier zone stands. A stated none
        # is not a value of this property, so it
        # states nothing the same way.
        ("sete", ""),
        ("oito", "8%"),
        ("nove", "8%"),
    ]


def test_resets_and_inherit():
    found = blocks(
        '<div style="hyphenate-limit-zone: 8%">'
        '<p style="hyphenate-limit-zone: inherit">'
        "herda</p>"
        '<p style="hyphenate-limit-zone: initial">'
        "reinicia</p>"
        '<p style="hyphenate-limit-zone: unset">'
        "desfaz</p>"
        '<p style="hyphenate-limit-zone: 0">'
        "sem zona</p>"
        "</div>"
        '<p style="hyphenate-limit-zone: inherit">'
        "sem pai</p>")
    assert zones(found) == [
        # The zone is carried at block level,
        # as the hyphenate character is:
        # inherit takes the container's
        # stamped zone, and a stated reset
        # removes only the block's own zone,
        # not the container's.
        ("herda", "8%"),
        ("reinicia", "8%"),
        ("desfaz", "8%"),
        ("sem zona", "8%"),
        ("sem pai", ""),
    ]


def test_container_zones_stamp_inner_blocks():
    book = linked(
        '<div class="prose"><p>dentro um</p>'
        '<p style="hyphenate-limit-zone: 4em">'
        "próprio</p>"
        '<div style="hyphenate-limit-zone: 3em">'
        "<p>aninhado</p></div></div>"
        "<p>fora</p>",
        ".prose { hyphenate-limit-zone: 8%; }")
    assert zones(book.chapters[0].blocks) == [
        # A container's zone is stamped on
        # each block inside it, the nearest
        # stated zone winning whole where
        # containers nest, as with the
        # hyphenate character.
        ("dentro um", "8%"),
        ("próprio", "4em"),
        ("aninhado", "3em"),
        ("fora", ""),
    ]


def test_list_items_carry_the_list_zone():
    book = linked(
        '<ul class="prose"><li>item um</li>'
        '<li style="hyphenate-limit-zone: 4em">'
        "item dois</li>"
        "</ul><p>fora</p>",
        ".prose { hyphenate-limit-zone: 8%; }")
    found = book.chapters[0].blocks
    assert [(block.kind, str(block),
             block.hyphenate_limit_zone)
            for block in found] == [
        ("li", "item um", "8%"),
        ("li", "item dois", "4em"),
        ("p", "fora", ""),
    ]


def test_details_and_figure_inner_blocks():
    found = blocks(
        '<details style="hyphenate-limit-zone: 8%">'
        "<summary>rótulo</summary><p>dentro</p>"
        "</details>"
        '<figure style="hyphenate-limit-zone: 3em">'
        "<figcaption>legenda</figcaption></figure>")
    inner = []
    for block in found:
        for group in (getattr(block, "summary_blocks", []),
                      getattr(block, "blocks", []),
                      getattr(block, "ordered_blocks", [])):
            inner.extend(
                (str(part), part.hyphenate_limit_zone)
                for part in group
                if isinstance(part, EpubParagraph))
    assert inner == [
        ("rótulo", "8%"),
        ("dentro", "8%"),
        ("legenda", "3em"),
    ]


def test_zone_rides_beside_the_hyphenate_character():
    found = blocks(
        '<p style="hyphenate-character: \'—\'; '
        'hyphenate-limit-chars: 6 3 2; '
        'hyphenate-limit-lines: 2; '
        'hyphenate-limit-zone: 8%">'
        "marca e limites</p>")
    assert zones(found) == [("marca e limites", "8%")]
    assert found[0].hyphenate_character == '"—"'
    assert found[0].hyphenate_limit_chars == "6 3 2"
    assert found[0].hyphenate_limit_lines == "2"


def test_hostile_and_unread_values_state_nothing():
    found = blocks(
        '<p style="hyphenate-limit-zone: none">'
        "nenhum</p>"
        '<p style="hyphenate-limit-zone: normal">'
        "normal</p>"
        '<p style="hyphenate-limit-zone: auto">'
        "automático</p>"
        '<p style="hyphenate-limit-zone: no-limit">'
        "sem limite</p>"
        '<p style="hyphenate-limit-zone: revert">'
        "revertido</p>"
        '<p style="hyphenate-limit-zone: 2em 3em">'
        "dois valores</p>"
        '<p style="hyphenate-limit-zone: -2em">'
        "negativo</p>"
        '<p style="hyphenate-limit-zone: 2">'
        "sem unidade</p>"
        '<p style="hyphenate-limit-zone: 2vw">'
        "janela</p>"
        '<p style="hyphenate-limit-zone: \'2em\'">'
        "citado</p>"
        '<p style="hyphenate-limit-zone: 0 2em">'
        "zero acompanhado</p>"
        '<p style="hyphenate-limit-zone: 2em 0">'
        "comprimento acompanhado</p>"
        '<p style="hyphenate-limit-zone: url(#b)">'
        "referência</p>"
        '<p style="hyphenate-limit-zone: var(--a)">'
        "variável</p>"
        '<p style="hyphenate-limit-zone: calc(2em)">'
        "calculado</p>"
        '<p style="hyphenate-limit-zone: \\32 em">'
        "escape</p>"
        '<p style="-webkit-hyphenate-limit-zone: '
        '2em">prefixo</p>'
        '<p style="hyphenate-limit-zone: ">vazio</p>'
        '<p style="hyphenate-limit-zone: bogus">'
        "desconhecido</p>"
        '<p>antes <span '
        'style="hyphenate-limit-zone: 8%">'
        "meio</span> depois</p>"
        '<p>antes <img src="x.png" alt="figura" '
        'style="hyphenate-limit-zone: 8%"/> '
        "depois</p>"
        '<table style="hyphenate-limit-zone: 8%">'
        "<tr>"
        '<td style="hyphenate-limit-zone: 8%">'
        "célula</td>"
        "</tr></table>")
    assert zones(found) == [
        ("nenhum", ""),
        ("normal", ""),
        ("automático", ""),
        ("sem limite", ""),
        ("revertido", ""),
        # The zone is one bounded length or
        # percentage: a second value, a
        # negative, a unitless nonzero, a
        # viewport unit, a quoted spelling,
        # and a zero beside a length state
        # nothing this reader honours.
        ("dois valores", ""),
        ("negativo", ""),
        ("sem unidade", ""),
        ("janela", ""),
        ("citado", ""),
        ("zero acompanhado", ""),
        ("comprimento acompanhado", ""),
        ("referência", ""),
        ("variável", ""),
        ("calculado", ""),
        ("escape", ""),
        ("prefixo", ""),
        ("vazio", ""),
        ("desconhecido", ""),
        # A zone on an inline element alone, an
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
        'style="hyphenate-limit-zone: 8%"><head>'
        "<title>Capítulo</title></head>"
        '<body style="hyphenate-limit-zone: 8%">'
        "<p>prosa</p>"
        '<p style="hyphenate-limit-zone: 8%">'
        "quadro</p>"
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", xhtml)]))
    assert zones(book.chapters[0].blocks) == [
        # The page's own frame is the reader's to
        # choose.
        ("prosa", ""),
        ("quadro", "8%"),
    ]


def test_reader_revalidates_a_forged_block_value():
    assert normalize_hyphenate_limit_zone("8%") == "8%"
    assert normalize_hyphenate_limit_zone(" 32px ") == "2em"
    assert normalize_hyphenate_limit_zone(".5em") == "0.5em"
    assert normalize_hyphenate_limit_zone("80%") == "50%"
    assert normalize_hyphenate_limit_zone("20em") == "10em"
    assert normalize_hyphenate_limit_zone("0") == ""
    assert normalize_hyphenate_limit_zone("0%") == ""
    assert normalize_hyphenate_limit_zone("none") == ""
    assert normalize_hyphenate_limit_zone(
        "normal") == ""
    assert normalize_hyphenate_limit_zone("auto") == ""
    assert normalize_hyphenate_limit_zone(
        "no-limit") == ""
    assert normalize_hyphenate_limit_zone(
        "revert") == ""
    assert normalize_hyphenate_limit_zone(
        "initial") == ""
    assert normalize_hyphenate_limit_zone("unset") == ""
    assert normalize_hyphenate_limit_zone(
        "inherit") == ""
    assert normalize_hyphenate_limit_zone("-2em") == ""
    assert normalize_hyphenate_limit_zone("2") == ""
    assert normalize_hyphenate_limit_zone("2em 3em") == ""
    assert normalize_hyphenate_limit_zone("url(x)") == ""
    assert normalize_hyphenate_limit_zone(
        "2em; background:url(x)") == ""
    assert normalize_hyphenate_limit_zone(None) == ""
    assert _hyphenate_limit_zone_declarations(
        EpubParagraph(
            "x", hyphenate_limit_zone="32px")) == [
                "hyphenate-limit-zone:2em"]
    assert _hyphenate_limit_zone_declarations(
        EpubParagraph("x")) == []
    # A hand-built block carrying hostile text can
    # only ever produce the bounded canonical
    # length or percentage.
    forged = SimpleNamespace(
        hyphenate_limit_zone="2em; } body { "
        "display:none")
    assert _hyphenate_limit_zone_declarations(
        forged) == []
    forged = SimpleNamespace(
        hyphenate_limit_zone="8%")
    assert _hyphenate_limit_zone_declarations(
        forged) == ["hyphenate-limit-zone:8%"]
    # The print stylesheet still resets every
    # zone, so the emitted declaration never
    # reaches paper.
    print_block = _STYLE.split("@media print{", 1)[1]
    assert "hyphenate-limit-zone:0!important" \
        in print_block


def test_plain_text_and_search_are_unchanged():
    found = blocks(
        '<p style="hyphenate-limit-zone: 8%">'
        "palavra procurada</p>")
    assert [str(block) for block in found] == [
        "palavra procurada"]
    assert found[0].hyphenate_limit_zone == "8%"


def test_html_fallback_reads_zones_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        "<style>.prose { hyphenate-limit-zone: 8%; }"
        "</style>"
        "</head><body>"
        '<p class="prose">quadro solto'
        '<div style="hyphenate-limit-zone:3em">'
        "<p>dentro"
        '<p style="hyphenate-limit-zone:4em">'
        "próprio</div>"
        '<div style="hyphenate-limit-zone:2em">'
        '<ul style="hyphenate-limit-zone:3em">'
        "<li>item aninhado</ul></div>"
        '<ul style="hyphenate-limit-zone:2em">'
        "<li>item solto"
        "<li>outro item</ul>"
        "<p>fora</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block),
             block.hyphenate_limit_zone)
            for block in book.chapters[0].blocks] == [
        ("p", "quadro solto", "8%"),
        ("p", "dentro", "3em"),
        ("p", "próprio", "4em"),
        # The list inside the container is the
        # nearer stated zone, so it wins over
        # the div's.
        ("li", "item aninhado", "3em"),
        ("li", "item solto", "2em"),
        ("li", "outro item", "2em"),
        ("p", "fora", ""),
    ]
