"""EPUB CSS text-emphasis-color: the colour of the
emphasis marks beside the book's words flattened to
the usual colour. The reader now reads
``text-emphasis-color`` (and the colour token of the
``text-emphasis`` shorthand, which resets the style
and colour longhands together in declaration order)
from inline styles and the chapter's stylesheets
under the same cascade as the decoration colour,
reduced to one canonical bounded colour carried as
``emphasis-color:<colour>`` and shown as the one
fixed declaration it names; ``currentcolor``/
``initial`` switch an enclosing colour back off,
functional/hostile values state nothing while the
words beside them still show, and no CSS text
reaches the page."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def color(value):
    return f"emphasis-color:{value}"


def style(value):
    return f"emphasis-style:{value}"


def marked(block):
    return [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"]


def test_inline_canonical_and_composes():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Um <span style="text-emphasis-style: filled dot; '
        'text-emphasis-color: RED">termo</span> e '
        '<span style="text-emphasis: open circle #C00">'
        "nome</span> e "
        '<span style="text-emphasis-style: sesame; '
        'text-emphasis-color: transparent">título</span> e '
        '<span style="text-emphasis-color: #0000FF">'
        "preço</span> fim.</p>",
    ))]))
    block = book.chapters[0].blocks[0]
    assert str(block) == "Um termo e nome e título e preço fim."
    # A named colour is lowercased and composes with
    # the marks beside it; the shorthand's colour
    # token states the colour too, a stated #rgb
    # expanding to the canonical #rrggbb; transparent
    # marks are kept as stated; a colour with no
    # marks of its own is still carried.
    assert marked(block) == [
        ("EpubEmphasis", "termo",
         frozenset({style("filled dot"), color("red")})),
        ("EpubEmphasis", "nome",
         frozenset({style("open circle"),
                    color("#cc0000")})),
        ("EpubEmphasis", "título",
         frozenset({style("sesame"),
                    color("transparent")})),
        ("EpubEmphasis", "preço",
         frozenset({color("#0000ff")})),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="text-emphasis-style: filled dot; '
            'text-emphasis-color: red">termo</span>') in html
    assert ('<span style="text-emphasis-style: open circle; '
            'text-emphasis-color: #cc0000">nome</span>') in html
    assert ('<span style="text-emphasis-color: #0000ff">'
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
        ".marked { text-emphasis: filled sesame red; }")
    block, linked_block, row, item = book.chapters[0].blocks
    expected = frozenset({style("filled sesame"),
                          color("red")})
    # Stated on the container around the prose, the
    # coloured marks are carried into the paragraph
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


def test_resets_and_replaces():
    book = linked(
        '<p>a <span class="marked">1<span class="plain">2'
        "</span>3</span> b "
        '<span class="marked">'
        '<span style="text-emphasis-color: blue">4'
        "</span></span> c "
        '<span class="marked">'
        '<span style="text-emphasis-color: initial">5'
        "</span></span> d "
        '<span class="marked">'
        '<span style="text-emphasis: open circle">6'
        "</span></span> e "
        '<span class="marked">'
        '<span style="text-emphasis: blue">7</span>'
        "</span> f "
        '<span style="text-emphasis-color: currentcolor">'
        "8</span> fim.</p>",
        ".marked { text-emphasis: filled dot red; }"
        ".plain { text-emphasis-color: currentcolor; }")
    block = book.chapters[0].blocks[0]
    # A stated currentcolor (2, and initial at 5)
    # returns the marks to the usual colour inside
    # the red passage, the words after it (3)
    # returning to red; a stated blue (4) replaces
    # the enclosing colour, the marks holding. The
    # shorthand resets both longhands together: one
    # naming only a style (6) returns the colour to
    # the usual one beside its own marks, and one
    # naming only a colour (7) returns the style to
    # no marks beside its own colour. A stated
    # currentcolor with nothing around it (8) is the
    # usual colour and rides as no word.
    assert marked(block) == [
        ("EpubEmphasis", "1",
         frozenset({style("filled dot"), color("red")})),
        ("EpubEmphasis", "2",
         frozenset({style("filled dot")})),
        ("EpubEmphasis", "3",
         frozenset({style("filled dot"), color("red")})),
        ("EpubEmphasis", "4",
         frozenset({style("filled dot"), color("blue")})),
        ("EpubEmphasis", "5",
         frozenset({style("filled dot")})),
        ("EpubEmphasis", "6",
         frozenset({style("open circle")})),
        ("EpubEmphasis", "7",
         frozenset({color("blue")})),
    ]


def test_shorthand_longhand_order_and_important():
    book = linked(
        '<p><span style="text-emphasis-color: blue; '
        'text-emphasis: dot red">1</span> '
        '<span style="text-emphasis: dot red; '
        'text-emphasis-color: blue">2</span> '
        '<span style="text-emphasis: dot red !important; '
        'text-emphasis-color: blue">3</span> '
        '<span style="text-emphasis-color: blue '
        '!important; text-emphasis: dot red">4</span> '
        '<span class="a">5</span> '
        '<span class="b">6</span> '
        '<span class="c">7</span> '
        '<span class="d" '
        'style="text-emphasis: dot red">8</span> '
        '<span class="d" '
        'style="text-emphasis: dot red !important">9</span>'
        " fim.</p>",
        ".a { text-emphasis-color: blue; "
        "text-emphasis: sesame red; }"
        ".b { text-emphasis: sesame red; "
        "text-emphasis-color: blue; }"
        ".c { text-emphasis-color: blue; "
        "text-emphasis: sesame; }"
        ".d { text-emphasis-color: blue !important; }")
    block = book.chapters[0].blocks[0]
    # Declaration order decides between the shorthand
    # and a longhand beside it, inline (1 later
    # shorthand red, 2 later longhand blue) and in a
    # stylesheet block alike (5, 6), the shorthand's
    # omitted colour resetting an earlier longhand
    # (7 usual colour). An !important shorthand beats
    # a later normal longhand (3) and an !important
    # longhand beats a later normal shorthand's
    # colour, its style still standing (4). Across
    # the sheets and the inline style, a sheet
    # !important colour beats a normal inline
    # shorthand's colour while its style stands (8),
    # and an inline !important shorthand beats both
    # (9).
    assert marked(block) == [
        ("EpubEmphasis", "1",
         frozenset({style("dot"), color("red")})),
        ("EpubEmphasis", "2",
         frozenset({style("dot"), color("blue")})),
        ("EpubEmphasis", "3",
         frozenset({style("dot"), color("red")})),
        ("EpubEmphasis", "4",
         frozenset({style("dot"), color("blue")})),
        ("EpubEmphasis", "5",
         frozenset({style("sesame"), color("red")})),
        ("EpubEmphasis", "6",
         frozenset({style("sesame"), color("blue")})),
        ("EpubEmphasis", "7",
         frozenset({style("sesame")})),
        ("EpubEmphasis", "8",
         frozenset({style("dot"), color("blue")})),
        ("EpubEmphasis", "9",
         frozenset({style("dot"), color("red")})),
    ]


def test_cascade_and_unread_longhand_values():
    book = linked(
        '<p>a <span class="x" '
        'style="text-emphasis-color: currentcolor">1</span> '
        'b <span class="y" '
        'style="text-emphasis-color: currentcolor">2</span> '
        'c <span class="y" '
        'style="text-emphasis-color: currentcolor '
        '!important">3</span> '
        'd <span class="marked">'
        '<span style="text-emphasis-color: '
        'rgb(255, 0, 0)">4</span> '
        '<span style="text-emphasis-color: '
        'hsl(0, 100%, 50%)">5</span> '
        '<span style="text-emphasis-color: '
        'var(--evil)">6</span> '
        '<span style="text-emphasis-color: '
        'url(https://example.invalid/x)">7</span> '
        '<span style="text-emphasis-color: #ff000080">8'
        "</span> "
        '<span style="text-emphasis-color: #f008">9</span> '
        '<span style="text-emphasis-color: canvastext">10'
        "</span> "
        '<span style="text-emphasis-color: inherit">11'
        "</span> "
        '<span style="text-emphasis-color: unset">12</span> '
        '<span style="-webkit-text-emphasis-color: blue">13'
        "</span></span> "
        'e <span style="text-emphasis-color: red; '
        'background: url(https://example.invalid/x)">14'
        "</span> "
        'f <span style="text-emphasis-color: red; '
        "text-emphasis-color: bogus; "
        'text-emphasis-color: blue">15</span> '
        'g <span style="text-emphasis-color: red '
        '!important; text-emphasis-color: blue">16</span>'
        " fim.</p>",
        ".x { text-emphasis-color: red; }"
        ".y { text-emphasis-color: red !important; }"
        ".marked { text-emphasis: filled dot red; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1 usual colour);
    # sheet !important beats a normal inline (2);
    # inline !important beats everything (3 usual).
    # A functional, variable, url, alpha-hex, system,
    # inherit, or unset colour, or a vendor-prefixed
    # spelling, states nothing, so the enclosing red
    # marks hold (4-13). The valid declaration beside
    # a hostile one counts (14); the last valid
    # declaration wins (15), and an !important one
    # wins wherever it sits (16).
    red_marks = frozenset({style("filled dot"),
                           color("red")})
    assert marked(block) == [
        ("EpubEmphasis", "2", frozenset({color("red")})),
        ("EpubEmphasis", "4 5 6 7 8 9 10 11 12 13",
         red_marks),
        ("EpubEmphasis", "14", frozenset({color("red")})),
        ("EpubEmphasis", "15", frozenset({color("blue")})),
        ("EpubEmphasis", "16", frozenset({color("red")})),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html
    assert "rgb(" not in html and "hsl(" not in html
    assert "var(" not in html and "bogus" not in html
    assert "canvastext" not in html
    assert "-webkit-" not in html


def test_shorthand_unread_forms_state_nothing():
    book = linked(
        '<p><span class="marked">'
        '<span style="text-emphasis: dot rgb(255, 0, 0)">1'
        "</span> "
        '<span style="text-emphasis: &quot;x&quot; blue">2'
        "</span> "
        '<span style="text-emphasis: inherit">3</span> '
        '<span style="text-emphasis: initial">4</span> '
        '<span style="text-emphasis: dot #ff000080">5</span>'
        "</span> fim.</p>",
        ".marked { text-emphasis: filled dot red; }")
    block = book.chapters[0].blocks[0]
    # A shorthand naming a functional or alpha-hex
    # colour, a string, inherit, or initial states
    # nothing at all — neither longhand resets — so
    # the enclosing coloured marks hold throughout.
    red_marks = frozenset({style("filled dot"),
                           color("red")})
    assert marked(block) == [
        ("EpubEmphasis", "1 2 3 4 5", red_marks)]
    html = _segments_html(block.segments)
    assert "rgb(" not in html and "initial" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.marked { text-emphasis: filled dot red; }"
            "</style></head><body>"
            '<p>Um <span class="marked">texto um</span> e '
            '<span class="marked">a<span '
            'style="text-emphasis-color: currentcolor">b'
            "</span>c</span> fim"
            '<p>Sem fechar <span class="marked">aberta aqui'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    red_marks = frozenset({style("filled dot"),
                           color("red")})
    # The nested currentcolor reset leaves b with
    # marks in the usual colour.
    assert marked(blocks[0]) == [
        ("EpubEmphasis", "texto um", red_marks),
        ("EpubEmphasis", "a", red_marks),
        ("EpubEmphasis", "b",
         frozenset({style("filled dot")})),
        ("EpubEmphasis", "c", red_marks),
    ]
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "aberta aqui", red_marks)
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]
    # The reader re-validates the colour: a hand-built
    # run can only ever produce the canonical
    # declaration, several stated colours get the
    # first usable one in sorted order, and a hostile
    # or unread kind is never emitted.
    assert _emphasized_html(
        "x", frozenset({style("filled dot"), color("red"),
                        "evil"})) == (
        '<span style="text-emphasis-style: filled dot; '
        'text-emphasis-color: red">x</span>')
    assert _emphasized_html(
        "x", frozenset({color("red"), color("blue")})) == (
        '<span style="text-emphasis-color: blue">x</span>')
    assert _emphasized_html(
        "x", frozenset({color("#C00")})) == (
        '<span style="text-emphasis-color: #cc0000">'
        "x</span>")
    assert _emphasized_html(
        "x", frozenset(
            {color("red;}</style>"
                   "<script>alert(1)</script>")})
        ) == "x"
    assert _emphasized_html(
        "x", frozenset({color("rgb(255, 0, 0)")})) == "x"
    assert _emphasized_html(
        "x", frozenset({color("currentcolor")})) == "x"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
