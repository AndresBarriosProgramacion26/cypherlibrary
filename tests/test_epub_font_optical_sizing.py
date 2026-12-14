"""EPUB CSS font-optical-sizing: whether the
browser may adjust the glyph shapes for the size
they are set at, flattened to the usual adjusted
shapes. The reader now reads
``font-optical-sizing`` from inline styles and
the chapter's stylesheets under the same cascade
as the other stated presentation, reduced to one
canonical ``font-optical-sizing:<setting>``
entry (only ``auto`` or ``none``) and shown as
the one fixed ``font-optical-sizing``
declaration it names; ``auto`` is the initial
setting, which a stated ``initial`` also states,
and each of ``auto``/``none`` rides as stated,
so a passage stated back to ``auto`` inside one
stated ``none`` keeps its own showing;
``inherit``/``unset`` state nothing and keep the
enclosing setting, a multiple or hostile value
states nothing while the words beside it still
show, and no CSS text reaches the page."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_inline_values():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Um <span style="font-optical-sizing: none">'
        "dois</span> e "
        '<span style="font-optical-sizing: NONE">'
        "três</span> e "
        '<span style="font-optical-sizing: auto">'
        "quatro</span> e "
        '<span style="font-optical-sizing: initial">'
        "cinco</span> fim.</p>",
    ))]))
    block = book.chapters[0].blocks[0]
    # The words themselves are never rewritten; only
    # the showing is stated, lowercase however the
    # book stated it. A stated ``auto`` rides as
    # stated, and a stated ``initial`` states that
    # same ``auto`` again, ``auto`` being the
    # initial setting.
    assert str(block) == (
        "Um dois e três e quatro e cinco fim.")
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "dois",
         frozenset({"font-optical-sizing:none"})),
        ("EpubEmphasis", "três",
         frozenset({"font-optical-sizing:none"})),
        ("EpubEmphasis", "quatro",
         frozenset({"font-optical-sizing:auto"})),
        ("EpubEmphasis", "cinco",
         frozenset({"font-optical-sizing:auto"})),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="font-optical-sizing: '
            'none">dois</span>') in html
    assert ('<span style="font-optical-sizing: '
            'auto">quatro</span>') in html


def test_stylesheet_container_links_cells_and_lists():
    book = linked(
        '<div class="off"><p>Texto um.</p></div>'
        '<p>Texto <a class="off" href="cap1.xhtml">'
        "nota um</a> fim.</p>"
        '<table class="on"><tr class="off">'
        "<td>célula um</td>"
        '<td><span class="on">célula um</span></td>'
        "</tr></table>"
        '<ul><li><span class="off">item um</span></li>'
        "</ul>",
        ".off { font-optical-sizing: none; }"
        ".on { font-optical-sizing: auto; }")
    block, linked_block, row, item = book.chapters[0].blocks
    # Stated on the container around the prose, the
    # setting is carried into the paragraph inside.
    assert ("EpubEmphasis", "Texto um.",
            frozenset({"font-optical-sizing:none"})
            ) in shapes(block)
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um",
         frozenset({"font-optical-sizing:none"}))]
    # A setting stated on the row replaces the
    # table's for its cells; a nearer statement in a
    # cell wins.
    first, second = row.cells
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula um",
         frozenset({"font-optical-sizing:none"}))]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in second.segments] == [
        ("EpubEmphasis", "célula um",
         frozenset({"font-optical-sizing:auto"}))]
    assert ("EpubEmphasis", "item um",
            frozenset({"font-optical-sizing:none"})
            ) in shapes(item)


def test_cascade_specificity_and_important():
    book = linked(
        '<p>a <span class="x" '
        'style="font-optical-sizing: auto">1</span> '
        'b <span class="y" '
        'style="font-optical-sizing: auto">2</span> '
        'c <span class="y" style="font-optical-sizing: '
        'auto !important">3</span> '
        'd <span>4</span> e <span class="c">5</span> '
        'f <span class="c" id="i">6</span> '
        'g <span style="font-optical-sizing: none; '
        'font-optical-sizing: bogus; '
        'font-optical-sizing: auto">7</span> '
        'h <span style="font-optical-sizing: none; '
        "background: url(https://example.invalid/x)\">8"
        "</span> fim.</p>",
        ".x { font-optical-sizing: none; }"
        ".y { font-optical-sizing: none !important; }"
        "span { font-optical-sizing: none; }"
        ".c { font-optical-sizing: auto; }"
        "#i { font-optical-sizing: none; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1); sheet
    # !important beats a normal inline (2); inline
    # !important beats everything (3).
    # Specificity: element (4), class over element
    # (5), id over class (6). The last valid
    # declaration wins (7); the valid declaration
    # beside a hostile one counts (8).
    none = frozenset({"font-optical-sizing:none"})
    auto = frozenset({"font-optical-sizing:auto"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", auto),
        ("EpubEmphasis", "2", none),
        ("EpubEmphasis", "3", auto),
        ("EpubEmphasis", "4", none),
        ("EpubEmphasis", "5", auto),
        ("EpubEmphasis", "6", none),
        ("EpubEmphasis", "7", auto),
        ("EpubEmphasis", "8", none),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_auto_initial_replace_and_restore():
    book = linked(
        '<p>a <span class="off">1<span class="on">2'
        "</span>3</span> b "
        '<span class="off">'
        '<span style="font-optical-sizing: initial">4</span>'
        "5</span> c "
        '<span class="on">'
        '<span style="font-optical-sizing: none">6'
        "</span></span> d "
        '<span class="off">'
        '<span style="font-optical-sizing: inherit">7</span>'
        '<span style="font-optical-sizing: unset">8</span>'
        "</span> fim.</p>",
        ".off { font-optical-sizing: none; }"
        ".on { font-optical-sizing: auto; }")
    block = book.chapters[0].blocks[0]
    # A stated ``auto`` (2) returns the words to the
    # usual adjusted shapes inside the passage
    # stated ``none``, and the enclosing setting
    # resumes after it (3); a stated ``initial``
    # (4) states that same ``auto``, and the
    # enclosing setting resumes after it too (5); a
    # stated ``none`` (6) replaces the inherited
    # setting rather than stacking with it.
    # ``inherit``/``unset`` (7, 8) state nothing, so
    # the enclosing setting is kept through them.
    none = frozenset({"font-optical-sizing:none"})
    auto = frozenset({"font-optical-sizing:auto"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", none),
        ("EpubEmphasis", "2", auto),
        ("EpubEmphasis", "3", none),
        ("EpubEmphasis", "4", auto),
        ("EpubEmphasis", "5", none),
        ("EpubEmphasis", "6", none),
        ("EpubEmphasis", "78", none),
    ]


def test_composes_with_line_break():
    book = linked(
        '<p>a <span style="line-break: strict; '
        'font-optical-sizing: none">1</span> '
        'b <span style="font-optical-sizing: none; '
        'line-break: strict">2</span>'
        " fim.</p>",
        "")
    block = book.chapters[0].blocks[0]
    # Declaration order between the two longhands
    # decides nothing: neither resets the other, so
    # the breaking and the optical sizing compose
    # either way round.
    stated = frozenset({"line-break:strict",
                        "font-optical-sizing:none"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", stated),
        ("EpubEmphasis", "2", stated),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="font-optical-sizing: none">'
            '<span style="line-break: strict">'
            "1</span></span>") in html


def test_unread_values_state_nothing():
    book = linked(
        '<p>a <span style="font-optical-sizing: '
        'auto none">1</span> '
        'b <span style="font-optical-sizing: '
        'none none">2</span> '
        'c <span style="font-optical-sizing: '
        'initial none">3</span> '
        'd <span style="font-optical-sizing: '
        'inherit">4</span> '
        'e <span style="font-optical-sizing: '
        'unset">5</span> '
        'f <span style="font-optical-sizing: '
        'revert">6</span> '
        'g <span style="font-optical-sizing: '
        'var(--evil)">7</span> '
        'h <span style="font-optical-sizing: '
        'calc(1)">8</span> '
        'i <span style="font-optical-sizing: '
        'url(https://example.invalid/x)">9</span> '
        "j <span style=\"font-optical-sizing: 'none'\">10</span> "
        'k <span style="-webkit-font-optical-sizing: '
        'none">11</span> '
        'l <span style="font-optical-sizing: '
        'bogus">12</span> fim.</p>'
        '<p class="off">m <span style="font-optical-sizing: '
        'auto none">13</span> '
        'n <span style="font-optical-sizing: '
        'inherit">14</span> '
        'o <span style="font-optical-sizing: '
        'unset">15</span> fim.</p>',
        ".off { font-optical-sizing: none; }")
    first, second = book.chapters[0].blocks
    # Both settings, a keyword twice, ``initial``
    # beside another keyword, inherit/unset/revert,
    # a quoted or functional value, a
    # vendor-prefixed spelling, and an unknown value
    # state nothing (1-12 plain text).
    assert [shape for shape in shapes(first)
            if shape[0] == "EpubEmphasis"] == []
    # An unread value states nothing at all: the
    # enclosing ``none`` setting stands through it
    # (13-15), as it does through the
    # ``inherit``/``unset`` that keep it.
    assert shapes(second) == [
        ("EpubEmphasis",
         "m 13 n 14 o 15 fim.",
         frozenset({"font-optical-sizing:none"}))]
    html = (_segments_html(first.segments)
            + _segments_html(second.segments))
    assert "var(" not in html and "url(" not in html
    assert "example.invalid" not in html
    assert "bogus" not in html
    assert "-webkit" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.off { font-optical-sizing: "
            "none; }"
            "</style></head><body>"
            '<p>Um <span class="off">1</span> e '
            '<span class="off">a<span '
            'style="font-optical-sizing: auto">b'
            "</span>c</span> e "
            '<span class="off">d<span '
            'style="font-optical-sizing: initial">e'
            "</span>f</span> e "
            '<span class="off"><span '
            'style="font-optical-sizing: inherit">g</span></span> fim'
            '<p>Sem fechar <span class="off">2 aberta'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    none = frozenset({"font-optical-sizing:none"})
    auto = frozenset({"font-optical-sizing:auto"})
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", none),
        ("EpubEmphasis", "a", none),
        ("EpubEmphasis", "b", auto),
        ("EpubEmphasis", "c", none),
        ("EpubEmphasis", "d", none),
        ("EpubEmphasis", "e", auto),
        ("EpubEmphasis", "f", none),
        ("EpubEmphasis", "g", none),
    ]
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "2 aberta", none)
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the setting: a hand-built
    # run can only ever produce the canonical
    # declaration, several stated settings get the
    # first usable one in sorted order, and a
    # multiple or hostile kind is never emitted,
    # while ``auto`` and ``none`` are each emitted
    # as stated and ``initial`` states ``auto``
    # again.
    assert _emphasized_html(
        "x", frozenset({"font-optical-sizing:none",
                        "evil"})) == (
        '<span style="font-optical-sizing: '
        'none">x</span>')
    assert _emphasized_html(
        "x", frozenset({"font-optical-sizing:NONE"})) == (
        '<span style="font-optical-sizing: '
        'none">x</span>')
    assert _emphasized_html(
        "x", frozenset({"font-optical-sizing:auto",
                        "font-optical-sizing:none"})) == (
        '<span style="font-optical-sizing: '
        'auto">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"font-optical-sizing:auto "
             "none"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"font-optical-sizing:none none"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"font-optical-sizing:none;}</style>"
             "<script>alert(1)</script>"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"font-optical-sizing:auto"})) == (
        '<span style="font-optical-sizing: '
        'auto">x</span>')
    assert _emphasized_html(
        "x", frozenset({"font-optical-sizing:initial"})) == (
        '<span style="font-optical-sizing: '
        'auto">x</span>')
    assert _emphasized_html(
        "x", frozenset({"font-optical-sizing:inherit"})) == "x"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # The optical sizing, the wrapping, the
    # faked-face permission, the breaking, the
    # kerning, the figures, and the small caps
    # compose: each longhand shows as its own fixed
    # declaration.
    assert _emphasized_html(
        "x", frozenset({"small-caps",
                        "numeric:tabular-nums",
                        "kerning:none",
                        "line-break:strict",
                        "font-synthesis:none",
                        "text-wrap:balance",
                        "font-optical-sizing:none"})) == (
        '<span style="font-optical-sizing: none">'
        '<span style="text-wrap: balance">'
        '<span style="font-synthesis: none">'
        '<span style="line-break: strict">'
        '<span style="font-kerning: none">'
        '<span style="font-variant-numeric: '
        'tabular-nums">'
        '<span style="font-variant-caps: small-caps">'
        "x</span></span></span></span></span></span></span>")
