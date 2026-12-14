"""EPUB CSS column fill: a passage the book sets in
columns kept its columns, rule, and gap but always
balanced them, so a stated ``column-fill: auto``
(fill each column in turn) or ``balance-all``
(balance even across a spanner) flattened into the
reader's default. The reader now reads
``column-fill`` on the element stating the columns,
reduced to the allowlisted word riding in the column
kind after any gap; inline styles and the chapter's
stylesheets alike, under the same cascade as the
columns themselves. ``balance`` is the initial value
and rides unstated, but stating it resets a
stylesheet ``auto``; a fill without columns shows
nothing, hostile values state nothing, and no CSS
text reaches the page."""

from cypherlibrary import Node, extract_epub_text
from cypherlibrary.epub_text import EpubParagraph
from cypherlibrary.reader import (
    Reader, _columns_declarations)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def kept(book):
    return [(str(block), block.columns)
            for block in book.chapters[0].blocks]


def reader_html(blocks, name):
    reader = Reader(Node(name=name))
    state = {"budget": 1000, "truncated": False,
             "cut": False}
    return reader._epub_blocks_html(blocks, "work", state)


def test_inline_fill_with_gap_and_rule():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<div style="column-count: 2; column-fill: auto">'
        "<p>verbete um</p><p>verbete dois</p></div>"
        '<p style="columns: 3; column-gap: 0; '
        'column-rule: dotted; column-fill: balance-all">'
        "passagem junta</p>"
        '<p style="column-count: 2; column-fill: balance">'
        "usual</p>"
        "<p>Depois.</p>",
    ))]))
    # The stated fill rides with the container's
    # columns (after the gap and rule where stated);
    # the initial ``balance`` rides unstated.
    assert kept(book) == [
        ("verbete um", "2=auto"),
        ("verbete dois", "2=auto"),
        ("passagem junta", "3:dotted-medium~g0=balance-all"),
        ("usual", "2"),
        ("Depois.", ""),
    ]
    html = reader_html(book.chapters[0].blocks,
                       "column-fill-shelf")
    assert html == (
        '<div style="column-count:2;column-width:14em;'
        'column-gap:2em;column-fill:auto">'
        "<p>verbete um</p><p>verbete dois</p></div>"
        '<div style="column-count:3;column-width:14em;'
        'column-gap:0em;column-rule:medium dotted '
        'currentColor;column-fill:balance-all">'
        "<p>passagem junta</p></div>"
        '<div style="column-count:2;column-width:14em;'
        'column-gap:2em"><p>usual</p></div>'
        "<p>Depois.</p>")


def test_stylesheet_fill_and_balance_reset():
    book = linked(
        '<div class="index"><p>verbete um</p></div>'
        '<p class="index" style="column-fill: balance">'
        "resetado</p>"
        '<p class="forced" style="column-fill: balance">'
        "forçado</p>"
        '<p class="forced" '
        'style="column-fill: balance !important">'
        "vencido</p>"
        '<p class="plain" style="column-fill: auto">'
        "junta</p>",
        ".index { column-count: 2; column-fill: auto; }"
        ".forced { column-count: 2; "
        "column-fill: balance-all !important; }"
        ".plain { column-count: 3; }")
    # Stylesheet fill alike; a stated ``balance``
    # resets a normal sheet ``auto`` (resetado) but
    # not a sheet ``!important`` (forçado), unless the
    # inline reset is itself ``!important`` (vencido);
    # an inline fill joins a sheet count (junta).
    assert kept(book) == [
        ("verbete um", "2=auto"),
        ("resetado", "2"),
        ("forçado", "2=balance-all"),
        ("vencido", "2"),
        ("junta", "3=auto"),
    ]


def test_declaration_order_and_invalid():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p style="column-count: 2; column-fill: auto; '
        'column-fill: balance-all">Um.</p>'
        '<p style="column-count: 2; '
        'column-fill: balance-all; '
        'column-fill: bogus">Dois.</p>'
        '<p style="column-count: 2; column-fill: auto; '
        'column-fill: balance">Três.</p>',
    ))]))
    # The last valid declaration wins; an invalid
    # later declaration resets nothing (Dois).
    assert kept(book) == [
        ("Um.", "2=balance-all"),
        ("Dois.", "2=balance-all"),
        ("Três.", "2"),
    ]


def test_nested_and_fill_without_columns():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<div style="column-count: 2; column-fill: auto">'
        "<p>externo um</p>"
        '<div style="column-count: 3"><p>interno</p></div>'
        '<div style="column-fill: balance-all">'
        "<p>só fill</p></div>"
        "<p>externo dois</p></div>"
        '<p style="column-fill: auto">sem colunas</p>',
    ))]))
    # The innermost columns container's own fill (or
    # stated lack of one) wins for its blocks; a fill
    # stated without columns belongs to no
    # multi-column box, so it neither shows nor undoes
    # the enclosing container's fill.
    assert kept(book) == [
        ("externo um", "2=auto"),
        ("interno", "3"),
        ("só fill", "2=auto"),
        ("externo dois", "2=auto"),
        ("sem colunas", ""),
    ]


def test_hostile_and_unread_values():
    book = linked(
        '<p style="column-count: 2; '
        'column-fill: var(--fill)">Um.</p>'
        '<p style="column-count: 2; '
        'column-fill: -webkit-auto">Dois.</p>'
        '<p style="column-count: 2; '
        '-webkit-column-fill: auto">Três.</p>'
        '<p style="column-count: 2; '
        'column-fill: auto balance">Quatro.</p>'
        '<p style="column-count: 2">a '
        '<span style="column-fill: auto">inline</span>'
        " fim.</p>"
        '<p style="column-count: 2; column-fill: auto; '
        'background: url(https://example.invalid/x)">'
        "Cinco.</p>",
        "body { column-count: 3; column-fill: auto; }")
    # An expression, a vendor-prefixed value or
    # spelling, two values in the longhand, and an
    # inline element's fill state nothing, and the
    # chapter body's own columns and fill are not
    # read; the valid fill beside a hostile
    # declaration counts (Cinco).
    assert kept(book) == [
        ("Um.", "2"), ("Dois.", "2"), ("Três.", "2"),
        ("Quatro.", "2"), ("a inline fim.", "2"),
        ("Cinco.", "2=auto"),
    ]
    html = reader_html(book.chapters[0].blocks,
                       "column-fill-hostile")
    assert "example.invalid" not in html
    assert "url(" not in html and "var(" not in html
    assert html.count("column-fill:auto") == 1


def test_cell_figure_and_hand_built_block():
    book = linked(
        '<table><tr><td class="cell">célula longa</td>'
        "<td>plain</td></tr></table>"
        '<div class="index"><figure class="own">'
        "<p>conteúdo</p><figcaption>legenda</figcaption>"
        "</figure></div>",
        ".cell { column-count: 2; column-fill: auto; }"
        ".index { column-count: 2; }"
        ".own { column-count: 3; "
        "column-fill: balance-all; }")
    row, figure = book.chapters[0].blocks
    # A cell's own fill rides the cell; a figure's
    # own fill is stamped on the blocks inside it.
    assert [(cell.text, cell.columns)
            for cell in row.cells] == [
                ("célula longa", "2=auto"), ("plain", "")]
    assert [block.columns
            for block in figure.ordered_blocks] == [
                "3=balance-all", "3=balance-all"]
    # The reader re-validates the kind: a hand-built
    # block carrying anything else shows no columns.
    block = EpubParagraph(text="x", kind="p",
                          columns="2=auto")
    assert _columns_declarations(block)[-1] == (
        "column-fill:auto")
    for hostile in ("2=evil", "2=auto;position:fixed",
                    "span=auto", "=auto"):
        block = EpubParagraph(text="x", kind="p",
                              columns=hostile)
        assert block.columns == ""
        assert _columns_declarations(block) == []
