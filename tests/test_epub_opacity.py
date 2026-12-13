"""EPUB CSS ``opacity``: content a book makes fully
transparent (``opacity: 0`` — an answer key, a spacer) was
shown in the reader and full-text search anyway. Now a
stated zero is read inline and from the chapter's
stylesheets under the same cascade as alignment, and it
keeps its place like ``visibility: hidden`` — a transparent
list item still consumes its number, a transparent cell
stays in the grid empty — with one difference: opacity
multiplies down the tree, so nothing inside a fully
transparent element shows again, whatever it states. A
partial opacity shows at full strength (fading is not
rendered), and the stated number never reaches the page.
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


def test_zero_hides_and_nothing_inside_shows_again():
    assert texts(
        "<p>visível</p>"
        '<p style="opacity: 0">gabarito</p>'
        '<div style="opacity:0">'
        "<p>dentro</p>"
        '<p style="visibility: visible">não volta</p>'
        '<p style="opacity: 1">também não</p></div>'
        "<p>antes "
        '<span style="opacity:0">meio '
        '<span style="opacity:1">núcleo</span>'
        " resto</span> depois</p>"
        "<p>fim</p>") == [
        "visível", "antes depois", "fim"]


def test_stylesheet_cascade_and_partial_shows():
    book = linked(
        '<p class="gone">some</p>'
        '<p class="gone" style="opacity: 1">volta</p>'
        '<p class="back" style="opacity: 0">ainda</p>'
        '<p style="opacity: .5">meio tom mostra</p>'
        '<p style="opacity: 50%">percentual mostra</p>'
        '<p style="opacity: banana">inválido mostra</p>'
        '<p style="opacity: calc(1 - 1)">calc mostra</p>',
        ".gone { opacity: 0; }"
        ".back { opacity: 1 !important; }")
    assert [str(b) for b in book.chapters[0].blocks] == [
        "volta", "ainda", "meio tom mostra",
        "percentual mostra", "inválido mostra",
        "calc mostra"]


def test_zero_forms_and_clamping():
    assert texts(
        '<p style="opacity: 0%">zero percentual</p>'
        '<p style="opacity: -1">negativo</p>'
        '<p style="opacity: .0">ponto zero</p>'
        '<p style="opacity: 0e5">expoente zero</p>'
        '<p style="opacity: 2">acima de um mostra</p>'
        '<p style="opacity: initial">inicial mostra</p>'
        "<p>fim</p>") == [
        "acima de um mostra", "inicial mostra", "fim"]


def test_transparent_item_consumes_number_and_cell_keeps_grid():
    found = blocks(
        "<ol><li>um</li>"
        '<li style="opacity:0">escondido</li>'
        "<li>três</li></ol>"
        "<table><tr><td>a</td>"
        '<td style="opacity:0">x</td><td>b</td></tr>'
        '<tr style="opacity:0"><td>y</td>'
        '<td style="opacity:1">z</td></tr></table>')
    assert [(block.kind, str(block),
             getattr(block, "list_value", None))
            for block in found] == [
        ("li", "um", 1), ("li", "três", 3),
        # The fully transparent row shapes to no row at all,
        # as a fully hidden row does; the transparent cell
        # above stays in its row's grid, empty.
        ("tr", "a |  | b", None)]


def test_transparent_heading_is_not_the_chapter_title():
    book = extract_epub_text(make_book([(
        "c1", "cap1.xhtml", chapter(
            "Título do capítulo",
            '<h1 style="opacity:0">Título escondido</h1>'
            "<p>texto</p>"))]))
    assert book.chapters[0].title == "Título do capítulo"
    assert [str(b) for b in book.chapters[0].blocks] == ["texto"]


def test_html_fallback_reads_opacity_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        "<style>.gone { opacity: 0; }</style></head><body>"
        "<p>um"
        '<p style="opacity:0">gabarito'
        "<p>dois "
        '<span class="gone">meio '
        '<span style="opacity:1">núcleo</span>'
        " resto</span> fim"
        '<div class="gone"><p>dentro'
        '<p style="visibility:visible">não volta</div>'
        "<ol><li>primeiro"
        '<li style="opacity:0">escondido'
        "<li>terceiro</ol>"
        "<table><tr><td>a"
        '<td style="opacity:0">x<td>b</tr>'
        "</table>"
        "<p>depois</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block),
             getattr(block, "list_value", None))
            for block in book.chapters[0].blocks] == [
        ("p", "um", None), ("p", "dois fim", None),
        ("li", "primeiro", 1), ("li", "terceiro", 3),
        ("tr", "a |  | b", None), ("p", "depois", None)]
