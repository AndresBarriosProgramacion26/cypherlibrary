"""EPUB CSS overflow: the clipped note box a book
bounds so its contents do not spill, and the
scrolling panel it lets the reader move through
(``.note { overflow: hidden; }``), used to flatten
to the reader's plain column; the isolation rode,
the overflow did not. The reader now reads
``overflow`` from inline styles and the chapter's
stylesheets under the same cascade as the
isolation, reduced to one canonical keyword, or
two — the horizontal and vertical keywords — and
no CSS text reaches the page. An all-``visible``
value is the initial value and clips nothing, so
it rides as the reset it is, and two equal
keywords ride as the one they name; ``none`` is
not a value of this property in CSS, so a stated
``none`` is an invalid declaration that takes no
part in the cascade, and ``url()``, ``var()``,
``calc()``, more than two keywords, and any other
value likewise state nothing; the ``overflow-x``
and ``overflow-y`` longhands are read as the
same family (see the longhands tests). In a
browser the property does not inherit and applies
to inline elements and images too; this reader
carries it at block level all the same, as it
carries the isolation — a container's overflow is
stamped on each text block inside it, the nearest
stated overflow winning whole, a block's own over
its container's, and an overflow stated on an
inline element or an image alone is not read. A
stated all-``visible`` value, ``initial``, or
``unset`` resets the overflow away, winning its
cascade; ``inherit`` takes the enclosing
container's overflow where that is stamped, and
neither undoes an overflowed container. A stated
``hidden`` or ``clip`` can hide text visually
where the box bounds it, but the words stay in
the page and in search, as with the opacity and
visibility already carried; an overflow on the
page frame, an inline element, an image, a table,
or a cell states nothing, the plain text and
search never see it, and the print stylesheet's
reset still wins over the emitted declaration.
"""

from types import SimpleNamespace

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import (
    EpubParagraph, normalize_overflow)
from cypherlibrary.reader import (
    _STYLE, _block_html, _overflow_declarations,
    _segments_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def overflows(found):
    return [(str(block), block.overflow)
            for block in found]


def test_inline_and_stylesheet_overflow():
    book = linked(
        '<p class="note">nota cortada</p>'
        '<p style="overflow: auto">destaque</p>'
        "<p>prosa comum</p>",
        ".note { overflow: hidden; }")
    found = book.chapters[0].blocks
    assert overflows(found) == [
        ("nota cortada", "hidden"),
        ("destaque", "auto"),
        ("prosa comum", ""),
    ]
    html = _block_html(found[0], _segments_html(found[0].segments))
    assert html == (
        '<p style="overflow:hidden">'
        "nota cortada</p>")


def test_overflow_rides_canonically_and_resets_alone():
    found = blocks(
        '<p style="overflow: HIDDEN">maiúsculas</p>'
        '<p style="overflow:  hidden   auto  ">par</p>'
        '<p style="overflow: auto auto">iguais</p>'
        '<p style="overflow: visible hidden">misto</p>'
        '<p style="overflow: visible">visível</p>'
        '<p style="overflow: visible visible">ambos</p>'
        '<p style="overflow: initial">inicial</p>'
        '<p style="overflow: unset">desfeito</p>')
    assert overflows(found) == [
        # Keywords are case-insensitive in CSS and
        # ride in their canonical lowercase form,
        # the horizontal and vertical keywords with
        # a single space between them.
        ("maiúsculas", "hidden"),
        ("par", "hidden auto"),
        # Two equal keywords ride as the one they
        # name.
        ("iguais", "auto"),
        # A visible axis beside a stated one is
        # kept as stated.
        ("misto", "visible hidden"),
        # All-visible is the initial value: it
        # clips nothing and rides as none, as
        # initial and unset do.
        ("visível", ""),
        ("ambos", ""),
        ("inicial", ""),
        ("desfeito", ""),
    ]


def test_cascade_specificity_source_order_and_important():
    book = linked(
        '<p class="x" style="overflow: visible">um</p>'
        '<p class="y" style="overflow: visible">dois</p>'
        '<p class="y" style="overflow: visible '
        '!important">três</p>'
        '<p id="z" class="x">quatro</p>'
        '<p class="late">cinco</p>'
        '<p class="early">seis</p>'
        '<p style="overflow: hidden; '
        'overflow: visible">sete</p>'
        '<p style="overflow: hidden; '
        'overflow: bogus">oito</p>'
        '<p style="overflow: hidden; '
        'overflow: none">nove</p>',
        ".x { overflow: hidden; }"
        ".y { overflow: auto !important; }"
        "#z { overflow: visible; }"
        ".late { overflow: visible; }"
        ".late { overflow: hidden; }"
        ".early { overflow: hidden; }"
        ".early { overflow: visible; }")
    assert overflows(book.chapters[0].blocks) == [
        # A stated visible overrides the stylesheet
        # overflow.
        ("um", ""),
        # A stylesheet !important beats a normal
        # inline visible; an inline !important beats
        # everything.
        ("dois", "auto"),
        ("três", ""),
        # An id rule beats a class rule.
        ("quatro", ""),
        # Equal specificity: the later rule in
        # source order wins, reset included.
        ("cinco", "hidden"),
        ("seis", ""),
        # Within one block the last valid statement
        # wins; an unread one states nothing and the
        # earlier overflow stands. A stated none
        # is not a value of this property, so it
        # states nothing the same way.
        ("sete", ""),
        ("oito", "hidden"),
        ("nove", "hidden"),
    ]


def test_resets_and_inherit():
    found = blocks(
        '<div style="overflow: hidden">'
        '<p style="overflow: inherit">herda</p>'
        '<p style="overflow: initial">reinicia</p>'
        '<p style="overflow: unset">desfaz</p>'
        '<p style="overflow: visible">visível</p>'
        "</div>"
        '<p style="overflow: inherit">sem pai</p>')
    assert overflows(found) == [
        # The overflow is carried at block level,
        # as the isolation is: inherit takes the
        # container's stamped overflow, and a
        # stated reset removes only the block's own
        # overflow, not the container's.
        ("herda", "hidden"),
        ("reinicia", "hidden"),
        ("desfaz", "hidden"),
        ("visível", "hidden"),
        ("sem pai", ""),
    ]


def test_container_overflow_stamps_inner_blocks():
    book = linked(
        '<div class="note"><p>dentro um</p>'
        '<p style="overflow: auto">próprio</p>'
        '<div style="overflow: clip">'
        "<p>aninhado</p></div></div>"
        "<p>fora</p>",
        ".note { overflow: hidden; }")
    assert overflows(book.chapters[0].blocks) == [
        # A container's overflow is stamped on
        # each block inside it, the nearest stated
        # overflow winning whole where containers
        # nest, and a block's own over its
        # container's, as with the isolation.
        ("dentro um", "hidden"),
        ("próprio", "auto"),
        ("aninhado", "clip"),
        ("fora", ""),
    ]


def test_list_items_carry_the_list_overflow():
    book = linked(
        '<ul class="note"><li>item um</li>'
        '<li style="overflow: auto">item dois</li>'
        "</ul><p>fora</p>",
        ".note { overflow: hidden; }")
    found = book.chapters[0].blocks
    assert [(block.kind, str(block), block.overflow)
            for block in found] == [
        ("li", "item um", "hidden"),
        ("li", "item dois", "auto"),
        ("p", "fora", ""),
    ]


def test_details_and_figure_inner_blocks():
    found = blocks(
        '<details style="overflow: hidden">'
        "<summary>rótulo</summary><p>dentro</p>"
        "</details>"
        '<figure style="overflow: auto">'
        "<figcaption>legenda</figcaption></figure>")
    inner = []
    for block in found:
        for group in (getattr(block, "summary_blocks", []),
                      getattr(block, "blocks", []),
                      getattr(block, "ordered_blocks", [])):
            inner.extend(
                (str(part), part.overflow)
                for part in group
                if isinstance(part, EpubParagraph))
    assert inner == [
        ("rótulo", "hidden"),
        ("dentro", "hidden"),
        ("legenda", "auto"),
    ]


def test_hostile_and_unread_values_state_nothing():
    found = blocks(
        '<p style="overflow: none">nenhum</p>'
        '<p style="overflow: hidden auto scroll">'
        "três palavras</p>"
        '<p style="overflow: hidden, auto">'
        "vírgula</p>"
        '<p style="overflow: url(#b)">referência</p>'
        '<p style="overflow: var(--a)">variável</p>'
        '<p style="overflow: calc(hidden)">'
        "calculado</p>"
        '<p style="-webkit-overflow: hidden">'
        "prefixo</p>"
        '<p style="overflow-x: hidden">eixo x</p>'
        '<p style="overflow-y: auto">eixo y</p>'
        '<p style="overflow: ">vazio</p>'
        '<p style="overflow: bogus">desconhecido</p>'
        '<p>antes <span style="overflow: hidden">'
        "meio</span> depois</p>"
        '<p>antes <img src="x.png" alt="figura" '
        'style="overflow: hidden"/> depois</p>'
        '<table style="overflow: hidden"><tr>'
        '<td style="overflow: hidden">célula</td>'
        "</tr></table>")
    assert overflows(found) == [
        ("nenhum", ""),
        # More than two keywords, or one invalid
        # component, invalidates the whole
        # declaration, as in CSS.
        ("três palavras", ""),
        ("vírgula", ""),
        ("referência", ""),
        ("variável", ""),
        ("calculado", ""),
        ("prefixo", ""),
        # The overflow-x/overflow-y longhands state
        # their one axis, the other keeping its
        # initial visible.
        ("eixo x", "hidden visible"),
        ("eixo y", "visible auto"),
        ("vazio", ""),
        ("desconhecido", ""),
        # An overflow on an inline element alone,
        # an image, a table, or a cell is not read:
        # the overflow rides at block level, as
        # the isolation does.
        ("antes meio depois", ""),
        ("antes", ""),
        ("depois", ""),
        ("célula", ""),
    ]


def test_page_frame_is_not_read():
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'style="overflow: hidden"><head>'
        "<title>Capítulo</title></head>"
        '<body style="overflow: hidden">'
        "<p>prosa</p>"
        '<p style="overflow: hidden">quadro</p>'
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", xhtml)]))
    assert overflows(book.chapters[0].blocks) == [
        # The page's own frame is the reader's to
        # choose.
        ("prosa", ""),
        ("quadro", "hidden"),
    ]


def test_reader_revalidates_a_forged_block_value():
    assert normalize_overflow("hidden") == "hidden"
    assert normalize_overflow(" HIDDEN AUTO ") == (
        "hidden auto")
    assert normalize_overflow("auto auto") == "auto"
    assert normalize_overflow(
        "visible hidden") == "visible hidden"
    assert normalize_overflow("visible") == ""
    assert normalize_overflow("visible visible") == ""
    assert normalize_overflow("none") == ""
    assert normalize_overflow("initial") == ""
    assert normalize_overflow("unset") == ""
    assert normalize_overflow("inherit") == ""
    assert normalize_overflow(
        "hidden auto scroll") == ""
    assert normalize_overflow("url(x)") == ""
    assert normalize_overflow(
        "hidden; background:url(x)") == ""
    assert normalize_overflow(None) == ""
    assert _overflow_declarations(
        EpubParagraph("x", overflow="hidden auto")) == [
            "overflow:hidden auto"]
    assert _overflow_declarations(
        EpubParagraph("x")) == []
    # A hand-built block carrying hostile text can
    # only ever produce the canonical keywords.
    forged = SimpleNamespace(
        overflow="hidden; } body { display:none")
    assert _overflow_declarations(forged) == []
    forged = SimpleNamespace(overflow="HIDDEN AUTO")
    assert _overflow_declarations(forged) == [
        "overflow:hidden auto"]
    # The print stylesheet still resets every
    # overflow, so the emitted declaration never
    # reaches paper and clipped text prints.
    print_block = _STYLE.split("@media print{", 1)[1]
    assert "overflow:visible!important" in print_block


def test_plain_text_and_search_are_unchanged():
    found = blocks(
        '<p style="overflow: hidden">'
        "palavra procurada</p>")
    assert [str(block) for block in found] == [
        "palavra procurada"]
    assert found[0].overflow == "hidden"


def test_html_fallback_reads_overflow_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        "<style>.note { overflow: hidden; }"
        "</style>"
        "</head><body>"
        '<p class="note">quadro solto'
        '<div style="overflow:clip"><p>dentro'
        '<p style="overflow:auto">próprio</div>'
        '<div style="overflow:hidden">'
        '<ul style="overflow:scroll">'
        "<li>item aninhado</ul></div>"
        '<ul style="overflow:auto">'
        "<li>item solto"
        "<li>outro item</ul>"
        "<p>fora</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block), block.overflow)
            for block in book.chapters[0].blocks] == [
        ("p", "quadro solto", "hidden"),
        ("p", "dentro", "clip"),
        ("p", "próprio", "auto"),
        # The list inside the container is the
        # nearer stated overflow, so it wins over
        # the div's.
        ("li", "item aninhado", "scroll"),
        ("li", "item solto", "auto"),
        ("li", "outro item", "auto"),
        ("p", "fora", ""),
    ]
