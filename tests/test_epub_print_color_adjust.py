"""EPUB CSS print-color-adjust: whether the
browser may adjust a passage's colors when
printing or exporting to PDF to save ink, or
the book asks for them exactly as stated
there. The reader now reads
``print-color-adjust`` from inline styles and
the chapter's stylesheets under the same
cascade as the other stated presentation,
reduced to one canonical
``print-color-adjust:<value>`` entry —
``auto``, ``economy``, or ``exact`` — and
shown as the one fixed ``print-color-adjust``
declaration that keyword names; ``auto`` is
the initial value and rides as stated, so
stating it — or ``initial``/``unset``, as the
property does not inherit — resets a carried
value, while ``inherit`` states nothing and
keeps the enclosing value, a hostile value
states nothing while the words beside it
still show, and no CSS text reaches the page.
The value only governs color adjustment when
printing or exporting to PDF — no color is
invented by the reader — so on screen it
changes nothing shown."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book

EXACT = frozenset({"print-color-adjust:exact"})
ECONOMY = frozenset({"print-color-adjust:economy"})
AUTO = frozenset({"print-color-adjust:auto"})


def test_inline_values():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        "<p>Legenda "
        '<span style="print-color-adjust: exact">'
        "cores do livro</span> e "
        '<span style="print-color-adjust: ECONOMY">'
        "cores econômicas</span> e "
        '<span style="print-color-adjust: AUTO">'
        "cores do navegador</span> fim.</p>"
        '<table style="print-color-adjust: exact">'
        "<caption>Legenda um</caption>"
        "<tr><td>célula um</td></tr></table>",
    ))]))
    block, caption, row = book.chapters[0].blocks
    # The words themselves are never rewritten;
    # only the print color choice is stated,
    # canonicalised however the book cased it. A
    # stated ``auto`` is the initial value and
    # rides as stated, like every other value.
    assert str(block) == (
        "Legenda cores do livro e "
        "cores econômicas e "
        "cores do navegador fim.")
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "cores do livro", EXACT),
        ("EpubEmphasis", "cores econômicas", ECONOMY),
        ("EpubEmphasis", "cores do navegador", AUTO),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="print-color-adjust: exact">'
            "cores do livro</span>") in html
    assert ('<span style="print-color-adjust: economy">'
            "cores econômicas</span>") in html
    assert ('<span style="print-color-adjust: auto">'
            "cores do navegador</span>") in html
    # Stated on the table, the choice rides the
    # runs inside it — the caption and the cell
    # — until the table closes, though the
    # property does not inherit.
    assert shapes(caption) == [
        ("EpubEmphasis", "Legenda um", EXACT)]
    first = row.cells[0]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula um", EXACT)]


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
        '<li class="eco">item dois</li></ul>',
        ".keep { print-color-adjust: exact; }"
        ".eco { print-color-adjust: economy; }"
        ".sys { print-color-adjust: auto; }")
    block, linked_block, caption, row, item, reset = (
        book.chapters[0].blocks)
    # Stated on the container around the prose, the
    # choice rides the paragraph inside it, and no
    # further.
    assert shapes(block) == [
        ("EpubEmphasis", "Texto um.", EXACT)]
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um", EXACT)]
    # A choice stated on the caption itself
    # replaces the table's; one stated on the row
    # rides its cells, and a nearer stated
    # ``auto`` in a cell resets it for that
    # cell's words.
    assert shapes(caption) == [
        ("EpubEmphasis", "Legenda um", EXACT)]
    first, second = row.cells
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula um", EXACT)]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in second.segments] == [
        ("EpubEmphasis", "célula um", AUTO)]
    # Stated on the list, the choice rides its
    # items; an item stating ``economy`` replaces
    # it for its own words.
    assert shapes(item) == [
        ("EpubEmphasis", "item um", EXACT)]
    assert shapes(reset) == [
        ("EpubEmphasis", "item dois", ECONOMY)]


def test_cascade_specificity_and_important():
    book = linked(
        '<p>a <span class="x" '
        'style="print-color-adjust: auto">1</span> '
        'b <span class="y" '
        'style="print-color-adjust: auto">2</span> '
        'c <span class="y" '
        'style="print-color-adjust: auto !important">3</span> '
        'd <span>4</span> e <span class="c">5</span> '
        'f <span class="c" id="i">6</span> '
        'g <span style="print-color-adjust: exact; '
        'print-color-adjust: bogus; '
        'print-color-adjust: economy">7</span> '
        'h <span style="print-color-adjust: exact; '
        'background: url(https://example.invalid/x)">8'
        "</span> fim.</p>"
        '<p class="keep">i <span class="z" '
        'style="print-color-adjust: inherit">9</span> '
        'j <span class="inh">10</span> '
        'k <span class="z" '
        'style="print-color-adjust: unset">11</span> '
        'l <span class="uns" '
        'style="print-color-adjust: exact">12</span> fim.</p>',
        ".x { print-color-adjust: exact; }"
        ".y { print-color-adjust: exact !important; }"
        "span { print-color-adjust: exact; }"
        ".c { print-color-adjust: auto; }"
        "#i { print-color-adjust: economy; }"
        ".keep { print-color-adjust: exact; }"
        ".z { print-color-adjust: economy; }"
        ".inh { print-color-adjust: inherit; }"
        ".uns { print-color-adjust: unset !important; }")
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
        ("EpubEmphasis", "2", EXACT),
        ("EpubEmphasis", "3", AUTO),
        ("EpubEmphasis", "4", EXACT),
        ("EpubEmphasis", "5", AUTO),
        ("EpubEmphasis", "6", ECONOMY),
        ("EpubEmphasis", "7", ECONOMY),
        ("EpubEmphasis", "8", EXACT),
    ]
    # A stated ``inherit`` keeps the enclosing
    # ``exact`` and still wins the cascade:
    # inline over the class rule (9), and by
    # class specificity over the element rule
    # (10) — neither competing value is taken.
    # A stated ``unset`` states the initial
    # ``auto`` instead, as the property does not
    # inherit, and wins the cascade the same
    # way: inline over the class rule (11), and
    # sheet !important over a normal inline (12).
    assert [shape for shape in shapes(kept)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "i 9 j 10 k", EXACT),
        ("EpubEmphasis", "11", AUTO),
        ("EpubEmphasis", "l", EXACT),
        ("EpubEmphasis", "12", AUTO),
        ("EpubEmphasis", "fim.", EXACT),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_carried_initial_unset_reset_and_restore():
    book = linked(
        '<p>a <span class="keep">1<span class="sys">2'
        "</span>3</span> b "
        '<span class="sys">'
        '<span style="print-color-adjust: exact">4</span>'
        "</span> c "
        '<span class="keep">'
        '<span style="print-color-adjust: initial">5</span>'
        '<span style="print-color-adjust: inherit">6</span>'
        '<span style="print-color-adjust: unset">7</span>'
        "</span> fim.</p>",
        ".keep { print-color-adjust: exact; }"
        ".sys { print-color-adjust: auto; }")
    block = book.chapters[0].blocks[0]
    # A stated ``auto`` (2) replaces the carried
    # ``exact`` for its own words, and the
    # enclosing value resumes after it (3), as
    # the value rides inside the element stating
    # it; a stated ``exact`` (4) replaces the
    # carried value rather than stacking with
    # it. ``initial`` (5) states the initial
    # ``auto`` and resets likewise, riding as
    # stated, ``inherit`` (6) states nothing so
    # the enclosing ``exact`` is kept through
    # it, and ``unset`` (7) states the initial
    # ``auto`` again, as the property does not
    # inherit.
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", EXACT),
        ("EpubEmphasis", "2", AUTO),
        ("EpubEmphasis", "3", EXACT),
        ("EpubEmphasis", "4", EXACT),
        ("EpubEmphasis", "5", AUTO),
        ("EpubEmphasis", "6", EXACT),
        ("EpubEmphasis", "7", AUTO),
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
        'k <span class="k">11</span> fim.</p>'
        '<p class="keep">l <span class="a">12</span> '
        'm <span class="e">13</span> fim.</p>',
        ".keep { print-color-adjust: exact; }"
        ".a { print-color-adjust: none; }"
        ".b { print-color-adjust: exact economy; }"
        ".c { print-color-adjust: exact exact; }"
        ".d { print-color-adjust: revert; }"
        ".e { print-color-adjust: var(--evil); }"
        ".f { print-color-adjust: calc(exact); }"
        ".g { print-color-adjust: "
        "url(https://example.invalid/x); }"
        '.h { print-color-adjust: "exact"; }'
        ".i { -webkit-print-color-adjust: exact; }"
        ".j { print-color-adjust: bogus; }"
        ".k { print-color-adjust: EXACT; }")
    first, second = book.chapters[0].blocks
    # ``none`` (1) is not a value of this
    # property, a keyword beside another or
    # twice (2-3), ``revert`` (4), functional
    # values (5-7), a quoted keyword (8), a
    # vendor-prefixed spelling (9), and an
    # unknown keyword (10) state nothing (1-10
    # plain text). Casing is the book's own
    # choice and reads as stated (11).
    assert [shape for shape in shapes(first)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "11", EXACT)]
    # An unread value states nothing at all: the
    # carried value stands through it (12-13).
    assert shapes(second) == [
        ("EpubEmphasis", "l 12 m 13 fim.", EXACT)]
    html = (_segments_html(first.segments)
            + _segments_html(second.segments))
    assert "var(" not in html and "url(" not in html
    assert "example.invalid" not in html
    assert "bogus" not in html
    assert "-webkit" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.keep { print-color-adjust: exact; }"
            "</style></head><body>"
            '<p>Um <span class="keep">1</span> e '
            '<span class="keep">a<span '
            'style="print-color-adjust: economy">b'
            "</span>c</span> e "
            '<span class="keep">d<span '
            'style="print-color-adjust: initial">e'
            "</span>f</span> e "
            '<span class="keep">g<span '
            'style="print-color-adjust: unset">h'
            "</span>i</span> e "
            '<span class="keep"><span '
            'style="print-color-adjust: inherit">j</span></span> fim'
            '<table><caption style="print-color-adjust: exact">'
            "Legenda um</caption>"
            "<tr><td>célula um</td></tr></table>"
            '<p>Sem fechar <span class="keep">2 aberta'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", EXACT),
        ("EpubEmphasis", "a", EXACT),
        ("EpubEmphasis", "b", ECONOMY),
        ("EpubEmphasis", "c", EXACT),
        # ``initial`` and ``unset`` state the
        # initial ``auto``, as the property does
        # not inherit, so e and h reset to it
        # between their enclosing ``exact`` words,
        # while ``inherit`` keeps it (j).
        ("EpubEmphasis", "d", EXACT),
        ("EpubEmphasis", "e", AUTO),
        ("EpubEmphasis", "f", EXACT),
        ("EpubEmphasis", "g", EXACT),
        ("EpubEmphasis", "h", AUTO),
        ("EpubEmphasis", "i", EXACT),
        ("EpubEmphasis", "j", EXACT),
    ]
    # A caption stated with the choice in the HTML
    # fallback carries it on its own words.
    assert shapes(blocks[1]) == [
        ("EpubEmphasis", "Legenda um", EXACT)]
    assert shapes(blocks[-2])[-1] == (
        "EpubEmphasis", "2 aberta", EXACT)
    assert shapes(blocks[-1]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the value: a hand-built
    # run can only ever produce the one fixed
    # declaration the allowlisted keyword names,
    # several stated values get the first usable
    # one in sorted order, and a keyword beside
    # another, ``none``, or a hostile kind is
    # never emitted, while ``exact``,
    # ``economy``, and ``auto`` are emitted as
    # stated however they were cased; a forged
    # ``initial`` or ``unset`` marker emits that
    # same ``auto``, as the property does not
    # inherit, and a forged ``inherit`` marker
    # emits nothing.
    assert _emphasized_html(
        "x", frozenset(
            {"print-color-adjust:exact", "evil"})) == (
        '<span style="print-color-adjust: exact">'
        "x</span>")
    assert _emphasized_html(
        "x", frozenset(
            {"print-color-adjust:EXACT"})) == (
        '<span style="print-color-adjust: exact">'
        "x</span>")
    assert _emphasized_html(
        "x", frozenset(
            {"print-color-adjust:exact",
             "print-color-adjust:economy",
             "print-color-adjust:auto"})) == (
        '<span style="print-color-adjust: auto">'
        "x</span>")
    assert _emphasized_html(
        "x", frozenset(
            {"print-color-adjust:exact economy"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"print-color-adjust:none"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"print-color-adjust:exact;} </style>"
             "<script>alert(1)</script>"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"print-color-adjust:var(--evil)"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"print-color-adjust:economy"})) == (
        '<span style="print-color-adjust: economy">'
        "x</span>")
    assert _emphasized_html(
        "x", frozenset(
            {"print-color-adjust:auto"})) == (
        '<span style="print-color-adjust: auto">'
        "x</span>")
    assert _emphasized_html(
        "x", frozenset(
            {"print-color-adjust:initial"})) == (
        '<span style="print-color-adjust: auto">'
        "x</span>")
    assert _emphasized_html(
        "x", frozenset(
            {"print-color-adjust:unset"})) == (
        '<span style="print-color-adjust: auto">'
        "x</span>")
    assert _emphasized_html(
        "x", frozenset(
            {"print-color-adjust:inherit"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"print-color-adjust:revert"})) == "x"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # The print-color-adjust value and the
    # quotes and forced-color-adjust values
    # compose: each longhand shows as its own
    # fixed declaration.
    assert _emphasized_html(
        "x", frozenset({"quotes:«|»",
                        "print-color-adjust:exact"})) == (
        '<span style="print-color-adjust: exact">'
        '<span style="quotes: &quot;«&quot; '
        '&quot;»&quot;">x</span></span>')
    assert _emphasized_html(
        "x", frozenset({"forced-color-adjust:none",
                        "print-color-adjust:exact"})) == (
        '<span style="print-color-adjust: exact">'
        '<span style="forced-color-adjust: none">'
        "x</span></span>")
