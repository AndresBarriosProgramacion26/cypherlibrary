"""EPUB definition lists: a glossary's term/definition pairing
survives into the reader instead of flattening into paragraphs —
``dt``/``dd`` keep their kinds in XHTML and HTML-fallback
chapters alike, unclosed terms close like browsers read them,
and only the allowlisted kinds reach the page. Plain text for
search is unchanged."""

from cypherlibrary import Identity, Node, extract_epub_text
from cypherlibrary.epub_text import EpubParagraph
from cypherlibrary.reader import Reader

from tests.test_epub_text import chapter, make_book

GLOSSARY = make_book([("c1", "cap1.xhtml", chapter(
    "Glossário",
    "<dl><dt>Prateleira</dt><dd>Um nó que guarda obras.</dd>"
    "<dt>Curador</dt><dd>Quem assina o catálogo.</dd>"
    "<dd>Também monta coleções.</dd></dl>"
    "<p>Depois do glossário.</p>"
    "<dl><dt>Termo</dt><dd><p>Definição em parágrafo.</p></dd></dl>",
))])


def kinds(book):
    return [(str(block), block.kind)
            for block in book.chapters[0].blocks]


def test_xhtml_definition_lists_keep_their_pairing():
    book = extract_epub_text(GLOSSARY)
    assert kinds(book) == [
        ("Prateleira", "dt"),
        ("Um nó que guarda obras.", "dd"),
        ("Curador", "dt"),
        ("Quem assina o catálogo.", "dd"),
        ("Também monta coleções.", "dd"),
        ("Depois do glossário.", "p"),
        ("Termo", "dt"),
        # A definition wrapped in a paragraph is still the
        # definition, not a loose paragraph.
        ("Definição em parágrafo.", "dd"),
    ]
    assert book.chapters[0].paragraphs[0] == "Prateleira"


def test_html_fallback_unclosed_terms_close_like_browsers():
    html = ("<html><head><title>Glossário</title></head><body>"
            "<dl><dt>Um<dd>Primeiro<dt>Dois<dd>Segundo</dl>"
            "<p>Solto & solto</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    assert kinds(book) == [
        ("Um", "dt"), ("Primeiro", "dd"),
        ("Dois", "dt"), ("Segundo", "dd"),
        ("Solto & solto", "p"),
    ]


def test_only_allowlisted_kinds_ride_to_the_page():
    assert EpubParagraph("x", kind="dt").kind == "dt"
    assert EpubParagraph("x", kind="dd").kind == "dd"
    assert EpubParagraph(
        "x", kind='dt onmouseover="x"').kind == "p"


def test_reader_groups_terms_into_a_definition_list():
    node = Node(name="glossary-shelf")
    record = node.add_work(
        GLOSSARY, Identity.generate(), title="Livro de Teste",
        format="epub", license="Public domain")
    page = Reader(node).read_page(record.work_id).decode()
    assert ("<dl><dt>Prateleira</dt>"
            "<dd>Um nó que guarda obras.</dd>"
            "<dt>Curador</dt>"
            "<dd>Quem assina o catálogo.</dd>"
            "<dd>Também monta coleções.</dd></dl>") in page
    assert "<p>Depois do glossário.</p>" in page
    # The second glossary is its own list, not merged across the
    # paragraph between them.
    assert ("<dl><dt>Termo</dt>"
            "<dd>Definição em parágrafo.</dd></dl>") in page
