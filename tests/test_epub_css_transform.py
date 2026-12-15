"""EPUB CSS transform: the stance a book sets a
passage apart with (``.note { transform:
rotate(-2deg); }``, the slight scale of a display
passage, the nudge that sets an aside off the
column's line) used to flatten to the reader's
plain column; the filter rode, the transform did
not. The reader now reads ``transform`` from
inline styles and the chapter's stylesheets under
the same cascade as the filter, one to three flat
functions each reduced to a bounded canonical form
(``rotate`` clamped to ±45deg, ``scale`` to
0.5-2 with a stated equal pair re-emitted as the
one factor it means, ``translate`` to ±2em in
em-converted lengths), and no CSS text reaches the
page. The rest of the family is not read:
``matrix()``, ``skew()``, ``perspective()``, the
three-dimensional functions, ``url()``, ``var()``,
``calc()``, and any other function invalidate the
whole declaration, as one invalid component does
in CSS. In a browser the property does not
inherit and applies to inline elements and images
too; this reader carries it at block level all
the same, as it carries the filter — a container's
transform is stamped on each text block inside
it, the nearest stated transform winning whole, a
block's own over its container's, and a transform
stated on an inline element or an image alone is
not read. A stated ``none``, ``initial``, or
``unset`` resets the transform away, winning its
cascade; ``inherit`` takes the enclosing
container's transform where that is stamped, and
neither undoes a transformed container. A
non-degree angle, a percentage scale or length, a
unitless nonzero length, a functional or
viewport-unit argument, a fourth function, and a
transform on the page frame, an inline element,
an image, a table, or a cell state nothing, the
plain text and search never see it, and the print
stylesheet's reset still wins over the emitted
declaration.
"""

from types import SimpleNamespace

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import (
    EpubParagraph, normalize_transform)
from cypherlibrary.reader import (
    _STYLE, _block_html, _segments_html,
    _transform_declarations)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def transforms(found):
    return [(str(block), block.transform)
            for block in found]


def test_inline_and_stylesheet_transform_tilts_the_words():
    book = linked(
        '<p class="note">nota inclinada</p>'
        '<p style="transform: scale(1.1)">destaque</p>'
        "<p>prosa comum</p>",
        ".note { transform: rotate(-2deg); }")
    found = book.chapters[0].blocks
    assert transforms(found) == [
        ("nota inclinada", "rotate(-2deg)"),
        ("destaque", "scale(1.1)"),
        ("prosa comum", ""),
    ]
    html = _block_html(found[0], _segments_html(found[0].segments))
    assert html == (
        '<p style="transform:rotate(-2deg)">'
        "nota inclinada</p>")


def test_amounts_and_clamping():
    found = blocks(
        '<p style="transform: rotate(90deg)">giro</p>'
        '<p style="transform: rotate(-90deg)">'
        "volta</p>"
        '<p style="transform: scale(99)">enorme</p>'
        '<p style="transform: scale(0.1)">mínima</p>'
        '<p style="transform: scale(-1)">espelho</p>'
        '<p style="transform: '
        'translate(99em, -99em)">longe</p>'
        '<p style="transform: rotate(0deg)">reta</p>'
        '<p style="transform: scale(1)">igual</p>'
        '<p style="transform: '
        'translate(0, 0em)">parada</p>'
        '<p style="transform: rotate(0deg) '
        'scale(1.5)">meio</p>')
    assert transforms(found) == [
        # Each amount clamps to its own bound, so no
        # book can swing, blow up, or throw the
        # reader's column.
        ("giro", "rotate(45deg)"),
        ("volta", "rotate(-45deg)"),
        ("enorme", "scale(2)"),
        ("mínima", "scale(0.5)"),
        # A flip stated as a negative scale clamps
        # into the bound; the mirror is not read.
        ("espelho", "scale(0.5)"),
        ("longe", "translate(2em, -2em)"),
        # An all-identity transform changes nothing
        # and rides as none, as an all-identity
        # filter does.
        ("reta", ""),
        ("igual", ""),
        ("parada", ""),
        # An identity function beside a real one
        # keeps its stated place.
        ("meio", "rotate(0deg) scale(1.5)"),
    ]


def test_scale_two_axis_and_translate_lengths():
    found = blocks(
        '<p style="transform: scale(1.2, 0.8)">'
        "dois eixos</p>"
        '<p style="transform: scale(1.2, 1.2)">'
        "eixos iguais</p>"
        '<p style="transform: scale(1, 2)">'
        "só altura</p>"
        '<p style="transform: translate(16px, -8px)">'
        "pixels</p>"
        '<p style="transform: translate(0.5em)">'
        "só horizontal</p>"
        '<p style="transform: translate(1em,0)">'
        "zero solto</p>")
    assert transforms(found) == [
        ("dois eixos", "scale(1.2, 0.8)"),
        # A stated pair of equal factors is
        # re-emitted as the one factor it means.
        ("eixos iguais", "scale(1.2)"),
        ("só altura", "scale(1, 2)"),
        # Pixels convert as the sibling lengths do.
        ("pixels", "translate(1em, -0.5em)"),
        ("só horizontal", "translate(0.5em)"),
        ("zero solto", "translate(1em, 0em)"),
    ]


def test_multiple_functions_up_to_three():
    found = blocks(
        '<p style="transform: translate(0.5em, 0) '
        'rotate(-2deg)">duas</p>'
        '<p style="transform: translate(0.5em, 0) '
        'rotate(-2deg) scale(1.1)">três</p>'
        '<p style="transform: translate(0.5em, 0) '
        'rotate(-2deg) scale(1.1) '
        'rotate(1deg)">quatro</p>')
    assert transforms(found) == [
        ("duas", "translate(0.5em, 0em) rotate(-2deg)"),
        ("três",
         "translate(0.5em, 0em) rotate(-2deg) "
         "scale(1.1)"),
        # A fourth function refuses the whole
        # declaration, as one invalid component does.
        ("quatro", ""),
    ]


def test_cascade_specificity_and_important():
    book = linked(
        '<p class="x" style="transform: none">um</p>'
        '<p class="y" style="transform: none">dois</p>'
        '<p class="y" style="transform: none '
        '!important">três</p>'
        '<p id="z" class="x">quatro</p>'
        '<p style="transform: rotate(2deg); '
        'transform: scale(1.5)">cinco</p>'
        '<p style="transform: rotate(2deg); '
        'transform: bogus">seis</p>',
        ".x { transform: rotate(2deg); }"
        ".y { transform: rotate(2deg) !important; }"
        "#z { transform: scale(1.5); }")
    assert transforms(book.chapters[0].blocks) == [
        # A stated none overrides the stylesheet
        # transform.
        ("um", ""),
        # A stylesheet !important beats a normal
        # inline none; an inline !important beats
        # everything.
        ("dois", "rotate(2deg)"),
        ("três", ""),
        # An id rule beats a class rule.
        ("quatro", "scale(1.5)"),
        # Within one block the last valid statement
        # wins; an unread one states nothing and the
        # earlier transform stands.
        ("cinco", "scale(1.5)"),
        ("seis", "rotate(2deg)"),
    ]


def test_resets_and_inherit():
    found = blocks(
        '<div style="transform: rotate(-2deg)">'
        '<p style="transform: inherit">herda</p>'
        '<p style="transform: initial">reinicia</p>'
        '<p style="transform: unset">desfaz</p>'
        '<p style="transform: none">nenhum</p></div>'
        '<p style="transform: inherit">sem pai</p>'
        '<p class="x" style="transform: initial">'
        "reinicia folha</p>")
    assert transforms(found) == [
        # The transform is carried at block level,
        # as the filter is: inherit takes the
        # container's stamped transform, and a
        # stated reset removes only the block's own
        # transform, not the container's.
        ("herda", "rotate(-2deg)"),
        ("reinicia", "rotate(-2deg)"),
        ("desfaz", "rotate(-2deg)"),
        ("nenhum", "rotate(-2deg)"),
        ("sem pai", ""),
        ("reinicia folha", ""),
    ]


def test_container_transform_nearest_stated_wins():
    book = linked(
        '<div class="note"><p>dentro um</p>'
        '<p style="transform: scale(1.1)">próprio</p>'
        '<div style="transform: rotate(3deg)">'
        "<p>aninhado</p></div></div>"
        "<p>fora</p>",
        ".note { transform: rotate(-2deg); }")
    assert transforms(book.chapters[0].blocks) == [
        # A container's transform is stamped on each
        # block inside it.
        ("dentro um", "rotate(-2deg)"),
        # The nearest stated transform wins whole,
        # as with the filter.
        ("próprio", "scale(1.1)"),
        ("aninhado", "rotate(3deg)"),
        ("fora", ""),
    ]


def test_list_items_carry_the_list_transform():
    book = linked(
        '<ul class="note"><li>item um</li>'
        '<li style="transform: scale(1.1)">'
        "item dois</li>"
        "</ul><p>fora</p>",
        ".note { transform: rotate(-2deg); }")
    found = book.chapters[0].blocks
    assert [(block.kind, str(block), block.transform)
            for block in found] == [
        ("li", "item um", "rotate(-2deg)"),
        ("li", "item dois", "scale(1.1)"),
        ("p", "fora", ""),
    ]


def test_details_and_figure_inner_blocks():
    found = blocks(
        '<details style="transform: rotate(-2deg)">'
        "<summary>rótulo</summary><p>dentro</p></details>"
        '<figure style="transform: scale(1.1)">'
        "<figcaption>legenda</figcaption></figure>")
    inner = []
    for block in found:
        for group in (getattr(block, "summary_blocks", []),
                      getattr(block, "blocks", []),
                      getattr(block, "ordered_blocks", [])):
            inner.extend(
                (str(part), part.transform)
                for part in group
                if isinstance(part, EpubParagraph))
    assert inner == [
        ("rótulo", "rotate(-2deg)"),
        ("dentro", "rotate(-2deg)"),
        ("legenda", "scale(1.1)"),
    ]


def test_matrix_skew_and_3d_are_not_read():
    found = blocks(
        '<p style="transform: '
        'matrix(1, 0, 0, 1, 0, 0)">matriz</p>'
        '<p style="transform: rotate(-2deg) '
        'skewX(10deg)">inclina depois</p>'
        '<p style="transform: perspective(10em)">'
        "perspectiva</p>"
        '<p style="transform: rotateX(30deg)">'
        "eixo x</p>"
        '<p style="transform: rotateY(30deg)">'
        "eixo y</p>"
        '<p style="transform: translateZ(1em)">'
        "profundidade</p>"
        '<p style="transform: translate3d(1em, 0, 0)">'
        "três dimensões</p>")
    assert transforms(found) == [
        # Only the flat functions are read, and any
        # other function invalidates the whole
        # declaration.
        ("matriz", ""),
        ("inclina depois", ""),
        ("perspectiva", ""),
        ("eixo x", ""),
        ("eixo y", ""),
        ("profundidade", ""),
        ("três dimensões", ""),
    ]


def test_hostile_and_unread_values_state_nothing():
    found = blocks(
        '<p style="transform: rotate(0.5turn)">'
        "volta</p>"
        '<p style="transform: rotate(1rad)">'
        "radiano</p>"
        '<p style="transform: rotate(30)">'
        "sem unidade</p>"
        '<p style="transform: scale(150%)">'
        "percentual</p>"
        '<p style="transform: '
        'translate(10%, 0)">percentual lado</p>'
        '<p style="transform: translate(8, 0)">'
        "comprimento solto</p>"
        '<p style="transform: '
        'translate(calc(1em), 0)">calculado</p>'
        '<p style="transform: rotate(var(--a))">'
        "variável</p>"
        '<p style="transform: url(#t)">referência</p>'
        '<p style="transform: translate(10vw, 0)">'
        "janela</p>"
        '<p style="-webkit-transform: '
        'rotate(2deg)">prefixo</p>'
        '<p style="transform: rotate()">vazio</p>'
        '<p style="transform: scale(1.2 0.8)">'
        "sem vírgula</p>"
        '<p style="transform: bogus(1)">'
        "desconhecida</p>"
        '<p>antes <span style="transform: '
        'rotate(2deg)">meio</span> depois</p>'
        '<p>antes <img src="x.png" alt="figura" '
        'style="transform: rotate(2deg)"/> depois</p>'
        '<table style="transform: rotate(2deg)"><tr>'
        '<td style="transform: rotate(2deg)">'
        "célula</td>"
        "</tr></table>")
    assert transforms(found) == [
        ("volta", ""),
        ("radiano", ""),
        ("sem unidade", ""),
        ("percentual", ""),
        ("percentual lado", ""),
        ("comprimento solto", ""),
        ("calculado", ""),
        ("variável", ""),
        ("referência", ""),
        ("janela", ""),
        ("prefixo", ""),
        ("vazio", ""),
        ("sem vírgula", ""),
        # One invalid component invalidates the
        # whole declaration, as in CSS.
        ("desconhecida", ""),
        # A transform on an inline element alone, an
        # image, a table, or a cell is not read: the
        # transform rides at block level, as the
        # filter does.
        ("antes meio depois", ""),
        ("antes", ""),
        ("depois", ""),
        ("célula", ""),
    ]


def test_page_frame_is_not_read():
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'style="transform: rotate(2deg)"><head>'
        "<title>Capítulo</title></head>"
        '<body style="transform: scale(1.5)"><p>prosa</p>'
        '<p style="transform: rotate(-2deg)">quadro</p>'
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", xhtml)]))
    assert transforms(book.chapters[0].blocks) == [
        # The page's own frame is the reader's to
        # choose.
        ("prosa", ""),
        ("quadro", "rotate(-2deg)"),
    ]


def test_reader_revalidates_a_forged_block_value():
    assert normalize_transform(
        "translate(16px, 0)") == "translate(1em, 0em)"
    assert normalize_transform("scale(1.2, 1.2)") == \
        "scale(1.2)"
    assert normalize_transform("none") == ""
    assert normalize_transform("initial") == ""
    assert normalize_transform("inherit") == ""
    assert normalize_transform(
        "matrix(1, 0, 0, 1, 0, 0)") == ""
    assert normalize_transform("url(x)") == ""
    assert normalize_transform(
        "rotate(2deg); background:url(x)") == ""
    assert _transform_declarations(
        EpubParagraph(
            "x", transform="rotate(-2deg)")) == [
            "transform:rotate(-2deg)"]
    assert _transform_declarations(
        EpubParagraph("x")) == []
    # A hand-built block carrying hostile text can
    # only ever produce a bounded canonical
    # declaration.
    forged = SimpleNamespace(
        transform="rotate(2deg); } body { display:none")
    assert _transform_declarations(forged) == []
    forged = SimpleNamespace(transform="rotate(720deg)")
    assert _transform_declarations(forged) == [
        "transform:rotate(45deg)"]
    # The print stylesheet still resets every
    # transform, so the emitted declaration never
    # reaches paper.
    print_block = _STYLE.split("@media print{", 1)[1]
    assert "transform:none!important" in print_block


def test_plain_text_and_search_are_unchanged():
    found = blocks(
        '<p style="transform: rotate(-2deg)">'
        "palavra procurada</p>")
    assert [str(block) for block in found] == [
        "palavra procurada"]
    assert found[0].transform == "rotate(-2deg)"


def test_html_fallback_reads_transform_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        "<style>.note { transform: rotate(-2deg); }"
        "</style>"
        "</head><body>"
        '<p class="note">quadro solto'
        '<div style="transform:scale(1.1)"><p>dentro'
        '<p style="transform:rotate(3deg)">'
        "próprio</div>"
        '<div style="transform:rotate(5deg)">'
        '<ul style="transform:scale(1.2)">'
        "<li>item aninhado</ul></div>"
        '<ul style="transform:rotate(-3deg)">'
        "<li>item solto"
        "<li>outro item</ul>"
        "<p>fora</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block), block.transform)
            for block in book.chapters[0].blocks] == [
        ("p", "quadro solto", "rotate(-2deg)"),
        ("p", "dentro", "scale(1.1)"),
        ("p", "próprio", "rotate(3deg)"),
        # The list inside the container is the
        # nearer stated transform, so it wins over
        # the div's.
        ("li", "item aninhado", "scale(1.2)"),
        ("li", "item solto", "rotate(-3deg)"),
        ("li", "outro item", "rotate(-3deg)"),
        ("p", "fora", ""),
    ]
