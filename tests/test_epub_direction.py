"""EPUB text direction: a right-to-left chapter (Arabic,
Hebrew, Persian, Urdu) stating ``dir="rtl"`` or CSS
``direction: rtl`` flattened into left-to-right text. The
reader now reads direction from the ``dir`` attribute and
from inline/stylesheet CSS under the same cascade as
``text-align`` (CSS beats the attribute, a presentational
hint), reduced to the allowlisted ``rtl``/``ltr`` words on
the block, the table cell, and the inline run — inherited
from containers until a nested element states the other
direction, and back again after it. ``dir="auto"`` (a guess
from the first strong character) and invalid values state
nothing. ``direction`` inherits with ``ltr`` its initial
value: a stated ``initial`` states that ``ltr`` again,
carried so a nested reset inside an ``rtl`` container
works, a stated ``inherit``/``unset`` keeps the enclosing
value (beating a ``dir`` hint beside it, as CSS), and
``revert``, a keyword beside another or twice, quoted or
functional values, and vendor-prefixed spellings state
nothing. The value only governs the directionality of
content the reader already renders; the bidirectional
algorithm itself is the browser's; a stated CSS ``unicode-bidi`` is read (see
``test_epub_unicode_bidi``), but ``<bdi>``/``<bdo>`` are
not read. Plain text for search is unchanged, and no book-supplied
string reaches the page."""

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import EpubParagraph
from cypherlibrary.reader import (
    _block_html, _dir_attr, _emphasized_html, _row_html,
    _segments_html,
)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_dir_attribute_inheritance_and_nested_override():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<div dir="rtl"><p>سلام <span dir="ltr">hello</span> عالم</p>'
        '<p dir="ltr">left</p></div><p>plain</p>',
    ))]))
    rtl, ltr, plain = book.chapters[0].blocks
    # Plain text is the author's words in order, unchanged.
    assert str(rtl) == "سلام hello عالم"
    # The container's direction is the block's, the nested
    # span switches its run, and the words after it switch back.
    assert rtl.direction == "rtl"
    assert shapes(rtl) == [
        ("EpubEmphasis", "سلام", frozenset({"rtl"})),
        ("str", " ", frozenset()),
        ("EpubEmphasis", "hello", frozenset({"ltr"})),
        ("str", " ", frozenset()),
        ("EpubEmphasis", "عالم", frozenset({"rtl"})),
    ]
    assert _block_html(rtl, _segments_html(rtl.segments)) == (
        '<p dir="rtl"><span dir="rtl">سلام</span> '
        '<span dir="ltr">hello</span> '
        '<span dir="rtl">عالم</span></p>')
    assert ltr.direction == "ltr"
    assert plain.direction == ""
    assert shapes(plain) == [("str", "plain", frozenset())]


def test_html_element_direction_and_body_override():
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" dir="rtl">'
        "<head><title>Capítulo</title></head>"
        '<body><p>سلام</p><p dir="ltr">hello</p></body></html>')
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", xhtml)]))
    assert [block.direction for block in book.chapters[0].blocks] == [
        "rtl", "ltr"]
    # The body's own statement wins over the html element's.
    xhtml = xhtml.replace("<body>", '<body dir="ltr">')
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", xhtml)]))
    assert [block.direction for block in book.chapters[0].blocks] == [
        "ltr", "ltr"]


def test_css_inline_stylesheet_links_and_cells():
    book = linked(
        '<p style="direction: rtl">um</p>'
        '<p class="r">dois</p>'
        '<p>Texto <span class="r">nota</span> '
        '<a class="r" href="cap1.xhtml">link</a> fim.</p>'
        '<table dir="rtl"><tr><td>célula</td>'
        '<td dir="ltr">cell</td></tr></table>',
        ".r { direction: rtl; }")
    inline, sheet, block, row = book.chapters[0].blocks
    assert inline.direction == sheet.direction == "rtl"
    assert ("EpubEmphasis", "nota",
            frozenset({"rtl"})) in shapes(block)
    links = [s for s in block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("link", frozenset({"rtl"}))]
    assert '<a href="#chapter-0"><span dir="rtl">link</span></a>' in (
        _segments_html(block.segments))
    # The table's direction is each cell's until a cell states
    # its own; the reader sets it on the cell itself.
    assert [cell.direction for cell in row.cells] == ["rtl", "ltr"]
    assert _row_html(row, "") == (
        '<tr><td dir="rtl"><span dir="rtl">célula</span></td>'
        '<td dir="ltr"><span dir="ltr">cell</span></td></tr>')


def test_cascade_css_beats_dir_attribute():
    book = linked(
        '<p class="r" dir="ltr">a</p>'
        '<p class="r" style="direction: ltr">b</p>'
        '<p class="i" style="direction: ltr">c</p>'
        '<p class="r" style="direction: ltr !important">d</p>'
        '<p id="x" class="r">e</p>'
        '<p dir="rtl" style="direction: sideways">f</p>',
        ".r { direction: rtl; }"
        ".i { direction: rtl !important; }"
        "#x { direction: ltr; }")
    # A stylesheet rule beats the dir hint (a); a normal inline
    # style beats a normal rule (b); a sheet !important beats a
    # normal inline (c); an inline !important beats everything
    # (d); the id rule is more specific than the class rule
    # (e); an invalid CSS value states nothing, so the dir
    # hint holds (f).
    assert [block.direction for block in book.chapters[0].blocks] == [
        "rtl", "ltr", "rtl", "ltr", "ltr", "rtl"]


def test_auto_invalid_and_hostile_values_state_nothing():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p dir="auto">a</p><p dir="sideways">b</p>'
        '<p dir="rtl&quot; onclick=&quot;evil">c</p>'
        '<p style="direction: rtl; '
        'background: url(https://example.invalid/x)">d</p>'
        '<p><bdi>e</bdi> <bdo dir="rtl">f</bdo> '
        '<span style="unicode-bidi: bidi-override">g</span></p>',
    ))]))
    blocks = book.chapters[0].blocks
    # auto/invalid/hostile dir values are not read; the valid
    # declaration beside a hostile one counts.
    assert [block.direction for block in blocks] == [
        "", "", "", "rtl", ""]
    html = "".join(
        _block_html(block, _segments_html(block.segments))
        for block in blocks)
    assert "evil" not in html and "onclick" not in html
    assert "example.invalid" not in html and "url(" not in html
    # bdi/bdo are not read (documented limit): their words
    # read plain, in no stated direction. The bdo's dir
    # attribute is not honoured either — honouring it
    # without the override would state a direction the
    # element does not mean as ordinary directionality. A
    # stated CSS unicode-bidi is read, though: g carries
    # its allowlisted bidi-override entry.
    assert shapes(blocks[4]) == [
        ("str", "e f", frozenset()),
        ("str", " ", frozenset()),
        ("EpubEmphasis", "g",
         frozenset({"unicode-bidi:bidi-override"}))]


def test_html_fallback_inheritance_and_override():
    html = ("<html dir=\"rtl\"><head><title>Capítulo</title>"
            "<style>.l { direction: ltr; }</style></head><body>"
            '<div><p>سلام <span class="l">hello</span> عالم'
            '<p dir="ltr">left'
            '<ul dir="rtl"><li>item um<li dir="ltr">item dois</ul>'
            "<table><tr><td>célula "
            '<span dir="ltr">in</span></td>'
            '<td dir="ltr">cell</td></tr></table>'
            "<p>depois</p></div></body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    assert [str(block) for block in blocks] == [
        "سلام hello عالم", "left", "item um", "item dois",
        "célula in | cell", "depois"]
    # The html element's direction reaches every block that
    # states none nearer — including after the list and table
    # (an unclosed paragraph's ltr must not leak into them).
    assert [block.direction for block in blocks] == [
        "rtl", "ltr", "rtl", "ltr", "", "rtl"]
    assert ("EpubEmphasis", "hello",
            frozenset({"ltr"})) in shapes(blocks[0])
    row = blocks[4]
    assert [cell.direction for cell in row.cells] == ["rtl", "ltr"]
    assert _row_html(row, "") == (
        '<tr><td dir="rtl"><span dir="rtl">célula</span> '
        '<span dir="ltr">in</span></td>'
        '<td dir="ltr"><span dir="ltr">cell</span></td></tr>')


def test_reader_rechecks_the_allowlist():
    # A hand-built run/block can only ever produce the two
    # fixed attributes.
    assert _emphasized_html(
        "x", frozenset({"rtl", "evil"})) == '<span dir="rtl">x</span>'
    assert _emphasized_html(
        "x", frozenset({"ltr", "evil"})) == '<span dir="ltr">x</span>'
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    assert EpubParagraph("x", direction="rtl;evil").direction == ""
    assert _dir_attr(EpubParagraph("x", direction="rtl")) == (
        ' dir="rtl"')
    assert _dir_attr(object()) == ""


def test_initial_resets_inside_rtl_inline_and_stylesheet():
    book = linked(
        '<div style="direction: rtl"><p>'
        '<span style="direction: initial">a</span> b '
        '<span style="direction: INITIAL">c</span></p></div>'
        '<div class="r"><p><span class="i">d</span> e</p></div>'
        '<p style="direction: initial">f</p>',
        ".r { direction: rtl; }"
        ".i { direction: initial; }")
    inline, sheet, top = book.chapters[0].blocks
    # ``ltr`` is the initial value and ``initial``
    # states it again, carried like a stated ``ltr``
    # so the nested reset inside the ``rtl``
    # container keeps its own direction, inline or
    # by class, and the enclosing value resumes
    # after it; at the top it rides as stated too.
    assert shapes(inline) == [
        ("EpubEmphasis", "a", frozenset({"ltr"})),
        ("str", " ", frozenset()),
        ("EpubEmphasis", "b", frozenset({"rtl"})),
        ("str", " ", frozenset()),
        ("EpubEmphasis", "c", frozenset({"ltr"})),
    ]
    assert shapes(sheet) == [
        ("EpubEmphasis", "d", frozenset({"ltr"})),
        ("str", " ", frozenset()),
        ("EpubEmphasis", "e", frozenset({"rtl"})),
    ]
    assert top.direction == "ltr"
    assert _segments_html(inline.segments) == (
        '<span dir="ltr">a</span> '
        '<span dir="rtl">b</span> '
        '<span dir="ltr">c</span>')


def test_inherit_and_unset_keep_the_enclosing_direction():
    book = linked(
        '<div style="direction: rtl"><p>'
        '<span style="direction: inherit">a</span> '
        '<span style="direction: unset">b</span></p>'
        '<p dir="ltr" style="direction: inherit">c</p>'
        '<p dir="ltr" class="u">d</p>'
        '<p class="h" style="direction: ltr">e</p></div>',
        ".u { direction: unset; }"
        ".h { direction: inherit !important; }")
    block, hint, sheet_hint, important = (
        book.chapters[0].blocks)
    # ``direction`` inherits, so ``inherit`` and
    # ``unset`` both keep the enclosing ``rtl``;
    # as CSS they beat the ``dir`` hint beside
    # them, and a sheet ``inherit !important``
    # beats a normal inline ``ltr``.
    assert shapes(block) == [
        ("EpubEmphasis", "a b", frozenset({"rtl"}))]
    assert [hint.direction, sheet_hint.direction,
            important.direction] == ["rtl", "rtl", "rtl"]


def test_initial_cascade_specificity_and_important():
    book = linked(
        '<p class="r" style="direction: initial">a</p>'
        '<p class="i" style="direction: initial">b</p>'
        '<p class="r" style="direction: '
        'initial !important">c</p>'
        '<p style="direction: rtl; direction: bogus; '
        'direction: initial">d</p>',
        ".r { direction: rtl; }"
        ".i { direction: rtl !important; }")
    # Inline ``initial`` beats the normal rule (a);
    # sheet ``rtl !important`` beats it (b); inline
    # ``initial !important`` beats everything (c);
    # the last valid declaration wins (d).
    assert [block.direction
            for block in book.chapters[0].blocks] == [
                "ltr", "rtl", "ltr", "ltr"]


def test_unread_direction_values_state_nothing():
    book = linked(
        '<div style="direction: rtl"><p>'
        '<span style="direction: revert">a</span> '
        '<span style="direction: var(--evil)">b</span> '
        '<span style="direction: calc(rtl)">c</span> '
        '<span style="direction: rtl rtl">d</span> '
        '<span style="direction: rtl ltr">e</span> '
        '<span style="-webkit-direction: ltr">f</span> '
        "<span style=\"direction: 'ltr'\">g</span> "
        '<span style="direction: sideways">h</span>'
        "</p></div>",
        "")
    block = book.chapters[0].blocks[0]
    # ``revert``, functional or quoted values, a
    # keyword beside another or twice, a
    # vendor-prefixed spelling, and an unknown
    # keyword state nothing: the enclosing
    # ``rtl`` stands through them all, and no
    # book CSS text reaches the page.
    assert shapes(block) == [
        ("EpubEmphasis", "a b c d e f g h",
         frozenset({"rtl"}))]
    html = _segments_html(block.segments)
    assert "evil" not in html and "var(" not in html
    assert "calc(" not in html


def test_initial_in_lists_cells_links_and_html_fallback():
    book = linked(
        '<ul style="direction: rtl"><li>item '
        '<span style="direction: initial">in</span>'
        "</li></ul>"
        '<table style="direction: rtl"><tr><td>cel '
        '<span style="direction: initial">in</span>'
        "</td></tr></table>"
        '<p>Texto <a style="direction: rtl" '
        'href="cap1.xhtml">link</a> fim.</p>',
        "")
    item, row, block = book.chapters[0].blocks
    # The reset rides inside list items and table
    # cells the same way, and a link stated
    # ``rtl`` carries it on the link run.
    assert ("EpubEmphasis", "in",
            frozenset({"ltr"})) in shapes(item)
    assert [cell.direction for cell in row.cells] == ["rtl"]
    assert ("EpubEmphasis", "in",
            frozenset({"ltr"})) in shapes(row.cells[0])
    links = [s for s in block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("link", frozenset({"rtl"}))]
    # The HTML fallback carries the same way: the
    # block keeps the container's ``rtl`` and the
    # class-stated ``initial`` resets its run.
    html = ("<html><head><title>Capítulo</title>"
            "<style>.r { direction: rtl; }"
            ".i { direction: initial; }</style></head>"
            '<body><div class="r"><p>um '
            '<span class="i">dois</span> três'
            "</div></body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", html)]))
    block = book.chapters[0].blocks[0]
    assert block.direction == "rtl"
    assert ("EpubEmphasis", "dois",
            frozenset({"ltr"})) in shapes(block)


def test_reader_rechecks_direction_keywords():
    # The shared re-check: a forged ``initial``
    # marker states ``ltr`` again on the block,
    # while ``inherit``/``unset``/hostile values
    # emit nothing; runs only ever produce the
    # one fixed ``dir`` attribute.
    assert _dir_attr(EpubParagraph(
        "x", direction="initial")) == ' dir="ltr"'
    assert _dir_attr(EpubParagraph(
        "x", direction=" RTL ")) == ' dir="rtl"'
    assert _dir_attr(EpubParagraph(
        "x", direction="inherit")) == ""
    assert _dir_attr(EpubParagraph(
        "x", direction="unset")) == ""
    assert _dir_attr(EpubParagraph(
        "x", direction="rtl rtl")) == ""
    assert _dir_attr(EpubParagraph(
        "x", direction="var(--evil)")) == ""
