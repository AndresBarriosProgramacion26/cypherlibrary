"""EPUB ``<br>`` line breaks: verse, addresses, and signatures
are very often marked with ``<br/>`` and no CSS at all, and
extraction used to drop the element whole — the lines glued
into one word when no source whitespace surrounded it, or
flattened into flowing prose when it did. A ``<br>`` is now
the author's own line break inside the block: each line is
cleaned as flowing prose (a source-formatting newline still
collapses to a space), the lines join with ``\\n`` in the
extracted plain text and its segments alike so search reads
the same words, breaks at a block's edges are dropped, and a
run of breaks inside it is at most one empty line, so a
hostile block cannot flood the page with emptiness. The
reader shows such a block (and such a table cell) at one
fixed ``white-space:pre-line`` around escaped text. Inside a
preserved block or a ``<pre>`` a ``<br>`` adds its break to
the preserved lines. XHTML and the HTML fallback read it the
same way, a stray ``</br>`` included, as a browser does; a
``<br>`` inside skipped markup states nothing. No attribute
of the element is read."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _block_html, _row_html, _segments_html

from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def kinds(body):
    return [(getattr(block, "kind", "image"), str(block))
            for block in blocks(body)]


def test_verse_lines_survive_and_reader_shows_them():
    found = blocks(
        "<p>linha um<br/>linha dois<br/>linha &lt;três&gt;</p>"
        "<p>prosa\nquebrada na fonte</p>")
    assert [(block.kind, str(block)) for block in found] == [
        ("p", "linha um\nlinha dois\nlinha <três>"),
        # A source-formatting newline is not the author's
        # break: it still collapses, as in a browser.
        ("p", "prosa quebrada na fonte"),
    ]
    block = found[0]
    # The segments are the same lines, breaks included, and
    # the reader rebuilds one fixed style around escaped text.
    assert "".join(
        segment.text if hasattr(segment, "text") else segment
        for segment in block.segments) == str(block)
    assert _block_html(block, _segments_html(block.segments)) == (
        '<p style="white-space:pre-line">linha um\n'
        "linha dois\nlinha &lt;três&gt;</p>")


def test_edge_breaks_dropped_and_runs_bounded():
    assert kinds(
        "<p><br/><br/>começo<br/><br/><br/><br/>fim<br/></p>"
        "<p><br/></p><p>depois</p>") == [
        # Edge breaks are formatting; four breaks inside are
        # at most one empty line; a block of only breaks is
        # no block at all.
        ("p", "começo\n\nfim"), ("p", "depois"),
    ]


def test_breaks_in_links_emphasis_and_kinds():
    found = blocks(
        '<h2>Título<br/>em duas linhas</h2>'
        "<address>Rua A, 1<br/>Cidade</address>"
        "<ul><li>passo um<br/>passo dois</li></ul>"
        "<p><em>verso<br/>quebrado</em> e "
        '<a href="cap1.xhtml">link<br/>interno</a></p>')
    assert [(block.kind, str(block)) for block in found] == [
        ("h2", "Título\nem duas linhas"),
        ("p", "Rua A, 1\nCidade"),
        ("li", "passo um\npasso dois"),
        ("p", "verso\nquebrado e link\ninterno"),
    ]
    # The break splits the run, never the link or the
    # emphasis: both lines keep theirs.
    assert _segments_html(found[3].segments) == (
        "<em>verso</em>\n<em>quebrado</em> e "
        '<a href="#chapter-0">link</a>\n'
        '<a href="#chapter-0">interno</a>')


def test_break_inside_preserved_and_pre_blocks():
    assert kinds(
        '<p style="white-space: pre-wrap">um\n  dois<br/>'
        "três</p>"
        "<pre>código<br/>    indentado</pre>") == [
        # The stated preservation still governs spacing; the
        # <br/> adds its break to the preserved lines.
        ("p", "um\n  dois\ntrês"),
        ("pre", "código\n    indentado"),
    ]


def test_break_inside_a_table_cell():
    found = blocks(
        "<table><tr><td>celula<br/>dois</td>"
        "<td>simples</td></tr></table>")
    assert [(block.kind, str(block)) for block in found] == [
        ("tr", "celula\ndois | simples")]
    assert _row_html(found[0], "") == (
        '<tr><td style="white-space:pre-line">celula\n'
        "dois</td><td>simples</td></tr>")


def test_html_fallback_reads_breaks_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title></head><body>"
        "<p>Segundo<br>terceiro</br>quarto"
        "<table><tr><td>a<br>b</td></tr></table>"
        "<script>segredo<br>oculto</script></body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.html", sloppy)]))
    # One paragraph of three lines, not three paragraphs; the
    # stray </br> breaks as a browser reads it; the cell keeps
    # its lines; the script's break states nothing.
    assert [(block.kind, str(block))
            for block in book.chapters[0].blocks] == [
        ("p", "Segundo\nterceiro\nquarto"), ("tr", "a\nb")]


def test_break_attributes_state_nothing():
    found = blocks(
        '<p>um<br class="x" style="color:red" '
        'onclick="alert(1)"/>dois</p>')
    assert [(block.kind, str(block)) for block in found] == [
        ("p", "um\ndois")]
    assert _block_html(found[0],
                       _segments_html(found[0].segments)) == (
        '<p style="white-space:pre-line">um\ndois</p>')
