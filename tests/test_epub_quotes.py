"""EPUB CSS quotes: the quotation
marks a ``<q>`` shows, outer pair
first, then the nested pairs. The
reader now reads ``quotes`` from
inline styles and the chapter's
stylesheets under the same cascade
as the other stated presentation,
reduced to one canonical
``quotes:<value>`` entry — ``none``,
``auto``, or one to four pairs of
marks drawn only from a fixed set
of quotation characters, carried
as the marks joined by ``|`` — and
shown as the one fixed ``quotes``
declaration those marks name;
``auto`` is the initial value and
rides as stated, so stating it —
or ``initial`` — resets an
inherited value, while
``inherit``/``unset`` state nothing
and keep the enclosing value, as
the property inherits, a hostile
or overlong value states nothing
while the words beside it still
show, and no CSS text reaches the
page. The value only governs the
marks a ``<q>`` shows — marks
typed into the text itself are the
text — so where a passage holds
no ``<q>``, it changes nothing
shown."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_inline_values():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        "<p>Ele disse "
        "<q style=\"quotes: '«' '»' '“' '”'\">"
        "vem cá</q> e "
        '<span style="quotes: none">'
        "<q>sem marcas</q></span> e "
        '<span style="quotes: AUTO">'
        "<q>do navegador</q></span> fim.</p>"
        "<table style=\"quotes: '«' '»'\">"
        "<caption>Legenda <q>um</q></caption>"
        "<tr><td>célula <q>um</q></td></tr></table>",
    ))]))
    block, caption, row = book.chapters[0].blocks
    # The words themselves are never rewritten and
    # gain no marks in the plain text; only the
    # marks a ``<q>`` shows are stated, outer pair
    # first, then the nested pair, canonicalised
    # however the book delimited them. A stated
    # ``auto`` is the initial value and rides as
    # stated, like every other value.
    assert str(block) == (
        "Ele disse vem cá e sem marcas e "
        "do navegador fim.")
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "vem cá",
         frozenset({"q", "quotes:«|»|“|”"})),
        ("EpubEmphasis", "sem marcas",
         frozenset({"q", "quotes:none"})),
        ("EpubEmphasis", "do navegador",
         frozenset({"q", "quotes:auto"})),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="quotes: &quot;«&quot; '
            '&quot;»&quot; &quot;“&quot; '
            '&quot;”&quot;"><q>vem cá</q></span>') in html
    assert ('<span style="quotes: none">'
            "<q>sem marcas</q></span>") in html
    assert ('<span style="quotes: auto">'
            "<q>do navegador</q></span>") in html
    # Stated on the table, the marks are inherited
    # by the caption and the cell inside it.
    marks = frozenset({"quotes:«|»"})
    assert shapes(caption) == [
        ("EpubEmphasis", "Legenda", marks),
        ("str", " ", frozenset()),
        ("EpubEmphasis", "um", marks | {"q"})]
    first = row.cells[0]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula", marks),
        ("str", " ", frozenset()),
        ("EpubEmphasis", "um", marks | {"q"})]


def test_stylesheet_container_links_cells_and_lists():
    book = linked(
        '<div class="pt"><p>Texto <q>um</q>.</p></div>'
        '<p>Texto <a class="pt" href="cap1.xhtml">'
        "nota <q>um</q></a> fim.</p>"
        '<table class="tn"><caption class="pt">'
        "Legenda um</caption>"
        '<tr class="pt">'
        "<td>célula um</td>"
        '<td><span class="tn">célula um</span></td>'
        "</tr></table>"
        '<ul class="pt"><li>item um</li>'
        '<li class="tn">item dois</li></ul>',
        '.pt { quotes: "«" "»" "“" "”"; }'
        ".tn { quotes: none; }")
    block, linked_block, caption, row, item, reset = (
        book.chapters[0].blocks)
    # Stated on the container around the prose, the
    # marks are inherited by the paragraph inside
    # it, and no further.
    marks = frozenset({"quotes:«|»|“|”"})
    none = frozenset({"quotes:none"})
    assert shapes(block) == [
        ("EpubEmphasis", "Texto", marks),
        ("str", " ", frozenset()),
        ("EpubEmphasis", "um", marks | {"q"}),
        ("EpubEmphasis", ".", marks)]
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota", marks), ("um", marks | {"q"})]
    # Marks stated on the caption itself replace
    # the table's; marks stated on the row are
    # inherited by its cells, and a nearer stated
    # ``none`` in a cell resets them for that
    # cell's words.
    assert shapes(caption) == [
        ("EpubEmphasis", "Legenda um", marks)]
    first, second = row.cells
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula um", marks)]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in second.segments] == [
        ("EpubEmphasis", "célula um", none)]
    # Stated on the list, the marks are inherited
    # by its items; an item stating ``none``
    # resets them for its own words.
    assert shapes(item) == [
        ("EpubEmphasis", "item um", marks)]
    assert shapes(reset) == [
        ("EpubEmphasis", "item dois", none)]


def test_cascade_specificity_and_important():
    book = linked(
        '<p>a <span class="x" '
        'style="quotes: none">1</span> '
        'b <span class="y" '
        'style="quotes: none">2</span> '
        'c <span class="y" style="quotes: '
        'none !important">3</span> '
        'd <span>4</span> e <span class="c">5</span> '
        'f <span class="c" id="i">6</span> '
        "g <span style=\"quotes: '«' '»'; "
        'quotes: bogus; '
        'quotes: none">7</span> '
        "h <span style=\"quotes: '«' '»'; "
        "background: url(https://example.invalid/x)\">8"
        "</span> fim.</p>"
        '<p class="tn">i <span class="z" '
        'style="quotes: inherit">9</span> '
        'j <span class="inh">10</span> fim.</p>',
        '.x { quotes: "«" "»"; }'
        '.y { quotes: "«" "»" !important; }'
        'span { quotes: "«" "»"; }'
        ".c { quotes: auto; }"
        '#i { quotes: "“" "”"; }'
        ".tn { quotes: none; }"
        '.z { quotes: "“" "”"; }'
        ".inh { quotes: inherit; }")
    block, kept = book.chapters[0].blocks
    # Inline beats the normal rule (1); sheet
    # !important beats a normal inline (2);
    # inline !important beats everything (3).
    # Specificity: element (4), class over
    # element (5), id over class (6). The last
    # valid declaration wins (7); the valid
    # declaration beside a hostile one counts (8).
    marks = frozenset({"quotes:«|»"})
    none = frozenset({"quotes:none"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", none),
        ("EpubEmphasis", "2", marks),
        ("EpubEmphasis", "3", none),
        ("EpubEmphasis", "4", marks),
        ("EpubEmphasis", "5",
         frozenset({"quotes:auto"})),
        ("EpubEmphasis", "6",
         frozenset({"quotes:“|”"})),
        ("EpubEmphasis", "7", none),
        ("EpubEmphasis", "8", marks),
    ]
    # A stated ``inherit`` keeps the enclosing
    # ``none`` and still wins the cascade: inline
    # over the class rule (9), and by class
    # specificity over the element rule (10) —
    # neither competing pair of marks is taken.
    assert shapes(kept) == [
        ("EpubEmphasis", "i 9 j 10 fim.", none)]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_inheritance_initial_reset_and_restore():
    book = linked(
        '<p>a <span class="pt">1<span class="tn">2'
        "</span>3</span> b "
        '<span class="tn">'
        "<span style=\"quotes: '“' '”'\">4</span>"
        "</span> c "
        '<span class="pt">'
        '<span style="quotes: initial">5</span>'
        '<span style="quotes: inherit">6</span>'
        '<span style="quotes: unset">7</span>'
        "</span> fim.</p>",
        '.pt { quotes: "«" "»"; }'
        ".tn { quotes: none; }")
    block = book.chapters[0].blocks[0]
    # A stated ``none`` (2) replaces the inherited
    # marks for its own words, and the enclosing
    # marks resume after it (3), as the property
    # inherits; stated marks (4) replace the
    # carried value rather than stacking with it.
    # ``initial`` (5) states the initial ``auto``
    # and resets likewise, riding as stated, while
    # ``inherit``/``unset`` (6-7) state nothing,
    # so the enclosing marks are kept through them.
    marks = frozenset({"quotes:«|»"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", marks),
        ("EpubEmphasis", "2",
         frozenset({"quotes:none"})),
        ("EpubEmphasis", "3", marks),
        ("EpubEmphasis", "4",
         frozenset({"quotes:“|”"})),
        ("EpubEmphasis", "5",
         frozenset({"quotes:auto"})),
        ("EpubEmphasis", "67", marks),
    ]


def test_allowlisted_values_only():
    book = linked(
        '<p>a <span class="a">1</span> '
        'b <span class="b">2</span> '
        'c <span class="c">3</span> '
        'd <span class="d">4</span> '
        'e <span class="e">5</span> '
        'f <span class="f">6</span> '
        'g <span class="g">7</span> '
        'h <span class="h">8</span> fim.</p>',
        '.a { quotes: "«" "»"; }'
        ".b { quotes: '“' '”' '‘' '’'; }"
        '.c { quotes: "„" "“" "‚" "‘"; }'
        '.d { quotes: "「" "」" "『" "』"; }'
        '.e { quotes: "〈" "〉" "《" "》"; }'
        ".f { quotes: '\"' '\"' \"'\" \"'\"; }"
        '.g { quotes: "‹" "›" "««" "»»"; }'
        '.h { quotes: "«" "»" "“" "”" '
        '"‘" "’" "‹" "›"; }')
    block = book.chapters[0].blocks[0]
    # Only ``none``, ``auto``, and one to four
    # pairs of one- or two-character marks from
    # the fixed quotation-character set — either
    # delimiter, straight quotes included (6),
    # two-character marks included (7), the
    # four-pair bound itself included (8) — are
    # carried, canonicalised to the marks joined
    # by ``|``.
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1",
         frozenset({"quotes:«|»"})),
        ("EpubEmphasis", "2",
         frozenset({"quotes:“|”|‘|’"})),
        ("EpubEmphasis", "3",
         frozenset({"quotes:„|“|‚|‘"})),
        ("EpubEmphasis", "4",
         frozenset({"quotes:「|」|『|』"})),
        ("EpubEmphasis", "5",
         frozenset({"quotes:〈|〉|《|》"})),
        ("EpubEmphasis", "6",
         frozenset({"quotes:\"|\"|'|'"})),
        ("EpubEmphasis", "7",
         frozenset({"quotes:‹|›|««|»»"})),
        ("EpubEmphasis", "8",
         frozenset({"quotes:«|»|“|”|‘|’|‹|›"})),
    ]
    html = _segments_html(block.segments)
    # Straight-quote marks are rebuilt with the
    # other delimiter, so the declaration stays
    # the one fixed form.
    assert ('<span style="quotes: \'"\' \'"\' '
            '&quot;\'&quot; &quot;\'&quot;">'
            "6</span>") in html


def test_unread_values_state_nothing():
    book = linked(
        '<p>a <span class="a">1</span> '
        'b <span class="b">2</span> '
        'c <span class="c">3</span> '
        'd <span class="d">4</span> '
        'e <span class="e">5</span> '
        'f <span class="f">6</span> '
        'g <span class="g">7</span> '
        'h <span class="h">8</span> '
        'i <span class="i">9</span> '
        'j <span class="j">10</span> '
        'k <span class="k">11</span> '
        'l <span class="l">12</span> '
        'm <span class="m">13</span> '
        'n <span class="n">14</span> '
        'o <span class="o">15</span> '
        'p <span class="p">16</span> '
        'q <span class="q">17</span> '
        'r <span class="r">18</span> fim.</p>'
        '<p class="pt">s <span class="a">19</span> '
        't <span class="f">20</span> fim.</p>',
        '.pt { quotes: "«" "»"; }'
        '.a { quotes: "«" "»" "“"; }'
        '.b { quotes: "«" "»" "“" "”" '
        '"‘" "’" "‹" "›" "«" "»"; }'
        '.c { quotes: "«««" "»»»"; }'
        '.d { quotes: "" ""; }'
        '.e { quotes: "x" "y"; }'
        ".f { quotes: var(--evil); }"
        '.g { quotes: calc("«"); }'
        '.h { quotes: url(https://example.invalid/x); }'
        '.i { quotes: "\\201C" "\\201D"; }'
        ".j { quotes: « »; }"
        '.k { quotes: none "«" "»"; }'
        '.l { quotes: auto none; }'
        ".m { quotes: revert; }"
        '.n { quotes: "<script>" "</script>"; }'
        '.o { quotes: "«""»"; }'
        '.p { quotes: "«" "»" bogus; }'
        '.q { -epub-quotes: "«" "»"; }'
        ".r { quotes: '«' \"»\"; }")
    first, second = book.chapters[0].blocks
    # An odd count (1), a fifth pair (2), a
    # longer or empty string (3-4), marks outside
    # the fixed set (5, 14), functional values
    # (6-8), escapes (9), unquoted marks (10), a
    # keyword beside the marks or another keyword
    # (11-12), ``revert`` (13), strings with no
    # whitespace between them (15), a word beside
    # the marks (16), and a vendor-prefixed
    # spelling (17) state nothing (1-17 plain
    # text). Mixed delimiters are the book's own
    # choice and read as stated (18).
    assert [shape for shape in shapes(first)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "18",
         frozenset({"quotes:«|»"}))]
    # An unread value states nothing at all: the
    # inherited marks stand through it (19-20).
    assert shapes(second) == [
        ("EpubEmphasis",
         "s 19 t 20 fim.",
         frozenset({"quotes:«|»"}))]
    html = (_segments_html(first.segments)
            + _segments_html(second.segments))
    assert "var(" not in html and "url(" not in html
    assert "example.invalid" not in html
    assert "bogus" not in html
    assert "<script>" not in html
    assert "-epub" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.pt { quotes: \"«\" \"»\"; }"
            "</style></head><body>"
            '<p>Um <span class="pt">1</span> e '
            '<span class="pt">a<span '
            'style="quotes: none">b'
            "</span>c</span> e "
            '<span class="pt">d<span '
            'style="quotes: initial">e'
            "</span>f</span> e "
            '<span class="pt"><span '
            'style="quotes: inherit">g</span></span> fim'
            "<table><caption style=\"quotes: '«' '»'\">"
            "Legenda um</caption>"
            "<tr><td>célula um</td></tr></table>"
            '<p>Sem fechar <span class="pt">2 aberta'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    marks = frozenset({"quotes:«|»"})
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", marks),
        ("EpubEmphasis", "a", marks),
        ("EpubEmphasis", "b",
         frozenset({"quotes:none"})),
        ("EpubEmphasis", "c", marks),
        # ``initial`` states the initial
        # ``auto``, so e resets to it
        # between d and f.
        ("EpubEmphasis", "d", marks),
        ("EpubEmphasis", "e",
         frozenset({"quotes:auto"})),
        ("EpubEmphasis", "f", marks),
        ("EpubEmphasis", "g", marks),
    ]
    # A caption stated with marks in the HTML
    # fallback carries them on its own words.
    assert shapes(blocks[1]) == [
        ("EpubEmphasis", "Legenda um", marks)]
    assert shapes(blocks[-2])[-1] == (
        "EpubEmphasis", "2 aberta", marks)
    assert shapes(blocks[-1]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the value: a hand-built
    # run can only ever produce the one fixed
    # declaration the canonical marks name,
    # several stated values get the first usable
    # one in sorted order, and an odd count, a
    # fifth pair, a mark outside the set, the
    # book's quoted CSS text, or a hostile kind
    # is never emitted, while ``none``, ``auto``,
    # and the canonical marks are emitted as
    # stated however they were cased; a forged
    # ``initial`` marker emits that same ``auto``.
    assert _emphasized_html(
        "x", frozenset(
            {"quotes:«|»", "evil"})) == (
        '<span style="quotes: &quot;«&quot; '
        '&quot;»&quot;">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"q", "quotes:«|»"})) == (
        '<span style="quotes: &quot;«&quot; '
        '&quot;»&quot;"><q>x</q></span>')
    assert _emphasized_html(
        "x", frozenset(
            {"quotes:NONE"})) == (
        '<span style="quotes: none">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"quotes:none",
             "quotes:«|»"})) == (
        '<span style="quotes: none">x</span>')
    assert _emphasized_html(
        "x", frozenset({"quotes:«"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"quotes:«|»|“"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"quotes:«|»|“|”|‘|’|‹|›|«|»"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"quotes:«««|»»»"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"quotes:x|y"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {'quotes:"«" "»"'})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"quotes:«|»;} </style>"
             "<script>alert(1)</script>"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"quotes:var(--evil)"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"quotes:auto"})) == (
        '<span style="quotes: auto">x</span>')
    assert _emphasized_html(
        "x", frozenset({"quotes:initial"})) == (
        '<span style="quotes: auto">x</span>')
    assert _emphasized_html(
        "x", frozenset({"quotes:inherit"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"quotes:unset"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"quotes:revert"})) == "x"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # Straight-quote marks are rebuilt with the
    # other delimiter, and a two-character mark
    # holding both straight quotes with that
    # quote escaped, so the declaration stays
    # the one fixed form.
    assert _emphasized_html(
        "x", frozenset({"quotes:\"|'"})) == (
        "<span style=\"quotes: '\"' "
        "&quot;'&quot;\">x</span>")
    assert _emphasized_html(
        "x", frozenset({"quotes:\"'|'\""})) == (
        '<span style="quotes: &quot;\\&quot;\'&quot; '
        '&quot;\'\\&quot;&quot;">x</span>')
    # The quotes value and the text-size-adjust
    # value compose: each longhand shows as its
    # own fixed declaration.
    assert _emphasized_html(
        "x", frozenset({"text-size-adjust:150%",
                        "quotes:«|»"})) == (
        '<span style="quotes: &quot;«&quot; '
        '&quot;»&quot;">'
        '<span style="text-size-adjust: 150%">'
        "x</span></span>")
