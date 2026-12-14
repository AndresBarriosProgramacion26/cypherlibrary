"""EPUB CSS caption-side: which side of its
table the book places the table caption on,
flattened to the reader's default position.
The reader now reads ``caption-side`` from
inline styles and the chapter's stylesheets
under the same cascade as the other stated
presentation, reduced to one allowlisted
``caption-side:<side>`` entry (``top``/
``bottom`` only, the sides the current CSS
table model states; the older ``left``/
``right`` sides are not read) and shown as
the one fixed ``caption-side`` declaration it
names; ``top`` is the initial side, so it
rides unstated and stating it — or
``initial`` — only resets an inherited side,
while ``inherit``/``unset`` state nothing and
keep the enclosing side, a multiple or hostile
value states nothing while the words beside
it still show, and no CSS text reaches the
page. The side only places a table caption
the book itself states; no caption is
invented, and this reader rebuilds a caption
as a paragraph of its own outside the table
grid, so the carried side does not move it
in the current layout."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_inline_values():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Um <span style="caption-side: '
        'bottom">dois</span> e '
        '<span style="caption-side: '
        'BOTTOM">três</span> e '
        '<span style="caption-side: top">'
        "quatro</span> fim.</p>"
        '<table style="caption-side: bottom">'
        "<caption>Legenda um</caption>"
        "<tr><td>célula um</td></tr></table>",
    ))]))
    block, caption, row = book.chapters[0].blocks
    # The words themselves are never rewritten; only
    # the showing is stated, canonicalised however
    # the book cased it. A stated ``top`` is the
    # initial side and rides unstated (quatro plain).
    assert str(block) == "Um dois e três e quatro fim."
    bottom = frozenset({"caption-side:bottom"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "dois", bottom),
        ("EpubEmphasis", "três", bottom),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="caption-side: '
            'bottom">dois</span>') in html
    # Stated on the table, the side is inherited by
    # the caption inside it, as in a browser.
    assert shapes(caption) == [
        ("EpubEmphasis", "Legenda um", bottom)]
    assert _segments_html(caption.segments) == (
        '<span style="caption-side: bottom">'
        "Legenda um</span>")
    first = row.cells[0]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula um", bottom)]


def test_stylesheet_container_links_cells_and_lists():
    book = linked(
        '<div class="cb"><p>Texto um.</p></div>'
        '<p>Texto <a class="cb" href="cap1.xhtml">'
        "nota um</a> fim.</p>"
        '<table class="ct"><caption class="cb">'
        "Legenda um</caption>"
        '<tr class="cb">'
        "<td>célula um</td>"
        '<td><span class="ct">célula um</span></td>'
        "</tr></table>"
        '<ul><li><span class="cb">item um</span></li>'
        "</ul>",
        ".cb { caption-side: bottom; }"
        ".ct { caption-side: top; }")
    block, linked_block, caption, row, item = (
        book.chapters[0].blocks)
    # Stated on the container around the prose, the
    # side is carried into the paragraph inside it.
    bottom = frozenset({"caption-side:bottom"})
    assert shapes(block) == [
        ("EpubEmphasis", "Texto um.", bottom)]
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um", bottom)]
    # A side stated on the caption itself replaces
    # the table's; a side stated on the row holds
    # for its cells, and a nearer stated ``top``
    # in a cell resets back to the initial side,
    # riding unstated.
    assert shapes(caption) == [
        ("EpubEmphasis", "Legenda um", bottom)]
    first, second = row.cells
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula um", bottom)]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in second.segments] == [
        ("str", "célula um", frozenset())]
    assert ("EpubEmphasis", "item um",
            bottom) in shapes(item)


def test_cascade_specificity_and_important():
    book = linked(
        '<p>a <span class="x" '
        'style="caption-side: top">1</span> '
        'b <span class="y" '
        'style="caption-side: top">2</span> '
        'c <span class="y" style="caption-side: '
        'top !important">3</span> '
        'd <span>4</span> e <span class="c">5</span> '
        'f <span class="c" id="i">6</span> '
        'g <span style="caption-side: bottom; '
        'caption-side: bogus; '
        'caption-side: top">7</span> '
        'h <span style="caption-side: bottom; '
        "background: url(https://example.invalid/x)\">8"
        "</span> fim.</p>",
        ".x { caption-side: bottom; }"
        ".y { caption-side: bottom !important; }"
        "span { caption-side: bottom; }"
        ".c { caption-side: top; }"
        "#i { caption-side: bottom; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1, reset to
    # the initial ``top`` and so unstated); sheet
    # !important beats a normal inline (2);
    # inline !important beats everything (3).
    # Specificity: element (4), class over
    # element (5), id over class (6). The last
    # valid declaration wins (7); the valid
    # declaration beside a hostile one counts (8).
    bottom = frozenset({"caption-side:bottom"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "2", bottom),
        ("EpubEmphasis", "4", bottom),
        ("EpubEmphasis", "6", bottom),
        ("EpubEmphasis", "8", bottom),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_initial_reset_and_restore():
    book = linked(
        '<p>a <span class="cb">1<span class="ct">2'
        "</span>3</span> b "
        '<span class="ct">'
        '<span style="caption-side: bottom">4</span>'
        "</span> c "
        '<span class="cb">'
        '<span style="caption-side: initial">5</span>'
        '<span style="caption-side: inherit">6</span>'
        '<span style="caption-side: unset">7</span>'
        "</span> fim.</p>",
        ".cb { caption-side: bottom; }"
        ".ct { caption-side: top; }")
    block = book.chapters[0].blocks[0]
    # A stated ``top`` (2) resets the enclosing
    # ``bottom`` back to the initial side, riding
    # unstated, and the enclosing side resumes
    # after it (3); a stated ``bottom`` (4)
    # replaces the inherited side rather than
    # stacking with it. ``initial`` (5) states
    # that same ``top`` and resets likewise,
    # while ``inherit``/``unset`` (6-7) state
    # nothing, so the enclosing side is kept
    # through them.
    bottom = frozenset({"caption-side:bottom"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", bottom),
        ("EpubEmphasis", "3", bottom),
        ("EpubEmphasis", "4", bottom),
        ("EpubEmphasis", "67", bottom),
    ]


def test_allowlisted_sides_only():
    book = linked(
        '<p>a <span style="caption-side: '
        'bottom">1</span> '
        'b <span style="caption-side: '
        'top">2</span> '
        'c <span style="caption-side: '
        'left">3</span> '
        'd <span style="caption-side: '
        'right">4</span> '
        'e <span style="caption-side: '
        'inline-start">5</span> '
        'f <span style="caption-side: '
        'block-end">6</span> fim.</p>',
        "")
    block = book.chapters[0].blocks[0]
    # Only ``top``/``bottom`` are read — the sides
    # the current CSS table model states (1, and
    # 2 the initial side riding unstated); the
    # older ``left``/``right`` sides and the
    # logical sides state nothing (3-6), as this
    # reader's caption is a paragraph of its own,
    # never a box beside the grid.
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1",
         frozenset({"caption-side:bottom"})),
    ]


def test_unread_values_state_nothing():
    book = linked(
        '<p>a <span style="caption-side: '
        'bottom bottom">1</span> '
        'b <span style="caption-side: '
        'bottom top">2</span> '
        'c <span style="caption-side: '
        'inherit">3</span> '
        'd <span style="caption-side: '
        'unset">4</span> '
        'e <span style="caption-side: '
        'revert">5</span> '
        'f <span style="caption-side: '
        'var(--evil)">6</span> '
        'g <span style="caption-side: '
        'calc(bottom)">7</span> '
        'h <span style="caption-side: '
        'url(https://example.invalid/x)">8</span> '
        "i <span style=\"caption-side: "
        "'bottom'\">9</span> "
        'j <span style="-moz-caption-side: '
        'bottom">10</span> '
        'k <span style="caption-side: '
        'bogus">11</span> fim.</p>'
        '<p class="cb">l <span style="caption-side: '
        'bogus">12</span> '
        'm <span style="caption-side: '
        'var(--evil)">13</span> fim.</p>',
        ".cb { caption-side: bottom; }")
    first, second = book.chapters[0].blocks
    # A side beside another, a side twice,
    # inherit/unset/revert, a quoted or
    # functional value, a vendor-prefixed
    # spelling, and an unknown value state
    # nothing (1-11 plain text).
    assert [shape for shape in shapes(first)
            if shape[0] == "EpubEmphasis"] == []
    # An unread value states nothing at all: the
    # enclosing ``bottom`` stands through it
    # (12-13).
    assert shapes(second) == [
        ("EpubEmphasis",
         "l 12 m 13 fim.",
         frozenset({"caption-side:bottom"}))]
    html = (_segments_html(first.segments)
            + _segments_html(second.segments))
    assert "var(" not in html and "url(" not in html
    assert "example.invalid" not in html
    assert "bogus" not in html
    assert "-moz" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.cb { caption-side: bottom; }"
            "</style></head><body>"
            '<p>Um <span class="cb">1</span> e '
            '<span class="cb">a<span '
            'style="caption-side: top">b'
            "</span>c</span> e "
            '<span class="cb">d<span '
            'style="caption-side: initial">e'
            "</span>f</span> e "
            '<span class="cb"><span '
            'style="caption-side: inherit">g</span></span> fim'
            '<table><caption style="caption-side: '
            'bottom">Legenda um</caption>'
            "<tr><td>célula um</td></tr></table>"
            '<p>Sem fechar <span class="cb">2 aberta'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    bottom = frozenset({"caption-side:bottom"})
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", bottom),
        ("EpubEmphasis", "a", bottom),
        ("EpubEmphasis", "c", bottom),
        # ``initial`` states the initial ``top``,
        # so e resets unstated between d and f.
        ("EpubEmphasis", "d", bottom),
        ("EpubEmphasis", "f", bottom),
        ("EpubEmphasis", "g", bottom),
    ]
    # A caption stated ``bottom`` in the HTML
    # fallback carries the side on its own words.
    assert shapes(blocks[1]) == [
        ("EpubEmphasis", "Legenda um", bottom)]
    assert shapes(blocks[-2])[-1] == (
        "EpubEmphasis", "2 aberta", bottom)
    assert shapes(blocks[-1]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the side: a hand-built
    # run can only ever produce the allowlisted
    # declaration, several stated sides get the
    # first usable one in sorted order, and a
    # multiple or hostile kind is never emitted,
    # while ``bottom`` is emitted as stated
    # however it was cased; the initial ``top``
    # needs no declaration.
    assert _emphasized_html(
        "x", frozenset(
            {"caption-side:bottom", "evil"})) == (
        '<span style="caption-side: bottom">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"caption-side:BOTTOM"})) == (
        '<span style="caption-side: bottom">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"caption-side:bottom",
             "caption-side:top"})) == (
        '<span style="caption-side: bottom">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"caption-side:bottom bottom"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"caption-side:left"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"caption-side:right"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"caption-side:bottom;}</style>"
             "<script>alert(1)</script>"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"caption-side:top"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"caption-side:initial"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"caption-side:inherit"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"caption-side:unset"})) == "x"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # The caption side and the tab size compose:
    # each longhand shows as its own fixed
    # declaration.
    assert _emphasized_html(
        "x", frozenset({"tab-size:4",
                        "caption-side:bottom"})) == (
        '<span style="caption-side: bottom">'
        '<span style="tab-size: 4">'
        "x</span></span>")
