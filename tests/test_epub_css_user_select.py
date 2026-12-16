"""EPUB CSS user-select: whether the reader
may select a block's words at all (``.label
{ user-select: none; }`` over a control
label, ``all`` where one click should take
a whole code line, ``contain`` where a
selection must stay inside the block,
``text`` where the book insists its words
stay selectable) used to flatten to the
reader's plain selection; the panel's
pointer shape rode, its selection did not.
The reader now reads ``user-select`` from
inline styles and the chapter's
stylesheets under the same cascade as the
pointer shape, reduced to the one canonical
keyword, and no CSS text reaches the page.
``auto`` is the initial value, the
browser's own choice, so it rides as the
reset it is; a ``url()``, a length, two
keywords, ``revert``, ``var()``,
``calc()``, a vendor-prefixed spelling such
as ``-webkit-user-select``, and any other
value are invalid declarations that take no
part in the cascade — nothing is fetched.
The property does not inherit in a
browser, unlike the pointer beside it, but
its ``auto`` value still resolves against
the parent: under a ``none`` or ``all``
parent an ``auto`` block is used as
``none`` or ``all``. This reader carries it
at block level all the same — a container's
selection is stamped on each text block
inside it, the nearest stated selection
winning whole, a block's own over its
container's (so a stated ``text`` escapes
a ``none`` container, as in a browser),
and a selection stated on an inline
element or an image alone is not read. A
stated ``auto``, ``initial``, or ``unset``
— ``unset`` states the initial value here,
as the property does not inherit — resets
the selection away, winning its cascade,
and neither undoes a container around the
block, which for a ``none`` or ``all``
container is what ``auto`` resolves to
anyway; ``inherit`` takes the enclosing
container's selection where that is
stamped. A stated ``none`` only stops the
words being selected in the reader; they
stay on the page, in search, and in the
plain text, the reader's own controls
outside the block are unaffected, a
selection on the page frame, an inline
element, an image, a table, or a cell
states nothing, and the print stylesheet
resets it to ``auto`` so printed words
stay selectable and copyable.
"""

from types import SimpleNamespace

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import (
    EpubParagraph, normalize_user_select)
from cypherlibrary.reader import (
    _STYLE, _block_html,
    _user_select_declarations, _segments_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def selections(found):
    return [(str(block), block.user_select)
            for block in found]


def test_inline_and_stylesheet_user_select():
    book = linked(
        '<div style="cursor: pointer">'
        '<p class="label">rótulo do controle</p>'
        '<p style="user-select: all">linha inteira</p>'
        "<p>prosa comum</p></div>",
        ".label { user-select: none; }")
    found = book.chapters[0].blocks
    assert selections(found) == [
        ("rótulo do controle", "none"),
        ("linha inteira", "all"),
        ("prosa comum", ""),
    ]
    # The label keeps the container's pointer
    # beside its selection.
    assert found[0].cursor == "pointer"
    html = _block_html(found[0], _segments_html(found[0].segments))
    assert "user-select:none" in html
    html = _block_html(found[1], _segments_html(found[1].segments))
    assert "user-select:all" in html


def test_values_ride_canonically_and_resets_alone():
    found = blocks(
        '<p style="user-select: NONE">maiúsculas</p>'
        '<p style="user-select:  contain  ">contido</p>'
        '<p style="user-select: text">selecionável</p>'
        '<p style="user-select: auto">comum</p>'
        '<p style="user-select: initial">inicial</p>'
        '<p style="user-select: unset">desfeito</p>')
    assert selections(found) == [
        # The keywords are case-insensitive in
        # CSS and ride in their canonical
        # lowercase form.
        ("maiúsculas", "none"),
        ("contido", "contain"),
        # A stated text is a value of this
        # property: the book insists the
        # words stay selectable.
        ("selecionável", "text"),
        # Auto is the initial value: the
        # browser's own choice, riding as no
        # stated selection, as initial does;
        # unset states the initial value too,
        # as the property does not inherit,
        # so it rides as none either.
        ("comum", ""),
        ("inicial", ""),
        ("desfeito", ""),
    ]


def test_cascade_specificity_source_order_and_important():
    book = linked(
        '<p class="x" style="user-select: auto">um</p>'
        '<p class="y" style="user-select: auto">dois</p>'
        '<p class="y" style="user-select: auto '
        '!important">três</p>'
        '<p id="z" class="x">quatro</p>'
        '<p class="late">cinco</p>'
        '<p class="early">seis</p>'
        '<p style="user-select: none; '
        'user-select: all">sete</p>'
        '<p style="user-select: none; '
        'user-select: bogus">oito</p>'
        '<p style="user-select: none; '
        'user-select: url(x)">nove</p>'
        '<p class="imp" style="user-select: auto">dez</p>',
        ".x { user-select: none; }"
        ".y { user-select: all !important; }"
        "#z { user-select: contain; }"
        ".late { user-select: auto; }"
        ".late { user-select: none; }"
        ".early { user-select: none; }"
        ".early { user-select: auto; }"
        ".imp { user-select: text !important; }")
    assert selections(book.chapters[0].blocks) == [
        # A stated auto overrides the stylesheet
        # selection.
        ("um", ""),
        # A stylesheet !important beats a normal
        # inline auto; an inline !important
        # beats everything.
        ("dois", "all"),
        ("três", ""),
        # An id rule beats a class rule.
        ("quatro", "contain"),
        # Equal specificity: the later rule in
        # source order wins, reset included.
        ("cinco", "none"),
        ("seis", ""),
        # Within one block the last valid
        # statement wins; an unread one states
        # nothing and the earlier selection
        # stands.
        ("sete", "all"),
        ("oito", "none"),
        ("nove", "none"),
        # A stylesheet !important beats a normal
        # inline reset too.
        ("dez", "text"),
    ]


def test_resets_and_inherit():
    found = blocks(
        '<div style="user-select: none">'
        '<p style="user-select: inherit">herda</p>'
        '<p style="user-select: unset">desfaz</p>'
        '<p style="user-select: initial">reinicia</p>'
        '<p style="user-select: auto">comum</p>'
        '<p style="user-select: text">próprio</p>'
        "</div>"
        '<p style="user-select: inherit">sem pai</p>')
    assert selections(found) == [
        # The selection is carried at block
        # level: inherit takes the container's
        # stamped selection; a stated reset
        # removes only the block's own
        # selection, not the container's —
        # which is what auto resolves to under
        # a none parent in a browser anyway,
        # unset stating the initial auto here
        # as the property does not inherit.
        ("herda", "none"),
        ("desfaz", "none"),
        ("reinicia", "none"),
        ("comum", "none"),
        # A block's own text escapes the none
        # container whole, as in a browser.
        ("próprio", "text"),
        ("sem pai", ""),
    ]


def test_nested_inherit_and_own_value_inside_container():
    found = blocks(
        '<div style="user-select: none">'
        '<div style="user-select: inherit">'
        "<p>aninhado</p></div>"
        '<div style="user-select: auto">'
        '<p style="user-select: inherit">herda perto</p>'
        '<p style="user-select: all">próprio</p>'
        "</div></div>")
    assert selections(found) == [
        # A container's own inherit resolves
        # against the container around it
        # before it stamps the blocks inside.
        ("aninhado", "none"),
        # A nearer container stating only the
        # reset states no selection of its
        # own, so the outer container's
        # selection still stamps the blocks
        # inside it, and a block's own
        # selection stands beside it.
        ("herda perto", "none"),
        ("próprio", "all"),
    ]


def test_container_stamps_inner_blocks():
    book = linked(
        '<div class="panels"><p>dentro um</p>'
        '<p style="user-select: auto">próprio</p>'
        '<div style="user-select: contain">'
        "<p>aninhado</p></div></div>"
        "<p>fora</p>",
        ".panels { user-select: none; }")
    assert selections(book.chapters[0].blocks) == [
        # A container's selection is stamped on
        # each block inside it; a block's own
        # reset removes only its own
        # selection, not the container's, and
        # the nearest stated selection wins
        # whole.
        ("dentro um", "none"),
        ("próprio", "none"),
        ("aninhado", "contain"),
        ("fora", ""),
    ]


def test_list_details_and_figure():
    found = blocks(
        '<ul style="user-select: none">'
        "<li>item um</li>"
        '<li style="user-select: auto">item dois</li>'
        "</ul>"
        '<details style="user-select: contain">'
        "<summary>rótulo</summary><p>dentro</p>"
        "</details>"
        '<figure style="user-select: all">'
        "<figcaption>legenda</figcaption></figure>")
    items = [(block.kind, str(block), block.user_select)
             for block in found
             if block.kind == "li"]
    assert items == [
        ("li", "item um", "none"),
        # The item's own reset removes only its
        # own selection, not the list's.
        ("li", "item dois", "none"),
    ]
    inner = []
    for block in found:
        for group in (getattr(block, "summary_blocks", []),
                      getattr(block, "blocks", []),
                      getattr(block, "ordered_blocks", [])):
            inner.extend(
                (str(part), part.user_select)
                for part in group
                if isinstance(part, EpubParagraph))
    assert inner == [
        ("rótulo", "contain"),
        ("dentro", "contain"),
        ("legenda", "all"),
    ]


def test_hostile_and_unread_values_state_nothing():
    found = blocks(
        '<p style="user-select: url(x)">imagem</p>'
        '<p style="user-select: none text">duas</p>'
        '<p style="user-select: auto none">'
        "auto ao lado</p>"
        '<p style="user-select: inherit none">'
        "global ao lado</p>"
        '<p style="user-select: 2px">comprimento</p>'
        '<p style="user-select: revert">revertido</p>'
        '<p style="user-select: var(--a)">variável</p>'
        '<p style="user-select: calc(none)">'
        "calculado</p>"
        '<p style="-webkit-user-select: none">'
        "prefixo</p>"
        '<p style="cursor: pointer">'
        "ponteiro</p>"
        '<p style="user-select: ">vazio</p>'
        '<p style="user-select: bogus">desconhecido</p>'
        '<p style="user-select: none; '
        'user-select: bogus">antes válido</p>'
        '<p>antes <span style="user-select: none">'
        "meio</span> depois</p>"
        '<p>antes <img src="x.png" alt="figura" '
        'style="user-select: none"/> depois</p>'
        '<table style="user-select: none"><tr>'
        '<td style="user-select: none">célula</td>'
        "</tr></table>")
    assert selections(found) == [
        # One invalid component invalidates the
        # whole declaration, as in CSS; a
        # vendor-prefixed spelling is not read
        # either, and nothing is fetched.
        ("imagem", ""),
        ("duas", ""),
        ("auto ao lado", ""),
        ("global ao lado", ""),
        ("comprimento", ""),
        ("revertido", ""),
        ("variável", ""),
        ("calculado", ""),
        ("prefixo", ""),
        # The pointer shape is not read here;
        # only the selection is.
        ("ponteiro", ""),
        ("vazio", ""),
        ("desconhecido", ""),
        ("antes válido", "none"),
        # A selection on an inline element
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
        'style="user-select: none"><head>'
        "<title>Capítulo</title></head>"
        '<body style="user-select: none">'
        "<p>prosa</p>"
        '<p style="user-select: none">quadro</p>'
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", xhtml)]))
    assert selections(book.chapters[0].blocks) == [
        # The page's own frame is the reader's
        # to choose: a book cannot make the
        # whole chapter unselectable from the
        # frame.
        ("prosa", ""),
        ("quadro", "none"),
    ]


def test_reader_revalidates_a_forged_block_value():
    assert normalize_user_select("none") == "none"
    assert normalize_user_select(" ALL ") == "all"
    assert normalize_user_select("auto") == ""
    assert normalize_user_select("initial") == ""
    assert normalize_user_select("unset") == ""
    assert normalize_user_select("inherit") == ""
    assert normalize_user_select("revert") == ""
    assert normalize_user_select("-webkit-none") == ""
    assert normalize_user_select(
        "none; background:url(x)") == ""
    assert normalize_user_select(None) == ""
    assert _user_select_declarations(
        EpubParagraph("x", user_select="none")) == [
            "user-select:none"]
    assert _user_select_declarations(
        EpubParagraph("x")) == []
    # A hand-built block carrying hostile text
    # can only ever produce the canonical
    # keyword.
    forged = SimpleNamespace(
        user_select="none; } body { display:none")
    assert _user_select_declarations(forged) == []
    forged = SimpleNamespace(user_select="CONTAIN")
    assert _user_select_declarations(forged) == [
        "user-select:contain"]
    forged = SimpleNamespace(user_select="auto")
    assert _user_select_declarations(forged) == []
    # The print stylesheet still resets every
    # selection, so the emitted declaration
    # never reaches paper and printed words
    # stay selectable and copyable.
    print_block = _STYLE.split("@media print{", 1)[1]
    assert "user-select:auto!important" in print_block


def test_plain_text_and_search_are_unchanged():
    found = blocks(
        '<p style="user-select: none">'
        "palavra procurada</p>")
    assert [str(block) for block in found] == [
        "palavra procurada"]
    assert found[0].user_select == "none"


def test_html_fallback_reads_it_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        "<style>.label { user-select: none; }"
        "</style>"
        "</head><body>"
        '<p class="label">quadro solto'
        '<div style="user-select:contain">'
        "<p>dentro"
        '<p style="user-select:inherit">herda</div>'
        '<div style="user-select:auto">'
        '<ul style="user-select:all">'
        "<li>item aninhado</ul></div>"
        '<ul style="user-select:none">'
        "<li>item solto"
        "<li>outro item</ul>"
        "<p>fora</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block), block.user_select)
            for block in book.chapters[0].blocks] == [
        ("p", "quadro solto", "none"),
        ("p", "dentro", "contain"),
        # An inherit in the fallback takes the
        # container's selection the same way.
        ("p", "herda", "contain"),
        # The list inside the container states
        # the selection the container's reset
        # does not, so the item carries it.
        ("li", "item aninhado", "all"),
        ("li", "item solto", "none"),
        ("li", "outro item", "none"),
        ("p", "fora", ""),
    ]
