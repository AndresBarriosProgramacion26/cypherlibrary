"""EPUB CSS line-break: how strictly a CJK line
may break, flattened to the usual breaking. The
reader now reads ``line-break`` from inline
styles and the chapter's stylesheets under the
same cascade as the other stated presentation,
reduced to one canonical ``line-break:<setting>``
entry (only ``loose``, ``normal``, ``strict``, or
``anywhere``) and shown as the one fixed
``line-break`` declaration it names; ``auto`` —
the initial setting, which a stated ``initial``
also states — switches an inherited setting back
to the usual one, ``inherit``/``unset`` state
nothing and keep the enclosing setting, a
multiple or hostile value states nothing while
the words beside it still show, and no CSS text
reaches the page."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_inline_values():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Um <span style="line-break: loose">'
        "dois</span> e "
        '<span style="line-break: normal">'
        "três</span> e "
        '<span style="line-break: STRICT">quatro</span> e '
        '<span style="line-break: anywhere">cinco</span> e '
        '<span style="line-break: auto">seis</span> e '
        '<span style="line-break: initial">sete</span> '
        "fim.</p>",
    ))]))
    block = book.chapters[0].blocks[0]
    # The words themselves are never rewritten; only
    # the showing is stated, lowercase however the
    # book stated it, and a stated ``auto`` (or
    # ``initial``, the same setting) on its own is
    # the usual breaking and rides as no word. A
    # stated ``normal`` does ride: it is not the
    # initial setting, so against an enclosing
    # loose or strict passage it is a showing of
    # its own.
    assert str(block) == (
        "Um dois e três e quatro e cinco e seis e "
        "sete fim.")
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "dois",
         frozenset({"line-break:loose"})),
        ("EpubEmphasis", "três",
         frozenset({"line-break:normal"})),
        ("EpubEmphasis", "quatro",
         frozenset({"line-break:strict"})),
        ("EpubEmphasis", "cinco",
         frozenset({"line-break:anywhere"})),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="line-break: '
            'loose">dois</span>') in html
    assert ('<span style="line-break: '
            'normal">três</span>') in html
    assert ('<span style="line-break: '
            'strict">quatro</span>') in html
    assert ('<span style="line-break: '
            'anywhere">cinco</span>') in html


def test_stylesheet_container_links_cells_and_lists():
    book = linked(
        '<div class="strict"><p>Texto um.</p></div>'
        '<p>Texto <a class="loose" href="cap1.xhtml">'
        "nota um</a> fim.</p>"
        '<table class="loose"><tr class="strict">'
        "<td>célula um</td>"
        '<td><span class="loose">célula um</span></td>'
        "</tr></table>"
        '<ul><li><span class="anywhere">item um</span></li>'
        "</ul>",
        ".loose { line-break: loose; }"
        ".strict { line-break: strict; }"
        ".anywhere { line-break: anywhere; }")
    block, linked_block, row, item = book.chapters[0].blocks
    # Stated on the container around the prose, the
    # setting is carried into the paragraph inside.
    assert ("EpubEmphasis", "Texto um.",
            frozenset({"line-break:strict"})
            ) in shapes(block)
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um",
         frozenset({"line-break:loose"}))]
    # A setting stated on the row replaces the
    # table's for its cells; a nearer statement in a
    # cell wins.
    first, second = row.cells
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula um",
         frozenset({"line-break:strict"}))]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in second.segments] == [
        ("EpubEmphasis", "célula um",
         frozenset({"line-break:loose"}))]
    assert ("EpubEmphasis", "item um",
            frozenset({"line-break:anywhere"})
            ) in shapes(item)


def test_cascade_specificity_and_important():
    book = linked(
        '<p>a <span class="x" '
        'style="line-break: auto">1</span> '
        'b <span class="y" '
        'style="line-break: auto">2</span> '
        'c <span class="y" style="line-break: '
        'auto !important">3</span> '
        'd <span>4</span> e <span class="c">5</span> '
        'f <span class="c" id="i">6</span> '
        'g <span style="line-break: loose; '
        'line-break: bogus; '
        'line-break: strict">7</span> '
        'h <span style="line-break: anywhere; '
        "background: url(https://example.invalid/x)\">8"
        "</span> fim.</p>",
        ".x { line-break: strict; }"
        ".y { line-break: strict !important; }"
        "span { line-break: loose; }"
        ".c { line-break: strict; }"
        "#i { line-break: anywhere; }")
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
         frozenset({"line-break:strict"})),
        ("EpubEmphasis", "4",
         frozenset({"line-break:loose"})),
        ("EpubEmphasis", "5",
         frozenset({"line-break:strict"})),
        ("EpubEmphasis", "6",
         frozenset({"line-break:anywhere"})),
        ("EpubEmphasis", "7",
         frozenset({"line-break:strict"})),
        ("EpubEmphasis", "8",
         frozenset({"line-break:anywhere"})),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_auto_initial_reset_replace_and_restore():
    book = linked(
        '<p>a <span class="strict">1<span class="plain">2'
        "</span>3</span> b "
        '<span class="strict">'
        '<span style="line-break: initial">4</span>'
        "5</span> c "
        '<span class="strict">'
        '<span style="line-break: loose">6'
        "</span></span> d "
        '<span class="strict">'
        '<span style="line-break: inherit">7</span>'
        '<span style="line-break: unset">8</span>'
        "</span> fim.</p>",
        ".strict { line-break: strict; }"
        ".plain { line-break: auto; }")
    block = book.chapters[0].blocks[0]
    # A stated ``auto`` (2) returns the words to the
    # usual breaking inside the strict passage, and
    # the enclosing setting resumes after it (3); a
    # stated ``initial`` (4) resets the same way,
    # ``auto`` being the initial setting, and the
    # enclosing setting resumes after it too (5); a
    # stated ``loose`` (6) replaces the inherited
    # setting rather than stacking with it.
    # ``inherit``/``unset`` (7, 8) state nothing, so
    # the enclosing setting is kept through them.
    strict = frozenset({"line-break:strict"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", strict),
        ("EpubEmphasis", "3", strict),
        ("EpubEmphasis", "5", strict),
        ("EpubEmphasis", "6",
         frozenset({"line-break:loose"})),
        ("EpubEmphasis", "78", strict),
    ]
    plain = "".join(text for kind, text, _e in shapes(block)
                    if kind == "str")
    assert "2" in plain and "4" in plain


def test_composes_with_text_justify():
    book = linked(
        '<p>a <span style="text-justify: inter-character; '
        'line-break: strict">1</span> '
        'b <span style="line-break: strict; '
        'text-justify: inter-character">2</span>'
        " fim.</p>",
        "")
    block = book.chapters[0].blocks[0]
    # Declaration order between the two longhands
    # decides nothing: neither resets the other, so
    # the spreading and the breaking compose either
    # way round.
    stated = frozenset({"text-justify:inter-character",
                        "line-break:strict"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", stated),
        ("EpubEmphasis", "2", stated),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="line-break: strict">'
            '<span style="text-justify: '
            'inter-character">'
            "1</span></span>") in html


def test_unread_values_state_nothing():
    book = linked(
        '<p>a <span style="line-break: '
        'loose strict">1</span> '
        'b <span style="line-break: '
        'strict strict">2</span> '
        'c <span style="line-break: '
        'auto strict">3</span> '
        'd <span style="line-break: '
        'inherit">4</span> '
        'e <span style="line-break: '
        'unset">5</span> '
        'f <span style="line-break: '
        'revert">6</span> '
        'g <span style="line-break: '
        'var(--evil)">7</span> '
        'h <span style="line-break: '
        'calc(1)">8</span> '
        'i <span style="line-break: '
        'url(https://example.invalid/x)">9</span> '
        "j <span style=\"line-break: 'strict'\">10</span> "
        'k <span style="-webkit-line-break: '
        'strict">11</span> '
        'l <span style="line-break: '
        'bogus">12</span> fim.</p>'
        '<p class="strict">m <span style="line-break: '
        'loose strict">13</span> '
        'n <span style="line-break: '
        'inherit">14</span> '
        'o <span style="line-break: '
        'unset">15</span> fim.</p>',
        ".strict { line-break: strict; }")
    first, second = book.chapters[0].blocks
    # Both settings, a keyword twice, ``auto``
    # beside another keyword, inherit/unset/revert,
    # a quoted or functional value, a
    # vendor-prefixed spelling, and an unknown value
    # state nothing (1-12 plain text).
    assert [shape for shape in shapes(first)
            if shape[0] == "EpubEmphasis"] == []
    # An unread value states nothing at all: the
    # enclosing strict setting stands through it
    # (13-15), as it does through the
    # ``inherit``/``unset`` that keep it.
    assert shapes(second) == [
        ("EpubEmphasis",
         "m 13 n 14 o 15 fim.",
         frozenset({"line-break:strict"}))]
    html = (_segments_html(first.segments)
            + _segments_html(second.segments))
    assert "var(" not in html and "url(" not in html
    assert "example.invalid" not in html
    assert "bogus" not in html
    assert "-webkit" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.strict { line-break: "
            "strict; }"
            "</style></head><body>"
            '<p>Um <span class="strict">1</span> e '
            '<span class="strict">a<span '
            'style="line-break: auto">b'
            "</span>c</span> e "
            '<span class="strict">d<span '
            'style="line-break: initial">e'
            "</span>f</span> e "
            '<span class="strict"><span '
            'style="line-break: loose">g</span></span> fim'
            '<p>Sem fechar <span class="strict">2 aberta'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    strict = frozenset({"line-break:strict"})
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", strict),
        ("EpubEmphasis", "a", strict),
        ("EpubEmphasis", "c", strict),
        ("EpubEmphasis", "d", strict),
        ("EpubEmphasis", "f", strict),
        ("EpubEmphasis", "g",
         frozenset({"line-break:loose"})),
    ]
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "2 aberta", strict)
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the setting: a hand-built
    # run can only ever produce the canonical
    # declaration, several stated settings get the
    # first usable one in sorted order, and a
    # multiple, hostile, or reset kind is never
    # emitted, while ``normal`` is emitted as
    # stated.
    assert _emphasized_html(
        "x", frozenset({"line-break:normal",
                        "evil"})) == (
        '<span style="line-break: '
        'normal">x</span>')
    assert _emphasized_html(
        "x", frozenset({"line-break:NORMAL"})) == (
        '<span style="line-break: '
        'normal">x</span>')
    assert _emphasized_html(
        "x", frozenset({"line-break:loose",
                        "line-break:normal"})) == (
        '<span style="line-break: '
        'loose">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"line-break:loose "
             "strict"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"line-break:strict strict"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"line-break:strict;}</style>"
             "<script>alert(1)</script>"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"line-break:auto"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"line-break:initial"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"line-break:inherit"})) == "x"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # The breaking, the spreading, the kerning, the
    # figures, and the small caps compose: each
    # longhand shows as its own fixed declaration.
    assert _emphasized_html(
        "x", frozenset({"small-caps",
                        "numeric:tabular-nums",
                        "kerning:none",
                        "text-justify:inter-character",
                        "line-break:strict"})) == (
        '<span style="line-break: strict">'
        '<span style="text-justify: inter-character">'
        '<span style="font-kerning: none">'
        '<span style="font-variant-numeric: '
        'tabular-nums">'
        '<span style="font-variant-caps: small-caps">'
        "x</span></span></span></span></span>")
