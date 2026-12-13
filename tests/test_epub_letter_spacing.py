"""EPUB CSS letter-spacing: a chapter heading tracked out by
class (``.chapter { letter-spacing: .2em; }``) flattened into
ordinary spacing, so the heading read as body text. The reader
now reads ``letter-spacing`` from inline styles and the
chapter's stylesheets under the same cascade as ``text-align``,
reduced to the allowlisted ``spaced`` word — the stated length
itself is never kept, only that the words are spaced, shown at
one fixed spacing; ``normal`` or a non-positive length switches
spacing off over inheritance, a unitless nonzero value is not a
CSS length and states nothing, and no CSS text reaches the
page."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_inline_letter_spacing_shown_not_kept():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Era <span style="letter-spacing: .2em">uma vez'
        '</span> e <span style="letter-spacing: 3px">DOM'
        "</span> fim.</p>",
    ))]))
    block = book.chapters[0].blocks[0]
    assert str(block) == "Era uma vez e DOM fim."
    assert ("EpubEmphasis", "uma vez",
            frozenset({"spaced"})) in shapes(block)
    assert ("EpubEmphasis", "DOM",
            frozenset({"spaced"})) in shapes(block)
    html = _segments_html(block.segments)
    assert ('<span style="letter-spacing: .15em">'
            "uma vez</span>") in html
    # The book's stated lengths never reach the page.
    assert ".2em" not in html and "3px" not in html


def test_stylesheet_heading_links_and_cells():
    book = linked(
        '<p class="chapter">Capítulo um</p>'
        '<p>Texto <a class="chapter" href="cap1.xhtml">nota</a> '
        'fim.</p>'
        '<table><tr><td><span class="chapter">célula</span></td>'
        "</tr></table>",
        ".chapter { letter-spacing: 0.15em; }")
    heading, block, row = book.chapters[0].blocks
    assert ("EpubEmphasis", "Capítulo um",
            frozenset({"spaced"})) in shapes(heading)
    links = [s for s in block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota", frozenset({"spaced"}))]
    cell = row.cells[0]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in cell.segments] == [
        ("EpubEmphasis", "célula", frozenset({"spaced"}))]


def test_normal_and_nonpositive_switch_off_inheritance():
    book = linked(
        '<p>a <span class="sp">1<span class="plain">2</span>3'
        '</span> b <span class="sp">'
        '<span style="letter-spacing: 0">4</span></span> '
        'c <span class="sp">'
        '<span style="letter-spacing: -0.05em">5</span></span>'
        " fim.</p>",
        ".sp { letter-spacing: .2em; }"
        ".plain { letter-spacing: normal; }")
    block = book.chapters[0].blocks[0]
    # A stated normal (2), zero (4), or negative length (5)
    # switches the inherited spacing off.
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", frozenset({"spaced"})),
        ("EpubEmphasis", "3", frozenset({"spaced"})),
    ]
    plain = "".join(text for kind, text, _e in shapes(block)
                    if kind == "str")
    assert "2" in plain and "4" in plain and "5" in plain


def test_cascade_and_unread_values():
    book = linked(
        '<p>a <span class="x" style="letter-spacing: normal">1'
        '</span> b <span class="y" '
        'style="letter-spacing: normal">2</span> '
        'c <span class="y" '
        'style="letter-spacing: normal !important">3</span> '
        'd <span style="letter-spacing: 2">4</span> '
        'e <span style="letter-spacing: wide">5</span> '
        'f <span style="letter-spacing: .1em; '
        'background: url(https://example.invalid/x)">6</span> '
        'g <span style="letter-spacing: 1pt">7</span>'
        " fim.</p>",
        ".x { letter-spacing: .2em; }"
        ".y { letter-spacing: .2em !important; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1 plain); sheet !important
    # beats a normal inline (2); inline !important beats
    # everything (3 plain); a unitless nonzero value and an
    # unknown keyword state nothing (4, 5 plain); the valid
    # declaration beside a hostile one counts (6); any
    # positive length unit counts (7).
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "2", frozenset({"spaced"})),
        ("EpubEmphasis", "6", frozenset({"spaced"})),
        ("EpubEmphasis", "7", frozenset({"spaced"})),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.sp { letter-spacing: .2em; }"
            "</style></head><body>"
            '<p>Um <span class="sp">título</span> e '
            '<span class="sp">a<span '
            'style="letter-spacing: normal">b</span>c</span> fim'
            '<p>Sem fechar <span class="sp">aberta'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "título", frozenset({"spaced"})),
        ("EpubEmphasis", "a", frozenset({"spaced"})),
        ("EpubEmphasis", "c", frozenset({"spaced"})),
    ]
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "aberta", frozenset({"spaced"}))
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the allowlist: a hand-built run can
    # only ever produce the one fixed spacing.
    assert _emphasized_html(
        "x", frozenset({"spaced", "evil"})) == (
        '<span style="letter-spacing: .15em">x</span>')
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
