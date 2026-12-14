"""EPUB CSS text-emphasis-position: where the
emphasis marks beside the book's words sit
flattened to the usual side. The reader now reads
``text-emphasis-position`` from inline styles and
the chapter's stylesheets under the same cascade
as the emphasis style and colour, reduced to one
allowlisted keyword or keyword pair carried as
``emphasis-position:<position>`` and shown as the
one fixed declaration it names; a nested stated
position replaces an enclosing one, the
``text-emphasis`` shorthand names no position and
so neither states nor resets it, unread values
state nothing while the words beside them still
show, and no CSS text reaches the page."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def position(value):
    return f"emphasis-position:{value}"


def style(value):
    return f"emphasis-style:{value}"


def color(value):
    return f"emphasis-color:{value}"


def marked(block):
    return [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"]


def test_inline_canonical_and_composes():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Um <span style="text-emphasis-style: filled dot; '
        'text-emphasis-position: under">termo</span> e '
        '<span style="text-emphasis: open circle red; '
        'text-emphasis-position: right under">nome</span> e '
        '<span style="text-emphasis-style: sesame; '
        'text-emphasis-position:   LEFT   Over  ">'
        "título</span> e "
        '<span style="text-emphasis-position: over">'
        "preço</span> fim.</p>",
    ))]))
    block = book.chapters[0].blocks[0]
    assert str(block) == "Um termo e nome e título e preço fim."
    # A bare under is kept as stated beside its
    # marks, the omitted half left to the browser;
    # a pair stated horizontal-first is canonicalized
    # vertical-first however the book ordered, cased,
    # or spaced it; a position with no marks of its
    # own is still carried.
    assert marked(block) == [
        ("EpubEmphasis", "termo",
         frozenset({style("filled dot"),
                    position("under")})),
        ("EpubEmphasis", "nome",
         frozenset({style("open circle"), color("red"),
                    position("under right")})),
        ("EpubEmphasis", "título",
         frozenset({style("sesame"),
                    position("over left")})),
        ("EpubEmphasis", "preço",
         frozenset({position("over")})),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="text-emphasis-style: filled dot; '
            'text-emphasis-position: under">termo</span>') in html
    assert ('<span style="text-emphasis-style: open circle; '
            'text-emphasis-color: red; '
            'text-emphasis-position: under right">'
            "nome</span>") in html
    assert ('<span style="text-emphasis-position: over">'
            "preço</span>") in html


def test_stylesheet_container_links_cells_and_lists():
    book = linked(
        '<div class="marked"><p>Texto um.</p></div>'
        '<p>Texto <a class="marked" href="cap1.xhtml">'
        "nota um</a> fim.</p>"
        '<table><tr><td><span class="marked">célula um'
        "</span></td></tr></table>"
        '<ul><li><span class="marked">item um</span>'
        "</li></ul>",
        ".marked { text-emphasis: filled sesame red; "
        "text-emphasis-position: under left; }")
    block, linked_block, row, item = book.chapters[0].blocks
    expected = frozenset({style("filled sesame"),
                          color("red"),
                          position("under left")})
    # Stated on the container around the prose, the
    # positioned marks are carried into the paragraph
    # inside; links, cells, and list items carry
    # them the same way.
    assert ("EpubEmphasis", "Texto um.", expected) \
        in shapes(block)
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um", expected)]
    cell = row.cells[0]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in cell.segments] == [
        ("EpubEmphasis", "célula um", expected)]
    assert ("EpubEmphasis", "item um", expected) \
        in shapes(item)


def test_nested_override_and_reset_to_over():
    book = linked(
        '<p>a <span class="marked">1<span class="plain">2'
        "</span>3</span> b "
        '<span class="marked">'
        '<span style="text-emphasis-position: over right">4'
        "</span></span> c "
        '<span style="text-emphasis-position: over">5</span>'
        " fim.</p>",
        ".marked { text-emphasis: filled dot red; "
        "text-emphasis-position: under; }"
        ".plain { text-emphasis-position: over; }")
    block = book.chapters[0].blocks[0]
    # A stated over (2) takes the enclosing under
    # away inside the marked passage, the words
    # after it (3) returning to under; a stated pair
    # (4) replaces the enclosing position, the marks
    # and colour holding. A stated over with nothing
    # around it (5) is still carried as stated.
    assert marked(block) == [
        ("EpubEmphasis", "1",
         frozenset({style("filled dot"), color("red"),
                    position("under")})),
        ("EpubEmphasis", "2",
         frozenset({style("filled dot"), color("red"),
                    position("over")})),
        ("EpubEmphasis", "3",
         frozenset({style("filled dot"), color("red"),
                    position("under")})),
        ("EpubEmphasis", "4",
         frozenset({style("filled dot"), color("red"),
                    position("over right")})),
        ("EpubEmphasis", "5",
         frozenset({position("over")})),
    ]


def test_shorthand_names_no_position():
    book = linked(
        '<p><span style="text-emphasis-position: under; '
        'text-emphasis: dot red">1</span> '
        '<span style="text-emphasis: dot red; '
        'text-emphasis-position: under">2</span> '
        '<span class="a">3</span> '
        '<span class="b">4</span> '
        '<span class="marked">'
        '<span style="text-emphasis: open circle blue">5'
        "</span></span> "
        '<span class="marked">'
        '<span style="text-emphasis: blue">6</span>'
        "</span> fim.</p>",
        ".a { text-emphasis-position: under; "
        "text-emphasis: sesame red; }"
        ".b { text-emphasis: sesame red; "
        "text-emphasis-position: under; }"
        ".marked { text-emphasis: filled dot red; "
        "text-emphasis-position: under left; }")
    block = book.chapters[0].blocks[0]
    # The shorthand resets the style and colour
    # longhands together but names no position, so a
    # position stated before or after it stands
    # either way, inline (1, 2) and in a stylesheet
    # block alike (3, 4), and a nested shorthand (5,
    # and the colour-only 6) leaves the enclosing
    # position carried while its own style and
    # colour replace the enclosing ones.
    assert marked(block) == [
        ("EpubEmphasis", "1",
         frozenset({style("dot"), color("red"),
                    position("under")})),
        ("EpubEmphasis", "2",
         frozenset({style("dot"), color("red"),
                    position("under")})),
        ("EpubEmphasis", "3",
         frozenset({style("sesame"), color("red"),
                    position("under")})),
        ("EpubEmphasis", "4",
         frozenset({style("sesame"), color("red"),
                    position("under")})),
        ("EpubEmphasis", "5",
         frozenset({style("open circle"), color("blue"),
                    position("under left")})),
        ("EpubEmphasis", "6",
         frozenset({color("blue"),
                    position("under left")})),
    ]


def test_cascade_important_and_unread_values():
    book = linked(
        '<p><span style="text-emphasis-position: under; '
        'text-emphasis-position: over">1</span> '
        '<span style="text-emphasis-position: under '
        '!important; text-emphasis-position: over">2</span> '
        '<span class="x" '
        'style="text-emphasis-position: over">3</span> '
        '<span class="y" '
        'style="text-emphasis-position: over">4</span> '
        '<span class="y" '
        'style="text-emphasis-position: over '
        '!important">5</span> '
        '<span class="spec">6</span> '
        'd <span class="marked">'
        '<span style="text-emphasis-position: right">7</span> '
        '<span style="text-emphasis-position: left">8</span> '
        '<span style="text-emphasis-position: none">9</span> '
        '<span style="text-emphasis-position: under under">10'
        "</span> "
        '<span style="text-emphasis-position: right left">11'
        "</span> "
        '<span style="text-emphasis-position: over under">12'
        "</span> "
        '<span style="text-emphasis-position: over right left">'
        "13</span> "
        '<span style="text-emphasis-position: &quot;under&quot;">'
        "14</span> "
        '<span style="text-emphasis-position: var(--evil)">15'
        "</span> "
        '<span style="text-emphasis-position: calc(1)">16</span> '
        '<span style="text-emphasis-position: '
        'url(https://example.invalid/x)">17</span> '
        '<span style="text-emphasis-position: inherit">18</span> '
        '<span style="text-emphasis-position: unset">19</span> '
        '<span style="text-emphasis-position: initial">20</span> '
        '<span style="-webkit-text-emphasis-position: over">21'
        "</span></span> "
        'e <span style="text-emphasis-position: under; '
        "text-emphasis-position: bogus; "
        'text-emphasis-position: over left">22</span>'
        " fim.</p>",
        ".x { text-emphasis-position: under; }"
        ".y { text-emphasis-position: under !important; }"
        "span.spec { text-emphasis-position: under; }"
        ".spec { text-emphasis-position: over; }"
        ".marked { text-emphasis: filled dot; "
        "text-emphasis-position: under; }")
    block = book.chapters[0].blocks[0]
    # The last valid declaration wins (1), and an
    # !important one wins wherever it sits (2).
    # Inline beats the normal rule (3); sheet
    # !important beats a normal inline (4); inline
    # !important beats everything (5); the more
    # specific rule wins over the later plainer one
    # (6). A bare right/left, none, a keyword named
    # twice, a pair the property does not allow, an
    # extra keyword, the string form, a functional
    # value, inherit/unset/initial, or a
    # vendor-prefixed spelling states nothing, so
    # the enclosing under marks hold (7-21). An
    # unread declaration between valid ones is
    # skipped (22).
    under_marks = frozenset({style("filled dot"),
                             position("under")})
    assert marked(block) == [
        ("EpubEmphasis", "1", frozenset({position("over")})),
        ("EpubEmphasis", "2", frozenset({position("under")})),
        ("EpubEmphasis", "3", frozenset({position("over")})),
        ("EpubEmphasis", "4", frozenset({position("under")})),
        ("EpubEmphasis", "5", frozenset({position("over")})),
        ("EpubEmphasis", "6", frozenset({position("under")})),
        ("EpubEmphasis",
         "7 8 9 10 11 12 13 14 15 16 17 18 19 20 21",
         under_marks),
        ("EpubEmphasis", "22",
         frozenset({position("over left")})),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html
    assert "var(" not in html and "calc(" not in html
    assert "bogus" not in html and "-webkit-" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.marked { text-emphasis: filled dot red; "
            "text-emphasis-position: under; }"
            "</style></head><body>"
            '<p>Um <span class="marked">texto um</span> e '
            '<span class="marked">a<span '
            'style="text-emphasis-position: over">b'
            "</span>c</span> fim"
            '<p>Sem fechar <span class="marked">aberta aqui'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    under_marks = frozenset({style("filled dot"), color("red"),
                             position("under")})
    # The nested over takes the enclosing under away
    # for b alone.
    assert marked(blocks[0]) == [
        ("EpubEmphasis", "texto um", under_marks),
        ("EpubEmphasis", "a", under_marks),
        ("EpubEmphasis", "b",
         frozenset({style("filled dot"), color("red"),
                    position("over")})),
        ("EpubEmphasis", "c", under_marks),
    ]
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "aberta aqui", under_marks)
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]
    # The reader re-validates the position: a
    # hand-built run can only ever produce the
    # canonical declaration, several stated positions
    # get the first usable one in sorted order, and
    # a hostile or unread kind is never emitted.
    assert _emphasized_html(
        "x", frozenset({style("filled dot"), color("red"),
                        position("under"), "evil"})) == (
        '<span style="text-emphasis-style: filled dot; '
        'text-emphasis-color: red; '
        'text-emphasis-position: under">x</span>')
    assert _emphasized_html(
        "x", frozenset({position("right under")})) == (
        '<span style="text-emphasis-position: under right">'
        "x</span>")
    assert _emphasized_html(
        "x", frozenset({position("under"),
                        position("over")})) == (
        '<span style="text-emphasis-position: over">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {position("under;}</style>"
                      "<script>alert(1)</script>")})
        ) == "x"
    assert _emphasized_html(
        "x", frozenset({position("right")})) == "x"
    assert _emphasized_html(
        "x", frozenset({position("none")})) == "x"
    assert _emphasized_html(
        "x", frozenset({position("var(--evil)")})) == "x"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
