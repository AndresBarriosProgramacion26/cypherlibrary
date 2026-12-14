"""EPUB CSS ``text-align-last``: a justified paragraph
whose last line the book centres (or a signature block
whose last line it sets at the end) flattened to the
reader's own last line, so the closing line sat where
the reader put it, not where the book set it. The
reader now reads ``text-align-last`` from inline styles
and the chapter's stylesheets under the same cascade
as ``text-align``, reduced to one allowlisted word on
the block, row, cell, or group, shown as the one fixed
declaration it names. The property inherits, so a
container's or the chapter's value holds for the
blocks inside it until a nearer element states its
own; the initial ``auto`` stamps nothing, so a stated
``auto``/``initial`` inside a container stating a
value resets the block to the reader's own last line,
and ``inherit``/``unset`` keep the inherited one. An
unknown, vendor-prefixed, or expression value states
nothing, a value on an inline element or inside a
cell is not read, and no CSS text reaches the page."""

from cypherlibrary import Node, extract_epub_text
from cypherlibrary.epub_text import (
    EpubCell, EpubDetails, EpubFigure, EpubParagraph)
from cypherlibrary.reader import (
    Reader, _align_last_declarations, _block_html,
    _paragraph_html, _row_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def _html(block):
    return _block_html(block, _paragraph_html(block))


def lasts(book):
    return [(str(block), block.kind, block.align_last)
            for block in book.chapters[0].blocks]


def test_inline_last_line_and_inheritance():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<div style="text-align: justify; '
        'text-align-last: center">'
        "<p>Um.</p>"
        '<p style="text-align-last: right">Dois.</p>'
        '<div style="text-align-last: end"><p>Três.</p></div>'
        "</div>"
        '<p style="text-align-last: start">Quatro.</p>'
        "<p>Cinco.</p>",
    ))]))
    # The container's last-line alignment is inherited
    # by each block inside it; a nearer statement
    # replaces it for its block alone. The plain text
    # search reads is unchanged.
    assert lasts(book) == [
        ("Um.", "p", "center"),
        ("Dois.", "p", "right"),
        ("Três.", "p", "end"),
        ("Quatro.", "p", "start"),
        ("Cinco.", "p", ""),
    ]
    assert book.chapters[0].paragraphs[0] == "Um."
    blocks = book.chapters[0].blocks
    assert _html(blocks[0]) == (
        '<p style="text-align:justify;'
        'text-align-last:center">Um.</p>')
    assert _html(blocks[4]) == "<p>Cinco.</p>"


def test_keywords_reset_and_keep_inherited():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<div style="text-align-last: center">'
        '<p style="text-align-last: auto">Um.</p>'
        '<p style="text-align-last: initial">Dois.</p>'
        '<p style="text-align-last: inherit">Três.</p>'
        '<p style="text-align-last: unset">Quatro.</p>'
        "</div>"
        '<p style="text-align-last: auto">Cinco.</p>',
    ))]))
    # ``auto`` is the initial value and ``initial``
    # names it: both reset the inherited centre to the
    # reader's own last line, stamping nothing.
    # ``inherit`` and ``unset`` (the property inherits)
    # keep the container's value.
    assert lasts(book) == [
        ("Um.", "p", ""),
        ("Dois.", "p", ""),
        ("Três.", "p", "center"),
        ("Quatro.", "p", "center"),
        ("Cinco.", "p", ""),
    ]


def test_stylesheet_list_table_and_groups():
    book = linked(
        '<ul class="last"><li>item um</li>'
        '<li style="text-align-last: left">item dois</li></ul>'
        '<table class="last">'
        "<caption>Legenda da tabela</caption>"
        '<tbody style="text-align-last: right"><tr>'
        '<td class="own">célula</td><td>plain</td></tr>'
        "</tbody></table>"
        '<figure class="last"><p>conteúdo</p>'
        "<figcaption>legenda</figcaption></figure>"
        '<details class="last"><summary>rótulo</summary>'
        "<p>dentro</p></details>",
        ".last { text-align-last: center; }"
        ".own { text-align-last: justify; }")
    item_one, item_two, caption, row, figure, \
        details = book.chapters[0].blocks
    assert [block.align_last for block in (
        item_one, item_two, caption)] == [
        "center", "left", "center"]
    # The row group's value rides the row; the cell's
    # own rides the cell alone, the other cell
    # inheriting the group's.
    assert row.align_last == "right"
    assert [(cell.text, cell.align_last)
            for cell in row.cells] == [
        ("célula", "justify"), ("plain", "right")]
    assert _row_html(row, _paragraph_html(row)) == (
        '<tr style="text-align-last:right">'
        '<td style="text-align-last:justify">célula</td>'
        '<td style="text-align-last:right">plain</td></tr>')
    # The groups carry their own value on the group,
    # and each block inside carries it too.
    assert figure.align_last == "center"
    assert [block.align_last
            for block in figure.ordered_blocks] == [
        "center", "center"]
    assert details.align_last == "center"
    reader = Reader(Node(name="align-last-shelf"))
    state = {"budget": 1000, "truncated": False, "cut": False}
    assert reader._figure_html(figure, "work", state) == (
        '<figure style="text-align-last:center">'
        '<p style="text-align-last:center">conteúdo</p>'
        '<figcaption><p style="text-align-last:center">'
        "legenda</p></figcaption></figure>")
    state = {"budget": 1000, "truncated": False, "cut": False}
    assert reader._details_html(details, "work", state) == (
        '<details style="text-align-last:center">'
        '<summary style="text-align-last:center">rótulo'
        "</summary>"
        '<p style="text-align-last:center">dentro</p>'
        "</details>")


def test_cascade_and_unread_values():
    book = linked(
        '<p class="x" style="text-align-last: left">Um.</p>'
        '<p class="y" style="text-align-last: left">Dois.</p>'
        '<p class="y" '
        'style="text-align-last: left !important">Três.</p>'
        '<p style="text-align-last: match-parent">Quatro.</p>'
        '<p style="text-align-last: justify-all">Cinco.</p>'
        '<p style="text-align-last: center; '
        'text-align-last: bogus">Seis.</p>'
        '<p>a <span style="text-align-last: center">inline'
        "</span> fim.</p>"
        '<p style="-webkit-text-align-last: center; '
        'background: url(https://example.invalid/x)">'
        "Sete.</p>"
        '<div style="text-align-last: right">'
        '<p class="x" style="text-align-last: inherit">'
        "Oito.</p>"
        '<p style="text-align-last: var(--last)">Nove.</p>'
        '<p style="text-align-last: calc(1)">Dez.</p>'
        "</div>",
        ".x { text-align-last: center; }"
        ".y { text-align-last: center !important; }")
    # Inline beats the normal rule (Um); sheet
    # !important beats a normal inline (Dois); inline
    # !important beats everything (Três);
    # ``match-parent`` and ``justify-all`` are not read
    # (Quatro, Cinco); within one style the last valid
    # declaration wins, an invalid one resetting
    # nothing (Seis); an inline element states nothing;
    # a vendor-prefixed spelling states nothing beside
    # a hostile declaration (Sete); a stated ``inherit``
    # beats the stylesheet's value and keeps the
    # container's (Oito); expression values state
    # nothing and reset nothing (Nove, Dez keep the
    # container's right).
    assert [(text, align_last)
            for text, _kind, align_last in lasts(book)] == [
        ("Um.", "left"), ("Dois.", "center"),
        ("Três.", "left"), ("Quatro.", ""),
        ("Cinco.", ""), ("Seis.", "center"),
        ("a inline fim.", ""), ("Sete.", ""),
        ("Oito.", "right"), ("Nove.", "right"),
        ("Dez.", "right"),
    ]
    html = _html(book.chapters[0].blocks[7])
    assert "example.invalid" not in html and "url(" not in html


def test_loose_container_words_and_cell_block():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        "<p>antes "
        '<span style="text-align-last: center">inline</span>'
        " depois</p>"
        '<div style="text-align-last: center">verso solto<br/>'
        "outro verso</div>"
        '<div style="text-align-last: right">antes'
        "<p>dentro</p>depois</div>"
        "<div><p>antes</p>solto "
        '<section style="text-align-last: center">meio solto'
        "</section> depois</div>"
        "<table><tr>"
        '<td><p style="text-align-last: center">dentro</p></td>'
        "</tr></table>",
    ))]))
    # A container with only loose words flushes as its
    # own block carrying its value, and loose words
    # around a block inside a container carry the
    # container's value like the block does, and a
    # nested container stating its own among loose
    # words flushes apart from the words around it; a
    # value stated on a block inside
    # a cell is not read — the cell is one place in the
    # grid.
    assert lasts(book) == [
        ("antes inline depois", "p", ""),
        ("verso solto\noutro verso", "p", "center"),
        ("antes", "p", "right"),
        ("dentro", "p", "right"),
        ("depois", "p", "right"),
        ("antes", "p", ""),
        ("solto", "p", ""),
        ("meio solto", "p", "center"),
        ("depois", "p", ""),
        ("dentro", "tr", ""),
    ]
    assert [(cell.text, cell.align_last)
            for cell in book.chapters[0].blocks[9].cells] == [
        ("dentro", "")]


def test_chapter_html_and_body_values():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml",
        '<?xml version="1.0"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'style="text-align-last: center">'
        "<head><title>Capítulo</title></head>"
        '<body style="text-align-last: right"><p>Um.</p>'
        '<p style="text-align-last: auto">Dois.</p>'
        "</body></html>")]))
    # The property inherits, so a value stated on the
    # chapter's html/body holds for every block that
    # states none nearer, the body's nearer value
    # replacing the html element's.
    assert lasts(book) == [
        ("Um.", "p", "right"),
        ("Dois.", "p", ""),
    ]


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.j { text-align: justify; "
            "text-align-last: center; }"
            ".r { text-align-last: right; }</style></head>"
            "<body>"
            '<p class="j">Fallback um dois'
            '<p style="text-align-last: right">Fallback dois'
            '<div class="r">Soltas<p>Dentro</div>'
            '<ul class="r"><li>Item um<li>Item dois</ul>'
            '<table class="r"><caption>Legenda</caption>'
            '<tr><td>Célula</td><td class="j">Outra</td></tr>'
            "</table>"
            '<figure class="r"><p>Foto</p>'
            "<figcaption>Legenda fig</figcaption></figure>"
            '<details class="r"><summary>Resumo</summary>'
            "<p>Conteúdo</p></details>"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    assert [(str(block), block.align_last)
            for block in blocks[:7]] == [
        ("Fallback um dois", "center"),
        ("Fallback dois", "right"),
        ("Soltas", "right"),
        ("Dentro", "right"),
        ("Item um", "right"),
        ("Item dois", "right"),
        ("Legenda", "right"),
    ]
    row, figure, details = blocks[7:]
    assert row.align_last == "right"
    assert [(cell.text, cell.align_last)
            for cell in row.cells] == [
        ("Célula", "right"), ("Outra", "center")]
    assert figure.align_last == "right"
    assert details.align_last == "right"
    # The reader re-checks the allowlist: a hand-built
    # block, cell, or group can only ever produce the
    # one fixed declaration, and a hostile value
    # produces none.
    assert EpubParagraph(
        "x", align_last="center;evil").align_last == ""
    assert EpubParagraph(
        "x", align_last="center").align_last == "center"
    assert EpubCell(text="x", align_last="evil").align_last == ""
    assert EpubDetails(
        [], [], align_last="evil").align_last == ""
    assert EpubFigure(
        [], [], align_last="evil").align_last == ""
    hostile = EpubParagraph("x")
    hostile.align_last = 'center"><script>evil</script>'
    assert _align_last_declarations(hostile) == []
    assert _html(hostile) == "<p>x</p>"
    assert _align_last_declarations(
        EpubParagraph("x", align_last="end")) == [
        "text-align-last:end"]
