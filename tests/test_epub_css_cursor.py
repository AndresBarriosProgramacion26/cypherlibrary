"""EPUB CSS cursor: the pointer shape a book
asks over an interactive panel or figure
(``.panel { cursor: pointer; }``, the hand
over a control, ``zoom-in`` over a figure to
enlarge, ``help`` over a glossary aside) used
to flatten to the reader's plain pointer; the
panel's overflow and scrollbar styling rode,
its pointer did not. The reader now reads
``cursor`` from inline styles and the
chapter's stylesheets under the same cascade
as the scrollbar gutter, reduced to the one
canonical keyword, and no CSS text reaches
the page. ``auto`` is the initial value, the
reader's own pointer, so it rides as the
reset it is; a custom cursor image
(``url(...)``, with or without a fallback
keyword), two keywords, a length,
``revert``, ``var()``, ``calc()``, and any
other value are invalid declarations that
take no part in the cascade — nothing is
fetched for a pointer. The property inherits
in a browser; this reader carries it at
block level all the same — a container's
pointer is stamped on each text block inside
it, the nearest stated pointer winning
whole, a block's own over its container's,
and a pointer stated on an inline element or
an image alone is not read. A stated
``auto`` or ``initial`` resets the pointer
away, winning its cascade, and ``inherit``
— or ``unset``, which states the same for
an inherited property — takes the enclosing
container's pointer where that is stamped,
and neither undoes a pointing container. The
pointer only changes its shape over the
words, never hides or moves them; a pointer
on the page frame, an inline element, an
image, a table, or a cell states nothing,
the plain text and search never see it, and
the print stylesheet's reset still wins over
the emitted declaration.
"""

from types import SimpleNamespace

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import (
    EpubParagraph, normalize_cursor)
from cypherlibrary.reader import (
    _STYLE, _block_html, _cursor_declarations,
    _segments_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def cursors(found):
    return [(str(block), block.cursor)
            for block in found]


def test_inline_and_stylesheet_cursor():
    book = linked(
        '<div style="overflow: auto">'
        '<p class="panel">painel clicável</p>'
        '<p style="cursor: zoom-in">ampliar</p>'
        "<p>prosa comum</p></div>",
        ".panel { cursor: pointer; }")
    found = book.chapters[0].blocks
    assert cursors(found) == [
        ("painel clicável", "pointer"),
        ("ampliar", "zoom-in"),
        ("prosa comum", ""),
    ]
    # The panel keeps the container's overflow
    # beside its pointer.
    assert found[0].overflow == "auto"
    html = _block_html(found[0], _segments_html(found[0].segments))
    assert "cursor:pointer" in html
    html = _block_html(found[1], _segments_html(found[1].segments))
    assert "cursor:zoom-in" in html


def test_values_ride_canonically_and_resets_alone():
    found = blocks(
        '<p style="cursor: POINTER">maiúsculas</p>'
        '<p style="cursor:  help  ">ajuda</p>'
        '<p style="cursor: none">oculto</p>'
        '<p style="cursor: auto">comum</p>'
        '<p style="cursor: initial">inicial</p>'
        '<p style="cursor: unset">desfeito</p>')
    assert cursors(found) == [
        # The keywords are case-insensitive in
        # CSS and ride in their canonical
        # lowercase form.
        ("maiúsculas", "pointer"),
        ("ajuda", "help"),
        # A stated none is a value of this
        # property: the pointer hides over
        # that block alone, as asked.
        ("oculto", "none"),
        # Auto is the initial value: the
        # reader's own pointer, riding as no
        # stated pointer, as initial does;
        # unset states the inherited value,
        # and with no container stating one
        # it rides as none either.
        ("comum", ""),
        ("inicial", ""),
        ("desfeito", ""),
    ]


def test_cascade_specificity_source_order_and_important():
    book = linked(
        '<p class="x" style="cursor: auto">um</p>'
        '<p class="y" style="cursor: auto">dois</p>'
        '<p class="y" style="cursor: auto '
        '!important">três</p>'
        '<p id="z" class="x">quatro</p>'
        '<p class="late">cinco</p>'
        '<p class="early">seis</p>'
        '<p style="cursor: pointer; '
        'cursor: help">sete</p>'
        '<p style="cursor: pointer; '
        'cursor: bogus">oito</p>'
        '<p style="cursor: pointer; '
        'cursor: url(mao.cur), pointer">nove</p>'
        '<p class="imp" style="cursor: auto">dez</p>',
        ".x { cursor: pointer; }"
        ".y { cursor: help !important; }"
        "#z { cursor: zoom-in; }"
        ".late { cursor: auto; }"
        ".late { cursor: pointer; }"
        ".early { cursor: pointer; }"
        ".early { cursor: auto; }"
        ".imp { cursor: grab !important; }")
    assert cursors(book.chapters[0].blocks) == [
        # A stated auto overrides the stylesheet
        # pointer.
        ("um", ""),
        # A stylesheet !important beats a normal
        # inline auto; an inline !important
        # beats everything.
        ("dois", "help"),
        ("três", ""),
        # An id rule beats a class rule.
        ("quatro", "zoom-in"),
        # Equal specificity: the later rule in
        # source order wins, reset included.
        ("cinco", "pointer"),
        ("seis", ""),
        # Within one block the last valid
        # statement wins; an unread one states
        # nothing and the earlier pointer
        # stands. A custom cursor image is not
        # read, fallback keyword and all, so it
        # states nothing the same way.
        ("sete", "help"),
        ("oito", "pointer"),
        ("nove", "pointer"),
        # A stylesheet !important beats a normal
        # inline reset too.
        ("dez", "grab"),
    ]


def test_resets_and_inherit():
    found = blocks(
        '<div style="cursor: help">'
        '<p style="cursor: inherit">herda</p>'
        '<p style="cursor: unset">desfaz</p>'
        '<p style="cursor: initial">reinicia</p>'
        '<p style="cursor: auto">comum</p>'
        '<p style="cursor: pointer">próprio</p>'
        "</div>"
        '<p style="cursor: inherit">sem pai</p>')
    assert cursors(found) == [
        # The pointer is carried at block
        # level: inherit takes the container's
        # stamped pointer, and unset states
        # the same for this inherited
        # property; a stated reset removes
        # only the block's own pointer, not
        # the container's.
        ("herda", "help"),
        ("desfaz", "help"),
        ("reinicia", "help"),
        ("comum", "help"),
        ("próprio", "pointer"),
        ("sem pai", ""),
    ]


def test_nested_inherit_and_own_value_inside_container():
    found = blocks(
        '<div style="cursor: pointer">'
        '<div style="cursor: inherit">'
        "<p>aninhado</p></div>"
        '<div style="cursor: auto">'
        '<p style="cursor: inherit">herda perto</p>'
        '<p style="cursor: zoom-in">próprio</p>'
        "</div></div>")
    assert cursors(found) == [
        # A container's own inherit resolves
        # against the container around it
        # before it stamps the blocks inside.
        ("aninhado", "pointer"),
        # A nearer container stating only the
        # reset states no pointer of its own,
        # so the outer container's pointer
        # still stamps the blocks inside it,
        # and a block's own pointer stands
        # beside it.
        ("herda perto", "pointer"),
        ("próprio", "zoom-in"),
    ]


def test_container_stamps_inner_blocks():
    book = linked(
        '<div class="panels"><p>dentro um</p>'
        '<p style="cursor: auto">próprio</p>'
        '<div style="cursor: zoom-in">'
        "<p>aninhado</p></div></div>"
        "<p>fora</p>",
        ".panels { cursor: pointer; }")
    assert cursors(book.chapters[0].blocks) == [
        # A container's pointer is stamped on
        # each block inside it, as the
        # property inherits in a browser; a
        # block's own reset removes only its
        # own pointer, not the container's,
        # and the nearest stated pointer wins
        # whole.
        ("dentro um", "pointer"),
        ("próprio", "pointer"),
        ("aninhado", "zoom-in"),
        ("fora", ""),
    ]


def test_list_details_and_figure():
    found = blocks(
        '<ul style="cursor: pointer">'
        "<li>item um</li>"
        '<li style="cursor: auto">item dois</li>'
        "</ul>"
        '<details style="cursor: help">'
        "<summary>rótulo</summary><p>dentro</p>"
        "</details>"
        '<figure style="cursor: zoom-in">'
        "<figcaption>legenda</figcaption></figure>")
    items = [(block.kind, str(block), block.cursor)
             for block in found
             if block.kind == "li"]
    assert items == [
        ("li", "item um", "pointer"),
        # The item's own reset removes only its
        # own pointer, not the list's.
        ("li", "item dois", "pointer"),
    ]
    inner = []
    for block in found:
        for group in (getattr(block, "summary_blocks", []),
                      getattr(block, "blocks", []),
                      getattr(block, "ordered_blocks", [])):
            inner.extend(
                (str(part), part.cursor)
                for part in group
                if isinstance(part, EpubParagraph))
    assert inner == [
        ("rótulo", "help"),
        ("dentro", "help"),
        ("legenda", "zoom-in"),
    ]


def test_hostile_and_unread_values_state_nothing():
    found = blocks(
        '<p style="cursor: url(mao.cur)">imagem</p>'
        '<p style="cursor: url(mao.cur), pointer">'
        "imagem com reserva</p>"
        '<p style="cursor: url(mao.cur) 2 2, pointer">'
        "imagem com ponto</p>"
        '<p style="cursor: pointer help">duas</p>'
        '<p style="cursor: auto pointer">'
        "auto ao lado</p>"
        '<p style="cursor: inherit pointer">'
        "global ao lado</p>"
        '<p style="cursor: 2px">comprimento</p>'
        '<p style="cursor: revert">revertido</p>'
        '<p style="cursor: var(--a)">variável</p>'
        '<p style="cursor: calc(pointer)">'
        "calculado</p>"
        '<p style="-webkit-cursor: pointer">'
        "prefixo</p>"
        '<p style="scrollbar-gutter: stable">'
        "calha</p>"
        '<p style="cursor: ">vazio</p>'
        '<p style="cursor: bogus">desconhecido</p>'
        '<p style="cursor: pointer; '
        'cursor: bogus">antes válido</p>'
        '<p>antes <span style="cursor: pointer">'
        "meio</span> depois</p>"
        '<p>antes <img src="x.png" alt="figura" '
        'style="cursor: zoom-in"/> depois</p>'
        '<table style="cursor: pointer"><tr>'
        '<td style="cursor: pointer">célula</td>'
        "</tr></table>")
    assert cursors(found) == [
        # One invalid component invalidates the
        # whole declaration, as in CSS; a
        # custom cursor image is not read and
        # nothing is fetched for it, fallback
        # keyword and hotspot included.
        ("imagem", ""),
        ("imagem com reserva", ""),
        ("imagem com ponto", ""),
        ("duas", ""),
        ("auto ao lado", ""),
        ("global ao lado", ""),
        ("comprimento", ""),
        ("revertido", ""),
        ("variável", ""),
        ("calculado", ""),
        ("prefixo", ""),
        # The scrollbar gutter is not read
        # here; only the pointer is.
        ("calha", ""),
        ("vazio", ""),
        ("desconhecido", ""),
        ("antes válido", "pointer"),
        # A pointer on an inline element
        # alone, an image, a table, or a cell
        # is not read: it rides at block
        # level.
        ("antes meio depois", ""),
        ("antes", ""),
        ("depois", ""),
        ("célula", ""),
    ]


def test_page_frame_is_not_read():
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'style="cursor: pointer"><head>'
        "<title>Capítulo</title></head>"
        '<body style="cursor: pointer">'
        "<p>prosa</p>"
        '<p style="cursor: pointer">quadro</p>'
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", xhtml)]))
    assert cursors(book.chapters[0].blocks) == [
        # The page's own frame is the reader's
        # to choose.
        ("prosa", ""),
        ("quadro", "pointer"),
    ]


def test_reader_revalidates_a_forged_block_value():
    assert normalize_cursor("pointer") == "pointer"
    assert normalize_cursor(" ZOOM-IN ") == "zoom-in"
    assert normalize_cursor("auto") == ""
    assert normalize_cursor("initial") == ""
    assert normalize_cursor("unset") == ""
    assert normalize_cursor("inherit") == ""
    assert normalize_cursor("revert") == ""
    assert normalize_cursor("url(x), pointer") == ""
    assert normalize_cursor(
        "pointer; background:url(x)") == ""
    assert normalize_cursor(None) == ""
    assert _cursor_declarations(
        EpubParagraph("x", cursor="pointer")) == [
            "cursor:pointer"]
    assert _cursor_declarations(
        EpubParagraph("x")) == []
    # A hand-built block carrying hostile text
    # can only ever produce the canonical
    # keyword.
    forged = SimpleNamespace(
        cursor="pointer; } body { display:none")
    assert _cursor_declarations(forged) == []
    forged = SimpleNamespace(cursor="ZOOM-IN")
    assert _cursor_declarations(forged) == [
        "cursor:zoom-in"]
    forged = SimpleNamespace(cursor="auto")
    assert _cursor_declarations(forged) == []
    # The print stylesheet still resets every
    # pointer, so the emitted declaration
    # never reaches paper.
    print_block = _STYLE.split("@media print{", 1)[1]
    assert "cursor:auto!important" in print_block


def test_plain_text_and_search_are_unchanged():
    found = blocks(
        '<p style="cursor: pointer">'
        "palavra procurada</p>")
    assert [str(block) for block in found] == [
        "palavra procurada"]
    assert found[0].cursor == "pointer"


def test_html_fallback_reads_it_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        "<style>.panel { cursor: pointer; }"
        "</style>"
        "</head><body>"
        '<p class="panel">quadro solto'
        '<div style="cursor:zoom-in">'
        "<p>dentro"
        '<p style="cursor:inherit">herda</div>'
        '<div style="cursor:auto">'
        '<ul style="cursor:help">'
        "<li>item aninhado</ul></div>"
        '<ul style="cursor:grab">'
        "<li>item solto"
        "<li>outro item</ul>"
        "<p>fora</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block), block.cursor)
            for block in book.chapters[0].blocks] == [
        ("p", "quadro solto", "pointer"),
        ("p", "dentro", "zoom-in"),
        # An inherit in the fallback takes the
        # container's pointer the same way.
        ("p", "herda", "zoom-in"),
        # The list inside the container states
        # the pointer the container's reset
        # does not, so the item carries it.
        ("li", "item aninhado", "help"),
        ("li", "item solto", "grab"),
        ("li", "outro item", "grab"),
        ("p", "fora", ""),
    ]
