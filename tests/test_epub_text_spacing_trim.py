"""EPUB CSS text-spacing-trim: how much of
the built-in spacing around CJK fullwidth
punctuation the book asks the browser to
trim, flattened to whatever the reader's
browser chooses. The reader now reads
``text-spacing-trim`` from inline styles
and the chapter's stylesheets under the
same cascade as the other stated
presentation, reduced to one canonical
``text-spacing-trim:<value>`` entry (only
``normal``, ``space-all``, ``space-first``,
``trim-start``, ``trim-both``, or
``trim-all``, lowercase however the book
cased it) and shown as the one fixed
``text-spacing-trim`` declaration it
names; ``normal`` is the initial value and
rides as stated — a stated ``initial``
stating that same ``normal`` again — so a
passage stated back to ``normal`` inside
one stated ``trim-all`` keeps its own
showing; ``inherit``/``unset`` state
nothing and keep the enclosing value, a
multiple or hostile value states nothing
while the words beside it still show, and
no CSS text reaches the page. The value
only governs CJK fullwidth punctuation,
so elsewhere — and in a browser without
support for the property — it changes
nothing shown, and no shorthand is read
as resetting it."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_inline_values():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Um <span style="text-spacing-trim: '
        'space-all">dois</span> e '
        '<span style="text-spacing-trim: '
        'SPACE-FIRST">três</span> e '
        '<span style="text-spacing-trim: '
        'Trim-Start">quatro</span> e '
        '<span style="text-spacing-trim: '
        'trim-both">cinco</span> e '
        '<span style="text-spacing-trim: '
        'trim-all">seis</span> e '
        '<span style="text-spacing-trim: normal">'
        "sete</span> e "
        '<span style="text-spacing-trim: INITIAL">'
        "oito</span> fim.</p>",
    ))]))
    block = book.chapters[0].blocks[0]
    # The words themselves are never rewritten; only
    # the showing is stated, lowercase however the
    # book cased it. A stated ``normal`` rides as
    # stated: it is the explicit reset, and a
    # stated ``initial`` states that same
    # ``normal`` again.
    assert str(block) == (
        "Um dois e três e quatro e cinco e seis e "
        "sete e oito fim.")
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "dois",
         frozenset({"text-spacing-trim:space-all"})),
        ("EpubEmphasis", "três",
         frozenset({"text-spacing-trim:space-first"})),
        ("EpubEmphasis", "quatro",
         frozenset({"text-spacing-trim:trim-start"})),
        ("EpubEmphasis", "cinco",
         frozenset({"text-spacing-trim:trim-both"})),
        ("EpubEmphasis", "seis",
         frozenset({"text-spacing-trim:trim-all"})),
        ("EpubEmphasis", "sete",
         frozenset({"text-spacing-trim:normal"})),
        ("EpubEmphasis", "oito",
         frozenset({"text-spacing-trim:normal"})),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="text-spacing-trim: '
            'trim-all">seis</span>') in html
    assert ('<span style="text-spacing-trim: '
            'normal">sete</span>') in html


def test_stylesheet_container_links_cells_and_lists():
    book = linked(
        '<div class="all"><p>Texto um.</p></div>'
        '<p>Texto <a class="all" href="cap1.xhtml">'
        "nota um</a> fim.</p>"
        '<table class="nor"><tr class="all">'
        "<td>célula um</td>"
        '<td><span class="nor">célula um</span></td>'
        "</tr></table>"
        '<ul><li><span class="all">item um</span></li>'
        "</ul>",
        ".all { text-spacing-trim: trim-all; }"
        ".nor { text-spacing-trim: normal; }")
    block, linked_block, row, item = book.chapters[0].blocks
    # Stated on the container around the prose, the
    # value is carried into the paragraph inside.
    assert ("EpubEmphasis", "Texto um.",
            frozenset({"text-spacing-trim:trim-all"})
            ) in shapes(block)
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um",
         frozenset({"text-spacing-trim:trim-all"}))]
    # A value stated on the row replaces the
    # table's for its cells; a nearer statement in a
    # cell wins.
    first, second = row.cells
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula um",
         frozenset({"text-spacing-trim:trim-all"}))]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in second.segments] == [
        ("EpubEmphasis", "célula um",
         frozenset({"text-spacing-trim:normal"}))]
    assert ("EpubEmphasis", "item um",
            frozenset({"text-spacing-trim:trim-all"})
            ) in shapes(item)


def test_cascade_specificity_and_important():
    book = linked(
        '<p>a <span class="x" '
        'style="text-spacing-trim: normal">1</span> '
        'b <span class="y" '
        'style="text-spacing-trim: normal">2</span> '
        'c <span class="y" style="text-spacing-trim: '
        'normal !important">3</span> '
        'd <span>4</span> e <span class="c">5</span> '
        'f <span class="c" id="i">6</span> '
        'g <span style="text-spacing-trim: trim-all; '
        'text-spacing-trim: bogus; '
        'text-spacing-trim: normal">7</span> '
        'h <span style="text-spacing-trim: trim-all; '
        "background: url(https://example.invalid/x)\">8"
        "</span> fim.</p>",
        ".x { text-spacing-trim: trim-all; }"
        ".y { text-spacing-trim: trim-all "
        "!important; }"
        "span { text-spacing-trim: trim-all; }"
        ".c { text-spacing-trim: normal; }"
        "#i { text-spacing-trim: trim-all; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1); sheet
    # !important beats a normal inline (2); inline
    # !important beats everything (3).
    # Specificity: element (4), class over element
    # (5), id over class (6). The last valid
    # declaration wins (7); the valid declaration
    # beside a hostile one counts (8).
    trim = frozenset({"text-spacing-trim:trim-all"})
    normal = frozenset({"text-spacing-trim:normal"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", normal),
        ("EpubEmphasis", "2", trim),
        ("EpubEmphasis", "3", normal),
        ("EpubEmphasis", "4", trim),
        ("EpubEmphasis", "5", normal),
        ("EpubEmphasis", "6", trim),
        ("EpubEmphasis", "7", normal),
        ("EpubEmphasis", "8", trim),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_normal_replaces_and_restores():
    book = linked(
        '<p>a <span class="all">1<span class="nor">2'
        "</span>3</span> b "
        '<span class="nor">'
        '<span style="text-spacing-trim: '
        'space-all">4</span>'
        "</span> c "
        '<span class="all">'
        '<span style="text-spacing-trim: inherit">5</span>'
        '<span style="text-spacing-trim: initial">6</span>'
        '<span style="text-spacing-trim: unset">7</span>'
        "</span> fim.</p>",
        ".all { text-spacing-trim: trim-all; }"
        ".nor { text-spacing-trim: normal; }")
    block = book.chapters[0].blocks[0]
    # A stated ``normal`` (2) is the explicit reset
    # inside the passage stated ``trim-all``, and
    # the enclosing value resumes after it (3); a
    # stated ``space-all`` (4) replaces the
    # inherited value rather than stacking with
    # it. ``inherit``/``unset`` (5, 7) state
    # nothing, so the enclosing value is kept
    # through them, while ``initial`` (6) states
    # the initial ``normal`` again.
    trim = frozenset({"text-spacing-trim:trim-all"})
    normal = frozenset({"text-spacing-trim:normal"})
    space = frozenset({"text-spacing-trim:space-all"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", trim),
        ("EpubEmphasis", "2", normal),
        ("EpubEmphasis", "3", trim),
        ("EpubEmphasis", "4", space),
        ("EpubEmphasis", "5", trim),
        ("EpubEmphasis", "6", normal),
        ("EpubEmphasis", "7", trim),
    ]


def test_composes_with_other_stated_presentation():
    book = linked(
        '<p>a <span style="font-size-adjust: 0.5; '
        'text-spacing-trim: trim-all">1</span> '
        'b <span style="text-spacing-trim: trim-all; '
        'font-size-adjust: 0.5">2</span>'
        " fim.</p>",
        "")
    block = book.chapters[0].blocks[0]
    # The punctuation trimming and the fallback
    # ratio compose either way round: each
    # longhand shows as its own fixed declaration.
    stated = frozenset(
        {"font-size-adjust:0.5",
         "text-spacing-trim:trim-all"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", stated),
        ("EpubEmphasis", "2", stated),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="text-spacing-trim: '
            'trim-all">'
            '<span style="font-size-adjust: 0.5">'
            "1</span></span>") in html


def test_unread_values_state_nothing():
    book = linked(
        '<p>a <span style="text-spacing-trim: '
        'trim-all space-all">1</span> '
        'b <span style="text-spacing-trim: '
        'trim-all trim-all">2</span> '
        'c <span style="text-spacing-trim: '
        'normal trim-all">3</span> '
        'd <span style="text-spacing-trim: '
        'inherit">4</span> '
        'e <span style="text-spacing-trim: '
        'unset">5</span> '
        'f <span style="text-spacing-trim: '
        'revert">6</span> '
        'g <span style="text-spacing-trim: '
        'var(--evil)">7</span> '
        'h <span style="text-spacing-trim: '
        'calc(1)">8</span> '
        'i <span style="text-spacing-trim: '
        'url(https://example.invalid/x)">9</span> '
        "j <span style=\"text-spacing-trim: "
        "'trim-all'\">10</span> "
        'k <span style="-webkit-text-spacing-trim: '
        'trim-all">11</span> '
        'l <span style="text-spacing-trim: '
        'bogus">12</span> fim.</p>'
        '<p class="all">m <span style="text-spacing-trim: '
        'trim-both space-all">13</span> '
        'n <span style="text-spacing-trim: '
        'initial">14</span> '
        'o <span style="text-spacing-trim: '
        'var(--evil)">15</span> fim.</p>',
        ".all { text-spacing-trim: trim-all; }")
    first, second = book.chapters[0].blocks
    # Two conflicting values, a keyword twice,
    # ``normal`` beside another keyword,
    # inherit/unset/revert, a quoted or
    # functional value, a vendor-prefixed spelling,
    # and an unknown value state nothing (1-12
    # plain text).
    assert [shape for shape in shapes(first)
            if shape[0] == "EpubEmphasis"] == []
    # An unread value states nothing at all: the
    # enclosing ``trim-all`` value stands through
    # it (13, 15), while the ``initial`` between
    # them (14) states the initial ``normal``.
    assert shapes(second) == [
        ("EpubEmphasis", "m 13 n",
         frozenset({"text-spacing-trim:trim-all"})),
        ("str", " ", frozenset()),
        ("EpubEmphasis", "14",
         frozenset({"text-spacing-trim:normal"})),
        ("str", " ", frozenset()),
        ("EpubEmphasis", "o 15 fim.",
         frozenset({"text-spacing-trim:trim-all"}))]
    html = (_segments_html(first.segments)
            + _segments_html(second.segments))
    assert "var(" not in html and "url(" not in html
    assert "example.invalid" not in html
    assert "bogus" not in html
    assert "-webkit" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.all { text-spacing-trim: "
            "trim-all; }"
            "</style></head><body>"
            '<p>Um <span class="all">1</span> e '
            '<span class="all">a<span '
            'style="text-spacing-trim: normal">b'
            "</span>c</span> e "
            '<span class="all">d<span '
            'style="text-spacing-trim: initial">e'
            "</span>f</span> e "
            '<span class="all"><span '
            'style="text-spacing-trim: inherit">g</span></span> fim'
            '<p>Sem fechar <span class="all">2 aberta'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    trim = frozenset({"text-spacing-trim:trim-all"})
    normal = frozenset({"text-spacing-trim:normal"})
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", trim),
        ("EpubEmphasis", "a", trim),
        ("EpubEmphasis", "b", normal),
        ("EpubEmphasis", "c", trim),
        # ``initial`` states the initial
        # ``normal`` again, so the enclosing
        # ``trim-all`` is reset through it and
        # resumes after it.
        ("EpubEmphasis", "d", trim),
        ("EpubEmphasis", "e", normal),
        ("EpubEmphasis", "f", trim),
        ("EpubEmphasis", "g", trim),
    ]
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "2 aberta", trim)
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the value: a hand-built
    # run can only ever produce the canonical
    # declaration, several stated values get the
    # first usable one in sorted order, and a
    # multiple or hostile kind is never emitted,
    # while each value is emitted as stated,
    # lowercase however it was cased.
    assert _emphasized_html(
        "x", frozenset(
            {"text-spacing-trim:trim-all",
             "evil"})) == (
        '<span style="text-spacing-trim: '
        'trim-all">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"text-spacing-trim:TRIM-ALL"})) == (
        '<span style="text-spacing-trim: '
        'trim-all">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"text-spacing-trim:trim-both",
             "text-spacing-trim:space-all"})) == (
        '<span style="text-spacing-trim: '
        'space-all">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"text-spacing-trim:trim-all "
             "space-all"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"text-spacing-trim:trim-all "
             "trim-all"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"text-spacing-trim:trim-all;}</style>"
             "<script>alert(1)</script>"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"text-spacing-trim:normal"})) == (
        '<span style="text-spacing-trim: '
        'normal">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"text-spacing-trim:initial"})) == (
        '<span style="text-spacing-trim: '
        'normal">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"text-spacing-trim:inherit"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"text-spacing-trim:unset"})) == "x"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # The punctuation trimming, the fallback
    # ratio, the rendering hint, and the emoji
    # presentation compose: each longhand shows
    # as its own fixed declaration.
    assert _emphasized_html(
        "x", frozenset({"font-variant-emoji:text",
                        "text-rendering:"
                        "optimizeLegibility",
                        "font-size-adjust:0.5",
                        "text-spacing-trim:trim-all"})) == (
        '<span style="text-spacing-trim: trim-all">'
        '<span style="font-size-adjust: 0.5">'
        '<span style="text-rendering: '
        'optimizeLegibility">'
        '<span style="font-variant-emoji: text">'
        "x</span></span></span></span>")
