"""EPUB CSS scroll-behavior: the gliding scroll
a book asks of a scrolling panel
(``.panel { overflow: auto;
scroll-behavior: smooth; }``, so following a
link inside it glides to the passage instead of
jumping) used to flatten to the reader's plain
column; the overflow rode, the scroll behaviour
did not. The reader now reads
``scroll-behavior`` from inline styles and the
chapter's stylesheets under the same cascade as
the isolation, reduced to the one canonical
keyword ``smooth``, and no CSS text reaches the
page. ``auto`` is the initial value and scrolls
instantly, so it rides as the reset it is;
``none`` is not a value of this property in
CSS, so a stated ``none`` is an invalid
declaration that takes no part in the cascade,
and ``url()``, ``var()``, ``calc()``, and any
other value likewise state nothing. In a
browser the property does not inherit and
applies to inline elements and images too; this
reader carries it at block level all the same,
as it carries the isolation — a container's
scroll behaviour is stamped on each text block
inside it, the nearest stated scroll behaviour
winning whole, a block's own over its
container's, and a scroll behaviour stated on
an inline element or an image alone is not
read. A stated ``auto``, ``initial``, or
``unset`` resets the scroll behaviour away,
winning its cascade; ``inherit`` takes the
enclosing container's scroll behaviour where
that is stamped, and neither undoes a gliding
container. The glide only shows where the block
is a scroll container — a stated ``overflow:
scroll`` or ``auto`` whose contents exceed the
box the reader gives it — so a scroll behaviour
on a plain block changes nothing visible, and a
reader's reduced-motion preference is the
browser's and the user's setting, not modeled
or overridden here; a scroll behaviour on the
page frame, an inline element, an image, a
table, or a cell states nothing, the plain text
and search never see it, and the print
stylesheet's reset still wins over the emitted
declaration.
"""

from types import SimpleNamespace

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import (
    EpubParagraph, normalize_scroll_behavior)
from cypherlibrary.reader import (
    _STYLE, _block_html,
    _scroll_behavior_declarations, _segments_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def behaviours(found):
    return [(str(block), block.scroll_behavior)
            for block in found]


def test_inline_and_stylesheet_scroll_behavior():
    book = linked(
        '<p class="panel">painel rolável</p>'
        '<p style="scroll-behavior: smooth">'
        "destaque</p>"
        "<p>prosa comum</p>",
        ".panel { overflow: auto; "
        "scroll-behavior: smooth; }")
    found = book.chapters[0].blocks
    assert behaviours(found) == [
        ("painel rolável", "smooth"),
        ("destaque", "smooth"),
        ("prosa comum", ""),
    ]
    # The panel keeps the overflow that makes it a
    # scroll container beside the glide.
    assert found[0].overflow == "auto"
    html = _block_html(found[1], _segments_html(found[1].segments))
    assert html == (
        '<p style="scroll-behavior:smooth">'
        "destaque</p>")


def test_smooth_rides_canonically_and_resets_alone():
    found = blocks(
        '<p style="scroll-behavior: SMOOTH">'
        "maiúsculas</p>"
        '<p style="scroll-behavior:  smooth  ">'
        "espaços</p>"
        '<p style="scroll-behavior: auto">'
        "automático</p>"
        '<p style="scroll-behavior: initial">'
        "inicial</p>"
        '<p style="scroll-behavior: unset">'
        "desfeito</p>")
    assert behaviours(found) == [
        # Keywords are case-insensitive in CSS and
        # ride in their canonical lowercase form.
        ("maiúsculas", "smooth"),
        ("espaços", "smooth"),
        # Auto is the initial value: it scrolls
        # instantly and rides as none, as initial
        # and unset do.
        ("automático", ""),
        ("inicial", ""),
        ("desfeito", ""),
    ]


def test_cascade_specificity_source_order_and_important():
    book = linked(
        '<p class="x" style="scroll-behavior: auto">'
        "um</p>"
        '<p class="y" style="scroll-behavior: auto">'
        "dois</p>"
        '<p class="y" style="scroll-behavior: auto '
        '!important">três</p>'
        '<p id="z" class="x">quatro</p>'
        '<p class="late">cinco</p>'
        '<p class="early">seis</p>'
        '<p style="scroll-behavior: smooth; '
        'scroll-behavior: auto">sete</p>'
        '<p style="scroll-behavior: smooth; '
        'scroll-behavior: bogus">oito</p>'
        '<p style="scroll-behavior: smooth; '
        'scroll-behavior: none">nove</p>',
        ".x { scroll-behavior: smooth; }"
        ".y { scroll-behavior: smooth !important; }"
        "#z { scroll-behavior: auto; }"
        ".late { scroll-behavior: auto; }"
        ".late { scroll-behavior: smooth; }"
        ".early { scroll-behavior: smooth; }"
        ".early { scroll-behavior: auto; }")
    assert behaviours(book.chapters[0].blocks) == [
        # A stated auto overrides the stylesheet
        # scroll behaviour.
        ("um", ""),
        # A stylesheet !important beats a normal
        # inline auto; an inline !important beats
        # everything.
        ("dois", "smooth"),
        ("três", ""),
        # An id rule beats a class rule.
        ("quatro", ""),
        # Equal specificity: the later rule in
        # source order wins, reset included.
        ("cinco", "smooth"),
        ("seis", ""),
        # Within one block the last valid statement
        # wins; an unread one states nothing and
        # the earlier scroll behaviour stands. A
        # stated none is not a value of this
        # property, so it states nothing the same
        # way.
        ("sete", ""),
        ("oito", "smooth"),
        ("nove", "smooth"),
    ]


def test_resets_and_inherit():
    found = blocks(
        '<div style="scroll-behavior: smooth">'
        '<p style="scroll-behavior: inherit">'
        "herda</p>"
        '<p style="scroll-behavior: initial">'
        "reinicia</p>"
        '<p style="scroll-behavior: unset">'
        "desfaz</p>"
        '<p style="scroll-behavior: auto">'
        "automático</p>"
        "</div>"
        '<p style="scroll-behavior: inherit">'
        "sem pai</p>")
    assert behaviours(found) == [
        # The scroll behaviour is carried at block
        # level, as the isolation is: inherit takes
        # the container's stamped scroll behaviour,
        # and a stated reset removes only the
        # block's own scroll behaviour, not the
        # container's.
        ("herda", "smooth"),
        ("reinicia", "smooth"),
        ("desfaz", "smooth"),
        ("automático", "smooth"),
        ("sem pai", ""),
    ]


def test_container_scroll_behavior_stamps_inner_blocks():
    book = linked(
        '<div class="panel"><p>dentro um</p>'
        '<p style="scroll-behavior: smooth">'
        "próprio</p>"
        '<div style="scroll-behavior: smooth">'
        "<p>aninhado</p></div></div>"
        "<p>fora</p>",
        ".panel { scroll-behavior: smooth; }")
    assert behaviours(book.chapters[0].blocks) == [
        # A container's scroll behaviour is stamped
        # on each block inside it, the nearest
        # stated scroll behaviour winning whole
        # where containers nest, as with the
        # isolation.
        ("dentro um", "smooth"),
        ("próprio", "smooth"),
        ("aninhado", "smooth"),
        ("fora", ""),
    ]


def test_list_items_carry_the_list_scroll_behavior():
    book = linked(
        '<ul class="panel"><li>item um</li>'
        '<li style="scroll-behavior: smooth">'
        "item dois</li>"
        "</ul><p>fora</p>",
        ".panel { scroll-behavior: smooth; }")
    found = book.chapters[0].blocks
    assert [(block.kind, str(block),
             block.scroll_behavior)
            for block in found] == [
        ("li", "item um", "smooth"),
        ("li", "item dois", "smooth"),
        ("p", "fora", ""),
    ]


def test_details_and_figure_inner_blocks():
    found = blocks(
        '<details style="scroll-behavior: smooth">'
        "<summary>rótulo</summary><p>dentro</p>"
        "</details>"
        '<figure style="scroll-behavior: smooth">'
        "<figcaption>legenda</figcaption></figure>")
    inner = []
    for block in found:
        for group in (getattr(block, "summary_blocks", []),
                      getattr(block, "blocks", []),
                      getattr(block, "ordered_blocks", [])):
            inner.extend(
                (str(part), part.scroll_behavior)
                for part in group
                if isinstance(part, EpubParagraph))
    assert inner == [
        ("rótulo", "smooth"),
        ("dentro", "smooth"),
        ("legenda", "smooth"),
    ]


def test_hostile_and_unread_values_state_nothing():
    found = blocks(
        '<p style="scroll-behavior: none">'
        "nenhum</p>"
        '<p style="scroll-behavior: smooth auto">'
        "duas palavras</p>"
        '<p style="scroll-behavior: url(#b)">'
        "referência</p>"
        '<p style="scroll-behavior: var(--a)">'
        "variável</p>"
        '<p style="scroll-behavior: calc(smooth)">'
        "calculado</p>"
        '<p style="-webkit-scroll-behavior: smooth">'
        "prefixo</p>"
        '<p style="scroll-behavior: ">vazio</p>'
        '<p style="scroll-behavior: bogus">'
        "desconhecido</p>"
        '<p>antes <span style="scroll-behavior: '
        'smooth">meio</span> depois</p>'
        '<p>antes <img src="x.png" alt="figura" '
        'style="scroll-behavior: smooth"/> depois</p>'
        '<table style="scroll-behavior: smooth"><tr>'
        '<td style="scroll-behavior: smooth">'
        "célula</td>"
        "</tr></table>")
    assert behaviours(found) == [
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
        # A scroll behaviour on an inline element
        # alone, an image, a table, or a cell is
        # not read: the scroll behaviour rides at
        # block level, as the isolation does.
        ("antes meio depois", ""),
        ("antes", ""),
        ("depois", ""),
        ("célula", ""),
    ]


def test_page_frame_is_not_read():
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'style="scroll-behavior: smooth"><head>'
        "<title>Capítulo</title></head>"
        '<body style="scroll-behavior: smooth">'
        "<p>prosa</p>"
        '<p style="scroll-behavior: smooth">'
        "quadro</p>"
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", xhtml)]))
    assert behaviours(book.chapters[0].blocks) == [
        # The page's own frame is the reader's to
        # choose.
        ("prosa", ""),
        ("quadro", "smooth"),
    ]


def test_reader_revalidates_a_forged_block_value():
    assert normalize_scroll_behavior(
        "smooth") == "smooth"
    assert normalize_scroll_behavior(
        " SMOOTH ") == "smooth"
    assert normalize_scroll_behavior("auto") == ""
    assert normalize_scroll_behavior("none") == ""
    assert normalize_scroll_behavior("initial") == ""
    assert normalize_scroll_behavior("unset") == ""
    assert normalize_scroll_behavior("inherit") == ""
    assert normalize_scroll_behavior("url(x)") == ""
    assert normalize_scroll_behavior(
        "smooth; background:url(x)") == ""
    assert normalize_scroll_behavior(None) == ""
    assert _scroll_behavior_declarations(
        EpubParagraph(
            "x", scroll_behavior="smooth")) == [
                "scroll-behavior:smooth"]
    assert _scroll_behavior_declarations(
        EpubParagraph("x")) == []
    # A hand-built block carrying hostile text can
    # only ever produce the canonical keyword.
    forged = SimpleNamespace(
        scroll_behavior="smooth; } body { display:none")
    assert _scroll_behavior_declarations(forged) == []
    forged = SimpleNamespace(scroll_behavior="SMOOTH")
    assert _scroll_behavior_declarations(forged) == [
        "scroll-behavior:smooth"]
    # The print stylesheet still resets every
    # scroll behaviour, so the emitted declaration
    # never reaches paper.
    print_block = _STYLE.split("@media print{", 1)[1]
    assert "scroll-behavior:auto!important" in print_block


def test_plain_text_and_search_are_unchanged():
    found = blocks(
        '<p style="scroll-behavior: smooth">'
        "palavra procurada</p>")
    assert [str(block) for block in found] == [
        "palavra procurada"]
    assert found[0].scroll_behavior == "smooth"


def test_html_fallback_reads_scroll_behavior_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        "<style>.panel { scroll-behavior: smooth; }"
        "</style>"
        "</head><body>"
        '<p class="panel">quadro solto'
        '<div style="scroll-behavior:smooth"><p>dentro'
        '<p style="scroll-behavior:smooth">'
        "próprio</div>"
        '<div style="scroll-behavior:smooth">'
        '<ul style="scroll-behavior:smooth">'
        "<li>item aninhado</ul></div>"
        '<ul style="scroll-behavior:smooth">'
        "<li>item solto"
        "<li>outro item</ul>"
        "<p>fora</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block),
             block.scroll_behavior)
            for block in book.chapters[0].blocks] == [
        ("p", "quadro solto", "smooth"),
        ("p", "dentro", "smooth"),
        ("p", "próprio", "smooth"),
        # The list inside the container is the
        # nearer stated scroll behaviour, so it
        # wins over the div's.
        ("li", "item aninhado", "smooth"),
        ("li", "item solto", "smooth"),
        ("li", "outro item", "smooth"),
        ("p", "fora", ""),
    ]
