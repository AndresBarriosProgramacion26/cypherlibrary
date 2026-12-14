"""EPUB CSS font-variant-position: a footnote marker
or formula index set with the font's own subscript
or superscript forms, flattened onto the baseline.
The reader now reads ``font-variant-position`` from
inline styles and the chapter's stylesheets under
the same cascade as the other stated presentation,
reduced to one canonical
``variant-position:<position>`` entry (only ``sub``
or ``super``) and shown as the one fixed
``font-variant-position`` declaration it names;
``normal`` switches an inherited position back to
the usual baseline, the ``font-variant`` shorthand
states the caps, the numeric setting, the ligature
setting, and the position together and resets the
ones it omits, a multiple or hostile value states
nothing while the words beside it still show, and
no CSS text reaches the page."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_inline_longhand():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>H<span style="font-variant-position: sub">'
        "2</span>O e x"
        '<span style="font-variant-position: super">2'
        "</span> e nota"
        '<span style="font-variant-position: SUPER">1'
        "</span> fim.</p>",
    ))]))
    block = book.chapters[0].blocks[0]
    # The words themselves are never rewritten; only
    # the showing is stated, lowercase however the
    # book stated it.
    assert str(block) == "H2O e x2 e nota1 fim."
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "2",
         frozenset({"variant-position:sub"})),
        ("EpubEmphasis", "2",
         frozenset({"variant-position:super"})),
        ("EpubEmphasis", "1",
         frozenset({"variant-position:super"})),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="font-variant-position: '
            'sub">2</span>') in html
    assert ('<span style="font-variant-position: '
            'super">1</span>') in html


def test_stylesheet_container_links_cells_and_lists():
    book = linked(
        '<div class="sup"><p>Texto nota.</p></div>'
        '<p>Texto <a class="sup" href="cap1.xhtml">'
        "nota 1</a> fim.</p>"
        '<table class="sup"><tr class="sub">'
        "<td>célula 2</td>"
        '<td><span class="sup">célula 3</span></td>'
        "</tr></table>"
        '<ul><li><span class="sub">item 2</span></li>'
        "</ul>",
        ".sup { font-variant-position: super; }"
        ".sub { font-variant-position: sub; }")
    block, linked_block, row, item = book.chapters[0].blocks
    # Stated on the container around the prose, the
    # position is carried into the paragraph inside.
    assert ("EpubEmphasis", "Texto nota.",
            frozenset({"variant-position:super"})
            ) in shapes(block)
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota 1",
         frozenset({"variant-position:super"}))]
    # A position stated on the row replaces the
    # table's for its cells; a nearer statement in a
    # cell wins.
    first, second = row.cells
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula 2",
         frozenset({"variant-position:sub"}))]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in second.segments] == [
        ("EpubEmphasis", "célula 3",
         frozenset({"variant-position:super"}))]
    assert ("EpubEmphasis", "item 2",
            frozenset({"variant-position:sub"})
            ) in shapes(item)


def test_cascade_specificity_and_important():
    book = linked(
        '<p>a <span class="x" '
        'style="font-variant-position: normal">1</span> '
        'b <span class="y" '
        'style="font-variant-position: normal">2</span> '
        'c <span class="y" style="font-variant-position: '
        'normal !important">3</span> '
        'd <span>4</span> e <span class="c">5</span> '
        'f <span class="c" id="i">6</span> '
        'g <span style="font-variant-position: super; '
        'font-variant-position: bogus; '
        'font-variant-position: sub">7</span> '
        'h <span style="font-variant-position: super; '
        "background: url(https://example.invalid/x)\">8"
        "</span> fim.</p>",
        ".x { font-variant-position: super; }"
        ".y { font-variant-position: super !important; }"
        "span { font-variant-position: sub; }"
        ".c { font-variant-position: super; }"
        "#i { font-variant-position: sub; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1 baseline);
    # sheet !important beats a normal inline (2);
    # inline !important beats everything (3 baseline).
    # Specificity: element (4), class over element
    # (5), id over class (6). The last valid
    # declaration wins (7); the valid declaration
    # beside a hostile one counts (8).
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "2",
         frozenset({"variant-position:super"})),
        ("EpubEmphasis", "4",
         frozenset({"variant-position:sub"})),
        ("EpubEmphasis", "5",
         frozenset({"variant-position:super"})),
        ("EpubEmphasis", "6",
         frozenset({"variant-position:sub"})),
        ("EpubEmphasis", "7",
         frozenset({"variant-position:sub"})),
        ("EpubEmphasis", "8",
         frozenset({"variant-position:super"})),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_normal_reset_replace_and_restore():
    book = linked(
        '<p>a <span class="sup">1<span class="plain">2'
        "</span>3</span> b "
        '<span class="sup">'
        '<span style="font-variant-position: sub">4'
        "</span></span> c "
        '<span class="sup">'
        '<span style="font-variant: normal">5</span>'
        "</span> d "
        '<span class="sup">'
        '<span style="font-variant: none">6</span>'
        "</span> fim.</p>",
        ".sup { font-variant-position: super; }"
        ".plain { font-variant-position: normal; }")
    block = book.chapters[0].blocks[0]
    # A stated normal — longhand (2) or shorthand
    # (5) — returns the words to the usual baseline
    # inside the superscript passage, and the
    # enclosing position resumes after it (3); a
    # stated sub (4) replaces the inherited position
    # rather than stacking with it, and a shorthand
    # ``none`` (6) resets the position with the caps
    # and figures while switching every ligature
    # off.
    sup = frozenset({"variant-position:super"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", sup),
        ("EpubEmphasis", "3", sup),
        ("EpubEmphasis", "4",
         frozenset({"variant-position:sub"})),
        ("EpubEmphasis", "6",
         frozenset({"ligatures:none"})),
    ]
    plain = "".join(text for kind, text, _e in shapes(block)
                    if kind == "str")
    assert "2" in plain and "5" in plain


def test_shorthand_joint_reset_semantics():
    book = linked(
        '<p>a <span style="font-variant: '
        'small-caps tabular-nums '
        'no-common-ligatures super">1</span> '
        'b <span class="all">'
        '<span style="font-variant: small-caps">2</span>'
        "</span> "
        'c <span class="all">'
        '<span style="font-variant: tabular-nums">3'
        "</span></span> "
        'd <span class="all">'
        '<span style="font-variant: '
        'no-common-ligatures">4</span></span> '
        'e <span class="all">'
        '<span style="font-variant: sub">5</span>'
        "</span> "
        'f <span style="font-variant: small-caps; '
        'font-variant-position: super">6</span> '
        'g <span style="font-variant-position: super; '
        'font-variant: small-caps">7</span> '
        'h <span style="font-variant: super; '
        'font-variant-caps: small-caps">8</span> '
        'i <span style="font-variant-caps: small-caps; '
        'font-variant: super">9</span> '
        'j <span class="sheet-a">10</span> '
        'k <span class="sheet-b">11</span> '
        'l <span style="font-variant: small-caps '
        'tabular-nums no-common-ligatures super '
        '!important; '
        'font-variant-position: sub">12</span> '
        'm <span style="font-variant-position: sub '
        '!important; '
        'font-variant: small-caps tabular-nums '
        'no-common-ligatures super">13</span> '
        'n <span class="sheet-important" '
        'style="font-variant-position: sub">14</span> '
        'o <span class="sheet-important" '
        'style="font-variant-position: sub !important">'
        "15</span> fim.</p>",
        ".all { font-variant: small-caps "
        "tabular-nums no-common-ligatures super; }"
        ".sheet-a { font-variant-position: sub; "
        "font-variant: small-caps; }"
        ".sheet-b { font-variant: small-caps; "
        "font-variant-position: sub; }"
        ".sheet-important { font-variant: small-caps "
        "tabular-nums no-common-ligatures super "
        "!important; }")
    block = book.chapters[0].blocks[0]
    # The shorthand states all four longhands and
    # resets the ones it omits: caps alone takes an
    # enclosing numeric, ligature, and position
    # setting away (2), figures alone take enclosing
    # small caps, ligatures, and position away (3),
    # ligatures alone take enclosing small caps,
    # figures, and position away (4), and a position
    # alone takes the other three away (5).
    # Declaration order decides between a shorthand
    # and a longhand beside it, inline (6-9) and in a
    # stylesheet block alike (10, 11), and !important
    # holds per longhand: an important shorthand's
    # position component beats a later normal
    # longhand (12), an important longhand beats the
    # shorthand beside it (13), a sheet-important
    # shorthand beats a normal inline longhand (14),
    # and an inline-important longhand beats that
    # shorthand's position component while its caps,
    # numeric, and ligature components stand (15).
    all_four = frozenset(
        {"small-caps", "numeric:tabular-nums",
         "ligatures:no-common-ligatures",
         "variant-position:super"})
    caps = frozenset({"small-caps"})
    caps_pos = frozenset(
        {"small-caps", "variant-position:super"})
    sub = frozenset(
        {"small-caps", "numeric:tabular-nums",
         "ligatures:no-common-ligatures",
         "variant-position:sub"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", all_four),
        ("EpubEmphasis", "2", caps),
        ("EpubEmphasis", "3",
         frozenset({"numeric:tabular-nums"})),
        ("EpubEmphasis", "4",
         frozenset({"ligatures:no-common-ligatures"})),
        ("EpubEmphasis", "5",
         frozenset({"variant-position:sub"})),
        ("EpubEmphasis", "6", caps_pos),
        ("EpubEmphasis", "7", caps),
        ("EpubEmphasis", "8", caps_pos),
        ("EpubEmphasis", "9",
         frozenset({"variant-position:super"})),
        ("EpubEmphasis", "10", caps),
        ("EpubEmphasis", "11",
         frozenset({"small-caps",
                    "variant-position:sub"})),
        ("EpubEmphasis", "12", all_four),
        ("EpubEmphasis", "13", sub),
        ("EpubEmphasis", "14", all_four),
        ("EpubEmphasis", "15", sub),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="font-variant-position: '
            "super\">"
            '<span style="font-variant-ligatures: '
            "no-common-ligatures\">"
            '<span style="font-variant-numeric: '
            "tabular-nums\">"
            '<span style="font-variant-caps: small-caps">'
            "1</span></span></span></span>") in html


def test_unread_values_state_nothing():
    book = linked(
        '<p>a <span style="font-variant-position: '
        'sub super">1</span> '
        'b <span style="font-variant-position: '
        'super super">2</span> '
        'c <span style="font-variant-position: '
        'normal super">3</span> '
        'd <span style="font-variant-position: '
        'inherit">4</span> '
        'e <span style="font-variant-position: '
        'unset">5</span> '
        'f <span style="font-variant-position: '
        'initial">6</span> '
        'g <span style="font-variant-position: '
        'var(--evil)">7</span> '
        'h <span style="font-variant-position: '
        'calc(1)">8</span> '
        'i <span style="font-variant-position: '
        'url(https://example.invalid/x)">9</span> '
        'j <span style="font-variant-position: '
        'bogus">10</span> fim.</p>'
        '<p class="all">k <span style="font-variant: '
        'small-caps petite-caps">11</span> '
        'l <span style="font-variant: '
        'sub super">12</span> '
        'm <span style="font-variant: '
        'none super">13</span> '
        'n <span style="font-variant: '
        'normal super">14</span> '
        'o <span style="font-variant: '
        'super super">15</span> '
        'p <span style="font-variant-position: '
        'super super">16</span> fim.</p>',
        ".all { font-variant: small-caps "
        "tabular-nums no-common-ligatures super; }")
    first, second = book.chapters[0].blocks
    # Both positions, a keyword twice, normal beside
    # another keyword, inherit/unset/initial, and a
    # functional or unknown value state nothing
    # (1-10 plain text).
    assert [shape for shape in shapes(first)
            if shape[0] == "EpubEmphasis"] == []
    # An unread shorthand states nothing at all: the
    # enclosing small caps, tabular figures, ligature
    # setting, and position stand through it
    # (11-16), as they do through an unread longhand.
    assert shapes(second) == [
        ("EpubEmphasis",
         "k 11 l 12 m 13 n 14 o 15 p 16 fim.",
         frozenset({"small-caps",
                    "numeric:tabular-nums",
                    "ligatures:no-common-ligatures",
                    "variant-position:super"}))]
    html = (_segments_html(first.segments)
            + _segments_html(second.segments))
    assert "petite-caps" not in html
    assert "var(" not in html and "url(" not in html
    assert "example.invalid" not in html
    assert "bogus" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.sup { font-variant-position: "
            "super; }"
            "</style></head><body>"
            '<p>Um <span class="sup">1</span> e '
            '<span class="sup">a<span '
            'style="font-variant-position: normal">b'
            "</span>c</span> e "
            '<span class="sup"><span '
            'style="font-variant: sub">d</span></span> fim'
            '<p>Sem fechar <span class="sup">2 aberta'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    sup = frozenset({"variant-position:super"})
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", sup),
        ("EpubEmphasis", "a", sup),
        ("EpubEmphasis", "c", sup),
        ("EpubEmphasis", "d",
         frozenset({"variant-position:sub"})),
    ]
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "2 aberta", sup)
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the position: a hand-built
    # run can only ever produce the canonical
    # declaration, several stated positions get the
    # first usable one in sorted order, and a
    # multiple, hostile, or reset kind is never
    # emitted.
    assert _emphasized_html(
        "x", frozenset({"variant-position:super",
                        "evil"})) == (
        '<span style="font-variant-position: '
        'super">x</span>')
    assert _emphasized_html(
        "x", frozenset({"variant-position:SUPER"})) == (
        '<span style="font-variant-position: '
        'super">x</span>')
    assert _emphasized_html(
        "x", frozenset({"variant-position:super",
                        "variant-position:sub"})) == (
        '<span style="font-variant-position: '
        'sub">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"variant-position:sub super"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"variant-position:super super"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"variant-position:super;}</style>"
             "<script>alert(1)</script>"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"variant-position:normal"})) == "x"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # The position, the ligatures, the figures, and
    # the small caps compose: each longhand shows as
    # its own fixed declaration.
    assert _emphasized_html(
        "x", frozenset({"small-caps",
                        "numeric:tabular-nums",
                        "ligatures:no-common-ligatures",
                        "variant-position:super"})) == (
        '<span style="font-variant-position: super">'
        '<span style="font-variant-ligatures: '
        'no-common-ligatures">'
        '<span style="font-variant-numeric: '
        'tabular-nums">'
        '<span style="font-variant-caps: small-caps">'
        "x</span></span></span></span>")
