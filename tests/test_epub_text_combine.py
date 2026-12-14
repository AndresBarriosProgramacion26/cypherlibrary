"""EPUB CSS text-combine-upright: a vertical book's
short run set horizontally inside the column
(tate-chu-yoko — a year, a number) stacked digit over
digit in the reader. The reader now reads
``text-combine-upright`` from inline styles and the
chapter's stylesheets under the same cascade as
``text-orientation``, reduced to the allowlisted
``combine-all``/``combine-none``/
``combine-digits-2``/``combine-digits-3``/
``combine-digits-4`` words on each run and the one
combine on its block/cell, shown as the one fixed
declaration each names; ``none`` switches an
enclosing combined passage back, ``digits`` with a
count outside 2-4 (or none), vendor-prefixed
(``-webkit-text-combine``/``-epub-text-combine``),
and unknown values state nothing, and no CSS text
reaches the page."""

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import EpubCell, EpubParagraph
from cypherlibrary.reader import (
    _block_html,
    _emphasized_html,
    _paragraph_html,
    _row_html,
    _segments_html,
    _text_combine_declarations,
)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def _html(block):
    return _block_html(block, _paragraph_html(block))


def test_inline_all_and_digits_in_vertical_block_and_run():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p style="writing-mode: vertical-rl">縦 '
        '<span style="text-combine-upright: all">12</span>'
        " 縦。</p>"
        '<p style="writing-mode: vertical-rl; '
        'text-combine-upright: digits 4">2026年</p>',
    ))]))
    block, digits = book.chapters[0].blocks
    # Plain text/search unchanged; a combined passage
    # inside a vertical paragraph states its combine
    # on the run alone.
    assert str(block) == "縦 12 縦。"
    assert block.text_combine == ""
    assert ("EpubEmphasis", "12",
            frozenset({"writing-vertical-rl",
                       "combine-all"})) in shapes(block)
    assert _html(block) == (
        '<p style="writing-mode:vertical-rl;max-height:70vh;'
        'overflow-x:auto">縦 '
        '<span style="text-combine-upright:all">12</span>'
        " 縦。</p>")
    # A block stating digits 4 carries it once on the
    # block, not repeated on its run.
    assert digits.text_combine == "digits 4"
    assert _html(digits) == (
        '<p style="writing-mode:vertical-rl;max-height:70vh;'
        'overflow-x:auto;text-combine-upright:digits 4">'
        "2026年</p>")


def test_stylesheet_container_links_list_and_cells():
    book = linked(
        '<div class="v"><p>縦 12です。</p>'
        '<p class="n">縦 34です。</p></div>'
        '<p>Texto <a class="u" href="cap1.xhtml">56</a> '
        "fim.</p>"
        '<ul class="v"><li>78</li></ul>'
        '<table><tr><td class="v">セル 90</td><td>plain</td>'
        "</tr></table>",
        ".v { writing-mode: vertical-rl; "
        "text-combine-upright: all; }"
        ".n { text-combine-upright: none; }"
        ".u { text-combine-upright: digits 2; }")
    block, reset, linked_block, item, row = (
        book.chapters[0].blocks)
    # Stated on the container around the prose, it is
    # carried into the paragraph inside; a stated
    # none switches it back.
    assert block.text_combine == "all"
    assert _html(block) == (
        '<p style="writing-mode:vertical-rl;max-height:70vh;'
        'overflow-x:auto;text-combine-upright:all">'
        "縦 12です。</p>")
    assert reset.text_combine == "none"
    assert _html(reset) == (
        '<p style="writing-mode:vertical-rl;max-height:70vh;'
        'overflow-x:auto;text-combine-upright:none">'
        "縦 34です。</p>")
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("56", frozenset({"combine-digits-2"}))]
    assert (item.kind, item.text_combine) == ("li", "all")
    assert [(cell.text, cell.text_combine)
            for cell in row.cells] == [
        ("セル 90", "all"), ("plain", "")]
    assert _row_html(row, _paragraph_html(row)) == (
        '<tr><td style="writing-mode:vertical-rl;'
        'max-height:70vh;overflow-x:auto;'
        'text-combine-upright:all">セル 90</td>'
        "<td>plain</td></tr>")


def test_inheritance_nested_reset_and_chapter_combine():
    book = linked(
        '<div class="v"><p>縦 <span class="n">12</span> '
        "縦。</p></div>",
        ".v { writing-mode: vertical-rl; "
        "text-combine-upright: all; }"
        ".n { text-combine-upright: none; }")
    (block,) = book.chapters[0].blocks
    # The container's combine is the block's; the
    # nested passage states its own reset, and the
    # words after it closes return to combined (the
    # block's declaration, no wrapper of their own).
    assert block.text_combine == "all"
    assert _html(block) == (
        '<p style="writing-mode:vertical-rl;max-height:70vh;'
        'overflow-x:auto;text-combine-upright:all">縦 '
        '<span style="text-combine-upright:none">12</span> '
        "縦。</p>")
    # A combine on the chapter's html element is
    # carried to its blocks; a block stating its own
    # wins.
    book = extract_epub_text(make_book([("c1", "cap1.xhtml",
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'style="writing-mode: vertical-rl; '
        'text-combine-upright: all">'
        "<head><title>章</title></head><body>"
        "<p>縦です。</p>"
        '<p style="text-combine-upright: digits 2">'
        "横です。</p>"
        "</body></html>")]))
    first, second = book.chapters[0].blocks
    assert first.text_combine == "all"
    assert second.text_combine == "digits 2"


def test_cascade_and_unread_values():
    book = linked(
        '<p>a <span class="x" '
        'style="text-combine-upright: none">1</span> '
        'b <span class="y" '
        'style="text-combine-upright: none">2</span> '
        'c <span class="y" '
        'style="text-combine-upright: none !important">3'
        "</span> "
        'd <span style="text-combine-upright: digits 5">4'
        "</span> "
        'e <span style="text-combine-upright: digits">5'
        "</span> "
        'f <span style="-webkit-text-combine: all">6</span> '
        'g <span style="-epub-text-combine: all">7</span> '
        'h <span style="text-combine-upright: digits 2; '
        'background: url(https://example.invalid/x)">8</span> '
        'i <span style="text-combine-upright: all; '
        'text-combine-upright: bogus; '
        'text-combine-upright: digits 3">9</span>'
        " fim.</p>",
        ".x { text-combine-upright: all; }"
        ".y { text-combine-upright: all !important; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1 none); sheet
    # !important beats a normal inline (2); inline
    # !important beats everything (3 none); digits
    # with a count outside 2-4 or no count, and the
    # vendor-prefixed spellings, state nothing (4-7
    # plain); digits 2 reads beside a hostile
    # declaration (8); the last valid declaration
    # wins (9).
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1",
         frozenset({"combine-none"})),
        ("EpubEmphasis", "2",
         frozenset({"combine-all"})),
        ("EpubEmphasis", "3",
         frozenset({"combine-none"})),
        ("EpubEmphasis", "8",
         frozenset({"combine-digits-2"})),
        ("EpubEmphasis", "9",
         frozenset({"combine-digits-3"})),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html
    assert "digits 5" not in html
    assert "-webkit" not in html and "-epub" not in html


def test_html_fallback_text_combine():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.v { writing-mode: vertical-rl; "
            "text-combine-upright: all; }"
            ".n { text-combine-upright: none; }"
            "</style></head><body>"
            '<div class="v"><p>縦書きです。'
            '<p class="n">横書きです。</div>'
            '<p>横 <span class="v">縦</span> 横'
            '<table><tr><td class="v">セル<td>plain</table>'
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    assert [str(block) for block in blocks] == [
        "縦書きです。", "横書きです。", "横 縦 横",
        "セル | plain"]
    # The container's combine is carried into the
    # unclosed paragraph inside it; the stated none
    # switches the next one back.
    assert [block.text_combine for block in blocks[:2]] == [
        "all", "none"]
    assert ("EpubEmphasis", "縦",
            frozenset({"writing-vertical-rl",
                       "combine-all"})) in shapes(blocks[2])
    row = blocks[3]
    assert [(cell.text, cell.text_combine)
            for cell in row.cells] == [
        ("セル", "all"), ("plain", "")]


def test_reader_rechecks_hand_built_text_combine():
    # Extraction already reduces the combine to the
    # allowlist; the reader checks again, so a
    # hand-built run/block/cell can only ever produce
    # the fixed declaration.
    assert _emphasized_html(
        "12", frozenset({"combine-all", "evil"})) == (
        '<span style="text-combine-upright:all">12</span>')
    assert _emphasized_html(
        "12", frozenset({"combine-digits-3"})) == (
        '<span style="text-combine-upright:digits 3">'
        "12</span>")
    assert _emphasized_html("12", frozenset({"evil"})) == "12"
    assert _emphasized_html(
        "12", frozenset({"combine-all"}),
        suppress_text_combine="all") == "12"
    block = EpubParagraph(
        "x", ["x"],
        text_combine='all"><script>alert(1)</script>')
    assert block.text_combine == ""
    assert _text_combine_declarations(block) == []
    block.text_combine = 'all"><script>alert(1)</script>'
    assert _text_combine_declarations(block) == []
    cell = EpubCell(text="x", text_combine="digits 5")
    assert cell.text_combine == ""
    assert _text_combine_declarations(cell) == []
    cell = EpubCell(text="x", text_combine="digits 2")
    assert _text_combine_declarations(cell) == [
        "text-combine-upright:digits 2"]
