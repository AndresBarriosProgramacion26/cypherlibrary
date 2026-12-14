"""EPUB CSS orphans/widows: a paragraph a book asks not
to strand one line at a page's or column's foot or
head flattened into the flow, so the reader could
break it leaving a single line behind or carrying a
single line over. The reader now reads ``orphans``
and ``widows`` from inline styles and the chapter's
stylesheets under the same cascade as
``break-inside``, reduced to one allowlisted count
from 1 to 10 on the block, row, cell, or group,
shown as the one fixed declaration each names. Both
properties inherit, so a container's or the
chapter's count holds for the blocks inside it until
a nearer element states its own; the initial value
2 stamps nothing, so a stated ``2``/``initial``
inside a container stating 3 resets the block to
the reader's own default, and ``inherit``/``unset``
keep the inherited count. Zero, a negative,
fractional, huge, or non-integer count states
nothing, a value on an inline element or inside a
cell is not read, and no CSS text reaches the page."""

from cypherlibrary import Node, extract_epub_text
from cypherlibrary.epub_text import (
    EpubCell, EpubDetails, EpubFigure, EpubParagraph)
from cypherlibrary.reader import (
    Reader, _block_html, _orphans_widows_declarations,
    _paragraph_html, _row_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def _html(block):
    return _block_html(block, _paragraph_html(block))


def counted(book):
    return [(str(block), block.kind, block.orphans,
             block.widows)
            for block in book.chapters[0].blocks]


def test_inline_counts_and_inheritance():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<div style="orphans: 3; widows: 4">'
        "<p>Um.</p>"
        '<p style="orphans: 2">Dois.</p>'
        '<div style="orphans: 5"><p>Três.</p></div>'
        "</div>"
        '<p style="orphans: 1; widows: 1">Quatro.</p>'
        "<p>Cinco.</p>",
    ))]))
    # The container's counts are inherited by each
    # block inside it, each property on its own: the
    # stated 2 resets orphans to the initial value
    # (stamping nothing) while widows still inherits,
    # and the inner container's 5 replaces the outer
    # 3 for its block alone. The plain text search
    # reads is unchanged.
    assert counted(book) == [
        ("Um.", "p", "3", "4"),
        ("Dois.", "p", "", "4"),
        ("Três.", "p", "5", "4"),
        ("Quatro.", "p", "1", "1"),
        ("Cinco.", "p", "", ""),
    ]
    assert book.chapters[0].paragraphs[0] == "Um."
    blocks = book.chapters[0].blocks
    assert _html(blocks[0]) == (
        '<p style="orphans:3;widows:4">Um.</p>')
    assert _html(blocks[1]) == (
        '<p style="widows:4">Dois.</p>')
    assert _html(blocks[4]) == "<p>Cinco.</p>"


def test_keywords_reset_and_keep_inherited():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<div style="orphans: 3; widows: 4">'
        '<p style="orphans: initial; widows: inherit">'
        "Um.</p>"
        '<p style="orphans: unset; widows: initial">'
        "Dois.</p>"
        "</div>",
    ))]))
    # ``initial`` is the initial 2, stamping nothing;
    # ``inherit`` and ``unset`` (both properties
    # inherit) keep the container's count.
    assert counted(book) == [
        ("Um.", "p", "", "4"),
        ("Dois.", "p", "3", ""),
    ]


def test_stylesheet_list_table_and_groups():
    book = linked(
        '<ul class="keep"><li>item um</li>'
        '<li style="widows: 1">item dois</li></ul>'
        '<table class="keep">'
        "<caption>Legenda da tabela</caption>"
        '<tbody style="orphans: 5"><tr>'
        '<td class="own">célula</td><td>plain</td></tr>'
        "</tbody></table>"
        '<figure class="keep"><p>conteúdo</p>'
        "<figcaption>legenda</figcaption></figure>"
        '<details class="keep"><summary>rótulo</summary>'
        "<p>dentro</p></details>",
        ".keep { orphans: 3; widows: 4; }"
        ".own { orphans: 1; }")
    item_one, item_two, caption, row, figure, \
        details = book.chapters[0].blocks
    assert [(block.orphans, block.widows) for block in (
        item_one, item_two, caption)] == [
        ("3", "4"), ("3", "1"), ("3", "4")]
    # The row group's count rides the row; the cell's
    # own rides the cell alone, the other cell
    # inheriting the group's.
    assert (row.orphans, row.widows) == ("5", "4")
    assert [(cell.text, cell.orphans, cell.widows)
            for cell in row.cells] == [
        ("célula", "1", "4"), ("plain", "5", "4")]
    assert _row_html(row, _paragraph_html(row)) == (
        '<tr style="orphans:5;widows:4">'
        '<td style="orphans:1;widows:4">célula</td>'
        '<td style="orphans:5;widows:4">plain</td></tr>')
    # The groups carry their own counts on the group,
    # and each block inside carries them too.
    assert (figure.orphans, figure.widows) == ("3", "4")
    assert [(block.orphans, block.widows)
            for block in figure.ordered_blocks] == [
        ("3", "4"), ("3", "4")]
    assert (details.orphans, details.widows) == ("3", "4")
    reader = Reader(Node(name="orphans-widows-shelf"))
    state = {"budget": 1000, "truncated": False, "cut": False}
    assert reader._figure_html(figure, "work", state) == (
        '<figure style="orphans:3;widows:4">'
        '<p style="orphans:3;widows:4">conteúdo</p>'
        '<figcaption><p style="orphans:3;widows:4">'
        "legenda</p></figcaption></figure>")
    state = {"budget": 1000, "truncated": False, "cut": False}
    assert reader._details_html(details, "work", state) == (
        '<details style="orphans:3;widows:4">'
        '<summary><span style="orphans:3;widows:4">rótulo'
        '</span></summary>'
        '<p style="orphans:3;widows:4">dentro</p></details>')


def test_cascade_and_unread_values():
    book = linked(
        '<p class="x" style="orphans: 2">Um.</p>'
        '<p class="y" style="orphans: 2">Dois.</p>'
        '<p class="y" style="orphans: 2 !important">'
        "Três.</p>"
        '<p style="orphans: 0; widows: -1">Quatro.</p>'
        '<p style="orphans: 3.5; widows: 11">Cinco.</p>'
        '<p style="orphans: 3; orphans: bogus; '
        'widows: 999999999999999999999999">Seis.</p>'
        '<p>a <span style="orphans: 5">inline</span>'
        " fim.</p>"
        '<p style="orphans: +4; widows: 03; '
        'background: url(https://example.invalid/x)">'
        "Sete.</p>"
        '<div style="orphans: 5">'
        '<p class="x" style="orphans: inherit">Oito.</p>'
        "</div>",
        ".x { orphans: 3; widows: 3; }"
        ".y { orphans: 4 !important; }")
    # Inline 2 beats the normal rule (Um); sheet
    # !important beats a normal inline 2 (Dois);
    # inline !important 2 beats everything (Três);
    # zero, negative, fractional, past the cap of 10,
    # and huge counts state nothing (Quatro, Cinco,
    # Seis's widows); within one style the last valid
    # declaration wins, an invalid one resetting
    # nothing (Seis); an inline element states
    # nothing; a signed or zero-padded integer is the
    # count it names, beside a hostile declaration
    # (Sete); a stated ``inherit`` beats the
    # stylesheet's count and keeps the container's
    # (Oito).
    assert [(text, orphans, widows)
            for text, _kind, orphans, widows
            in counted(book)] == [
        ("Um.", "", "3"), ("Dois.", "4", ""),
        ("Três.", "", ""), ("Quatro.", "", ""),
        ("Cinco.", "", ""), ("Seis.", "3", ""),
        ("a inline fim.", "", ""), ("Sete.", "4", "3"),
        ("Oito.", "5", "3"),
    ]
    html = _html(book.chapters[0].blocks[7])
    assert "example.invalid" not in html and "url(" not in html


def test_loose_container_words_and_cell_block():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        "<p>antes "
        '<span style="orphans: 5">inline</span>'
        " depois</p>"
        '<div style="orphans: 3; widows: 4">verso solto<br/>'
        "outro verso</div>"
        "<p>depois da estrofe</p>"
        "<table><tr>"
        '<td><p style="orphans: 5">dentro</p></td>'
        "</tr></table>",
    ))]))
    # A container with only inline words flushes as
    # its own block carrying its counts, so the words
    # around it do not; a count stated on a block
    # inside a cell is not read — the cell is one
    # place in the grid.
    assert counted(book) == [
        ("antes inline depois", "p", "", ""),
        ("verso solto\noutro verso", "p", "3", "4"),
        ("depois da estrofe", "p", "", ""),
        ("dentro", "tr", "", ""),
    ]
    assert [(cell.text, cell.orphans)
            for cell in book.chapters[0].blocks[3].cells] == [
        ("dentro", "")]


def test_chapter_html_and_body_counts():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml",
        '<?xml version="1.0"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'style="orphans: 3">'
        "<head><title>Capítulo</title></head>"
        '<body style="widows: 4"><p>Um.</p>'
        '<p style="orphans: 2; widows: 2">Dois.</p>'
        "</body></html>")]))
    # Both properties inherit, so counts stated on
    # the chapter's html/body hold for every block
    # that states none nearer.
    assert counted(book) == [
        ("Um.", "p", "3", "4"),
        ("Dois.", "p", "", ""),
    ]


def test_html_fallback_orphans_widows():
    html = ("<html style=\"orphans: 3\">"
            "<head><title>Capítulo</title>"
            "<style>.keep { orphans: 3; widows: 4; }</style>"
            "</head><body style=\"widows: 5\">"
            '<div class="keep"><p>linha um'
            '<p style="orphans: 2">linha dois</div>'
            '<p style="widows: 1">Parágrafo'
            '<ul class="keep">'
            "<li>item um<li>item dois</ul>"
            '<table class="keep">'
            '<tbody style="orphans: 5"><tr>'
            '<td style="widows: 1">célula'
            "<td>plain</table>"
            '<figure class="keep"><p>conteúdo'
            "<figcaption>legenda</figure>"
            '<details class="keep"><summary>rótulo</summary>'
            "<p>dentro</details>"
            "<p>fim"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    assert [(str(block), block.orphans, block.widows)
            for block in book.chapters[0].blocks] == [
        ("linha um", "3", "4"),
        ("linha dois", "", "4"),
        ("Parágrafo", "3", "1"),
        ("item um", "3", "4"),
        ("item dois", "3", "4"),
        ("célula | plain", "5", "4"),
        ("conteúdo\nlegenda", "3", "4"),
        ("rótulo\ndentro", "3", "4"),
        # The chapter's own counts again once every
        # container has closed.
        ("fim", "3", "5"),
    ]
    row = book.chapters[0].blocks[5]
    assert [(cell.text, cell.orphans, cell.widows)
            for cell in row.cells] == [
        ("célula", "5", "1"), ("plain", "5", "4")]


def test_reader_rechecks_hand_built_counts():
    # Extraction already reduces each count to the
    # allowlist; the reader checks again, so a
    # hand-built block/cell/group can only ever
    # produce the fixed declarations.
    block = EpubParagraph(
        "x", ["x"],
        orphans='3"><script>alert(1)</script>',
        widows="2")
    assert (block.orphans, block.widows) == ("", "")
    assert _orphans_widows_declarations(block) == []
    block.orphans = '3"><script>alert(1)</script>'
    block.widows = "10"
    assert _orphans_widows_declarations(block) == [
        "widows:10"]
    block = EpubParagraph("x", ["x"], orphans="3",
                          widows="11")
    assert (block.orphans, block.widows) == ("3", "")
    assert _orphans_widows_declarations(block) == [
        "orphans:3"]
    cell = EpubCell(text="x", orphans="0", widows="4")
    assert (cell.orphans, cell.widows) == ("", "4")
    assert _orphans_widows_declarations(cell) == [
        "widows:4"]
    figure = EpubFigure(
        [EpubParagraph("legenda")],
        [EpubParagraph("conteúdo")], 1,
        orphans="3", widows="4")
    assert _orphans_widows_declarations(figure) == [
        "orphans:3", "widows:4"]
    details = EpubDetails(
        [EpubParagraph("rótulo")], [EpubParagraph("dentro")],
        orphans="bogus", widows="1")
    assert (details.orphans, details.widows) == ("", "1")
    assert _orphans_widows_declarations(details) == [
        "widows:1"]
