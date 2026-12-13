"""EPUB CSS font-size: a chapter number set large by class
(``.num { font-size: 2em; }``) and a footnote set small
flattened into the surrounding size. The reader now reads a
stated *relative* ``font-size`` from inline styles and the
chapter's stylesheets under the same cascade as ``text-align``,
reduced to the allowlisted ``large``/``small`` words — the
stated size itself is never kept, only which side of the
surrounding text it falls, shown at one fixed step each way;
``medium`` (or a relative size at the surrounding size) returns
words to that size over inheritance and over a ``<small>`` tag,
absolute lengths state a size against a base this reader does
not share and are not read, and no CSS text reaches the page."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_inline_relative_sizes_shown_not_kept():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Capítulo <span style="font-size: 2em">12</span> e '
        '<span style="font-size: 80%">nota um</span> e '
        '<span style="font-size: larger">grande</span> fim.</p>',
    ))]))
    block = book.chapters[0].blocks[0]
    assert str(block) == "Capítulo 12 e nota um e grande fim."
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "12", frozenset({"large"})),
        ("EpubEmphasis", "nota um", frozenset({"small"})),
        ("EpubEmphasis", "grande", frozenset({"large"})),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="font-size: 1.25em">12</span>') in html
    assert "<small>nota um</small>" in html
    # The book's stated sizes never reach the page.
    assert "2em" not in html and "80%" not in html


def test_stylesheet_sizes_links_and_cells():
    book = linked(
        '<p class="num">12</p>'
        '<p>Texto <a class="note" href="cap1.xhtml">nota um</a> '
        'fim.</p>'
        '<table><tr><td><span class="num">célula um</span></td>'
        "</tr></table>",
        ".num { font-size: 1.5rem; } .note { font-size: small; }")
    heading, block, row = book.chapters[0].blocks
    assert ("EpubEmphasis", "12",
            frozenset({"large"})) in shapes(heading)
    links = [s for s in block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um", frozenset({"small"}))]
    cell = row.cells[0]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in cell.segments] == [
        ("EpubEmphasis", "célula um", frozenset({"large"}))]


def test_medium_and_opposite_size_replace_inheritance():
    book = linked(
        '<p>a <span class="big">1<span class="plain">2</span>'
        '<span class="note">3</span>4</span> b '
        '<small>5<span style="font-size: medium">6</span></small>'
        ' c <span class="note">'
        '<span style="font-size: 100%">7</span></span> fim.</p>',
        ".big { font-size: x-large; }"
        ".plain { font-size: medium; }"
        ".note { font-size: smaller; }")
    block = book.chapters[0].blocks[0]
    # A stated medium (2) returns to the surrounding size, a
    # stated smaller size inside a large one is small, not
    # both (3), the words after return to large (4); medium
    # also wins over the <small> tag (6 plain, 5 small), and
    # 100% states the surrounding size the same way (7).
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", frozenset({"large"})),
        ("EpubEmphasis", "3", frozenset({"small"})),
        ("EpubEmphasis", "4", frozenset({"large"})),
        ("EpubEmphasis", "5", frozenset({"small"})),
    ]


def test_cascade_and_unread_values():
    book = linked(
        '<p>a <span class="x" style="font-size: medium">1'
        '</span> b <span class="y" '
        'style="font-size: medium">2</span> '
        'c <span class="y" '
        'style="font-size: medium !important">3</span> '
        'd <span style="font-size: 24px">4</span> '
        'e <span style="font-size: 2">5</span> '
        'f <span style="font-size: -1em">6</span> '
        'g <span style="font-size: 0">7</span> '
        'h <span style="font-size: 1.5em; '
        'background: url(https://example.invalid/x)">8</span> '
        'i <span style="font: italic 2em serif">9</span> fim.</p>',
        ".x { font-size: 2em; }"
        ".y { font-size: 2em !important; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1 plain); sheet !important
    # beats a normal inline (2); inline !important beats
    # everything (3 plain); an absolute length, a unitless
    # value, a negative value, and a stated zero state nothing
    # here (4-7 plain); the valid declaration beside a hostile
    # one counts (8); the font shorthand is not read (9 plain).
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "2", frozenset({"large"})),
        ("EpubEmphasis", "8", frozenset({"large"})),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_nested_table_inner_size_wins():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<table><tr><td style="font-size: 2em">fora '
        '<table><tr><td style="font-size: 80%">dentro</td></tr>'
        '</table></td></tr></table>',
    ))]))
    row = book.chapters[0].blocks[0]
    cell = row.cells[0]
    # The inner table's stated smaller size wins over the outer
    # cell's larger one; the union would carry both words.
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in cell.segments
            if getattr(s, "emphasis", frozenset())] == [
        ("EpubEmphasis", "fora", frozenset({"large"})),
        ("EpubEmphasis", "dentro", frozenset({"small"})),
    ]


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.num { font-size: 2em; }"
            "</style></head><body>"
            '<p>Capítulo <span class="num">12</span> e '
            '<span class="num">a<span '
            'style="font-size: medium">b</span>c</span> fim'
            '<p>Sem fechar <span class="num">aberta aqui'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "12", frozenset({"large"})),
        ("EpubEmphasis", "a", frozenset({"large"})),
        ("EpubEmphasis", "c", frozenset({"large"})),
    ]
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "aberta aqui", frozenset({"large"}))
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the allowlist: a hand-built run can
    # only ever produce the one fixed step up.
    assert _emphasized_html(
        "12", frozenset({"large", "evil"})) == (
        '<span style="font-size: 1.25em">12</span>')
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
