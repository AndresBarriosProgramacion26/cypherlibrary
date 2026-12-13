"""EPUB emphasis: <em>/<i> and <strong>/<b> keep their emphasis
in the reader — italics carry meaning in a book (a title, a
thought, a foreign word) — reduced to the two allowlisted words
``em``/``strong`` so no book markup reaches the page. Plain text
for search is unchanged."""

from cypherlibrary import Identity, Node, extract_epub_text
from cypherlibrary.epub_text import EpubEmphasis, EpubLink
from cypherlibrary.reader import Reader, _segments_html

from tests.test_epub_text import chapter, make_book


def shapes(block):
    return [
        (type(segment).__name__,
         segment.text if isinstance(
             segment, (EpubLink, EpubEmphasis)) else segment,
         getattr(segment, "emphasis", frozenset()))
        for segment in block.segments
    ]


def test_xhtml_emphasis_kinds_and_nesting():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        "<p>Ele leu <em>Dom Casmurro</em> e <i>Memórias</i>, "
        "<strong>muito</strong> <b>bem</b>, "
        "<em><strong>ambos</strong> juntos</em> fim.</p>",
    ))]))
    block = book.chapters[0].blocks[0]
    assert str(block) == (
        "Ele leu Dom Casmurro e Memórias, muito bem, "
        "ambos juntos fim.")
    assert shapes(block) == [
        ("str", "Ele leu", frozenset()),
        ("str", " ", frozenset()),
        ("EpubEmphasis", "Dom Casmurro", frozenset({"em"})),
        ("str", " e", frozenset()),
        ("str", " ", frozenset()),
        ("EpubEmphasis", "Memórias", frozenset({"em"})),
        ("str", ",", frozenset()),
        ("str", " ", frozenset()),
        ("EpubEmphasis", "muito", frozenset({"strong"})),
        ("str", " ", frozenset()),
        ("EpubEmphasis", "bem", frozenset({"strong"})),
        ("str", ",", frozenset()),
        ("str", " ", frozenset()),
        ("EpubEmphasis", "ambos", frozenset({"em", "strong"})),
        ("str", " ", frozenset()),
        ("EpubEmphasis", "juntos", frozenset({"em"})),
        ("str", " fim.", frozenset()),
    ]


def test_emphasis_around_and_inside_links():
    book = extract_epub_text(make_book([
        ("c1", "cap1.xhtml", chapter(
            "Um",
            '<p><em>Veja <a href="cap2.xhtml">o capítulo</a></em> '
            'e <a href="cap2.xhtml"><strong>este</strong></a> '
            'ou <em><a href="https://example.invalid/">fora</a></em>.'
            "</p>")),
        ("c2", "cap2.xhtml", chapter("Dois", "<p>Destino.</p>")),
    ]))
    block = book.chapters[0].blocks[0]
    links = [s for s in block.segments if isinstance(s, EpubLink)]
    assert [(link.text, link.chapter, link.emphasis)
            for link in links] == [
        ("o capítulo", 1, frozenset({"em"})),
        ("este", 1, frozenset({"strong"})),
        ("fora", None, frozenset({"em"})),
    ]


def test_emphasis_in_table_cells_and_wrapping_blocks():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        "<table><tr><th>Nome</th>"
        "<td><em>Dom Casmurro</em> (1899)</td></tr></table>"
        "<em><p>Epígrafe inteira.</p></em>",
    ))]))
    row, epigraph = book.chapters[0].blocks
    cell = row.cells[1]
    assert [(type(s).__name__, getattr(s, "text", s))
            for s in cell.segments] == [
        ("EpubEmphasis", "Dom Casmurro"), ("str", " (1899)")]
    assert shapes(epigraph) == [
        ("EpubEmphasis", "Epígrafe inteira.", frozenset({"em"}))]


def test_html_fallback_emphasis_and_unclosed_does_not_leak():
    html = ("<html><head><title>Capítulo</title></head><body>"
            "<p>Um <em>destaque <strong>forte</em> depois</strong> fim"
            "<p>Sem ênfase <i>aberta"
            "<p>Também sem"
            "<table><tr><td><b>célula</td><td>plain</td></tr></table>"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    assert shapes(blocks[0]) == [
        ("str", "Um", frozenset()),
        ("str", " ", frozenset()),
        ("EpubEmphasis", "destaque", frozenset({"em"})),
        ("str", " ", frozenset()),
        ("EpubEmphasis", "forte", frozenset({"em", "strong"})),
        ("str", " ", frozenset()),
        ("EpubEmphasis", "depois", frozenset({"strong"})),
        ("str", " fim", frozenset()),
    ]
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "aberta", frozenset({"em"}))
    # The unclosed <i> ends with its paragraph.
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]
    row = blocks[3]
    assert [(type(s).__name__, getattr(s, "text", s))
            for s in row.cells[0].segments] == [
        ("EpubEmphasis", "célula")]
    assert row.cells[1].text == "plain"


def test_reader_renders_emphasis_from_allowlist_only():
    node = Node(name="emphasis-shelf")
    record = node.add_work(
        make_book([("c1", "cap1.xhtml", chapter(
            "Capítulo",
            "<p>Leia <em>&lt;script&gt;alert(1)&lt;/script&gt;</em> "
            "e <strong><em>ambos</em></strong>.</p>",
        ))]),
        Identity.generate(), title="Livro", format="epub",
        license="Public domain")
    page = Reader(node).read_page(record.work_id).decode()
    assert ("<em>&lt;script&gt;alert(1)&lt;/script&gt;</em>"
            in page)
    assert "<strong><em>ambos</em></strong>" in page
    assert "<script>alert(1)</script>" not in page
    # A hand-built segment carrying junk renders as plain text.
    segment = EpubEmphasis("x", {"em", "script"})
    assert segment.emphasis == frozenset({"em"})
    segment.emphasis = {"em;evil"}
    assert _segments_html([segment]) == "x"
    assert EpubEmphasis("x", "em").emphasis == frozenset()
