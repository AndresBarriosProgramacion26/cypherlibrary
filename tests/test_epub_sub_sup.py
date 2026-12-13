"""EPUB sub/superscript: <sub>/<sup> keep their raised/lowered
position in the reader — a footnote marker flattened onto the line
reads as a number in the sentence, and H2O without the lowered 2
is a different formula — reduced to the allowlisted words
``sub``/``sup`` alongside ``em``/``strong`` so no book markup
reaches the page. Plain text for search is unchanged."""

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


def test_xhtml_sub_sup_and_nesting_with_emphasis():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        "<p>A água é H<sub>2</sub>O e a área é x<sup>2</sup>, "
        "com nota<sup><em>1</em></sup> e "
        "<strong><sub>base</sub></strong> fim.</p>",
    ))]))
    block = book.chapters[0].blocks[0]
    assert str(block) == (
        "A água é H2O e a área é x2, com nota1 e base fim.")
    assert shapes(block) == [
        ("str", "A água é H", frozenset()),
        ("EpubEmphasis", "2", frozenset({"sub"})),
        ("str", "O e a área é x", frozenset()),
        ("EpubEmphasis", "2", frozenset({"sup"})),
        ("str", ", com nota", frozenset()),
        ("EpubEmphasis", "1", frozenset({"sup", "em"})),
        ("str", " e", frozenset()),
        ("str", " ", frozenset()),
        ("EpubEmphasis", "base", frozenset({"strong", "sub"})),
        ("str", " fim.", frozenset()),
    ]


def test_sup_footnote_marker_inside_and_around_links():
    book = extract_epub_text(make_book([
        ("c1", "cap1.xhtml", chapter(
            "Um",
            '<p>Texto<a href="cap2.xhtml"><sup>1</sup></a> e '
            '<sup><a href="cap2.xhtml">2</a></sup> ou '
            '<a href="https://example.invalid/"><sup>3</sup></a>.'
            "</p>")),
        ("c2", "cap2.xhtml", chapter("Dois", "<p>Notas.</p>")),
    ]))
    block = book.chapters[0].blocks[0]
    links = [s for s in block.segments if isinstance(s, EpubLink)]
    assert [(link.text, link.chapter, link.emphasis)
            for link in links] == [
        ("1", 1, frozenset({"sup"})),
        ("2", 1, frozenset({"sup"})),
        ("3", None, frozenset({"sup"})),
    ]
    html = _segments_html(block.segments)
    assert '<a href="#chapter-1"><sup>1</sup></a>' in html
    assert '<a href="#chapter-1"><sup>2</sup></a>' in html
    assert "<sup>3</sup>" in html
    assert "example.invalid" not in html


def test_sub_sup_in_table_cells():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        "<table><tr><th>Fórmula</th>"
        "<td>CO<sub>2</sub> e m<sup>3</sup></td></tr></table>",
    ))]))
    row = book.chapters[0].blocks[0]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in row.cells[1].segments] == [
        ("str", "CO", frozenset()),
        ("EpubEmphasis", "2", frozenset({"sub"})),
        ("str", " e m", frozenset()),
        ("EpubEmphasis", "3", frozenset({"sup"})),
    ]


def test_html_fallback_sub_sup_and_unclosed_does_not_leak():
    html = ("<html><head><title>Capítulo</title></head><body>"
            "<p>H<sub>2</sub>O e x<sup>2</sup> fim"
            "<p>Nota<sup>aberta"
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    assert ("EpubEmphasis", "2", frozenset({"sub"})) in shapes(blocks[0])
    assert ("EpubEmphasis", "2", frozenset({"sup"})) in shapes(blocks[0])
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "aberta", frozenset({"sup"}))
    # The unclosed <sup> ends with its paragraph.
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]


def test_nested_sub_and_sup_both_kept():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo", "<p>a<sub>b<sup>c</sup></sub> fim.</p>"))]))
    block = book.chapters[0].blocks[0]
    assert ("EpubEmphasis", "c", frozenset({"sub", "sup"})) in shapes(block)
    assert "<sup><sub>c</sub></sup>" in _segments_html(block.segments)


def test_reader_renders_sub_sup_from_allowlist_only():
    node = Node(name="sub-sup-shelf")
    record = node.add_work(
        make_book([("c1", "cap1.xhtml", chapter(
            "Capítulo",
            '<p>H<sub onclick="evil()">2</sub>O '
            "<sup>&lt;script&gt;alert(1)&lt;/script&gt;</sup>.</p>",
        ))]),
        Identity.generate(), title="Livro", format="epub",
        license="Public domain")
    page = Reader(node).read_page(record.work_id).decode()
    assert "<sub>2</sub>" in page
    assert ("<sup>&lt;script&gt;alert(1)&lt;/script&gt;</sup>"
            in page)
    assert "onclick" not in page
    assert "<script>alert(1)</script>" not in page
    # A hand-built segment carrying junk renders as plain text.
    segment = EpubEmphasis("x", {"sup", "script"})
    assert segment.emphasis == frozenset({"sup"})
    segment.emphasis = {"sup;evil"}
    assert _segments_html([segment]) == "x"
    assert EpubEmphasis("x", "sup").emphasis == frozenset()
