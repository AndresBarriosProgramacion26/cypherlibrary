"""EPUB CSS font-size-adjust: the
x-height ratio the book asks a fallback
font to be scaled to, so the text stays
legible when the first-choice font is
missing. The reader now reads
``font-size-adjust`` from inline styles
and the chapter's stylesheets under the
same cascade as the other stated
presentation, reduced to one canonical
``font-size-adjust:<value>`` entry — a
plain number from 0 to 2, or
``from-font`` — and shown as the one
fixed ``font-size-adjust`` declaration
that value names; ``none`` is the
initial value, so it rides unstated and
stating it — or ``initial`` — only
resets an inherited value, while
``inherit``/``unset`` state nothing and
keep the enclosing value, as the
property inherits, a multiple or hostile
value states nothing while the words
beside it still show, and no CSS text
reaches the page. The metric-named forms
(``ex-height`` and its kin before the
number or ``from-font``) are not read,
and neither is the ``font`` shorthand's
resetting of the value. The value only
scales a fallback font the browser
substitutes — no font is invented or
kept — so where the browser lacks
support for it (``from-font`` is the
newer value) or the stated ratio already
matches the font in use, it changes
nothing shown."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_inline_values():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Um <span style="font-size-adjust: '
        '0.5">dois</span> e '
        '<span style="font-size-adjust: '
        '+00.500">três</span> e '
        '<span style="font-size-adjust: '
        'FROM-FONT">quatro</span> e '
        '<span style="font-size-adjust: none">'
        "cinco</span> fim.</p>"
        '<table style="font-size-adjust: 0.5">'
        "<caption>Legenda um</caption>"
        "<tr><td>célula um</td></tr></table>",
    ))]))
    block, caption, row = book.chapters[0].blocks
    # The words themselves are never rewritten; only
    # the ratio is stated, canonicalised however
    # the book padded or cased it. A stated
    # ``none`` is the initial value and rides
    # unstated (cinco plain).
    assert str(block) == "Um dois e três e quatro e cinco fim."
    half = frozenset({"font-size-adjust:0.5"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "dois", half),
        ("EpubEmphasis", "três", half),
        ("EpubEmphasis", "quatro",
         frozenset({"font-size-adjust:from-font"})),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="font-size-adjust: 0.5">'
            "dois</span>") in html
    assert ('<span style="font-size-adjust: from-font">'
            "quatro</span>") in html
    # Stated on the table, the value is inherited
    # by the caption and the cell inside it.
    assert shapes(caption) == [
        ("EpubEmphasis", "Legenda um", half)]
    assert _segments_html(caption.segments) == (
        '<span style="font-size-adjust: 0.5">'
        "Legenda um</span>")
    first = row.cells[0]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula um", half)]


def test_stylesheet_container_links_cells_and_lists():
    book = linked(
        '<div class="fa"><p>Texto um.</p></div>'
        '<p>Texto <a class="fa" href="cap1.xhtml">'
        "nota um</a> fim.</p>"
        '<table class="fn"><caption class="fa">'
        "Legenda um</caption>"
        '<tr class="fa">'
        "<td>célula um</td>"
        '<td><span class="fn">célula um</span></td>'
        "</tr></table>"
        '<ul class="fa"><li>item um</li>'
        '<li class="fn">item dois</li></ul>',
        ".fa { font-size-adjust: 0.5; }"
        ".fn { font-size-adjust: none; }")
    block, linked_block, caption, row, item, reset = (
        book.chapters[0].blocks)
    # Stated on the container around the prose, the
    # value is inherited by the paragraph inside
    # it, and no further.
    half = frozenset({"font-size-adjust:0.5"})
    assert shapes(block) == [
        ("EpubEmphasis", "Texto um.", half)]
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um", half)]
    # A value stated on the caption itself
    # replaces the table's; a value stated on
    # the row is inherited by its cells, and a
    # nearer stated ``none`` in a cell resets
    # back to the initial value, riding
    # unstated.
    assert shapes(caption) == [
        ("EpubEmphasis", "Legenda um", half)]
    first, second = row.cells
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula um", half)]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in second.segments] == [
        ("str", "célula um", frozenset())]
    # Stated on the list, the value is inherited
    # by its items; an item stating ``none``
    # resets it for its own words.
    assert shapes(item) == [
        ("EpubEmphasis", "item um", half)]
    assert shapes(reset) == [
        ("str", "item dois", frozenset())]


def test_cascade_specificity_and_important():
    book = linked(
        '<p>a <span class="x" '
        'style="font-size-adjust: none">1</span> '
        'b <span class="y" '
        'style="font-size-adjust: none">2</span> '
        'c <span class="y" style="font-size-adjust: '
        'none !important">3</span> '
        'd <span>4</span> e <span class="c">5</span> '
        'f <span class="c" id="i">6</span> '
        'g <span style="font-size-adjust: 0.5; '
        'font-size-adjust: bogus; '
        'font-size-adjust: none">7</span> '
        'h <span style="font-size-adjust: 0.5; '
        "background: url(https://example.invalid/x)\">8"
        "</span> fim.</p>",
        ".x { font-size-adjust: 0.5; }"
        ".y { font-size-adjust: 0.5 !important; }"
        "span { font-size-adjust: 0.5; }"
        ".c { font-size-adjust: none; }"
        "#i { font-size-adjust: 0.6; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1, reset to
    # the initial ``none`` and so unstated);
    # sheet !important beats a normal inline (2);
    # inline !important beats everything (3).
    # Specificity: element (4), class over
    # element (5), id over class (6). The last
    # valid declaration wins (7); the valid
    # declaration beside a hostile one counts (8).
    half = frozenset({"font-size-adjust:0.5"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "2", half),
        ("EpubEmphasis", "4", half),
        ("EpubEmphasis", "6",
         frozenset({"font-size-adjust:0.6"})),
        ("EpubEmphasis", "8", half),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_inheritance_initial_reset_and_restore():
    book = linked(
        '<p>a <span class="fa">1<span class="fn">2'
        "</span>3</span> b "
        '<span class="fn">'
        '<span style="font-size-adjust: from-font">4</span>'
        "</span> c "
        '<span class="fa">'
        '<span style="font-size-adjust: initial">5</span>'
        '<span style="font-size-adjust: inherit">6</span>'
        '<span style="font-size-adjust: unset">7</span>'
        "</span> fim.</p>",
        ".fa { font-size-adjust: 0.5; }"
        ".fn { font-size-adjust: none; }")
    block = book.chapters[0].blocks[0]
    # A stated ``none`` (2) resets the inherited
    # ``0.5`` back to the initial value, riding
    # unstated, and the enclosing value resumes
    # after it (3), as the property inherits; a
    # stated ``from-font`` (4) replaces the
    # carried value rather than stacking with
    # it. ``initial`` (5) states that same
    # ``none`` and resets likewise, while
    # ``inherit``/``unset`` (6-7) state nothing,
    # so the enclosing value is kept through
    # them.
    half = frozenset({"font-size-adjust:0.5"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", half),
        ("EpubEmphasis", "3", half),
        ("EpubEmphasis", "4",
         frozenset({"font-size-adjust:from-font"})),
        ("EpubEmphasis", "67", half),
    ]


def test_allowlisted_values_only():
    book = linked(
        '<p>a <span style="font-size-adjust: '
        '0">1</span> '
        'b <span style="font-size-adjust: '
        '2">2</span> '
        'c <span style="font-size-adjust: '
        '.5">3</span> '
        'd <span style="font-size-adjust: '
        'from-font">4</span> '
        'e <span style="font-size-adjust: '
        'none">5</span> '
        'f <span style="font-size-adjust: '
        '2.0001">6</span> '
        'g <span style="font-size-adjust: '
        '-0.5">7</span> '
        'h <span style="font-size-adjust: '
        '50%">8</span> fim.</p>',
        "")
    block = book.chapters[0].blocks[0]
    # Only a plain number from 0 to 2 — the
    # bounds themselves included, a leading
    # fraction point canonicalised (3) — and
    # ``from-font`` are carried (5 the initial
    # ``none`` riding unstated); an over-bound
    # or negative number and a percentage
    # state nothing (6-8).
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1",
         frozenset({"font-size-adjust:0"})),
        ("EpubEmphasis", "2",
         frozenset({"font-size-adjust:2"})),
        ("EpubEmphasis", "3",
         frozenset({"font-size-adjust:0.5"})),
        ("EpubEmphasis", "4",
         frozenset({"font-size-adjust:from-font"})),
    ]


def test_unread_values_state_nothing():
    book = linked(
        '<p>a <span style="font-size-adjust: '
        '0.5 0.5">1</span> '
        'b <span style="font-size-adjust: '
        '0.5 none">2</span> '
        'c <span style="font-size-adjust: '
        'ex-height 0.5">3</span> '
        'd <span style="font-size-adjust: '
        'cap-height from-font">4</span> '
        'e <span style="font-size-adjust: '
        'inherit">5</span> '
        'f <span style="font-size-adjust: '
        'unset">6</span> '
        'g <span style="font-size-adjust: '
        'revert">7</span> '
        'h <span style="font-size-adjust: '
        'var(--evil)">8</span> '
        'i <span style="font-size-adjust: '
        'calc(0.5)">9</span> '
        'j <span style="font-size-adjust: '
        'url(https://example.invalid/x)">10</span> '
        "k <span style=\"font-size-adjust: "
        "'0.5'\">11</span> "
        'l <span style="-webkit-font-size-adjust: '
        '0.5">12</span> '
        'm <span style="font-size-adjust: '
        '0.5em">13</span> '
        'n <span style="font-size-adjust: '
        '5e-1">14</span> '
        'o <span style="font-size-adjust: '
        'bogus">15</span> fim.</p>'
        '<p class="fa">p <span style="font-size-adjust: '
        'bogus">16</span> '
        'q <span style="font-size-adjust: '
        'var(--evil)">17</span> fim.</p>',
        ".fa { font-size-adjust: 0.5; }")
    first, second = book.chapters[0].blocks
    # A value beside another, a value twice, a
    # metric-named form, inherit/unset/revert,
    # a quoted or functional value, a
    # vendor-prefixed spelling, a unit, an
    # exponent form, and an unknown value state
    # nothing (1-15 plain text).
    assert [shape for shape in shapes(first)
            if shape[0] == "EpubEmphasis"] == []
    # An unread value states nothing at all: the
    # inherited ``0.5`` stands through it
    # (16-17).
    assert shapes(second) == [
        ("EpubEmphasis",
         "p 16 q 17 fim.",
         frozenset({"font-size-adjust:0.5"}))]
    html = (_segments_html(first.segments)
            + _segments_html(second.segments))
    assert "var(" not in html and "url(" not in html
    assert "example.invalid" not in html
    assert "bogus" not in html
    assert "-webkit" not in html
    assert "ex-height" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.fa { font-size-adjust: 0.5; }"
            "</style></head><body>"
            '<p>Um <span class="fa">1</span> e '
            '<span class="fa">a<span '
            'style="font-size-adjust: none">b'
            "</span>c</span> e "
            '<span class="fa">d<span '
            'style="font-size-adjust: initial">e'
            "</span>f</span> e "
            '<span class="fa"><span '
            'style="font-size-adjust: inherit">g</span></span> fim'
            '<table><caption style="font-size-adjust: '
            '0.5">Legenda um</caption>'
            "<tr><td>célula um</td></tr></table>"
            '<p>Sem fechar <span class="fa">2 aberta'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    half = frozenset({"font-size-adjust:0.5"})
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", half),
        ("EpubEmphasis", "a", half),
        ("EpubEmphasis", "c", half),
        # ``initial`` states the initial
        # ``none``, so e resets unstated
        # between d and f.
        ("EpubEmphasis", "d", half),
        ("EpubEmphasis", "f", half),
        ("EpubEmphasis", "g", half),
    ]
    # A caption stated ``0.5`` in the HTML
    # fallback carries the value on its own
    # words.
    assert shapes(blocks[1]) == [
        ("EpubEmphasis", "Legenda um", half)]
    assert shapes(blocks[-2])[-1] == (
        "EpubEmphasis", "2 aberta", half)
    assert shapes(blocks[-1]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the value: a hand-built
    # run can only ever produce a canonical
    # bounded declaration, several stated values
    # get the first usable one in sorted order,
    # and a multiple, metric-named, over-bound,
    # or hostile kind is never emitted, while a
    # bounded number and ``from-font`` are
    # emitted as stated however they were cased
    # or padded; the initial ``none`` needs no
    # declaration.
    assert _emphasized_html(
        "x", frozenset(
            {"font-size-adjust:0.5", "evil"})) == (
        '<span style="font-size-adjust: 0.5">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"font-size-adjust:+00.500"})) == (
        '<span style="font-size-adjust: 0.5">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"font-size-adjust:FROM-FONT"})) == (
        '<span style="font-size-adjust: from-font">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"font-size-adjust:0.6",
             "font-size-adjust:0.5"})) == (
        '<span style="font-size-adjust: 0.5">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"font-size-adjust:0.5 0.5"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"font-size-adjust:ex-height 0.5"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"font-size-adjust:2.5"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"font-size-adjust:-0.5"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"font-size-adjust:0.5;}</style>"
             "<script>alert(1)</script>"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"font-size-adjust:none"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"font-size-adjust:initial"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"font-size-adjust:inherit"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"font-size-adjust:unset"})) == "x"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # The font-size-adjust value and the
    # text-overflow value compose: each
    # longhand shows as its own fixed
    # declaration.
    assert _emphasized_html(
        "x", frozenset({"text-overflow:ellipsis",
                        "font-size-adjust:0.5"})) == (
        '<span style="font-size-adjust: 0.5">'
        '<span style="text-overflow:ellipsis">'
        "x</span></span>")
