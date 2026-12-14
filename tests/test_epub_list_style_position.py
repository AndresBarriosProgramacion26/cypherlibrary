"""EPUB CSS list-style-position: where a
list item's marker sits. The reader now
reads ``list-style-position`` from inline
styles and the chapter's stylesheets under
the same cascade as the other stated
presentation, reduced to one
``list-style-position:<value>`` entry
carrying only the allowlisted keyword
``inside`` (the marker flowing with the
item's text) and shown as the one fixed
``list-style-position:inside`` declaration;
``outside`` is the initial value, so it
rides unstated and stating it — or
``initial`` — only resets an inherited
value, while ``inherit``/``unset`` state
nothing and keep the enclosing value, a
keyword beside another, a keyword twice,
``revert``, quoted or functional values,
the ``list-style`` shorthand, and a hostile
value state nothing while the words beside
it still show, and no CSS text reaches the
page. ``list-style-position`` inherits, so
a value stated on a container or list is
carried to the words inside it until a
nearer element states its own. This reader
rebuilds lists in its own markup and the
carried value rides on the run's span, so
it may not move the rebuilt marker in the
current layout; no marker is invented."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_inline_values():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Um <span style="list-style-position: '
        'INSIDE">dois</span> e '
        '<span style="list-style-position: '
        'outside">três</span> fim.</p>'
        '<ul style="list-style-position: inside">'
        "<li>item um</li>"
        '<li style="list-style-position: outside">'
        "item dois</li></ul>",
    ))]))
    block, first, second = book.chapters[0].blocks
    # The words themselves are never rewritten; only
    # the marker position is stated, canonicalised
    # however the book cased it (dois). A stated
    # ``outside`` is the initial value and rides
    # unstated (três plain).
    assert str(block) == "Um dois e três fim."
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "dois",
         frozenset({"list-style-position:inside"})),
    ]
    assert _segments_html(block.segments) == (
        'Um <span style="list-style-position:inside">'
        "dois</span> e três fim.")
    # Stated on the list, the value is inherited
    # by its items; an item stating ``outside``
    # resets back to the initial value, riding
    # unstated.
    inside = frozenset({"list-style-position:inside"})
    assert shapes(first) == [
        ("EpubEmphasis", "item um", inside)]
    assert shapes(second) == [
        ("str", "item dois", frozenset())]


def test_stylesheet_container_links_cells_and_lists():
    book = linked(
        '<div class="li"><p>Texto um.</p></div>'
        '<p>Texto <a class="li" href="cap1.xhtml">'
        "nota um</a> fim.</p>"
        '<table class="li"><caption class="lo">'
        "Legenda um</caption>"
        '<tr class="li">'
        "<td>célula um</td>"
        '<td><span class="lo">célula um</span></td>'
        "</tr></table>"
        '<ul><li><span class="li">item um</span></li>'
        "</ul>",
        ".li { list-style-position: inside; }"
        ".lo { list-style-position: outside; }")
    block, linked_block, caption, row, item = (
        book.chapters[0].blocks)
    # Stated on the container around the prose, the
    # value is inherited by the paragraph inside
    # it, and no further.
    inside = frozenset({"list-style-position:inside"})
    assert shapes(block) == [
        ("EpubEmphasis", "Texto um.", inside)]
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um", inside)]
    # A value stated on the caption itself
    # replaces the table's inherited one (the
    # initial ``outside``, riding unstated); a
    # value stated on the row holds for its
    # cells, and a nearer stated ``outside`` in
    # a cell resets back to the initial value,
    # riding unstated.
    assert shapes(caption) == [
        ("str", "Legenda um", frozenset())]
    first, second = row.cells
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula um", inside)]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in second.segments] == [
        ("str", "célula um", frozenset())]
    assert ("EpubEmphasis", "item um",
            inside) in shapes(item)


def test_cascade_specificity_and_important():
    book = linked(
        '<p>a <span class="x" '
        'style="list-style-position: outside">1</span> '
        'b <span class="y" '
        'style="list-style-position: outside">2</span> '
        'c <span class="y" style="list-style-position: '
        'outside !important">3</span> '
        'd <span>4</span> e <span class="c">5</span> '
        'f <span class="c" id="i">6</span> '
        'g <span style="list-style-position: inside; '
        'list-style-position: bogus; '
        'list-style-position: outside">7</span> '
        'h <span style="list-style-position: inside; '
        "background: url(https://example.invalid/x)\">8"
        "</span> fim.</p>",
        ".x { list-style-position: inside; }"
        ".y { list-style-position: inside !important; }"
        "span { list-style-position: inside; }"
        ".c { list-style-position: outside; }"
        "#i { list-style-position: inside; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1, reset to
    # the initial ``outside`` and so unstated);
    # sheet !important beats a normal inline (2);
    # inline !important beats everything (3).
    # Specificity: element (4), class over
    # element (5), id over class (6). The last
    # valid declaration wins (7); the valid
    # declaration beside a hostile one counts (8).
    inside = frozenset({"list-style-position:inside"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "2", inside),
        ("EpubEmphasis", "4", inside),
        ("EpubEmphasis", "6", inside),
        ("EpubEmphasis", "8", inside),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_initial_reset_and_restore():
    book = linked(
        '<p>a <span class="li">1<span class="lo">2'
        "</span>3</span> b "
        '<span class="lo">'
        '<span style="list-style-position: inside">4</span>'
        "</span> c "
        '<span class="li">'
        '<span style="list-style-position: initial">5</span>'
        '<span style="list-style-position: outside">6</span>'
        '<span style="list-style-position: inherit">7</span>'
        '<span style="list-style-position: unset">8</span>'
        "</span> fim.</p>",
        ".li { list-style-position: inside; }"
        ".lo { list-style-position: outside; }")
    block = book.chapters[0].blocks[0]
    # A stated ``outside`` (2) resets the
    # inherited position back to the initial
    # value, riding unstated, and the enclosing
    # value resumes after it (3), as the
    # property inherits; a stated ``inside``
    # (4) replaces the enclosing value rather
    # than stacking with it. ``initial`` (5)
    # and a stated ``outside`` (6) state that
    # same initial value and reset likewise,
    # while ``inherit``/``unset`` (7-8) state
    # nothing, so the enclosing value is kept
    # through them.
    inside = frozenset({"list-style-position:inside"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", inside),
        ("EpubEmphasis", "3", inside),
        ("EpubEmphasis", "4", inside),
        ("EpubEmphasis", "78", inside),
    ]


def test_unread_values_state_nothing():
    book = linked(
        '<p>a <span style="list-style-position: '
        'inside inside">1</span> '
        'b <span style="list-style-position: '
        'inside outside">2</span> '
        'c <span style="list-style-position: '
        'revert">3</span> '
        'd <span style="list-style-position: '
        'var(--evil)">4</span> '
        'e <span style="list-style-position: '
        'calc(inside)">5</span> '
        'f <span style="list-style-position: '
        'url(https://example.invalid/x)">6</span> '
        "g <span style=\"list-style-position: "
        "'inside'\">7</span> "
        'h <span style="-moz-list-style-position: '
        'inside">8</span> '
        'i <span style="list-style: inside square">9</span> '
        'j <span style="list-style-position: '
        'bogus">10</span> fim.</p>'
        '<p class="li">k <span style="list-style-position: '
        'bogus">11</span> '
        'l <span style="list-style-position: '
        'var(--evil)">12</span> fim.</p>',
        ".li { list-style-position: inside; }")
    first, second = book.chapters[0].blocks
    # A keyword twice, a keyword beside
    # another, revert, a quoted or functional
    # value, a vendor-prefixed spelling, the
    # ``list-style`` shorthand, and an unknown
    # value state nothing (1-10 plain text),
    # and no marker is invented for them.
    assert [shape for shape in shapes(first)
            if shape[0] == "EpubEmphasis"] == []
    # An unread value states nothing at all: the
    # inherited position stands through it
    # (11-12).
    assert shapes(second) == [
        ("EpubEmphasis",
         "k 11 l 12 fim.",
         frozenset({"list-style-position:inside"}))]
    html = (_segments_html(first.segments)
            + _segments_html(second.segments))
    assert "var(" not in html and "url(" not in html
    assert "example.invalid" not in html
    assert "bogus" not in html
    assert "-moz" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.li { list-style-position: inside; }"
            "</style></head><body>"
            '<p>Um <span class="li">1</span> e '
            '<span class="li">a<span '
            'style="list-style-position: outside">b'
            "</span>c</span> e "
            '<span class="li">d<span '
            'style="list-style-position: initial">e'
            "</span>f</span> e "
            '<span class="li"><span '
            'style="list-style-position: inherit">g</span></span> fim</p>'
            '<ul><li class="li">item um</li></ul>'
            '<p>Sem fechar <span class="li">2 aberta'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    inside = frozenset({"list-style-position:inside"})
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", inside),
        ("EpubEmphasis", "a", inside),
        ("EpubEmphasis", "c", inside),
        # ``initial`` states the initial
        # ``outside``, so e resets unstated
        # between d and f.
        ("EpubEmphasis", "d", inside),
        ("EpubEmphasis", "f", inside),
        ("EpubEmphasis", "g", inside),
    ]
    # An item stated with the position in the
    # HTML fallback carries the value on its
    # words.
    assert shapes(blocks[1]) == [
        ("EpubEmphasis", "item um", inside)]
    assert shapes(blocks[-2])[-1] == (
        "EpubEmphasis", "2 aberta", inside)
    assert shapes(blocks[-1]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the value: a hand-built
    # run can only ever produce the one fixed
    # declaration, several stated values get the
    # first usable one in sorted order, and a
    # multiple or hostile kind is never emitted,
    # while a stated position is emitted however
    # it was cased; the initial ``outside`` needs
    # no declaration.
    assert _emphasized_html(
        "x", frozenset(
            {"list-style-position:inside", "evil"})) == (
        '<span style="list-style-position:inside">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"list-style-position:INSIDE"})) == (
        '<span style="list-style-position:inside">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"list-style-position:inside",
             "list-style-position:outside"})) == (
        '<span style="list-style-position:inside">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"list-style-position:inside inside"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"list-style-position:inside;}</style>"
             "<script>alert(1)</script>"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"list-style-position:outside"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"list-style-position:initial"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"list-style-position:inherit"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"list-style-position:unset"})) == "x"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # The list-style-position value and the
    # border-spacing value compose: each
    # longhand shows as its own fixed
    # declaration.
    assert _emphasized_html(
        "x", frozenset({"border-spacing:8px",
                        "list-style-position:inside"})) == (
        '<span style="list-style-position:inside">'
        '<span style="border-spacing: 8px">'
        "x</span></span>")


def test_list_context_nested_and_marker_type():
    book = linked(
        '<ul style="list-style-position: inside; '
        'list-style-type: square"><li>externo um'
        '<ul style="list-style-position: outside">'
        "<li>interno um</li></ul></li>"
        "<li>externo dois</li></ul>"
        '<ol style="list-style-position: inside">'
        "<li>numerado um</li></ol>",
        "")
    outer, inner, outer_two, numbered = (
        book.chapters[0].blocks)
    # The stated position rides the items'
    # words while the marker style the list
    # already carried stays its own: the two
    # longhands compose, neither replacing the
    # other. A nested list stating ``outside``
    # resets its items back to the hanging
    # marker, and the enclosing list's value
    # resumes for the item after it.
    inside = frozenset({"list-style-position:inside"})
    assert shapes(outer) == [
        ("EpubEmphasis", "externo um", inside)]
    assert outer.list_style == "square"
    assert shapes(inner) == [
        ("str", "interno um", frozenset())]
    assert shapes(outer_two) == [
        ("EpubEmphasis", "externo dois", inside)]
    assert outer_two.list_style == "square"
    assert shapes(numbered) == [
        ("EpubEmphasis", "numerado um", inside)]
    assert numbered.list_kind == "ol"
