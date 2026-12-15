"""EPUB CSS isolation: the stacking group a book
wraps around a blended note box
(``.note { isolation: isolate; }``, so its
descendants blend only with each other, never
with the page beneath) used to flatten to the
reader's plain column; the blend modes rode, the
isolation did not. The reader now reads
``isolation`` from inline styles and the
chapter's stylesheets under the same cascade as
the blend modes, reduced to the one canonical
keyword ``isolate``, and no CSS text reaches the
page. ``auto`` is the initial value and forms no
group of its own, so it rides as the reset it
is; ``none`` is not a value of this property in
CSS, so a stated ``none`` is an invalid
declaration that takes no part in the cascade,
and ``url()``, ``var()``, ``calc()``, and any
other value likewise state nothing. In a browser
the property does not inherit and applies to
inline elements and images too; this reader
carries it at block level all the same, as it
carries the blend modes — a container's
isolation is stamped on each text block inside
it, the nearest stated isolation winning whole,
a block's own over its container's, and an
isolation stated on an inline element or an
image alone is not read. A stated ``auto``,
``initial``, or ``unset`` resets the isolation
away, winning its cascade; ``inherit`` takes the
enclosing container's isolation where that is
stamped, and neither undoes an isolated
container. The group only shows where
descendants blend or stack against each other,
so an isolation on a plain block changes nothing
visible; an isolation on the page frame, an
inline element, an image, a table, or a cell
states nothing, the plain text and search never
see it, and the print stylesheet's reset still
wins over the emitted declaration.
"""

from types import SimpleNamespace

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import (
    EpubParagraph, normalize_isolation)
from cypherlibrary.reader import (
    _STYLE, _block_html, _isolation_declarations,
    _segments_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def isolations(found):
    return [(str(block), block.isolation)
            for block in found]


def test_inline_and_stylesheet_isolation():
    book = linked(
        '<p class="note">nota agrupada</p>'
        '<p style="isolation: isolate">destaque</p>'
        "<p>prosa comum</p>",
        ".note { isolation: isolate; }")
    found = book.chapters[0].blocks
    assert isolations(found) == [
        ("nota agrupada", "isolate"),
        ("destaque", "isolate"),
        ("prosa comum", ""),
    ]
    html = _block_html(found[0], _segments_html(found[0].segments))
    assert html == (
        '<p style="isolation:isolate">'
        "nota agrupada</p>")


def test_isolate_rides_canonically_and_resets_alone():
    found = blocks(
        '<p style="isolation: ISOLATE">maiúsculas</p>'
        '<p style="isolation:  isolate  ">espaços</p>'
        '<p style="isolation: auto">automático</p>'
        '<p style="isolation: initial">inicial</p>'
        '<p style="isolation: unset">desfeito</p>')
    assert isolations(found) == [
        # Keywords are case-insensitive in CSS and
        # ride in their canonical lowercase form.
        ("maiúsculas", "isolate"),
        ("espaços", "isolate"),
        # Auto is the initial value: it forms no
        # group and rides as none, as initial and
        # unset do.
        ("automático", ""),
        ("inicial", ""),
        ("desfeito", ""),
    ]


def test_cascade_specificity_source_order_and_important():
    book = linked(
        '<p class="x" style="isolation: auto">um</p>'
        '<p class="y" style="isolation: auto">dois</p>'
        '<p class="y" style="isolation: auto '
        '!important">três</p>'
        '<p id="z" class="x">quatro</p>'
        '<p class="late">cinco</p>'
        '<p class="early">seis</p>'
        '<p style="isolation: isolate; '
        'isolation: auto">sete</p>'
        '<p style="isolation: isolate; '
        'isolation: bogus">oito</p>'
        '<p style="isolation: isolate; '
        'isolation: none">nove</p>',
        ".x { isolation: isolate; }"
        ".y { isolation: isolate !important; }"
        "#z { isolation: auto; }"
        ".late { isolation: auto; }"
        ".late { isolation: isolate; }"
        ".early { isolation: isolate; }"
        ".early { isolation: auto; }")
    assert isolations(book.chapters[0].blocks) == [
        # A stated auto overrides the stylesheet
        # isolation.
        ("um", ""),
        # A stylesheet !important beats a normal
        # inline auto; an inline !important beats
        # everything.
        ("dois", "isolate"),
        ("três", ""),
        # An id rule beats a class rule.
        ("quatro", ""),
        # Equal specificity: the later rule in
        # source order wins, reset included.
        ("cinco", "isolate"),
        ("seis", ""),
        # Within one block the last valid statement
        # wins; an unread one states nothing and the
        # earlier isolation stands. A stated none
        # is not a value of this property, so it
        # states nothing the same way.
        ("sete", ""),
        ("oito", "isolate"),
        ("nove", "isolate"),
    ]


def test_resets_and_inherit():
    found = blocks(
        '<div style="isolation: isolate">'
        '<p style="isolation: inherit">herda</p>'
        '<p style="isolation: initial">reinicia</p>'
        '<p style="isolation: unset">desfaz</p>'
        '<p style="isolation: auto">automático</p>'
        "</div>"
        '<p style="isolation: inherit">sem pai</p>')
    assert isolations(found) == [
        # The isolation is carried at block level,
        # as the blend modes are: inherit takes the
        # container's stamped isolation, and a
        # stated reset removes only the block's own
        # isolation, not the container's.
        ("herda", "isolate"),
        ("reinicia", "isolate"),
        ("desfaz", "isolate"),
        ("automático", "isolate"),
        ("sem pai", ""),
    ]


def test_container_isolation_stamps_inner_blocks():
    book = linked(
        '<div class="note"><p>dentro um</p>'
        '<p style="isolation: isolate">próprio</p>'
        '<div style="isolation: isolate">'
        "<p>aninhado</p></div></div>"
        "<p>fora</p>",
        ".note { isolation: isolate; }")
    assert isolations(book.chapters[0].blocks) == [
        # A container's isolation is stamped on
        # each block inside it, the nearest stated
        # isolation winning whole where containers
        # nest, as with the blend modes.
        ("dentro um", "isolate"),
        ("próprio", "isolate"),
        ("aninhado", "isolate"),
        ("fora", ""),
    ]


def test_list_items_carry_the_list_isolation():
    book = linked(
        '<ul class="note"><li>item um</li>'
        '<li style="isolation: isolate">item dois</li>'
        "</ul><p>fora</p>",
        ".note { isolation: isolate; }")
    found = book.chapters[0].blocks
    assert [(block.kind, str(block), block.isolation)
            for block in found] == [
        ("li", "item um", "isolate"),
        ("li", "item dois", "isolate"),
        ("p", "fora", ""),
    ]


def test_details_and_figure_inner_blocks():
    found = blocks(
        '<details style="isolation: isolate">'
        "<summary>rótulo</summary><p>dentro</p>"
        "</details>"
        '<figure style="isolation: isolate">'
        "<figcaption>legenda</figcaption></figure>")
    inner = []
    for block in found:
        for group in (getattr(block, "summary_blocks", []),
                      getattr(block, "blocks", []),
                      getattr(block, "ordered_blocks", [])):
            inner.extend(
                (str(part), part.isolation)
                for part in group
                if isinstance(part, EpubParagraph))
    assert inner == [
        ("rótulo", "isolate"),
        ("dentro", "isolate"),
        ("legenda", "isolate"),
    ]


def test_hostile_and_unread_values_state_nothing():
    found = blocks(
        '<p style="isolation: none">nenhum</p>'
        '<p style="isolation: isolate auto">'
        "duas palavras</p>"
        '<p style="isolation: url(#b)">referência</p>'
        '<p style="isolation: var(--a)">variável</p>'
        '<p style="isolation: calc(isolate)">'
        "calculado</p>"
        '<p style="-webkit-isolation: isolate">'
        "prefixo</p>"
        '<p style="isolation: ">vazio</p>'
        '<p style="isolation: bogus">desconhecido</p>'
        '<p>antes <span style="isolation: isolate">'
        "meio</span> depois</p>"
        '<p>antes <img src="x.png" alt="figura" '
        'style="isolation: isolate"/> depois</p>'
        '<table style="isolation: isolate"><tr>'
        '<td style="isolation: isolate">célula</td>'
        "</tr></table>")
    assert isolations(found) == [
        ("nenhum", ""),
        # One invalid component invalidates the
        # whole declaration, as in CSS.
        ("duas palavras", ""),
        ("referência", ""),
        ("variável", ""),
        ("calculado", ""),
        ("prefixo", ""),
        ("vazio", ""),
        ("desconhecido", ""),
        # An isolation on an inline element alone,
        # an image, a table, or a cell is not read:
        # the isolation rides at block level, as
        # the blend modes do.
        ("antes meio depois", ""),
        ("antes", ""),
        ("depois", ""),
        ("célula", ""),
    ]


def test_page_frame_is_not_read():
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'style="isolation: isolate"><head>'
        "<title>Capítulo</title></head>"
        '<body style="isolation: isolate">'
        "<p>prosa</p>"
        '<p style="isolation: isolate">quadro</p>'
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", xhtml)]))
    assert isolations(book.chapters[0].blocks) == [
        # The page's own frame is the reader's to
        # choose.
        ("prosa", ""),
        ("quadro", "isolate"),
    ]


def test_reader_revalidates_a_forged_block_value():
    assert normalize_isolation("isolate") == "isolate"
    assert normalize_isolation(" ISOLATE ") == "isolate"
    assert normalize_isolation("auto") == ""
    assert normalize_isolation("none") == ""
    assert normalize_isolation("initial") == ""
    assert normalize_isolation("unset") == ""
    assert normalize_isolation("inherit") == ""
    assert normalize_isolation("url(x)") == ""
    assert normalize_isolation(
        "isolate; background:url(x)") == ""
    assert normalize_isolation(None) == ""
    assert _isolation_declarations(
        EpubParagraph("x", isolation="isolate")) == [
            "isolation:isolate"]
    assert _isolation_declarations(
        EpubParagraph("x")) == []
    # A hand-built block carrying hostile text can
    # only ever produce the canonical keyword.
    forged = SimpleNamespace(
        isolation="isolate; } body { display:none")
    assert _isolation_declarations(forged) == []
    forged = SimpleNamespace(isolation="ISOLATE")
    assert _isolation_declarations(forged) == [
        "isolation:isolate"]
    # The print stylesheet still resets every
    # isolation, so the emitted declaration never
    # reaches paper.
    print_block = _STYLE.split("@media print{", 1)[1]
    assert "isolation:auto!important" in print_block


def test_plain_text_and_search_are_unchanged():
    found = blocks(
        '<p style="isolation: isolate">'
        "palavra procurada</p>")
    assert [str(block) for block in found] == [
        "palavra procurada"]
    assert found[0].isolation == "isolate"


def test_html_fallback_reads_isolation_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        "<style>.note { isolation: isolate; }"
        "</style>"
        "</head><body>"
        '<p class="note">quadro solto'
        '<div style="isolation:isolate"><p>dentro'
        '<p style="isolation:isolate">próprio</div>'
        '<div style="isolation:isolate">'
        '<ul style="isolation:isolate">'
        "<li>item aninhado</ul></div>"
        '<ul style="isolation:isolate">'
        "<li>item solto"
        "<li>outro item</ul>"
        "<p>fora</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block), block.isolation)
            for block in book.chapters[0].blocks] == [
        ("p", "quadro solto", "isolate"),
        ("p", "dentro", "isolate"),
        ("p", "próprio", "isolate"),
        # The list inside the container is the
        # nearer stated isolation, so it wins over
        # the div's.
        ("li", "item aninhado", "isolate"),
        ("li", "item solto", "isolate"),
        ("li", "outro item", "isolate"),
        ("p", "fora", ""),
    ]
