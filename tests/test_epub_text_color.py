"""EPUB CSS color: a red-letter passage flattened to the
usual ink. The reader now reads ``color`` from inline
styles and the chapter's stylesheets under the same
cascade as the other stated presentation, reduced to
one canonical ``text-color:<colour>`` entry (an
allowlisted named colour or a ``#rrggbb`` hex value)
and shown as the one fixed ``color`` declaration it
names; ``initial`` switches an inherited colour back
to the usual one, ``transparent`` is never kept so
stated words cannot be made invisible, a functional
or hostile colour states nothing while the words
beside it still show, a colour stated on the
chapter's html/body is the page's own and is not
read, and no CSS text reaches the page."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_inline_named_and_hex_shown_not_kept():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Um <span style="color: red">termo</span> e '
        '<span style="color: #C00">nome</span> e '
        '<em style="color: #0000FF">ênfase</em> e '
        '<span style="color: crimson; '
        'text-decoration: underline">linha</span> fim.</p>',
    ))]))
    block = book.chapters[0].blocks[0]
    assert str(block) == "Um termo e nome e ênfase e linha fim."
    # A stated #rgb expands to the canonical #rrggbb; a
    # named colour is lowercased; the colour composes
    # with the emphasis and the line stated beside it.
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "termo",
         frozenset({"text-color:red"})),
        ("EpubEmphasis", "nome",
         frozenset({"text-color:#cc0000"})),
        ("EpubEmphasis", "ênfase",
         frozenset({"em", "text-color:#0000ff"})),
        ("EpubEmphasis", "linha",
         frozenset({"u", "text-color:crimson"})),
    ]
    html = _segments_html(block.segments)
    assert '<span style="color: red">termo</span>' in html
    assert '<span style="color: #cc0000">nome</span>' in html
    assert ('<span style="color: #0000ff">'
            "<em>ênfase</em></span>") in html
    # The colour wraps the line, so an underline with no
    # colour of its own is drawn in the words' colour.
    assert ('<span style="color: crimson"><u>linha</u>'
            "</span>") in html


def test_stylesheet_container_links_cells_and_lists():
    book = linked(
        '<div class="red"><p>Texto um.</p></div>'
        '<p>Texto <a class="red" href="cap1.xhtml">'
        "nota um</a> fim.</p>"
        '<table><tr class="blue"><td>célula um</td>'
        '<td><span class="red">célula dois</span></td>'
        "</tr></table>"
        '<ul><li><span class="red">item um</span></li></ul>',
        ".red { color: crimson; }"
        ".blue { color: navy; }")
    block, linked_block, row, item = book.chapters[0].blocks
    # Stated on the container around the prose, the
    # colour is carried into the paragraph inside.
    assert ("EpubEmphasis", "Texto um.",
            frozenset({"text-color:crimson"})
            ) in shapes(block)
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um", frozenset({"text-color:crimson"}))]
    # The book's colour shows inside the reader's
    # anchor; the anchor itself still marks the link.
    assert ('<a href="#chapter-0">'
            '<span style="color: crimson">nota um</span>'
            "</a>") in _segments_html(linked_block.segments)
    # A colour stated on the row is inherited by its
    # cells; a nearer statement in a cell wins.
    first, second = row.cells
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula um",
         frozenset({"text-color:navy"}))]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in second.segments] == [
        ("EpubEmphasis", "célula dois",
         frozenset({"text-color:crimson"}))]
    assert ("EpubEmphasis", "item um",
            frozenset({"text-color:crimson"})
            ) in shapes(item)


def test_page_colour_not_read():
    # A colour stated on the chapter's html/body — by
    # stylesheet rule or inline — is the page's own
    # colour, the reader theme's to choose; only a
    # colour stated inside it is the book's.
    book = linked(
        '<p>Um <span class="red">dois</span>.</p>',
        "html { color: green; } body { color: blue; }"
        ".red { color: red; }")
    block = book.chapters[0].blocks[0]
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "dois",
         frozenset({"text-color:red"}))]
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'style="color: green"><head><title>Capítulo</title>'
        '</head><body style="color: blue">'
        "<p>Um.</p></body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", xhtml)]))
    assert shapes(book.chapters[0].blocks[0]) == [
        ("str", "Um.", frozenset())]


def test_initial_resets_replaces_and_restores():
    book = linked(
        '<p>a <span class="red">1<span class="plain">2'
        "</span>3</span> b "
        '<span class="red">'
        '<span style="color: blue">4</span></span> c '
        '<span class="red">'
        '<span style="color: currentcolor">5</span>'
        "</span> d "
        '<span class="red">'
        '<span style="color: inherit">6</span></span> e '
        '<span class="red">'
        '<span style="color: unset">7</span></span> '
        "fim.</p>",
        ".red { color: red; }"
        ".plain { color: initial; }")
    block = book.chapters[0].blocks[0]
    # A stated initial (2) returns the words to the
    # usual colour inside the red passage, and the red
    # resumes after it (3); a stated blue (4) replaces
    # the inherited red. currentcolor, inherit, and
    # unset each compute to the enclosing colour for
    # ``color``, so the red stands (5-7).
    red = frozenset({"text-color:red"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", red),
        ("EpubEmphasis", "3", red),
        ("EpubEmphasis", "4",
         frozenset({"text-color:blue"})),
        ("EpubEmphasis", "5", red),
        ("EpubEmphasis", "6", red),
        ("EpubEmphasis", "7", red),
    ]
    assert "2" in str(block)


def test_cascade_and_last_valid_wins():
    book = linked(
        '<p>a <span class="x" style="color: initial">1'
        "</span> "
        'b <span class="y" style="color: initial">2'
        "</span> "
        'c <span class="y" '
        'style="color: initial !important">3</span> '
        'd <span style="color: blue; color: bogus; '
        'color: red">4</span> '
        'e <span style="color: red; '
        "background: url(https://example.invalid/x)\">5"
        "</span> fim.</p>",
        ".x { color: red; }"
        ".y { color: red !important; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1 usual colour);
    # sheet !important beats a normal inline (2);
    # inline !important beats everything (3 usual).
    # The last valid declaration wins (4); the valid
    # declaration beside a hostile one counts (5).
    red = frozenset({"text-color:red"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "2", red),
        ("EpubEmphasis", "4", red),
        ("EpubEmphasis", "5", red),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_unread_values_state_nothing():
    book = linked(
        '<p>a <span style="color: transparent">1</span> '
        'b <span class="red">'
        '<span style="color: transparent">2</span>'
        "</span> "
        'c <span style="color: rgb(255, 0, 0)">3</span> '
        'd <span style="color: hsl(0, 100%, 50%)">4</span> '
        'e <span style="color: var(--evil)">5</span> '
        'f <span style="color: '
        'url(https://example.invalid/x)">6</span> '
        'g <span style="color: #ff000080">7</span> '
        'h <span style="color: canvastext">8</span> '
        'i <span style="color: bogus">9</span> fim.</p>',
        ".red { color: red; }")
    block = book.chapters[0].blocks[0]
    # Transparent is never kept, so stated words cannot
    # be made invisible: alone it reads as plain text
    # (1), and inside a red passage the red stands (2).
    # A functional, variable, url, alpha-hex, system, or
    # unknown colour states nothing (3-9 plain text).
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "2",
         frozenset({"text-color:red"})),
    ]
    html = _segments_html(block.segments)
    assert "transparent" not in html and "rgb(" not in html
    assert "hsl(" not in html and "var(" not in html
    assert "example.invalid" not in html and "url(" not in html
    assert "canvastext" not in html and "bogus" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.red { color: red; }"
            "</style></head><body>"
            '<p>Um <span class="red">texto um</span> e '
            '<span class="red">a<span '
            'style="color: initial">b'
            "</span>c</span> fim"
            '<p>Sem fechar <span class="red">aberta aqui'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    red = frozenset({"text-color:red"})
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "texto um", red),
        ("EpubEmphasis", "a", red),
        ("EpubEmphasis", "c", red),
    ]
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "aberta aqui", red)
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the colour: a hand-built run
    # can only ever produce the canonical declaration,
    # several stated colours get the first usable one in
    # sorted order, and a hostile, transparent, or
    # reset kind is never emitted.
    assert _emphasized_html(
        "x", frozenset({"text-color:red", "evil"})) == (
        '<span style="color: red">x</span>')
    assert _emphasized_html(
        "x", frozenset({"text-color:#F00"})) == (
        '<span style="color: #ff0000">x</span>')
    assert _emphasized_html(
        "x", frozenset({"text-color:red",
                        "text-color:#0000ff"})) == (
        '<span style="color: #0000ff">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"text-color:red;}</style>"
             "<script>alert(1)</script>"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"text-color:transparent"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"text-color:initial"})) == "x"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # The words' colour and a line's own colour compose:
    # the line keeps its stated colour inside the
    # coloured words.
    assert _emphasized_html(
        "x", frozenset({"u", "text-color:red",
                        "decoration-color:blue"})) == (
        '<span style="color: red">'
        '<u style="text-decoration-color: blue">x</u>'
        "</span>")
