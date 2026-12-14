"""EPUB CSS float: the drop cap opening a chapter
(``.drop { float: left; font-size: 3em; }``) and the pull
quote or sidebar set beside the prose (``.side { float:
right; width: 40%; }``) flattened into the flow, so the words
after them no longer wrapped around them. The reader now
reads ``float`` from inline styles and the chapter's
stylesheets under the same cascade as ``text-align``, reduced
to the allowlisted ``float-left``/``float-right`` words — only
the side is kept, never the stated width or margins, shown at
one fixed width; ``none`` returns words an enclosing element
floated to the flow, the logical ``inline-start``/
``inline-end`` values are not read, a float inside a table is
not read (a cell is one place in the grid), and no CSS text
reaches the page."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_inline_drop_cap_and_pull_quote():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p><span style="float: left; font-size: 3em">E</span>'
        "ra uma vez, numa terra distante.</p>"
        '<p>Texto <span style="float: right; width: 40%">'
        "citação lateral</span> que contorna.</p>",
    ))]))
    drop, quote = book.chapters[0].blocks
    assert str(drop) == "Era uma vez, numa terra distante."
    assert ("EpubEmphasis", "E",
            frozenset({"float-left", "large"})) in shapes(drop)
    assert ("EpubEmphasis", "citação lateral",
            frozenset({"float-right"})) in shapes(quote)
    html = _segments_html(quote.segments)
    assert ('<span style="float:right;max-width:45%;'
            'margin:0 0 .5em 1em">citação lateral</span>') in html
    # The book's stated width never reaches the page.
    assert "40%" not in html


def test_stylesheet_sidebar_link_and_table():
    book = linked(
        '<aside class="side"><p>Nota lateral.</p></aside>'
        '<p>Texto <a class="side" href="cap1.xhtml">nota um</a> '
        "fim.</p>"
        '<table><tr><td><span class="side">célula um</span></td>'
        "</tr></table>",
        ".side { float: right; width: 40%; }")
    sidebar, block, row = book.chapters[0].blocks
    # The floated container's words float with it; the prose
    # after it is back in the flow.
    assert shapes(sidebar) == [
        ("EpubEmphasis", "Nota lateral.",
         frozenset({"float-right"}))]
    links = [s for s in block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um", frozenset({"float-right"}))]
    # A float inside a table is not read: the cell keeps its
    # place in the grid.
    cell = row.cells[0]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in cell.segments] == [
        ("str", "célula um", frozenset())]


def test_none_and_opposite_side_replace_the_enclosing_float():
    book = linked(
        '<p>a <span class="side">1<span class="plain">2</span>'
        '<span class="drop">3</span>4</span> b fim.</p>',
        ".side { float: right; }"
        ".plain { float: none; }"
        ".drop { float: left; }")
    block = book.chapters[0].blocks[0]
    # Inside the right float, a stated none (2) returns to the
    # flow and a stated left (3) floats its own way; the words
    # after each (4) float right again with the container.
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", frozenset({"float-right"})),
        ("EpubEmphasis", "3", frozenset({"float-left"})),
        ("EpubEmphasis", "4", frozenset({"float-right"})),
    ]


def test_cascade_and_unread_values():
    book = linked(
        '<p>a <span class="x" style="float: none">1</span> '
        'b <span class="y" style="float: none">2</span> '
        'c <span class="y" style="float: none !important">3</span> '
        'd <span style="float: inline-start">4</span> '
        'e <span style="float: inline-end">5</span> '
        'f <span style="float: left; '
        'background: url(https://example.invalid/x)">6</span> '
        "fim.</p>",
        ".x { float: left; }"
        ".y { float: right !important; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1 plain); sheet !important
    # beats a normal inline (2); inline !important beats
    # everything (3 plain); the logical values state nothing
    # here (4, 5 plain); the valid declaration beside a
    # hostile one counts (6).
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "2", frozenset({"float-right"})),
        ("EpubEmphasis", "6", frozenset({"float-left"})),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.side { float: right; }</style></head><body>"
            '<p>Um <span class="side">nota um</span> e '
            '<span class="side">a<span '
            'style="float: none">b</span>c</span> fim'
            '<table><tr><td><span class="side">célula</span>'
            "</td></tr></table>"
            '<p>Sem fechar <span class="side">aberta aqui'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "nota um", frozenset({"float-right"})),
        ("EpubEmphasis", "a", frozenset({"float-right"})),
        ("EpubEmphasis", "c", frozenset({"float-right"})),
    ]
    # A float inside a table is not read in the fallback
    # either.
    cell = blocks[1].cells[0]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in cell.segments] == [
        ("str", "célula", frozenset())]
    assert shapes(blocks[2])[-1] == (
        "EpubEmphasis", "aberta aqui",
        frozenset({"float-right"}))
    assert shapes(blocks[3]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the allowlist: a hand-built run can
    # only ever produce one fixed float, and both sides at
    # once get the first in the reader's fixed order.
    assert _emphasized_html(
        "x", frozenset({"float-left", "evil"})) == (
        '<span style="float:left;max-width:45%;'
        'margin:0 1em .5em 0">x</span>')
    assert _emphasized_html(
        "x", frozenset({"float-left", "float-right"})).count(
            "float:") == 1
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
