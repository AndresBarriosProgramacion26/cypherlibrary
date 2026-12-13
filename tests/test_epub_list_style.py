"""EPUB list marker styles: a book that letters its sub-points
(a, b, c) or numbers them in roman numerals is saying something a
plain 1, 2, 3 does not — references in the text point at "point
(b)". The marker style now survives from the ``type`` attribute or
CSS ``list-style-type`` (inline or stylesheet, browser cascade),
reduced to an allowlisted word; no CSS or attribute text reaches
the page, and plain text for search is unchanged."""

from cypherlibrary import Identity, Node, extract_epub_text
from cypherlibrary.epub_text import EpubParagraph
from cypherlibrary.reader import Reader

from tests.test_epub_text import chapter, make_book

BOOK = make_book([("c1", "cap1.xhtml", chapter(
    "Capítulo",
    '<ol type="a"><li>Alfa</li><li type="I">Beta</li>'
    "<li>Gama</li></ol>"
    '<ol style="list-style-type: lower-roman"><li>Um</li></ol>'
    '<ul type="square"><li>Quadrado</li></ul>'
    '<ul style="list-style-type: none"><li>Sem marcador</li></ul>'
    "<ol><li>Simples</li></ol>",
))])


def styles(book):
    return [(str(block), block.list_kind, block.list_value,
             block.list_style)
            for block in book.chapters[0].blocks]


def test_xhtml_marker_styles_survive():
    book = extract_epub_text(BOOK)
    assert styles(book) == [
        ("Alfa", "ol", 1, "lower-alpha"),
        # An item's own type wins over its list's.
        ("Beta", "ol", 2, "upper-roman"),
        ("Gama", "ol", 3, "lower-alpha"),
        ("Um", "ol", 1, "lower-roman"),
        ("Quadrado", "ul", None, "square"),
        ("Sem marcador", "ul", None, "none"),
        ("Simples", "ol", 1, ""),
    ]
    assert book.chapters[0].paragraphs == [
        "Alfa", "Beta", "Gama", "Um", "Quadrado",
        "Sem marcador", "Simples"]


def test_stylesheet_marker_style_and_cascade():
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml"><head>'
        "<title>Capítulo</title>"
        "<style>ol.letras { list-style-type: upper-alpha; }"
        ".romano { list-style-type: lower-roman !important; }"
        "</style></head><body>"
        '<ol class="letras"><li>Um</li></ol>'
        # The type hint loses to any stylesheet rule.
        '<ol class="letras" type="i"><li>Dois</li></ol>'
        # A normal inline style beats a normal rule; a stylesheet
        # !important beats a normal inline style.
        '<ol class="letras" '
        'style="list-style-type: decimal"><li>Três</li></ol>'
        '<ol class="romano" '
        'style="list-style-type: decimal"><li>Quatro</li></ol>'
        "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", xhtml)]))
    assert [style for *_rest, style in styles(book)] == [
        "upper-alpha", "upper-alpha", "decimal", "lower-roman"]


def test_html_fallback_marker_styles():
    html = ("<html><head><title>Capítulo</title></head><body>"
            '<ol type=A><li>Um<li>Dois</ol>'
            '<ul type=circle><li>Bola</ul>'
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    assert styles(book) == [
        ("Um", "ol", 1, "upper-alpha"),
        ("Dois", "ol", 2, "upper-alpha"),
        ("Bola", "ul", None, "circle"),
    ]


def test_hostile_marker_styles_state_nothing():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<ol type="a&quot; onmouseover=&quot;x"><li>Um</li></ol>'
        '<ol style="list-style-type: url(evil)"><li>Dois</li></ol>'
        '<ol style="list-style-type: lower-alpha; '
        'background: red"><li>Três</li></ol>',
    ))]))
    # Nothing of the attribute/CSS text survives; a valid marker
    # beside other declarations still counts.
    assert [style for *_rest, style in styles(book)] == [
        "", "", "lower-alpha"]
    assert EpubParagraph(
        "x", kind="li", list_kind="ol",
        list_style="lower-alpha; background:red").list_style == ""
    assert EpubParagraph(
        "x", kind="p", list_style="lower-alpha").list_style == ""


def test_reader_renders_marker_styles():
    node = Node(name="list-style-shelf")
    record = node.add_work(
        BOOK, Identity.generate(), title="Livro de Teste",
        format="epub", license="Public domain")
    page = Reader(node).read_page(record.work_id).decode()
    assert ('<li value="1" style="list-style-type:lower-alpha">'
            "Alfa</li>") in page
    assert ('<li value="2" style="list-style-type:upper-roman">'
            "Beta</li>") in page
    assert ('<li style="list-style-type:square">Quadrado</li>'
            in page)
    assert '<li value="1">Simples</li>' in page
