"""EPUB CSS box-decoration-break: the cloned
frame a book wraps around a boxed note that
breaks across lines, columns, or pages
(``.note { box-decoration-break: clone; }``,
so every fragment keeps the full border,
padding, and background instead of the
decoration being cut at the break) used to
flatten to the reader's plain sliced box; the
border, radius, and shadow rode, the break
behaviour did not. The reader now reads
``box-decoration-break`` from inline styles
and the chapter's stylesheets under the same
cascade as the isolation, reduced to the one
canonical keyword ``clone``, and no CSS text
reaches the page. ``slice`` is the initial
value and clones nothing, so it rides as the
reset it is; ``auto`` and ``none`` are not
values of this property in CSS, so a stated
one is an invalid declaration that takes no
part in the cascade, and ``url()``,
``var()``, ``calc()``, a vendor-prefixed
spelling, and any other value likewise state
nothing. In a browser the property does not
inherit and applies to inline elements too —
a highlighted phrase wrapping over two lines
is its classic use; this reader carries it at
block level all the same, as it carries the
isolation — a container's break behaviour is
stamped on each text block inside it, the
nearest stated keyword winning whole, a
block's own over its container's, and a break
behaviour stated on an inline element or an
image alone is not read. A stated ``slice``,
``initial``, or ``unset`` resets the break
behaviour away, winning its cascade;
``inherit`` takes the enclosing container's
break behaviour where that is stamped, and
neither undoes a cloned container. The
keyword only shows where the block's
decoration breaks, so a ``clone`` on a plain
unboxed block changes nothing visible; a
break behaviour on the page frame, an inline
element, an image, a table, or a cell states
nothing, the plain text and search never see
it, and the print stylesheet's reset still
wins over the emitted declaration.
"""

from types import SimpleNamespace

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import (
    EpubParagraph, normalize_box_decoration_break)
from cypherlibrary.reader import (
    _STYLE, _block_html,
    _box_decoration_break_declarations,
    _segments_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def breaks(found):
    return [(str(block), block.box_decoration_break)
            for block in found]


def test_inline_and_stylesheet_clone():
    book = linked(
        '<p class="note">nota emoldurada</p>'
        '<p style="box-decoration-break: clone">'
        "destaque</p>"
        "<p>prosa comum</p>",
        ".note { box-decoration-break: clone; }")
    found = book.chapters[0].blocks
    assert breaks(found) == [
        ("nota emoldurada", "clone"),
        ("destaque", "clone"),
        ("prosa comum", ""),
    ]
    html = _block_html(found[0], _segments_html(found[0].segments))
    assert html == (
        '<p style="box-decoration-break:clone">'
        "nota emoldurada</p>")


def test_clone_rides_canonically_and_resets_alone():
    found = blocks(
        '<p style="box-decoration-break: CLONE">'
        "maiúsculas</p>"
        '<p style="box-decoration-break:  clone  ">'
        "espaços</p>"
        '<p style="box-decoration-break: slice">'
        "fatiado</p>"
        '<p style="box-decoration-break: initial">'
        "inicial</p>"
        '<p style="box-decoration-break: unset">'
        "desfeito</p>")
    assert breaks(found) == [
        # Keywords are case-insensitive in CSS and
        # ride in their canonical lowercase form.
        ("maiúsculas", "clone"),
        ("espaços", "clone"),
        # Slice is the initial value: it clones
        # nothing and rides as none, as initial
        # and unset do.
        ("fatiado", ""),
        ("inicial", ""),
        ("desfeito", ""),
    ]


def test_cascade_specificity_source_order_and_important():
    book = linked(
        '<p class="x" '
        'style="box-decoration-break: slice">um</p>'
        '<p class="y" '
        'style="box-decoration-break: slice">dois</p>'
        '<p class="y" '
        'style="box-decoration-break: slice '
        '!important">três</p>'
        '<p id="z" class="x">quatro</p>'
        '<p class="late">cinco</p>'
        '<p class="early">seis</p>'
        '<p style="box-decoration-break: clone; '
        'box-decoration-break: slice">sete</p>'
        '<p style="box-decoration-break: clone; '
        'box-decoration-break: bogus">oito</p>'
        '<p style="box-decoration-break: clone; '
        'box-decoration-break: none">nove</p>',
        ".x { box-decoration-break: clone; }"
        ".y { box-decoration-break: clone !important; }"
        "#z { box-decoration-break: slice; }"
        ".late { box-decoration-break: slice; }"
        ".late { box-decoration-break: clone; }"
        ".early { box-decoration-break: clone; }"
        ".early { box-decoration-break: slice; }")
    assert breaks(book.chapters[0].blocks) == [
        # A stated slice overrides the stylesheet
        # cloning.
        ("um", ""),
        # A stylesheet !important beats a normal
        # inline slice; an inline !important beats
        # everything.
        ("dois", "clone"),
        ("três", ""),
        # An id rule beats a class rule.
        ("quatro", ""),
        # Equal specificity: the later rule in
        # source order wins, reset included.
        ("cinco", "clone"),
        ("seis", ""),
        # Within one block the last valid statement
        # wins; an unread one states nothing and the
        # earlier cloning stands. A stated none
        # is not a value of this property, so it
        # states nothing the same way.
        ("sete", ""),
        ("oito", "clone"),
        ("nove", "clone"),
    ]


def test_resets_and_inherit():
    found = blocks(
        '<div style="box-decoration-break: clone">'
        '<p style="box-decoration-break: inherit">'
        "herda</p>"
        '<p style="box-decoration-break: initial">'
        "reinicia</p>"
        '<p style="box-decoration-break: unset">'
        "desfaz</p>"
        '<p style="box-decoration-break: slice">'
        "fatia</p>"
        "</div>"
        '<p style="box-decoration-break: inherit">'
        "sem pai</p>")
    assert breaks(found) == [
        # The break behaviour is carried at block
        # level, as the isolation is: inherit takes
        # the container's stamped cloning, and a
        # stated reset removes only the block's own
        # cloning, not the container's.
        ("herda", "clone"),
        ("reinicia", "clone"),
        ("desfaz", "clone"),
        ("fatia", "clone"),
        ("sem pai", ""),
    ]


def test_container_clone_stamps_inner_blocks():
    book = linked(
        '<div class="note"><p>dentro um</p>'
        '<p style="box-decoration-break: clone">'
        "próprio</p>"
        '<div style="box-decoration-break: clone">'
        "<p>aninhado</p></div></div>"
        "<p>fora</p>",
        ".note { box-decoration-break: clone; }")
    assert breaks(book.chapters[0].blocks) == [
        # A container's break behaviour is stamped
        # on each block inside it, the nearest
        # stated keyword winning whole where
        # containers nest, as with the isolation.
        ("dentro um", "clone"),
        ("próprio", "clone"),
        ("aninhado", "clone"),
        ("fora", ""),
    ]


def test_list_items_carry_the_list_clone():
    book = linked(
        '<ul class="note"><li>item um</li>'
        '<li style="box-decoration-break: clone">'
        "item dois</li>"
        "</ul><p>fora</p>",
        ".note { box-decoration-break: clone; }")
    found = book.chapters[0].blocks
    assert [(block.kind, str(block),
             block.box_decoration_break)
            for block in found] == [
        ("li", "item um", "clone"),
        ("li", "item dois", "clone"),
        ("p", "fora", ""),
    ]


def test_details_and_figure_inner_blocks():
    found = blocks(
        '<details style="box-decoration-break: clone">'
        "<summary>rótulo</summary><p>dentro</p>"
        "</details>"
        '<figure style="box-decoration-break: clone">'
        "<figcaption>legenda</figcaption></figure>")
    inner = []
    for block in found:
        for group in (getattr(block, "summary_blocks", []),
                      getattr(block, "blocks", []),
                      getattr(block, "ordered_blocks", [])):
            inner.extend(
                (str(part), part.box_decoration_break)
                for part in group
                if isinstance(part, EpubParagraph))
    assert inner == [
        ("rótulo", "clone"),
        ("dentro", "clone"),
        ("legenda", "clone"),
    ]


def test_hostile_and_unread_values_state_nothing():
    found = blocks(
        '<p style="box-decoration-break: none">'
        "nenhum</p>"
        '<p style="box-decoration-break: auto">'
        "automático</p>"
        '<p style="box-decoration-break: clone slice">'
        "duas palavras</p>"
        '<p style="box-decoration-break: url(#b)">'
        "referência</p>"
        '<p style="box-decoration-break: var(--a)">'
        "variável</p>"
        '<p style="box-decoration-break: calc(clone)">'
        "calculado</p>"
        '<p style="box-decoration-break: \\63 lone">'
        "escape</p>"
        '<p style="-webkit-box-decoration-break: '
        'clone">prefixo</p>'
        '<p style="box-decoration-break: ">vazio</p>'
        '<p style="box-decoration-break: bogus">'
        "desconhecido</p>"
        '<p>antes <span '
        'style="box-decoration-break: clone">'
        "meio</span> depois</p>"
        '<p>antes <img src="x.png" alt="figura" '
        'style="box-decoration-break: clone"/> '
        "depois</p>"
        '<table style="box-decoration-break: clone">'
        "<tr>"
        '<td style="box-decoration-break: clone">'
        "célula</td>"
        "</tr></table>")
    assert breaks(found) == [
        ("nenhum", ""),
        ("automático", ""),
        # One invalid component invalidates the
        # whole declaration, as in CSS.
        ("duas palavras", ""),
        ("referência", ""),
        ("variável", ""),
        ("calculado", ""),
        ("escape", ""),
        ("prefixo", ""),
        ("vazio", ""),
        ("desconhecido", ""),
        # A break behaviour on an inline element
        # alone, an image, a table, or a cell is
        # not read: it rides at block level, as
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
        'style="box-decoration-break: clone"><head>'
        "<title>Capítulo</title></head>"
        '<body style="box-decoration-break: clone">'
        "<p>prosa</p>"
        '<p style="box-decoration-break: clone">'
        "quadro</p>"
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", xhtml)]))
    assert breaks(book.chapters[0].blocks) == [
        # The page's own frame is the reader's to
        # choose.
        ("prosa", ""),
        ("quadro", "clone"),
    ]


def test_reader_revalidates_a_forged_block_value():
    assert normalize_box_decoration_break(
        "clone") == "clone"
    assert normalize_box_decoration_break(
        " CLONE ") == "clone"
    assert normalize_box_decoration_break("slice") == ""
    assert normalize_box_decoration_break("auto") == ""
    assert normalize_box_decoration_break("none") == ""
    assert normalize_box_decoration_break(
        "initial") == ""
    assert normalize_box_decoration_break("unset") == ""
    assert normalize_box_decoration_break(
        "inherit") == ""
    assert normalize_box_decoration_break("url(x)") == ""
    assert normalize_box_decoration_break(
        "clone; background:url(x)") == ""
    assert normalize_box_decoration_break(None) == ""
    assert _box_decoration_break_declarations(
        EpubParagraph(
            "x", box_decoration_break="clone")) == [
                "box-decoration-break:clone"]
    assert _box_decoration_break_declarations(
        EpubParagraph("x")) == []
    # A hand-built block carrying hostile text can
    # only ever produce the canonical keyword.
    forged = SimpleNamespace(
        box_decoration_break="clone; } body { "
        "display:none")
    assert _box_decoration_break_declarations(
        forged) == []
    forged = SimpleNamespace(
        box_decoration_break="CLONE")
    assert _box_decoration_break_declarations(
        forged) == ["box-decoration-break:clone"]
    # The print stylesheet still resets every
    # break behaviour, so the emitted declaration
    # never reaches paper.
    print_block = _STYLE.split("@media print{", 1)[1]
    assert "box-decoration-break:slice!important" \
        in print_block


def test_plain_text_and_search_are_unchanged():
    found = blocks(
        '<p style="box-decoration-break: clone">'
        "palavra procurada</p>")
    assert [str(block) for block in found] == [
        "palavra procurada"]
    assert found[0].box_decoration_break == "clone"


def test_html_fallback_reads_clone_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        "<style>.note { box-decoration-break: clone; }"
        "</style>"
        "</head><body>"
        '<p class="note">quadro solto'
        '<div style="box-decoration-break:clone">'
        "<p>dentro"
        '<p style="box-decoration-break:clone">'
        "próprio</div>"
        '<div style="box-decoration-break:clone">'
        '<ul style="box-decoration-break:clone">'
        "<li>item aninhado</ul></div>"
        '<ul style="box-decoration-break:clone">'
        "<li>item solto"
        "<li>outro item</ul>"
        "<p>fora</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block),
             block.box_decoration_break)
            for block in book.chapters[0].blocks] == [
        ("p", "quadro solto", "clone"),
        ("p", "dentro", "clone"),
        ("p", "próprio", "clone"),
        # The list inside the container is the
        # nearer stated break behaviour, so it
        # wins over the div's.
        ("li", "item aninhado", "clone"),
        ("li", "item solto", "clone"),
        ("li", "outro item", "clone"),
        ("p", "fora", ""),
    ]
