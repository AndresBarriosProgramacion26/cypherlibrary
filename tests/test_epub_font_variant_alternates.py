"""EPUB CSS font-variant-alternates: the alternate
glyph forms a book states — historical forms, or a
named stylistic, styleset, character-variant,
swash, ornaments, or annotation form — flattened
to the usual forms. The reader now reads
``font-variant-alternates`` from inline styles and
the chapter's stylesheets under the same cascade
as the other stated presentation, reduced to one
canonical ``alternates:<setting>`` entry
(``historical-forms`` alone, or the allowlisted
functions at most one of each in canonical
function order, their feature-value names
strictly bounded identifiers) and shown as the
one fixed ``font-variant-alternates`` declaration
it names; ``normal`` switches an inherited
setting back to the usual forms, the
``font-variant`` shorthand states the caps, the
numeric setting, the ligature setting, the
position, the east-asian setting, and the
alternates setting together and resets the ones
it omits — ``historical-forms`` its one
alternates token, a functional alternates value
there stating nothing at all — a conflicting,
duplicated, overlong, or hostile value states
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
        '<p>Texto <span style="font-variant-alternates: '
        'historical-forms">long-s</span> e '
        '<span style="font-variant-alternates: '
        'swash(Flowing) stylistic(salt)">Q</span> e '
        '<span style="font-variant-alternates: '
        'annotation(box) ornaments(fleuron) '
        'character-variant(cv01, cv02) '
        'styleset(ss01, ss02)">a</span> fim.</p>',
    ))]))
    block = book.chapters[0].blocks[0]
    # The words themselves are never rewritten; only
    # the showing is stated, the functions in
    # canonical stylistic, styleset,
    # character-variant, swash, ornaments,
    # annotation order however the book ordered
    # them, a feature-value name keeping its stated
    # case, as the name is case-sensitive.
    assert str(block) == "Texto long-s e Q e a fim."
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "long-s",
         frozenset({"alternates:historical-forms"})),
        ("EpubEmphasis", "Q",
         frozenset(
             {"alternates:stylistic(salt) "
              "swash(Flowing)"})),
        ("EpubEmphasis", "a",
         frozenset(
             {"alternates:styleset(ss01, ss02) "
              "character-variant(cv01, cv02) "
              "ornaments(fleuron) annotation(box)"})),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="font-variant-alternates: '
            'historical-forms">long-s</span>') in html
    assert ('<span style="font-variant-alternates: '
            'stylistic(salt) swash(Flowing)">Q</span>'
            ) in html


def test_stylesheet_container_links_cells_and_lists():
    book = linked(
        '<div class="hist"><p>Texto long-s.</p></div>'
        '<p>Texto <a class="sw" href="cap1.xhtml">'
        "Q 1</a> fim.</p>"
        '<table class="hist"><tr class="sw">'
        "<td>célula 2</td>"
        '<td><span class="set">célula 3</span></td>'
        "</tr></table>"
        '<ul><li><span class="orn">item 2</span></li>'
        "</ul>",
        ".hist { font-variant-alternates: "
        "historical-forms; }"
        ".sw { font-variant-alternates: "
        "swash(flowing); }"
        ".set { font-variant-alternates: "
        "styleset(ss01, ss02); }"
        ".orn { font-variant-alternates: "
        "ornaments(fleuron); }")
    block, linked_block, row, item = book.chapters[0].blocks
    # Stated on the container around the prose, the
    # setting is carried into the paragraph inside.
    assert ("EpubEmphasis", "Texto long-s.",
            frozenset({"alternates:historical-forms"})
            ) in shapes(block)
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("Q 1", frozenset({"alternates:swash(flowing)"}))]
    # A setting stated on the row replaces the
    # table's for its cells; a nearer statement in a
    # cell wins.
    first, second = row.cells
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula 2",
         frozenset({"alternates:swash(flowing)"}))]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in second.segments] == [
        ("EpubEmphasis", "célula 3",
         frozenset(
             {"alternates:styleset(ss01, ss02)"}))]
    assert ("EpubEmphasis", "item 2",
            frozenset({"alternates:ornaments(fleuron)"})
            ) in shapes(item)


def test_cascade_specificity_and_important():
    book = linked(
        '<p>a <span class="x" '
        'style="font-variant-alternates: normal">1</span> '
        'b <span class="y" '
        'style="font-variant-alternates: normal">2</span> '
        'c <span class="y" style="font-variant-alternates: '
        'normal !important">3</span> '
        'd <span>4</span> e <span class="c">5</span> '
        'f <span class="c" id="i">6</span> '
        'g <span style="font-variant-alternates: '
        'stylistic(salt); '
        'font-variant-alternates: bogus; '
        'font-variant-alternates: swash(flowing)">7</span> '
        'h <span style="font-variant-alternates: '
        "historical-forms; "
        "background: url(https://example.invalid/x)\">8"
        "</span> fim.</p>",
        ".x { font-variant-alternates: "
        "historical-forms; }"
        ".y { font-variant-alternates: "
        "swash(flowing) !important; }"
        "span { font-variant-alternates: "
        "stylistic(salt); }"
        ".c { font-variant-alternates: annotation(box); }"
        "#i { font-variant-alternates: "
        "ornaments(fleuron); }")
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
         frozenset({"alternates:swash(flowing)"})),
        ("EpubEmphasis", "4",
         frozenset({"alternates:stylistic(salt)"})),
        ("EpubEmphasis", "5",
         frozenset({"alternates:annotation(box)"})),
        ("EpubEmphasis", "6",
         frozenset({"alternates:ornaments(fleuron)"})),
        ("EpubEmphasis", "7",
         frozenset({"alternates:swash(flowing)"})),
        ("EpubEmphasis", "8",
         frozenset({"alternates:historical-forms"})),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_normal_reset_replace_and_restore():
    book = linked(
        '<p>a <span class="hist">1<span class="plain">2'
        "</span>3</span> b "
        '<span class="hist">'
        '<span style="font-variant-alternates: '
        'swash(flowing)">4'
        "</span></span> c "
        '<span class="hist">'
        '<span style="font-variant: normal">5</span>'
        "</span> d "
        '<span class="hist">'
        '<span style="font-variant: none">6</span>'
        "</span> fim.</p>",
        ".hist { font-variant-alternates: "
        "historical-forms; }"
        ".plain { font-variant-alternates: normal; }")
    block = book.chapters[0].blocks[0]
    # A stated normal — longhand (2) or shorthand
    # (5) — returns the words to the usual forms
    # inside the historical passage, and the
    # enclosing setting resumes after it (3); a
    # stated swash (4) replaces the inherited
    # setting rather than stacking with it, and a
    # shorthand ``none`` (6) resets the alternates
    # setting with the caps, figures, position, and
    # east-asian setting while switching every
    # ligature off.
    hist = frozenset({"alternates:historical-forms"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", hist),
        ("EpubEmphasis", "3", hist),
        ("EpubEmphasis", "4",
         frozenset({"alternates:swash(flowing)"})),
        ("EpubEmphasis", "6",
         frozenset({"ligatures:none"})),
    ]
    plain = "".join(text for kind, text, _e in shapes(block)
                    if kind == "str")
    assert "2" in plain and "5" in plain


def test_shorthand_joint_reset_semantics():
    book = linked(
        '<p>a <span style="font-variant: '
        'historical-forms traditional small-caps '
        'tabular-nums no-common-ligatures super '
        'full-width">1</span> '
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
        'g <span class="all">'
        '<span style="font-variant: '
        'historical-forms">7</span></span> '
        'h <span style="font-variant: small-caps; '
        'font-variant-alternates: swash(flowing)">8</span> '
        'i <span style="font-variant-alternates: '
        'swash(flowing); '
        'font-variant: small-caps">9</span> '
        'j <span style="font-variant: historical-forms; '
        'font-variant-caps: small-caps">10</span> '
        'k <span style="font-variant-caps: small-caps; '
        'font-variant: historical-forms">11</span> '
        'l <span class="sheet-a">12</span> '
        'm <span class="sheet-b">13</span> '
        'n <span style="font-variant: small-caps '
        'tabular-nums no-common-ligatures super '
        'traditional full-width historical-forms '
        '!important; '
        'font-variant-alternates: swash(flowing)">14</span> '
        'o <span style="font-variant-alternates: '
        'swash(flowing) !important; '
        'font-variant: small-caps tabular-nums '
        'no-common-ligatures super '
        'traditional full-width historical-forms">15</span> '
        'p <span class="sheet-important" '
        'style="font-variant-alternates: '
        'swash(flowing)">16</span> '
        'q <span class="sheet-important" '
        'style="font-variant-alternates: '
        'swash(flowing) !important">17</span> '
        'r <span class="all">'
        '<span style="font-variant: stylistic(salt)">18'
        "</span></span> fim.</p>",
        ".all { font-variant: small-caps "
        "tabular-nums no-common-ligatures super "
        "traditional full-width historical-forms; }"
        ".sheet-a { font-variant-alternates: "
        "swash(flowing); "
        "font-variant: small-caps; }"
        ".sheet-b { font-variant: small-caps; "
        "font-variant-alternates: swash(flowing); }"
        ".sheet-important { font-variant: small-caps "
        "tabular-nums no-common-ligatures super "
        "traditional full-width historical-forms "
        "!important; }")
    block = book.chapters[0].blocks[0]
    # The shorthand states all six longhands and
    # resets the ones it omits: caps alone takes an
    # enclosing numeric, ligature, position,
    # east-asian, and alternates setting away (2),
    # figures alone take the other five away (3),
    # ligatures alone likewise (4), a position
    # alone likewise (5), an east-asian keyword
    # alone likewise (6), and ``historical-forms``
    # alone — the one alternates token the
    # shorthand may name — likewise (7).
    # Declaration order decides between a shorthand
    # and a longhand beside it, inline (8-11) and
    # in a stylesheet block alike (12, 13), and
    # !important holds per longhand: an important
    # shorthand's alternates component beats a
    # later normal longhand (14), an important
    # longhand beats the shorthand beside it (15),
    # a sheet-important shorthand beats a normal
    # inline longhand (16), and an
    # inline-important longhand beats that
    # shorthand's alternates component while its
    # caps, numeric, ligature, position, and
    # east-asian components stand (17). A
    # functional alternates value in the shorthand
    # is not a shorthand value at all: it states
    # nothing, and the enclosing setting stands
    # through it (18).
    all_six = frozenset(
        {"small-caps", "numeric:tabular-nums",
         "ligatures:no-common-ligatures",
         "variant-position:super",
         "east-asian:traditional full-width",
         "alternates:historical-forms"})
    caps = frozenset({"small-caps"})
    caps_swash = frozenset(
        {"small-caps", "alternates:swash(flowing)"})
    caps_hist = frozenset(
        {"small-caps", "alternates:historical-forms"})
    all_swash = frozenset(
        {"small-caps", "numeric:tabular-nums",
         "ligatures:no-common-ligatures",
         "variant-position:super",
         "east-asian:traditional full-width",
         "alternates:swash(flowing)"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", all_six),
        ("EpubEmphasis", "2", caps),
        ("EpubEmphasis", "3",
         frozenset({"numeric:tabular-nums"})),
        ("EpubEmphasis", "4",
         frozenset({"ligatures:no-common-ligatures"})),
        ("EpubEmphasis", "5",
         frozenset({"variant-position:super"})),
        ("EpubEmphasis", "6",
         frozenset({"east-asian:jis90"})),
        ("EpubEmphasis", "7",
         frozenset({"alternates:historical-forms"})),
        ("EpubEmphasis", "8", caps_swash),
        ("EpubEmphasis", "9", caps),
        ("EpubEmphasis", "10", caps_hist),
        ("EpubEmphasis", "11",
         frozenset({"alternates:historical-forms"})),
        ("EpubEmphasis", "12", caps),
        ("EpubEmphasis", "13", caps_swash),
        ("EpubEmphasis", "14", all_six),
        ("EpubEmphasis", "15", all_swash),
        ("EpubEmphasis", "16", all_six),
        ("EpubEmphasis", "17", all_swash),
        ("EpubEmphasis", "18", all_six),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="font-variant-alternates: '
            "historical-forms\">"
            '<span style="font-variant-east-asian: '
            "traditional full-width\">"
            '<span style="font-variant-position: '
            "super\">"
            '<span style="font-variant-ligatures: '
            "no-common-ligatures\">"
            '<span style="font-variant-numeric: '
            "tabular-nums\">"
            '<span style="font-variant-caps: small-caps">'
            "1</span></span></span></span></span></span>"
            ) in html


def test_unread_values_state_nothing():
    overlong = "a" * 33
    nine = ", ".join(f"s{i}" for i in range(9))
    book = linked(
        '<p>a <span style="font-variant-alternates: '
        'historical-forms swash(flowing)">1</span> '
        'b <span style="font-variant-alternates: '
        'normal historical-forms">2</span> '
        'c <span style="font-variant-alternates: '
        'inherit">3</span> '
        'd <span style="font-variant-alternates: '
        'unset">4</span> '
        'e <span style="font-variant-alternates: '
        'initial">5</span> '
        'f <span style="font-variant-alternates: '
        'revert">6</span> '
        'g <span style="font-variant-alternates: '
        'var(--evil)">7</span> '
        'h <span style="font-variant-alternates: '
        'calc(1)">8</span> '
        'i <span style="font-variant-alternates: '
        'url(https://example.invalid/x)">9</span> '
        'j <span style="font-variant-alternates: '
        'stylistic()">10</span> '
        'k <span style="font-variant-alternates: '
        'stylistic(1abc)">11</span> '
        'l <span style="font-variant-alternates: '
        'stylistic(a b)">12</span> '
        'm <span style="font-variant-alternates: '
        'stylistic(a, b)">13</span> '
        'n <span style="font-variant-alternates: '
        'styleset(a a)">14</span> '
        'o <span style="font-variant-alternates: '
        'styleset(a, a)">15</span> '
        'p <span style="font-variant-alternates: '
        'stylistic(a) stylistic(b)">16</span> '
        'q <span style="font-variant-alternates: '
        'swash(&quot;flowing&quot;)">17</span> '
        'r <span style="font-variant-alternates: '
        'stylistic(\\61)">18</span> '
        's <span style="font-variant-alternates: '
        f'stylistic({overlong})">19</span> '
        't <span style="font-variant-alternates: '
        f'styleset({nine})">20</span> '
        'u <span style="font-variant-alternates: '
        'stylistic(--evil)">21</span> '
        'v <span style="font-variant-alternates: '
        'stylistic(normal)">22</span> '
        'w <span style="font-variant-alternates: '
        'foo(bar)">23</span> '
        'x <span style="font-variant-alternates: '
        'bogus">24</span> fim.</p>'
        '<p class="all">y <span style="font-variant: '
        'small-caps petite-caps">25</span> '
        'z <span style="font-variant: '
        'stylistic(salt)">26</span> '
        'aa <span style="font-variant: '
        'small-caps swash(flowing)">27</span> '
        'ab <span style="font-variant: '
        'historical-forms historical-forms">28</span> '
        'ac <span style="font-variant: '
        'none historical-forms">29</span> '
        'ad <span style="font-variant: '
        'normal historical-forms">30</span> '
        'ae <span style="font-variant-alternates: '
        'stylistic(a) stylistic(b)">31</span> fim.</p>',
        ".all { font-variant: small-caps "
        "tabular-nums no-common-ligatures super "
        "traditional full-width historical-forms; }")
    first, second = book.chapters[0].blocks
    # Historical-forms or normal beside another
    # value, inherit/unset/initial/revert, a
    # functional or unknown value, an empty,
    # digit-first, spaced, quoted, escaped,
    # reserved, or overlong name, a comma in a
    # one-name function, a list without commas, a
    # name or function twice, and an overfull list
    # state nothing (1-24 plain text).
    assert [shape for shape in shapes(first)
            if shape[0] == "EpubEmphasis"] == []
    # An unread shorthand states nothing at all —
    # a functional alternates value there included
    # — and the enclosing small caps, tabular
    # figures, ligature setting, position,
    # east-asian setting, and alternates setting
    # stand through it (25-31), as they do through
    # an unread longhand.
    assert shapes(second) == [
        ("EpubEmphasis",
         "y 25 z 26 aa 27 ab 28 ac 29 ad 30 ae 31 fim.",
         frozenset({"small-caps",
                    "numeric:tabular-nums",
                    "ligatures:no-common-ligatures",
                    "variant-position:super",
                    "east-asian:traditional full-width",
                    "alternates:historical-forms"}))]
    html = (_segments_html(first.segments)
            + _segments_html(second.segments))
    assert "petite-caps" not in html
    assert "var(" not in html and "url(" not in html
    assert "example.invalid" not in html
    assert "bogus" not in html and "evil" not in html
    assert "flowing" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.hist { font-variant-alternates: "
            "historical-forms; }"
            ".sw { font-variant-alternates: "
            "swash(flowing); }"
            "</style></head><body>"
            '<p>Um <span class="hist">1</span> e '
            '<span class="hist">a<span '
            'style="font-variant-alternates: normal">b'
            "</span>c</span> e "
            '<span class="sw"><span '
            'style="font-variant: historical-forms">d'
            "</span></span> fim"
            '<p>Sem fechar <span class="hist">2 aberta'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    hist = frozenset({"alternates:historical-forms"})
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", hist),
        ("EpubEmphasis", "a", hist),
        ("EpubEmphasis", "c", hist),
        ("EpubEmphasis", "d", hist),
    ]
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "2 aberta", hist)
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the setting: a hand-built
    # run can only ever produce the canonical
    # declaration, several stated settings get the
    # first usable one in sorted order, and a
    # conflicting, duplicated, overlong, hostile,
    # or reset kind is never emitted. A name at the
    # bound (32 characters, a leading underscore or
    # hyphen) is kept; one past it is not.
    assert _emphasized_html(
        "x", frozenset(
            {"alternates:swash(Flowing) "
             "stylistic(salt)",
             "evil"})) == (
        '<span style="font-variant-alternates: '
        'stylistic(salt) swash(Flowing)">x</span>')
    assert _emphasized_html(
        "x", frozenset({"alternates:HISTORICAL-FORMS"})
        ) == (
        '<span style="font-variant-alternates: '
        'historical-forms">x</span>')
    assert _emphasized_html(
        "x", frozenset({"alternates:swash(flowing)",
                        "alternates:historical-forms"})
        ) == (
        '<span style="font-variant-alternates: '
        'historical-forms">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"alternates:stylistic(" + "a" * 32 + ")"})
        ) == (
        '<span style="font-variant-alternates: '
        "stylistic(" + "a" * 32 + ')">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"alternates:styleset(_a, -b, c-1_d)"})
        ) == (
        '<span style="font-variant-alternates: '
        'styleset(_a, -b, c-1_d)">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"alternates:stylistic(" + "a" * 33 + ")"})
        ) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"alternates:stylistic(a) stylistic(b)"})
        ) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"alternates:historical-forms swash(a)"})
        ) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"alternates:stylistic(a);}</style>"
             "<script>alert(1)</script>"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"alternates:normal"})) == "x"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # The alternates setting, the east-asian
    # setting, the position, the ligatures, the
    # figures, and the small caps compose: each
    # longhand shows as its own fixed declaration.
    assert _emphasized_html(
        "x", frozenset({"small-caps",
                        "numeric:tabular-nums",
                        "ligatures:no-common-ligatures",
                        "variant-position:super",
                        "east-asian:traditional "
                        "full-width",
                        "alternates:historical-forms"})
        ) == (
        '<span style="font-variant-alternates: '
        'historical-forms">'
        '<span style="font-variant-east-asian: '
        'traditional full-width">'
        '<span style="font-variant-position: super">'
        '<span style="font-variant-ligatures: '
        'no-common-ligatures">'
        '<span style="font-variant-numeric: '
        'tabular-nums">'
        '<span style="font-variant-caps: small-caps">'
        "x</span></span></span></span></span></span>")
