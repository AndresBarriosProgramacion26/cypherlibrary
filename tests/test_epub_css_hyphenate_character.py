"""EPUB CSS hyphenate-character: the mark a
book shows where a word breaks across lines
(``.prose { hyphenate-character: '—'; }``,
so a language or house style that breaks
with an em dash, an equals sign, or a
middle dot keeps its mark instead of the
reader's automatic hyphen) used to flatten
to the reader's own mark; the ``hyphens``
setting rode, the chosen mark did not. The
reader now reads ``hyphenate-character``
from inline styles and the chapter's
stylesheets under the same cascade as the
box decoration break, reduced to a
canonical quoted string of one to three
punctuation or symbol characters, and no
CSS text reaches the page. ``auto`` is the
initial value and leaves the mark to the
reader, so it rides as the reset it is, as
``initial`` and ``unset`` do; ``none`` and
``normal`` are not values of this property
in CSS, so a stated one is an invalid
declaration that takes no part in the
cascade, and an unquoted mark, a quoted
word, a longer string, ``url()``,
``var()``, ``calc()``, a backslash escape,
a vendor-prefixed spelling, and any other
value likewise state nothing. In a browser
the property inherits and applies to text,
inline elements included; this reader
carries it at block level, as it carries
the font kerning — a container's mark is
stamped on each text block inside it, the
nearest stated mark winning whole, a
block's own over its container's, and a
mark stated on an inline element or an
image alone is not read. A stated
``auto``, ``initial``, or ``unset`` resets
the block's own mark, winning its cascade;
``inherit`` takes the enclosing
container's mark where that is stamped,
and neither undoes a marked container.
The mark only shows where a word actually
breaks; a mark on the page frame, an
inline element, an image, a table, or a
cell states nothing, the plain text and
search never see it, and the print
stylesheet's reset still wins over the
emitted declaration.
"""

from types import SimpleNamespace

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import (
    EpubParagraph, normalize_hyphenate_character)
from cypherlibrary.reader import (
    _STYLE, _block_html,
    _hyphenate_character_declarations,
    _segments_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def marks(found):
    return [(str(block), block.hyphenate_character)
            for block in found]


def test_inline_and_stylesheet_mark():
    book = linked(
        '<p class="prose">prosa marcada</p>'
        '<p style="hyphenate-character: \'—\'">'
        "destaque</p>"
        "<p>prosa comum</p>",
        ".prose { hyphenate-character: '‐'; }")
    found = book.chapters[0].blocks
    assert marks(found) == [
        ("prosa marcada", '"‐"'),
        ("destaque", '"—"'),
        ("prosa comum", ""),
    ]
    html = _block_html(found[1], _segments_html(found[1].segments))
    assert html == (
        '<p style="hyphenate-character:\'—\'">'
        "destaque</p>")


def test_mark_rides_canonically_and_resets_alone():
    found = blocks(
        '<p style="hyphenate-character: \'=\'">'
        "igual</p>"
        '<p style="hyphenate-character:  &quot;·&quot;  ">'
        "ponto</p>"
        '<p style="hyphenate-character: \'--\'">'
        "duplo</p>"
        '<p style="hyphenate-character: AUTO">'
        "automático</p>"
        '<p style="hyphenate-character: initial">'
        "inicial</p>"
        '<p style="hyphenate-character: unset">'
        "desfeito</p>")
    assert marks(found) == [
        # Either quote spelling rides in the one
        # canonical double-quoted form, and a
        # short multi-character mark rides whole.
        ("igual", '"="'),
        ("ponto", '"·"'),
        ("duplo", '"--"'),
        # Auto is the initial value: it leaves
        # the mark to the reader and rides as
        # none, as initial and unset do.
        ("automático", ""),
        ("inicial", ""),
        ("desfeito", ""),
    ]


def test_cascade_specificity_source_order_and_important():
    book = linked(
        '<p class="x" '
        'style="hyphenate-character: auto">um</p>'
        '<p class="y" '
        'style="hyphenate-character: auto">dois</p>'
        '<p class="y" '
        'style="hyphenate-character: auto '
        '!important">três</p>'
        '<p id="z" class="x">quatro</p>'
        '<p class="late">cinco</p>'
        '<p class="early">seis</p>'
        '<p style="hyphenate-character: \'—\'; '
        'hyphenate-character: auto">sete</p>'
        '<p style="hyphenate-character: \'—\'; '
        'hyphenate-character: bogus">oito</p>'
        '<p style="hyphenate-character: \'—\'; '
        'hyphenate-character: none">nove</p>',
        ".x { hyphenate-character: '—'; }"
        ".y { hyphenate-character: '=' !important; }"
        "#z { hyphenate-character: auto; }"
        ".late { hyphenate-character: auto; }"
        ".late { hyphenate-character: '·'; }"
        ".early { hyphenate-character: '·'; }"
        ".early { hyphenate-character: auto; }")
    assert marks(book.chapters[0].blocks) == [
        # A stated auto overrides the stylesheet
        # mark.
        ("um", ""),
        # A stylesheet !important beats a normal
        # inline auto; an inline !important beats
        # everything.
        ("dois", '"="'),
        ("três", ""),
        # An id rule beats a class rule.
        ("quatro", ""),
        # Equal specificity: the later rule in
        # source order wins, reset included.
        ("cinco", '"·"'),
        ("seis", ""),
        # Within one block the last valid statement
        # wins; an unread one states nothing and the
        # earlier mark stands. A stated none
        # is not a value of this property, so it
        # states nothing the same way.
        ("sete", ""),
        ("oito", '"—"'),
        ("nove", '"—"'),
    ]


def test_resets_and_inherit():
    found = blocks(
        '<div style="hyphenate-character: \'=\'">'
        '<p style="hyphenate-character: inherit">'
        "herda</p>"
        '<p style="hyphenate-character: initial">'
        "reinicia</p>"
        '<p style="hyphenate-character: unset">'
        "desfaz</p>"
        '<p style="hyphenate-character: auto">'
        "automático</p>"
        "</div>"
        '<p style="hyphenate-character: inherit">'
        "sem pai</p>")
    assert marks(found) == [
        # The mark is carried at block level, as
        # the font kerning is: inherit takes the
        # container's stamped mark, and a stated
        # reset removes only the block's own
        # mark, not the container's.
        ("herda", '"="'),
        ("reinicia", '"="'),
        ("desfaz", '"="'),
        ("automático", '"="'),
        ("sem pai", ""),
    ]


def test_container_mark_stamps_inner_blocks():
    book = linked(
        '<div class="prose"><p>dentro um</p>'
        '<p style="hyphenate-character: \'·\'">'
        "próprio</p>"
        '<div style="hyphenate-character: \'=\'">'
        "<p>aninhado</p></div></div>"
        "<p>fora</p>",
        ".prose { hyphenate-character: '—'; }")
    assert marks(book.chapters[0].blocks) == [
        # A container's mark is stamped on each
        # block inside it, the nearest stated
        # mark winning whole where containers
        # nest, as with the font kerning.
        ("dentro um", '"—"'),
        ("próprio", '"·"'),
        ("aninhado", '"="'),
        ("fora", ""),
    ]


def test_list_items_carry_the_list_mark():
    book = linked(
        '<ul class="prose"><li>item um</li>'
        '<li style="hyphenate-character: \'·\'">'
        "item dois</li>"
        "</ul><p>fora</p>",
        ".prose { hyphenate-character: '—'; }")
    found = book.chapters[0].blocks
    assert [(block.kind, str(block),
             block.hyphenate_character)
            for block in found] == [
        ("li", "item um", '"—"'),
        ("li", "item dois", '"·"'),
        ("p", "fora", ""),
    ]


def test_details_and_figure_inner_blocks():
    found = blocks(
        '<details style="hyphenate-character: \'—\'">'
        "<summary>rótulo</summary><p>dentro</p>"
        "</details>"
        '<figure style="hyphenate-character: \'=\'">'
        "<figcaption>legenda</figcaption></figure>")
    inner = []
    for block in found:
        for group in (getattr(block, "summary_blocks", []),
                      getattr(block, "blocks", []),
                      getattr(block, "ordered_blocks", [])):
            inner.extend(
                (str(part), part.hyphenate_character)
                for part in group
                if isinstance(part, EpubParagraph))
    assert inner == [
        ("rótulo", '"—"'),
        ("dentro", '"—"'),
        ("legenda", '"="'),
    ]


def test_hostile_and_unread_values_state_nothing():
    found = blocks(
        '<p style="hyphenate-character: none">'
        "nenhum</p>"
        '<p style="hyphenate-character: normal">'
        "normal</p>"
        '<p style="hyphenate-character: —">'
        "sem aspas</p>"
        '<p style="hyphenate-character: \'abc\'">'
        "palavra</p>"
        '<p style="hyphenate-character: \'————\'">'
        "longo</p>"
        '<p style="hyphenate-character: \'—\' \'·\'">'
        "duas marcas</p>"
        '<p style="hyphenate-character: url(#b)">'
        "referência</p>"
        '<p style="hyphenate-character: var(--a)">'
        "variável</p>"
        '<p style="hyphenate-character: calc(1)">'
        "calculado</p>"
        '<p style="hyphenate-character: \\2014 ">'
        "escape</p>"
        '<p style="-webkit-hyphenate-character: '
        '\'—\'">prefixo</p>'
        '<p style="hyphenate-character: ">vazio</p>'
        '<p style="hyphenate-character: bogus">'
        "desconhecido</p>"
        '<p>antes <span '
        'style="hyphenate-character: \'—\'">'
        "meio</span> depois</p>"
        '<p>antes <img src="x.png" alt="figura" '
        'style="hyphenate-character: \'—\'"/> '
        "depois</p>"
        '<table style="hyphenate-character: \'—\'">'
        "<tr>"
        '<td style="hyphenate-character: \'—\'">'
        "célula</td>"
        "</tr></table>")
    assert marks(found) == [
        ("nenhum", ""),
        ("normal", ""),
        # The mark is a quoted string in CSS: an
        # unquoted mark, a quoted word, a string
        # longer than a mark, and two strings
        # state nothing this reader honours.
        ("sem aspas", ""),
        ("palavra", ""),
        ("longo", ""),
        ("duas marcas", ""),
        ("referência", ""),
        ("variável", ""),
        ("calculado", ""),
        ("escape", ""),
        ("prefixo", ""),
        ("vazio", ""),
        ("desconhecido", ""),
        # A mark on an inline element alone, an
        # image, a table, or a cell is not read:
        # it rides at block level, as the font
        # kerning does.
        ("antes meio depois", ""),
        ("antes", ""),
        ("depois", ""),
        ("célula", ""),
    ]


def test_page_frame_is_not_read():
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'style="hyphenate-character: \'—\'"><head>'
        "<title>Capítulo</title></head>"
        '<body style="hyphenate-character: \'—\'">'
        "<p>prosa</p>"
        '<p style="hyphenate-character: \'—\'">'
        "quadro</p>"
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", xhtml)]))
    assert marks(book.chapters[0].blocks) == [
        # The page's own frame is the reader's to
        # choose.
        ("prosa", ""),
        ("quadro", '"—"'),
    ]


def test_reader_revalidates_a_forged_block_value():
    assert normalize_hyphenate_character(
        "'—'") == '"—"'
    assert normalize_hyphenate_character(
        ' "=" ') == '"="'
    assert normalize_hyphenate_character("auto") == ""
    assert normalize_hyphenate_character("none") == ""
    assert normalize_hyphenate_character(
        "normal") == ""
    assert normalize_hyphenate_character(
        "initial") == ""
    assert normalize_hyphenate_character("unset") == ""
    assert normalize_hyphenate_character(
        "inherit") == ""
    assert normalize_hyphenate_character("url(x)") == ""
    assert normalize_hyphenate_character(
        "'—'; background:url(x)") == ""
    assert normalize_hyphenate_character("'a'") == ""
    assert normalize_hyphenate_character(None) == ""
    assert _hyphenate_character_declarations(
        EpubParagraph(
            "x", hyphenate_character="'—'")) == [
                "hyphenate-character:'—'"]
    assert _hyphenate_character_declarations(
        EpubParagraph("x")) == []
    # A hand-built block carrying hostile text can
    # only ever produce the canonical quoted mark.
    forged = SimpleNamespace(
        hyphenate_character="'—'; } body { "
        "display:none")
    assert _hyphenate_character_declarations(
        forged) == []
    forged = SimpleNamespace(
        hyphenate_character="'='")
    assert _hyphenate_character_declarations(
        forged) == ["hyphenate-character:'='"]
    # The print stylesheet still resets every
    # mark, so the emitted declaration never
    # reaches paper.
    print_block = _STYLE.split("@media print{", 1)[1]
    assert "hyphenate-character:auto!important" \
        in print_block


def test_plain_text_and_search_are_unchanged():
    found = blocks(
        '<p style="hyphenate-character: \'—\'">'
        "palavra procurada</p>")
    assert [str(block) for block in found] == [
        "palavra procurada"]
    assert found[0].hyphenate_character == '"—"'


def test_html_fallback_reads_mark_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        "<style>.prose { hyphenate-character: '—'; }"
        "</style>"
        "</head><body>"
        '<p class="prose">quadro solto'
        '<div style="hyphenate-character:\'=\'">'
        "<p>dentro"
        '<p style="hyphenate-character:\'·\'">'
        "próprio</div>"
        '<div style="hyphenate-character:\'—\'">'
        '<ul style="hyphenate-character:\'=\'">'
        "<li>item aninhado</ul></div>"
        '<ul style="hyphenate-character:\'—\'">'
        "<li>item solto"
        "<li>outro item</ul>"
        "<p>fora</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block),
             block.hyphenate_character)
            for block in book.chapters[0].blocks] == [
        ("p", "quadro solto", '"—"'),
        ("p", "dentro", '"="'),
        ("p", "próprio", '"·"'),
        # The list inside the container is the
        # nearer stated mark, so it wins over
        # the div's.
        ("li", "item aninhado", '"="'),
        ("li", "item solto", '"—"'),
        ("li", "outro item", '"—"'),
        ("p", "fora", ""),
    ]
