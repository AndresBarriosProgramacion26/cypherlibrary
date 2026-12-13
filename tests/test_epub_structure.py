"""EPUB block structure: headings, lists, and quotations keep their
kind from extraction to the reader, instead of every block reading
as the same flat paragraph. The kind is an allowlist, never book
markup, and the plain text is unchanged for search."""

from cypherlibrary import Identity, Node, extract_epub_text
from cypherlibrary.epub_text import EpubParagraph
from cypherlibrary.reader import Reader

from tests.test_epub_text import chapter, make_book

STRUCTURED = make_book([("c1", "cap1.xhtml", chapter(
    "Capítulo",
    "<h1>Capítulo</h1><h2>Seção</h2><p>Introdução.</p>"
    "<ul><li>Um</li><li><p>Dois</p></li></ul>"
    "<blockquote><p>Citado.</p></blockquote>"
    "<pre>trecho fixo</pre><h3>Subseção</h3><p>Fim.</p>",
))])


def kinds(book):
    return [(getattr(block, "kind", "image"), str(block))
            for block in book.chapters[0].blocks]


def test_xhtml_blocks_keep_their_kind():
    book = extract_epub_text(STRUCTURED)
    assert kinds(book) == [
        ("h2", "Seção"), ("p", "Introdução."),
        ("li", "Um"), ("li", "Dois"),
        ("blockquote", "Citado."), ("pre", "trecho fixo"),
        ("h3", "Subseção"), ("p", "Fim."),
    ]
    # Plain text for search is exactly what it was.
    assert book.chapters[0].paragraphs == [
        "Seção", "Introdução.", "Um", "Dois", "Citado.",
        "trecho fixo", "Subseção", "Fim."]


def test_html_fallback_blocks_keep_their_kind():
    # Sloppy HTML: unclosed items and paragraph, bare ampersand.
    html = ("<html><head><title>Capítulo</title></head><body>"
            "<h1>Capítulo</h1><h2>Seção</h2>"
            "<ul><li>Um<li>Dois</ul>"
            "<blockquote><p>Citado</blockquote>"
            "<p>Solto & solto</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    assert kinds(book) == [
        ("h2", "Seção"), ("li", "Um"), ("li", "Dois"),
        ("blockquote", "Citado"), ("p", "Solto & solto"),
    ]


def test_kind_is_an_allowlist_not_book_markup():
    assert EpubParagraph("x", kind="script").kind == "p"
    assert EpubParagraph("x").kind == "p"


def test_reader_renders_structure_below_chapter_title():
    node = Node(name="structure-shelf")
    record = node.add_work(
        STRUCTURED, Identity.generate(), title="Livro de Teste",
        format="epub", license="Public domain")
    page = Reader(node).read_page(record.work_id).decode()
    # Chapter title is the h2; the book's headings sit below it,
    # keeping their relative levels.
    assert "<h4>Seção</h4>" in page
    assert "<h5>Subseção</h5>" in page
    assert "<ul><li>Um</li><li>Dois</li></ul>" in page
    assert "<blockquote><p>Citado.</p></blockquote>" in page
    assert "<pre>trecho fixo</pre>" in page
    assert "<p>Introdução.</p>" in page
