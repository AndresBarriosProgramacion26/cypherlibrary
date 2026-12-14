"""EPUB CSS tab-size: how wide the book sets a
tab character — in a ``pre``/code block, say —
flattened to the browser's own default width.
The reader now reads ``tab-size`` from inline
styles and the chapter's stylesheets under the
same cascade as the other stated presentation,
reduced to one canonical ``tab-size:<size>``
entry (a plain non-negative number up to 64,
or a length in px up to 512, em/rem up to 32,
or ch up to 64, a leading ``+``/zeros and
trailing fraction zeros stripped and the unit
lowercase however the book cased it) and shown
as the one fixed ``tab-size`` declaration it
names; ``8`` is the initial size, so it rides
unstated and stating it — or ``normal``/
``initial`` — only resets an inherited size,
while ``inherit``/``unset`` state nothing and
keep the enclosing size, a negative, over-bound,
multiple, or hostile value states nothing while
the words beside it still show, and no CSS text
reaches the page. The size only widens or
narrows tab characters the book itself states;
no tab is invented, so where a passage has
none it changes nothing shown."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_inline_values():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Um <span style="tab-size: '
        '4">dois</span> e '
        '<span style="tab-size: '
        '+02.50">três</span> e '
        '<span style="tab-size: '
        '32PX">quatro</span> e '
        '<span style="tab-size: 8">'
        "cinco</span> fim.</p>"
        '<pre style="tab-size: 4">a\tb</pre>',
    ))]))
    block, pre_block = book.chapters[0].blocks
    # The words themselves are never rewritten; only
    # the showing is stated, canonicalised however
    # the book wrote it. A stated ``8`` is the
    # initial size and rides unstated (cinco plain).
    assert str(block) == (
        "Um dois e três e quatro e cinco fim.")
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "dois",
         frozenset({"tab-size:4"})),
        ("EpubEmphasis", "três",
         frozenset({"tab-size:2.5"})),
        ("EpubEmphasis", "quatro",
         frozenset({"tab-size:32px"})),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="tab-size: '
            '2.5">três</span>') in html
    assert ('<span style="tab-size: '
            '32px">quatro</span>') in html
    # Stated on a pre block, the size rides its
    # words and the tab itself is kept as stated.
    assert str(pre_block) == "a\tb"
    assert shapes(pre_block) == [
        ("EpubEmphasis", "a\tb",
         frozenset({"tab-size:4"}))]
    assert _segments_html(pre_block.segments) == (
        '<span style="tab-size: 4">a\tb</span>')


def test_stylesheet_container_links_cells_and_lists():
    book = linked(
        '<div class="t4"><p>Texto um.</p></div>'
        '<p>Texto <a class="t4" href="cap1.xhtml">'
        "nota um</a> fim.</p>"
        '<table class="t8"><tr class="t4">'
        "<td>célula um</td>"
        '<td><span class="t8">célula um</span></td>'
        "</tr></table>"
        '<ul><li><span class="t4">item um</span></li>'
        "</ul>",
        ".t4 { tab-size: 4; }"
        ".t8 { tab-size: 8; }")
    block, linked_block, row, item = book.chapters[0].blocks
    # Stated on the container around the prose, the
    # size is carried into the paragraph inside it.
    four = frozenset({"tab-size:4"})
    assert shapes(block) == [
        ("EpubEmphasis", "Texto um.", four)]
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um", four)]
    # A size stated on the row replaces the
    # table's for its cells; a nearer statement in
    # a cell wins, and a stated ``8`` there resets
    # back to the initial size, riding unstated.
    first, second = row.cells
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula um", four)]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in second.segments] == [
        ("str", "célula um", frozenset())]
    assert ("EpubEmphasis", "item um",
            four) in shapes(item)


def test_cascade_specificity_and_important():
    book = linked(
        '<p>a <span class="x" '
        'style="tab-size: 8">1</span> '
        'b <span class="y" '
        'style="tab-size: 8">2</span> '
        'c <span class="y" style="tab-size: '
        '8 !important">3</span> '
        'd <span>4</span> e <span class="c">5</span> '
        'f <span class="c" id="i">6</span> '
        'g <span style="tab-size: 2; '
        'tab-size: bogus; '
        'tab-size: 3">7</span> '
        'h <span style="tab-size: 4; '
        "background: url(https://example.invalid/x)\">8"
        "</span> fim.</p>",
        ".x { tab-size: 4; }"
        ".y { tab-size: 4 !important; }"
        "span { tab-size: 4; }"
        ".c { tab-size: 8; }"
        "#i { tab-size: 4; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1, reset to
    # the initial ``8`` and so unstated); sheet
    # !important beats a normal inline (2);
    # inline !important beats everything (3).
    # Specificity: element (4), class over
    # element (5), id over class (6). The last
    # valid declaration wins (7); the valid
    # declaration beside a hostile one counts (8).
    four = frozenset({"tab-size:4"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "2", four),
        ("EpubEmphasis", "4", four),
        ("EpubEmphasis", "6", four),
        ("EpubEmphasis", "7",
         frozenset({"tab-size:3"})),
        ("EpubEmphasis", "8", four),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_initial_and_normal_reset_and_restore():
    book = linked(
        '<p>a <span class="t4">1<span class="t8">2'
        "</span>3</span> b "
        '<span class="t8">'
        '<span style="tab-size: 2">4</span>'
        "</span> c "
        '<span class="t4">'
        '<span style="tab-size: normal">5</span>'
        '<span style="tab-size: initial">6</span>'
        '<span style="tab-size: inherit">7</span>'
        '<span style="tab-size: unset">8</span>'
        "</span> fim.</p>",
        ".t4 { tab-size: 4; }"
        ".t8 { tab-size: 8; }")
    block = book.chapters[0].blocks[0]
    # A stated ``8`` (2) resets the enclosing
    # ``4`` back to the initial size, riding
    # unstated, and the enclosing size resumes
    # after it (3); a stated ``2`` (4) replaces
    # the inherited size rather than stacking
    # with it. ``normal``/``initial`` (5-6) state
    # that same ``8`` and reset likewise, while
    # ``inherit``/``unset`` (7-8) state nothing,
    # so the enclosing size is kept through them.
    four = frozenset({"tab-size:4"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", four),
        ("EpubEmphasis", "3", four),
        ("EpubEmphasis", "4",
         frozenset({"tab-size:2"})),
        ("EpubEmphasis", "78", four),
    ]


def test_bounds():
    book = linked(
        '<p>a <span style="tab-size: 0">1</span> '
        'b <span style="tab-size: 64">2</span> '
        'c <span style="tab-size: 512px">3</span> '
        'd <span style="tab-size: 32em">4</span> '
        'e <span style="tab-size: 32rem">5</span> '
        'f <span style="tab-size: 64ch">6</span> '
        'g <span style="tab-size: .5">7</span> '
        'h <span style="tab-size: 64.1">8</span> '
        'i <span style="tab-size: 513px">9</span> '
        'j <span style="tab-size: 32.1em">10</span> '
        'k <span style="tab-size: 65ch">11</span> '
        "fim.</p>",
        "")
    block = book.chapters[0].blocks[0]
    # Each stated-value bound is inclusive (1-7,
    # ``.5`` canonicalised to ``0.5``); a size
    # past its bound states nothing rather than
    # pushing tab stops across the column (8-11).
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1",
         frozenset({"tab-size:0"})),
        ("EpubEmphasis", "2",
         frozenset({"tab-size:64"})),
        ("EpubEmphasis", "3",
         frozenset({"tab-size:512px"})),
        ("EpubEmphasis", "4",
         frozenset({"tab-size:32em"})),
        ("EpubEmphasis", "5",
         frozenset({"tab-size:32rem"})),
        ("EpubEmphasis", "6",
         frozenset({"tab-size:64ch"})),
        ("EpubEmphasis", "7",
         frozenset({"tab-size:0.5"})),
    ]


def test_unread_values_state_nothing():
    book = linked(
        '<p>a <span style="tab-size: '
        '4 4">1</span> '
        'b <span style="tab-size: '
        '-1">2</span> '
        'c <span style="tab-size: '
        '4pt">3</span> '
        'd <span style="tab-size: '
        'inherit">4</span> '
        'e <span style="tab-size: '
        'unset">5</span> '
        'f <span style="tab-size: '
        'revert">6</span> '
        'g <span style="tab-size: '
        'var(--evil)">7</span> '
        'h <span style="tab-size: '
        'calc(2)">8</span> '
        'i <span style="tab-size: '
        'url(https://example.invalid/x)">9</span> '
        "j <span style=\"tab-size: "
        "'4'\">10</span> "
        'k <span style="-moz-tab-size: '
        '4">11</span> '
        'l <span style="tab-size: '
        'bogus">12</span> fim.</p>'
        '<p class="t4">m <span style="tab-size: '
        'bogus">13</span> '
        'n <span style="tab-size: '
        'var(--evil)">14</span> fim.</p>',
        ".t4 { tab-size: 4; }")
    first, second = book.chapters[0].blocks
    # Two sizes, a negative size, another unit,
    # inherit/unset/revert, a quoted or
    # functional value, a vendor-prefixed
    # spelling, and an unknown value state
    # nothing (1-12 plain text).
    assert [shape for shape in shapes(first)
            if shape[0] == "EpubEmphasis"] == []
    # An unread value states nothing at all: the
    # enclosing ``4`` stands through it (13-14).
    assert shapes(second) == [
        ("EpubEmphasis",
         "m 13 n 14 fim.",
         frozenset({"tab-size:4"}))]
    html = (_segments_html(first.segments)
            + _segments_html(second.segments))
    assert "var(" not in html and "url(" not in html
    assert "example.invalid" not in html
    assert "bogus" not in html
    assert "-moz" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.t4 { tab-size: 4; }"
            "</style></head><body>"
            '<p>Um <span class="t4">1</span> e '
            '<span class="t4">a<span '
            'style="tab-size: 8">b'
            "</span>c</span> e "
            '<span class="t4">d<span '
            'style="tab-size: normal">e'
            "</span>f</span> e "
            '<span class="t4"><span '
            'style="tab-size: inherit">g</span></span> fim'
            '<p>Sem fechar <span class="t4">2 aberta'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    four = frozenset({"tab-size:4"})
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", four),
        ("EpubEmphasis", "a", four),
        ("EpubEmphasis", "c", four),
        # ``normal`` states the initial ``8``, so
        # e resets unstated between d and f.
        ("EpubEmphasis", "d", four),
        ("EpubEmphasis", "f", four),
        ("EpubEmphasis", "g", four),
    ]
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "2 aberta", four)
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the size: a hand-built
    # run can only ever produce the canonical
    # declaration, several stated sizes get the
    # first usable one in sorted order, and a
    # multiple or hostile kind is never emitted,
    # while each bounded size is emitted as
    # stated however it was written; the initial
    # ``8`` needs no declaration.
    assert _emphasized_html(
        "x", frozenset(
            {"tab-size:4", "evil"})) == (
        '<span style="tab-size: 4">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"tab-size:+04.50"})) == (
        '<span style="tab-size: 4.5">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"tab-size:32PX"})) == (
        '<span style="tab-size: 32px">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"tab-size:4", "tab-size:2"})) == (
        '<span style="tab-size: 2">x</span>')
    assert _emphasized_html(
        "x", frozenset({"tab-size:4 4"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"tab-size:-1"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"tab-size:65"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"tab-size:4;}</style>"
             "<script>alert(1)</script>"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"tab-size:8"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"tab-size:normal"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"tab-size:initial"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"tab-size:inherit"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"tab-size:unset"})) == "x"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # The tab size and the ruby alignment compose:
    # each longhand shows as its own fixed
    # declaration.
    assert _emphasized_html(
        "x", frozenset({"ruby-align:center",
                        "tab-size:4"})) == (
        '<span style="tab-size: 4">'
        '<span style="ruby-align: center">'
        "x</span></span>")
