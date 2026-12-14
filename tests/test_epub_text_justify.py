"""EPUB CSS text-justify: how a justified line's
extra space is spread, flattened to the usual
spreading. The reader now reads ``text-justify``
from inline styles and the chapter's stylesheets
under the same cascade as the other stated
presentation, reduced to one canonical
``text-justify:<setting>`` entry (only
``inter-word``, ``inter-character``, or ``none``)
and shown as the one fixed ``text-justify``
declaration it names; ``auto`` — the initial
setting, which a stated ``initial`` also states —
switches an inherited setting back to the usual
one, ``inherit``/``unset`` state nothing and keep
the enclosing setting, a multiple or hostile
value states nothing while the words beside it
still show, and no CSS text reaches the page."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_inline_values():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Um <span style="text-justify: inter-word">'
        "dois</span> e "
        '<span style="text-justify: inter-character">'
        "três</span> e "
        '<span style="text-justify: NONE">quatro</span> e '
        '<span style="text-justify: auto">cinco</span> e '
        '<span style="text-justify: initial">seis</span> '
        "fim.</p>",
    ))]))
    block = book.chapters[0].blocks[0]
    # The words themselves are never rewritten; only
    # the showing is stated, lowercase however the
    # book stated it, and a stated ``auto`` (or
    # ``initial``, the same setting) on its own is
    # the usual spreading and rides as no word.
    assert str(block) == (
        "Um dois e três e quatro e cinco e seis fim.")
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "dois",
         frozenset({"text-justify:inter-word"})),
        ("EpubEmphasis", "três",
         frozenset({"text-justify:inter-character"})),
        ("EpubEmphasis", "quatro",
         frozenset({"text-justify:none"})),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="text-justify: '
            'inter-word">dois</span>') in html
    assert ('<span style="text-justify: '
            'inter-character">três</span>') in html
    assert ('<span style="text-justify: '
            'none">quatro</span>') in html


def test_stylesheet_container_links_cells_and_lists():
    book = linked(
        '<div class="chars"><p>Texto um.</p></div>'
        '<p>Texto <a class="words" href="cap1.xhtml">'
        "nota um</a> fim.</p>"
        '<table class="words"><tr class="chars">'
        "<td>célula um</td>"
        '<td><span class="words">célula um</span></td>'
        "</tr></table>"
        '<ul><li><span class="off">item um</span></li>'
        "</ul>",
        ".words { text-justify: inter-word; }"
        ".chars { text-justify: inter-character; }"
        ".off { text-justify: none; }")
    block, linked_block, row, item = book.chapters[0].blocks
    # Stated on the container around the prose, the
    # setting is carried into the paragraph inside.
    assert ("EpubEmphasis", "Texto um.",
            frozenset({"text-justify:inter-character"})
            ) in shapes(block)
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um",
         frozenset({"text-justify:inter-word"}))]
    # A setting stated on the row replaces the
    # table's for its cells; a nearer statement in a
    # cell wins.
    first, second = row.cells
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula um",
         frozenset({"text-justify:inter-character"}))]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in second.segments] == [
        ("EpubEmphasis", "célula um",
         frozenset({"text-justify:inter-word"}))]
    assert ("EpubEmphasis", "item um",
            frozenset({"text-justify:none"})
            ) in shapes(item)


def test_cascade_specificity_and_important():
    book = linked(
        '<p>a <span class="x" '
        'style="text-justify: auto">1</span> '
        'b <span class="y" '
        'style="text-justify: auto">2</span> '
        'c <span class="y" style="text-justify: '
        'auto !important">3</span> '
        'd <span>4</span> e <span class="c">5</span> '
        'f <span class="c" id="i">6</span> '
        'g <span style="text-justify: inter-word; '
        'text-justify: bogus; '
        'text-justify: inter-character">7</span> '
        'h <span style="text-justify: none; '
        "background: url(https://example.invalid/x)\">8"
        "</span> fim.</p>",
        ".x { text-justify: inter-character; }"
        ".y { text-justify: inter-character !important; }"
        "span { text-justify: inter-word; }"
        ".c { text-justify: inter-character; }"
        "#i { text-justify: none; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1 usual);
    # sheet !important beats a normal inline (2);
    # inline !important beats everything (3 usual).
    # Specificity: element (4), class over element
    # (5), id over class (6). The last valid
    # declaration wins (7); the valid declaration
    # beside a hostile one counts (8).
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "2",
         frozenset({"text-justify:inter-character"})),
        ("EpubEmphasis", "4",
         frozenset({"text-justify:inter-word"})),
        ("EpubEmphasis", "5",
         frozenset({"text-justify:inter-character"})),
        ("EpubEmphasis", "6",
         frozenset({"text-justify:none"})),
        ("EpubEmphasis", "7",
         frozenset({"text-justify:inter-character"})),
        ("EpubEmphasis", "8",
         frozenset({"text-justify:none"})),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_auto_initial_reset_replace_and_restore():
    book = linked(
        '<p>a <span class="chars">1<span class="plain">2'
        "</span>3</span> b "
        '<span class="chars">'
        '<span style="text-justify: initial">4</span>'
        "5</span> c "
        '<span class="chars">'
        '<span style="text-justify: inter-word">6'
        "</span></span> d "
        '<span class="chars">'
        '<span style="text-justify: inherit">7</span>'
        '<span style="text-justify: unset">8</span>'
        "</span> fim.</p>",
        ".chars { text-justify: inter-character; }"
        ".plain { text-justify: auto; }")
    block = book.chapters[0].blocks[0]
    # A stated ``auto`` (2) returns the words to the
    # usual spreading inside the inter-character
    # passage, and the enclosing setting resumes
    # after it (3); a stated ``initial`` (4) resets
    # the same way, ``auto`` being the initial
    # setting, and the enclosing setting resumes
    # after it too (5); a stated ``inter-word`` (6)
    # replaces the inherited setting rather than
    # stacking with it. ``inherit``/``unset`` (7, 8)
    # state nothing, so the enclosing setting is
    # kept through them.
    chars = frozenset({"text-justify:inter-character"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", chars),
        ("EpubEmphasis", "3", chars),
        ("EpubEmphasis", "5", chars),
        ("EpubEmphasis", "6",
         frozenset({"text-justify:inter-word"})),
        ("EpubEmphasis", "78", chars),
    ]
    plain = "".join(text for kind, text, _e in shapes(block)
                    if kind == "str")
    assert "2" in plain and "4" in plain


def test_composes_with_font_kerning():
    book = linked(
        '<p>a <span style="font-kerning: none; '
        'text-justify: inter-character">1</span> '
        'b <span style="text-justify: inter-character; '
        'font-kerning: none">2</span>'
        " fim.</p>",
        "")
    block = book.chapters[0].blocks[0]
    # Declaration order between the two longhands
    # decides nothing: neither resets the other, so
    # the kerning and the spreading compose either
    # way round.
    stated = frozenset({"kerning:none",
                        "text-justify:inter-character"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", stated),
        ("EpubEmphasis", "2", stated),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="text-justify: '
            'inter-character">'
            '<span style="font-kerning: none">'
            "1</span></span>") in html


def test_unread_values_state_nothing():
    book = linked(
        '<p>a <span style="text-justify: '
        'inter-word inter-character">1</span> '
        'b <span style="text-justify: '
        'none none">2</span> '
        'c <span style="text-justify: '
        'auto none">3</span> '
        'd <span style="text-justify: '
        'inherit">4</span> '
        'e <span style="text-justify: '
        'unset">5</span> '
        'f <span style="text-justify: '
        'revert">6</span> '
        'g <span style="text-justify: '
        'var(--evil)">7</span> '
        'h <span style="text-justify: '
        'calc(1)">8</span> '
        'i <span style="text-justify: '
        'url(https://example.invalid/x)">9</span> '
        "j <span style=\"text-justify: 'none'\">10</span> "
        'k <span style="-webkit-text-justify: '
        'none">11</span> '
        'l <span style="text-justify: '
        'bogus">12</span> fim.</p>'
        '<p class="chars">m <span style="text-justify: '
        'inter-word inter-character">13</span> '
        'n <span style="text-justify: '
        'inherit">14</span> '
        'o <span style="text-justify: '
        'unset">15</span> fim.</p>',
        ".chars { text-justify: inter-character; }")
    first, second = book.chapters[0].blocks
    # Both settings, a keyword twice, ``auto``
    # beside another keyword, inherit/unset/revert,
    # a quoted or functional value, a
    # vendor-prefixed spelling, and an unknown value
    # state nothing (1-12 plain text).
    assert [shape for shape in shapes(first)
            if shape[0] == "EpubEmphasis"] == []
    # An unread value states nothing at all: the
    # enclosing inter-character setting stands
    # through it (13-15), as it does through the
    # ``inherit``/``unset`` that keep it.
    assert shapes(second) == [
        ("EpubEmphasis",
         "m 13 n 14 o 15 fim.",
         frozenset({"text-justify:inter-character"}))]
    html = (_segments_html(first.segments)
            + _segments_html(second.segments))
    assert "var(" not in html and "url(" not in html
    assert "example.invalid" not in html
    assert "bogus" not in html
    assert "-webkit" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.chars { text-justify: "
            "inter-character; }"
            "</style></head><body>"
            '<p>Um <span class="chars">1</span> e '
            '<span class="chars">a<span '
            'style="text-justify: auto">b'
            "</span>c</span> e "
            '<span class="chars">d<span '
            'style="text-justify: initial">e'
            "</span>f</span> e "
            '<span class="chars"><span '
            'style="text-justify: inter-word">g</span></span> fim'
            '<p>Sem fechar <span class="chars">2 aberta'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    chars = frozenset({"text-justify:inter-character"})
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", chars),
        ("EpubEmphasis", "a", chars),
        ("EpubEmphasis", "c", chars),
        ("EpubEmphasis", "d", chars),
        ("EpubEmphasis", "f", chars),
        ("EpubEmphasis", "g",
         frozenset({"text-justify:inter-word"})),
    ]
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "2 aberta", chars)
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the setting: a hand-built
    # run can only ever produce the canonical
    # declaration, several stated settings get the
    # first usable one in sorted order, and a
    # multiple, hostile, or reset kind is never
    # emitted, while ``none`` is emitted as stated.
    assert _emphasized_html(
        "x", frozenset({"text-justify:none",
                        "evil"})) == (
        '<span style="text-justify: '
        'none">x</span>')
    assert _emphasized_html(
        "x", frozenset({"text-justify:NONE"})) == (
        '<span style="text-justify: '
        'none">x</span>')
    assert _emphasized_html(
        "x", frozenset({"text-justify:inter-word",
                        "text-justify:none"})) == (
        '<span style="text-justify: '
        'inter-word">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"text-justify:inter-word "
             "inter-character"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"text-justify:none none"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"text-justify:none;}</style>"
             "<script>alert(1)</script>"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"text-justify:auto"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"text-justify:initial"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"text-justify:inherit"})) == "x"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # The spreading, the kerning, the figures, and
    # the small caps compose: each longhand shows as
    # its own fixed declaration.
    assert _emphasized_html(
        "x", frozenset({"small-caps",
                        "numeric:tabular-nums",
                        "kerning:none",
                        "text-justify:inter-character"})) == (
        '<span style="text-justify: inter-character">'
        '<span style="font-kerning: none">'
        '<span style="font-variant-numeric: '
        'tabular-nums">'
        '<span style="font-variant-caps: small-caps">'
        "x</span></span></span></span>")
