"""EPUB CSS word-spacing: a title set with wide gaps between
words by class (``.title { word-spacing: .3em; }``) flattened
into ordinary gaps. The reader now reads ``word-spacing`` from
inline styles and the chapter's stylesheets under the same
cascade as ``text-align``, reduced to the allowlisted
``word-spaced`` word — the stated length itself is never kept,
only that the gaps are wide, shown at one fixed gap;
``normal`` or a non-positive length switches it off over
inheritance without touching any stated ``letter-spacing`` (and
the other way round), a unitless nonzero value is not a CSS
length and states nothing, and no CSS text reaches the page."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_inline_word_spacing_shown_not_kept():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Era <span style="word-spacing: .3em">uma vez'
        '</span> e <span style="word-spacing: 8px">DOM QUIXOTE'
        "</span> fim.</p>",
    ))]))
    block = book.chapters[0].blocks[0]
    assert str(block) == "Era uma vez e DOM QUIXOTE fim."
    assert ("EpubEmphasis", "uma vez",
            frozenset({"word-spaced"})) in shapes(block)
    assert ("EpubEmphasis", "DOM QUIXOTE",
            frozenset({"word-spaced"})) in shapes(block)
    html = _segments_html(block.segments)
    assert ('<span style="word-spacing: .35em">'
            "uma vez</span>") in html
    # The book's stated lengths never reach the page.
    assert ".3em" not in html and "8px" not in html


def test_stylesheet_title_links_and_cells():
    book = linked(
        '<p class="title">Capítulo um</p>'
        '<p>Texto <a class="title" href="cap1.xhtml">nota um</a> '
        'fim.</p>'
        '<table><tr><td><span class="title">célula um</span></td>'
        "</tr></table>",
        ".title { word-spacing: 0.25em; }")
    heading, block, row = book.chapters[0].blocks
    assert ("EpubEmphasis", "Capítulo um",
            frozenset({"word-spaced"})) in shapes(heading)
    links = [s for s in block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um", frozenset({"word-spaced"}))]
    cell = row.cells[0]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in cell.segments] == [
        ("EpubEmphasis", "célula um",
         frozenset({"word-spaced"}))]


def test_switching_off_and_independence_from_letter_spacing():
    book = linked(
        '<p>a <span class="ws">1<span class="plain">2</span>3'
        '</span> b <span class="ws">'
        '<span style="word-spacing: 0">4</span></span> '
        'c <span class="both">'
        '<span style="word-spacing: normal">5</span>'
        '<span style="letter-spacing: normal">6</span></span>'
        " fim.</p>",
        ".ws { word-spacing: .3em; }"
        ".plain { word-spacing: normal; }"
        ".both { word-spacing: .3em; letter-spacing: .2em; }")
    block = book.chapters[0].blocks[0]
    # A stated normal (2) or zero (4) switches the inherited
    # word spacing off; inside both spacings, switching word
    # spacing off leaves letter spacing (5) and the other way
    # round (6).
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", frozenset({"word-spaced"})),
        ("EpubEmphasis", "3", frozenset({"word-spaced"})),
        ("EpubEmphasis", "5", frozenset({"spaced"})),
        ("EpubEmphasis", "6", frozenset({"word-spaced"})),
    ]


def test_cascade_and_unread_values():
    book = linked(
        '<p>a <span class="x" style="word-spacing: normal">1'
        '</span> b <span class="y" '
        'style="word-spacing: normal">2</span> '
        'c <span class="y" '
        'style="word-spacing: normal !important">3</span> '
        'd <span style="word-spacing: 2">4</span> '
        'e <span style="word-spacing: wide">5</span> '
        'f <span style="word-spacing: .2em; '
        'background: url(https://example.invalid/x)">6</span> '
        'g <span style="word-spacing: -0.1em">7</span>'
        " fim.</p>",
        ".x { word-spacing: .3em; }"
        ".y { word-spacing: .3em !important; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1 plain); sheet !important
    # beats a normal inline (2); inline !important beats
    # everything (3 plain); a unitless nonzero value and an
    # unknown keyword state nothing (4, 5 plain); the valid
    # declaration beside a hostile one counts (6); a negative
    # length states normal, plain here (7).
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "2", frozenset({"word-spaced"})),
        ("EpubEmphasis", "6", frozenset({"word-spaced"})),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.ws { word-spacing: .3em; }"
            "</style></head><body>"
            '<p>Um <span class="ws">título um</span> e '
            '<span class="ws">a<span '
            'style="word-spacing: normal">b</span>c</span> fim'
            '<p>Sem fechar <span class="ws">aberta aqui'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "título um",
         frozenset({"word-spaced"})),
        ("EpubEmphasis", "a", frozenset({"word-spaced"})),
        ("EpubEmphasis", "c", frozenset({"word-spaced"})),
    ]
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "aberta aqui",
        frozenset({"word-spaced"}))
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the allowlist: a hand-built run can
    # only ever produce the one fixed gap.
    assert _emphasized_html(
        "x y", frozenset({"word-spaced", "evil"})) == (
        '<span style="word-spacing: .35em">x y</span>')
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
