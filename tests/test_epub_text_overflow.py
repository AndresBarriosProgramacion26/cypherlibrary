"""EPUB CSS text-overflow: how the book
marks text cut off where it overflows its
box. The reader now reads
``text-overflow`` from inline styles and
the chapter's stylesheets under the same
cascade as the other stated presentation,
reduced to one allowlisted
``text-overflow:<value>`` entry (the
single keyword ``ellipsis`` only) and
shown as the one fixed
``text-overflow:ellipsis`` declaration;
``clip`` is the initial value, so it
rides unstated and stating it — or
``initial`` — only resets a carried
value, while ``inherit``/``unset`` state
nothing and keep the value already
carried, a multiple or hostile value
states nothing while the words beside it
still show, and no CSS text reaches the
page. The two-value form and a quoted
string value are not read either, so the
book's own truncation string is never
emitted. ``text-overflow`` does not
inherit, so — as with ``float`` — the
value rides the runs inside the element
stating it until that element closes.
The value only has visual effect when
content overflows a non-wrapping box,
which this reader's rebuilt wrapping
layout generally does not produce, so the
carried value may not visibly truncate
anything; no truncation is invented."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_inline_values():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Um <span style="text-overflow: '
        'ellipsis">dois</span> e '
        '<span style="text-overflow: '
        'ELLIPSIS">três</span> e '
        '<span style="text-overflow: clip">'
        "quatro</span> fim.</p>"
        '<table style="text-overflow: ellipsis">'
        "<caption>Legenda um</caption>"
        "<tr><td>célula um</td></tr></table>",
    ))]))
    block, caption, row = book.chapters[0].blocks
    # The words themselves are never rewritten; only
    # the marking is stated, canonicalised however
    # the book cased it. A stated ``clip`` is the
    # initial value and rides unstated (quatro
    # plain).
    assert str(block) == "Um dois e três e quatro fim."
    ellipsis = frozenset({"text-overflow:ellipsis"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "dois", ellipsis),
        ("EpubEmphasis", "três", ellipsis),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="text-overflow:ellipsis">'
            "dois</span>") in html
    # Stated on the table, the value rides the
    # caption and the cell inside it until the
    # table closes, as a stated float rides the
    # words inside the floated box.
    assert shapes(caption) == [
        ("EpubEmphasis", "Legenda um", ellipsis)]
    assert _segments_html(caption.segments) == (
        '<span style="text-overflow:ellipsis">'
        "Legenda um</span>")
    first = row.cells[0]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula um", ellipsis)]


def test_stylesheet_container_links_cells_and_lists():
    book = linked(
        '<div class="to"><p>Texto um.</p></div>'
        '<p>Texto <a class="to" href="cap1.xhtml">'
        "nota um</a> fim.</p>"
        '<table class="tc"><caption class="to">'
        "Legenda um</caption>"
        '<tr class="to">'
        "<td>célula um</td>"
        '<td><span class="tc">célula um</span></td>'
        "</tr></table>"
        '<ul><li><span class="to">item um</span></li>'
        "</ul>",
        ".to { text-overflow: ellipsis; }"
        ".tc { text-overflow: clip; }")
    block, linked_block, caption, row, item = (
        book.chapters[0].blocks)
    # Stated on the container around the prose, the
    # value is carried into the paragraph inside
    # it, and no further: it does not inherit, so
    # it rides only inside the stating element.
    ellipsis = frozenset({"text-overflow:ellipsis"})
    assert shapes(block) == [
        ("EpubEmphasis", "Texto um.", ellipsis)]
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um", ellipsis)]
    # A value stated on the caption itself
    # replaces the table's; a value stated on
    # the row holds for its cells, and a nearer
    # stated ``clip`` in a cell resets back to
    # the initial value, riding unstated.
    assert shapes(caption) == [
        ("EpubEmphasis", "Legenda um", ellipsis)]
    first, second = row.cells
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula um", ellipsis)]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in second.segments] == [
        ("str", "célula um", frozenset())]
    assert ("EpubEmphasis", "item um",
            ellipsis) in shapes(item)


def test_cascade_specificity_and_important():
    book = linked(
        '<p>a <span class="x" '
        'style="text-overflow: clip">1</span> '
        'b <span class="y" '
        'style="text-overflow: clip">2</span> '
        'c <span class="y" style="text-overflow: '
        'clip !important">3</span> '
        'd <span>4</span> e <span class="c">5</span> '
        'f <span class="c" id="i">6</span> '
        'g <span style="text-overflow: ellipsis; '
        'text-overflow: bogus; '
        'text-overflow: clip">7</span> '
        'h <span style="text-overflow: ellipsis; '
        "background: url(https://example.invalid/x)\">8"
        "</span> fim.</p>",
        ".x { text-overflow: ellipsis; }"
        ".y { text-overflow: ellipsis !important; }"
        "span { text-overflow: ellipsis; }"
        ".c { text-overflow: clip; }"
        "#i { text-overflow: ellipsis; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1, reset to
    # the initial ``clip`` and so unstated);
    # sheet !important beats a normal inline (2);
    # inline !important beats everything (3).
    # Specificity: element (4), class over
    # element (5), id over class (6). The last
    # valid declaration wins (7); the valid
    # declaration beside a hostile one counts (8).
    ellipsis = frozenset({"text-overflow:ellipsis"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "2", ellipsis),
        ("EpubEmphasis", "4", ellipsis),
        ("EpubEmphasis", "6", ellipsis),
        ("EpubEmphasis", "8", ellipsis),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_initial_reset_and_restore():
    book = linked(
        '<p>a <span class="to">1<span class="tc">2'
        "</span>3</span> b "
        '<span class="tc">'
        '<span style="text-overflow: ellipsis">4</span>'
        "</span> c "
        '<span class="to">'
        '<span style="text-overflow: initial">5</span>'
        '<span style="text-overflow: inherit">6</span>'
        '<span style="text-overflow: unset">7</span>'
        "</span> fim.</p>",
        ".to { text-overflow: ellipsis; }"
        ".tc { text-overflow: clip; }")
    block = book.chapters[0].blocks[0]
    # A stated ``clip`` (2) resets the carried
    # ``ellipsis`` back to the initial value,
    # riding unstated, and the enclosing value
    # resumes after it (3) — the value rides
    # only inside the element stating it, as
    # the property does not inherit; a stated
    # ``ellipsis`` (4) replaces the carried
    # value rather than stacking with it.
    # ``initial`` (5) states that same ``clip``
    # and resets likewise, while
    # ``inherit``/``unset`` (6-7) state nothing,
    # so the value already carried is kept
    # through them.
    ellipsis = frozenset({"text-overflow:ellipsis"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", ellipsis),
        ("EpubEmphasis", "3", ellipsis),
        ("EpubEmphasis", "4", ellipsis),
        ("EpubEmphasis", "67", ellipsis),
    ]


def test_allowlisted_values_only():
    book = linked(
        '<p>a <span style="text-overflow: '
        'ellipsis">1</span> '
        'b <span style="text-overflow: '
        'clip">2</span> '
        'c <span style="text-overflow: '
        'ellipsis clip">3</span> '
        'd <span style="text-overflow: '
        'clip ellipsis">4</span> '
        "e <span style=\"text-overflow: "
        "'…'\">5</span> "
        'f <span style="text-overflow: '
        "&quot;…&quot;\">6</span> "
        'g <span style="text-overflow: '
        'hidden">7</span> fim.</p>',
        "")
    block = book.chapters[0].blocks[0]
    # Only the single keyword ``ellipsis`` is
    # carried (1, and 2 the initial ``clip``
    # riding unstated); the two-value form
    # (3-4), a quoted string value (5-6 — the
    # book's own truncation string is never
    # emitted), and a value belonging to
    # another property (7) state nothing.
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1",
         frozenset({"text-overflow:ellipsis"})),
    ]
    assert "…" not in _segments_html(block.segments)


def test_unread_values_state_nothing():
    book = linked(
        '<p>a <span style="text-overflow: '
        'ellipsis ellipsis">1</span> '
        'b <span style="text-overflow: '
        'ellipsis clip">2</span> '
        'c <span style="text-overflow: '
        'inherit">3</span> '
        'd <span style="text-overflow: '
        'unset">4</span> '
        'e <span style="text-overflow: '
        'revert">5</span> '
        'f <span style="text-overflow: '
        'var(--evil)">6</span> '
        'g <span style="text-overflow: '
        'calc(ellipsis)">7</span> '
        'h <span style="text-overflow: '
        'url(https://example.invalid/x)">8</span> '
        "i <span style=\"text-overflow: "
        "'ellipsis'\">9</span> "
        'j <span style="-moz-text-overflow: '
        'ellipsis">10</span> '
        'k <span style="text-overflow: '
        'bogus">11</span> fim.</p>'
        '<p class="to">l <span style="text-overflow: '
        'bogus">12</span> '
        'm <span style="text-overflow: '
        'var(--evil)">13</span> fim.</p>',
        ".to { text-overflow: ellipsis; }")
    first, second = book.chapters[0].blocks
    # A value beside another, a value twice,
    # inherit/unset/revert, a quoted or
    # functional value, a vendor-prefixed
    # spelling, and an unknown value state
    # nothing (1-11 plain text).
    assert [shape for shape in shapes(first)
            if shape[0] == "EpubEmphasis"] == []
    # An unread value states nothing at all: the
    # carried ``ellipsis`` stands through it
    # (12-13).
    assert shapes(second) == [
        ("EpubEmphasis",
         "l 12 m 13 fim.",
         frozenset({"text-overflow:ellipsis"}))]
    html = (_segments_html(first.segments)
            + _segments_html(second.segments))
    assert "var(" not in html and "url(" not in html
    assert "example.invalid" not in html
    assert "bogus" not in html
    assert "-moz" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.to { text-overflow: ellipsis; }"
            "</style></head><body>"
            '<p>Um <span class="to">1</span> e '
            '<span class="to">a<span '
            'style="text-overflow: clip">b'
            "</span>c</span> e "
            '<span class="to">d<span '
            'style="text-overflow: initial">e'
            "</span>f</span> e "
            '<span class="to"><span '
            'style="text-overflow: inherit">g</span></span> fim'
            '<table><caption style="text-overflow: '
            'ellipsis">Legenda um</caption>'
            "<tr><td>célula um</td></tr></table>"
            '<p>Sem fechar <span class="to">2 aberta'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    ellipsis = frozenset({"text-overflow:ellipsis"})
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", ellipsis),
        ("EpubEmphasis", "a", ellipsis),
        ("EpubEmphasis", "c", ellipsis),
        # ``initial`` states the initial
        # ``clip``, so e resets unstated
        # between d and f.
        ("EpubEmphasis", "d", ellipsis),
        ("EpubEmphasis", "f", ellipsis),
        ("EpubEmphasis", "g", ellipsis),
    ]
    # A caption stated ``ellipsis`` in the HTML
    # fallback carries the value on its own
    # words.
    assert shapes(blocks[1]) == [
        ("EpubEmphasis", "Legenda um", ellipsis)]
    assert shapes(blocks[-2])[-1] == (
        "EpubEmphasis", "2 aberta", ellipsis)
    assert shapes(blocks[-1]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the value: a hand-built
    # run can only ever produce the allowlisted
    # declaration, several stated values get the
    # first usable one in sorted order, and a
    # multiple, quoted-string, or hostile kind
    # is never emitted, while ``ellipsis`` is
    # emitted as stated however it was cased;
    # the initial ``clip`` needs no declaration.
    assert _emphasized_html(
        "x", frozenset(
            {"text-overflow:ellipsis", "evil"})) == (
        '<span style="text-overflow:ellipsis">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"text-overflow:ELLIPSIS"})) == (
        '<span style="text-overflow:ellipsis">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"text-overflow:ellipsis",
             "text-overflow:clip"})) == (
        '<span style="text-overflow:ellipsis">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"text-overflow:ellipsis ellipsis"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"text-overflow:ellipsis clip"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"text-overflow:'…'"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"text-overflow:hidden"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"text-overflow:ellipsis;}</style>"
             "<script>alert(1)</script>"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"text-overflow:clip"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"text-overflow:initial"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"text-overflow:inherit"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"text-overflow:unset"})) == "x"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # The text-overflow value and the
    # list-style-position value compose: each
    # longhand shows as its own fixed
    # declaration.
    assert _emphasized_html(
        "x", frozenset({"list-style-position:inside",
                        "text-overflow:ellipsis"})) == (
        '<span style="text-overflow:ellipsis">'
        '<span style="list-style-position:inside">'
        "x</span></span>")
