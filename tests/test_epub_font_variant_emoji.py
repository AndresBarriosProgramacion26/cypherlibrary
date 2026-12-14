"""EPUB CSS font-variant-emoji: which
presentation a character that has both a text
and an emoji form is shown in, flattened to
whatever the reader's browser chooses. The
reader now reads ``font-variant-emoji`` from
inline styles and the chapter's stylesheets
under the same cascade as the other stated
presentation, reduced to one canonical
``font-variant-emoji:<setting>`` entry (only
``normal``, ``text``, ``emoji``, or ``unicode``)
and shown as the one fixed
``font-variant-emoji`` declaration it names;
``normal`` is the initial setting, which a
stated ``initial`` also states, and each
setting rides as stated, so a passage stated
back to ``normal`` inside one stated ``text``
keeps its own showing; ``inherit``/``unset``
state nothing and keep the enclosing setting, a
multiple or hostile value states nothing while
the words beside it still show, and no CSS text
reaches the page. The ``font-variant``
shorthand's own emoji keywords and its
resetting of this setting are not modelled."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_inline_values():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Um <span style="font-variant-emoji: text">'
        "dois</span> e "
        '<span style="font-variant-emoji: EMOJI">'
        "três</span> e "
        '<span style="font-variant-emoji: unicode">'
        "quatro</span> e "
        '<span style="font-variant-emoji: normal">'
        "cinco</span> e "
        '<span style="font-variant-emoji: initial">'
        "seis</span> fim.</p>",
    ))]))
    block = book.chapters[0].blocks[0]
    # The words themselves are never rewritten; only
    # the showing is stated, lowercase however the
    # book stated it. A stated ``normal`` rides as
    # stated, and a stated ``initial`` states that
    # same ``normal`` again, ``normal`` being the
    # initial setting.
    assert str(block) == (
        "Um dois e três e quatro e cinco e seis fim.")
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "dois",
         frozenset({"font-variant-emoji:text"})),
        ("EpubEmphasis", "três",
         frozenset({"font-variant-emoji:emoji"})),
        ("EpubEmphasis", "quatro",
         frozenset({"font-variant-emoji:unicode"})),
        ("EpubEmphasis", "cinco",
         frozenset({"font-variant-emoji:normal"})),
        ("EpubEmphasis", "seis",
         frozenset({"font-variant-emoji:normal"})),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="font-variant-emoji: '
            'text">dois</span>') in html
    assert ('<span style="font-variant-emoji: '
            'normal">cinco</span>') in html


def test_stylesheet_container_links_cells_and_lists():
    book = linked(
        '<div class="txt"><p>Texto um.</p></div>'
        '<p>Texto <a class="txt" href="cap1.xhtml">'
        "nota um</a> fim.</p>"
        '<table class="norm"><tr class="txt">'
        "<td>célula um</td>"
        '<td><span class="norm">célula um</span></td>'
        "</tr></table>"
        '<ul><li><span class="txt">item um</span></li>'
        "</ul>",
        ".txt { font-variant-emoji: text; }"
        ".norm { font-variant-emoji: normal; }")
    block, linked_block, row, item = book.chapters[0].blocks
    # Stated on the container around the prose, the
    # setting is carried into the paragraph inside.
    assert ("EpubEmphasis", "Texto um.",
            frozenset({"font-variant-emoji:text"})
            ) in shapes(block)
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um",
         frozenset({"font-variant-emoji:text"}))]
    # A setting stated on the row replaces the
    # table's for its cells; a nearer statement in a
    # cell wins.
    first, second = row.cells
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula um",
         frozenset({"font-variant-emoji:text"}))]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in second.segments] == [
        ("EpubEmphasis", "célula um",
         frozenset({"font-variant-emoji:normal"}))]
    assert ("EpubEmphasis", "item um",
            frozenset({"font-variant-emoji:text"})
            ) in shapes(item)


def test_cascade_specificity_and_important():
    book = linked(
        '<p>a <span class="x" '
        'style="font-variant-emoji: normal">1</span> '
        'b <span class="y" '
        'style="font-variant-emoji: normal">2</span> '
        'c <span class="y" style="font-variant-emoji: '
        'normal !important">3</span> '
        'd <span>4</span> e <span class="c">5</span> '
        'f <span class="c" id="i">6</span> '
        'g <span style="font-variant-emoji: text; '
        'font-variant-emoji: bogus; '
        'font-variant-emoji: normal">7</span> '
        'h <span style="font-variant-emoji: text; '
        "background: url(https://example.invalid/x)\">8"
        "</span> fim.</p>",
        ".x { font-variant-emoji: text; }"
        ".y { font-variant-emoji: text !important; }"
        "span { font-variant-emoji: text; }"
        ".c { font-variant-emoji: normal; }"
        "#i { font-variant-emoji: text; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1); sheet
    # !important beats a normal inline (2); inline
    # !important beats everything (3).
    # Specificity: element (4), class over element
    # (5), id over class (6). The last valid
    # declaration wins (7); the valid declaration
    # beside a hostile one counts (8).
    text = frozenset({"font-variant-emoji:text"})
    normal = frozenset({"font-variant-emoji:normal"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", normal),
        ("EpubEmphasis", "2", text),
        ("EpubEmphasis", "3", normal),
        ("EpubEmphasis", "4", text),
        ("EpubEmphasis", "5", normal),
        ("EpubEmphasis", "6", text),
        ("EpubEmphasis", "7", normal),
        ("EpubEmphasis", "8", text),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_normal_initial_replace_and_restore():
    book = linked(
        '<p>a <span class="txt">1<span class="norm">2'
        "</span>3</span> b "
        '<span class="txt">'
        '<span style="font-variant-emoji: initial">4</span>'
        "5</span> c "
        '<span class="norm">'
        '<span style="font-variant-emoji: emoji">6'
        "</span></span> d "
        '<span class="txt">'
        '<span style="font-variant-emoji: inherit">7</span>'
        '<span style="font-variant-emoji: unset">8</span>'
        "</span> fim.</p>",
        ".txt { font-variant-emoji: text; }"
        ".norm { font-variant-emoji: normal; }")
    block = book.chapters[0].blocks[0]
    # A stated ``normal`` (2) returns the words to
    # the usual presentation inside the passage
    # stated ``text``, and the enclosing setting
    # resumes after it (3); a stated ``initial``
    # (4) states that same ``normal``, and the
    # enclosing setting resumes after it too (5); a
    # stated ``emoji`` (6) replaces the inherited
    # setting rather than stacking with it.
    # ``inherit``/``unset`` (7, 8) state nothing, so
    # the enclosing setting is kept through them.
    text = frozenset({"font-variant-emoji:text"})
    normal = frozenset({"font-variant-emoji:normal"})
    emoji = frozenset({"font-variant-emoji:emoji"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", text),
        ("EpubEmphasis", "2", normal),
        ("EpubEmphasis", "3", text),
        ("EpubEmphasis", "4", normal),
        ("EpubEmphasis", "5", text),
        ("EpubEmphasis", "6", emoji),
        ("EpubEmphasis", "78", text),
    ]


def test_composes_with_font_variant_shorthand():
    book = linked(
        '<p>a <span style="font-variant: small-caps; '
        'font-variant-emoji: text">1</span> '
        'b <span style="font-variant-emoji: text; '
        'font-variant: small-caps">2</span> '
        'c <span style="font-variant: text">3</span>'
        " fim.</p>",
        "")
    block = book.chapters[0].blocks[0]
    # The small caps and the emoji presentation
    # compose either way round: the shorthand's
    # resetting of this setting is not modelled
    # (documented limit), so a later shorthand
    # does not take the stated ``text`` away (2),
    # and the shorthand's own emoji keyword states
    # nothing here (3, plain text).
    stated = frozenset({"small-caps",
                        "font-variant-emoji:text"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", stated),
        ("EpubEmphasis", "2", stated),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="font-variant-emoji: text">'
            '<span style="font-variant-caps: small-caps">'
            "1</span></span>") in html


def test_unread_values_state_nothing():
    book = linked(
        '<p>a <span style="font-variant-emoji: '
        'text emoji">1</span> '
        'b <span style="font-variant-emoji: '
        'text text">2</span> '
        'c <span style="font-variant-emoji: '
        'initial text">3</span> '
        'd <span style="font-variant-emoji: '
        'inherit">4</span> '
        'e <span style="font-variant-emoji: '
        'unset">5</span> '
        'f <span style="font-variant-emoji: '
        'revert">6</span> '
        'g <span style="font-variant-emoji: '
        'var(--evil)">7</span> '
        'h <span style="font-variant-emoji: '
        'calc(1)">8</span> '
        'i <span style="font-variant-emoji: '
        'url(https://example.invalid/x)">9</span> '
        "j <span style=\"font-variant-emoji: 'text'\">10</span> "
        'k <span style="-webkit-font-variant-emoji: '
        'text">11</span> '
        'l <span style="font-variant-emoji: '
        'bogus">12</span> fim.</p>'
        '<p class="txt">m <span style="font-variant-emoji: '
        'text emoji">13</span> '
        'n <span style="font-variant-emoji: '
        'inherit">14</span> '
        'o <span style="font-variant-emoji: '
        'unset">15</span> fim.</p>',
        ".txt { font-variant-emoji: text; }")
    first, second = book.chapters[0].blocks
    # Two settings, a keyword twice, ``initial``
    # beside another keyword, inherit/unset/revert,
    # a quoted or functional value, a
    # vendor-prefixed spelling, and an unknown value
    # state nothing (1-12 plain text).
    assert [shape for shape in shapes(first)
            if shape[0] == "EpubEmphasis"] == []
    # An unread value states nothing at all: the
    # enclosing ``text`` setting stands through it
    # (13-15), as it does through the
    # ``inherit``/``unset`` that keep it.
    assert shapes(second) == [
        ("EpubEmphasis",
         "m 13 n 14 o 15 fim.",
         frozenset({"font-variant-emoji:text"}))]
    html = (_segments_html(first.segments)
            + _segments_html(second.segments))
    assert "var(" not in html and "url(" not in html
    assert "example.invalid" not in html
    assert "bogus" not in html
    assert "-webkit" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.txt { font-variant-emoji: "
            "text; }"
            "</style></head><body>"
            '<p>Um <span class="txt">1</span> e '
            '<span class="txt">a<span '
            'style="font-variant-emoji: normal">b'
            "</span>c</span> e "
            '<span class="txt">d<span '
            'style="font-variant-emoji: initial">e'
            "</span>f</span> e "
            '<span class="txt"><span '
            'style="font-variant-emoji: inherit">g</span></span> fim'
            '<p>Sem fechar <span class="txt">2 aberta'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    text = frozenset({"font-variant-emoji:text"})
    normal = frozenset({"font-variant-emoji:normal"})
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", text),
        ("EpubEmphasis", "a", text),
        ("EpubEmphasis", "b", normal),
        ("EpubEmphasis", "c", text),
        ("EpubEmphasis", "d", text),
        ("EpubEmphasis", "e", normal),
        ("EpubEmphasis", "f", text),
        ("EpubEmphasis", "g", text),
    ]
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "2 aberta", text)
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the setting: a hand-built
    # run can only ever produce the canonical
    # declaration, several stated settings get the
    # first usable one in sorted order, and a
    # multiple or hostile kind is never emitted,
    # while each setting is emitted as stated and
    # ``initial`` states ``normal`` again.
    assert _emphasized_html(
        "x", frozenset({"font-variant-emoji:text",
                        "evil"})) == (
        '<span style="font-variant-emoji: '
        'text">x</span>')
    assert _emphasized_html(
        "x", frozenset({"font-variant-emoji:TEXT"})) == (
        '<span style="font-variant-emoji: '
        'text">x</span>')
    assert _emphasized_html(
        "x", frozenset({"font-variant-emoji:emoji",
                        "font-variant-emoji:text"})) == (
        '<span style="font-variant-emoji: '
        'emoji">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"font-variant-emoji:text "
             "emoji"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"font-variant-emoji:text text"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"font-variant-emoji:text;}</style>"
             "<script>alert(1)</script>"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"font-variant-emoji:unicode"})) == (
        '<span style="font-variant-emoji: '
        'unicode">x</span>')
    assert _emphasized_html(
        "x", frozenset({"font-variant-emoji:initial"})) == (
        '<span style="font-variant-emoji: '
        'normal">x</span>')
    assert _emphasized_html(
        "x", frozenset({"font-variant-emoji:inherit"})) == "x"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # The emoji presentation, the optical sizing,
    # the wrapping, the faked-face permission, the
    # breaking, the kerning, the figures, and the
    # small caps compose: each longhand shows as
    # its own fixed declaration.
    assert _emphasized_html(
        "x", frozenset({"small-caps",
                        "numeric:tabular-nums",
                        "kerning:none",
                        "line-break:strict",
                        "font-synthesis:none",
                        "text-wrap:balance",
                        "font-optical-sizing:none",
                        "font-variant-emoji:text"})) == (
        '<span style="font-variant-emoji: text">'
        '<span style="font-optical-sizing: none">'
        '<span style="text-wrap: balance">'
        '<span style="font-synthesis: none">'
        '<span style="line-break: strict">'
        '<span style="font-kerning: none">'
        '<span style="font-variant-numeric: '
        'tabular-nums">'
        '<span style="font-variant-caps: small-caps">'
        "x</span></span></span></span></span></span></span></span>")
