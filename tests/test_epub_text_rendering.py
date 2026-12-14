"""EPUB CSS text-rendering: how the book asks
the browser to trade speed against legibility
or geometric precision when it sets the words,
flattened to whatever the reader's browser
chooses. The reader now reads
``text-rendering`` from inline styles and the
chapter's stylesheets under the same cascade
as the other stated presentation, reduced to
one canonical ``text-rendering:<setting>``
entry (only ``auto``, ``optimizeSpeed``,
``optimizeLegibility``, or
``geometricPrecision``, in canonical camelCase
however the book cased it) and shown as the
one fixed ``text-rendering`` declaration it
names; ``auto`` is the explicit reset and
rides as stated, so a passage stated back to
``auto`` inside one stated
``optimizeLegibility`` keeps its own showing;
``inherit``/``initial``/``unset`` state
nothing and keep the enclosing setting, a
multiple or hostile value states nothing while
the words beside it still show, and no CSS
text reaches the page."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_inline_values():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Um <span style="text-rendering: '
        'optimizeSpeed">dois</span> e '
        '<span style="text-rendering: '
        'OPTIMIZELEGIBILITY">três</span> e '
        '<span style="text-rendering: '
        'GeometricPrecision">quatro</span> e '
        '<span style="text-rendering: auto">'
        "cinco</span> e "
        '<span style="text-rendering: AUTO">'
        "seis</span> fim.</p>",
    ))]))
    block = book.chapters[0].blocks[0]
    # The words themselves are never rewritten; only
    # the showing is stated, in canonical camelCase
    # however the book cased it. A stated ``auto``
    # rides as stated: it is the explicit reset.
    assert str(block) == (
        "Um dois e três e quatro e cinco e seis fim.")
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "dois",
         frozenset({"text-rendering:optimizeSpeed"})),
        ("EpubEmphasis", "três",
         frozenset(
             {"text-rendering:optimizeLegibility"})),
        ("EpubEmphasis", "quatro",
         frozenset(
             {"text-rendering:geometricPrecision"})),
        ("EpubEmphasis", "cinco",
         frozenset({"text-rendering:auto"})),
        ("EpubEmphasis", "seis",
         frozenset({"text-rendering:auto"})),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="text-rendering: '
            'optimizeLegibility">três</span>') in html
    assert ('<span style="text-rendering: '
            'auto">cinco</span>') in html


def test_stylesheet_container_links_cells_and_lists():
    book = linked(
        '<div class="leg"><p>Texto um.</p></div>'
        '<p>Texto <a class="leg" href="cap1.xhtml">'
        "nota um</a> fim.</p>"
        '<table class="aut"><tr class="leg">'
        "<td>célula um</td>"
        '<td><span class="aut">célula um</span></td>'
        "</tr></table>"
        '<ul><li><span class="leg">item um</span></li>'
        "</ul>",
        ".leg { text-rendering: optimizeLegibility; }"
        ".aut { text-rendering: auto; }")
    block, linked_block, row, item = book.chapters[0].blocks
    # Stated on the container around the prose, the
    # setting is carried into the paragraph inside.
    assert ("EpubEmphasis", "Texto um.",
            frozenset(
                {"text-rendering:optimizeLegibility"})
            ) in shapes(block)
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um",
         frozenset(
             {"text-rendering:optimizeLegibility"}))]
    # A setting stated on the row replaces the
    # table's for its cells; a nearer statement in a
    # cell wins.
    first, second = row.cells
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula um",
         frozenset(
             {"text-rendering:optimizeLegibility"}))]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in second.segments] == [
        ("EpubEmphasis", "célula um",
         frozenset({"text-rendering:auto"}))]
    assert ("EpubEmphasis", "item um",
            frozenset(
                {"text-rendering:optimizeLegibility"})
            ) in shapes(item)


def test_cascade_specificity_and_important():
    book = linked(
        '<p>a <span class="x" '
        'style="text-rendering: auto">1</span> '
        'b <span class="y" '
        'style="text-rendering: auto">2</span> '
        'c <span class="y" style="text-rendering: '
        'auto !important">3</span> '
        'd <span>4</span> e <span class="c">5</span> '
        'f <span class="c" id="i">6</span> '
        'g <span style="text-rendering: '
        'optimizeLegibility; '
        'text-rendering: bogus; '
        'text-rendering: auto">7</span> '
        'h <span style="text-rendering: '
        'optimizeLegibility; '
        "background: url(https://example.invalid/x)\">8"
        "</span> fim.</p>",
        ".x { text-rendering: optimizeLegibility; }"
        ".y { text-rendering: optimizeLegibility "
        "!important; }"
        "span { text-rendering: optimizeLegibility; }"
        ".c { text-rendering: auto; }"
        "#i { text-rendering: optimizeLegibility; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1); sheet
    # !important beats a normal inline (2); inline
    # !important beats everything (3).
    # Specificity: element (4), class over element
    # (5), id over class (6). The last valid
    # declaration wins (7); the valid declaration
    # beside a hostile one counts (8).
    leg = frozenset(
        {"text-rendering:optimizeLegibility"})
    auto = frozenset({"text-rendering:auto"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", auto),
        ("EpubEmphasis", "2", leg),
        ("EpubEmphasis", "3", auto),
        ("EpubEmphasis", "4", leg),
        ("EpubEmphasis", "5", auto),
        ("EpubEmphasis", "6", leg),
        ("EpubEmphasis", "7", auto),
        ("EpubEmphasis", "8", leg),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_auto_replaces_and_restores():
    book = linked(
        '<p>a <span class="leg">1<span class="aut">2'
        "</span>3</span> b "
        '<span class="aut">'
        '<span style="text-rendering: '
        'optimizeSpeed">4</span>'
        "</span> c "
        '<span class="leg">'
        '<span style="text-rendering: inherit">5</span>'
        '<span style="text-rendering: initial">6</span>'
        '<span style="text-rendering: unset">7</span>'
        "</span> fim.</p>",
        ".leg { text-rendering: optimizeLegibility; }"
        ".aut { text-rendering: auto; }")
    block = book.chapters[0].blocks[0]
    # A stated ``auto`` (2) is the explicit reset
    # inside the passage stated
    # ``optimizeLegibility``, and the enclosing
    # setting resumes after it (3); a stated
    # ``optimizeSpeed`` (4) replaces the inherited
    # setting rather than stacking with it.
    # ``inherit``/``initial``/``unset`` (5-7) state
    # nothing, so the enclosing setting is kept
    # through them.
    leg = frozenset(
        {"text-rendering:optimizeLegibility"})
    auto = frozenset({"text-rendering:auto"})
    speed = frozenset({"text-rendering:optimizeSpeed"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", leg),
        ("EpubEmphasis", "2", auto),
        ("EpubEmphasis", "3", leg),
        ("EpubEmphasis", "4", speed),
        ("EpubEmphasis", "567", leg),
    ]


def test_composes_with_other_stated_presentation():
    book = linked(
        '<p>a <span style="font-variant-emoji: text; '
        'text-rendering: geometricPrecision">1</span> '
        'b <span style="text-rendering: '
        'geometricPrecision; '
        'font-variant-emoji: text">2</span>'
        " fim.</p>",
        "")
    block = book.chapters[0].blocks[0]
    # The rendering hint and the emoji presentation
    # compose either way round: each longhand shows
    # as its own fixed declaration.
    stated = frozenset(
        {"font-variant-emoji:text",
         "text-rendering:geometricPrecision"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", stated),
        ("EpubEmphasis", "2", stated),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="text-rendering: '
            'geometricPrecision">'
            '<span style="font-variant-emoji: text">'
            "1</span></span>") in html


def test_unread_values_state_nothing():
    book = linked(
        '<p>a <span style="text-rendering: '
        'optimizeSpeed optimizeLegibility">1</span> '
        'b <span style="text-rendering: '
        'optimizeSpeed optimizeSpeed">2</span> '
        'c <span style="text-rendering: '
        'auto optimizeSpeed">3</span> '
        'd <span style="text-rendering: '
        'inherit">4</span> '
        'e <span style="text-rendering: '
        'initial">5</span> '
        'f <span style="text-rendering: '
        'unset">6</span> '
        'g <span style="text-rendering: '
        'revert">7</span> '
        'h <span style="text-rendering: '
        'var(--evil)">8</span> '
        'i <span style="text-rendering: '
        'calc(1)">9</span> '
        'j <span style="text-rendering: '
        'url(https://example.invalid/x)">10</span> '
        "k <span style=\"text-rendering: "
        "'optimizeSpeed'\">11</span> "
        'l <span style="-webkit-text-rendering: '
        'optimizeSpeed">12</span> '
        'm <span style="text-rendering: '
        'bogus">13</span> fim.</p>'
        '<p class="leg">n <span style="text-rendering: '
        'optimizeSpeed optimizeLegibility">14</span> '
        'o <span style="text-rendering: '
        'initial">15</span> '
        'p <span style="text-rendering: '
        'var(--evil)">16</span> fim.</p>',
        ".leg { text-rendering: optimizeLegibility; }")
    first, second = book.chapters[0].blocks
    # Two conflicting settings, a keyword twice,
    # ``auto`` beside another keyword,
    # inherit/initial/unset/revert, a quoted or
    # functional value, a vendor-prefixed spelling,
    # and an unknown value state nothing (1-13
    # plain text).
    assert [shape for shape in shapes(first)
            if shape[0] == "EpubEmphasis"] == []
    # An unread value states nothing at all: the
    # enclosing ``optimizeLegibility`` setting
    # stands through it (14-16), as it does through
    # the ``initial`` that keeps it.
    assert shapes(second) == [
        ("EpubEmphasis",
         "n 14 o 15 p 16 fim.",
         frozenset(
             {"text-rendering:optimizeLegibility"}))]
    html = (_segments_html(first.segments)
            + _segments_html(second.segments))
    assert "var(" not in html and "url(" not in html
    assert "example.invalid" not in html
    assert "bogus" not in html
    assert "-webkit" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.leg { text-rendering: "
            "optimizeLegibility; }"
            "</style></head><body>"
            '<p>Um <span class="leg">1</span> e '
            '<span class="leg">a<span '
            'style="text-rendering: auto">b'
            "</span>c</span> e "
            '<span class="leg">d<span '
            'style="text-rendering: initial">e'
            "</span>f</span> e "
            '<span class="leg"><span '
            'style="text-rendering: inherit">g</span></span> fim'
            '<p>Sem fechar <span class="leg">2 aberta'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    leg = frozenset(
        {"text-rendering:optimizeLegibility"})
    auto = frozenset({"text-rendering:auto"})
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", leg),
        ("EpubEmphasis", "a", leg),
        ("EpubEmphasis", "b", auto),
        ("EpubEmphasis", "c", leg),
        # ``initial`` states nothing, so the
        # enclosing setting stands through it and
        # the runs merge.
        ("EpubEmphasis", "def", leg),
        ("EpubEmphasis", "g", leg),
    ]
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "2 aberta", leg)
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the setting: a hand-built
    # run can only ever produce the canonical
    # declaration, several stated settings get the
    # first usable one in sorted order, and a
    # multiple or hostile kind is never emitted,
    # while each setting is emitted as stated in
    # canonical camelCase however it was cased.
    assert _emphasized_html(
        "x", frozenset(
            {"text-rendering:optimizeLegibility",
             "evil"})) == (
        '<span style="text-rendering: '
        'optimizeLegibility">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"text-rendering:OPTIMIZESPEED"})) == (
        '<span style="text-rendering: '
        'optimizeSpeed">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"text-rendering:optimizeSpeed",
             "text-rendering:geometricPrecision"})) == (
        '<span style="text-rendering: '
        'geometricPrecision">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"text-rendering:optimizeSpeed "
             "optimizeLegibility"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"text-rendering:optimizeSpeed "
             "optimizeSpeed"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"text-rendering:optimizeSpeed;}</style>"
             "<script>alert(1)</script>"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"text-rendering:auto"})) == (
        '<span style="text-rendering: auto">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"text-rendering:initial"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"text-rendering:inherit"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"text-rendering:unset"})) == "x"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # The rendering hint, the emoji presentation,
    # the optical sizing, the wrapping, the
    # faked-face permission, the breaking, the
    # kerning, the figures, and the small caps
    # compose: each longhand shows as its own
    # fixed declaration.
    assert _emphasized_html(
        "x", frozenset({"small-caps",
                        "numeric:tabular-nums",
                        "kerning:none",
                        "line-break:strict",
                        "font-synthesis:none",
                        "text-wrap:balance",
                        "font-optical-sizing:none",
                        "font-variant-emoji:text",
                        "text-rendering:"
                        "optimizeLegibility"})) == (
        '<span style="text-rendering: '
        'optimizeLegibility">'
        '<span style="font-variant-emoji: text">'
        '<span style="font-optical-sizing: none">'
        '<span style="text-wrap: balance">'
        '<span style="font-synthesis: none">'
        '<span style="line-break: strict">'
        '<span style="font-kerning: none">'
        '<span style="font-variant-numeric: '
        'tabular-nums">'
        '<span style="font-variant-caps: small-caps">'
        "x</span></span></span></span></span>"
        "</span></span></span></span>")
