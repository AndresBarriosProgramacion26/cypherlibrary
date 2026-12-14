"""EPUB CSS hanging-punctuation: punctuation
hanging outside the margin, flattened to the
usual margins. The reader now reads
``hanging-punctuation`` from inline styles and
the chapter's stylesheets under the same cascade
as the other stated presentation, reduced to one
canonical ``hanging-punctuation:<tokens>`` entry
(only ``first``, at most one of
``allow-end``/``force-end``, and ``last``, in
that canonical order however the book ordered
them) and shown as the one fixed
``hanging-punctuation`` declaration it names;
``none`` — the initial setting, which a stated
``initial`` also states — switches an inherited
setting back to the usual margins,
``inherit``/``unset`` state nothing and keep the
enclosing setting, a conflicting, duplicated, or
hostile value states nothing while the words
beside it still show, and no CSS text reaches
the page."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_inline_values():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Um <span style="hanging-punctuation: first">'
        "dois</span> e "
        '<span style="hanging-punctuation: last">'
        "três</span> e "
        '<span style="hanging-punctuation: allow-end">'
        "quatro</span> e "
        '<span style="hanging-punctuation: force-end">'
        "cinco</span> e "
        '<span style="hanging-punctuation: last first">'
        "seis</span> e "
        '<span style="hanging-punctuation: '
        'LAST FORCE-END FIRST">sete</span> e '
        '<span style="hanging-punctuation: none">'
        "oito</span> e "
        '<span style="hanging-punctuation: initial">'
        "nove</span> fim.</p>",
    ))]))
    block = book.chapters[0].blocks[0]
    # The words themselves are never rewritten; only
    # the showing is stated, lowercase and in the
    # grammar's canonical order (first,
    # allow-end/force-end, last) however the book
    # ordered the keywords, and a stated ``none``
    # (or ``initial``, the same setting) on its own
    # is the usual margins and rides as no word.
    assert str(block) == (
        "Um dois e três e quatro e cinco e seis e "
        "sete e oito e nove fim.")
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "dois",
         frozenset({"hanging-punctuation:first"})),
        ("EpubEmphasis", "três",
         frozenset({"hanging-punctuation:last"})),
        ("EpubEmphasis", "quatro",
         frozenset({"hanging-punctuation:allow-end"})),
        ("EpubEmphasis", "cinco",
         frozenset({"hanging-punctuation:force-end"})),
        ("EpubEmphasis", "seis",
         frozenset({"hanging-punctuation:first last"})),
        ("EpubEmphasis", "sete",
         frozenset(
             {"hanging-punctuation:first force-end last"})),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="hanging-punctuation: '
            'first">dois</span>') in html
    assert ('<span style="hanging-punctuation: '
            'first last">seis</span>') in html
    assert ('<span style="hanging-punctuation: '
            'first force-end last">sete</span>') in html


def test_stylesheet_container_links_cells_and_lists():
    book = linked(
        '<div class="hang"><p>Texto um.</p></div>'
        '<p>Texto <a class="first" href="cap1.xhtml">'
        "nota um</a> fim.</p>"
        '<table class="first"><tr class="hang">'
        "<td>célula um</td>"
        '<td><span class="first">célula um</span></td>'
        "</tr></table>"
        '<ul><li><span class="force">item um</span></li>'
        "</ul>",
        ".first { hanging-punctuation: first; }"
        ".hang { hanging-punctuation: last first; }"
        ".force { hanging-punctuation: force-end; }")
    block, linked_block, row, item = book.chapters[0].blocks
    # Stated on the container around the prose, the
    # setting is carried into the paragraph inside,
    # canonicalised from the order the sheet stated.
    assert ("EpubEmphasis", "Texto um.",
            frozenset({"hanging-punctuation:first last"})
            ) in shapes(block)
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um",
         frozenset({"hanging-punctuation:first"}))]
    # A setting stated on the row replaces the
    # table's for its cells; a nearer statement in a
    # cell wins.
    first, second = row.cells
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula um",
         frozenset({"hanging-punctuation:first last"}))]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in second.segments] == [
        ("EpubEmphasis", "célula um",
         frozenset({"hanging-punctuation:first"}))]
    assert ("EpubEmphasis", "item um",
            frozenset({"hanging-punctuation:force-end"})
            ) in shapes(item)


def test_cascade_specificity_and_important():
    book = linked(
        '<p>a <span class="x" '
        'style="hanging-punctuation: none">1</span> '
        'b <span class="y" '
        'style="hanging-punctuation: none">2</span> '
        'c <span class="y" style="hanging-punctuation: '
        'none !important">3</span> '
        'd <span>4</span> e <span class="c">5</span> '
        'f <span class="c" id="i">6</span> '
        'g <span style="hanging-punctuation: first; '
        'hanging-punctuation: bogus; '
        'hanging-punctuation: last">7</span> '
        'h <span style="hanging-punctuation: allow-end; '
        "background: url(https://example.invalid/x)\">8"
        "</span> fim.</p>",
        ".x { hanging-punctuation: first; }"
        ".y { hanging-punctuation: first !important; }"
        "span { hanging-punctuation: last; }"
        ".c { hanging-punctuation: first; }"
        "#i { hanging-punctuation: force-end; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1 usual
    # margins); sheet !important beats a normal
    # inline (2); inline !important beats
    # everything (3 usual). Specificity: element
    # (4), class over element (5), id over class
    # (6). The last valid declaration wins (7); the
    # valid declaration beside a hostile one counts
    # (8).
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "2",
         frozenset({"hanging-punctuation:first"})),
        ("EpubEmphasis", "4",
         frozenset({"hanging-punctuation:last"})),
        ("EpubEmphasis", "5",
         frozenset({"hanging-punctuation:first"})),
        ("EpubEmphasis", "6",
         frozenset({"hanging-punctuation:force-end"})),
        ("EpubEmphasis", "7",
         frozenset({"hanging-punctuation:last"})),
        ("EpubEmphasis", "8",
         frozenset({"hanging-punctuation:allow-end"})),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_none_initial_reset_replace_and_restore():
    book = linked(
        '<p>a <span class="hang">1<span class="plain">2'
        "</span>3</span> b "
        '<span class="hang">'
        '<span style="hanging-punctuation: initial">4</span>'
        "5</span> c "
        '<span class="hang">'
        '<span style="hanging-punctuation: allow-end">6'
        "</span></span> d "
        '<span class="hang">'
        '<span style="hanging-punctuation: inherit">7</span>'
        '<span style="hanging-punctuation: unset">8</span>'
        "</span> fim.</p>",
        ".hang { hanging-punctuation: first last; }"
        ".plain { hanging-punctuation: none; }")
    block = book.chapters[0].blocks[0]
    # A stated ``none`` (2) returns the words to
    # the usual margins inside the hanging passage,
    # and the enclosing setting resumes after it
    # (3); a stated ``initial`` (4) resets the same
    # way, ``none`` being the initial setting, and
    # the enclosing setting resumes after it too
    # (5); a stated ``allow-end`` (6) replaces the
    # inherited combination rather than stacking
    # with it. ``inherit``/``unset`` (7, 8) state
    # nothing, so the enclosing setting is kept
    # through them.
    hanging = frozenset({"hanging-punctuation:first last"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", hanging),
        ("EpubEmphasis", "3", hanging),
        ("EpubEmphasis", "5", hanging),
        ("EpubEmphasis", "6",
         frozenset({"hanging-punctuation:allow-end"})),
        ("EpubEmphasis", "78", hanging),
    ]
    plain = "".join(text for kind, text, _e in shapes(block)
                    if kind == "str")
    assert "2" in plain and "4" in plain


def test_composes_with_line_break():
    book = linked(
        '<p>a <span style="line-break: strict; '
        'hanging-punctuation: first last">1</span> '
        'b <span style="hanging-punctuation: first last; '
        'line-break: strict">2</span>'
        " fim.</p>",
        "")
    block = book.chapters[0].blocks[0]
    # Declaration order between the two longhands
    # decides nothing: neither resets the other, so
    # the breaking and the hanging compose either
    # way round.
    stated = frozenset({"line-break:strict",
                        "hanging-punctuation:first last"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", stated),
        ("EpubEmphasis", "2", stated),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="hanging-punctuation: '
            'first last">'
            '<span style="line-break: strict">'
            "1</span></span>") in html


def test_unread_values_state_nothing():
    book = linked(
        '<p>a <span style="hanging-punctuation: '
        'allow-end force-end">1</span> '
        'b <span style="hanging-punctuation: '
        'first first">2</span> '
        'c <span style="hanging-punctuation: '
        'none first">3</span> '
        'd <span style="hanging-punctuation: '
        'inherit">4</span> '
        'e <span style="hanging-punctuation: '
        'unset">5</span> '
        'f <span style="hanging-punctuation: '
        'revert">6</span> '
        'g <span style="hanging-punctuation: '
        'var(--evil)">7</span> '
        'h <span style="hanging-punctuation: '
        'calc(1)">8</span> '
        'i <span style="hanging-punctuation: '
        'url(https://example.invalid/x)">9</span> '
        "j <span style=\"hanging-punctuation: 'first'\">10</span> "
        'k <span style="-webkit-hanging-punctuation: '
        'first">11</span> '
        'l <span style="hanging-punctuation: '
        'bogus">12</span> '
        'm <span style="hanging-punctuation: '
        'first bogus">13</span> fim.</p>'
        '<p class="hang">n <span '
        'style="hanging-punctuation: '
        'allow-end force-end">14</span> '
        'o <span style="hanging-punctuation: '
        'inherit">15</span> '
        'p <span style="hanging-punctuation: '
        'unset">16</span> fim.</p>',
        ".hang { hanging-punctuation: first last; }")
    first, second = book.chapters[0].blocks
    # The conflicting pair, a keyword twice,
    # ``none`` beside another keyword,
    # inherit/unset/revert, a quoted or functional
    # value, a vendor-prefixed spelling, an unknown
    # value, and a keyword beside an unknown one
    # state nothing (1-13 plain text).
    assert [shape for shape in shapes(first)
            if shape[0] == "EpubEmphasis"] == []
    # An unread value states nothing at all: the
    # enclosing hanging setting stands through it
    # (14-16), as it does through the
    # ``inherit``/``unset`` that keep it.
    assert shapes(second) == [
        ("EpubEmphasis",
         "n 14 o 15 p 16 fim.",
         frozenset({"hanging-punctuation:first last"}))]
    html = (_segments_html(first.segments)
            + _segments_html(second.segments))
    assert "var(" not in html and "url(" not in html
    assert "example.invalid" not in html
    assert "bogus" not in html
    assert "-webkit" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.hang { hanging-punctuation: "
            "last first; }"
            "</style></head><body>"
            '<p>Um <span class="hang">1</span> e '
            '<span class="hang">a<span '
            'style="hanging-punctuation: none">b'
            "</span>c</span> e "
            '<span class="hang">d<span '
            'style="hanging-punctuation: initial">e'
            "</span>f</span> e "
            '<span class="hang"><span '
            'style="hanging-punctuation: allow-end">g'
            "</span></span> fim"
            '<p>Sem fechar <span class="hang">2 aberta'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    hanging = frozenset({"hanging-punctuation:first last"})
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", hanging),
        ("EpubEmphasis", "a", hanging),
        ("EpubEmphasis", "c", hanging),
        ("EpubEmphasis", "d", hanging),
        ("EpubEmphasis", "f", hanging),
        ("EpubEmphasis", "g",
         frozenset({"hanging-punctuation:allow-end"})),
    ]
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "2 aberta", hanging)
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the setting: a hand-built
    # run can only ever produce the canonical
    # declaration, several stated settings get the
    # first usable one in sorted order, and a
    # conflicting, duplicated, hostile, or reset
    # kind is never emitted.
    assert _emphasized_html(
        "x", frozenset({"hanging-punctuation:last first",
                        "evil"})) == (
        '<span style="hanging-punctuation: '
        'first last">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"hanging-punctuation:LAST ALLOW-END"})) == (
        '<span style="hanging-punctuation: '
        'allow-end last">x</span>')
    assert _emphasized_html(
        "x", frozenset({"hanging-punctuation:last",
                        "hanging-punctuation:first"})) == (
        '<span style="hanging-punctuation: '
        'first">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"hanging-punctuation:allow-end "
             "force-end"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"hanging-punctuation:first first"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"hanging-punctuation:none first"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"hanging-punctuation:first;}</style>"
             "<script>alert(1)</script>"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"hanging-punctuation:none"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"hanging-punctuation:initial"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"hanging-punctuation:inherit"})) == "x"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # The hanging, the breaking, the spreading, the
    # kerning, the figures, and the small caps
    # compose: each longhand shows as its own fixed
    # declaration.
    assert _emphasized_html(
        "x", frozenset({"small-caps",
                        "numeric:tabular-nums",
                        "kerning:none",
                        "text-justify:inter-character",
                        "line-break:strict",
                        "hanging-punctuation:first last"})) == (
        '<span style="hanging-punctuation: first last">'
        '<span style="line-break: strict">'
        '<span style="text-justify: inter-character">'
        '<span style="font-kerning: none">'
        '<span style="font-variant-numeric: '
        'tabular-nums">'
        '<span style="font-variant-caps: small-caps">'
        "x</span></span></span></span></span></span>")
