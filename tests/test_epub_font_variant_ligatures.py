"""EPUB CSS font-variant-ligatures: a passage set
without ligatures, a display line with discretionary
ones, flattened to the usual joining. The reader now
reads ``font-variant-ligatures`` from inline styles
and the chapter's stylesheets under the same cascade
as the other stated presentation, reduced to one
canonical ``ligatures:<setting>`` entry (allowlisted
common, discretionary, and historical ligature
keywords beside ``contextual``, each stated on or
off, at most one from each pair, in canonical order
however the book ordered them) and shown as the one
fixed ``font-variant-ligatures`` declaration it
names; ``none`` is every ligature off and rides as
stated, ``normal`` switches an inherited setting
back to the usual joining, the ``font-variant``
shorthand states the caps, the numeric setting, and
the ligature setting together and resets the ones
it omits, a conflicting, duplicated, or hostile
value states nothing while the words beside it
still show, and no CSS text reaches the page."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_inline_longhand_canonical_order():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Um <span style="font-variant-ligatures: '
        'no-contextual historical-ligatures '
        'no-discretionary-ligatures common-ligatures">'
        "fi</span> e "
        '<span style="font-variant-ligatures: '
        'contextual no-historical-ligatures '
        'discretionary-ligatures no-common-ligatures">'
        "fl</span> e "
        '<span style="font-variant-ligatures: none">'
        "ffi</span> fim.</p>",
    ))]))
    block = book.chapters[0].blocks[0]
    # The words themselves are never rewritten; only
    # the showing is stated, in canonical order
    # however the book ordered the keywords, and
    # ``none`` rides as stated.
    assert str(block) == "Um fi e fl e ffi fim."
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "fi",
         frozenset({"ligatures:common-ligatures "
                    "no-discretionary-ligatures "
                    "historical-ligatures "
                    "no-contextual"})),
        ("EpubEmphasis", "fl",
         frozenset({"ligatures:no-common-ligatures "
                    "discretionary-ligatures "
                    "no-historical-ligatures "
                    "contextual"})),
        ("EpubEmphasis", "ffi",
         frozenset({"ligatures:none"})),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="font-variant-ligatures: '
            "common-ligatures no-discretionary-ligatures "
            'historical-ligatures no-contextual">fi</span>'
            ) in html
    assert ('<span style="font-variant-ligatures: '
            'none">ffi</span>') in html


def test_stylesheet_container_links_cells_and_lists():
    book = linked(
        '<div class="off"><p>Texto fi.</p></div>'
        '<p>Texto <a class="off" href="cap1.xhtml">'
        "nota fl</a> fim.</p>"
        '<table class="off"><tr class="disc">'
        "<td>célula ffi</td>"
        '<td><span class="hist">célula st</span></td>'
        "</tr></table>"
        '<ul><li><span class="off">item fi</span></li>'
        "</ul>",
        ".off { font-variant-ligatures: "
        "no-common-ligatures; }"
        ".disc { font-variant-ligatures: "
        "discretionary-ligatures; }"
        ".hist { font-variant-ligatures: "
        "historical-ligatures; }")
    block, linked_block, row, item = book.chapters[0].blocks
    # Stated on the container around the prose, the
    # setting is carried into the paragraph inside.
    assert ("EpubEmphasis", "Texto fi.",
            frozenset({"ligatures:no-common-ligatures"})
            ) in shapes(block)
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota fl",
         frozenset({"ligatures:no-common-ligatures"}))]
    # A setting stated on the row replaces the
    # table's for its cells; a nearer statement in a
    # cell wins.
    first, second = row.cells
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula ffi",
         frozenset({"ligatures:discretionary-ligatures"}))]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in second.segments] == [
        ("EpubEmphasis", "célula st",
         frozenset({"ligatures:historical-ligatures"}))]
    assert ("EpubEmphasis", "item fi",
            frozenset({"ligatures:no-common-ligatures"})
            ) in shapes(item)


def test_cascade_specificity_and_important():
    book = linked(
        '<p>a <span class="x" '
        'style="font-variant-ligatures: normal">1</span> '
        'b <span class="y" '
        'style="font-variant-ligatures: normal">2</span> '
        'c <span class="y" style="font-variant-ligatures: '
        'normal !important">3</span> '
        'd <span>4</span> e <span class="c">5</span> '
        'f <span class="c" id="i">6</span> '
        'g <span style="font-variant-ligatures: '
        'no-common-ligatures; '
        'font-variant-ligatures: bogus; '
        'font-variant-ligatures: '
        'discretionary-ligatures">7</span> '
        'h <span style="font-variant-ligatures: '
        'no-common-ligatures; '
        "background: url(https://example.invalid/x)\">8"
        "</span> fim.</p>",
        ".x { font-variant-ligatures: "
        "no-common-ligatures; }"
        ".y { font-variant-ligatures: "
        "no-common-ligatures !important; }"
        "span { font-variant-ligatures: "
        "historical-ligatures; }"
        ".c { font-variant-ligatures: "
        "no-common-ligatures; }"
        "#i { font-variant-ligatures: "
        "discretionary-ligatures; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1 usual joining);
    # sheet !important beats a normal inline (2);
    # inline !important beats everything (3 usual).
    # Specificity: element (4), class over element
    # (5), id over class (6). The last valid
    # declaration wins (7); the valid declaration
    # beside a hostile one counts (8).
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "2",
         frozenset({"ligatures:no-common-ligatures"})),
        ("EpubEmphasis", "4",
         frozenset({"ligatures:historical-ligatures"})),
        ("EpubEmphasis", "5",
         frozenset({"ligatures:no-common-ligatures"})),
        ("EpubEmphasis", "6",
         frozenset({"ligatures:discretionary-ligatures"})),
        ("EpubEmphasis", "7",
         frozenset({"ligatures:discretionary-ligatures"})),
        ("EpubEmphasis", "8",
         frozenset({"ligatures:no-common-ligatures"})),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_normal_and_none_reset_replace_and_restore():
    book = linked(
        '<p>a <span class="off">1<span class="plain">2'
        "</span>3</span> b "
        '<span class="off">'
        '<span style="font-variant-ligatures: '
        'discretionary-ligatures">4</span></span> c '
        '<span class="off">'
        '<span style="font-variant-ligatures: none">5'
        "</span></span> d "
        '<span class="off">'
        '<span style="font-variant: normal">6</span>'
        "</span> e "
        '<span class="off">'
        '<span style="font-variant: none">7</span>'
        "</span> fim.</p>",
        ".off { font-variant-ligatures: "
        "no-common-ligatures; }"
        ".plain { font-variant-ligatures: normal; }")
    block = book.chapters[0].blocks[0]
    # A stated normal — longhand (2) or shorthand
    # (6) — returns the words to the usual joining
    # inside the no-common passage, and the enclosing
    # setting resumes after it (3); a stated
    # discretionary (4) replaces the inherited
    # setting rather than stacking with it, and a
    # stated none — longhand (5) or shorthand (7) —
    # switches every ligature off inside it.
    off = frozenset({"ligatures:no-common-ligatures"})
    none = frozenset({"ligatures:none"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", off),
        ("EpubEmphasis", "3", off),
        ("EpubEmphasis", "4",
         frozenset({"ligatures:discretionary-ligatures"})),
        ("EpubEmphasis", "5", none),
        ("EpubEmphasis", "7", none),
    ]
    plain = "".join(text for kind, text, _e in shapes(block)
                    if kind == "str")
    assert "2" in plain and "6" in plain


def test_shorthand_joint_reset_semantics():
    book = linked(
        '<p>a <span style="font-variant: '
        'small-caps tabular-nums '
        'no-common-ligatures">1</span> '
        'b <span class="all">'
        '<span style="font-variant: small-caps">2</span>'
        "</span> "
        'c <span class="all">'
        '<span style="font-variant: tabular-nums">3'
        "</span></span> "
        'd <span class="all">'
        '<span style="font-variant: '
        'no-common-ligatures">4</span></span> '
        'e <span style="font-variant: small-caps; '
        'font-variant-ligatures: '
        'discretionary-ligatures">5</span> '
        'f <span style="font-variant-ligatures: '
        'discretionary-ligatures; '
        'font-variant: small-caps">6</span> '
        'g <span style="font-variant: '
        'no-common-ligatures; '
        'font-variant-caps: small-caps">7</span> '
        'h <span style="font-variant-caps: small-caps; '
        'font-variant: no-common-ligatures">8</span> '
        'i <span class="sheet-a">9</span> '
        'j <span class="sheet-b">10</span> '
        'k <span style="font-variant: small-caps '
        'tabular-nums no-common-ligatures !important; '
        'font-variant-ligatures: '
        'historical-ligatures">11</span> '
        'l <span style="font-variant-ligatures: '
        'historical-ligatures !important; '
        'font-variant: small-caps tabular-nums '
        'no-common-ligatures">12</span> '
        'm <span class="sheet-important" '
        'style="font-variant-ligatures: '
        'historical-ligatures">13</span> '
        'n <span class="sheet-important" '
        'style="font-variant-ligatures: '
        'historical-ligatures !important">14</span> '
        'o <span style="font-variant: '
        'discretionary-ligatures">15</span> fim.</p>',
        ".all { font-variant: small-caps "
        "tabular-nums no-common-ligatures; }"
        ".sheet-a { font-variant-ligatures: "
        "discretionary-ligatures; "
        "font-variant: small-caps; }"
        ".sheet-b { font-variant: small-caps; "
        "font-variant-ligatures: "
        "discretionary-ligatures; }"
        ".sheet-important { font-variant: small-caps "
        "tabular-nums no-common-ligatures "
        "!important; }")
    block = book.chapters[0].blocks[0]
    # The shorthand states all three longhands and
    # resets the ones it omits: caps alone takes an
    # enclosing numeric and ligature setting away
    # (2), figures alone take enclosing small caps
    # and ligatures away (3), ligatures alone take
    # enclosing small caps and figures away (4, 15).
    # Declaration order decides between a shorthand
    # and a longhand beside it, inline (5-8) and in a
    # stylesheet block alike (9, 10), and !important
    # holds per longhand: an important shorthand's
    # ligature component beats a later normal
    # longhand (11), an important longhand beats the
    # shorthand beside it (12), a sheet-important
    # shorthand beats a normal inline longhand (13),
    # and an inline-important longhand beats that
    # shorthand's ligature component while its caps
    # and numeric components stand (14).
    all_three = frozenset(
        {"small-caps", "numeric:tabular-nums",
         "ligatures:no-common-ligatures"})
    caps = frozenset({"small-caps"})
    caps_lig = frozenset(
        {"small-caps",
         "ligatures:discretionary-ligatures"})
    hist = frozenset(
        {"small-caps", "numeric:tabular-nums",
         "ligatures:historical-ligatures"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", all_three),
        ("EpubEmphasis", "2", caps),
        ("EpubEmphasis", "3",
         frozenset({"numeric:tabular-nums"})),
        ("EpubEmphasis", "4",
         frozenset({"ligatures:no-common-ligatures"})),
        ("EpubEmphasis", "5", caps_lig),
        ("EpubEmphasis", "6", caps),
        ("EpubEmphasis", "7",
         frozenset({"small-caps",
                    "ligatures:no-common-ligatures"})),
        ("EpubEmphasis", "8",
         frozenset({"ligatures:no-common-ligatures"})),
        ("EpubEmphasis", "9", caps),
        ("EpubEmphasis", "10", caps_lig),
        ("EpubEmphasis", "11", all_three),
        ("EpubEmphasis", "12", hist),
        ("EpubEmphasis", "13", all_three),
        ("EpubEmphasis", "14", hist),
        ("EpubEmphasis", "15",
         frozenset({"ligatures:discretionary-ligatures"})),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="font-variant-ligatures: '
            "no-common-ligatures\">"
            '<span style="font-variant-numeric: '
            "tabular-nums\">"
            '<span style="font-variant-caps: small-caps">'
            "1</span></span></span>") in html


def test_unread_values_state_nothing():
    book = linked(
        '<p>a <span style="font-variant-ligatures: '
        'common-ligatures no-common-ligatures">1</span> '
        'b <span style="font-variant-ligatures: '
        'discretionary-ligatures '
        'no-discretionary-ligatures">2</span> '
        'c <span style="font-variant-ligatures: '
        'historical-ligatures '
        'no-historical-ligatures">3</span> '
        'd <span style="font-variant-ligatures: '
        'contextual no-contextual">4</span> '
        'e <span style="font-variant-ligatures: '
        'no-common-ligatures no-common-ligatures">5'
        "</span> "
        'f <span style="font-variant-ligatures: '
        'normal no-common-ligatures">6</span> '
        'g <span style="font-variant-ligatures: '
        'none no-common-ligatures">7</span> '
        'h <span style="font-variant-ligatures: '
        'inherit">8</span> '
        'i <span style="font-variant-ligatures: '
        'unset">9</span> '
        'j <span style="font-variant-ligatures: '
        'initial">10</span> '
        'k <span style="font-variant-ligatures: '
        'var(--evil)">11</span> '
        'l <span style="font-variant-ligatures: '
        'url(https://example.invalid/x)">12</span> '
        'm <span style="font-variant-ligatures: '
        'bogus">13</span> fim.</p>'
        '<p class="all">n <span style="font-variant: '
        'small-caps petite-caps">14</span> '
        'o <span style="font-variant: '
        'no-common-ligatures super">15</span> '
        'p <span style="font-variant: '
        'none small-caps">16</span> '
        'q <span style="font-variant: '
        'normal small-caps">17</span> '
        'r <span style="font-variant: '
        'common-ligatures no-common-ligatures">18'
        "</span> "
        's <span style="font-variant-ligatures: '
        'contextual contextual">19</span> fim.</p>',
        ".all { font-variant: small-caps "
        "tabular-nums no-common-ligatures; }")
    first, second = book.chapters[0].blocks
    # Both halves of a pair, a keyword twice, normal
    # or none beside another keyword,
    # inherit/unset/initial, and a functional or
    # unknown value state nothing (1-13 plain text).
    assert [shape for shape in shapes(first)
            if shape[0] == "EpubEmphasis"] == []
    # An unread shorthand states nothing at all: the
    # enclosing small caps, tabular figures, and
    # ligature setting stand through it (14, 16-19),
    # as they do through an unread longhand.
    # ``no-common-ligatures super`` (15) is read now
    # that position is: no common ligatures in
    # superscript forms, the caps and figures reset.
    all_three = frozenset(
        {"small-caps", "numeric:tabular-nums",
         "ligatures:no-common-ligatures"})
    assert shapes(second) == [
        ("EpubEmphasis", "n 14 o", all_three),
        ("str", " ", frozenset()),
        ("EpubEmphasis", "15",
         frozenset({"ligatures:no-common-ligatures",
                    "variant-position:super"})),
        ("str", " ", frozenset()),
        ("EpubEmphasis", "p 16 q 17 r 18 s 19 fim.",
         all_three)]
    html = (_segments_html(first.segments)
            + _segments_html(second.segments))
    assert "petite-caps" not in html
    assert "var(" not in html and "url(" not in html
    assert "example.invalid" not in html
    assert "bogus" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.off { font-variant-ligatures: "
            "no-common-ligatures; }"
            "</style></head><body>"
            '<p>Um <span class="off">fi</span> e '
            '<span class="off">a<span '
            'style="font-variant-ligatures: normal">b'
            "</span>c</span> e "
            '<span class="off"><span '
            'style="font-variant: none">d</span></span> fim'
            '<p>Sem fechar <span class="off">fl aberta'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    off = frozenset({"ligatures:no-common-ligatures"})
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "fi", off),
        ("EpubEmphasis", "a", off),
        ("EpubEmphasis", "c", off),
        ("EpubEmphasis", "d",
         frozenset({"ligatures:none"})),
    ]
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "fl aberta", off)
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the setting: a hand-built
    # run can only ever produce the canonical
    # declaration, several stated settings get the
    # first usable one in sorted order, ``none`` is
    # emitted as stated, and a conflicting,
    # duplicated, hostile, or reset kind is never
    # emitted.
    assert _emphasized_html(
        "x", frozenset({"ligatures:no-common-ligatures",
                        "evil"})) == (
        '<span style="font-variant-ligatures: '
        'no-common-ligatures">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"ligatures:no-contextual "
             "common-ligatures"})) == (
        '<span style="font-variant-ligatures: '
        'common-ligatures no-contextual">x</span>')
    assert _emphasized_html(
        "x", frozenset({"ligatures:no-common-ligatures",
                        "ligatures:discretionary-ligatures"})
        ) == (
        '<span style="font-variant-ligatures: '
        'discretionary-ligatures">x</span>')
    assert _emphasized_html(
        "x", frozenset({"ligatures:none"})) == (
        '<span style="font-variant-ligatures: '
        'none">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"ligatures:common-ligatures "
             "no-common-ligatures"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"ligatures:contextual contextual"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"ligatures:none no-common-ligatures"})
        ) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"ligatures:no-common-ligatures;}</style>"
             "<script>alert(1)</script>"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"ligatures:normal"})) == "x"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # The ligatures, the figures, and the small caps
    # compose: each longhand shows as its own fixed
    # declaration.
    assert _emphasized_html(
        "x", frozenset({"small-caps",
                        "numeric:tabular-nums",
                        "ligatures:no-common-ligatures"})
        ) == (
        '<span style="font-variant-ligatures: '
        'no-common-ligatures">'
        '<span style="font-variant-numeric: '
        'tabular-nums">'
        '<span style="font-variant-caps: small-caps">'
        "x</span></span></span>")
