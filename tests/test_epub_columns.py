"""EPUB CSS multi-column layout: a passage the book sets
in two or three columns (a reference work, a newspaper, an
index) flattened into one wide column in the reader. The
reader now reads ``column-count``/``column-width`` and the
``columns`` shorthand from inline styles and the chapter's
stylesheets under the same cascade, reduced to an
allowlisted kind on each block the container holds, and
shows consecutive blocks of one kind inside one fixed
multi-column box; a stated ``1``/``auto`` resets a
stylesheet value on the same element, hostile values state
nothing, and no CSS text reaches the page. Column
properties do not inherit: they apply to the block
container, so the innermost stated container wins for the
blocks inside it and a nested ``1``/``auto`` does not undo
an enclosing container's columns."""

from cypherlibrary import Node, extract_epub_text
from cypherlibrary.epub_text import (
    EpubCell, EpubParagraph)
from cypherlibrary.reader import (
    Reader, _columns_declarations, _row_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def kept(book):
    return [(str(block), block.kind, block.columns)
            for block in book.chapters[0].blocks]


def test_inline_container_and_single_block():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<div style="column-count: 2">'
        "<p>verbete um</p><p>verbete dois</p></div>"
        '<p style="column-count: 3">passagem longa</p>'
        "<p>Depois.</p>",
    ))]))
    assert kept(book) == [
        ("verbete um", "p", "2"),
        ("verbete dois", "p", "2"),
        ("passagem longa", "p", "3"),
        ("Depois.", "p", ""),
    ]
    assert book.chapters[0].paragraphs[0] == "verbete um"


def test_stylesheet_shorthand_width_and_clamp():
    book = linked(
        '<div class="index"><p>verbete um</p>'
        "<p>verbete dois</p></div>"
        '<p class="paper">jornal</p>'
        '<p class="wide">largura</p>'
        '<p class="both">ambos</p>'
        '<p class="many">muitas</p>',
        ".index { columns: 2; }"
        ".paper { columns: 18em 3; }"
        ".wide { column-width: 200px; }"
        ".both { column-count: 2; column-width: 20em; }"
        ".many { column-count: 6; }")
    # The shorthand's count, the shorthand's width+count,
    # a width alone bucketed (200px is about 12.5em), a
    # count with a stated width step, and a stated six
    # clamped to the four this reader can hold.
    assert [(text, kind) for text, _k, kind in kept(book)] == [
        ("verbete um", "2"), ("verbete dois", "2"),
        ("jornal", "3w18"), ("largura", "w14"),
        ("ambos", "2w18"), ("muitas", "4"),
    ]
    reader = Reader(Node(name="columns-shelf"))
    state = {"budget": 1000, "truncated": False, "cut": False}
    html = reader._epub_blocks_html(
        book.chapters[0].blocks, "work", state)
    assert html == (
        '<div style="column-count:2;column-width:14em;'
        'column-gap:2em"><p>verbete um</p>'
        "<p>verbete dois</p></div>"
        '<div style="column-count:3;column-width:18em;'
        'column-gap:2em"><p>jornal</p></div>'
        '<div style="column-count:4;column-width:14em;'
        'column-gap:2em"><p>largura</p></div>'
        '<div style="column-count:2;column-width:18em;'
        'column-gap:2em"><p>ambos</p></div>'
        '<div style="column-count:4;column-width:14em;'
        'column-gap:2em"><p>muitas</p></div>')


def test_cascade_reset_and_declaration_order():
    book = linked(
        '<p class="x" style="column-count: 1">Um.</p>'
        '<p class="y" style="columns: auto">Dois.</p>'
        '<p class="y" style="column-count: 1 !important">'
        "Três.</p>"
        '<p style="columns: 3; column-count: 2">Quatro.</p>'
        '<p style="column-count: 2; columns: 18em">Cinco.</p>'
        '<p style="column-width: 18em; columns: 2">Seis.</p>'
        '<p class="w" style="column-count: 3">Sete.</p>',
        ".x { column-count: 2; }"
        ".y { column-count: 2 !important; }"
        ".w { column-width: 20em; }")
    # Inline 1 beats the normal rule (Um); sheet
    # !important beats a normal inline reset (Dois);
    # inline !important reset beats everything (Três);
    # a later longhand wins over the shorthand (Quatro);
    # the shorthand resets the count it omits (Cinco,
    # width alone) and the width it omits (Seis); a
    # stylesheet width joins an inline count (Sete).
    assert [(text, kind) for text, _k, kind in kept(book)] == [
        ("Um.", ""), ("Dois.", "2"), ("Três.", ""),
        ("Quatro.", "2"), ("Cinco.", "w18"),
        ("Seis.", "2"), ("Sete.", "3w18"),
    ]


def test_nested_innermost_wins_and_single_inside():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<div style="column-count: 2"><p>externo um</p>'
        '<div style="column-count: 3"><p>interno</p></div>'
        '<p style="column-count: 1">ainda dentro</p>'
        "<p>externo dois</p></div><p>fora</p>",
    ))]))
    # The innermost container's blocks sit in its
    # columns; a nested single-column statement does
    # not undo the enclosing container's columns, as in
    # a browser that block still sits in an outer column.
    assert [(text, kind) for text, _k, kind in kept(book)] == [
        ("externo um", "2"), ("interno", "3"),
        ("ainda dentro", "2"), ("externo dois", "2"),
        ("fora", ""),
    ]


def test_hostile_and_unread_values():
    book = linked(
        '<p style="column-count: 999">Um.</p>'
        '<p style="column-count: -2">Dois.</p>'
        '<p style="column-count: 2.5">Três.</p>'
        '<p style="columns: url(https://example.invalid/x)">'
        "Quatro.</p>"
        '<p style="column-width: calc(10em)">Cinco.</p>'
        '<p style="column-width: 50%">Seis.</p>'
        '<p style="-webkit-column-count: 2">Sete.</p>'
        '<p>a <span style="column-count: 2">inline</span>'
        " fim.</p>"
        '<p style="column-count: 2; '
        'background: url(https://example.invalid/x)">Oito.</p>'
        '<p style="columns: 2 3">Nove.</p>'
        '<p style="column-count: 0">Dez.</p>',
        "body { column-count: 3; }")
    # Huge, negative, fractional, url, expression,
    # percentage, vendor-prefixed, inline-element, and
    # two-count shorthand values state nothing, and the
    # chapter body's own columns are not read; the valid
    # declaration beside a hostile one counts (Oito).
    assert [(text, kind) for text, _k, kind in kept(book)] == [
        ("Um.", ""), ("Dois.", ""), ("Três.", ""),
        ("Quatro.", ""), ("Cinco.", ""), ("Seis.", ""),
        ("Sete.", ""), ("a inline fim.", ""),
        ("Oito.", "2"), ("Nove.", ""), ("Dez.", ""),
    ]
    reader = Reader(Node(name="columns-hostile"))
    state = {"budget": 1000, "truncated": False, "cut": False}
    html = reader._epub_blocks_html(
        book.chapters[0].blocks, "work", state)
    assert "example.invalid" not in html and "url(" not in html


def test_list_table_cell_caption_and_figure():
    book = linked(
        '<ul class="index"><li>item um</li>'
        "<li>item dois</li></ul>"
        "<table><caption class=\"cap\">Legenda</caption>"
        '<tr><td class="cell">célula longa</td>'
        "<td>plain</td></tr></table>"
        '<figure class="fig"><p>conteúdo um</p>'
        "<p>conteúdo dois</p>"
        "<figcaption>legenda</figcaption></figure>"
        '<div class="index"><figure><p>dentro</p>'
        "<figcaption>rótulo</figcaption></figure></div>",
        ".index { column-count: 2; }"
        ".cap { column-count: 3; }"
        ".cell { column-count: 2; }"
        ".fig { column-count: 2; }")
    blocks = book.chapters[0].blocks
    item_one, item_two, caption, row, figure, wrapped = blocks
    assert [block.columns for block in (item_one, item_two)] == [
        "2", "2"]
    assert (str(caption), caption.columns) == ("Legenda", "3")
    assert row.columns == ""
    assert [(cell.text, cell.columns) for cell in row.cells] == [
        ("célula longa", "2"), ("plain", "")]
    assert _row_html(row, "célula longa | plain") == (
        "<tr>"
        '<td style="column-count:2;column-width:14em;'
        'column-gap:2em">célula longa</td>'
        "<td>plain</td></tr>")
    # The figure's own columns stamp its blocks, whose
    # content flows in them; a container around a figure
    # stamps the group itself.
    assert figure.columns == ""
    assert [block.columns
            for block in figure.ordered_blocks] == ["2", "2", "2"]
    assert wrapped.columns == "2"
    assert [block.columns
            for block in wrapped.ordered_blocks] == ["", ""]
    reader = Reader(Node(name="columns-figure"))
    state = {"budget": 1000, "truncated": False, "cut": False}
    assert reader._figure_html(figure, "work", state) == (
        "<figure>"
        '<div style="column-count:2;column-width:14em;'
        'column-gap:2em"><p>conteúdo um</p>'
        "<p>conteúdo dois</p></div>"
        "<figcaption>"
        '<div style="column-count:2;column-width:14em;'
        'column-gap:2em"><p>legenda</p></div>'
        "</figcaption></figure>")


def test_loose_words_and_link_inside_columns():
    book = extract_epub_text(make_book([
        ("c1", "cap1.xhtml", chapter(
            "Capítulo",
            '<div style="column-count: 2">verbete solto<br/>'
            'outro verbete <a href="cap2.xhtml">ver</a></div>'
            "<p>depois</p>")),
        ("c2", "cap2.xhtml", chapter("Dois", "<p>alvo</p>")),
    ]))
    blocks = book.chapters[0].blocks
    assert [(str(block), block.columns) for block in blocks] == [
        ("verbete solto\noutro verbete ver", "2"),
        ("depois", ""),
    ]
    reader = Reader(Node(name="columns-link"))
    state = {"budget": 1000, "truncated": False, "cut": False}
    html = reader._epub_blocks_html(blocks, "work", state)
    assert html.startswith(
        '<div style="column-count:2;column-width:14em;'
        'column-gap:2em"><p')
    assert ">ver</a>" in html and html.endswith("<p>depois</p>")


def test_html_fallback_columns():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.index { column-count: 2; }</style>"
            "</head><body>"
            '<div class="index"><p>verbete um<p>verbete dois</div>'
            '<ul style="column-count: 3"><li>item um'
            "<li>item dois</ul>"
            '<table style="column-count: 2">'
            '<caption style="column-count: 3">legenda</caption>'
            '<tr><td style="column-count: 2">célula'
            "<td>plain</table>"
            '<figure style="column-count: 2"><p>conteúdo'
            "<figcaption>legenda</figure>"
            '<div class="index"><figure><p>dentro'
            "<figcaption>rótulo</figure></div>"
            "<p>fora"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    assert [(str(block), block.columns) for block in blocks] == [
        ("verbete um", "2"), ("verbete dois", "2"),
        ("item um", "3"), ("item dois", "3"),
        ("legenda", "3"), ("célula | plain", "2"),
        ("conteúdo\nlegenda", ""), ("dentro\nrótulo", "2"),
        ("fora", ""),
    ]
    row = blocks[5]
    assert [(cell.text, cell.columns) for cell in row.cells] == [
        ("célula", "2"), ("plain", "")]
    figure = blocks[6]
    assert [block.columns
            for block in figure.ordered_blocks] == ["2", "2"]


def test_reader_rechecks_hand_built_columns():
    # Extraction already reduces the kind to the
    # allowlist; the reader checks again, so a
    # hand-built block/cell can only ever produce the
    # fixed declarations.
    block = EpubParagraph(
        "x", ["x"], columns='2"><script>alert(1)</script>')
    assert block.columns == ""
    assert _columns_declarations(block) == []
    block.columns = '2"><script>alert(1)</script>'
    assert _columns_declarations(block) == []
    block = EpubParagraph("x", ["x"], columns="w18")
    assert _columns_declarations(block) == [
        "column-count:4", "column-width:18em",
        "column-gap:2em"]
    cell = EpubCell(text="x", columns="9")
    assert cell.columns == ""
    assert _columns_declarations(cell) == []
    cell = EpubCell(text="x", columns="3w10")
    assert _columns_declarations(cell) == [
        "column-count:3", "column-width:10em",
        "column-gap:2em"]
    # A hand-built flow mixing kinds groups each run of
    # one kind in its own box and closes it at the cut.
    reader = Reader(Node(name="columns-hand"))
    flow = [EpubParagraph("um", ["um"], columns="2"),
            EpubParagraph("dois", ["dois"], columns="2"),
            EpubParagraph("três", ["três"])]
    state = {"budget": 1000, "truncated": False, "cut": False}
    assert reader._epub_blocks_html(flow, "work", state) == (
        '<div style="column-count:2;column-width:14em;'
        'column-gap:2em"><p>um</p><p>dois</p></div>'
        "<p>três</p>")
