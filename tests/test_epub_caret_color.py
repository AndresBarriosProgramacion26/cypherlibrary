"""EPUB CSS caret-color: the colour the
book states for the text cursor inside a
passage — the blinking insertion point in
a workbook answer field or a form the
book carries. The reader now reads
``caret-color`` from inline styles and
the chapter's stylesheets under the same
cascade as the other stated presentation,
reduced to one canonical
``caret-color:<value>`` entry — ``auto``
or one allowlisted colour, an allowlisted
named colour, ``currentcolor``, or
lowercase ``#rrggbb``, the same bounded
subset the text and decoration colours are
read in — and shown as the one fixed
``caret-color`` declaration that value
names; ``auto`` is the initial value and
rides as stated, so stating it — or
``initial`` — resets a carried colour,
while ``inherit``/``unset`` state nothing
and keep the enclosing value, as the
property inherits, a hostile value states
nothing while the words beside it still
show, and no CSS text reaches the page.
The value only colours the text cursor in
editable fields rendered inside the passage
— no colour is invented by the reader,
and the reader's own fields outside the
passage are unaffected — so where the
passage holds no editable field it changes
nothing shown."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book

TEAL = frozenset({"caret-color:teal"})
CRIMSON = frozenset({"caret-color:crimson"})
AUTO = frozenset({"caret-color:auto"})
HEX = frozenset({"caret-color:#00ff88"})


def test_inline_values():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        "<p>Formulário "
        '<span style="caret-color: teal">'
        "campo de resposta</span> e "
        '<span style="caret-color: CRIMSON">'
        "cursor vermelho</span> e "
        '<span style="caret-color: #0F8">'
        "cursor verde</span> e "
        '<span style="caret-color: AUTO">'
        "cursor do navegador</span> fim.</p>"
        '<table style="caret-color: teal">'
        "<caption>Legenda um</caption>"
        "<tr><td>célula um</td></tr></table>",
    ))]))
    block, caption, row = book.chapters[0].blocks
    # The words themselves are never rewritten;
    # only the caret colour is stated,
    # canonicalised however the book cased it,
    # a short hex value re-emitted as lowercase
    # ``#rrggbb``. A stated ``auto`` is the
    # initial value and rides as stated, like
    # every other value.
    assert str(block) == (
        "Formulário campo de resposta e "
        "cursor vermelho e "
        "cursor verde e "
        "cursor do navegador fim.")
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "campo de resposta", TEAL),
        ("EpubEmphasis", "cursor vermelho", CRIMSON),
        ("EpubEmphasis", "cursor verde", HEX),
        ("EpubEmphasis", "cursor do navegador", AUTO),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="caret-color: teal">'
            "campo de resposta</span>") in html
    assert ('<span style="caret-color: crimson">'
            "cursor vermelho</span>") in html
    assert ('<span style="caret-color: #00ff88">'
            "cursor verde</span>") in html
    assert ('<span style="caret-color: auto">'
            "cursor do navegador</span>") in html
    # Stated on the table, the colour rides the
    # runs inside it — the caption and the cell
    # — until the table closes, as the property
    # inherits.
    assert shapes(caption) == [
        ("EpubEmphasis", "Legenda um", TEAL)]
    first = row.cells[0]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula um", TEAL)]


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
        ".keep { caret-color: teal; }"
        ".red { caret-color: crimson; }"
        ".sys { caret-color: auto; }")
    block, linked_block, caption, row, item, reset = (
        book.chapters[0].blocks)
    # Stated on the container around the prose, the
    # colour rides the paragraph inside it, and no
    # further.
    assert shapes(block) == [
        ("EpubEmphasis", "Texto um.", TEAL)]
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um", TEAL)]
    # A colour stated on the caption itself
    # replaces the table's; one stated on the row
    # rides its cells, and a nearer stated
    # ``auto`` in a cell resets it for that
    # cell's words.
    assert shapes(caption) == [
        ("EpubEmphasis", "Legenda um", TEAL)]
    first, second = row.cells
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula um", TEAL)]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in second.segments] == [
        ("EpubEmphasis", "célula um", AUTO)]
    # Stated on the list, the colour rides its
    # items; an item stating ``crimson`` replaces
    # it for its own words.
    assert shapes(item) == [
        ("EpubEmphasis", "item um", TEAL)]
    assert shapes(reset) == [
        ("EpubEmphasis", "item dois", CRIMSON)]


def test_cascade_specificity_and_important():
    book = linked(
        '<p>a <span class="x" '
        'style="caret-color: auto">1</span> '
        'b <span class="y" '
        'style="caret-color: auto">2</span> '
        'c <span class="y" '
        'style="caret-color: auto !important">3</span> '
        'd <span>4</span> e <span class="c">5</span> '
        'f <span class="c" id="i">6</span> '
        'g <span style="caret-color: teal; '
        'caret-color: bogus; '
        'caret-color: crimson">7</span> '
        'h <span style="caret-color: teal; '
        'background: url(https://example.invalid/x)">8'
        "</span> fim.</p>"
        '<p class="keep">i <span class="z" '
        'style="caret-color: inherit">9</span> '
        'j <span class="inh">10</span> '
        'k <span class="z" '
        'style="caret-color: unset">11</span> '
        'l <span class="uns" '
        'style="caret-color: crimson">12</span> fim.</p>',
        ".x { caret-color: teal; }"
        ".y { caret-color: teal !important; }"
        "span { caret-color: teal; }"
        ".c { caret-color: auto; }"
        "#i { caret-color: crimson; }"
        ".keep { caret-color: teal; }"
        ".z { caret-color: crimson; }"
        ".inh { caret-color: inherit; }"
        ".uns { caret-color: unset !important; }")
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
        ("EpubEmphasis", "1", AUTO),
        ("EpubEmphasis", "2", TEAL),
        ("EpubEmphasis", "3", AUTO),
        ("EpubEmphasis", "4", TEAL),
        ("EpubEmphasis", "5", AUTO),
        ("EpubEmphasis", "6", CRIMSON),
        ("EpubEmphasis", "7", CRIMSON),
        ("EpubEmphasis", "8", TEAL),
    ]
    # A stated ``inherit`` keeps the enclosing
    # ``teal`` and still wins the cascade:
    # inline over the class rule (9), and by
    # class specificity over the element rule
    # (10) — neither competing colour is taken.
    # A stated ``unset`` keeps the enclosing
    # value the same way, as the property
    # inherits: inline over the class rule
    # (11), and sheet !important over a normal
    # inline (12).
    assert [shape for shape in shapes(kept)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "i 9 j 10 k 11 l 12 fim.", TEAL),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_carried_initial_unset_reset_and_restore():
    book = linked(
        '<p>a <span class="keep">1<span class="sys">2'
        "</span>3</span> b "
        '<span class="sys">'
        '<span style="caret-color: crimson">4</span>'
        "</span> c "
        '<span class="keep">'
        '<span style="caret-color: initial">5</span>'
        '<span style="caret-color: inherit">6</span>'
        '<span style="caret-color: unset">7</span>'
        '<span style="caret-color: currentcolor">8</span>'
        "</span> fim.</p>",
        ".keep { caret-color: teal; }"
        ".sys { caret-color: auto; }")
    block = book.chapters[0].blocks[0]
    # A stated ``auto`` (2) replaces the carried
    # ``teal`` for its own words, and the
    # enclosing value resumes after it (3), as
    # the value rides inside the element stating
    # it; a stated ``crimson`` (4) replaces the
    # carried value rather than stacking with
    # it. ``initial`` (5) states the initial
    # ``auto`` and resets likewise, riding as
    # stated, ``inherit`` (6) and ``unset`` (7)
    # state nothing so the enclosing ``teal``
    # is kept through them, as the property
    # inherits, and ``currentcolor`` (8) rides
    # as the colour it names.
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", TEAL),
        ("EpubEmphasis", "2", AUTO),
        ("EpubEmphasis", "3", TEAL),
        ("EpubEmphasis", "4", CRIMSON),
        ("EpubEmphasis", "5", AUTO),
        ("EpubEmphasis", "67", TEAL),
        ("EpubEmphasis", "8",
         frozenset({"caret-color:currentcolor"})),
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
        'm <span class="m">13</span> fim.</p>'
        '<p class="keep">n <span class="a">14</span> '
        'o <span class="e">15</span> fim.</p>',
        ".keep { caret-color: teal; }"
        ".a { caret-color: transparent; }"
        ".b { caret-color: teal crimson; }"
        ".c { caret-color: teal teal; }"
        ".d { caret-color: revert; }"
        ".e { caret-color: var(--evil); }"
        ".f { caret-color: rgb(0, 128, 128); }"
        ".g { caret-color: "
        "url(https://example.invalid/x); }"
        '.h { caret-color: "teal"; }'
        ".i { -webkit-caret-color: teal; }"
        ".j { caret-color: bogus; }"
        ".k { caret-color: TEAL; }"
        ".l { caret-color: #abcd; }"
        ".m { caret-color: Canvas; }")
    first, second = book.chapters[0].blocks
    # ``transparent`` (1) is not read, so a
    # stated cursor is not made invisible; a colour beside another or
    # twice (2-3), ``revert`` (4), functional
    # values (5-7), a quoted colour (8), a
    # vendor-prefixed spelling (9), an unknown
    # keyword (10), an alpha hex form (12),
    # and a system colour (13) state nothing
    # (1-10, 12-13 plain text). Casing is the
    # book's own choice and reads as stated (11).
    assert [shape for shape in shapes(first)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "11", TEAL)]
    # An unread value states nothing at all: the
    # carried value stands through it (14-15).
    assert shapes(second) == [
        ("EpubEmphasis", "n 14 o 15 fim.", TEAL)]
    html = (_segments_html(first.segments)
            + _segments_html(second.segments))
    assert "var(" not in html and "url(" not in html
    assert "example.invalid" not in html
    assert "bogus" not in html
    assert "-webkit" not in html
    assert "transparent" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.keep { caret-color: teal; }"
            "</style></head><body>"
            '<p>Um <span class="keep">1</span> e '
            '<span class="keep">a<span '
            'style="caret-color: crimson">b'
            "</span>c</span> e "
            '<span class="keep">d<span '
            'style="caret-color: initial">e'
            "</span>f</span> e "
            '<span class="keep">g<span '
            'style="caret-color: unset">h'
            "</span>i</span> e "
            '<span class="keep"><span '
            'style="caret-color: inherit">j</span></span> fim'
            '<table><caption style="caret-color: teal">'
            "Legenda um</caption>"
            "<tr><td>célula um</td></tr></table>"
            '<p>Sem fechar <span class="keep">2 aberta'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", TEAL),
        ("EpubEmphasis", "a", TEAL),
        ("EpubEmphasis", "b", CRIMSON),
        ("EpubEmphasis", "c", TEAL),
        # ``initial`` states the initial
        # ``auto``, so e resets to it between
        # its enclosing ``teal`` words, while
        # ``unset`` and ``inherit`` keep the
        # enclosing value (h, j), as the
        # property inherits.
        ("EpubEmphasis", "d", TEAL),
        ("EpubEmphasis", "e", AUTO),
        ("EpubEmphasis", "f", TEAL),
        ("EpubEmphasis", "ghi", TEAL),
        ("EpubEmphasis", "j", TEAL),
    ]
    # A caption stated with the colour in the HTML
    # fallback carries it on its own words.
    assert shapes(blocks[1]) == [
        ("EpubEmphasis", "Legenda um", TEAL)]
    assert shapes(blocks[-2])[-1] == (
        "EpubEmphasis", "2 aberta", TEAL)
    assert shapes(blocks[-1]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the value: a hand-built
    # run can only ever produce the one fixed
    # declaration the allowlisted value names,
    # several stated values get the first usable
    # one in sorted order, and a colour beside
    # another word, ``transparent``, or a
    # hostile kind is never emitted, while a
    # named colour, a hex colour, and ``auto``
    # are emitted as stated however they were
    # cased; a forged ``initial`` marker emits
    # that same ``auto``, and forged
    # ``inherit``/``unset`` markers emit
    # nothing, as the property inherits.
    assert _emphasized_html(
        "x", frozenset(
            {"caret-color:teal", "evil"})) == (
        '<span style="caret-color: teal">'
        "x</span>")
    assert _emphasized_html(
        "x", frozenset(
            {"caret-color:TEAL"})) == (
        '<span style="caret-color: teal">'
        "x</span>")
    assert _emphasized_html(
        "x", frozenset(
            {"caret-color:#0F8"})) == (
        '<span style="caret-color: #00ff88">'
        "x</span>")
    assert _emphasized_html(
        "x", frozenset(
            {"caret-color:teal",
             "caret-color:crimson",
             "caret-color:auto"})) == (
        '<span style="caret-color: auto">'
        "x</span>")
    assert _emphasized_html(
        "x", frozenset(
            {"caret-color:teal crimson"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"caret-color:transparent"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"caret-color:teal;} </style>"
             "<script>alert(1)</script>"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"caret-color:var(--evil)"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"caret-color:crimson"})) == (
        '<span style="caret-color: crimson">'
        "x</span>")
    assert _emphasized_html(
        "x", frozenset(
            {"caret-color:auto"})) == (
        '<span style="caret-color: auto">'
        "x</span>")
    assert _emphasized_html(
        "x", frozenset(
            {"caret-color:initial"})) == (
        '<span style="caret-color: auto">'
        "x</span>")
    assert _emphasized_html(
        "x", frozenset(
            {"caret-color:unset"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"caret-color:inherit"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"caret-color:revert"})) == "x"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # The caret-color value and the
    # accent-color and color-scheme values
    # compose: each longhand shows as its
    # own fixed declaration.
    assert _emphasized_html(
        "x", frozenset({"accent-color:crimson",
                        "caret-color:teal"})) == (
        '<span style="caret-color: teal">'
        '<span style="accent-color: crimson">'
        "x</span></span>")
    assert _emphasized_html(
        "x", frozenset({"color-scheme:dark",
                        "caret-color:teal"})) == (
        '<span style="caret-color: teal">'
        '<span style="color-scheme: dark">'
        "x</span></span>")
