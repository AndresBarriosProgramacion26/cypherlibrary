"""EPUB CSS column gap and span: a passage the book
sets in columns kept its columns and rule but always
at the reader's one fixed gap, and a heading or figure
the book sets across every column
(``column-span: all``) was stamped into one column
like the prose around it. The reader now reads
``column-gap`` (and the column component of the
``gap`` shorthand) on the element stating the columns,
bucketed to a few fixed em steps riding in the
allowlisted column kind, and ``column-span`` as the
kind ``span``, which closes the multi-column box so
the block reads at the full width and the columns
resume after it; inline styles and the chapter's
stylesheets alike, under the same cascade as the
columns themselves. The stated length is never kept,
hostile values state nothing, a gap without columns
shows nothing, and no CSS text reaches the page."""

from cypherlibrary import Node, extract_epub_text
from cypherlibrary.epub_text import EpubCell, EpubParagraph
from cypherlibrary.reader import (
    Reader, _columns_declarations, _row_html)

from tests.test_epub_images import PNG
from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def kept(book):
    return [(str(block), block.kind, block.columns)
            for block in book.chapters[0].blocks]


def reader_html(blocks, name):
    reader = Reader(Node(name=name))
    state = {"budget": 1000, "truncated": False,
             "cut": False}
    return reader._epub_blocks_html(blocks, "work", state)


def test_inline_gap_and_spanning_heading():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<div style="column-count: 2; column-gap: 4em">'
        "<p>verbete um</p>"
        '<h2 style="column-span: all">Título largo</h2>'
        "<p>verbete dois</p></div>"
        '<p style="columns: 3; column-gap: 0">'
        "passagem junta</p>"
        "<p>Depois.</p>",
    ))]))
    # The stated gap rides with the container's
    # columns; the spanning heading carries ``span``
    # instead of the container's kind, so it is not
    # stamped into one column.
    assert kept(book) == [
        ("verbete um", "p", "2~g4"),
        ("Título largo", "h2", "span"),
        ("verbete dois", "p", "2~g4"),
        ("passagem junta", "p", "3~g0"),
        ("Depois.", "p", ""),
    ]
    # The box closes for the heading, which reads at
    # the full width, and reopens after it at the
    # stated gap; a zero gap is shown as stated.
    assert reader_html(book.chapters[0].blocks,
                       "column-gap-span-shelf") == (
        '<div style="column-count:2;column-width:14em;'
        'column-gap:4em"><p>verbete um</p></div>'
        "<h4>Título largo</h4>"
        '<div style="column-count:2;column-width:14em;'
        'column-gap:4em"><p>verbete dois</p></div>'
        '<div style="column-count:3;column-width:14em;'
        'column-gap:0em"><p>passagem junta</p></div>'
        "<p>Depois.</p>")


def test_stylesheet_gap_steps_and_span():
    book = linked(
        '<div class="index"><p>verbete um</p>'
        '<h2 class="wide">Título</h2>'
        "<p>verbete dois</p></div>"
        '<p class="tight">junta</p>'
        '<p class="usual">usual</p>'
        '<p class="open">aberta</p>'
        '<p class="huge">enorme</p>'
        '<p class="percent">porcento</p>',
        ".index { columns: 2; column-gap: 3em; }"
        ".wide { column-span: all; }"
        ".tight { column-count: 2; column-gap: 8px; }"
        ".usual { column-count: 2; column-gap: normal; }"
        ".open { column-width: 18em; gap: 1em 4em; }"
        ".huge { column-count: 2; column-gap: 40em; }"
        ".percent { column-count: 2; column-gap: 10%; }")
    # Stylesheet gap and span alike; stated lengths
    # bucketed (8px to the half-em step, ``normal`` to
    # the one-em step, the shorthand's second value
    # the column gap), a huge gap clamped to the
    # widest step, and a percentage reckoned against
    # a nominal container width; never kept as stated.
    assert [(text, kind) for text, _k, kind in kept(book)] == [
        ("verbete um", "2~g3"),
        ("Título", "span"),
        ("verbete dois", "2~g3"),
        ("junta", "2~g05"),
        ("usual", "2~g1"),
        ("aberta", "w18~g4"),
        ("enorme", "2~g4"),
        ("porcento", "2~g4"),
    ]
    html = reader_html(book.chapters[0].blocks,
                       "column-gap-sheet")
    assert "column-gap:3em" in html
    assert "column-gap:0.5em" in html
    assert "column-gap:1em" in html
    assert "40em" not in html and "10%" not in html


def test_gap_shorthand_and_declaration_order():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p style="column-count: 2; gap: 4em">Um.</p>'
        '<p style="column-count: 2; gap: 4em 0">Dois.</p>'
        '<p style="column-count: 2; column-gap: 4em; '
        'gap: 0">Três.</p>'
        '<p style="column-count: 2; gap: 0; '
        'column-gap: 4em">Quatro.</p>'
        '<p style="column-count: 2; '
        'column-gap: 4em; column-gap: 2em">Cinco.</p>'
        '<p style="column-count: 2; column-gap: 2em; '
        'column-gap: bogus">Seis.</p>',
    ))]))
    # One shorthand value states both gaps, two state
    # row then column; the last valid declaration
    # wins, a stated two-em gap is the reader's
    # default step and rides unstated (Cinco), and an
    # invalid later declaration resets nothing (Seis).
    assert [(text, kind) for text, _k, kind in kept(book)] == [
        ("Um.", "2~g4"), ("Dois.", "2~g0"),
        ("Três.", "2~g0"), ("Quatro.", "2~g4"),
        ("Cinco.", "2"), ("Seis.", "2"),
    ]


def test_cascade_reset_and_important():
    book = linked(
        '<p class="x" style="column-gap: 0">Um.</p>'
        '<p class="y" style="column-gap: 0">Dois.</p>'
        '<p class="y" style="column-gap: 0 !important">'
        "Três.</p>"
        '<div class="cols"><h2 class="s" '
        'style="column-span: none">Quatro.</h2>'
        "<p>cinco</p></div>"
        '<div class="cols"><h2 class="t" '
        'style="column-span: none">Seis.</h2>'
        "<p>sete</p></div>"
        '<div class="cols"><h2 class="t" '
        'style="column-span: none !important">Oito.</h2>'
        "<p>nove</p></div>"
        '<p class="z" style="column-count: 3">Dez.</p>',
        ".x { column-count: 2; column-gap: 4em; }"
        ".y { column-count: 2; "
        "column-gap: 4em !important; }"
        ".cols { column-count: 2; column-gap: 3em; }"
        ".s { column-span: all; }"
        ".t { column-span: all !important; }"
        ".z { column-gap: 0; }")
    # Inline zero beats the normal sheet gap (Um);
    # sheet ``!important`` beats a normal inline reset
    # (Dois); inline ``!important`` beats everything
    # (Três); a stated ``none`` resets a sheet ``all``
    # so the heading sits in the columns (Quatro),
    # unless the sheet ``all`` is ``!important``
    # (Seis) and the inline ``none`` is not (Oito); a
    # sheet gap joins an inline count (Dez).
    assert [(text, kind) for text, _k, kind in kept(book)] == [
        ("Um.", "2~g0"), ("Dois.", "2~g4"),
        ("Três.", "2~g0"), ("Quatro.", "2~g3"),
        ("cinco", "2~g3"), ("Seis.", "span"),
        ("sete", "2~g3"), ("Oito.", "2~g3"),
        ("nove", "2~g3"), ("Dez.", "3~g0"),
    ]


def test_nested_gap_span_and_gap_without_columns():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<div style="column-count: 2; column-gap: 4em">'
        "<p>externo um</p>"
        '<div style="column-count: 3"><p>interno</p></div>'
        '<div style="column-gap: 0"><p>só gap</p></div>'
        '<div style="column-span: all"><p>largo um</p>'
        "<p>largo dois</p></div>"
        "<p>externo dois</p></div>"
        '<p style="column-gap: 4em">sem colunas</p>'
        '<p style="column-span: all">largo sozinho</p>',
    ))]))
    # The innermost columns container's own gap (or
    # stated lack of one) wins for its blocks; a gap
    # stated without columns belongs to no
    # multi-column box, so it neither shows nor undoes
    # the enclosing container's gap; a spanning
    # container's blocks all read across the columns;
    # a span with no columns around it simply reads
    # at the full width it already had.
    assert [(text, kind) for text, _k, kind in kept(book)] == [
        ("externo um", "2~g4"),
        ("interno", "3"),
        ("só gap", "2~g4"),
        ("largo um", "span"),
        ("largo dois", "span"),
        ("externo dois", "2~g4"),
        ("sem colunas", ""),
        ("largo sozinho", "span"),
    ]
    html = reader_html(book.chapters[0].blocks,
                       "column-gap-nested")
    assert html.count("column-gap:4em") == 3
    assert html.count("column-gap:2em") == 1
    assert "<p>largo um</p><p>largo dois</p>" in html
    assert html.endswith(
        "<p>sem colunas</p><p>largo sozinho</p>")


def test_gap_with_rule_and_own_columns_spanning():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<div style="column-count: 2; column-gap: 3em">'
        "<p>um</p>"
        '<div style="column-count: 3; column-span: all; '
        'column-rule: dotted; column-gap: 0">'
        "<p>índice</p></div>"
        "<p>dois</p></div>",
    ))]))
    # Gap and rule ride in one kind together; an
    # element stating its own columns and ``all``
    # carries its own kind, which already stands it
    # apart from the enclosing columns.
    assert [(text, kind) for text, _k, kind in kept(book)] == [
        ("um", "2~g3"), ("índice", "3:dotted-medium~g0"),
        ("dois", "2~g3"),
    ]
    html = reader_html(book.chapters[0].blocks,
                       "column-gap-rule")
    assert ("column-gap:0em;column-rule:medium dotted "
            "currentColor") in html


def test_hostile_and_unread_values():
    book = linked(
        '<p style="column-count: 2; '
        'column-gap: url(https://example.invalid/x)">'
        "Um.</p>"
        '<p style="column-count: 2; '
        'column-gap: var(--gap)">Dois.</p>'
        '<p style="column-count: 2; '
        'column-gap: -2em">Três.</p>'
        '<p style="column-count: 2; '
        'column-gap: 3">Quatro.</p>'
        '<p style="column-count: 2; '
        'column-gap: 1em 2em">Cinco.</p>'
        '<p style="column-count: 2; '
        'gap: bogus 0">Seis.</p>'
        '<p style="column-count: 2; '
        '-webkit-column-gap: 4em">Sete.</p>'
        '<div style="column-count: 2">'
        '<h2 style="column-span: var(--span)">Oito.</h2>'
        '<h2 style="-webkit-column-span: all">Nove.</h2>'
        '<h2 style="column-span: 2">Dez.</h2></div>'
        '<p style="column-count: 2">a '
        '<span style="column-gap: 4em; '
        'column-span: all">inline</span> fim.</p>'
        '<p style="column-count: 2; column-gap: 4em; '
        'background: url(https://example.invalid/x)">'
        "Onze.</p>",
        "body { column-count: 3; column-gap: 4em; "
        "column-span: all; }")
    # Url, expression, negative, unitless, two values
    # in the longhand, an invalid row component, a
    # vendor-prefixed spelling, a non-allowlisted span
    # value, and an inline element's gap/span state
    # nothing, and the chapter body's own columns,
    # gap, and span are not read; the valid gap beside
    # a hostile declaration counts (Onze).
    assert [(text, kind) for text, _k, kind in kept(book)] == [
        ("Um.", "2"), ("Dois.", "2"), ("Três.", "2"),
        ("Quatro.", "2"), ("Cinco.", "2"), ("Seis.", "2"),
        ("Sete.", "2"), ("Oito.", "2"), ("Nove.", "2"),
        ("Dez.", "2"), ("a inline fim.", "2"),
        ("Onze.", "2~g4"),
    ]
    html = reader_html(book.chapters[0].blocks,
                       "column-gap-hostile")
    assert "example.invalid" not in html
    assert "url(" not in html and "var(" not in html
    assert html.count("column-gap:4em") == 1


def test_list_table_cell_caption_figure_details_image():
    book = linked(
        '<ul class="index"><li>item um</li>'
        '<li class="wide">item largo</li>'
        "<li>item dois</li></ul>"
        '<div class="index"><table class="wide">'
        "<caption>Legenda</caption>"
        '<tr><td class="cell">célula longa</td>'
        '<td class="wide">plain</td></tr></table></div>'
        '<div class="index"><figure class="wide">'
        "<p>conteúdo</p><figcaption>legenda</figcaption>"
        "</figure></div>"
        '<div class="index"><details class="both">'
        "<summary>rótulo</summary><p>dentro</p>"
        "</details></div>",
        ".index { column-count: 2; column-gap: 3em; }"
        ".wide { column-span: all; }"
        ".cell { column-count: 2; column-gap: 0; }"
        ".both { column-count: 3; column-span: all; "
        "column-gap: 4em; }")
    blocks = book.chapters[0].blocks
    (item_one, item_wide, item_two, caption, row,
     figure, details) = blocks
    # A spanning item reads across the list's columns.
    assert [block.columns for block in (
        item_one, item_wide, item_two)] == [
            "2~g3", "span", "2~g3"]
    # A spanning table's caption and row carry
    # ``span``; a cell's own gap rides the cell, and a
    # span stated on a cell is not read.
    assert (str(caption), caption.columns) == (
        "Legenda", "span")
    assert row.columns == "span"
    assert [(cell.text, cell.columns) for cell in row.cells] == [
        ("célula longa", "2~g0"), ("plain", "")]
    assert _row_html(row, "célula longa | plain") == (
        "<tr>"
        '<td style="column-count:2;column-width:14em;'
        'column-gap:0em">célula longa</td>'
        "<td>plain</td></tr>")
    # A spanning figure carries ``span`` on the group
    # itself, its blocks unstamped; a section stating
    # its own columns and ``all`` carries ``span``
    # while its blocks carry its own kind and gap.
    assert figure.columns == "span"
    assert [block.columns
            for block in figure.ordered_blocks] == ["", ""]
    assert details.columns == "span"
    assert [block.columns for block in
            details.summary_blocks + details.blocks] == [
                "3~g4", "3~g4"]
    html = reader_html(blocks, "column-gap-groups")
    assert "<li>item largo</li>" in html
    assert "column-gap:3em" in html
    # An image inside the gapped columns flows in
    # them, and a spanning image container reads
    # across them.
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter(
            "Capítulo",
            '<div style="column-count: 2; '
            'column-gap: 4em"><p>antes</p>'
            '<p style="column-span: all">'
            '<img src="images/mapa.png" alt="Mapa"/></p>'
            "<p>depois</p></div>"))],
        manifest_extra=(
            '<item id="i1" href="images/mapa.png" '
            'media-type="image/png"/>'),
        files_extra={"OEBPS/images/mapa.png": PNG}))
    assert [getattr(block, "columns", "")
            for block in book.chapters[0].blocks] == [
                "2~g4", "span", "2~g4"]
    html = reader_html(book.chapters[0].blocks,
                       "column-gap-image")
    assert html.startswith(
        '<div style="column-count:2;column-width:14em;'
        'column-gap:4em"><p>antes</p></div><figure><img ')
    assert html.endswith("<p>depois</p></div>")


def test_loose_words_and_link_inside_gapped_columns():
    book = extract_epub_text(make_book([
        ("c1", "cap1.xhtml", chapter(
            "Capítulo",
            '<div style="column-count: 2; '
            'column-gap: 0">verbete solto<br/>'
            'outro verbete <a href="cap2.xhtml">ver</a>'
            '<h2 style="column-span: all">Título</h2>'
            "verbete final</div>"
            "<p>depois</p>")),
        ("c2", "cap2.xhtml", chapter("Dois", "<p>alvo</p>")),
    ]))
    blocks = book.chapters[0].blocks
    assert [(str(block), block.columns) for block in blocks] == [
        ("verbete solto\noutro verbete ver", "2~g0"),
        ("Título", "span"),
        ("verbete final", "2~g0"),
        ("depois", ""),
    ]
    html = reader_html(blocks, "column-gap-link")
    assert html.startswith(
        '<div style="column-count:2;column-width:14em;'
        'column-gap:0em"><p')
    assert ">ver</a>" in html
    assert html.endswith("<p>depois</p>")


def test_html_fallback_column_gap_span():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.index { column-count: 2; "
            "column-gap: 3em; } "
            ".wide { column-span: all; }</style>"
            "</head><body>"
            '<div class="index"><p>verbete um'
            '<h2 class="wide">Título</h2>'
            "<p>verbete dois</div>"
            '<ul style="column-count: 3; '
            'column-gap: normal"><li>item um'
            '<li style="column-span: all">item largo'
            "<li>item dois</ul>"
            '<div style="column-count: 2">'
            "<p>antes"
            '<figure style="column-span: all">'
            "<p>conteúdo<figcaption>legenda</figure>"
            "<p>depois</div>"
            '<table style="column-span: all">'
            "<caption>legenda</caption>"
            '<tr><td style="column-count: 2; '
            'column-gap: 4em">célula'
            '<td style="column-span: all">plain</table>'
            "<p>fora"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    assert [(str(block), block.columns) for block in blocks] == [
        ("verbete um", "2~g3"),
        ("Título", "span"),
        ("verbete dois", "2~g3"),
        ("item um", "3~g1"),
        ("item largo", "span"),
        ("item dois", "3~g1"),
        ("antes", "2"),
        ("conteúdo\nlegenda", "span"),
        ("depois", "2"),
        ("legenda", "span"),
        ("célula | plain", "span"),
        ("fora", ""),
    ]
    row = blocks[10]
    assert [(cell.text, cell.columns) for cell in row.cells] == [
        ("célula", "2~g4"), ("plain", "")]
    rendered = reader_html(blocks, "column-gap-html")
    assert "column-gap:3em" in rendered
    assert "<h4>Título</h4>" in rendered


def test_reader_rechecks_hand_built_gap_span():
    # Extraction already reduces the kind to the
    # allowlist; the reader checks again, so a
    # hand-built block/cell can only ever produce the
    # fixed declarations, and a gap or span without
    # columns produces none.
    block = EpubParagraph(
        "x", ["x"],
        columns='2~g4"><script>alert(1)</script>')
    assert block.columns == ""
    assert _columns_declarations(block) == []
    block.columns = '2~g4"><script>alert(1)</script>'
    assert _columns_declarations(block) == []
    block.columns = "2~g9"
    assert _columns_declarations(block) == []
    block.columns = "~g4"
    assert _columns_declarations(block) == []
    block.columns = "span"
    assert _columns_declarations(block) == []
    block = EpubParagraph("x", ["x"], columns="w18~g05")
    assert _columns_declarations(block) == [
        "column-count:4", "column-width:18em",
        "column-gap:0.5em"]
    cell = EpubCell(text="x", columns="3~huge")
    assert cell.columns == ""
    assert _columns_declarations(cell) == []
    cell = EpubCell(text="x", columns="3w10:dotted-thin~g0")
    assert _columns_declarations(cell) == [
        "column-count:3", "column-width:10em",
        "column-gap:0em",
        "column-rule:thin dotted currentColor"]
    # A hand-built flow mixing gaps and a span groups
    # each run of one kind in its own box, the span
    # reading at the full width between them.
    flow = [EpubParagraph("um", ["um"], columns="2~g4"),
            EpubParagraph("dois", ["dois"], columns="2~g4"),
            EpubParagraph("título", ["título"],
                          columns="span"),
            EpubParagraph("três", ["três"], columns="2"),
            EpubParagraph("quatro", ["quatro"])]
    assert reader_html(flow, "column-gap-hand") == (
        '<div style="column-count:2;column-width:14em;'
        'column-gap:4em"><p>um</p><p>dois</p></div>'
        "<p>título</p>"
        '<div style="column-count:2;column-width:14em;'
        'column-gap:2em"><p>três</p></div>'
        "<p>quatro</p>")
