"""EPUB CSS table-layout: how the book's
table column widths are sized. The reader
now reads ``table-layout`` from inline
styles and the chapter's stylesheets under
the same cascade as the other stated
presentation, reduced to one allowlisted
``table-layout:<value>`` entry
(``auto``/``fixed`` only, the values the
CSS table model states) and shown as the
one fixed ``table-layout`` declaration it
names; ``auto`` is the initial value, so
it rides unstated and stating it — or
``initial`` — only resets a carried value,
while ``inherit``/``unset`` state nothing
and keep the value already carried, a
multiple or hostile value states nothing
while the words beside it still show, and
no CSS text reaches the page.
``table-layout`` does not inherit, so — as
with ``float`` — the value rides the runs
inside the element stating it until that
element closes. This reader rebuilds
tables in its own grid and the carried
value rides on the run's span, so a stated
``fixed`` only governs column sizing where
the browser applies it to the rebuilt
table, and does not by itself size that
table's columns in the current layout."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_inline_values():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Um <span style="table-layout: '
        'fixed">dois</span> e '
        '<span style="table-layout: '
        'FIXED">três</span> e '
        '<span style="table-layout: auto">'
        "quatro</span> fim.</p>"
        '<table style="table-layout: fixed">'
        "<caption>Legenda um</caption>"
        "<tr><td>célula um</td></tr></table>",
    ))]))
    block, caption, row = book.chapters[0].blocks
    # The words themselves are never rewritten; only
    # the sizing is stated, canonicalised however
    # the book cased it. A stated ``auto`` is the
    # initial value and rides unstated (quatro
    # plain).
    assert str(block) == "Um dois e três e quatro fim."
    fixed = frozenset({"table-layout:fixed"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "dois", fixed),
        ("EpubEmphasis", "três", fixed),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="table-layout: '
            'fixed">dois</span>') in html
    # Stated on the table, the value rides the
    # caption and the cell inside it until the
    # table closes, as a stated float rides the
    # words inside the floated box.
    assert shapes(caption) == [
        ("EpubEmphasis", "Legenda um", fixed)]
    assert _segments_html(caption.segments) == (
        '<span style="table-layout: fixed">'
        "Legenda um</span>")
    first = row.cells[0]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula um", fixed)]


def test_stylesheet_container_links_cells_and_lists():
    book = linked(
        '<div class="tl"><p>Texto um.</p></div>'
        '<p>Texto <a class="tl" href="cap1.xhtml">'
        "nota um</a> fim.</p>"
        '<table class="ta"><caption class="tl">'
        "Legenda um</caption>"
        '<tr class="tl">'
        "<td>célula um</td>"
        '<td><span class="ta">célula um</span></td>'
        "</tr></table>"
        '<ul><li><span class="tl">item um</span></li>'
        "</ul>",
        ".tl { table-layout: fixed; }"
        ".ta { table-layout: auto; }")
    block, linked_block, caption, row, item = (
        book.chapters[0].blocks)
    # Stated on the container around the prose, the
    # value is carried into the paragraph inside
    # it, and no further: it does not inherit, so
    # it rides only inside the stating element.
    fixed = frozenset({"table-layout:fixed"})
    assert shapes(block) == [
        ("EpubEmphasis", "Texto um.", fixed)]
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um", fixed)]
    # A value stated on the caption itself
    # replaces the table's; a value stated on
    # the row holds for its cells, and a nearer
    # stated ``auto`` in a cell resets back to
    # the initial value, riding unstated.
    assert shapes(caption) == [
        ("EpubEmphasis", "Legenda um", fixed)]
    first, second = row.cells
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula um", fixed)]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in second.segments] == [
        ("str", "célula um", frozenset())]
    assert ("EpubEmphasis", "item um",
            fixed) in shapes(item)


def test_cascade_specificity_and_important():
    book = linked(
        '<p>a <span class="x" '
        'style="table-layout: auto">1</span> '
        'b <span class="y" '
        'style="table-layout: auto">2</span> '
        'c <span class="y" style="table-layout: '
        'auto !important">3</span> '
        'd <span>4</span> e <span class="c">5</span> '
        'f <span class="c" id="i">6</span> '
        'g <span style="table-layout: fixed; '
        'table-layout: bogus; '
        'table-layout: auto">7</span> '
        'h <span style="table-layout: fixed; '
        "background: url(https://example.invalid/x)\">8"
        "</span> fim.</p>",
        ".x { table-layout: fixed; }"
        ".y { table-layout: fixed !important; }"
        "span { table-layout: fixed; }"
        ".c { table-layout: auto; }"
        "#i { table-layout: fixed; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1, reset to
    # the initial ``auto`` and so unstated);
    # sheet !important beats a normal inline (2);
    # inline !important beats everything (3).
    # Specificity: element (4), class over
    # element (5), id over class (6). The last
    # valid declaration wins (7); the valid
    # declaration beside a hostile one counts (8).
    fixed = frozenset({"table-layout:fixed"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "2", fixed),
        ("EpubEmphasis", "4", fixed),
        ("EpubEmphasis", "6", fixed),
        ("EpubEmphasis", "8", fixed),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_initial_reset_and_restore():
    book = linked(
        '<p>a <span class="tl">1<span class="ta">2'
        "</span>3</span> b "
        '<span class="ta">'
        '<span style="table-layout: fixed">4</span>'
        "</span> c "
        '<span class="tl">'
        '<span style="table-layout: initial">5</span>'
        '<span style="table-layout: inherit">6</span>'
        '<span style="table-layout: unset">7</span>'
        "</span> fim.</p>",
        ".tl { table-layout: fixed; }"
        ".ta { table-layout: auto; }")
    block = book.chapters[0].blocks[0]
    # A stated ``auto`` (2) resets the carried
    # ``fixed`` back to the initial value,
    # riding unstated, and the enclosing value
    # resumes after it (3) — the value rides
    # only inside the element stating it, as
    # the property does not inherit; a stated
    # ``fixed`` (4) replaces the carried value
    # rather than stacking with it.
    # ``initial`` (5) states that same ``auto``
    # and resets likewise, while
    # ``inherit``/``unset`` (6-7) state nothing,
    # so the value already carried is kept
    # through them.
    fixed = frozenset({"table-layout:fixed"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", fixed),
        ("EpubEmphasis", "3", fixed),
        ("EpubEmphasis", "4", fixed),
        ("EpubEmphasis", "67", fixed),
    ]


def test_allowlisted_values_only():
    book = linked(
        '<p>a <span style="table-layout: '
        'fixed">1</span> '
        'b <span style="table-layout: '
        'auto">2</span> '
        'c <span style="table-layout: '
        'separate">3</span> '
        'd <span style="table-layout: '
        'collapse">4</span> '
        'e <span style="table-layout: '
        'none">5</span> '
        'f <span style="table-layout: '
        'hidden">6</span> fim.</p>',
        "")
    block = book.chapters[0].blocks[0]
    # Only ``auto``/``fixed`` are read — the
    # values the CSS table model states (1, and
    # 2 the initial value riding unstated);
    # ``separate``/``collapse``/``none``/
    # ``hidden`` state nothing (3-6): they
    # belong to other properties, and no column
    # sizing is invented for a value to govern.
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1",
         frozenset({"table-layout:fixed"})),
    ]


def test_unread_values_state_nothing():
    book = linked(
        '<p>a <span style="table-layout: '
        'fixed fixed">1</span> '
        'b <span style="table-layout: '
        'fixed auto">2</span> '
        'c <span style="table-layout: '
        'inherit">3</span> '
        'd <span style="table-layout: '
        'unset">4</span> '
        'e <span style="table-layout: '
        'revert">5</span> '
        'f <span style="table-layout: '
        'var(--evil)">6</span> '
        'g <span style="table-layout: '
        'calc(fixed)">7</span> '
        'h <span style="table-layout: '
        'url(https://example.invalid/x)">8</span> '
        "i <span style=\"table-layout: "
        "'fixed'\">9</span> "
        'j <span style="-moz-table-layout: '
        'fixed">10</span> '
        'k <span style="table-layout: '
        'bogus">11</span> fim.</p>'
        '<p class="tl">l <span style="table-layout: '
        'bogus">12</span> '
        'm <span style="table-layout: '
        'var(--evil)">13</span> fim.</p>',
        ".tl { table-layout: fixed; }")
    first, second = book.chapters[0].blocks
    # A value beside another, a value twice,
    # inherit/unset/revert, a quoted or
    # functional value, a vendor-prefixed
    # spelling, and an unknown value state
    # nothing (1-11 plain text).
    assert [shape for shape in shapes(first)
            if shape[0] == "EpubEmphasis"] == []
    # An unread value states nothing at all: the
    # carried ``fixed`` stands through it
    # (12-13).
    assert shapes(second) == [
        ("EpubEmphasis",
         "l 12 m 13 fim.",
         frozenset({"table-layout:fixed"}))]
    html = (_segments_html(first.segments)
            + _segments_html(second.segments))
    assert "var(" not in html and "url(" not in html
    assert "example.invalid" not in html
    assert "bogus" not in html
    assert "-moz" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.tl { table-layout: fixed; }"
            "</style></head><body>"
            '<p>Um <span class="tl">1</span> e '
            '<span class="tl">a<span '
            'style="table-layout: auto">b'
            "</span>c</span> e "
            '<span class="tl">d<span '
            'style="table-layout: initial">e'
            "</span>f</span> e "
            '<span class="tl"><span '
            'style="table-layout: inherit">g</span></span> fim'
            '<table><caption style="table-layout: '
            'fixed">Legenda um</caption>'
            "<tr><td>célula um</td></tr></table>"
            '<p>Sem fechar <span class="tl">2 aberta'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    fixed = frozenset({"table-layout:fixed"})
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", fixed),
        ("EpubEmphasis", "a", fixed),
        ("EpubEmphasis", "c", fixed),
        # ``initial`` states the initial
        # ``auto``, so e resets unstated
        # between d and f.
        ("EpubEmphasis", "d", fixed),
        ("EpubEmphasis", "f", fixed),
        ("EpubEmphasis", "g", fixed),
    ]
    # A caption stated ``fixed`` in the HTML
    # fallback carries the value on its own
    # words.
    assert shapes(blocks[1]) == [
        ("EpubEmphasis", "Legenda um", fixed)]
    assert shapes(blocks[-2])[-1] == (
        "EpubEmphasis", "2 aberta", fixed)
    assert shapes(blocks[-1]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the value: a hand-built
    # run can only ever produce the allowlisted
    # declaration, several stated values get the
    # first usable one in sorted order, and a
    # multiple or hostile kind is never emitted,
    # while ``fixed`` is emitted as stated
    # however it was cased; the initial ``auto``
    # needs no declaration.
    assert _emphasized_html(
        "x", frozenset(
            {"table-layout:fixed", "evil"})) == (
        '<span style="table-layout: fixed">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"table-layout:FIXED"})) == (
        '<span style="table-layout: fixed">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"table-layout:fixed",
             "table-layout:auto"})) == (
        '<span style="table-layout: fixed">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"table-layout:fixed fixed"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"table-layout:separate"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"table-layout:collapse"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"table-layout:fixed;}</style>"
             "<script>alert(1)</script>"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"table-layout:auto"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"table-layout:initial"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"table-layout:inherit"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"table-layout:unset"})) == "x"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # The table-layout value and the
    # border-collapse value compose: each
    # longhand shows as its own fixed
    # declaration.
    assert _emphasized_html(
        "x", frozenset({"border-collapse:collapse",
                        "table-layout:fixed"})) == (
        '<span style="table-layout: fixed">'
        '<span style="border-collapse: collapse">'
        "x</span></span>")
