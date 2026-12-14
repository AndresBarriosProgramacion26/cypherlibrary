"""EPUB CSS break-inside: a stanza, figure, quotation,
row group, or cell a book asks not to split across pages
or columns flattened into the flow, so the reader could
break it wherever the page or column ended. The reader
now reads ``break-inside`` (and the legacy
``page-break-inside`` alias of ``avoid``) from inline
styles and the chapter's stylesheets under the same
cascade as ``break-before``, reduced to the allowlisted
``avoid``/``avoid-page``/``avoid-column`` word on the
block, row, cell, or group, shown as the one fixed
declaration it names; ``auto`` resets a stylesheet value
on the same element, ``avoid-region`` and a value on an
inline element or inside a cell are not read, and no CSS
text reaches the page. Break-inside does not inherit and
the reader has no container box, so a container's value
is carried to each block inside it — each block is kept
whole, though a break between two blocks of a
multi-block container can still fall there."""

from cypherlibrary import Node, extract_epub_text
from cypherlibrary.epub_text import (
    EpubCell, EpubDetails, EpubFigure, EpubParagraph)
from cypherlibrary.reader import (
    Reader, _block_html, _break_inside_declarations,
    _paragraph_html, _row_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def _html(block):
    return _block_html(block, _paragraph_html(block))


def kept(book):
    return [(str(block), block.kind, block.break_inside)
            for block in book.chapters[0].blocks]


def test_inline_blockquote_paragraph_and_legacy_alias():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<blockquote style="break-inside: avoid">'
        "<p>linha um da estrofe</p><p>linha dois</p>"
        "</blockquote>"
        '<p style="break-inside: avoid-page">'
        "Parágrafo que não deve partir.</p>"
        '<pre style="page-break-inside: avoid">verso\nverso</pre>'
        "<p>Depois.</p>",
    ))]))
    # The quotation's ask is carried to each block inside
    # it; the plain text search reads is unchanged.
    assert kept(book) == [
        ("linha um da estrofe", "blockquote", "avoid"),
        ("linha dois", "blockquote", "avoid"),
        ("Parágrafo que não deve partir.", "p", "avoid-page"),
        ("verso\nverso", "pre", "avoid"),
        ("Depois.", "p", ""),
    ]
    assert book.chapters[0].paragraphs[0] == (
        "linha um da estrofe")
    blocks = book.chapters[0].blocks
    assert _html(blocks[0]) == (
        '<blockquote style="break-inside:avoid">'
        "<p>linha um da estrofe</p></blockquote>")
    assert _html(blocks[2]) == (
        '<p style="break-inside:avoid-page">'
        "Parágrafo que não deve partir.</p>")


def test_stylesheet_stanza_list_table_and_groups():
    book = linked(
        '<div class="stanza"><p>verso um</p><p>verso dois</p>'
        "</div>"
        '<ul class="keep"><li>item um</li><li>item dois</li></ul>'
        "<table><caption>Legenda da tabela</caption>"
        '<tbody class="keep"><tr>'
        '<td class="page">célula</td><td>plain</td></tr>'
        "</tbody></table>"
        '<figure class="keep"><p>conteúdo</p>'
        '<figcaption class="page">legenda</figcaption></figure>'
        '<details class="keep"><summary>rótulo</summary>'
        "<p>dentro</p></details>",
        ".stanza { break-inside: avoid-column; }"
        ".keep { break-inside: avoid; }"
        ".page { break-inside: avoid-page; }")
    stanza_one, stanza_two, item_one, item_two, caption, \
        row, figure, details = book.chapters[0].blocks
    assert [block.break_inside for block in (
        stanza_one, stanza_two, item_one, item_two)] == [
        "avoid-column", "avoid-column", "avoid", "avoid"]
    # The row group's ask rides the row; the cell's own
    # rides the cell alone, and the caption states none.
    assert (str(caption), caption.break_inside) == (
        "Legenda da tabela", "")
    assert row.break_inside == "avoid"
    assert [(cell.text, cell.break_inside)
            for cell in row.cells] == [
        ("célula", "avoid-page"), ("plain", "")]
    assert _row_html(row, _paragraph_html(row)) == (
        '<tr style="break-inside:avoid">'
        '<td style="break-inside:avoid-page">célula</td>'
        "<td>plain</td></tr>")
    # The groups carry their own ask on the group, and
    # each block inside carries it too.
    assert figure.break_inside == "avoid"
    assert [block.break_inside
            for block in figure.ordered_blocks] == [
        "avoid", "avoid"]
    assert details.break_inside == "avoid"
    reader = Reader(Node(name="break-inside-shelf"))
    state = {"budget": 1000, "truncated": False, "cut": False}
    assert reader._figure_html(figure, "work", state) == (
        '<figure style="break-inside:avoid">'
        '<p style="break-inside:avoid">conteúdo</p>'
        '<figcaption><p style="break-inside:avoid">'
        "legenda</p></figcaption></figure>")
    state = {"budget": 1000, "truncated": False, "cut": False}
    assert reader._details_html(details, "work", state) == (
        '<details style="break-inside:avoid">'
        '<summary><span style="break-inside:avoid">rótulo'
        '</span></summary><p style="break-inside:avoid">'
        "dentro</p></details>")


def test_container_union_and_auto_inside_container():
    book = linked(
        '<div class="column"><p class="page">ambos</p>'
        '<p style="break-inside: auto">ainda dentro</p></div>'
        "<p>fora</p>",
        ".column { break-inside: avoid-column; }"
        ".page { break-inside: avoid-page; }")
    # Avoiding a page break and a column break together
    # is ``avoid``; a stated ``auto`` inside the container
    # does not undo the container's ask, and the block
    # after it states nothing.
    assert kept(book) == [
        ("ambos", "p", "avoid"),
        ("ainda dentro", "p", "avoid-column"),
        ("fora", "p", ""),
    ]


def test_cascade_and_unread_values():
    book = linked(
        '<p class="x" style="break-inside: auto">Um.</p>'
        '<p class="y" style="break-inside: auto">Dois.</p>'
        '<p class="y" style="break-inside: auto !important">'
        "Três.</p>"
        '<p style="break-inside: avoid-region">Quatro.</p>'
        '<p style="page-break-inside: avoid-page">Cinco.</p>'
        '<p>a <span style="break-inside: avoid">inline</span>'
        " fim.</p>"
        '<p style="break-inside: avoid; '
        'background: url(https://example.invalid/x)">Seis.</p>'
        '<p style="break-inside: avoid; break-inside: bogus; '
        'page-break-inside: auto">Sete.</p>'
        '<p style="page-break-inside: avoid; '
        'break-inside: avoid-column">Oito.</p>',
        ".x { break-inside: avoid; }"
        ".y { break-inside: avoid !important; }")
    # Inline auto beats the normal rule (Um); sheet
    # !important beats a normal inline auto (Dois);
    # inline !important auto beats everything (Três);
    # avoid-region, the legacy name stating a modern
    # value, and an inline element state nothing
    # (Quatro, Cinco, inline); the valid declaration
    # beside a hostile one counts (Seis); within one
    # style the last valid declaration wins, the legacy
    # alias included (Sete, Oito).
    assert [(text, stated) for text, _kind, stated
            in kept(book)] == [
        ("Um.", ""), ("Dois.", "avoid"), ("Três.", ""),
        ("Quatro.", ""), ("Cinco.", ""),
        ("a inline fim.", ""), ("Seis.", "avoid"),
        ("Sete.", ""), ("Oito.", "avoid-column"),
    ]
    html = _html(book.chapters[0].blocks[6])
    assert "example.invalid" not in html and "url(" not in html


def test_loose_container_words_and_table_caption():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        "<p>antes "
        '<span style="break-inside: avoid">inline</span>'
        " depois</p>"
        '<div style="break-inside: avoid">verso solto<br/>'
        "outro verso</div>"
        "<p>depois da estrofe</p>"
        '<table style="break-inside: avoid-page">'
        '<caption style="break-inside: avoid-column">'
        "legenda</caption>"
        "<tr><td>linha</td></tr></table>",
    ))]))
    # A container with only inline words flushes as its
    # own block carrying the ask, so the words around it
    # do not; the table's ask rides its row, and the
    # caption's own joins it.
    assert kept(book) == [
        ("antes inline depois", "p", ""),
        ("verso solto\noutro verso", "p", "avoid"),
        ("depois da estrofe", "p", ""),
        ("legenda", "p", "avoid"),
        ("linha", "tr", "avoid-page"),
    ]


def test_html_fallback_break_inside():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.keep { break-inside: avoid; }</style>"
            "</head><body>"
            '<div class="keep"><p>linha um<p>linha dois</div>'
            '<p style="break-inside: avoid-page">Parágrafo'
            '<ul style="break-inside: avoid-column">'
            "<li>item um<li>item dois</ul>"
            '<table><tbody style="break-inside: avoid">'
            '<tr><td style="break-inside: avoid-page">célula'
            "<td>plain</table>"
            '<figure style="break-inside: avoid"><p>conteúdo'
            "<figcaption>legenda</figure>"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    assert [(str(block), block.break_inside)
            for block in blocks] == [
        ("linha um", "avoid"), ("linha dois", "avoid"),
        ("Parágrafo", "avoid-page"),
        ("item um", "avoid-column"),
        ("item dois", "avoid-column"),
        ("célula | plain", "avoid"),
        ("conteúdo\nlegenda", "avoid"),
    ]
    row = blocks[5]
    assert [(cell.text, cell.break_inside)
            for cell in row.cells] == [
        ("célula", "avoid-page"), ("plain", "")]


def test_reader_rechecks_hand_built_break_inside():
    # Extraction already reduces the value to the
    # allowlist; the reader checks again, so a
    # hand-built block/cell/group can only ever produce
    # the fixed declaration.
    block = EpubParagraph(
        "x", ["x"],
        break_inside='avoid"><script>alert(1)</script>')
    assert block.break_inside == ""
    assert _break_inside_declarations(block) == []
    block.break_inside = 'avoid"><script>alert(1)</script>'
    assert _break_inside_declarations(block) == []
    block = EpubParagraph("x", ["x"], break_inside="avoid-page")
    assert _break_inside_declarations(block) == [
        "break-inside:avoid-page"]
    cell = EpubCell(text="x", break_inside="avoid-region")
    assert cell.break_inside == ""
    assert _break_inside_declarations(cell) == []
    cell = EpubCell(text="x", break_inside="avoid-column")
    assert _break_inside_declarations(cell) == [
        "break-inside:avoid-column"]
    figure = EpubFigure(
        [EpubParagraph("legenda")],
        [EpubParagraph("conteúdo")], 1,
        break_inside="avoid")
    assert _break_inside_declarations(figure) == [
        "break-inside:avoid"]
    details = EpubDetails(
        [EpubParagraph("rótulo")], [EpubParagraph("dentro")],
        break_inside="bogus")
    assert details.break_inside == ""
    assert _break_inside_declarations(details) == []
