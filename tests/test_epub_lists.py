"""EPUB ordered lists: steps and references keep their numbers in
the reader instead of flattening into bullets — ``ol start``,
``li value``, and ``reversed`` are counted at extraction, nested
lists count separately, and only a bounded integer ever rides to
the page. Plain text for search is unchanged."""

from cypherlibrary import Identity, Node, extract_epub_text
from cypherlibrary.epub_text import EpubParagraph
from cypherlibrary.reader import Reader

from tests.test_epub_text import chapter, make_book

ORDERED = make_book([("c1", "cap1.xhtml", chapter(
    "Capítulo",
    '<ol start="3"><li>Três</li><li value="10">Dez</li>'
    "<li>Onze</li></ol>"
    '<ol reversed="reversed"><li>C</li><li>B</li><li>A</li></ol>'
    "<ul><li>Um<ol><li>Sub</li><li>Sub dois</li></ol></li>"
    "<li>Dois</li></ul>"
    "<ol><li><p>Passo</p><p>Detalhe</p></li><li>Seguinte</li></ol>",
))])


def markers(book):
    return [(str(block), block.list_kind, block.list_value)
            for block in book.chapters[0].blocks]


def test_xhtml_ordered_lists_keep_their_numbers():
    book = extract_epub_text(ORDERED)
    assert markers(book) == [
        ("Três", "ol", 3), ("Dez", "ol", 10), ("Onze", "ol", 11),
        ("C", "ol", 3), ("B", "ol", 2), ("A", "ol", 1),
        ("Um", "ul", None), ("Sub", "ol", 1), ("Sub dois", "ol", 2),
        ("Dois", "ul", None),
        # One item, two paragraphs: counted once, then a
        # continuation with no number.
        ("Passo", "ol", 1), ("Detalhe", "ol", None),
        ("Seguinte", "ol", 2),
    ]
    assert book.chapters[0].paragraphs == [
        "Três", "Dez", "Onze", "C", "B", "A", "Um", "Sub",
        "Sub dois", "Dois", "Passo", "Detalhe", "Seguinte"]


def test_html_fallback_ordered_lists_keep_their_numbers():
    html = ("<html><head><title>Capítulo</title></head><body>"
            "<ol start=5><li>Cinco<li value=9>Nove<li>Dez</ol>"
            "<ul><li>Um<li>Dois</ul>"
            "<p>Solto & solto</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    assert markers(book) == [
        ("Cinco", "ol", 5), ("Nove", "ol", 9), ("Dez", "ol", 10),
        ("Um", "ul", None), ("Dois", "ul", None),
        ("Solto & solto", "", None),
    ]


def test_hostile_marker_attributes_state_no_number():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<ol start="1&quot; onmouseover=&quot;x"><li>Um</li>'
        '<li value="999999999999">Dois</li>'
        '<li value="3.5">Três</li></ol>',
    ))]))
    # An unusable start counts from one; unusable values fall back
    # to the count. Nothing of the attribute text survives.
    assert markers(book) == [
        ("Um", "ol", 1), ("Dois", "ol", 2), ("Três", "ol", 3)]
    assert EpubParagraph(
        "x", kind="li", list_kind="ol",
        list_value="1 onmouseover=x").list_value is None
    assert EpubParagraph(
        "x", kind="p", list_kind="ol", list_value=1).list_kind == ""


def test_reader_renders_ordered_lists_with_values():
    node = Node(name="lists-shelf")
    record = node.add_work(
        ORDERED, Identity.generate(), title="Livro de Teste",
        format="epub", license="Public domain")
    page = Reader(node).read_page(record.work_id).decode()
    assert ('<ol><li value="3">Três</li><li value="10">Dez</li>'
            '<li value="11">Onze</li></ol>') in page
    assert ('<ol><li value="3">C</li><li value="2">B</li>'
            '<li value="1">A</li></ol>') in page
    assert "<ul><li>Um</li></ul>" in page
    assert ('<ol><li value="1">Sub</li>'
            '<li value="2">Sub dois</li></ol>') in page
    # The continuation paragraph is not renumbered as an item.
    assert ('<ol><li value="1">Passo</li></ol><p>Detalhe</p>'
            '<ol><li value="2">Seguinte</li></ol>') in page
