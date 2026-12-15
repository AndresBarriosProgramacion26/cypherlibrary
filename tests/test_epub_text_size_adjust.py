"""EPUB CSS text-size-adjust: how much
the book asks a mobile browser to
inflate its text when it autosizes it
for a small screen. The reader now
reads ``text-size-adjust`` from inline
styles and the chapter's stylesheets
under the same cascade as the other
stated presentation, reduced to one
canonical ``text-size-adjust:<value>``
entry — ``none``, ``auto``, or a plain
percentage from 0% to 1000% — and
shown as the one fixed
``text-size-adjust`` declaration that
value names; ``auto`` is the initial
value and rides as stated, so stating
it — or ``initial`` — resets an
inherited value, while
``inherit``/``unset`` state nothing
and keep the enclosing value, as the
property inherits, a multiple or
hostile value states nothing while the
words beside it still show, and no CSS
text reaches the page. Vendor-prefixed
spellings are not read and only the
unprefixed declaration is emitted. The
value only governs mobile text
autosizing — no size is invented — so
on a desktop browser, which may
ignore the property, and where no
autosizing happens, it changes nothing
shown."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_inline_values():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Um <span style="text-size-adjust: '
        'none">dois</span> e '
        '<span style="text-size-adjust: '
        '+0150.500%">três</span> e '
        '<span style="text-size-adjust: '
        'AUTO">quatro</span> e '
        '<span style="text-size-adjust: 100%">'
        "cinco</span> fim.</p>"
        '<table style="text-size-adjust: 150%">'
        "<caption>Legenda um</caption>"
        "<tr><td>célula um</td></tr></table>",
    ))]))
    block, caption, row = book.chapters[0].blocks
    # The words themselves are never rewritten; only
    # the autosizing is stated, canonicalised
    # however the book padded or cased it. A stated
    # ``auto`` is the initial value and rides as
    # stated (quatro), like every other value.
    assert str(block) == "Um dois e três e quatro e cinco fim."
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "dois",
         frozenset({"text-size-adjust:none"})),
        ("EpubEmphasis", "três",
         frozenset({"text-size-adjust:150.5%"})),
        ("EpubEmphasis", "quatro",
         frozenset({"text-size-adjust:auto"})),
        ("EpubEmphasis", "cinco",
         frozenset({"text-size-adjust:100%"})),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="text-size-adjust: none">'
            "dois</span>") in html
    assert ('<span style="text-size-adjust: 150.5%">'
            "três</span>") in html
    assert ('<span style="text-size-adjust: auto">'
            "quatro</span>") in html
    # Stated on the table, the value is inherited
    # by the caption and the cell inside it.
    big = frozenset({"text-size-adjust:150%"})
    assert shapes(caption) == [
        ("EpubEmphasis", "Legenda um", big)]
    assert _segments_html(caption.segments) == (
        '<span style="text-size-adjust: 150%">'
        "Legenda um</span>")
    first = row.cells[0]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula um", big)]


def test_stylesheet_container_links_cells_and_lists():
    book = linked(
        '<div class="tp"><p>Texto um.</p></div>'
        '<p>Texto <a class="tp" href="cap1.xhtml">'
        "nota um</a> fim.</p>"
        '<table class="tn"><caption class="tp">'
        "Legenda um</caption>"
        '<tr class="tp">'
        "<td>célula um</td>"
        '<td><span class="tn">célula um</span></td>'
        "</tr></table>"
        '<ul class="tp"><li>item um</li>'
        '<li class="tn">item dois</li></ul>',
        ".tp { text-size-adjust: 150%; }"
        ".tn { text-size-adjust: none; }")
    block, linked_block, caption, row, item, reset = (
        book.chapters[0].blocks)
    # Stated on the container around the prose, the
    # value is inherited by the paragraph inside
    # it, and no further.
    big = frozenset({"text-size-adjust:150%"})
    none = frozenset({"text-size-adjust:none"})
    assert shapes(block) == [
        ("EpubEmphasis", "Texto um.", big)]
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um", big)]
    # A value stated on the caption itself
    # replaces the table's; a value stated on
    # the row is inherited by its cells, and a
    # nearer stated ``none`` in a cell resets
    # it for that cell's words.
    assert shapes(caption) == [
        ("EpubEmphasis", "Legenda um", big)]
    first, second = row.cells
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula um", big)]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in second.segments] == [
        ("EpubEmphasis", "célula um", none)]
    # Stated on the list, the value is inherited
    # by its items; an item stating ``none``
    # resets it for its own words.
    assert shapes(item) == [
        ("EpubEmphasis", "item um", big)]
    assert shapes(reset) == [
        ("EpubEmphasis", "item dois", none)]


def test_cascade_specificity_and_important():
    book = linked(
        '<p>a <span class="x" '
        'style="text-size-adjust: none">1</span> '
        'b <span class="y" '
        'style="text-size-adjust: none">2</span> '
        'c <span class="y" style="text-size-adjust: '
        'none !important">3</span> '
        'd <span>4</span> e <span class="c">5</span> '
        'f <span class="c" id="i">6</span> '
        'g <span style="text-size-adjust: 150%; '
        'text-size-adjust: bogus; '
        'text-size-adjust: none">7</span> '
        'h <span style="text-size-adjust: 150%; '
        "background: url(https://example.invalid/x)\">8"
        "</span> fim.</p>"
        '<p class="tn">i <span class="z" '
        'style="text-size-adjust: inherit">9</span> '
        'j <span class="inh">10</span> fim.</p>',
        ".x { text-size-adjust: 150%; }"
        ".y { text-size-adjust: 150% !important; }"
        "span { text-size-adjust: 150%; }"
        ".c { text-size-adjust: auto; }"
        "#i { text-size-adjust: 200%; }"
        ".tn { text-size-adjust: none; }"
        ".z { text-size-adjust: 200%; }"
        ".inh { text-size-adjust: inherit; }")
    block, kept = book.chapters[0].blocks
    # Inline beats the normal rule (1); sheet
    # !important beats a normal inline (2);
    # inline !important beats everything (3).
    # Specificity: element (4), class over
    # element (5), id over class (6). The last
    # valid declaration wins (7); the valid
    # declaration beside a hostile one counts (8).
    big = frozenset({"text-size-adjust:150%"})
    none = frozenset({"text-size-adjust:none"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", none),
        ("EpubEmphasis", "2", big),
        ("EpubEmphasis", "3", none),
        ("EpubEmphasis", "4", big),
        ("EpubEmphasis", "5",
         frozenset({"text-size-adjust:auto"})),
        ("EpubEmphasis", "6",
         frozenset({"text-size-adjust:200%"})),
        ("EpubEmphasis", "7", none),
        ("EpubEmphasis", "8", big),
    ]
    # A stated ``inherit`` keeps the enclosing
    # ``none`` and still wins the cascade: inline
    # over the class rule (9), and by class
    # specificity over the element rule (10) —
    # neither competing percentage is taken.
    assert shapes(kept) == [
        ("EpubEmphasis", "i 9 j 10 fim.", none)]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_inheritance_initial_reset_and_restore():
    book = linked(
        '<p>a <span class="tp">1<span class="tn">2'
        "</span>3</span> b "
        '<span class="tn">'
        '<span style="text-size-adjust: 100%">4</span>'
        "</span> c "
        '<span class="tp">'
        '<span style="text-size-adjust: initial">5</span>'
        '<span style="text-size-adjust: inherit">6</span>'
        '<span style="text-size-adjust: unset">7</span>'
        "</span> fim.</p>",
        ".tp { text-size-adjust: 150%; }"
        ".tn { text-size-adjust: none; }")
    block = book.chapters[0].blocks[0]
    # A stated ``none`` (2) replaces the inherited
    # ``150%`` for its own words, and the enclosing
    # value resumes after it (3), as the property
    # inherits; a stated ``100%`` (4) replaces the
    # carried value rather than stacking with it.
    # ``initial`` (5) states the initial ``auto``
    # and resets likewise, riding as stated, while
    # ``inherit``/``unset`` (6-7) state nothing,
    # so the enclosing value is kept through them.
    big = frozenset({"text-size-adjust:150%"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", big),
        ("EpubEmphasis", "2",
         frozenset({"text-size-adjust:none"})),
        ("EpubEmphasis", "3", big),
        ("EpubEmphasis", "4",
         frozenset({"text-size-adjust:100%"})),
        ("EpubEmphasis", "5",
         frozenset({"text-size-adjust:auto"})),
        ("EpubEmphasis", "67", big),
    ]


def test_allowlisted_values_only():
    book = linked(
        '<p>a <span style="text-size-adjust: '
        '0%">1</span> '
        'b <span style="text-size-adjust: '
        '1000%">2</span> '
        'c <span style="text-size-adjust: '
        '.5%">3</span> '
        'd <span style="text-size-adjust: '
        '+0100.000%">4</span> '
        'e <span style="text-size-adjust: '
        'none">5</span> '
        'f <span style="text-size-adjust: '
        'auto">6</span> '
        'g <span style="text-size-adjust: '
        '1000.1%">7</span> '
        'h <span style="text-size-adjust: '
        '-1%">8</span> fim.</p>',
        "")
    block = book.chapters[0].blocks[0]
    # Only ``none``, ``auto``, and a plain
    # percentage from 0% to 1000% — the bounds
    # themselves included, a leading fraction
    # point, sign, zeros, and trailing fraction
    # zeros canonicalised (3-4) — are carried;
    # an over-bound or negative percentage
    # states nothing (7-8).
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1",
         frozenset({"text-size-adjust:0%"})),
        ("EpubEmphasis", "2",
         frozenset({"text-size-adjust:1000%"})),
        ("EpubEmphasis", "3",
         frozenset({"text-size-adjust:0.5%"})),
        ("EpubEmphasis", "4",
         frozenset({"text-size-adjust:100%"})),
        ("EpubEmphasis", "5",
         frozenset({"text-size-adjust:none"})),
        ("EpubEmphasis", "6",
         frozenset({"text-size-adjust:auto"})),
    ]


def test_unread_values_state_nothing():
    book = linked(
        '<p>a <span style="text-size-adjust: '
        '150% 150%">1</span> '
        'b <span style="text-size-adjust: '
        'none auto">2</span> '
        'c <span style="text-size-adjust: '
        'inherit">3</span> '
        'd <span style="text-size-adjust: '
        'unset">4</span> '
        'e <span style="text-size-adjust: '
        'revert">5</span> '
        'f <span style="text-size-adjust: '
        'var(--evil)">6</span> '
        'g <span style="text-size-adjust: '
        'calc(150%)">7</span> '
        'h <span style="text-size-adjust: '
        'url(https://example.invalid/x)">8</span> '
        "i <span style=\"text-size-adjust: "
        "'150%'\">9</span> "
        'j <span style="-webkit-text-size-adjust: '
        '100%">10</span> '
        'k <span style="text-size-adjust: '
        '150px">11</span> '
        'l <span style="text-size-adjust: '
        '150">12</span> '
        'm <span style="text-size-adjust: '
        '1.5e2%">13</span> '
        'n <span style="text-size-adjust: '
        '150 %">14</span> '
        'o <span style="text-size-adjust: '
        'bogus">15</span> fim.</p>'
        '<p class="tp">p <span style="text-size-adjust: '
        'bogus">16</span> '
        'q <span style="text-size-adjust: '
        'var(--evil)">17</span> fim.</p>',
        ".tp { text-size-adjust: 150%; }")
    first, second = book.chapters[0].blocks
    # A value beside another, a value twice,
    # inherit/unset/revert, a quoted or
    # functional value, a vendor-prefixed
    # spelling, a unit other than ``%``, a bare
    # number, an exponent form, a space before
    # the ``%``, and an unknown value state
    # nothing (1-15 plain text).
    assert [shape for shape in shapes(first)
            if shape[0] == "EpubEmphasis"] == []
    # An unread value states nothing at all: the
    # inherited ``150%`` stands through it
    # (16-17).
    assert shapes(second) == [
        ("EpubEmphasis",
         "p 16 q 17 fim.",
         frozenset({"text-size-adjust:150%"}))]
    html = (_segments_html(first.segments)
            + _segments_html(second.segments))
    assert "var(" not in html and "url(" not in html
    assert "example.invalid" not in html
    assert "bogus" not in html
    assert "-webkit" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.tp { text-size-adjust: 150%; }"
            "</style></head><body>"
            '<p>Um <span class="tp">1</span> e '
            '<span class="tp">a<span '
            'style="text-size-adjust: none">b'
            "</span>c</span> e "
            '<span class="tp">d<span '
            'style="text-size-adjust: initial">e'
            "</span>f</span> e "
            '<span class="tp"><span '
            'style="text-size-adjust: inherit">g</span></span> fim'
            '<table><caption style="text-size-adjust: '
            '150%">Legenda um</caption>'
            "<tr><td>célula um</td></tr></table>"
            '<p>Sem fechar <span class="tp">2 aberta'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    big = frozenset({"text-size-adjust:150%"})
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", big),
        ("EpubEmphasis", "a", big),
        ("EpubEmphasis", "b",
         frozenset({"text-size-adjust:none"})),
        ("EpubEmphasis", "c", big),
        # ``initial`` states the initial
        # ``auto``, so e resets to it
        # between d and f.
        ("EpubEmphasis", "d", big),
        ("EpubEmphasis", "e",
         frozenset({"text-size-adjust:auto"})),
        ("EpubEmphasis", "f", big),
        ("EpubEmphasis", "g", big),
    ]
    # A caption stated ``150%`` in the HTML
    # fallback carries the value on its own
    # words.
    assert shapes(blocks[1]) == [
        ("EpubEmphasis", "Legenda um", big)]
    assert shapes(blocks[-2])[-1] == (
        "EpubEmphasis", "2 aberta", big)
    assert shapes(blocks[-1]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the value: a hand-built
    # run can only ever produce a canonical
    # bounded declaration, several stated values
    # get the first usable one in sorted order,
    # and a multiple, over-bound, negative, or
    # hostile kind is never emitted, while a
    # bounded percentage, ``none``, and ``auto``
    # are emitted as stated however they were
    # cased or padded; a forged ``initial``
    # marker emits that same ``auto``.
    assert _emphasized_html(
        "x", frozenset(
            {"text-size-adjust:150%", "evil"})) == (
        '<span style="text-size-adjust: 150%">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"text-size-adjust:+0150.500%"})) == (
        '<span style="text-size-adjust: 150.5%">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"text-size-adjust:NONE"})) == (
        '<span style="text-size-adjust: none">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"text-size-adjust:none",
             "text-size-adjust:150%"})) == (
        '<span style="text-size-adjust: 150%">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"text-size-adjust:150% 150%"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"text-size-adjust:1001%"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"text-size-adjust:-1%"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"text-size-adjust:150"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"text-size-adjust:150%;}</style>"
             "<script>alert(1)</script>"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"text-size-adjust:auto"})) == (
        '<span style="text-size-adjust: auto">x</span>')
    assert _emphasized_html(
        "x", frozenset({"text-size-adjust:initial"})) == (
        '<span style="text-size-adjust: auto">x</span>')
    assert _emphasized_html(
        "x", frozenset({"text-size-adjust:inherit"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"text-size-adjust:unset"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"text-size-adjust:revert"})) == "x"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # The text-size-adjust value and the
    # box-sizing value compose: each
    # longhand shows as its own fixed
    # declaration.
    assert _emphasized_html(
        "x", frozenset({"box-sizing:border-box",
                        "text-size-adjust:150%"})) == (
        '<span style="text-size-adjust: 150%">'
        '<span style="box-sizing: border-box">'
        "x</span></span>")
