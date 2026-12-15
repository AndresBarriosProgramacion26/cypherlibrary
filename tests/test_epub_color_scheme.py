"""EPUB CSS color-scheme: which colour
scheme the book states a passage is
designed for — a dark panel, a light
form, a passage supporting both. The
reader now reads ``color-scheme`` from
inline styles and the chapter's
stylesheets under the same cascade as
the other stated presentation, reduced
to one canonical
``color-scheme:<value>`` entry — only
``normal``, ``light``, ``dark``,
``light dark``, ``dark light``, ``only
light``, or ``only dark`` — and shown
as the one fixed ``color-scheme``
declaration that value names;
``normal`` is the initial value and
rides as stated, so stating it — or
``initial`` — resets a carried scheme,
while ``inherit``/``unset`` state
nothing and keep the enclosing value,
as the property inherits, a hostile
value states nothing while the words
beside it still show, and no CSS text
reaches the page. The value only tells
the browser which scheme to draw the
browser-drawn parts inside the passage
in — form controls and system colours
— it does not itself recolour the
book's text or background, no scheme
is invented by the reader, and the
reader's own controls and theme
outside the passage are unaffected —
so where the passage holds no such
part it changes nothing shown."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book

DARK = frozenset({"color-scheme:dark"})
LIGHT = frozenset({"color-scheme:light"})
BOTH = frozenset({"color-scheme:light dark"})
DARK_FIRST = frozenset({"color-scheme:dark light"})
ONLY_LIGHT = frozenset({"color-scheme:only light"})
ONLY_DARK = frozenset({"color-scheme:only dark"})
NORMAL = frozenset({"color-scheme:normal"})


def test_inline_values():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        "<p>Painel "
        '<span style="color-scheme: dark">'
        "trecho escuro</span> e "
        '<span style="color-scheme: LIGHT">'
        "formulário claro</span> e "
        '<span style="color-scheme: light   dark">'
        "ambos os esquemas</span> e "
        '<span style="color-scheme: only light">'
        "só claro</span> e "
        '<span style="color-scheme: NORMAL">'
        "esquema da página</span> fim.</p>"
        '<table style="color-scheme: dark">'
        "<caption>Legenda um</caption>"
        "<tr><td>célula um</td></tr></table>",
    ))]))
    block, caption, row = book.chapters[0].blocks
    # The words themselves are never rewritten;
    # only the colour scheme is stated,
    # canonicalised however the book cased or
    # spaced it, the words joined by one space.
    # A stated ``normal`` is the initial value
    # and rides as stated, like every other
    # value.
    assert str(block) == (
        "Painel trecho escuro e "
        "formulário claro e "
        "ambos os esquemas e "
        "só claro e "
        "esquema da página fim.")
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "trecho escuro", DARK),
        ("EpubEmphasis", "formulário claro", LIGHT),
        ("EpubEmphasis", "ambos os esquemas", BOTH),
        ("EpubEmphasis", "só claro", ONLY_LIGHT),
        ("EpubEmphasis", "esquema da página", NORMAL),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="color-scheme: dark">'
            "trecho escuro</span>") in html
    assert ('<span style="color-scheme: light">'
            "formulário claro</span>") in html
    assert ('<span style="color-scheme: light dark">'
            "ambos os esquemas</span>") in html
    assert ('<span style="color-scheme: only light">'
            "só claro</span>") in html
    assert ('<span style="color-scheme: normal">'
            "esquema da página</span>") in html
    # Stated on the table, the scheme rides the
    # runs inside it — the caption and the cell
    # — until the table closes, as the property
    # inherits.
    assert shapes(caption) == [
        ("EpubEmphasis", "Legenda um", DARK)]
    first = row.cells[0]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula um", DARK)]


def test_stylesheet_container_links_cells_and_lists():
    book = linked(
        '<div class="keep"><p>Texto um.</p></div>'
        '<p>Texto <a class="keep" href="cap1.xhtml">'
        "nota um</a> fim.</p>"
        '<table class="sys"><caption class="keep">'
        "Legenda um</caption>"
        '<tr class="keep">'
        "<td>célula um</td>"
        '<td><span class="sys">célula um</span></td>'
        "</tr></table>"
        '<ul class="keep"><li>item um</li>'
        '<li class="red">item dois</li></ul>',
        ".keep { color-scheme: dark; }"
        ".red { color-scheme: light; }"
        ".sys { color-scheme: normal; }")
    block, linked_block, caption, row, item, reset = (
        book.chapters[0].blocks)
    # Stated on the container around the prose, the
    # scheme rides the paragraph inside it, and no
    # further.
    assert shapes(block) == [
        ("EpubEmphasis", "Texto um.", DARK)]
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um", DARK)]
    # A scheme stated on the caption itself
    # replaces the table's; one stated on the row
    # rides its cells, and a nearer stated
    # ``normal`` in a cell resets it for that
    # cell's words.
    assert shapes(caption) == [
        ("EpubEmphasis", "Legenda um", DARK)]
    first, second = row.cells
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula um", DARK)]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in second.segments] == [
        ("EpubEmphasis", "célula um", NORMAL)]
    # Stated on the list, the scheme rides its
    # items; an item stating ``light`` replaces
    # it for its own words.
    assert shapes(item) == [
        ("EpubEmphasis", "item um", DARK)]
    assert shapes(reset) == [
        ("EpubEmphasis", "item dois", LIGHT)]


def test_cascade_specificity_and_important():
    book = linked(
        '<p>a <span class="x" '
        'style="color-scheme: normal">1</span> '
        'b <span class="y" '
        'style="color-scheme: normal">2</span> '
        'c <span class="y" '
        'style="color-scheme: normal !important">3</span> '
        'd <span>4</span> e <span class="c">5</span> '
        'f <span class="c" id="i">6</span> '
        'g <span style="color-scheme: dark; '
        'color-scheme: bogus; '
        'color-scheme: light">7</span> '
        'h <span style="color-scheme: dark; '
        'background: url(https://example.invalid/x)">8'
        "</span> fim.</p>"
        '<p class="keep">i <span class="z" '
        'style="color-scheme: inherit">9</span> '
        'j <span class="inh">10</span> '
        'k <span class="z" '
        'style="color-scheme: unset">11</span> '
        'l <span class="uns" '
        'style="color-scheme: light">12</span> fim.</p>',
        ".x { color-scheme: dark; }"
        ".y { color-scheme: dark !important; }"
        "span { color-scheme: dark; }"
        ".c { color-scheme: normal; }"
        "#i { color-scheme: light; }"
        ".keep { color-scheme: dark; }"
        ".z { color-scheme: light; }"
        ".inh { color-scheme: inherit; }"
        ".uns { color-scheme: unset !important; }")
    block, kept = book.chapters[0].blocks
    # Inline beats the normal rule (1); sheet
    # !important beats a normal inline (2);
    # inline !important beats everything (3).
    # Specificity: element (4), class over
    # element (5), id over class (6). The last
    # valid declaration wins (7); the valid
    # declaration beside a hostile one counts (8).
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", NORMAL),
        ("EpubEmphasis", "2", DARK),
        ("EpubEmphasis", "3", NORMAL),
        ("EpubEmphasis", "4", DARK),
        ("EpubEmphasis", "5", NORMAL),
        ("EpubEmphasis", "6", LIGHT),
        ("EpubEmphasis", "7", LIGHT),
        ("EpubEmphasis", "8", DARK),
    ]
    # A stated ``inherit`` keeps the enclosing
    # ``dark`` and still wins the cascade:
    # inline over the class rule (9), and by
    # class specificity over the element rule
    # (10) — neither competing scheme is taken.
    # A stated ``unset`` keeps the enclosing
    # value the same way, as the property
    # inherits: inline over the class rule
    # (11), and sheet !important over a normal
    # inline (12).
    assert [shape for shape in shapes(kept)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "i 9 j 10 k 11 l 12 fim.", DARK),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_carried_initial_unset_reset_and_restore():
    book = linked(
        '<p>a <span class="keep">1<span class="sys">2'
        "</span>3</span> b "
        '<span class="sys">'
        '<span style="color-scheme: light">4</span>'
        "</span> c "
        '<span class="keep">'
        '<span style="color-scheme: initial">5</span>'
        '<span style="color-scheme: inherit">6</span>'
        '<span style="color-scheme: unset">7</span>'
        '<span style="color-scheme: only dark">8</span>'
        '<span style="color-scheme: dark light">9</span>'
        "</span> fim.</p>",
        ".keep { color-scheme: dark; }"
        ".sys { color-scheme: normal; }")
    block = book.chapters[0].blocks[0]
    # A stated ``normal`` (2) replaces the carried
    # ``dark`` for its own words, and the
    # enclosing value resumes after it (3), as
    # the value rides inside the element stating
    # it; a stated ``light`` (4) replaces the
    # carried value rather than stacking with
    # it. ``initial`` (5) states the initial
    # ``normal`` and resets likewise, riding as
    # stated, ``inherit`` (6) and ``unset`` (7)
    # state nothing so the enclosing ``dark``
    # is kept through them, as the property
    # inherits, and ``only dark`` (8) and
    # ``dark light`` (9) ride as the schemes
    # they name, in the order stated.
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", DARK),
        ("EpubEmphasis", "2", NORMAL),
        ("EpubEmphasis", "3", DARK),
        ("EpubEmphasis", "4", LIGHT),
        ("EpubEmphasis", "5", NORMAL),
        ("EpubEmphasis", "67", DARK),
        ("EpubEmphasis", "8", ONLY_DARK),
        ("EpubEmphasis", "9", DARK_FIRST),
    ]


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
        'n <span class="n">14</span> fim.</p>'
        '<p class="keep">o <span class="a">15</span> '
        'p <span class="e">16</span> fim.</p>',
        ".keep { color-scheme: dark; }"
        ".a { color-scheme: sepia; }"
        ".b { color-scheme: only; }"
        ".c { color-scheme: light light; }"
        ".d { color-scheme: only light dark; }"
        ".e { color-scheme: var(--evil); }"
        ".f { color-scheme: revert; }"
        ".g { color-scheme: "
        "url(https://example.invalid/x); }"
        '.h { color-scheme: "dark"; }'
        ".i { -webkit-color-scheme: dark; }"
        ".j { color-scheme: bogus; }"
        ".k { color-scheme: DARK; }"
        ".l { color-scheme: normal light; }"
        ".m { color-scheme: light only; }"
        ".n { color-scheme: light dark light; }")
    first, second = book.chapters[0].blocks
    # A custom scheme name (1), ``only`` alone
    # (2) or beside both schemes (4), a scheme
    # twice (3), functional values (5, 7),
    # ``revert`` (6), a quoted scheme (8), a
    # vendor-prefixed spelling (9), an unknown
    # keyword (10), ``normal`` beside another
    # word (12), ``only`` after the scheme
    # (13), and a scheme stated three times
    # (14) state nothing (1-10, 12-14 plain
    # text). Casing is the book's own choice
    # and reads as stated (11).
    assert [shape for shape in shapes(first)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "11", DARK)]
    # An unread value states nothing at all: the
    # carried value stands through it (15-16).
    assert shapes(second) == [
        ("EpubEmphasis", "o 15 p 16 fim.", DARK)]
    html = (_segments_html(first.segments)
            + _segments_html(second.segments))
    assert "var(" not in html and "url(" not in html
    assert "example.invalid" not in html
    assert "bogus" not in html and "sepia" not in html
    assert "-webkit" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.keep { color-scheme: dark; }"
            "</style></head><body>"
            '<p>Um <span class="keep">1</span> e '
            '<span class="keep">a<span '
            'style="color-scheme: light">b'
            "</span>c</span> e "
            '<span class="keep">d<span '
            'style="color-scheme: initial">e'
            "</span>f</span> e "
            '<span class="keep">g<span '
            'style="color-scheme: unset">h'
            "</span>i</span> e "
            '<span class="keep"><span '
            'style="color-scheme: inherit">j</span></span> e '
            '<span class="keep">k<span '
            'style="color-scheme: light dark">l'
            "</span>m</span> fim"
            '<table><caption style="color-scheme: dark">'
            "Legenda um</caption>"
            "<tr><td>célula um</td></tr></table>"
            '<p>Sem fechar <span class="keep">2 aberta'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", DARK),
        ("EpubEmphasis", "a", DARK),
        ("EpubEmphasis", "b", LIGHT),
        ("EpubEmphasis", "c", DARK),
        # ``initial`` states the initial
        # ``normal``, so e resets to it between
        # its enclosing ``dark`` words, while
        # ``unset`` and ``inherit`` keep the
        # enclosing value (h, j), as the
        # property inherits, and a two-word
        # value rides through the HTML fallback
        # the same way (l).
        ("EpubEmphasis", "d", DARK),
        ("EpubEmphasis", "e", NORMAL),
        ("EpubEmphasis", "f", DARK),
        ("EpubEmphasis", "ghi", DARK),
        ("EpubEmphasis", "j", DARK),
        ("EpubEmphasis", "k", DARK),
        ("EpubEmphasis", "l", BOTH),
        ("EpubEmphasis", "m", DARK),
    ]
    # A caption stated with the scheme in the HTML
    # fallback carries it on its own words.
    assert shapes(blocks[1]) == [
        ("EpubEmphasis", "Legenda um", DARK)]
    assert shapes(blocks[-2])[-1] == (
        "EpubEmphasis", "2 aberta", DARK)
    assert shapes(blocks[-1]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the value: a hand-built
    # run can only ever produce the one fixed
    # declaration the allowlisted value names,
    # several stated values get the first usable
    # one in sorted order, and a custom scheme
    # name, ``only`` alone or beside both
    # schemes, a scheme twice, or a hostile kind
    # is never emitted, while each allowlisted
    # value is emitted as stated however it was
    # cased or spaced; a forged ``initial``
    # marker emits that same ``normal``, and
    # forged ``inherit``/``unset`` markers emit
    # nothing, as the property inherits.
    assert _emphasized_html(
        "x", frozenset(
            {"color-scheme:dark", "evil"})) == (
        '<span style="color-scheme: dark">'
        "x</span>")
    assert _emphasized_html(
        "x", frozenset(
            {"color-scheme:  LIGHT   DARK "})) == (
        '<span style="color-scheme: light dark">'
        "x</span>")
    assert _emphasized_html(
        "x", frozenset(
            {"color-scheme:light",
             "color-scheme:dark",
             "color-scheme:normal"})) == (
        '<span style="color-scheme: dark">'
        "x</span>")
    assert _emphasized_html(
        "x", frozenset(
            {"color-scheme:sepia"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"color-scheme:only"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"color-scheme:light light"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"color-scheme:only light dark"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"color-scheme:dark;} </style>"
             "<script>alert(1)</script>"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"color-scheme:url(https://example.invalid/x)"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"color-scheme:only dark"})) == (
        '<span style="color-scheme: only dark">'
        "x</span>")
    assert _emphasized_html(
        "x", frozenset(
            {"color-scheme:normal"})) == (
        '<span style="color-scheme: normal">'
        "x</span>")
    assert _emphasized_html(
        "x", frozenset(
            {"color-scheme:initial"})) == (
        '<span style="color-scheme: normal">'
        "x</span>")
    assert _emphasized_html(
        "x", frozenset(
            {"color-scheme:unset"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"color-scheme:inherit"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"color-scheme:revert"})) == "x"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # The color-scheme value and the quotes,
    # forced-color-adjust, print-color-adjust,
    # and accent-color values compose: each
    # longhand shows as its own fixed
    # declaration.
    assert _emphasized_html(
        "x", frozenset({"quotes:«|»",
                        "color-scheme:dark"})) == (
        '<span style="color-scheme: dark">'
        '<span style="quotes: &quot;«&quot; '
        '&quot;»&quot;">x</span></span>')
    assert _emphasized_html(
        "x", frozenset({"forced-color-adjust:none",
                        "color-scheme:dark"})) == (
        '<span style="color-scheme: dark">'
        '<span style="forced-color-adjust: none">'
        "x</span></span>")
    assert _emphasized_html(
        "x", frozenset({"print-color-adjust:exact",
                        "color-scheme:dark"})) == (
        '<span style="color-scheme: dark">'
        '<span style="print-color-adjust: exact">'
        "x</span></span>")
    assert _emphasized_html(
        "x", frozenset({"accent-color:teal",
                        "color-scheme:dark"})) == (
        '<span style="color-scheme: dark">'
        '<span style="accent-color: teal">'
        "x</span></span>")
