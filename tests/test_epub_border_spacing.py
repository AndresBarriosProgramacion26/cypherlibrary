"""EPUB CSS border-spacing: how far apart
adjoining table cell borders sit when they
are kept separate. The reader now reads
``border-spacing`` from inline styles and
the chapter's stylesheets under the same
cascade as the other stated presentation,
reduced to one ``border-spacing:<value>``
entry carrying one canonical bounded
length, or a horizontal and a vertical
one (px up to 512, em/rem up to 32, ch up
to 64, or a unitless ``0``; the stated
arity kept even when both lengths are
equal) and shown as the one fixed
``border-spacing`` declaration it names;
``0`` is the initial value, so it rides
unstated and stating it — or ``initial``
— only resets an inherited value, while
``inherit``/``unset`` state nothing and
keep the enclosing value, a negative,
over-bound, unitless-nonzero, percentage,
multiple, or hostile value states nothing
while the words beside it still show, and
no CSS text reaches the page.
``border-spacing`` inherits, so a value
stated on a container or table is carried
to the words inside it until a nearer
element states its own. This reader
rebuilds tables with
``border-collapse: collapse`` by default,
where spacing has no effect, and the
carried value rides on the run's span, so
it does not space the rebuilt table's
cells in the current layout; no spacing
is invented."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_inline_values():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Um <span style="border-spacing: '
        '8px">dois</span> e '
        '<span style="border-spacing: '
        '+08.50PX 4.0px">três</span> e '
        '<span style="border-spacing: 5px 5px">'
        "quatro</span> e "
        '<span style="border-spacing: 0">'
        "cinco</span> fim.</p>"
        '<table style="border-spacing: 8px 4px">'
        "<caption>Legenda um</caption>"
        "<tr><td>célula um</td></tr></table>",
    ))]))
    block, caption, row = book.chapters[0].blocks
    # The words themselves are never rewritten; only
    # the spacing is stated, canonicalised however
    # the book cased or padded it, the stated arity
    # kept even when both lengths are equal
    # (quatro). A stated ``0`` is the initial value
    # and rides unstated (cinco plain).
    assert str(block) == "Um dois e três e quatro e cinco fim."
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "dois",
         frozenset({"border-spacing:8px"})),
        ("EpubEmphasis", "três",
         frozenset({"border-spacing:8.5px 4px"})),
        ("EpubEmphasis", "quatro",
         frozenset({"border-spacing:5px 5px"})),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="border-spacing: '
            '8px 4px">') not in html
    assert ('<span style="border-spacing: '
            '8.5px 4px">três</span>') in html
    # Stated on the table, the value is inherited
    # by the caption and the cell inside it.
    pair = frozenset({"border-spacing:8px 4px"})
    assert shapes(caption) == [
        ("EpubEmphasis", "Legenda um", pair)]
    assert _segments_html(caption.segments) == (
        '<span style="border-spacing: 8px 4px">'
        "Legenda um</span>")
    first = row.cells[0]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula um", pair)]


def test_stylesheet_container_links_cells_and_lists():
    book = linked(
        '<div class="bs"><p>Texto um.</p></div>'
        '<p>Texto <a class="bs" href="cap1.xhtml">'
        "nota um</a> fim.</p>"
        '<table class="bs"><caption class="bn">'
        "Legenda um</caption>"
        '<tr class="bs">'
        "<td>célula um</td>"
        '<td><span class="bz">célula um</span></td>'
        "</tr></table>"
        '<ul><li><span class="bs">item um</span></li>'
        "</ul>",
        ".bs { border-spacing: 8px 4px; }"
        ".bn { border-spacing: 2px; }"
        ".bz { border-spacing: 0; }")
    block, linked_block, caption, row, item = (
        book.chapters[0].blocks)
    # Stated on the container around the prose, the
    # value is inherited by the paragraph inside
    # it, and no further.
    pair = frozenset({"border-spacing:8px 4px"})
    assert shapes(block) == [
        ("EpubEmphasis", "Texto um.", pair)]
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um", pair)]
    # A value stated on the caption itself
    # replaces the table's inherited one; a value
    # stated on the row holds for its cells, and a
    # nearer stated ``0`` in a cell resets back to
    # the initial value, riding unstated.
    assert shapes(caption) == [
        ("EpubEmphasis", "Legenda um",
         frozenset({"border-spacing:2px"}))]
    first, second = row.cells
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula um", pair)]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in second.segments] == [
        ("str", "célula um", frozenset())]
    assert ("EpubEmphasis", "item um",
            pair) in shapes(item)


def test_cascade_specificity_and_important():
    book = linked(
        '<p>a <span class="x" '
        'style="border-spacing: 0">1</span> '
        'b <span class="y" '
        'style="border-spacing: 0">2</span> '
        'c <span class="y" style="border-spacing: '
        '0 !important">3</span> '
        'd <span>4</span> e <span class="c">5</span> '
        'f <span class="c" id="i">6</span> '
        'g <span style="border-spacing: 8px; '
        'border-spacing: bogus; '
        'border-spacing: 2px">7</span> '
        'h <span style="border-spacing: 8px; '
        "background: url(https://example.invalid/x)\">8"
        "</span> fim.</p>",
        ".x { border-spacing: 8px; }"
        ".y { border-spacing: 8px !important; }"
        "span { border-spacing: 8px; }"
        ".c { border-spacing: 0; }"
        "#i { border-spacing: 8px; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1, reset to
    # the initial ``0`` and so unstated); sheet
    # !important beats a normal inline (2);
    # inline !important beats everything (3).
    # Specificity: element (4), class over
    # element (5), id over class (6). The last
    # valid declaration wins (7); the valid
    # declaration beside a hostile one counts (8).
    spaced = frozenset({"border-spacing:8px"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "2", spaced),
        ("EpubEmphasis", "4", spaced),
        ("EpubEmphasis", "6", spaced),
        ("EpubEmphasis", "7",
         frozenset({"border-spacing:2px"})),
        ("EpubEmphasis", "8", spaced),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_initial_reset_and_restore():
    book = linked(
        '<p>a <span class="bs">1<span class="bz">2'
        "</span>3</span> b "
        '<span class="bz">'
        '<span style="border-spacing: 8px">4</span>'
        "</span> c "
        '<span class="bs">'
        '<span style="border-spacing: initial">5</span>'
        '<span style="border-spacing: 0px 0em">6</span>'
        '<span style="border-spacing: inherit">7</span>'
        '<span style="border-spacing: unset">8</span>'
        "</span> fim.</p>",
        ".bs { border-spacing: 8px 4px; }"
        ".bz { border-spacing: 0; }")
    block = book.chapters[0].blocks[0]
    # A stated ``0`` (2) resets the inherited
    # spacing back to the initial value, riding
    # unstated, and the enclosing value resumes
    # after it (3), as the property inherits; a
    # stated spacing (4) replaces the enclosing
    # value rather than stacking with it.
    # ``initial`` (5) and an all-zero pair (6)
    # state that same ``0`` and reset likewise,
    # while ``inherit``/``unset`` (7-8) state
    # nothing, so the enclosing value is kept
    # through them.
    pair = frozenset({"border-spacing:8px 4px"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", pair),
        ("EpubEmphasis", "3", pair),
        ("EpubEmphasis", "4",
         frozenset({"border-spacing:8px"})),
        ("EpubEmphasis", "78", pair),
    ]


def test_allowlisted_lengths_only():
    book = linked(
        '<p>a <span style="border-spacing: '
        '512px">1</span> '
        'b <span style="border-spacing: '
        '32em 32rem">2</span> '
        'c <span style="border-spacing: '
        '64ch">3</span> '
        'd <span style="border-spacing: '
        '513px">4</span> '
        'e <span style="border-spacing: '
        '33em">5</span> '
        'f <span style="border-spacing: '
        '65ch">6</span> '
        'g <span style="border-spacing: '
        '8">7</span> '
        'h <span style="border-spacing: '
        '10%">8</span> '
        'i <span style="border-spacing: '
        '-8px">9</span> '
        'j <span style="border-spacing: '
        '8pt">10</span> '
        'k <span style="border-spacing: '
        '8vw">11</span> fim.</p>',
        "")
    block = book.chapters[0].blocks[0]
    # Only the bounded lengths are read, at
    # their bounds (1-3); an over-bound length
    # (4-6), a unitless nonzero length (7), a
    # percentage (8), a negative length (9),
    # and another unit (10-11) state nothing,
    # and no spacing is invented for them.
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1",
         frozenset({"border-spacing:512px"})),
        ("EpubEmphasis", "2",
         frozenset({"border-spacing:32em 32rem"})),
        ("EpubEmphasis", "3",
         frozenset({"border-spacing:64ch"})),
    ]


def test_unread_values_state_nothing():
    book = linked(
        '<p>a <span style="border-spacing: '
        '8px 4px 2px">1</span> '
        'b <span style="border-spacing: '
        'inherit">2</span> '
        'c <span style="border-spacing: '
        'unset">3</span> '
        'd <span style="border-spacing: '
        'revert">4</span> '
        'e <span style="border-spacing: '
        'normal">5</span> '
        'f <span style="border-spacing: '
        'var(--evil)">6</span> '
        'g <span style="border-spacing: '
        'calc(8px)">7</span> '
        'h <span style="border-spacing: '
        'url(https://example.invalid/x)">8</span> '
        "i <span style=\"border-spacing: "
        "'8px'\">9</span> "
        'j <span style="-moz-border-spacing: '
        '8px">10</span> '
        'k <span style="border-spacing: '
        'bogus">11</span> fim.</p>'
        '<p class="bs">l <span style="border-spacing: '
        'bogus">12</span> '
        'm <span style="border-spacing: '
        'var(--evil)">13</span> fim.</p>',
        ".bs { border-spacing: 8px 4px; }")
    first, second = book.chapters[0].blocks
    # More than two lengths, inherit/unset/
    # revert/normal, a quoted or functional
    # value, a vendor-prefixed spelling, and an
    # unknown value state nothing (1-11 plain
    # text).
    assert [shape for shape in shapes(first)
            if shape[0] == "EpubEmphasis"] == []
    # An unread value states nothing at all: the
    # inherited spacing stands through it
    # (12-13).
    assert shapes(second) == [
        ("EpubEmphasis",
         "l 12 m 13 fim.",
         frozenset({"border-spacing:8px 4px"}))]
    html = (_segments_html(first.segments)
            + _segments_html(second.segments))
    assert "var(" not in html and "url(" not in html
    assert "example.invalid" not in html
    assert "bogus" not in html
    assert "-moz" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.bs { border-spacing: 8px 4px; }"
            "</style></head><body>"
            '<p>Um <span class="bs">1</span> e '
            '<span class="bs">a<span '
            'style="border-spacing: 0">b'
            "</span>c</span> e "
            '<span class="bs">d<span '
            'style="border-spacing: initial">e'
            "</span>f</span> e "
            '<span class="bs"><span '
            'style="border-spacing: inherit">g</span></span> fim'
            '<table><caption style="border-spacing: '
            '8px">Legenda um</caption>'
            "<tr><td>célula um</td></tr></table>"
            '<p>Sem fechar <span class="bs">2 aberta'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    pair = frozenset({"border-spacing:8px 4px"})
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", pair),
        ("EpubEmphasis", "a", pair),
        ("EpubEmphasis", "c", pair),
        # ``initial`` states the initial
        # ``0``, so e resets unstated
        # between d and f.
        ("EpubEmphasis", "d", pair),
        ("EpubEmphasis", "f", pair),
        ("EpubEmphasis", "g", pair),
    ]
    # A caption stated with spacing in the HTML
    # fallback carries the value on its own
    # words.
    assert shapes(blocks[1]) == [
        ("EpubEmphasis", "Legenda um",
         frozenset({"border-spacing:8px"}))]
    assert shapes(blocks[-2])[-1] == (
        "EpubEmphasis", "2 aberta", pair)
    assert shapes(blocks[-1]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the value: a hand-built
    # run can only ever produce the canonical
    # bounded declaration, several stated values
    # get the first usable one in sorted order,
    # and a multiple or hostile kind is never
    # emitted, while a stated spacing is emitted
    # canonicalised however it was cased or
    # padded; the initial ``0`` needs no
    # declaration.
    assert _emphasized_html(
        "x", frozenset(
            {"border-spacing:8px 4px", "evil"})) == (
        '<span style="border-spacing: 8px 4px">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"border-spacing:+08.50PX"})) == (
        '<span style="border-spacing: 8.5px">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"border-spacing:8px",
             "border-spacing:2px"})) == (
        '<span style="border-spacing: 2px">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"border-spacing:8px 4px 2px"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"border-spacing:513px"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"border-spacing:-8px"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"border-spacing:10%"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"border-spacing:8px;}</style>"
             "<script>alert(1)</script>"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"border-spacing:0"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"border-spacing:0px 0em"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"border-spacing:initial"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"border-spacing:inherit"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"border-spacing:unset"})) == "x"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # The border-spacing value, the table-layout
    # value, and the border-collapse value
    # compose: each longhand shows as its own
    # fixed declaration.
    assert _emphasized_html(
        "x", frozenset({"border-collapse:collapse",
                        "table-layout:fixed",
                        "border-spacing:8px"})) == (
        '<span style="border-spacing: 8px">'
        '<span style="table-layout: fixed">'
        '<span style="border-collapse: collapse">'
        "x</span></span></span>")
