"""EPUB CSS font-kerning: the font's own
letter-pair spacing stated on or off, flattened
to the usual setting. The reader now reads
``font-kerning`` from inline styles and the
chapter's stylesheets under the same cascade as
the other stated presentation, reduced to one
canonical ``kerning:<setting>`` entry (only
``normal`` or ``none``) and shown as the one
fixed ``font-kerning`` declaration it names;
``auto`` switches an inherited setting back to
the usual one, kerning is no part of the
``font-variant`` shorthand so that shorthand
neither states nor resets it, the ``font``
shorthand is not read at all so its resetting
of kerning is not modelled, a multiple or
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
        '<p>AV <span style="font-kerning: normal">'
        "AV</span> e "
        '<span style="font-kerning: none">AV</span> e '
        '<span style="font-kerning: NONE">AV</span> e '
        '<span style="font-kerning: auto">AV</span> fim.</p>',
    ))]))
    block = book.chapters[0].blocks[0]
    # The words themselves are never rewritten; only
    # the showing is stated, lowercase however the
    # book stated it, and a stated ``auto`` on its
    # own is the usual setting and rides as no word.
    assert str(block) == "AV AV e AV e AV e AV fim."
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "AV",
         frozenset({"kerning:normal"})),
        ("EpubEmphasis", "AV",
         frozenset({"kerning:none"})),
        ("EpubEmphasis", "AV",
         frozenset({"kerning:none"})),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="font-kerning: '
            'normal">AV</span>') in html
    assert ('<span style="font-kerning: '
            'none">AV</span>') in html


def test_stylesheet_container_links_cells_and_lists():
    book = linked(
        '<div class="off"><p>Texto AV.</p></div>'
        '<p>Texto <a class="on" href="cap1.xhtml">'
        "nota AV</a> fim.</p>"
        '<table class="on"><tr class="off">'
        "<td>célula AV</td>"
        '<td><span class="on">célula AV</span></td>'
        "</tr></table>"
        '<ul><li><span class="off">item AV</span></li>'
        "</ul>",
        ".on { font-kerning: normal; }"
        ".off { font-kerning: none; }")
    block, linked_block, row, item = book.chapters[0].blocks
    # Stated on the container around the prose, the
    # setting is carried into the paragraph inside.
    assert ("EpubEmphasis", "Texto AV.",
            frozenset({"kerning:none"})
            ) in shapes(block)
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota AV",
         frozenset({"kerning:normal"}))]
    # A setting stated on the row replaces the
    # table's for its cells; a nearer statement in a
    # cell wins.
    first, second = row.cells
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula AV",
         frozenset({"kerning:none"}))]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in second.segments] == [
        ("EpubEmphasis", "célula AV",
         frozenset({"kerning:normal"}))]
    assert ("EpubEmphasis", "item AV",
            frozenset({"kerning:none"})
            ) in shapes(item)


def test_cascade_specificity_and_important():
    book = linked(
        '<p>a <span class="x" '
        'style="font-kerning: auto">1</span> '
        'b <span class="y" '
        'style="font-kerning: auto">2</span> '
        'c <span class="y" style="font-kerning: '
        'auto !important">3</span> '
        'd <span>4</span> e <span class="c">5</span> '
        'f <span class="c" id="i">6</span> '
        'g <span style="font-kerning: normal; '
        'font-kerning: bogus; '
        'font-kerning: none">7</span> '
        'h <span style="font-kerning: none; '
        "background: url(https://example.invalid/x)\">8"
        "</span> fim.</p>",
        ".x { font-kerning: none; }"
        ".y { font-kerning: none !important; }"
        "span { font-kerning: normal; }"
        ".c { font-kerning: none; }"
        "#i { font-kerning: normal; }")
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
         frozenset({"kerning:none"})),
        ("EpubEmphasis", "4",
         frozenset({"kerning:normal"})),
        ("EpubEmphasis", "5",
         frozenset({"kerning:none"})),
        ("EpubEmphasis", "6",
         frozenset({"kerning:normal"})),
        ("EpubEmphasis", "7",
         frozenset({"kerning:none"})),
        ("EpubEmphasis", "8",
         frozenset({"kerning:none"})),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_auto_reset_replace_restore_and_shorthands():
    book = linked(
        '<p>a <span class="off">1<span class="plain">2'
        "</span>3</span> b "
        '<span class="off">'
        '<span style="font-kerning: normal">4'
        "</span></span> c "
        '<span class="off">'
        '<span style="font-variant: small-caps">5</span>'
        "</span> d "
        '<span class="off">'
        '<span style="font: italic 1em serif">6</span>'
        "</span> fim.</p>",
        ".off { font-kerning: none; }"
        ".plain { font-kerning: auto; }")
    block = book.chapters[0].blocks[0]
    # A stated ``auto`` (2) returns the words to the
    # usual setting inside the kerning-off passage,
    # and the enclosing setting resumes after it
    # (3); a stated ``normal`` (4) replaces the
    # inherited setting rather than stacking with
    # it. Kerning is no part of the ``font-variant``
    # shorthand, so that shorthand (5) states its
    # caps and leaves the enclosing kerning alone;
    # the ``font`` shorthand (6) is not read at all,
    # so its resetting of kerning is not modelled
    # and the enclosing setting stands through it.
    off = frozenset({"kerning:none"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", off),
        ("EpubEmphasis", "3", off),
        ("EpubEmphasis", "4",
         frozenset({"kerning:normal"})),
        ("EpubEmphasis", "5",
         frozenset({"small-caps", "kerning:none"})),
        ("EpubEmphasis", "6", off),
    ]
    plain = "".join(text for kind, text, _e in shapes(block)
                    if kind == "str")
    assert "2" in plain


def test_composes_with_font_variant():
    book = linked(
        '<p>a <span style="font-variant: '
        'small-caps tabular-nums; '
        'font-kerning: none">1</span> '
        'b <span style="font-kerning: none; '
        'font-variant: small-caps tabular-nums">2</span>'
        " fim.</p>",
        "")
    block = book.chapters[0].blocks[0]
    # Declaration order between the shorthand and
    # the kerning longhand decides nothing: the
    # shorthand resets only its own six longhands,
    # so the caps, the figures, and the kerning
    # compose either way round.
    stated = frozenset({"small-caps",
                        "numeric:tabular-nums",
                        "kerning:none"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", stated),
        ("EpubEmphasis", "2", stated),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="font-kerning: none">'
            '<span style="font-variant-numeric: '
            "tabular-nums\">"
            '<span style="font-variant-caps: small-caps">'
            "1</span></span></span>") in html


def test_unread_values_state_nothing():
    book = linked(
        '<p>a <span style="font-kerning: '
        'normal none">1</span> '
        'b <span style="font-kerning: '
        'none none">2</span> '
        'c <span style="font-kerning: '
        'auto none">3</span> '
        'd <span style="font-kerning: '
        'inherit">4</span> '
        'e <span style="font-kerning: '
        'unset">5</span> '
        'f <span style="font-kerning: '
        'initial">6</span> '
        'g <span style="font-kerning: '
        'revert">7</span> '
        'h <span style="font-kerning: '
        'var(--evil)">8</span> '
        'i <span style="font-kerning: '
        'calc(1)">9</span> '
        'j <span style="font-kerning: '
        'url(https://example.invalid/x)">10</span> '
        "k <span style=\"font-kerning: 'none'\">11</span> "
        'l <span style="-webkit-font-kerning: '
        'none">12</span> '
        'm <span style="font-kerning: '
        'bogus">13</span> fim.</p>'
        '<p class="off">n <span style="font-kerning: '
        'normal none">14</span> '
        'o <span style="font-kerning: '
        'inherit">15</span> fim.</p>',
        ".off { font-kerning: none; }")
    first, second = book.chapters[0].blocks
    # Both settings, a keyword twice, ``auto``
    # beside another keyword, inherit/unset/
    # initial/revert, a quoted or functional value,
    # a vendor-prefixed spelling, and an unknown
    # value state nothing (1-13 plain text).
    assert [shape for shape in shapes(first)
            if shape[0] == "EpubEmphasis"] == []
    # An unread value states nothing at all: the
    # enclosing kerning-off setting stands through
    # it (14, 15).
    assert shapes(second) == [
        ("EpubEmphasis",
         "n 14 o 15 fim.",
         frozenset({"kerning:none"}))]
    html = (_segments_html(first.segments)
            + _segments_html(second.segments))
    assert "var(" not in html and "url(" not in html
    assert "example.invalid" not in html
    assert "bogus" not in html
    assert "-webkit" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.off { font-kerning: "
            "none; }"
            "</style></head><body>"
            '<p>Um <span class="off">1</span> e '
            '<span class="off">a<span '
            'style="font-kerning: auto">b'
            "</span>c</span> e "
            '<span class="off"><span '
            'style="font-kerning: normal">d</span></span> fim'
            '<p>Sem fechar <span class="off">2 aberta'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    off = frozenset({"kerning:none"})
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", off),
        ("EpubEmphasis", "a", off),
        ("EpubEmphasis", "c", off),
        ("EpubEmphasis", "d",
         frozenset({"kerning:normal"})),
    ]
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "2 aberta", off)
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the setting: a hand-built
    # run can only ever produce the canonical
    # declaration, several stated settings get the
    # first usable one in sorted order, and a
    # multiple, hostile, or reset kind is never
    # emitted, while ``none`` is emitted as stated.
    assert _emphasized_html(
        "x", frozenset({"kerning:none",
                        "evil"})) == (
        '<span style="font-kerning: '
        'none">x</span>')
    assert _emphasized_html(
        "x", frozenset({"kerning:NONE"})) == (
        '<span style="font-kerning: '
        'none">x</span>')
    assert _emphasized_html(
        "x", frozenset({"kerning:normal",
                        "kerning:none"})) == (
        '<span style="font-kerning: '
        'none">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"kerning:normal none"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"kerning:none none"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"kerning:none;}</style>"
             "<script>alert(1)</script>"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"kerning:auto"})) == "x"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # The kerning, the figures, and the small caps
    # compose: each longhand shows as its own fixed
    # declaration.
    assert _emphasized_html(
        "x", frozenset({"small-caps",
                        "numeric:tabular-nums",
                        "kerning:none"})) == (
        '<span style="font-kerning: none">'
        '<span style="font-variant-numeric: '
        'tabular-nums">'
        '<span style="font-variant-caps: small-caps">'
        "x</span></span></span>")
