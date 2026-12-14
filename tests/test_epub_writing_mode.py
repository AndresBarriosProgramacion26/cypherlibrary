"""EPUB CSS writing-mode: a vertical book (Japanese/CJK
``vertical-rl``, Mongolian ``vertical-lr``) flattened into
horizontal text in the reader. The reader now reads
``writing-mode`` from inline styles and the chapter's
stylesheets under the same cascade as ``direction``,
reduced to the allowlisted ``writing-vertical-rl``/
``writing-vertical-lr``/``writing-horizontal-tb`` words on
each run and the one mode on its block/cell, shown as the
one fixed declaration each names (a vertical showing
bounded so it wraps into columns instead of one strip
taller than the screen); ``horizontal-tb`` switches an
inherited vertical mode off, ``sideways-rl``/
``sideways-lr``, vendor-prefixed, and unknown values
state nothing, ``text-orientation`` is not read, and no
CSS text reaches the page."""

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import EpubCell, EpubParagraph
from cypherlibrary.reader import (
    _block_html,
    _emphasized_html,
    _paragraph_html,
    _row_html,
    _segments_html,
    _writing_mode_declarations,
)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def _html(block):
    return _block_html(block, _paragraph_html(block))


def test_inline_vertical_block_and_run():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p style="writing-mode: vertical-rl">縦書きの文です。</p>'
        '<p>横 <span style="writing-mode: vertical-lr">'
        "ᠮᠣᠩᠭᠣᠯ</span> 横。</p>",
    ))]))
    block, mixed = book.chapters[0].blocks
    # Plain text/search unchanged; the whole block states
    # its mode once, not repeated on its run.
    assert str(block) == "縦書きの文です。"
    assert block.writing_mode == "vertical-rl"
    assert _html(block) == (
        '<p style="writing-mode:vertical-rl;max-height:70vh;'
        'overflow-x:auto">縦書きの文です。</p>')
    # A vertical passage inside a horizontal paragraph
    # states its own mode on the run alone.
    assert mixed.writing_mode == ""
    assert ("EpubEmphasis", "ᠮᠣᠩᠭᠣᠯ",
            frozenset({"writing-vertical-lr"})) in shapes(mixed)
    assert _html(mixed) == (
        '<p>横 <span style="writing-mode:vertical-lr;'
        "display:inline-block;max-height:70vh;"
        'overflow-x:auto">ᠮᠣᠩᠭᠣᠯ</span> 横。</p>')


def test_stylesheet_container_links_and_cells():
    book = linked(
        '<div class="v"><p>縦書きです。</p>'
        '<p class="h">横書きです。</p></div>'
        '<p>Texto <a class="v" href="cap1.xhtml">nota</a> '
        "fim.</p>"
        '<table><tr><td class="v">セル</td><td>plain</td>'
        "</tr></table>",
        ".v { writing-mode: vertical-rl; }"
        ".h { writing-mode: horizontal-tb; }")
    block, reset, linked_block, row = book.chapters[0].blocks
    # Stated on the container around the prose, it
    # inherits into the paragraph inside, as in a browser;
    # a stated horizontal-tb switches it back off.
    assert block.writing_mode == "vertical-rl"
    assert _html(block) == (
        '<p style="writing-mode:vertical-rl;max-height:70vh;'
        'overflow-x:auto">縦書きです。</p>')
    assert reset.writing_mode == "horizontal-tb"
    assert _html(reset) == (
        '<p style="writing-mode:horizontal-tb">'
        "横書きです。</p>")
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota", frozenset({"writing-vertical-rl"}))]
    assert [(cell.text, cell.writing_mode)
            for cell in row.cells] == [
        ("セル", "vertical-rl"), ("plain", "")]
    assert _row_html(row, _paragraph_html(row)) == (
        '<tr><td style="writing-mode:vertical-rl;'
        'max-height:70vh;overflow-x:auto">セル</td>'
        "<td>plain</td></tr>")


def test_inheritance_reset_and_chapter_mode():
    book = linked(
        '<div class="v"><p>縦 <span class="h">横</span> '
        "縦。</p></div>",
        ".v { writing-mode: vertical-rl; }"
        ".h { writing-mode: horizontal-tb; }")
    (block,) = book.chapters[0].blocks
    # The container's mode is the block's; the nested
    # passage states its own, and the words after it
    # closes return to vertical.
    assert block.writing_mode == "vertical-rl"
    assert _html(block) == (
        '<p style="writing-mode:vertical-rl;max-height:70vh;'
        'overflow-x:auto">縦 '
        '<span style="writing-mode:horizontal-tb">横</span> '
        "縦。</p>")
    # A mode on the chapter's html element applies to its
    # blocks; a block stating its own wins.
    book = extract_epub_text(make_book([("c1", "cap1.xhtml",
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'style="writing-mode: vertical-rl">'
        "<head><title>章</title></head><body>"
        "<p>縦です。</p>"
        '<p style="writing-mode: horizontal-tb">横です。</p>'
        "</body></html>")]))
    first, second = book.chapters[0].blocks
    assert first.writing_mode == "vertical-rl"
    assert second.writing_mode == "horizontal-tb"


def test_cascade_and_unread_values():
    book = linked(
        '<p>a <span class="x" '
        'style="writing-mode: horizontal-tb">1</span> '
        'b <span class="y" '
        'style="writing-mode: horizontal-tb">2</span> '
        'c <span class="y" '
        'style="writing-mode: horizontal-tb !important">3'
        "</span> "
        'd <span style="writing-mode: sideways-rl">4</span> '
        'e <span style="-epub-writing-mode: vertical-rl">5'
        "</span> "
        'f <span style="writing-mode: vertical-lr; '
        'background: url(https://example.invalid/x)">6</span> '
        'g <span style="writing-mode: vertical-rl; '
        'writing-mode: bogus; '
        'writing-mode: vertical-lr">7</span>'
        " fim.</p>",
        ".x { writing-mode: vertical-rl; }"
        ".y { writing-mode: vertical-rl !important; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1 horizontal); sheet
    # !important beats a normal inline (2); inline
    # !important beats everything (3 horizontal);
    # sideways and vendor-prefixed values state nothing
    # (4, 5 plain); the valid declaration beside a
    # hostile one counts (6); the last valid declaration
    # wins (7).
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1",
         frozenset({"writing-horizontal-tb"})),
        ("EpubEmphasis", "2",
         frozenset({"writing-vertical-rl"})),
        ("EpubEmphasis", "3",
         frozenset({"writing-horizontal-tb"})),
        ("EpubEmphasis", "6",
         frozenset({"writing-vertical-lr"})),
        ("EpubEmphasis", "7",
         frozenset({"writing-vertical-lr"})),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html
    assert "sideways" not in html


def test_html_fallback_writing_mode():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.v { writing-mode: vertical-rl; }"
            ".h { writing-mode: horizontal-tb; }"
            "</style></head><body>"
            '<div class="v"><p>縦書きです。'
            '<p class="h">横書きです。</div>'
            '<p>横 <span class="v">縦</span> 横'
            '<table><tr><td class="v">セル<td>plain</table>'
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    assert [str(block) for block in blocks] == [
        "縦書きです。", "横書きです。", "横 縦 横",
        "セル | plain"]
    # The container's mode inherits into the unclosed
    # paragraph inside it; the stated horizontal-tb
    # switches the next one back.
    assert [block.writing_mode for block in blocks[:2]] == [
        "vertical-rl", "horizontal-tb"]
    assert ("EpubEmphasis", "縦",
            frozenset({"writing-vertical-rl"})) in shapes(blocks[2])
    row = blocks[3]
    assert [(cell.text, cell.writing_mode)
            for cell in row.cells] == [
        ("セル", "vertical-rl"), ("plain", "")]


def test_reader_rechecks_hand_built_writing_mode():
    # Extraction already reduces the mode to the
    # allowlist; the reader checks again, so a hand-built
    # run/block/cell can only ever produce the fixed
    # declarations.
    assert _emphasized_html(
        "x", frozenset({"writing-vertical-rl", "evil"})) == (
        '<span style="writing-mode:vertical-rl;'
        "display:inline-block;max-height:70vh;"
        'overflow-x:auto">x</span>')
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"writing-vertical-rl"}),
        suppress_writing_mode="vertical-rl") == "x"
    block = EpubParagraph(
        "x", ["x"],
        writing_mode='vertical-rl"><script>alert(1)</script>')
    assert block.writing_mode == ""
    assert _writing_mode_declarations(block) == []
    block.writing_mode = 'vertical-rl"><script>alert(1)</script>'
    assert _writing_mode_declarations(block) == []
    cell = EpubCell(text="x", writing_mode="sideways-rl")
    assert cell.writing_mode == ""
    assert _writing_mode_declarations(cell) == []
