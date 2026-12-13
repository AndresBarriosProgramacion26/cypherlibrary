"""EPUB ``<hr>`` scene breaks: a scene break is one of the
commonest shapes in a book — the rule (or asterism) between
two scenes — and extraction used to drop the element whole,
so the scenes ran together as if nothing separated them. An
``<hr>`` is now its own block, kind ``hr``, in reading order:
its plain text is ``* * *`` so the extracted text, full-text
search, and the reader agree on what stands between the
scenes, and the reader shows it as a bare ``<hr>`` — no
attribute or style from the book is read. A run of
consecutive breaks is one break and a break at a chapter's
edge is dropped, as edge ``<br>`` breaks are, so a hostile
chapter cannot flood the flow with ornament. Hidden breaks
(``display: none``, the ``hidden`` attribute,
``visibility: hidden``, stated zero opacity, stylesheet
rules included) stay hidden, a break inside a table cell is
only a separator between its words, and a break inside
skipped markup states nothing. XHTML and the HTML fallback
read it the same way.
"""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _block_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def kinds(body):
    return [(block.kind, str(block)) for block in blocks(body)]


def test_scene_break_between_paragraphs_and_reader_rule():
    book = extract_epub_text(make_book([(
        "c1", "cap1.xhtml", chapter(
            "Capítulo",
            "<p>antes</p><hr/><p>depois</p>"))]))
    found = book.chapters[0].blocks
    assert [(block.kind, str(block)) for block in found] == [
        ("p", "antes"), ("hr", "* * *"), ("p", "depois")]
    # The plain text (and so full-text search) carries the
    # asterism where the break stands, segments included.
    assert book.chapters[0].paragraphs == [
        "antes", "* * *", "depois"]
    assert found[1].segments == ["* * *"]
    # The reader shows a bare rule, not the asterism.
    assert _block_html(
        found[1], _segments_html(found[1].segments)) == "<hr>"


def test_consecutive_breaks_collapse_and_edges_drop():
    assert kinds(
        "<hr/><hr/><p>antes</p>"
        "<hr/><hr/><hr/><hr/><hr/>"
        "<p>depois</p><hr/>") == [
        ("p", "antes"), ("hr", "* * *"), ("p", "depois")]
    # A chapter of nothing but breaks is no blocks at all,
    # and thousands of breaks between two scenes are one.
    assert kinds("<hr/><hr/><hr/>") == []
    assert kinds("<p>a</p>" + "<hr/>" * 2000 + "<p>b</p>") == [
        ("p", "a"), ("hr", "* * *"), ("p", "b")]


def test_break_inside_containers_and_inline_blocks():
    assert kinds(
        "<div><section><p>um</p><hr/>"
        "<blockquote>dois</blockquote></section></div>"
        "<article>três<hr/>quatro</article>"
        "<p>cinco<hr/>seis</p>") == [
        ("p", "um"), ("hr", "* * *"), ("blockquote", "dois"),
        ("p", "três"), ("hr", "* * *"), ("p", "quatro"),
        ("p", "cinco"), ("hr", "* * *"), ("p", "seis")]
    # Inside a list item the break splits the item; the part
    # after it is a continuation, never renumbered, and the
    # next item keeps its number.
    found = blocks(
        "<ol><li>um<hr/>continua</li><li>dois</li></ol>")
    assert [(block.kind, str(block), block.list_value)
            for block in found] == [
        ("li", "um", 1), ("hr", "* * *", None),
        ("li", "continua", None), ("li", "dois", 2)]


def test_hidden_breaks_stay_hidden():
    assert kinds(
        "<p>a</p>"
        '<hr hidden="hidden"/>'
        '<hr style="display: none"/>'
        '<hr style="visibility: hidden"/>'
        '<hr style="opacity: 0"/>'
        '<div style="display:none"><hr/></div>'
        "<nav><hr/></nav>"
        "<p>b</p>") == [("p", "a"), ("p", "b")]
    # Stylesheet rules hide it the same way, and a break a
    # descendant states visible shows inside a hidden
    # container, as its words would.
    book = linked(
        '<p>a</p><hr class="gone"/><p>b</p>'
        '<hr class="invis"/><p>c</p>',
        ".gone { display: none; }"
        ".invis { visibility: hidden; }")
    assert [(block.kind, str(block))
            for block in book.chapters[0].blocks] == [
        ("p", "a"), ("p", "b"), ("p", "c")]
    assert kinds(
        "<p>início</p>"
        '<div style="visibility:hidden">'
        '<hr style="visibility:visible"/></div>'
        "<p>fim</p>") == [
        ("p", "início"), ("hr", "* * *"), ("p", "fim")]


def test_break_attributes_state_nothing():
    found = blocks(
        "<p>antes</p>"
        '<hr class="scene" style="width: 50%; color: red" '
        'onclick="alert(1)" data-note="&quot;evil"/>'
        "<p>depois</p>")
    assert [(block.kind, str(block)) for block in found] == [
        ("p", "antes"), ("hr", "* * *"), ("p", "depois")]
    rendered = _block_html(
        found[1], _segments_html(found[1].segments))
    assert rendered == "<hr>"
    assert "alert" not in rendered and "evil" not in rendered


def test_break_inside_a_table_cell_is_a_separator():
    # A cell is one place in the grid, not a chapter: the
    # break separates its words and the columns stay put.
    assert kinds(
        "<table><tr><td>antes<hr/>depois</td>"
        "<td>outra</td></tr>"
        "<tr><td>linha</td><td>dois</td></tr></table>") == [
        ("tr", "antes depois | outra"),
        ("tr", "linha | dois")]


def test_html_fallback_reads_breaks_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title></head><body>"
        "<hr><p>antes<hr>depois"
        "<div><p>meio<hr><hr><p>fim</div>"
        "<p>oculto <hr hidden> junto"
        "<table><tr><td>x<hr>y<td>z</tr></table>"
        "<script>segredo<hr>oculto</script>"
        "<p>último<hr></body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block))
            for block in book.chapters[0].blocks] == [
        ("p", "antes"), ("hr", "* * *"), ("p", "depois"),
        ("p", "meio"), ("hr", "* * *"), ("p", "fim"),
        ("p", "oculto junto"), ("tr", "x y | z"),
        ("p", "último")]
