"""EPUB CSS background-blend-mode: the blend a
book sets between a note box's layered
backgrounds (``.note { background-blend-mode:
multiply, screen; }``) used to flatten to the
reader's plain column; the blend mode rode, the
background blend mode did not. The reader now
reads ``background-blend-mode`` from inline styles
and the chapter's stylesheets under the same
cascade as the blend mode, reduced to one
canonical comma-separated list of one to three
keywords — the fifteen blending keywords, with
``normal`` allowed per layer — and no CSS text
reaches the page. An all-``normal`` list is the
initial, unblended value and rides as the reset
it is; ``none`` is not a value of this property
in CSS, so a stated ``none`` is an invalid
declaration that takes no part in the cascade,
and the newer compositing keywords, ``url()``,
``var()``, ``calc()``, an empty layer, a fourth
layer, and any other value likewise state
nothing — one invalid layer invalidates the
whole declaration. In a browser the property does
not inherit and applies to inline elements and
images too; this reader carries it at block level
all the same, as it carries the blend mode — a
container's background blend mode is stamped on
each text block inside it, the nearest stated
list winning whole, a block's own over its
container's, and a background blend mode stated
on an inline element or an image alone is not
read. A stated all-``normal`` list, ``initial``,
or ``unset`` resets the background blend mode
away, winning its cascade; ``inherit`` takes the
enclosing container's background blend mode
where that is stamped, and neither undoes a
blended container. The blend only shows where
the book also states layered backgrounds the
reader carries; a background blend mode on the
page frame, an inline element, an image, a table,
or a cell states nothing, the plain text and
search never see it, and the print stylesheet's
reset still wins over the emitted declaration.
"""

from types import SimpleNamespace

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import (
    EpubParagraph, normalize_background_blend_mode)
from cypherlibrary.reader import (
    _STYLE, _background_blend_mode_declarations,
    _block_html, _segments_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def blends(found):
    return [(str(block), block.background_blend_mode)
            for block in found]


def test_inline_and_stylesheet_background_blend_mode():
    book = linked(
        '<p class="note">nota sobreposta</p>'
        '<p style="background-blend-mode: screen">'
        "destaque</p>"
        "<p>prosa comum</p>",
        ".note { background-blend-mode: multiply, "
        "overlay; }")
    found = book.chapters[0].blocks
    assert blends(found) == [
        ("nota sobreposta", "multiply, overlay"),
        ("destaque", "screen"),
        ("prosa comum", ""),
    ]
    html = _block_html(found[0], _segments_html(found[0].segments))
    assert html == (
        '<p style="background-blend-mode:multiply, '
        'overlay">nota sobreposta</p>')


def test_list_canonicalization():
    found = blocks(
        '<p style="background-blend-mode: MULTIPLY,'
        'normal , Screen">camadas</p>'
        '<p style="background-blend-mode: overlay">'
        "uma</p>"
        '<p style="background-blend-mode: darken,'
        'lighten,color">três</p>'
        '<p style="background-blend-mode: normal, '
        'multiply">mista</p>')
    assert blends(found) == [
        # Keywords are case-insensitive in CSS and
        # ride lowercased, joined with a comma and
        # a space whatever spacing the book stated;
        # normal is allowed per layer beside blended
        # ones.
        ("camadas", "multiply, normal, screen"),
        ("uma", "overlay"),
        ("três", "darken, lighten, color"),
        ("mista", "normal, multiply"),
    ]


def test_every_blending_keyword_rides():
    keywords = [
        "multiply", "screen", "overlay", "darken",
        "lighten", "color-dodge", "color-burn",
        "hard-light", "soft-light", "difference",
        "exclusion", "hue", "saturation", "color",
        "luminosity"]
    body = "".join(
        f'<p style="background-blend-mode: {keyword}">'
        f"palavra {keyword}</p>"
        for keyword in keywords)
    body += (
        '<p style="background-blend-mode: normal">'
        "sem mistura</p>"
        '<p style="background-blend-mode: normal, '
        'normal">todas normais</p>')
    assert blends(blocks(body)) == [
        (f"palavra {keyword}", keyword)
        for keyword in keywords] + [
        # Normal on every layer is the initial,
        # unblended value: it changes nothing and
        # rides as none.
        ("sem mistura", ""),
        ("todas normais", ""),
    ]


def test_cascade_specificity_and_important():
    book = linked(
        '<p class="x" style="background-blend-mode: '
        'normal, normal">um</p>'
        '<p class="y" style="background-blend-mode: '
        'normal">dois</p>'
        '<p class="y" style="background-blend-mode: '
        'normal !important">três</p>'
        '<p id="z" class="x">quatro</p>'
        '<p style="background-blend-mode: multiply; '
        'background-blend-mode: screen, overlay">'
        "cinco</p>"
        '<p style="background-blend-mode: multiply; '
        'background-blend-mode: bogus">seis</p>'
        '<p style="background-blend-mode: multiply; '
        'background-blend-mode: none">sete</p>',
        ".x { background-blend-mode: multiply; }"
        ".y { background-blend-mode: multiply "
        "!important; }"
        "#z { background-blend-mode: screen; }")
    assert blends(book.chapters[0].blocks) == [
        # A stated all-normal list overrides the
        # stylesheet background blend mode.
        ("um", ""),
        # A stylesheet !important beats a normal
        # inline normal; an inline !important beats
        # everything.
        ("dois", "multiply"),
        ("três", ""),
        # An id rule beats a class rule.
        ("quatro", "screen"),
        # Within one block the last valid statement
        # wins; an unread one states nothing and the
        # earlier list stands. A stated none is not
        # a value of this property, so it states
        # nothing the same way.
        ("cinco", "screen, overlay"),
        ("seis", "multiply"),
        ("sete", "multiply"),
    ]


def test_resets_and_inherit():
    found = blocks(
        '<div style="background-blend-mode: multiply, '
        'screen">'
        '<p style="background-blend-mode: inherit">'
        "herda</p>"
        '<p style="background-blend-mode: initial">'
        "reinicia</p>"
        '<p style="background-blend-mode: unset">'
        "desfaz</p>"
        '<p style="background-blend-mode: normal, '
        'normal">nenhum</p>'
        "</div>"
        '<p style="background-blend-mode: inherit">'
        "sem pai</p>")
    assert blends(found) == [
        # The background blend mode is carried at
        # block level, as the blend mode is: inherit
        # takes the container's stamped list, and a
        # stated reset removes only the block's own
        # list, not the container's.
        ("herda", "multiply, screen"),
        ("reinicia", "multiply, screen"),
        ("desfaz", "multiply, screen"),
        ("nenhum", "multiply, screen"),
        ("sem pai", ""),
    ]


def test_container_nearest_stated_wins():
    book = linked(
        '<div class="note"><p>dentro um</p>'
        '<p style="background-blend-mode: screen">'
        "próprio</p>"
        '<div style="background-blend-mode: overlay, '
        'darken"><p>aninhado</p></div></div>'
        "<p>fora</p>",
        ".note { background-blend-mode: multiply; }")
    assert blends(book.chapters[0].blocks) == [
        # A container's background blend mode is
        # stamped on each block inside it.
        ("dentro um", "multiply"),
        # The nearest stated list wins whole, as
        # with the blend mode.
        ("próprio", "screen"),
        ("aninhado", "overlay, darken"),
        ("fora", ""),
    ]


def test_list_items_carry_the_list_blend_mode():
    book = linked(
        '<ul class="note"><li>item um</li>'
        '<li style="background-blend-mode: screen, '
        'normal">item dois</li>'
        "</ul><p>fora</p>",
        ".note { background-blend-mode: multiply; }")
    found = book.chapters[0].blocks
    assert [(block.kind, str(block),
             block.background_blend_mode)
            for block in found] == [
        ("li", "item um", "multiply"),
        ("li", "item dois", "screen, normal"),
        ("p", "fora", ""),
    ]


def test_details_and_figure_inner_blocks():
    found = blocks(
        '<details style="background-blend-mode: '
        'multiply"><summary>rótulo</summary>'
        "<p>dentro</p></details>"
        '<figure style="background-blend-mode: '
        'screen, overlay">'
        "<figcaption>legenda</figcaption></figure>")
    inner = []
    for block in found:
        for group in (getattr(block, "summary_blocks", []),
                      getattr(block, "blocks", []),
                      getattr(block, "ordered_blocks", [])):
            inner.extend(
                (str(part), part.background_blend_mode)
                for part in group
                if isinstance(part, EpubParagraph))
    assert inner == [
        ("rótulo", "multiply"),
        ("dentro", "multiply"),
        ("legenda", "screen, overlay"),
    ]


def test_hostile_and_unread_values_state_nothing():
    found = blocks(
        '<p style="background-blend-mode: none">'
        "nenhum</p>"
        '<p style="background-blend-mode: '
        'plus-lighter">soma clara</p>'
        '<p style="background-blend-mode: multiply, '
        'plus-lighter">camada inválida</p>'
        '<p style="background-blend-mode: multiply, '
        'screen, overlay, darken">quatro camadas</p>'
        '<p style="background-blend-mode: multiply,,'
        'screen">camada vazia</p>'
        '<p style="background-blend-mode: multiply,">'
        "vírgula final</p>"
        '<p style="background-blend-mode: url(#b)">'
        "referência</p>"
        '<p style="background-blend-mode: var(--a)">'
        "variável</p>"
        '<p style="background-blend-mode: '
        'calc(multiply)">calculado</p>'
        '<p style="background-blend-mode: multiply '
        'screen">sem vírgula</p>'
        '<p style="-webkit-background-blend-mode: '
        'multiply">prefixo</p>'
        '<p style="background-blend-mode: ">vazio</p>'
        '<p>antes <span style="background-blend-mode: '
        'multiply">meio</span> depois</p>'
        '<p>antes <img src="x.png" alt="figura" '
        'style="background-blend-mode: multiply"/> '
        "depois</p>"
        '<table style="background-blend-mode: '
        'multiply"><tr>'
        '<td style="background-blend-mode: multiply">'
        "célula</td></tr></table>")
    assert blends(found) == [
        ("nenhum", ""),
        # The newer compositing keywords are not
        # read, and one invalid layer invalidates
        # the whole declaration, as in CSS; more
        # than three layers and an empty layer state
        # nothing the same way.
        ("soma clara", ""),
        ("camada inválida", ""),
        ("quatro camadas", ""),
        ("camada vazia", ""),
        ("vírgula final", ""),
        ("referência", ""),
        ("variável", ""),
        ("calculado", ""),
        ("sem vírgula", ""),
        ("prefixo", ""),
        ("vazio", ""),
        # A background blend mode on an inline
        # element alone, an image, a table, or a
        # cell is not read: it rides at block level,
        # as the blend mode does.
        ("antes meio depois", ""),
        ("antes", ""),
        ("depois", ""),
        ("célula", ""),
    ]


def test_page_frame_is_not_read():
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'style="background-blend-mode: multiply">'
        "<head><title>Capítulo</title></head>"
        '<body style="background-blend-mode: screen">'
        "<p>prosa</p>"
        '<p style="background-blend-mode: overlay">'
        "quadro</p>"
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", xhtml)]))
    assert blends(book.chapters[0].blocks) == [
        # The page's own frame is the reader's to
        # choose.
        ("prosa", ""),
        ("quadro", "overlay"),
    ]


def test_reader_revalidates_a_forged_block_value():
    assert normalize_background_blend_mode(
        "multiply, screen") == "multiply, screen"
    assert normalize_background_blend_mode(
        " MULTIPLY,normal ") == "multiply, normal"
    assert normalize_background_blend_mode(
        "normal") == ""
    assert normalize_background_blend_mode(
        "normal, normal, normal") == ""
    assert normalize_background_blend_mode("none") == ""
    assert normalize_background_blend_mode(
        "initial") == ""
    assert normalize_background_blend_mode(
        "inherit") == ""
    assert normalize_background_blend_mode(
        "multiply, plus-lighter") == ""
    assert normalize_background_blend_mode(
        "multiply, screen, overlay, darken") == ""
    assert normalize_background_blend_mode("url(x)") == ""
    assert normalize_background_blend_mode(
        "multiply; background:url(x)") == ""
    assert normalize_background_blend_mode(None) == ""
    assert _background_blend_mode_declarations(
        EpubParagraph(
            "x", background_blend_mode="multiply, "
            "screen")) == [
            "background-blend-mode:multiply, screen"]
    assert _background_blend_mode_declarations(
        EpubParagraph("x")) == []
    # A hand-built block carrying hostile text can
    # only ever produce a canonical list.
    forged = SimpleNamespace(
        background_blend_mode="multiply; } body { "
        "display:none")
    assert _background_blend_mode_declarations(
        forged) == []
    forged = SimpleNamespace(
        background_blend_mode="SCREEN, NORMAL")
    assert _background_blend_mode_declarations(
        forged) == [
            "background-blend-mode:screen, normal"]
    # The print stylesheet still resets every
    # background blend mode, so the emitted
    # declaration never reaches paper.
    print_block = _STYLE.split("@media print{", 1)[1]
    assert "background-blend-mode:normal!important" \
        in print_block


def test_plain_text_and_search_are_unchanged():
    found = blocks(
        '<p style="background-blend-mode: multiply, '
        'screen">palavra procurada</p>')
    assert [str(block) for block in found] == [
        "palavra procurada"]
    assert found[0].background_blend_mode == \
        "multiply, screen"


def test_html_fallback_reads_it_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        "<style>.note { background-blend-mode: "
        "multiply, overlay; }</style>"
        "</head><body>"
        '<p class="note">quadro solto'
        '<div style="background-blend-mode:screen">'
        "<p>dentro"
        '<p style="background-blend-mode:overlay">'
        "próprio</div>"
        '<div style="background-blend-mode:darken">'
        '<ul style="background-blend-mode:lighten, '
        'normal"><li>item aninhado</ul></div>'
        '<ul style="background-blend-mode:color-burn">'
        "<li>item solto"
        "<li>outro item</ul>"
        "<p>fora</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block),
             block.background_blend_mode)
            for block in book.chapters[0].blocks] == [
        ("p", "quadro solto", "multiply, overlay"),
        ("p", "dentro", "screen"),
        ("p", "próprio", "overlay"),
        # The list inside the container is the
        # nearer stated background blend mode, so it
        # wins over the div's.
        ("li", "item aninhado", "lighten, normal"),
        ("li", "item solto", "color-burn"),
        ("li", "outro item", "color-burn"),
        ("p", "fora", ""),
    ]
