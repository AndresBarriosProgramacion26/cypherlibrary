"""EPUB CSS font-stretch: a heading set condensed (or a title
expanded) by class flattened into ordinary width. The reader
now reads ``font-stretch`` from inline styles and the
chapter's stylesheets under the same cascade as
``text-align``, reduced to the allowlisted
``condensed``/``expanded`` words — the stated keyword step or
percentage itself is never kept, only which side of normal
width the words fall, shown at one fixed step each way;
``normal`` (or a percentage at normal width) switches an
inherited width off, a unitless or zero value states nothing,
and no CSS text reaches the page."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_inline_font_stretch_shown_not_kept():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Era <span style="font-stretch: condensed">uma vez'
        '</span> e <span style="font-stretch: 125%">DOM QUIXOTE'
        "</span> fim.</p>",
    ))]))
    block = book.chapters[0].blocks[0]
    assert str(block) == "Era uma vez e DOM QUIXOTE fim."
    assert ("EpubEmphasis", "uma vez",
            frozenset({"condensed"})) in shapes(block)
    assert ("EpubEmphasis", "DOM QUIXOTE",
            frozenset({"expanded"})) in shapes(block)
    html = _segments_html(block.segments)
    assert ('<span style="font-stretch: condensed">'
            "uma vez</span>") in html
    assert ('<span style="font-stretch: expanded">'
            "DOM QUIXOTE</span>") in html
    # The book's stated percentage never reaches the page.
    assert "125%" not in html


def test_stylesheet_title_links_and_cells():
    book = linked(
        '<p class="title">Capítulo um</p>'
        '<p>Texto <a class="title" href="cap1.xhtml">nota um</a> '
        'fim.</p>'
        '<table><tr><td><span class="title">célula um</span></td>'
        "</tr></table>",
        ".title { font-stretch: ultra-condensed; }")
    heading, block, row = book.chapters[0].blocks
    assert ("EpubEmphasis", "Capítulo um",
            frozenset({"condensed"})) in shapes(heading)
    links = [s for s in block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um", frozenset({"condensed"}))]
    cell = row.cells[0]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in cell.segments] == [
        ("EpubEmphasis", "célula um",
         frozenset({"condensed"}))]


def test_switching_off_and_replacing():
    book = linked(
        '<p>a <span class="cond">1<span class="plain">2</span>3'
        '</span> b <span class="cond">'
        '<span style="font-stretch: 100%">4</span></span> '
        'c <span class="cond">'
        '<span style="font-stretch: expanded">5</span></span>'
        " fim.</p>",
        ".cond { font-stretch: semi-condensed; }"
        ".plain { font-stretch: normal; }")
    block = book.chapters[0].blocks[0]
    # A stated normal (2) or 100% (4) switches the inherited
    # condensed width off; a stated expanded (5) replaces it.
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", frozenset({"condensed"})),
        ("EpubEmphasis", "3", frozenset({"condensed"})),
        ("EpubEmphasis", "5", frozenset({"expanded"})),
    ]


def test_cascade_and_unread_values():
    book = linked(
        '<p>a <span class="x" style="font-stretch: normal">1'
        '</span> b <span class="y" '
        'style="font-stretch: normal">2</span> '
        'c <span class="y" '
        'style="font-stretch: normal !important">3</span> '
        'd <span style="font-stretch: 0">4</span> '
        'e <span style="font-stretch: wide">5</span> '
        'f <span style="font-stretch: 75%; '
        'background: url(https://example.invalid/x)">6</span> '
        'g <span style="font-stretch: 0%">7</span>'
        " fim.</p>",
        ".x { font-stretch: condensed; }"
        ".y { font-stretch: condensed !important; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1 plain); sheet !important
    # beats a normal inline (2); inline !important beats
    # everything (3 plain); unitless/zero/unknown values state
    # nothing (4, 5, 7 plain); the valid declaration beside a
    # hostile one counts (6).
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "2", frozenset({"condensed"})),
        ("EpubEmphasis", "6", frozenset({"condensed"})),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.cond { font-stretch: condensed; }"
            "</style></head><body>"
            '<p>Um <span class="cond">título um</span> e '
            '<span class="cond">a<span '
            'style="font-stretch: normal">b</span>c</span> fim'
            '<p>Sem fechar <span class="cond">aberta aqui'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "título um",
         frozenset({"condensed"})),
        ("EpubEmphasis", "a", frozenset({"condensed"})),
        ("EpubEmphasis", "c", frozenset({"condensed"})),
    ]
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "aberta aqui",
        frozenset({"condensed"}))
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the allowlist: a hand-built run can
    # only ever produce the fixed steps.
    assert _emphasized_html(
        "x", frozenset({"expanded", "evil"})) == (
        '<span style="font-stretch: expanded">x</span>')
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
