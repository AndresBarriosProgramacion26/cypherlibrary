"""EPUB text alignment: a block aligned by inline style or the
older ``align`` attribute keeps that alignment in the reader — a
centred title page or epigraph reads centred — reduced to one of
four allowlisted words, so no book CSS text reaches the page.
Stylesheets and classes are not read."""

from cypherlibrary import Identity, Node, extract_epub_text
from cypherlibrary.epub_text import EpubParagraph
from cypherlibrary.reader import Reader

from tests.test_epub_text import chapter, make_book


def aligns(book):
    return [(getattr(block, "align", "image"), str(block))
            for block in book.chapters[0].blocks]


def test_xhtml_inline_style_and_align_attribute():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p style="text-align: center">Centrado.</p>'
        '<p align="right">À direita.</p>'
        '<p style="margin: 0; text-align:justify">Justificado.</p>'
        "<p>Sem alinhamento.</p>",
    ))]))
    assert aligns(book) == [
        ("center", "Centrado."), ("right", "À direita."),
        ("justify", "Justificado."), ("", "Sem alinhamento."),
    ]


def test_alignment_inherits_and_block_overrides():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<div style="text-align: center"><p>Um.</p>'
        '<p style="text-align: left">Dois.</p></div><p>Três.</p>',
    ))]))
    assert aligns(book) == [
        ("center", "Um."), ("left", "Dois."), ("", "Três."),
    ]


def test_hostile_or_invalid_alignment_states_nothing():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p style="text-align: center; background: url(x)">Um.</p>'
        '<p style="text-align: expression(evil)">Dois.</p>'
        '<p align="center&quot; onclick=&quot;evil">Três.</p>'
        # Last valid declaration wins; an invalid later one is
        # ignored, as in a browser.
        '<p style="text-align: right; text-align: bogus">Quatro.</p>'
        '<p style="TEXT-ALIGN: CENTER !important">Cinco.</p>',
    ))]))
    assert aligns(book) == [
        ("center", "Um."), ("", "Dois."), ("", "Três."),
        ("right", "Quatro."), ("center", "Cinco."),
    ]
    assert EpubParagraph("x", align="center;evil").align == ""


def test_html_fallback_alignment_and_container():
    html = ("<html><head><title>Capítulo</title></head><body>"
            '<div align="center"><p>Um<p>Dois</div>'
            '<p style="text-align:right">Três &amp; fim</body></html>')
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    assert aligns(book) == [
        ("center", "Um"), ("center", "Dois"), ("right", "Três & fim"),
    ]


def test_reader_renders_alignment_from_allowlist_only():
    node = Node(name="alignment-shelf")
    record = node.add_work(
        make_book([("c1", "cap1.xhtml", chapter(
            "Capítulo",
            '<p style="text-align: center">Centrado.</p>'
            '<ul><li style="text-align: right">Item.</li></ul>',
        ))]),
        Identity.generate(), title="Livro", format="epub",
        license="Public domain")
    page = Reader(node).read_page(record.work_id).decode()
    assert '<p style="text-align:center">Centrado.</p>' in page
    assert '<li style="text-align:right">Item.</li>' in page
