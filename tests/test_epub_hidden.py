"""EPUB hidden content: a book that sets an answer key, a
duplicate navigation block, or a footnote aside
``display: none`` — or marks it with the ``hidden`` attribute —
does not show it in the reading flow, and the reader used to
show it anyway. Now a stated ``display: none`` (inline or from
the chapter's stylesheets, under the same cascade as
``text-align``) hides the element and its whole subtree, the
``hidden`` attribute hides it when no display is stated, and
a stated display of any other read value shows it again,
overriding ``hidden`` as an author's stylesheet does in a
browser. A hidden list item consumes no number and a hidden
cell leaves the table grid; the words after a hidden element
(the tail) stay. ``visibility: hidden`` is not read: it
inherits yet a child may state ``visible`` again, a state
this reader does not track. XHTML and the HTML fallback read
it the same way."""

from cypherlibrary import extract_epub_text

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def texts(body):
    return [str(block) for block in blocks(body)]


def test_inline_display_none_and_hidden_attribute():
    assert texts(
        "<p>visível</p>"
        '<p style="display: none">gabarito</p>'
        '<p hidden="hidden">oculto</p>'
        "<p>antes "
        '<span style="display:none">meio</span> depois</p>'
        '<div style="display:none"><p>dentro</p></div>'
        "<p>fim</p>") == [
        "visível", "antes depois", "fim"]


def test_stated_display_overrides_hidden_and_cascade():
    book = linked(
        '<p hidden="hidden" style="display: block">mostra</p>'
        '<p class="gone" style="display: block">também</p>'
        '<p class="gone" style="display: block !important">'
        "ainda</p>"
        '<p class="back" style="display: none">volta</p>'
        '<p class="gone">some também</p>'
        '<p style="display: banana">valor inválido mostra</p>',
        ".gone { display: none; }"
        ".gone { display: none !important; }"
        ".back { display: block !important; }")
    # A stated display beats the hidden attribute; a sheet
    # !important beats a normal inline display; an inline
    # !important beats the sheet, and a sheet !important
    # display brings back a paragraph hidden inline; an
    # unread value states nothing, so the paragraph shows.
    assert [str(b) for b in book.chapters[0].blocks] == [
        "mostra", "ainda", "volta", "valor inválido mostra"]


def test_hidden_item_consumes_no_number_and_cell_leaves_grid():
    found = blocks(
        "<ol><li>um</li>"
        '<li style="display:none">escondido</li>'
        "<li>dois</li></ol>"
        '<ol reversed="reversed"><li>três</li>'
        '<li hidden="hidden">escondido</li>'
        "<li>dois</li><li>um</li></ol>"
        "<table><tr><td>a</td>"
        '<td style="display:none">x</td><td>b</td></tr>'
        '<tr style="display:none"><td>y</td></tr>'
        "<tr><td>c</td><td>d</td></tr></table>")
    assert [(block.kind, str(block),
             getattr(block, "list_value", None))
            for block in found] == [
        ("li", "um", 1), ("li", "dois", 2),
        ("li", "três", 3), ("li", "dois", 2), ("li", "um", 1),
        ("tr", "a | b", None), ("tr", "c | d", None)]


def test_hidden_heading_is_not_the_chapter_title():
    book = extract_epub_text(make_book([(
        "c1", "cap1.xhtml", chapter(
            "Título do capítulo",
            '<h1 style="display:none">Título escondido</h1>'
            "<p>texto</p>"))]))
    assert book.chapters[0].title == "Título do capítulo"
    assert [str(b) for b in book.chapters[0].blocks] == ["texto"]


def test_html_fallback_reads_hidden_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        "<style>.gone { display: none; }</style></head><body>"
        "<p>um"
        '<p style="display:none">gabarito'
        "<p>dois <span hidden>meio</span> fim"
        '<div class="gone"><p>dentro</div>'
        "<ul><li>primeiro<li hidden>escondido<li>segundo</ul>"
        "<table><tr><td>a<td style=\"display:none\">x<td>b</tr>"
        "</table>"
        "<p>depois</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block))
            for block in book.chapters[0].blocks] == [
        ("p", "um"), ("p", "dois fim"),
        ("li", "primeiro"), ("li", "segundo"),
        ("tr", "a | b"), ("p", "depois")]
