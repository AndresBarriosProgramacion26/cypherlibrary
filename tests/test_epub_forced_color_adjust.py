"""EPUB CSS forced-color-adjust: whether the
browser may repaint a passage in the reader's
forced colours — the high-contrast palette a
reader chooses — or the book asks to keep its
own colours there. The reader now reads
``forced-color-adjust`` from inline styles and
the chapter's stylesheets under the same
cascade as the other stated presentation,
reduced to one canonical
``forced-color-adjust:<value>`` entry —
``auto`` or ``none`` — and shown as the one
fixed ``forced-color-adjust`` declaration that
keyword names; ``auto`` is the initial value
and rides as stated, so stating it — or
``initial`` — resets an inherited value, while
``inherit``/``unset`` state nothing and keep
the enclosing value, as the property inherits,
a hostile or newer value states nothing while
the words beside it still show, and no CSS
text reaches the page. The value only governs
repainting in a forced-colours mode — no
colour is invented by the reader — so where no
forced-colours mode is active, it changes
nothing shown."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book

NONE = frozenset({"forced-color-adjust:none"})
AUTO = frozenset({"forced-color-adjust:auto"})


def test_inline_values():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        "<p>Legenda "
        '<span style="forced-color-adjust: none">'
        "cores do livro</span> e "
        '<span style="forced-color-adjust: AUTO">'
        "cores do sistema</span> fim.</p>"
        '<table style="forced-color-adjust: none">'
        "<caption>Legenda um</caption>"
        "<tr><td>célula um</td></tr></table>",
    ))]))
    block, caption, row = book.chapters[0].blocks
    # The words themselves are never rewritten;
    # only the repainting choice is stated,
    # canonicalised however the book cased it. A
    # stated ``auto`` is the initial value and
    # rides as stated, like every other value.
    assert str(block) == (
        "Legenda cores do livro e "
        "cores do sistema fim.")
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "cores do livro", NONE),
        ("EpubEmphasis", "cores do sistema", AUTO),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="forced-color-adjust: none">'
            "cores do livro</span>") in html
    assert ('<span style="forced-color-adjust: auto">'
            "cores do sistema</span>") in html
    # Stated on the table, the choice is inherited
    # by the caption and the cell inside it.
    assert shapes(caption) == [
        ("EpubEmphasis", "Legenda um", NONE)]
    first = row.cells[0]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula um", NONE)]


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
        '<li class="sys">item dois</li></ul>',
        ".keep { forced-color-adjust: none; }"
        ".sys { forced-color-adjust: auto; }")
    block, linked_block, caption, row, item, reset = (
        book.chapters[0].blocks)
    # Stated on the container around the prose, the
    # choice is inherited by the paragraph inside
    # it, and no further.
    assert shapes(block) == [
        ("EpubEmphasis", "Texto um.", NONE)]
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um", NONE)]
    # A choice stated on the caption itself
    # replaces the table's; one stated on the row
    # is inherited by its cells, and a nearer
    # stated ``auto`` in a cell resets it for that
    # cell's words.
    assert shapes(caption) == [
        ("EpubEmphasis", "Legenda um", NONE)]
    first, second = row.cells
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula um", NONE)]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in second.segments] == [
        ("EpubEmphasis", "célula um", AUTO)]
    # Stated on the list, the choice is inherited
    # by its items; an item stating ``auto``
    # resets it for its own words.
    assert shapes(item) == [
        ("EpubEmphasis", "item um", NONE)]
    assert shapes(reset) == [
        ("EpubEmphasis", "item dois", AUTO)]


def test_cascade_specificity_and_important():
    book = linked(
        '<p>a <span class="x" '
        'style="forced-color-adjust: auto">1</span> '
        'b <span class="y" '
        'style="forced-color-adjust: auto">2</span> '
        'c <span class="y" '
        'style="forced-color-adjust: auto !important">3</span> '
        'd <span>4</span> e <span class="c">5</span> '
        'f <span class="c" id="i">6</span> '
        'g <span style="forced-color-adjust: none; '
        'forced-color-adjust: bogus; '
        'forced-color-adjust: auto">7</span> '
        'h <span style="forced-color-adjust: none; '
        'background: url(https://example.invalid/x)">8'
        "</span> fim.</p>"
        '<p class="keep">i <span class="z" '
        'style="forced-color-adjust: inherit">9</span> '
        'j <span class="inh">10</span> fim.</p>',
        ".x { forced-color-adjust: none; }"
        ".y { forced-color-adjust: none !important; }"
        "span { forced-color-adjust: none; }"
        ".c { forced-color-adjust: auto; }"
        "#i { forced-color-adjust: none; }"
        ".keep { forced-color-adjust: none; }"
        ".z { forced-color-adjust: auto; }"
        ".inh { forced-color-adjust: inherit; }")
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
        ("EpubEmphasis", "2", NONE),
        ("EpubEmphasis", "3", AUTO),
        ("EpubEmphasis", "4", NONE),
        ("EpubEmphasis", "5", AUTO),
        ("EpubEmphasis", "6", NONE),
        ("EpubEmphasis", "7", AUTO),
        ("EpubEmphasis", "8", NONE),
    ]
    # A stated ``inherit`` keeps the enclosing
    # ``none`` and still wins the cascade: inline
    # over the class rule (9), and by class
    # specificity over the element rule (10) —
    # neither competing value is taken.
    assert shapes(kept) == [
        ("EpubEmphasis", "i 9 j 10 fim.", NONE)]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_inheritance_initial_reset_and_restore():
    book = linked(
        '<p>a <span class="keep">1<span class="sys">2'
        "</span>3</span> b "
        '<span class="sys">'
        '<span style="forced-color-adjust: none">4</span>'
        "</span> c "
        '<span class="keep">'
        '<span style="forced-color-adjust: initial">5</span>'
        '<span style="forced-color-adjust: inherit">6</span>'
        '<span style="forced-color-adjust: unset">7</span>'
        "</span> fim.</p>",
        ".keep { forced-color-adjust: none; }"
        ".sys { forced-color-adjust: auto; }")
    block = book.chapters[0].blocks[0]
    # A stated ``auto`` (2) replaces the inherited
    # ``none`` for its own words, and the
    # enclosing value resumes after it (3), as
    # the property inherits; a stated ``none``
    # (4) replaces the carried value rather than
    # stacking with it. ``initial`` (5) states
    # the initial ``auto`` and resets likewise,
    # riding as stated, while
    # ``inherit``/``unset`` (6-7) state nothing,
    # so the enclosing value is kept through them.
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", NONE),
        ("EpubEmphasis", "2", AUTO),
        ("EpubEmphasis", "3", NONE),
        ("EpubEmphasis", "4", NONE),
        ("EpubEmphasis", "5", AUTO),
        ("EpubEmphasis", "67", NONE),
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
        ".keep { forced-color-adjust: none; }"
        ".a { forced-color-adjust: preserve-parent-color; }"
        ".b { forced-color-adjust: none auto; }"
        ".c { forced-color-adjust: none none; }"
        ".d { forced-color-adjust: revert; }"
        ".e { forced-color-adjust: var(--evil); }"
        ".f { forced-color-adjust: calc(none); }"
        ".g { forced-color-adjust: "
        "url(https://example.invalid/x); }"
        '.h { forced-color-adjust: "none"; }'
        ".i { -epub-forced-color-adjust: none; }"
        ".j { forced-color-adjust: bogus; }"
        ".k { forced-color-adjust: NONE; }")
    first, second = book.chapters[0].blocks
    # The newer ``preserve-parent-color`` keyword
    # (1), a keyword beside another or twice
    # (2-3), ``revert`` (4), functional values
    # (5-7), a quoted keyword (8), a
    # vendor-prefixed spelling (9), and an
    # unknown keyword (10) state nothing (1-10
    # plain text). Casing is the book's own
    # choice and reads as stated (11).
    assert [shape for shape in shapes(first)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "11", NONE)]
    # An unread value states nothing at all: the
    # inherited value stands through it (12-13).
    assert shapes(second) == [
        ("EpubEmphasis", "l 12 m 13 fim.", NONE)]
    html = (_segments_html(first.segments)
            + _segments_html(second.segments))
    assert "var(" not in html and "url(" not in html
    assert "example.invalid" not in html
    assert "bogus" not in html
    assert "preserve-parent-color" not in html
    assert "-epub" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.keep { forced-color-adjust: none; }"
            "</style></head><body>"
            '<p>Um <span class="keep">1</span> e '
            '<span class="keep">a<span '
            'style="forced-color-adjust: auto">b'
            "</span>c</span> e "
            '<span class="keep">d<span '
            'style="forced-color-adjust: initial">e'
            "</span>f</span> e "
            '<span class="keep"><span '
            'style="forced-color-adjust: inherit">g</span></span> fim'
            '<table><caption style="forced-color-adjust: none">'
            "Legenda um</caption>"
            "<tr><td>célula um</td></tr></table>"
            '<p>Sem fechar <span class="keep">2 aberta'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", NONE),
        ("EpubEmphasis", "a", NONE),
        ("EpubEmphasis", "b", AUTO),
        ("EpubEmphasis", "c", NONE),
        # ``initial`` states the initial
        # ``auto``, so e resets to it
        # between d and f.
        ("EpubEmphasis", "d", NONE),
        ("EpubEmphasis", "e", AUTO),
        ("EpubEmphasis", "f", NONE),
        ("EpubEmphasis", "g", NONE),
    ]
    # A caption stated with the choice in the HTML
    # fallback carries it on its own words.
    assert shapes(blocks[1]) == [
        ("EpubEmphasis", "Legenda um", NONE)]
    assert shapes(blocks[-2])[-1] == (
        "EpubEmphasis", "2 aberta", NONE)
    assert shapes(blocks[-1]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the value: a hand-built
    # run can only ever produce the one fixed
    # declaration the allowlisted keyword names,
    # several stated values get the first usable
    # one in sorted order, and a keyword beside
    # another, the newer keyword, or a hostile
    # kind is never emitted, while ``none`` and
    # ``auto`` are emitted as stated however they
    # were cased; a forged ``initial`` marker
    # emits that same ``auto``.
    assert _emphasized_html(
        "x", frozenset(
            {"forced-color-adjust:none", "evil"})) == (
        '<span style="forced-color-adjust: none">'
        "x</span>")
    assert _emphasized_html(
        "x", frozenset(
            {"forced-color-adjust:NONE"})) == (
        '<span style="forced-color-adjust: none">'
        "x</span>")
    assert _emphasized_html(
        "x", frozenset(
            {"forced-color-adjust:none",
             "forced-color-adjust:auto"})) == (
        '<span style="forced-color-adjust: auto">'
        "x</span>")
    assert _emphasized_html(
        "x", frozenset(
            {"forced-color-adjust:none auto"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"forced-color-adjust:"
             "preserve-parent-color"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"forced-color-adjust:none;} </style>"
             "<script>alert(1)</script>"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"forced-color-adjust:var(--evil)"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"forced-color-adjust:auto"})) == (
        '<span style="forced-color-adjust: auto">'
        "x</span>")
    assert _emphasized_html(
        "x", frozenset(
            {"forced-color-adjust:initial"})) == (
        '<span style="forced-color-adjust: auto">'
        "x</span>")
    assert _emphasized_html(
        "x", frozenset(
            {"forced-color-adjust:inherit"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"forced-color-adjust:unset"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"forced-color-adjust:revert"})) == "x"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # The forced-color-adjust value and the
    # quotes value compose: each longhand shows
    # as its own fixed declaration.
    assert _emphasized_html(
        "x", frozenset({"quotes:«|»",
                        "forced-color-adjust:none"})) == (
        '<span style="forced-color-adjust: none">'
        '<span style="quotes: &quot;«&quot; '
        '&quot;»&quot;">x</span></span>')
