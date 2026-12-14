"""EPUB CSS font-variant-east-asian: the East Asian
glyph forms a book states — a JIS or
simplified/traditional variant, full or
proportional width, ruby forms — flattened to the
usual forms. The reader now reads
``font-variant-east-asian`` from inline styles and
the chapter's stylesheets under the same cascade
as the other stated presentation, reduced to one
canonical ``east-asian:<setting>`` entry (at most
one variant and one width beside ``ruby``, in
variant, width, ruby order) and shown as the one
fixed ``font-variant-east-asian`` declaration it
names; ``normal`` switches an inherited setting
back to the usual forms, the ``font-variant``
shorthand states the caps, the numeric setting,
the ligature setting, the position, and the
east-asian setting together and resets the ones
it omits, a conflicting, duplicated, or hostile
value states nothing while the words beside it
still show, and no CSS text reaches the page."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_inline_longhand():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Texto <span style="font-variant-east-asian: '
        'ruby full-width traditional">漢字</span> e '
        '<span style="font-variant-east-asian: jis90">'
        "字</span> e "
        '<span style="font-variant-east-asian: '
        'SIMPLIFIED proportional-width">字</span> fim.</p>',
    ))]))
    block = book.chapters[0].blocks[0]
    # The words themselves are never rewritten; only
    # the showing is stated, in canonical variant,
    # width, ruby order however the book ordered
    # them, lowercase however the book stated it.
    assert str(block) == "Texto 漢字 e 字 e 字 fim."
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "漢字",
         frozenset(
             {"east-asian:traditional full-width ruby"})),
        ("EpubEmphasis", "字",
         frozenset({"east-asian:jis90"})),
        ("EpubEmphasis", "字",
         frozenset(
             {"east-asian:simplified proportional-width"})),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="font-variant-east-asian: '
            'traditional full-width ruby">漢字</span>') in html
    assert ('<span style="font-variant-east-asian: '
            'jis90">字</span>') in html


def test_stylesheet_container_links_cells_and_lists():
    book = linked(
        '<div class="trad"><p>Texto 漢字.</p></div>'
        '<p>Texto <a class="jis" href="cap1.xhtml">'
        "字 1</a> fim.</p>"
        '<table class="trad"><tr class="jis">'
        "<td>célula 2</td>"
        '<td><span class="ruby">célula 3</span></td>'
        "</tr></table>"
        '<ul><li><span class="prop">item 2</span></li>'
        "</ul>",
        ".trad { font-variant-east-asian: "
        "traditional full-width; }"
        ".jis { font-variant-east-asian: jis04; }"
        ".ruby { font-variant-east-asian: ruby; }"
        ".prop { font-variant-east-asian: "
        "proportional-width; }")
    block, linked_block, row, item = book.chapters[0].blocks
    # Stated on the container around the prose, the
    # setting is carried into the paragraph inside.
    assert ("EpubEmphasis", "Texto 漢字.",
            frozenset(
                {"east-asian:traditional full-width"})
            ) in shapes(block)
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("字 1", frozenset({"east-asian:jis04"}))]
    # A setting stated on the row replaces the
    # table's for its cells; a nearer statement in a
    # cell wins.
    first, second = row.cells
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula 2",
         frozenset({"east-asian:jis04"}))]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in second.segments] == [
        ("EpubEmphasis", "célula 3",
         frozenset({"east-asian:ruby"}))]
    assert ("EpubEmphasis", "item 2",
            frozenset({"east-asian:proportional-width"})
            ) in shapes(item)


def test_cascade_specificity_and_important():
    book = linked(
        '<p>a <span class="x" '
        'style="font-variant-east-asian: normal">1</span> '
        'b <span class="y" '
        'style="font-variant-east-asian: normal">2</span> '
        'c <span class="y" style="font-variant-east-asian: '
        'normal !important">3</span> '
        'd <span>4</span> e <span class="c">5</span> '
        'f <span class="c" id="i">6</span> '
        'g <span style="font-variant-east-asian: jis78; '
        'font-variant-east-asian: bogus; '
        'font-variant-east-asian: jis83">7</span> '
        'h <span style="font-variant-east-asian: '
        "traditional; "
        "background: url(https://example.invalid/x)\">8"
        "</span> fim.</p>",
        ".x { font-variant-east-asian: traditional; }"
        ".y { font-variant-east-asian: jis90 !important; }"
        "span { font-variant-east-asian: simplified; }"
        ".c { font-variant-east-asian: traditional; }"
        "#i { font-variant-east-asian: jis04; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1 usual forms);
    # sheet !important beats a normal inline (2);
    # inline !important beats everything (3 usual
    # forms). Specificity: element (4), class over
    # element (5), id over class (6). The last valid
    # declaration wins (7); the valid declaration
    # beside a hostile one counts (8).
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "2",
         frozenset({"east-asian:jis90"})),
        ("EpubEmphasis", "4",
         frozenset({"east-asian:simplified"})),
        ("EpubEmphasis", "5",
         frozenset({"east-asian:traditional"})),
        ("EpubEmphasis", "6",
         frozenset({"east-asian:jis04"})),
        ("EpubEmphasis", "7",
         frozenset({"east-asian:jis83"})),
        ("EpubEmphasis", "8",
         frozenset({"east-asian:traditional"})),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_normal_reset_replace_and_restore():
    book = linked(
        '<p>a <span class="trad">1<span class="plain">2'
        "</span>3</span> b "
        '<span class="trad">'
        '<span style="font-variant-east-asian: jis90">4'
        "</span></span> c "
        '<span class="trad">'
        '<span style="font-variant: normal">5</span>'
        "</span> d "
        '<span class="trad">'
        '<span style="font-variant: none">6</span>'
        "</span> fim.</p>",
        ".trad { font-variant-east-asian: "
        "traditional full-width; }"
        ".plain { font-variant-east-asian: normal; }")
    block = book.chapters[0].blocks[0]
    # A stated normal — longhand (2) or shorthand
    # (5) — returns the words to the usual forms
    # inside the traditional passage, and the
    # enclosing setting resumes after it (3); a
    # stated jis90 (4) replaces the inherited
    # setting rather than stacking with it, and a
    # shorthand ``none`` (6) resets the east-asian
    # setting with the caps, figures, and position
    # while switching every ligature off.
    trad = frozenset({"east-asian:traditional full-width"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", trad),
        ("EpubEmphasis", "3", trad),
        ("EpubEmphasis", "4",
         frozenset({"east-asian:jis90"})),
        ("EpubEmphasis", "6",
         frozenset({"ligatures:none"})),
    ]
    plain = "".join(text for kind, text, _e in shapes(block)
                    if kind == "str")
    assert "2" in plain and "5" in plain


def test_shorthand_joint_reset_semantics():
    book = linked(
        '<p>a <span style="font-variant: '
        'ruby traditional small-caps tabular-nums '
        'no-common-ligatures super full-width">1</span> '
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
        '<span style="font-variant: super">5</span>'
        "</span> "
        'f <span class="all">'
        '<span style="font-variant: jis90">6</span>'
        "</span> "
        'g <span style="font-variant: small-caps; '
        'font-variant-east-asian: jis90">7</span> '
        'h <span style="font-variant-east-asian: jis90; '
        'font-variant: small-caps">8</span> '
        'i <span style="font-variant: jis90; '
        'font-variant-caps: small-caps">9</span> '
        'j <span style="font-variant-caps: small-caps; '
        'font-variant: jis90">10</span> '
        'k <span class="sheet-a">11</span> '
        'l <span class="sheet-b">12</span> '
        'm <span style="font-variant: small-caps '
        'tabular-nums no-common-ligatures super '
        'traditional full-width ruby !important; '
        'font-variant-east-asian: jis90">13</span> '
        'n <span style="font-variant-east-asian: jis90 '
        '!important; '
        'font-variant: small-caps tabular-nums '
        'no-common-ligatures super '
        'traditional full-width ruby">14</span> '
        'o <span class="sheet-important" '
        'style="font-variant-east-asian: jis90">15</span> '
        'p <span class="sheet-important" '
        'style="font-variant-east-asian: jis90 '
        '!important">16</span> fim.</p>',
        ".all { font-variant: small-caps "
        "tabular-nums no-common-ligatures super "
        "traditional full-width ruby; }"
        ".sheet-a { font-variant-east-asian: jis90; "
        "font-variant: small-caps; }"
        ".sheet-b { font-variant: small-caps; "
        "font-variant-east-asian: jis90; }"
        ".sheet-important { font-variant: small-caps "
        "tabular-nums no-common-ligatures super "
        "traditional full-width ruby !important; }")
    block = book.chapters[0].blocks[0]
    # The shorthand states all five longhands and
    # resets the ones it omits: caps alone takes an
    # enclosing numeric, ligature, position, and
    # east-asian setting away (2), figures alone
    # take enclosing small caps, ligatures,
    # position, and east-asian away (3), ligatures
    # alone take the other four away (4), a position
    # alone takes the other four away (5), and an
    # east-asian keyword alone takes the other four
    # away (6). Declaration order decides between a
    # shorthand and a longhand beside it, inline
    # (7-10) and in a stylesheet block alike (11,
    # 12), and !important holds per longhand: an
    # important shorthand's east-asian component
    # beats a later normal longhand (13), an
    # important longhand beats the shorthand beside
    # it (14), a sheet-important shorthand beats a
    # normal inline longhand (15), and an
    # inline-important longhand beats that
    # shorthand's east-asian component while its
    # caps, numeric, ligature, and position
    # components stand (16).
    all_five = frozenset(
        {"small-caps", "numeric:tabular-nums",
         "ligatures:no-common-ligatures",
         "variant-position:super",
         "east-asian:traditional full-width ruby"})
    caps = frozenset({"small-caps"})
    caps_east = frozenset(
        {"small-caps", "east-asian:jis90"})
    east_jis = frozenset(
        {"small-caps", "numeric:tabular-nums",
         "ligatures:no-common-ligatures",
         "variant-position:super",
         "east-asian:jis90"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", all_five),
        ("EpubEmphasis", "2", caps),
        ("EpubEmphasis", "3",
         frozenset({"numeric:tabular-nums"})),
        ("EpubEmphasis", "4",
         frozenset({"ligatures:no-common-ligatures"})),
        ("EpubEmphasis", "5",
         frozenset({"variant-position:super"})),
        ("EpubEmphasis", "6",
         frozenset({"east-asian:jis90"})),
        ("EpubEmphasis", "7", caps_east),
        ("EpubEmphasis", "8", caps),
        ("EpubEmphasis", "9", caps_east),
        ("EpubEmphasis", "10",
         frozenset({"east-asian:jis90"})),
        ("EpubEmphasis", "11", caps),
        ("EpubEmphasis", "12", caps_east),
        ("EpubEmphasis", "13", all_five),
        ("EpubEmphasis", "14", east_jis),
        ("EpubEmphasis", "15", all_five),
        ("EpubEmphasis", "16", east_jis),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="font-variant-east-asian: '
            "traditional full-width ruby\">"
            '<span style="font-variant-position: '
            "super\">"
            '<span style="font-variant-ligatures: '
            "no-common-ligatures\">"
            '<span style="font-variant-numeric: '
            "tabular-nums\">"
            '<span style="font-variant-caps: small-caps">'
            "1</span></span></span></span></span>") in html


def test_unread_values_state_nothing():
    book = linked(
        '<p>a <span style="font-variant-east-asian: '
        'jis78 jis83">1</span> '
        'b <span style="font-variant-east-asian: '
        'full-width proportional-width">2</span> '
        'c <span style="font-variant-east-asian: '
        'ruby ruby">3</span> '
        'd <span style="font-variant-east-asian: '
        'normal traditional">4</span> '
        'e <span style="font-variant-east-asian: '
        'inherit">5</span> '
        'f <span style="font-variant-east-asian: '
        'unset">6</span> '
        'g <span style="font-variant-east-asian: '
        'initial">7</span> '
        'h <span style="font-variant-east-asian: '
        'var(--evil)">8</span> '
        'i <span style="font-variant-east-asian: '
        'calc(1)">9</span> '
        'j <span style="font-variant-east-asian: '
        'url(https://example.invalid/x)">10</span> '
        'k <span style="font-variant-east-asian: '
        'bogus">11</span> fim.</p>'
        '<p class="all">l <span style="font-variant: '
        'small-caps petite-caps">12</span> '
        'm <span style="font-variant: '
        'jis78 jis83">13</span> '
        'n <span style="font-variant: '
        'full-width proportional-width">14</span> '
        'o <span style="font-variant: '
        'none traditional">15</span> '
        'p <span style="font-variant: '
        'normal traditional">16</span> '
        'q <span style="font-variant: '
        'ruby ruby">17</span> '
        'r <span style="font-variant-east-asian: '
        'jis78 jis83">18</span> fim.</p>',
        ".all { font-variant: small-caps "
        "tabular-nums no-common-ligatures super "
        "traditional full-width ruby; }")
    first, second = book.chapters[0].blocks
    # Two variants, two widths, a keyword twice,
    # normal beside another keyword,
    # inherit/unset/initial, and a functional or
    # unknown value state nothing (1-11 plain text).
    assert [shape for shape in shapes(first)
            if shape[0] == "EpubEmphasis"] == []
    # An unread shorthand states nothing at all: the
    # enclosing small caps, tabular figures, ligature
    # setting, position, and east-asian setting
    # stand through it (12-18), as they do through
    # an unread longhand.
    assert shapes(second) == [
        ("EpubEmphasis",
         "l 12 m 13 n 14 o 15 p 16 q 17 r 18 fim.",
         frozenset({"small-caps",
                    "numeric:tabular-nums",
                    "ligatures:no-common-ligatures",
                    "variant-position:super",
                    "east-asian:traditional "
                    "full-width ruby"}))]
    html = (_segments_html(first.segments)
            + _segments_html(second.segments))
    assert "petite-caps" not in html
    assert "var(" not in html and "url(" not in html
    assert "example.invalid" not in html
    assert "bogus" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.trad { font-variant-east-asian: "
            "traditional full-width; }"
            "</style></head><body>"
            '<p>Um <span class="trad">1</span> e '
            '<span class="trad">a<span '
            'style="font-variant-east-asian: normal">b'
            "</span>c</span> e "
            '<span class="trad"><span '
            'style="font-variant: jis90">d</span></span> fim'
            '<p>Sem fechar <span class="trad">2 aberta'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    trad = frozenset({"east-asian:traditional full-width"})
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", trad),
        ("EpubEmphasis", "a", trad),
        ("EpubEmphasis", "c", trad),
        ("EpubEmphasis", "d",
         frozenset({"east-asian:jis90"})),
    ]
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "2 aberta", trad)
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the setting: a hand-built
    # run can only ever produce the canonical
    # declaration, several stated settings get the
    # first usable one in sorted order, and a
    # conflicting, duplicated, hostile, or reset
    # kind is never emitted.
    assert _emphasized_html(
        "x", frozenset(
            {"east-asian:ruby full-width traditional",
             "evil"})) == (
        '<span style="font-variant-east-asian: '
        'traditional full-width ruby">x</span>')
    assert _emphasized_html(
        "x", frozenset({"east-asian:JIS90"})) == (
        '<span style="font-variant-east-asian: '
        'jis90">x</span>')
    assert _emphasized_html(
        "x", frozenset({"east-asian:jis90",
                        "east-asian:full-width"})) == (
        '<span style="font-variant-east-asian: '
        'full-width">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"east-asian:jis78 jis83"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"east-asian:full-width "
             "proportional-width"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"east-asian:ruby ruby"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"east-asian:traditional;}</style>"
             "<script>alert(1)</script>"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"east-asian:normal"})) == "x"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # The east-asian setting, the position, the
    # ligatures, the figures, and the small caps
    # compose: each longhand shows as its own fixed
    # declaration.
    assert _emphasized_html(
        "x", frozenset({"small-caps",
                        "numeric:tabular-nums",
                        "ligatures:no-common-ligatures",
                        "variant-position:super",
                        "east-asian:traditional "
                        "full-width ruby"})) == (
        '<span style="font-variant-east-asian: '
        'traditional full-width ruby">'
        '<span style="font-variant-position: super">'
        '<span style="font-variant-ligatures: '
        'no-common-ligatures">'
        '<span style="font-variant-numeric: '
        'tabular-nums">'
        '<span style="font-variant-caps: small-caps">'
        "x</span></span></span></span></span>")
