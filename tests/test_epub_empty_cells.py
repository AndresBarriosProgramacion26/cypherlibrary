"""EPUB CSS empty-cells: whether the borders
and backgrounds of the book's empty table
cells are shown. The reader now reads
``empty-cells`` from inline styles and the
chapter's stylesheets under the same cascade
as the other stated presentation, reduced to
one allowlisted ``empty-cells:<value>`` entry
(``show``/``hide`` only, the values the CSS
table model states) and shown as the one
fixed ``empty-cells`` declaration it names;
``show`` is the initial value, so it rides
unstated and stating it — or ``initial`` —
only resets an inherited value, while
``inherit``/``unset`` state nothing and keep
the enclosing value, a multiple or hostile
value states nothing while the words beside
it still show, and no CSS text reaches the
page. The value only governs empty table
cells the book itself states; no cell is
invented, and an empty cell carries no run
of words for it to ride on, so the carried
value does not hide any cell's borders or
background in the current layout."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_inline_values():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Um <span style="empty-cells: '
        'hide">dois</span> e '
        '<span style="empty-cells: '
        'HIDE">três</span> e '
        '<span style="empty-cells: show">'
        "quatro</span> fim.</p>"
        '<table style="empty-cells: hide">'
        "<caption>Legenda um</caption>"
        "<tr><td>célula um</td></tr></table>",
    ))]))
    block, caption, row = book.chapters[0].blocks
    # The words themselves are never rewritten; only
    # the showing is stated, canonicalised however
    # the book cased it. A stated ``show`` is the
    # initial value and rides unstated (quatro plain).
    assert str(block) == "Um dois e três e quatro fim."
    hide = frozenset({"empty-cells:hide"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "dois", hide),
        ("EpubEmphasis", "três", hide),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="empty-cells: '
            'hide">dois</span>') in html
    # Stated on the table, the value is inherited
    # by the caption and the cell inside it, as
    # in a browser.
    assert shapes(caption) == [
        ("EpubEmphasis", "Legenda um", hide)]
    assert _segments_html(caption.segments) == (
        '<span style="empty-cells: hide">'
        "Legenda um</span>")
    first = row.cells[0]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula um", hide)]


def test_stylesheet_container_links_cells_and_lists():
    book = linked(
        '<div class="eh"><p>Texto um.</p></div>'
        '<p>Texto <a class="eh" href="cap1.xhtml">'
        "nota um</a> fim.</p>"
        '<table class="es"><caption class="eh">'
        "Legenda um</caption>"
        '<tr class="eh">'
        "<td>célula um</td>"
        '<td><span class="es">célula um</span></td>'
        "</tr></table>"
        '<ul><li><span class="eh">item um</span></li>'
        "</ul>",
        ".eh { empty-cells: hide; }"
        ".es { empty-cells: show; }")
    block, linked_block, caption, row, item = (
        book.chapters[0].blocks)
    # Stated on the container around the prose, the
    # value is carried into the paragraph inside it.
    hide = frozenset({"empty-cells:hide"})
    assert shapes(block) == [
        ("EpubEmphasis", "Texto um.", hide)]
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um", hide)]
    # A value stated on the caption itself
    # replaces the table's; a value stated on
    # the row holds
    # for its cells, and a nearer stated ``show``
    # in a cell resets back to the initial value,
    # riding unstated.
    assert shapes(caption) == [
        ("EpubEmphasis", "Legenda um", hide)]
    first, second = row.cells
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula um", hide)]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in second.segments] == [
        ("str", "célula um", frozenset())]
    assert ("EpubEmphasis", "item um",
            hide) in shapes(item)


def test_cascade_specificity_and_important():
    book = linked(
        '<p>a <span class="x" '
        'style="empty-cells: show">1</span> '
        'b <span class="y" '
        'style="empty-cells: show">2</span> '
        'c <span class="y" style="empty-cells: '
        'show !important">3</span> '
        'd <span>4</span> e <span class="c">5</span> '
        'f <span class="c" id="i">6</span> '
        'g <span style="empty-cells: hide; '
        'empty-cells: bogus; '
        'empty-cells: show">7</span> '
        'h <span style="empty-cells: hide; '
        "background: url(https://example.invalid/x)\">8"
        "</span> fim.</p>",
        ".x { empty-cells: hide; }"
        ".y { empty-cells: hide !important; }"
        "span { empty-cells: hide; }"
        ".c { empty-cells: show; }"
        "#i { empty-cells: hide; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1, reset to
    # the initial ``show`` and so unstated); sheet
    # !important beats a normal inline (2);
    # inline !important beats everything (3).
    # Specificity: element (4), class over
    # element (5), id over class (6). The last
    # valid declaration wins (7); the valid
    # declaration beside a hostile one counts (8).
    hide = frozenset({"empty-cells:hide"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "2", hide),
        ("EpubEmphasis", "4", hide),
        ("EpubEmphasis", "6", hide),
        ("EpubEmphasis", "8", hide),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_initial_reset_and_restore():
    book = linked(
        '<p>a <span class="eh">1<span class="es">2'
        "</span>3</span> b "
        '<span class="es">'
        '<span style="empty-cells: hide">4</span>'
        "</span> c "
        '<span class="eh">'
        '<span style="empty-cells: initial">5</span>'
        '<span style="empty-cells: inherit">6</span>'
        '<span style="empty-cells: unset">7</span>'
        "</span> fim.</p>",
        ".eh { empty-cells: hide; }"
        ".es { empty-cells: show; }")
    block = book.chapters[0].blocks[0]
    # A stated ``show`` (2) resets the enclosing
    # ``hide`` back to the initial value, riding
    # unstated, and the enclosing value resumes
    # after it (3); a stated ``hide`` (4)
    # replaces the inherited value rather than
    # stacking with it. ``initial`` (5) states
    # that same ``show`` and resets likewise,
    # while ``inherit``/``unset`` (6-7) state
    # nothing, so the enclosing value is kept
    # through them.
    hide = frozenset({"empty-cells:hide"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", hide),
        ("EpubEmphasis", "3", hide),
        ("EpubEmphasis", "4", hide),
        ("EpubEmphasis", "67", hide),
    ]


def test_allowlisted_values_only():
    book = linked(
        '<p>a <span style="empty-cells: '
        'hide">1</span> '
        'b <span style="empty-cells: '
        'show">2</span> '
        'c <span style="empty-cells: '
        'none">3</span> '
        'd <span style="empty-cells: '
        'hidden">4</span> '
        'e <span style="empty-cells: '
        'collapse">5</span> '
        'f <span style="empty-cells: '
        'visible">6</span> fim.</p>',
        "")
    block = book.chapters[0].blocks[0]
    # Only ``show``/``hide`` are read — the
    # values the CSS table model states (1, and
    # 2 the initial value riding unstated);
    # ``none``/``hidden``/``collapse``/``visible``
    # state nothing (3-6): they belong to other
    # properties, and an empty cell carries no
    # run of words for a value to ride on.
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1",
         frozenset({"empty-cells:hide"})),
    ]


def test_unread_values_state_nothing():
    book = linked(
        '<p>a <span style="empty-cells: '
        'hide hide">1</span> '
        'b <span style="empty-cells: '
        'hide show">2</span> '
        'c <span style="empty-cells: '
        'inherit">3</span> '
        'd <span style="empty-cells: '
        'unset">4</span> '
        'e <span style="empty-cells: '
        'revert">5</span> '
        'f <span style="empty-cells: '
        'var(--evil)">6</span> '
        'g <span style="empty-cells: '
        'calc(hide)">7</span> '
        'h <span style="empty-cells: '
        'url(https://example.invalid/x)">8</span> '
        "i <span style=\"empty-cells: "
        "'hide'\">9</span> "
        'j <span style="-moz-empty-cells: '
        'hide">10</span> '
        'k <span style="empty-cells: '
        'bogus">11</span> fim.</p>'
        '<p class="eh">l <span style="empty-cells: '
        'bogus">12</span> '
        'm <span style="empty-cells: '
        'var(--evil)">13</span> fim.</p>',
        ".eh { empty-cells: hide; }")
    first, second = book.chapters[0].blocks
    # A value beside another, a value twice,
    # inherit/unset/revert, a quoted or
    # functional value, a vendor-prefixed
    # spelling, and an unknown value state
    # nothing (1-11 plain text).
    assert [shape for shape in shapes(first)
            if shape[0] == "EpubEmphasis"] == []
    # An unread value states nothing at all: the
    # enclosing ``hide`` stands through it
    # (12-13).
    assert shapes(second) == [
        ("EpubEmphasis",
         "l 12 m 13 fim.",
         frozenset({"empty-cells:hide"}))]
    html = (_segments_html(first.segments)
            + _segments_html(second.segments))
    assert "var(" not in html and "url(" not in html
    assert "example.invalid" not in html
    assert "bogus" not in html
    assert "-moz" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.eh { empty-cells: hide; }"
            "</style></head><body>"
            '<p>Um <span class="eh">1</span> e '
            '<span class="eh">a<span '
            'style="empty-cells: show">b'
            "</span>c</span> e "
            '<span class="eh">d<span '
            'style="empty-cells: initial">e'
            "</span>f</span> e "
            '<span class="eh"><span '
            'style="empty-cells: inherit">g</span></span> fim'
            '<table><caption style="empty-cells: '
            'hide">Legenda um</caption>'
            "<tr><td>célula um</td></tr></table>"
            '<p>Sem fechar <span class="eh">2 aberta'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    hide = frozenset({"empty-cells:hide"})
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", hide),
        ("EpubEmphasis", "a", hide),
        ("EpubEmphasis", "c", hide),
        # ``initial`` states the initial ``show``,
        # so e resets unstated between d and f.
        ("EpubEmphasis", "d", hide),
        ("EpubEmphasis", "f", hide),
        ("EpubEmphasis", "g", hide),
    ]
    # A caption stated ``hide`` in the HTML
    # fallback carries the value on its own
    # words.
    assert shapes(blocks[1]) == [
        ("EpubEmphasis", "Legenda um", hide)]
    assert shapes(blocks[-2])[-1] == (
        "EpubEmphasis", "2 aberta", hide)
    assert shapes(blocks[-1]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the value: a hand-built
    # run can only ever produce the allowlisted
    # declaration, several stated values get the
    # first usable one in sorted order, and a
    # multiple or hostile kind is never emitted,
    # while ``hide`` is emitted as stated
    # however it was cased; the initial ``show``
    # needs no declaration.
    assert _emphasized_html(
        "x", frozenset(
            {"empty-cells:hide", "evil"})) == (
        '<span style="empty-cells: hide">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"empty-cells:HIDE"})) == (
        '<span style="empty-cells: hide">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"empty-cells:hide",
             "empty-cells:show"})) == (
        '<span style="empty-cells: hide">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"empty-cells:hide hide"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"empty-cells:none"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"empty-cells:hidden"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"empty-cells:hide;}</style>"
             "<script>alert(1)</script>"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"empty-cells:show"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"empty-cells:initial"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"empty-cells:inherit"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"empty-cells:unset"})) == "x"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # The empty-cells value and the tab size
    # compose:
    # each longhand shows as its own fixed
    # declaration.
    assert _emphasized_html(
        "x", frozenset({"tab-size:4",
                        "empty-cells:hide"})) == (
        '<span style="empty-cells: hide">'
        '<span style="tab-size: 4">'
        "x</span></span>")
