"""EPUB CSS filter: the treatment a book sets a
passage apart with (``.facsimile { filter:
sepia(0.6); }``, the grayscale of a quoted document,
the soft blur of a dream passage) used to flatten
to the reader's plain words; the shadows rode, the
filter did not. The reader now reads ``filter``
from inline styles and the chapter's stylesheets
under the same cascade as the shadows, one to
three functions each reduced to a bounded canonical
form (``blur`` clamped to 0-0.5em, ``brightness``/
``contrast``/``saturate`` to 0-2,
``grayscale``/``sepia``/``invert``/``opacity`` to
0-1, ``hue-rotate`` to ±360deg, a percentage
re-emitted as the number it means), and no CSS text
reaches the page. The reference and shadow
functions are not read: ``drop-shadow()``,
``url()``, and any other function invalidate the
whole declaration, as one invalid component does
in CSS. In a browser the property does not inherit
and applies to inline elements and images too;
this reader carries it at block level all the
same, as it carries the shadows — a container's
filter is stamped on each text block inside it,
the nearest stated filter winning whole, a block's
own over its container's, and a filter stated on
an inline element or an image alone is not read. A
stated ``none``, ``initial``, or ``unset`` resets
the filter away, winning its cascade; ``inherit``
takes the enclosing container's filter where that
is stamped, and neither undoes a filtered
container. A negative amount where CSS forbids
one, a unitless blur, a functional or
viewport-unit argument, a fourth function, and a
filter on the page frame, an inline element, a
table, or a cell state nothing, the plain text and
search never see it, and the print stylesheet's
reset still wins over the emitted declaration.
"""

from types import SimpleNamespace

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import (
    EpubParagraph, normalize_filter)
from cypherlibrary.reader import (
    _STYLE, _block_html, _filter_declarations,
    _segments_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def filters(found):
    return [(str(block), block.filter)
            for block in found]


def test_inline_and_stylesheet_filter_ages_the_words():
    book = linked(
        '<p class="facsimile">documento</p>'
        '<p style="filter: blur(4px)">sonho</p>'
        "<p>prosa comum</p>",
        ".facsimile { filter: sepia(0.6); }")
    found = book.chapters[0].blocks
    assert filters(found) == [
        ("documento", "sepia(0.6)"),
        # Pixels convert as the sibling lengths do.
        ("sonho", "blur(0.25em)"),
        ("prosa comum", ""),
    ]
    html = _block_html(found[0], _segments_html(found[0].segments))
    assert html == (
        '<p style="filter:sepia(0.6)">documento</p>')
    # The book's stated filter never reaches the
    # page as written beyond its canonical form.
    assert "4px" not in html


def test_amounts_percentages_and_clamping():
    found = blocks(
        '<p style="filter: brightness(150%)">clara</p>'
        '<p style="filter: contrast(0.5) '
        'saturate(200%)">viva</p>'
        '<p style="filter: grayscale(100%) '
        'opacity(50%)">apagada</p>'
        '<p style="filter: invert(1)">negativa</p>'
        '<p style="filter: brightness(99) '
        'grayscale(99) blur(99em)">limitada</p>'
        '<p style="filter: brightness(1)">invisível</p>'
        '<p style="filter: blur(0em) '
        'brightness(2)">brilho</p>')
    assert filters(found) == [
        # A percentage is re-emitted as the number
        # it means.
        ("clara", "brightness(1.5)"),
        ("viva", "contrast(0.5) saturate(2)"),
        ("apagada", "grayscale(1) opacity(0.5)"),
        ("negativa", "invert(1)"),
        # Each amount clamps to its own bound.
        ("limitada",
         "brightness(2) grayscale(1) blur(0.5em)"),
        # An all-identity filter changes nothing and
        # rides as none, as an all-zero shadow does.
        ("invisível", ""),
        # An identity function beside a real one
        # keeps its stated place.
        ("brilho", "blur(0em) brightness(2)"),
    ]


def test_hue_rotate_degrees_only():
    found = blocks(
        '<p style="filter: hue-rotate(90deg)">giro</p>'
        '<p style="filter: hue-rotate(-30deg)">'
        "volta</p>"
        '<p style="filter: hue-rotate(720deg)">'
        "limitado</p>"
        '<p style="filter: hue-rotate(1turn)">'
        "volta inteira</p>"
        '<p style="filter: hue-rotate(90)">'
        "sem unidade</p>"
        '<p style="filter: hue-rotate(1.5rad)">'
        "radiano</p>")
    assert filters(found) == [
        ("giro", "hue-rotate(90deg)"),
        ("volta", "hue-rotate(-30deg)"),
        # A rotation clamps to a full circle.
        ("limitado", "hue-rotate(360deg)"),
        # Only degrees are read.
        ("volta inteira", ""),
        ("sem unidade", ""),
        ("radiano", ""),
    ]


def test_multiple_functions_up_to_three():
    found = blocks(
        '<p style="filter: sepia(0.5) blur(0.1em)">'
        "duas</p>"
        '<p style="filter: sepia(0.5) blur(0.1em) '
        'contrast(1.2)">três</p>'
        '<p style="filter: sepia(0.5) blur(0.1em) '
        'contrast(1.2) saturate(2)">quatro</p>')
    assert filters(found) == [
        ("duas", "sepia(0.5) blur(0.1em)"),
        ("três", "sepia(0.5) blur(0.1em) contrast(1.2)"),
        # A fourth function refuses the whole
        # declaration, as one invalid component does.
        ("quatro", ""),
    ]


def test_cascade_specificity_and_important():
    book = linked(
        '<p class="x" style="filter: none">um</p>'
        '<p class="y" style="filter: none">dois</p>'
        '<p class="y" style="filter: none '
        '!important">três</p>'
        '<p id="z" class="x">quatro</p>'
        '<p style="filter: sepia(1); '
        'filter: grayscale(1)">cinco</p>'
        '<p style="filter: sepia(1); '
        'filter: bogus">seis</p>',
        ".x { filter: sepia(1); }"
        ".y { filter: sepia(1) !important; }"
        "#z { filter: grayscale(1); }")
    assert filters(book.chapters[0].blocks) == [
        # A stated none overrides the stylesheet
        # filter.
        ("um", ""),
        # A stylesheet !important beats a normal
        # inline none; an inline !important beats
        # everything.
        ("dois", "sepia(1)"),
        ("três", ""),
        # An id rule beats a class rule.
        ("quatro", "grayscale(1)"),
        # Within one block the last valid statement
        # wins; an unread one states nothing and the
        # earlier filter stands.
        ("cinco", "grayscale(1)"),
        ("seis", "sepia(1)"),
    ]


def test_resets_and_inherit():
    found = blocks(
        '<div style="filter: sepia(1)">'
        '<p style="filter: inherit">herda</p>'
        '<p style="filter: initial">reinicia</p>'
        '<p style="filter: unset">desfaz</p>'
        '<p style="filter: none">nenhum</p></div>'
        '<p style="filter: inherit">sem pai</p>'
        '<p class="x" style="filter: initial">'
        "reinicia folha</p>")
    assert filters(found) == [
        # The filter is carried at block level, as
        # the shadows are: inherit takes the
        # container's stamped filter, and a stated
        # reset removes only the block's own filter,
        # not the container's.
        ("herda", "sepia(1)"),
        ("reinicia", "sepia(1)"),
        ("desfaz", "sepia(1)"),
        ("nenhum", "sepia(1)"),
        ("sem pai", ""),
        ("reinicia folha", ""),
    ]


def test_container_filter_nearest_stated_wins():
    book = linked(
        '<div class="old"><p>dentro um</p>'
        '<p style="filter: blur(0.1em)">próprio</p>'
        '<div style="filter: grayscale(1)">'
        "<p>aninhado</p></div></div>"
        "<p>fora</p>",
        ".old { filter: sepia(0.6); }")
    assert filters(book.chapters[0].blocks) == [
        # A container's filter is stamped on each
        # block inside it.
        ("dentro um", "sepia(0.6)"),
        # The nearest stated filter wins whole, as
        # with the shadows.
        ("próprio", "blur(0.1em)"),
        ("aninhado", "grayscale(1)"),
        ("fora", ""),
    ]


def test_list_items_carry_the_list_filter():
    book = linked(
        '<ul class="old"><li>item um</li>'
        '<li style="filter: blur(0.1em)">'
        "item dois</li>"
        "</ul><p>fora</p>",
        ".old { filter: sepia(1); }")
    found = book.chapters[0].blocks
    assert [(block.kind, str(block), block.filter)
            for block in found] == [
        ("li", "item um", "sepia(1)"),
        ("li", "item dois", "blur(0.1em)"),
        ("p", "fora", ""),
    ]


def test_details_and_figure_inner_blocks():
    found = blocks(
        '<details style="filter: sepia(1)">'
        "<summary>rótulo</summary><p>dentro</p></details>"
        '<figure style="filter: grayscale(1)">'
        "<figcaption>legenda</figcaption></figure>")
    inner = []
    for block in found:
        for group in (getattr(block, "summary_blocks", []),
                      getattr(block, "blocks", []),
                      getattr(block, "ordered_blocks", [])):
            inner.extend(
                (str(part), part.filter)
                for part in group
                if isinstance(part, EpubParagraph))
    assert inner == [
        ("rótulo", "sepia(1)"),
        ("dentro", "sepia(1)"),
        ("legenda", "grayscale(1)"),
    ]


def test_drop_shadow_and_url_are_not_read():
    found = blocks(
        '<p style="filter: drop-shadow(1em 1em)">'
        "sombra</p>"
        '<p style="filter: sepia(0.5) '
        'drop-shadow(1em 1em red)">sombra depois</p>'
        '<p style="filter: url(#filtro)">referência</p>'
        '<p style="filter: url(filtro.svg)">arquivo</p>')
    assert filters(found) == [
        # The reference and shadow functions are not
        # read — the shadows ride as box-shadow and
        # text-shadow, and a filter definition is
        # never fetched or followed — and either one
        # invalidates the whole declaration.
        ("sombra", ""),
        ("sombra depois", ""),
        ("referência", ""),
        ("arquivo", ""),
    ]


def test_hostile_and_unread_values_state_nothing():
    found = blocks(
        '<p style="filter: blur(-1em)">desfoque '
        "negativo</p>"
        '<p style="filter: brightness(-1)">'
        "brilho negativo</p>"
        '<p style="filter: grayscale(-50%)">'
        "cinza negativo</p>"
        '<p style="filter: blur(8)">sem unidade</p>'
        '<p style="filter: blur(10%)">percentual</p>'
        '<p style="filter: brightness(calc(2))">'
        "calculado</p>"
        '<p style="filter: sepia(var(--s))">'
        "variável</p>"
        '<p style="filter: blur(10vw)">janela</p>'
        '<p style="-webkit-filter: sepia(1)">'
        "prefixo</p>"
        '<p style="filter: sepia()">vazio</p>'
        '<p style="filter: sepia(0.5), blur(1em)">'
        "vírgula</p>"
        '<p style="filter: bogus(1)">desconhecida</p>'
        '<p>antes <span style="filter: sepia(1)">'
        "meio</span> depois</p>"
        '<table style="filter: sepia(1)"><tr>'
        '<td style="filter: sepia(1)">célula</td>'
        "</tr></table>")
    assert filters(found) == [
        ("desfoque negativo", ""),
        ("brilho negativo", ""),
        ("cinza negativo", ""),
        ("sem unidade", ""),
        ("percentual", ""),
        ("calculado", ""),
        ("variável", ""),
        ("janela", ""),
        ("prefixo", ""),
        ("vazio", ""),
        ("vírgula", ""),
        # One invalid component invalidates the
        # whole declaration, as in CSS.
        ("desconhecida", ""),
        # A filter on an inline element alone, a
        # table, or a cell is not read: the filter
        # rides at block level, as the shadows do.
        ("antes meio depois", ""),
        ("célula", ""),
    ]


def test_page_frame_is_not_read():
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'style="filter: sepia(1)"><head>'
        "<title>Capítulo</title></head>"
        '<body style="filter: grayscale(1)"><p>prosa</p>'
        '<p style="filter: blur(0.1em)">quadro</p>'
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", xhtml)]))
    assert filters(book.chapters[0].blocks) == [
        # The page's own frame is the reader's to
        # choose.
        ("prosa", ""),
        ("quadro", "blur(0.1em)"),
    ]


def test_reader_revalidates_a_forged_block_value():
    assert normalize_filter("blur(4px)") == "blur(0.25em)"
    assert normalize_filter("brightness(150%)") == \
        "brightness(1.5)"
    assert normalize_filter("none") == ""
    assert normalize_filter("initial") == ""
    assert normalize_filter("inherit") == ""
    assert normalize_filter("drop-shadow(1em 1em)") == ""
    assert normalize_filter("url(x)") == ""
    assert normalize_filter(
        "sepia(1); background:url(x)") == ""
    assert _filter_declarations(
        EpubParagraph("x", filter="sepia(0.6)")) == [
            "filter:sepia(0.6)"]
    assert _filter_declarations(EpubParagraph("x")) == []
    # A hand-built block carrying hostile text can
    # only ever produce a bounded canonical
    # declaration.
    forged = SimpleNamespace(
        filter="sepia(1); } body { display:none")
    assert _filter_declarations(forged) == []
    forged = SimpleNamespace(filter="blur(99em)")
    assert _filter_declarations(forged) == [
        "filter:blur(0.5em)"]
    # The print stylesheet still resets every
    # filter, so the emitted declaration never
    # reaches paper.
    print_block = _STYLE.split("@media print{", 1)[1]
    assert "filter:none!important" in print_block


def test_plain_text_and_search_are_unchanged():
    found = blocks(
        '<p style="filter: sepia(1)">'
        "palavra procurada</p>")
    assert [str(block) for block in found] == [
        "palavra procurada"]
    assert found[0].filter == "sepia(1)"


def test_html_fallback_reads_filter_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        "<style>.old { filter: sepia(0.6); }</style>"
        "</head><body>"
        '<p class="old">quadro solto'
        '<div style="filter:blur(0.1em)"><p>dentro'
        '<p style="filter:grayscale(1)">'
        "próprio</div>"
        '<div style="filter:invert(1)">'
        '<ul style="filter:sepia(1)">'
        "<li>item aninhado</ul></div>"
        '<ul style="filter:blur(0.2em)">'
        "<li>item solto"
        "<li>outro item</ul>"
        "<p>fora</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block), block.filter)
            for block in book.chapters[0].blocks] == [
        ("p", "quadro solto", "sepia(0.6)"),
        ("p", "dentro", "blur(0.1em)"),
        ("p", "próprio", "grayscale(1)"),
        # The list inside the container is the
        # nearer stated filter, so it wins over the
        # div's.
        ("li", "item aninhado", "sepia(1)"),
        ("li", "item solto", "blur(0.2em)"),
        ("li", "outro item", "blur(0.2em)"),
        ("p", "fora", ""),
    ]
