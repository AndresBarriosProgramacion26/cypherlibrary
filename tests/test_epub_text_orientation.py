"""EPUB CSS text-orientation: a vertical book's stated
glyph setting (``upright`` Latin words and digits in the
column, ``sideways`` words turned with it) flattened to
the browser's mixed default in the reader. The reader
now reads ``text-orientation`` from inline styles and
the chapter's stylesheets under the same cascade as
``writing-mode``, reduced to the allowlisted
``orientation-upright``/``orientation-mixed``/
``orientation-sideways`` words on each run and the one
orientation on its block/cell, shown as the one fixed
declaration each names; ``mixed`` switches an inherited
upright/sideways setting back, ``sideways-right`` reads
as ``sideways``, ``sideways-left``, vendor-prefixed, and
unknown values state nothing, ``text-combine-upright``
is not read, and no CSS text reaches the page."""

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import EpubCell, EpubParagraph
from cypherlibrary.reader import (
    _block_html,
    _emphasized_html,
    _paragraph_html,
    _row_html,
    _segments_html,
    _text_orientation_declarations,
)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def _html(block):
    return _block_html(block, _paragraph_html(block))


def test_inline_upright_in_vertical_block_and_run():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p style="writing-mode: vertical-rl; '
        'text-orientation: upright">縦 ABC 123</p>'
        '<p style="writing-mode: vertical-rl">縦 '
        '<span style="text-orientation: sideways">ABC</span>'
        " 縦。</p>",
    ))]))
    block, mixed = book.chapters[0].blocks
    # Plain text/search unchanged; the whole block states
    # its mode and orientation once, not repeated on its
    # run.
    assert str(block) == "縦 ABC 123"
    assert block.writing_mode == "vertical-rl"
    assert block.text_orientation == "upright"
    assert _html(block) == (
        '<p style="writing-mode:vertical-rl;max-height:70vh;'
        'overflow-x:auto;text-orientation:upright">'
        "縦 ABC 123</p>")
    # A sideways passage inside a vertical paragraph
    # states its own orientation on the run alone.
    assert mixed.text_orientation == ""
    assert ("EpubEmphasis", "ABC",
            frozenset({"writing-vertical-rl",
                       "orientation-sideways"})) in shapes(mixed)
    assert _html(mixed) == (
        '<p style="writing-mode:vertical-rl;max-height:70vh;'
        'overflow-x:auto">縦 '
        '<span style="text-orientation:sideways">ABC</span>'
        " 縦。</p>")


def test_stylesheet_container_links_and_cells():
    book = linked(
        '<div class="v"><p>縦 ABCです。</p>'
        '<p class="m">縦 XYZです。</p></div>'
        '<p>Texto <a class="u" href="cap1.xhtml">nota</a> '
        "fim.</p>"
        '<table><tr><td class="v">セル ABC</td><td>plain</td>'
        "</tr></table>",
        ".v { writing-mode: vertical-rl; "
        "text-orientation: upright; }"
        ".m { text-orientation: mixed; }"
        ".u { text-orientation: upright; }")
    block, reset, linked_block, row = book.chapters[0].blocks
    # Stated on the container around the prose, it
    # inherits into the paragraph inside, as in a
    # browser; a stated mixed switches it back.
    assert block.text_orientation == "upright"
    assert _html(block) == (
        '<p style="writing-mode:vertical-rl;max-height:70vh;'
        'overflow-x:auto;text-orientation:upright">'
        "縦 ABCです。</p>")
    assert reset.text_orientation == "mixed"
    assert _html(reset) == (
        '<p style="writing-mode:vertical-rl;max-height:70vh;'
        'overflow-x:auto;text-orientation:mixed">'
        "縦 XYZです。</p>")
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota", frozenset({"orientation-upright"}))]
    assert [(cell.text, cell.text_orientation)
            for cell in row.cells] == [
        ("セル ABC", "upright"), ("plain", "")]
    assert _row_html(row, _paragraph_html(row)) == (
        '<tr><td style="writing-mode:vertical-rl;'
        'max-height:70vh;overflow-x:auto;'
        'text-orientation:upright">セル ABC</td>'
        "<td>plain</td></tr>")


def test_inheritance_nested_reset_and_chapter_orientation():
    book = linked(
        '<div class="v"><p>縦 <span class="m">ABC</span> '
        "縦。</p></div>",
        ".v { writing-mode: vertical-rl; "
        "text-orientation: upright; }"
        ".m { text-orientation: mixed; }")
    (block,) = book.chapters[0].blocks
    # The container's orientation is the block's; the
    # nested passage states its own, and the words after
    # it closes return to upright.
    assert block.text_orientation == "upright"
    assert _html(block) == (
        '<p style="writing-mode:vertical-rl;max-height:70vh;'
        'overflow-x:auto;text-orientation:upright">縦 '
        '<span style="text-orientation:mixed">ABC</span> '
        "縦。</p>")
    # An orientation on the chapter's html element
    # applies to its blocks; a block stating its own
    # wins.
    book = extract_epub_text(make_book([("c1", "cap1.xhtml",
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'style="writing-mode: vertical-rl; '
        'text-orientation: upright">'
        "<head><title>章</title></head><body>"
        "<p>縦です。</p>"
        '<p style="text-orientation: sideways">横です。</p>'
        "</body></html>")]))
    first, second = book.chapters[0].blocks
    assert first.text_orientation == "upright"
    assert second.text_orientation == "sideways"


def test_cascade_and_unread_values():
    book = linked(
        '<p>a <span class="x" '
        'style="text-orientation: mixed">1</span> '
        'b <span class="y" '
        'style="text-orientation: mixed">2</span> '
        'c <span class="y" '
        'style="text-orientation: mixed !important">3'
        "</span> "
        'd <span style="text-orientation: sideways-left">4'
        "</span> "
        'e <span style="-epub-text-orientation: upright">5'
        "</span> "
        'f <span style="text-orientation: sideways-right; '
        'background: url(https://example.invalid/x)">6</span> '
        'g <span style="text-orientation: upright; '
        'text-orientation: bogus; '
        'text-orientation: sideways">7</span> '
        'h <span style="text-combine-upright: all">8</span>'
        " fim.</p>",
        ".x { text-orientation: upright; }"
        ".y { text-orientation: upright !important; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1 mixed); sheet
    # !important beats a normal inline (2); inline
    # !important beats everything (3 mixed);
    # sideways-left, vendor-prefixed, and
    # text-combine-upright state nothing (4, 5, 8
    # plain); sideways-right reads as sideways beside a
    # hostile declaration (6); the last valid
    # declaration wins (7).
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1",
         frozenset({"orientation-mixed"})),
        ("EpubEmphasis", "2",
         frozenset({"orientation-upright"})),
        ("EpubEmphasis", "3",
         frozenset({"orientation-mixed"})),
        ("EpubEmphasis", "6",
         frozenset({"orientation-sideways"})),
        ("EpubEmphasis", "7",
         frozenset({"orientation-sideways"})),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html
    assert "sideways-left" not in html
    assert "text-combine" not in html


def test_html_fallback_text_orientation():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.v { writing-mode: vertical-rl; "
            "text-orientation: upright; }"
            ".m { text-orientation: mixed; }"
            "</style></head><body>"
            '<div class="v"><p>縦書きです。'
            '<p class="m">横書きです。</div>'
            '<p>横 <span class="v">縦</span> 横'
            '<table><tr><td class="v">セル<td>plain</table>'
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    assert [str(block) for block in blocks] == [
        "縦書きです。", "横書きです。", "横 縦 横",
        "セル | plain"]
    # The container's orientation inherits into the
    # unclosed paragraph inside it; the stated mixed
    # switches the next one back.
    assert [block.text_orientation for block in blocks[:2]] == [
        "upright", "mixed"]
    assert ("EpubEmphasis", "縦",
            frozenset({"writing-vertical-rl",
                       "orientation-upright"})) in shapes(blocks[2])
    row = blocks[3]
    assert [(cell.text, cell.text_orientation)
            for cell in row.cells] == [
        ("セル", "upright"), ("plain", "")]


def test_reader_rechecks_hand_built_text_orientation():
    # Extraction already reduces the orientation to the
    # allowlist; the reader checks again, so a hand-built
    # run/block/cell can only ever produce the fixed
    # declaration.
    assert _emphasized_html(
        "x", frozenset({"orientation-upright", "evil"})) == (
        '<span style="text-orientation:upright">x</span>')
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"orientation-upright"}),
        suppress_text_orientation="upright") == "x"
    block = EpubParagraph(
        "x", ["x"],
        text_orientation='upright"><script>alert(1)</script>')
    assert block.text_orientation == ""
    assert _text_orientation_declarations(block) == []
    block.text_orientation = (
        'upright"><script>alert(1)</script>')
    assert _text_orientation_declarations(block) == []
    cell = EpubCell(text="x", text_orientation="sideways-left")
    assert cell.text_orientation == ""
    assert _text_orientation_declarations(cell) == []
