"""EPUB CSS mix-blend-mode: the blend a book sets
a passage apart with (``.note { mix-blend-mode:
multiply; }``, the screen or overlay of a display
passage laid over a shaded panel) used to flatten
to the reader's plain column; the transform rode,
the blend mode did not. The reader now reads
``mix-blend-mode`` from inline styles and the
chapter's stylesheets under the same cascade as
the transform, reduced to one canonical keyword
from the fifteen blending keywords, and no CSS
text reaches the page. ``normal`` is the initial,
unblended value and rides as the reset it is;
``none`` is not a value of this property in CSS,
so a stated ``none`` is an invalid declaration
that takes no part in the cascade, and the newer
compositing keywords, ``url()``, ``var()``,
``calc()``, and any other value likewise state
nothing. In a browser the property does not
inherit and applies to inline elements and images
too; this reader carries it at block level all
the same, as it carries the transform — a
container's blend mode is stamped on each text
block inside it, the nearest stated blend mode
winning whole, a block's own over its container's,
and a blend mode stated on an inline element or
an image alone is not read. A stated ``normal``,
``initial``, or ``unset`` resets the blend mode
away, winning its cascade; ``inherit`` takes the
enclosing container's blend mode where that is
stamped, and neither undoes a blended container.
The blend is against whatever the reader shows
beneath the block, so a book's backdrop is not
reproduced exactly; a blend mode on the page
frame, an inline element, an image, a table, or
a cell states nothing, the plain text and search
never see it, and the print stylesheet's reset
still wins over the emitted declaration.
"""

from types import SimpleNamespace

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import (
    EpubParagraph, normalize_mix_blend_mode)
from cypherlibrary.reader import (
    _STYLE, _block_html, _mix_blend_mode_declarations,
    _segments_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def blends(found):
    return [(str(block), block.mix_blend_mode)
            for block in found]


def test_inline_and_stylesheet_blend_mode():
    book = linked(
        '<p class="note">nota sobreposta</p>'
        '<p style="mix-blend-mode: screen">destaque</p>'
        "<p>prosa comum</p>",
        ".note { mix-blend-mode: multiply; }")
    found = book.chapters[0].blocks
    assert blends(found) == [
        ("nota sobreposta", "multiply"),
        ("destaque", "screen"),
        ("prosa comum", ""),
    ]
    html = _block_html(found[0], _segments_html(found[0].segments))
    assert html == (
        '<p style="mix-blend-mode:multiply">'
        "nota sobreposta</p>")


def test_every_blending_keyword_rides_canonically():
    keywords = [
        "multiply", "screen", "overlay", "darken",
        "lighten", "color-dodge", "color-burn",
        "hard-light", "soft-light", "difference",
        "exclusion", "hue", "saturation", "color",
        "luminosity"]
    body = "".join(
        f'<p style="mix-blend-mode: {keyword}">'
        f"palavra {keyword}</p>"
        for keyword in keywords)
    body += (
        '<p style="mix-blend-mode: MULTIPLY">'
        "maiúsculas</p>"
        '<p style="mix-blend-mode:  overlay  ">'
        "espaços</p>"
        '<p style="mix-blend-mode: normal">'
        "sem mistura</p>")
    assert blends(blocks(body)) == [
        (f"palavra {keyword}", keyword)
        for keyword in keywords] + [
        # Keywords are case-insensitive in CSS and
        # ride in their canonical lowercase form.
        ("maiúsculas", "multiply"),
        ("espaços", "overlay"),
        # Normal is the initial, unblended value:
        # it changes nothing and rides as none.
        ("sem mistura", ""),
    ]


def test_cascade_specificity_and_important():
    book = linked(
        '<p class="x" style="mix-blend-mode: normal">'
        "um</p>"
        '<p class="y" style="mix-blend-mode: normal">'
        "dois</p>"
        '<p class="y" style="mix-blend-mode: normal '
        '!important">três</p>'
        '<p id="z" class="x">quatro</p>'
        '<p style="mix-blend-mode: multiply; '
        'mix-blend-mode: screen">cinco</p>'
        '<p style="mix-blend-mode: multiply; '
        'mix-blend-mode: bogus">seis</p>'
        '<p style="mix-blend-mode: multiply; '
        'mix-blend-mode: none">sete</p>',
        ".x { mix-blend-mode: multiply; }"
        ".y { mix-blend-mode: multiply !important; }"
        "#z { mix-blend-mode: screen; }")
    assert blends(book.chapters[0].blocks) == [
        # A stated normal overrides the stylesheet
        # blend mode.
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
        # earlier blend mode stands. A stated none
        # is not a value of this property, so it
        # states nothing the same way.
        ("cinco", "screen"),
        ("seis", "multiply"),
        ("sete", "multiply"),
    ]


def test_resets_and_inherit():
    found = blocks(
        '<div style="mix-blend-mode: multiply">'
        '<p style="mix-blend-mode: inherit">herda</p>'
        '<p style="mix-blend-mode: initial">'
        "reinicia</p>"
        '<p style="mix-blend-mode: unset">desfaz</p>'
        '<p style="mix-blend-mode: normal">nenhum</p>'
        "</div>"
        '<p style="mix-blend-mode: inherit">'
        "sem pai</p>")
    assert blends(found) == [
        # The blend mode is carried at block level,
        # as the transform is: inherit takes the
        # container's stamped blend mode, and a
        # stated reset removes only the block's own
        # blend mode, not the container's.
        ("herda", "multiply"),
        ("reinicia", "multiply"),
        ("desfaz", "multiply"),
        ("nenhum", "multiply"),
        ("sem pai", ""),
    ]


def test_container_blend_mode_nearest_stated_wins():
    book = linked(
        '<div class="note"><p>dentro um</p>'
        '<p style="mix-blend-mode: screen">próprio</p>'
        '<div style="mix-blend-mode: overlay">'
        "<p>aninhado</p></div></div>"
        "<p>fora</p>",
        ".note { mix-blend-mode: multiply; }")
    assert blends(book.chapters[0].blocks) == [
        # A container's blend mode is stamped on
        # each block inside it.
        ("dentro um", "multiply"),
        # The nearest stated blend mode wins whole,
        # as with the transform.
        ("próprio", "screen"),
        ("aninhado", "overlay"),
        ("fora", ""),
    ]


def test_list_items_carry_the_list_blend_mode():
    book = linked(
        '<ul class="note"><li>item um</li>'
        '<li style="mix-blend-mode: screen">'
        "item dois</li>"
        "</ul><p>fora</p>",
        ".note { mix-blend-mode: multiply; }")
    found = book.chapters[0].blocks
    assert [(block.kind, str(block),
             block.mix_blend_mode)
            for block in found] == [
        ("li", "item um", "multiply"),
        ("li", "item dois", "screen"),
        ("p", "fora", ""),
    ]


def test_details_and_figure_inner_blocks():
    found = blocks(
        '<details style="mix-blend-mode: multiply">'
        "<summary>rótulo</summary><p>dentro</p>"
        "</details>"
        '<figure style="mix-blend-mode: screen">'
        "<figcaption>legenda</figcaption></figure>")
    inner = []
    for block in found:
        for group in (getattr(block, "summary_blocks", []),
                      getattr(block, "blocks", []),
                      getattr(block, "ordered_blocks", [])):
            inner.extend(
                (str(part), part.mix_blend_mode)
                for part in group
                if isinstance(part, EpubParagraph))
    assert inner == [
        ("rótulo", "multiply"),
        ("dentro", "multiply"),
        ("legenda", "screen"),
    ]


def test_hostile_and_unread_values_state_nothing():
    found = blocks(
        '<p style="mix-blend-mode: none">nenhum</p>'
        '<p style="mix-blend-mode: plus-lighter">'
        "soma clara</p>"
        '<p style="mix-blend-mode: plus-darker">'
        "soma escura</p>"
        '<p style="mix-blend-mode: multiply screen">'
        "duas palavras</p>"
        '<p style="mix-blend-mode: url(#b)">'
        "referência</p>"
        '<p style="mix-blend-mode: var(--a)">'
        "variável</p>"
        '<p style="mix-blend-mode: calc(multiply)">'
        "calculado</p>"
        '<p style="-webkit-mix-blend-mode: multiply">'
        "prefixo</p>"
        '<p style="mix-blend-mode: ">vazio</p>'
        '<p style="mix-blend-mode: bogus">'
        "desconhecido</p>"
        '<p>antes <span style="mix-blend-mode: '
        'multiply">meio</span> depois</p>'
        '<p>antes <img src="x.png" alt="figura" '
        'style="mix-blend-mode: multiply"/> depois</p>'
        '<table style="mix-blend-mode: multiply"><tr>'
        '<td style="mix-blend-mode: multiply">'
        "célula</td>"
        "</tr></table>")
    assert blends(found) == [
        ("nenhum", ""),
        # The newer compositing keywords are not
        # read, and one invalid component
        # invalidates the whole declaration, as in
        # CSS.
        ("soma clara", ""),
        ("soma escura", ""),
        ("duas palavras", ""),
        ("referência", ""),
        ("variável", ""),
        ("calculado", ""),
        ("prefixo", ""),
        ("vazio", ""),
        ("desconhecido", ""),
        # A blend mode on an inline element alone,
        # an image, a table, or a cell is not read:
        # the blend mode rides at block level, as
        # the transform does.
        ("antes meio depois", ""),
        ("antes", ""),
        ("depois", ""),
        ("célula", ""),
    ]


def test_page_frame_is_not_read():
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'style="mix-blend-mode: multiply"><head>'
        "<title>Capítulo</title></head>"
        '<body style="mix-blend-mode: screen">'
        "<p>prosa</p>"
        '<p style="mix-blend-mode: overlay">quadro</p>'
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
    assert normalize_mix_blend_mode(
        "multiply") == "multiply"
    assert normalize_mix_blend_mode(
        " MULTIPLY ") == "multiply"
    assert normalize_mix_blend_mode("normal") == ""
    assert normalize_mix_blend_mode("none") == ""
    assert normalize_mix_blend_mode("initial") == ""
    assert normalize_mix_blend_mode("inherit") == ""
    assert normalize_mix_blend_mode("url(x)") == ""
    assert normalize_mix_blend_mode(
        "multiply; background:url(x)") == ""
    assert normalize_mix_blend_mode(None) == ""
    assert _mix_blend_mode_declarations(
        EpubParagraph(
            "x", mix_blend_mode="multiply")) == [
            "mix-blend-mode:multiply"]
    assert _mix_blend_mode_declarations(
        EpubParagraph("x")) == []
    # A hand-built block carrying hostile text can
    # only ever produce a canonical keyword.
    forged = SimpleNamespace(
        mix_blend_mode="multiply; } body { display:none")
    assert _mix_blend_mode_declarations(forged) == []
    forged = SimpleNamespace(
        mix_blend_mode="SCREEN")
    assert _mix_blend_mode_declarations(forged) == [
        "mix-blend-mode:screen"]
    # The print stylesheet still resets every
    # blend mode, so the emitted declaration never
    # reaches paper.
    print_block = _STYLE.split("@media print{", 1)[1]
    assert "mix-blend-mode:normal!important" in print_block


def test_plain_text_and_search_are_unchanged():
    found = blocks(
        '<p style="mix-blend-mode: multiply">'
        "palavra procurada</p>")
    assert [str(block) for block in found] == [
        "palavra procurada"]
    assert found[0].mix_blend_mode == "multiply"


def test_html_fallback_reads_blend_mode_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        "<style>.note { mix-blend-mode: multiply; }"
        "</style>"
        "</head><body>"
        '<p class="note">quadro solto'
        '<div style="mix-blend-mode:screen"><p>dentro'
        '<p style="mix-blend-mode:overlay">'
        "próprio</div>"
        '<div style="mix-blend-mode:darken">'
        '<ul style="mix-blend-mode:lighten">'
        "<li>item aninhado</ul></div>"
        '<ul style="mix-blend-mode:color-burn">'
        "<li>item solto"
        "<li>outro item</ul>"
        "<p>fora</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block),
             block.mix_blend_mode)
            for block in book.chapters[0].blocks] == [
        ("p", "quadro solto", "multiply"),
        ("p", "dentro", "screen"),
        ("p", "próprio", "overlay"),
        # The list inside the container is the
        # nearer stated blend mode, so it wins over
        # the div's.
        ("li", "item aninhado", "lighten"),
        ("li", "item solto", "color-burn"),
        ("li", "outro item", "color-burn"),
        ("p", "fora", ""),
    ]
