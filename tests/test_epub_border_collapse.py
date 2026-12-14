"""EPUB CSS border-collapse: whether
adjoining table cell borders are merged into
one. The reader now reads ``border-collapse``
from inline styles and the chapter's
stylesheets under the same cascade as the
other stated presentation, reduced to one
allowlisted ``border-collapse:<value>`` entry
(``separate``/``collapse`` only, the values
the CSS table model states) and shown as the
one fixed ``border-collapse`` declaration it
names; ``separate`` is the initial value, so
it rides unstated and stating it — or
``initial`` — only resets an inherited
value, while ``inherit``/``unset`` state
nothing and keep the enclosing value, a
multiple or hostile value states nothing
while the words beside it still show, and no
CSS text reaches the page. The value only
governs table cell borders the book itself
states; no border is invented, and this
reader's own table layout collapses borders
by default, the carried value riding on the
run's span, so a stated ``separate`` does
not separate the table's borders in the
current layout."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_inline_values():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Um <span style="border-collapse: '
        'collapse">dois</span> e '
        '<span style="border-collapse: '
        'COLLAPSE">três</span> e '
        '<span style="border-collapse: separate">'
        "quatro</span> fim.</p>"
        '<table style="border-collapse: collapse">'
        "<caption>Legenda um</caption>"
        "<tr><td>célula um</td></tr></table>",
    ))]))
    block, caption, row = book.chapters[0].blocks
    # The words themselves are never rewritten; only
    # the merging is stated, canonicalised however
    # the book cased it. A stated ``separate`` is
    # the initial value and rides unstated (quatro
    # plain).
    assert str(block) == "Um dois e três e quatro fim."
    collapse = frozenset({"border-collapse:collapse"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "dois", collapse),
        ("EpubEmphasis", "três", collapse),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="border-collapse: '
            'collapse">dois</span>') in html
    # Stated on the table, the value is inherited
    # by the caption and the cell inside it, as
    # in a browser.
    assert shapes(caption) == [
        ("EpubEmphasis", "Legenda um", collapse)]
    assert _segments_html(caption.segments) == (
        '<span style="border-collapse: collapse">'
        "Legenda um</span>")
    first = row.cells[0]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula um", collapse)]


def test_stylesheet_container_links_cells_and_lists():
    book = linked(
        '<div class="bc"><p>Texto um.</p></div>'
        '<p>Texto <a class="bc" href="cap1.xhtml">'
        "nota um</a> fim.</p>"
        '<table class="bs"><caption class="bc">'
        "Legenda um</caption>"
        '<tr class="bc">'
        "<td>célula um</td>"
        '<td><span class="bs">célula um</span></td>'
        "</tr></table>"
        '<ul><li><span class="bc">item um</span></li>'
        "</ul>",
        ".bc { border-collapse: collapse; }"
        ".bs { border-collapse: separate; }")
    block, linked_block, caption, row, item = (
        book.chapters[0].blocks)
    # Stated on the container around the prose, the
    # value is carried into the paragraph inside it.
    collapse = frozenset({"border-collapse:collapse"})
    assert shapes(block) == [
        ("EpubEmphasis", "Texto um.", collapse)]
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um", collapse)]
    # A value stated on the caption itself
    # replaces the table's; a value stated on
    # the row holds
    # for its cells, and a nearer stated
    # ``separate`` in a cell resets back to the
    # initial value, riding unstated.
    assert shapes(caption) == [
        ("EpubEmphasis", "Legenda um", collapse)]
    first, second = row.cells
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula um", collapse)]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in second.segments] == [
        ("str", "célula um", frozenset())]
    assert ("EpubEmphasis", "item um",
            collapse) in shapes(item)


def test_cascade_specificity_and_important():
    book = linked(
        '<p>a <span class="x" '
        'style="border-collapse: separate">1</span> '
        'b <span class="y" '
        'style="border-collapse: separate">2</span> '
        'c <span class="y" style="border-collapse: '
        'separate !important">3</span> '
        'd <span>4</span> e <span class="c">5</span> '
        'f <span class="c" id="i">6</span> '
        'g <span style="border-collapse: collapse; '
        'border-collapse: bogus; '
        'border-collapse: separate">7</span> '
        'h <span style="border-collapse: collapse; '
        "background: url(https://example.invalid/x)\">8"
        "</span> fim.</p>",
        ".x { border-collapse: collapse; }"
        ".y { border-collapse: collapse !important; }"
        "span { border-collapse: collapse; }"
        ".c { border-collapse: separate; }"
        "#i { border-collapse: collapse; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1, reset to
    # the initial ``separate`` and so unstated);
    # sheet !important beats a normal inline (2);
    # inline !important beats everything (3).
    # Specificity: element (4), class over
    # element (5), id over class (6). The last
    # valid declaration wins (7); the valid
    # declaration beside a hostile one counts (8).
    collapse = frozenset({"border-collapse:collapse"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "2", collapse),
        ("EpubEmphasis", "4", collapse),
        ("EpubEmphasis", "6", collapse),
        ("EpubEmphasis", "8", collapse),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_initial_reset_and_restore():
    book = linked(
        '<p>a <span class="bc">1<span class="bs">2'
        "</span>3</span> b "
        '<span class="bs">'
        '<span style="border-collapse: collapse">4</span>'
        "</span> c "
        '<span class="bc">'
        '<span style="border-collapse: initial">5</span>'
        '<span style="border-collapse: inherit">6</span>'
        '<span style="border-collapse: unset">7</span>'
        "</span> fim.</p>",
        ".bc { border-collapse: collapse; }"
        ".bs { border-collapse: separate; }")
    block = book.chapters[0].blocks[0]
    # A stated ``separate`` (2) resets the
    # enclosing ``collapse`` back to the initial
    # value, riding unstated, and the enclosing
    # value resumes after it (3); a stated
    # ``collapse`` (4) replaces the inherited
    # value rather than stacking with it.
    # ``initial`` (5) states that same
    # ``separate`` and resets likewise, while
    # ``inherit``/``unset`` (6-7) state nothing,
    # so the enclosing value is kept through
    # them.
    collapse = frozenset({"border-collapse:collapse"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", collapse),
        ("EpubEmphasis", "3", collapse),
        ("EpubEmphasis", "4", collapse),
        ("EpubEmphasis", "67", collapse),
    ]


def test_allowlisted_values_only():
    book = linked(
        '<p>a <span style="border-collapse: '
        'collapse">1</span> '
        'b <span style="border-collapse: '
        'separate">2</span> '
        'c <span style="border-collapse: '
        'none">3</span> '
        'd <span style="border-collapse: '
        'hidden">4</span> '
        'e <span style="border-collapse: '
        'show">5</span> '
        'f <span style="border-collapse: '
        'hide">6</span> fim.</p>',
        "")
    block = book.chapters[0].blocks[0]
    # Only ``separate``/``collapse`` are read —
    # the values the CSS table model states (1,
    # and 2 the initial value riding unstated);
    # ``none``/``hidden``/``show``/``hide``
    # state nothing (3-6): they belong to other
    # properties, and no border is invented for
    # a value to govern.
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1",
         frozenset({"border-collapse:collapse"})),
    ]


def test_unread_values_state_nothing():
    book = linked(
        '<p>a <span style="border-collapse: '
        'collapse collapse">1</span> '
        'b <span style="border-collapse: '
        'collapse separate">2</span> '
        'c <span style="border-collapse: '
        'inherit">3</span> '
        'd <span style="border-collapse: '
        'unset">4</span> '
        'e <span style="border-collapse: '
        'revert">5</span> '
        'f <span style="border-collapse: '
        'var(--evil)">6</span> '
        'g <span style="border-collapse: '
        'calc(collapse)">7</span> '
        'h <span style="border-collapse: '
        'url(https://example.invalid/x)">8</span> '
        "i <span style=\"border-collapse: "
        "'collapse'\">9</span> "
        'j <span style="-moz-border-collapse: '
        'collapse">10</span> '
        'k <span style="border-collapse: '
        'bogus">11</span> fim.</p>'
        '<p class="bc">l <span style="border-collapse: '
        'bogus">12</span> '
        'm <span style="border-collapse: '
        'var(--evil)">13</span> fim.</p>',
        ".bc { border-collapse: collapse; }")
    first, second = book.chapters[0].blocks
    # A value beside another, a value twice,
    # inherit/unset/revert, a quoted or
    # functional value, a vendor-prefixed
    # spelling, and an unknown value state
    # nothing (1-11 plain text).
    assert [shape for shape in shapes(first)
            if shape[0] == "EpubEmphasis"] == []
    # An unread value states nothing at all: the
    # enclosing ``collapse`` stands through it
    # (12-13).
    assert shapes(second) == [
        ("EpubEmphasis",
         "l 12 m 13 fim.",
         frozenset({"border-collapse:collapse"}))]
    html = (_segments_html(first.segments)
            + _segments_html(second.segments))
    assert "var(" not in html and "url(" not in html
    assert "example.invalid" not in html
    assert "bogus" not in html
    assert "-moz" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.bc { border-collapse: collapse; }"
            "</style></head><body>"
            '<p>Um <span class="bc">1</span> e '
            '<span class="bc">a<span '
            'style="border-collapse: separate">b'
            "</span>c</span> e "
            '<span class="bc">d<span '
            'style="border-collapse: initial">e'
            "</span>f</span> e "
            '<span class="bc"><span '
            'style="border-collapse: inherit">g</span></span> fim'
            '<table><caption style="border-collapse: '
            'collapse">Legenda um</caption>'
            "<tr><td>célula um</td></tr></table>"
            '<p>Sem fechar <span class="bc">2 aberta'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    collapse = frozenset({"border-collapse:collapse"})
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", collapse),
        ("EpubEmphasis", "a", collapse),
        ("EpubEmphasis", "c", collapse),
        # ``initial`` states the initial
        # ``separate``, so e resets unstated
        # between d and f.
        ("EpubEmphasis", "d", collapse),
        ("EpubEmphasis", "f", collapse),
        ("EpubEmphasis", "g", collapse),
    ]
    # A caption stated ``collapse`` in the HTML
    # fallback carries the value on its own
    # words.
    assert shapes(blocks[1]) == [
        ("EpubEmphasis", "Legenda um", collapse)]
    assert shapes(blocks[-2])[-1] == (
        "EpubEmphasis", "2 aberta", collapse)
    assert shapes(blocks[-1]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the value: a hand-built
    # run can only ever produce the allowlisted
    # declaration, several stated values get the
    # first usable one in sorted order, and a
    # multiple or hostile kind is never emitted,
    # while ``collapse`` is emitted as stated
    # however it was cased; the initial
    # ``separate`` needs no declaration.
    assert _emphasized_html(
        "x", frozenset(
            {"border-collapse:collapse", "evil"})) == (
        '<span style="border-collapse: collapse">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"border-collapse:COLLAPSE"})) == (
        '<span style="border-collapse: collapse">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"border-collapse:collapse",
             "border-collapse:separate"})) == (
        '<span style="border-collapse: collapse">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"border-collapse:collapse collapse"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"border-collapse:none"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"border-collapse:hide"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"border-collapse:collapse;}</style>"
             "<script>alert(1)</script>"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"border-collapse:separate"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"border-collapse:initial"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"border-collapse:inherit"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"border-collapse:unset"})) == "x"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # The border-collapse value and the
    # empty-cells value compose: each longhand
    # shows as its own fixed declaration.
    assert _emphasized_html(
        "x", frozenset({"empty-cells:hide",
                        "border-collapse:collapse"})) == (
        '<span style="border-collapse: collapse">'
        '<span style="empty-cells: hide">'
        "x</span></span>")
