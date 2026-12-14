"""EPUB CSS font-variant-numeric: a table set in tabular
figures, a running text in oldstyle ones, flattened to
the usual figures. The reader now reads
``font-variant-numeric`` from inline styles and the
chapter's stylesheets under the same cascade as the
other stated presentation, reduced to one canonical
``numeric:<setting>`` entry (allowlisted figure,
spacing, and fraction keywords beside ``ordinal`` and
``slashed-zero``, at most one from each pair, in
canonical order however the book ordered them) and
shown as the one fixed ``font-variant-numeric``
declaration it names; ``normal`` switches an inherited
setting back to the usual figures, the
``font-variant`` shorthand states the caps and the
numeric setting together and resets the one it omits,
a conflicting, duplicated, or hostile value states
nothing while the numbers beside it still show, and
no CSS text reaches the page."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_inline_longhand_canonical_order():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Um <span style="font-variant-numeric: '
        'slashed-zero ordinal tabular-nums lining-nums '
        'diagonal-fractions">0123</span> e '
        '<span style="font-variant-numeric: '
        'stacked-fractions proportional-nums '
        'oldstyle-nums">4567</span> e '
        '<span style="font-variant-numeric: ordinal">1st'
        "</span> fim.</p>",
    ))]))
    block = book.chapters[0].blocks[0]
    # The numbers themselves are never rewritten; only
    # the showing is stated, in canonical order however
    # the book ordered the keywords.
    assert str(block) == "Um 0123 e 4567 e 1st fim."
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "0123",
         frozenset({"numeric:lining-nums tabular-nums "
                    "diagonal-fractions ordinal "
                    "slashed-zero"})),
        ("EpubEmphasis", "4567",
         frozenset({"numeric:oldstyle-nums "
                    "proportional-nums "
                    "stacked-fractions"})),
        ("EpubEmphasis", "1st",
         frozenset({"numeric:ordinal"})),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="font-variant-numeric: '
            "lining-nums tabular-nums diagonal-fractions "
            'ordinal slashed-zero">0123</span>') in html
    assert ('<span style="font-variant-numeric: '
            "oldstyle-nums proportional-nums "
            'stacked-fractions">4567</span>') in html


def test_stylesheet_container_links_cells_and_lists():
    book = linked(
        '<div class="tab"><p>Texto 111.</p></div>'
        '<p>Texto <a class="tab" href="cap1.xhtml">'
        "nota 222</a> fim.</p>"
        '<table class="tab"><tr class="old">'
        "<td>célula 333</td>"
        '<td><span class="line">célula 444</span></td>'
        "</tr></table>"
        '<ul><li><span class="tab">item 555</span></li>'
        "</ul>",
        ".tab { font-variant-numeric: tabular-nums; }"
        ".old { font-variant-numeric: oldstyle-nums; }"
        ".line { font-variant-numeric: lining-nums; }")
    block, linked_block, row, item = book.chapters[0].blocks
    # Stated on the container around the prose, the
    # setting is carried into the paragraph inside.
    assert ("EpubEmphasis", "Texto 111.",
            frozenset({"numeric:tabular-nums"})
            ) in shapes(block)
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota 222", frozenset({"numeric:tabular-nums"}))]
    # A setting stated on the row replaces the table's
    # for its cells; a nearer statement in a cell wins.
    first, second = row.cells
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula 333",
         frozenset({"numeric:oldstyle-nums"}))]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in second.segments] == [
        ("EpubEmphasis", "célula 444",
         frozenset({"numeric:lining-nums"}))]
    assert ("EpubEmphasis", "item 555",
            frozenset({"numeric:tabular-nums"})
            ) in shapes(item)


def test_cascade_specificity_and_important():
    book = linked(
        '<p>a <span class="x" '
        'style="font-variant-numeric: normal">1</span> '
        'b <span class="y" '
        'style="font-variant-numeric: normal">2</span> '
        'c <span class="y" style="font-variant-numeric: '
        'normal !important">3</span> '
        'd <span>4</span> e <span class="c">5</span> '
        'f <span class="c" id="i">6</span> '
        'g <span style="font-variant-numeric: '
        'tabular-nums; font-variant-numeric: bogus; '
        'font-variant-numeric: lining-nums">7</span> '
        'h <span style="font-variant-numeric: '
        'tabular-nums; '
        "background: url(https://example.invalid/x)\">8"
        "</span> fim.</p>",
        ".x { font-variant-numeric: tabular-nums; }"
        ".y { font-variant-numeric: tabular-nums "
        "!important; }"
        "span { font-variant-numeric: oldstyle-nums; }"
        ".c { font-variant-numeric: tabular-nums; }"
        "#i { font-variant-numeric: lining-nums; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1 usual figures);
    # sheet !important beats a normal inline (2);
    # inline !important beats everything (3 usual).
    # Specificity: element (4), class over element
    # (5), id over class (6). The last valid
    # declaration wins (7); the valid declaration
    # beside a hostile one counts (8).
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "2",
         frozenset({"numeric:tabular-nums"})),
        ("EpubEmphasis", "4",
         frozenset({"numeric:oldstyle-nums"})),
        ("EpubEmphasis", "5",
         frozenset({"numeric:tabular-nums"})),
        ("EpubEmphasis", "6",
         frozenset({"numeric:lining-nums"})),
        ("EpubEmphasis", "7",
         frozenset({"numeric:lining-nums"})),
        ("EpubEmphasis", "8",
         frozenset({"numeric:tabular-nums"})),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_normal_resets_replaces_and_restores():
    book = linked(
        '<p>a <span class="tab">1<span class="plain">2'
        "</span>3</span> b "
        '<span class="tab">'
        '<span style="font-variant-numeric: '
        'oldstyle-nums">4</span></span> c '
        '<span class="tab">'
        '<span style="font-variant: normal">5</span>'
        "</span> fim.</p>",
        ".tab { font-variant-numeric: tabular-nums; }"
        ".plain { font-variant-numeric: normal; }")
    block = book.chapters[0].blocks[0]
    # A stated normal — longhand (2) or shorthand
    # (5) — returns the numbers to the usual figures
    # inside the tabular passage, and the tabular
    # setting resumes after it (3); a stated oldstyle
    # (4) replaces the inherited tabular rather than
    # stacking with it.
    tabular = frozenset({"numeric:tabular-nums"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", tabular),
        ("EpubEmphasis", "3", tabular),
        ("EpubEmphasis", "4",
         frozenset({"numeric:oldstyle-nums"})),
    ]
    plain = "".join(text for kind, text, _e in shapes(block)
                    if kind == "str")
    assert "2" in plain and "5" in plain


def test_shorthand_joint_reset_semantics():
    book = linked(
        '<p>a <span style="font-variant: '
        'small-caps tabular-nums">1</span> '
        'b <span class="both">'
        '<span style="font-variant: small-caps">2</span>'
        "</span> "
        'c <span class="both">'
        '<span style="font-variant: tabular-nums">3'
        "</span></span> "
        'd <span style="font-variant: small-caps; '
        'font-variant-numeric: tabular-nums">4</span> '
        'e <span style="font-variant-numeric: '
        'tabular-nums; font-variant: small-caps">5</span> '
        'f <span style="font-variant-caps: '
        'all-small-caps; font-variant: tabular-nums">6'
        "</span> "
        'g <span style="font-variant: tabular-nums; '
        'font-variant-caps: small-caps">7</span> '
        'h <span class="sheet-a">8</span> '
        'i <span class="sheet-b">9</span> '
        'j <span style="font-variant: small-caps '
        'tabular-nums !important; '
        'font-variant-numeric: oldstyle-nums">10</span> '
        'k <span style="font-variant-numeric: '
        'oldstyle-nums !important; '
        'font-variant: small-caps tabular-nums">11</span> '
        'l <span class="sheet-important" '
        'style="font-variant-numeric: oldstyle-nums">12'
        "</span> "
        'm <span class="sheet-important" '
        'style="font-variant-numeric: '
        'oldstyle-nums !important">13</span> fim.</p>',
        ".both { font-variant: small-caps "
        "tabular-nums; }"
        ".sheet-a { font-variant-numeric: "
        "tabular-nums; font-variant: small-caps; }"
        ".sheet-b { font-variant: small-caps; "
        "font-variant-numeric: tabular-nums; }"
        ".sheet-important { font-variant: small-caps "
        "tabular-nums !important; }")
    block = book.chapters[0].blocks[0]
    # The shorthand states both longhands and resets
    # the one it omits: caps alone takes an enclosing
    # numeric setting away (2), figures alone take
    # enclosing small caps away (3). Declaration
    # order decides between a shorthand and a
    # longhand beside it, inline (4-7) and in a
    # stylesheet block alike (8, 9), and !important
    # holds per longhand: an important shorthand's
    # numeric component beats a later normal longhand
    # (10), an important longhand beats the shorthand
    # beside it (11), a sheet-important shorthand
    # beats a normal inline longhand (12), and an
    # inline-important longhand beats that shorthand's
    # numeric component while its caps component
    # stands (13).
    both = frozenset({"small-caps",
                      "numeric:tabular-nums"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", both),
        ("EpubEmphasis", "2",
         frozenset({"small-caps"})),
        ("EpubEmphasis", "3",
         frozenset({"numeric:tabular-nums"})),
        ("EpubEmphasis", "4", both),
        ("EpubEmphasis", "5",
         frozenset({"small-caps"})),
        ("EpubEmphasis", "6",
         frozenset({"numeric:tabular-nums"})),
        ("EpubEmphasis", "7", both),
        ("EpubEmphasis", "8",
         frozenset({"small-caps"})),
        ("EpubEmphasis", "9", both),
        ("EpubEmphasis", "10", both),
        ("EpubEmphasis", "11",
         frozenset({"small-caps",
                    "numeric:oldstyle-nums"})),
        ("EpubEmphasis", "12", both),
        ("EpubEmphasis", "13",
         frozenset({"small-caps",
                    "numeric:oldstyle-nums"})),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="font-variant-numeric: '
            "tabular-nums\">"
            '<span style="font-variant-caps: small-caps">'
            "1</span></span>") in html


def test_unread_values_state_nothing():
    book = linked(
        '<p>a <span style="font-variant-numeric: '
        'lining-nums oldstyle-nums">1</span> '
        'b <span style="font-variant-numeric: '
        'proportional-nums tabular-nums">2</span> '
        'c <span style="font-variant-numeric: '
        'diagonal-fractions stacked-fractions">3</span> '
        'd <span style="font-variant-numeric: '
        'tabular-nums tabular-nums">4</span> '
        'e <span style="font-variant-numeric: '
        'normal tabular-nums">5</span> '
        'f <span style="font-variant-numeric: '
        'inherit">6</span> '
        'g <span style="font-variant-numeric: '
        'unset">7</span> '
        'h <span style="font-variant-numeric: '
        'var(--evil)">8</span> '
        'i <span style="font-variant-numeric: '
        'url(https://example.invalid/x)">9</span> '
        'j <span style="font-variant-numeric: '
        'bogus">10</span> fim.</p>'
        '<p class="both">k <span style="font-variant: '
        'small-caps petite-caps">11</span> '
        'l <span style="font-variant: '
        'tabular-nums super">12</span> '
        'm <span style="font-variant: none">13</span> '
        'n <span style="font-variant: '
        'lining-nums oldstyle-nums">14</span> '
        'o <span style="font-variant-numeric: '
        'ordinal ordinal">15</span> fim.</p>',
        ".both { font-variant: small-caps "
        "tabular-nums; }")
    first, second = book.chapters[0].blocks
    # Both halves of a pair, a keyword twice, normal
    # beside another keyword, inherit/unset, and a
    # functional or unknown value state nothing
    # (1-10 plain text).
    assert [shape for shape in shapes(first)
            if shape[0] == "EpubEmphasis"] == []
    # An unread shorthand states nothing at all: the
    # enclosing small caps and tabular figures stand
    # through it (11, 14, 15), as they do through
    # an unread longhand. ``font-variant: none`` (13)
    # is read now that ligatures are: it states every
    # ligature off with the caps and the numeric
    # setting reset to ``normal``, as CSS states it,
    # and ``tabular-nums super`` (12) is read now
    # that position is: tabular figures in
    # superscript forms, the caps reset.
    both = frozenset({"small-caps",
                      "numeric:tabular-nums"})
    assert shapes(second) == [
        ("EpubEmphasis", "k 11 l", both),
        ("str", " ", frozenset()),
        ("EpubEmphasis", "12",
         frozenset({"numeric:tabular-nums",
                    "variant-position:super"})),
        ("str", " ", frozenset()),
        ("EpubEmphasis", "m", both),
        ("str", " ", frozenset()),
        ("EpubEmphasis", "13",
         frozenset({"ligatures:none"})),
        ("str", " ", frozenset()),
        ("EpubEmphasis", "n 14 o 15 fim.", both)]
    html = (_segments_html(first.segments)
            + _segments_html(second.segments))
    assert "petite-caps" not in html
    assert "var(" not in html and "url(" not in html
    assert "example.invalid" not in html
    assert "bogus" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.tab { font-variant-numeric: "
            "tabular-nums; }"
            "</style></head><body>"
            '<p>Um <span class="tab">111</span> e '
            '<span class="tab">a<span '
            'style="font-variant-numeric: normal">b'
            "</span>c</span> fim"
            '<p>Sem fechar <span class="tab">222 aberta'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    tabular = frozenset({"numeric:tabular-nums"})
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "111", tabular),
        ("EpubEmphasis", "a", tabular),
        ("EpubEmphasis", "c", tabular),
    ]
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "222 aberta", tabular)
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the setting: a hand-built
    # run can only ever produce the canonical
    # declaration, several stated settings get the
    # first usable one in sorted order, and a
    # conflicting, duplicated, hostile, or reset kind
    # is never emitted.
    assert _emphasized_html(
        "x", frozenset({"numeric:tabular-nums",
                        "evil"})) == (
        '<span style="font-variant-numeric: '
        'tabular-nums">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"numeric:tabular-nums lining-nums"})) == (
        '<span style="font-variant-numeric: '
        'lining-nums tabular-nums">x</span>')
    assert _emphasized_html(
        "x", frozenset({"numeric:tabular-nums",
                        "numeric:lining-nums"})) == (
        '<span style="font-variant-numeric: '
        'lining-nums">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"numeric:lining-nums oldstyle-nums"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"numeric:tabular-nums tabular-nums"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"numeric:tabular-nums;}</style>"
             "<script>alert(1)</script>"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"numeric:normal"})) == "x"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # The figures and the small caps compose: each
    # longhand shows as its own fixed declaration.
    assert _emphasized_html(
        "x", frozenset({"small-caps",
                        "numeric:tabular-nums"})) == (
        '<span style="font-variant-numeric: '
        'tabular-nums">'
        '<span style="font-variant-caps: small-caps">'
        "x</span></span>")
