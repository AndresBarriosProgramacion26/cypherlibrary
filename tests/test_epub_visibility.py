"""EPUB CSS ``visibility``: content a book sets
``visibility: hidden`` (an answer key, a spacer block) was
shown in the reader and full-text search anyway. Now the
stated value is read inline and from the chapter's
stylesheets under the same cascade as alignment, and it
inherits: everything inside a hidden element stays out
unless a descendant states ``visibility: visible`` again,
as in a browser. Unlike ``display: none`` the hidden
element keeps its place — a hidden list item still consumes
its number and a hidden cell stays in the grid, empty —
while ``visibility: collapse`` on a table row or cell
removes it from the grid, and elsewhere reads as hidden.
XHTML and the HTML fallback read it the same way."""

from cypherlibrary import extract_epub_text

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def texts(body):
    return [str(block) for block in blocks(body)]


def test_hidden_inherits_and_visible_descendant_shows():
    assert texts(
        "<p>visível</p>"
        '<p style="visibility: hidden">gabarito</p>'
        '<div style="visibility:hidden">'
        "<p>dentro</p>"
        '<p style="visibility: visible">volta</p>'
        "<p>some de novo</p></div>"
        "<p>antes "
        '<span style="visibility:hidden">meio '
        '<span style="visibility:visible">núcleo</span>'
        " resto</span> depois</p>"
        "<p>fim</p>") == [
        "visível", "volta", "antes núcleo depois", "fim"]


def test_stylesheet_cascade_and_collapse_outside_table():
    book = linked(
        '<p class="gone">some</p>'
        '<p class="gone" style="visibility: visible">volta</p>'
        '<p class="back" style="visibility: hidden">ainda</p>'
        '<p style="visibility: collapse">colapsa</p>'
        '<p style="visibility: banana">inválido mostra</p>',
        ".gone { visibility: hidden; }"
        ".back { visibility: visible !important; }")
    assert [str(b) for b in book.chapters[0].blocks] == [
        "volta", "ainda", "inválido mostra"]


def test_hidden_item_consumes_number_and_cell_keeps_grid():
    found = blocks(
        "<ol><li>um</li>"
        '<li style="visibility:hidden">escondido</li>'
        "<li>três</li></ol>"
        "<table><tr><td>a</td>"
        '<td style="visibility:hidden">x</td><td>b</td></tr>'
        '<tr style="visibility:collapse"><td>y</td></tr>'
        "<tr><td>c</td>"
        '<td style="visibility:collapse">z</td></tr></table>')
    assert [(block.kind, str(block),
             getattr(block, "list_value", None))
            for block in found] == [
        ("li", "um", 1), ("li", "três", 3),
        ("tr", "a |  | b", None), ("tr", "c", None)]


def test_visible_cell_inside_hidden_row_shows():
    assert texts(
        '<table><tr style="visibility:hidden">'
        "<td>some</td>"
        '<td style="visibility:visible">volta</td>'
        "</tr></table>") == [" | volta"]


def test_hidden_heading_is_not_the_chapter_title():
    book = extract_epub_text(make_book([(
        "c1", "cap1.xhtml", chapter(
            "Título do capítulo",
            '<h1 style="visibility:hidden">Título escondido</h1>'
            "<p>texto</p>"))]))
    assert book.chapters[0].title == "Título do capítulo"
    assert [str(b) for b in book.chapters[0].blocks] == ["texto"]


def test_html_fallback_reads_visibility_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        "<style>.gone { visibility: hidden; }</style></head><body>"
        "<p>um"
        '<p style="visibility:hidden">gabarito'
        "<p>dois "
        '<span class="gone">meio '
        '<span style="visibility:visible">núcleo</span>'
        " resto</span> fim"
        '<div class="gone"><p>dentro'
        '<p style="visibility:visible">volta</div>'
        "<ol><li>primeiro"
        '<li style="visibility:hidden">escondido'
        "<li>terceiro</ol>"
        "<table><tr><td>a"
        '<td style="visibility:hidden">x<td>b</tr>'
        '<tr style="visibility:collapse"><td>y</tr>'
        "</table>"
        "<p>depois</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block),
             getattr(block, "list_value", None))
            for block in book.chapters[0].blocks] == [
        ("p", "um", None), ("p", "dois núcleo fim", None),
        ("p", "volta", None),
        ("li", "primeiro", 1), ("li", "terceiro", 3),
        ("tr", "a |  | b", None), ("p", "depois", None)]
