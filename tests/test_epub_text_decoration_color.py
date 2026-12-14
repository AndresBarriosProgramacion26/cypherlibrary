"""EPUB CSS text-decoration-color: a red underline (or
strike, or overline) flattened to the text colour. The
reader now reads ``text-decoration-color`` — and the
colour token in a stated ``text-decoration`` shorthand —
from inline styles and the chapter's stylesheets under
the same cascade as the lines themselves, reduced to one
canonical ``decoration-color:<colour>`` entry (an
allowlisted named colour, ``transparent``, or a
``#rrggbb`` hex value) and shown as the one fixed
declaration it names, on the element carrying the line;
``currentcolor`` switches an inherited colour back to
the usual one, a functional/hostile colour states
nothing while the line beside it still shows, and no
CSS text reaches the page."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_inline_longhand_and_shorthand_shown_not_kept():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Um <span style="text-decoration: underline; '
        'text-decoration-color: red">termo</span> e '
        '<span style="text-decoration: underline dotted #C00">'
        "nome</span> e "
        '<span style="text-decoration: line-through; '
        'text-decoration-color: #0000ff">preço</span> e '
        '<span style="text-decoration: BLUE overline 2px">'
        "título</span> e "
        '<span style="text-decoration: underline; '
        'text-decoration-color: transparent">oculto</span>'
        " fim.</p>",
    ))]))
    block = book.chapters[0].blocks[0]
    assert str(block) == ("Um termo e nome e preço e "
                          "título e oculto fim.")
    # A stated #rgb expands to the canonical #rrggbb; a
    # named colour is lowercased; style, thickness, and
    # colour compose in the shorthand in any order.
    assert ("EpubEmphasis", "termo",
            frozenset({"u", "decoration-color:red"})
            ) in shapes(block)
    assert ("EpubEmphasis", "nome",
            frozenset({"u", "decoration-dotted",
                       "decoration-color:#cc0000"})
            ) in shapes(block)
    assert ("EpubEmphasis", "preço",
            frozenset({"s", "decoration-color:#0000ff"})
            ) in shapes(block)
    assert ("EpubEmphasis", "título",
            frozenset({"overline",
                       "decoration-thickness-013",
                       "decoration-color:blue"})
            ) in shapes(block)
    assert ("EpubEmphasis", "oculto",
            frozenset({"u", "decoration-color:transparent"})
            ) in shapes(block)
    html = _segments_html(block.segments)
    assert ('<u style="text-decoration-color: red">'
            "termo</u>") in html
    assert ('<u style="text-decoration-style: dotted; '
            'text-decoration-color: #cc0000">nome</u>') in html
    assert ('<s style="text-decoration-color: #0000ff">'
            "preço</s>") in html
    assert ('<span style="text-decoration: overline; '
            'text-decoration-thickness: 0.13em; '
            'text-decoration-color: blue">título</span>'
            ) in html
    assert ('<u style="text-decoration-color: transparent">'
            "oculto</u>") in html


def test_stylesheet_container_links_cells_and_lists():
    book = linked(
        '<div class="red"><p>Texto <u>um</u>.</p></div>'
        '<p>Texto <a class="red" href="cap1.xhtml">'
        "<u>nota um</u></a> fim.</p>"
        '<table><tr><td><span class="red"><u>célula um</u>'
        "</span></td></tr></table>"
        '<ul><li><span class="red"><u>item um</u></span>'
        "</li></ul>",
        ".red { text-decoration-color: crimson; }")
    block, linked_block, row, item = book.chapters[0].blocks
    # Stated on the container around the prose, the colour
    # is carried into the paragraph inside, so the line
    # stated there is drawn in it.
    assert ("EpubEmphasis", "um",
            frozenset({"u", "decoration-color:crimson"})
            ) in shapes(block)
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um",
         frozenset({"u", "decoration-color:crimson"}))]
    cell = row.cells[0]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in cell.segments] == [
        ("EpubEmphasis", "célula um",
         frozenset({"u", "decoration-color:crimson"}))]
    assert ("EpubEmphasis", "item um",
            frozenset({"u", "decoration-color:crimson"})
            ) in shapes(item)


def test_currentcolor_resets_replaces_and_longhand_wins():
    book = linked(
        '<p>a <span class="red"><u>1<span class="plain">2'
        "</span>3</u></span> b "
        '<span class="red"><u>'
        '<span style="text-decoration-color: blue">4</span>'
        "</u></span> c "
        '<span class="red">'
        '<span style="text-decoration: underline '
        'currentcolor">5</span></span> d '
        '<span class="x">6</span> e '
        '<span style="text-decoration: underline red; '
        'text-decoration-color: currentcolor">7</span> f '
        '<span style="text-decoration-color: blue; '
        'text-decoration: underline">8</span> g '
        '<span class="red"><u>'
        '<span style="text-decoration-color: initial">9'
        "</span></u></span> fim.</p>",
        ".red { text-decoration-color: red; }"
        ".plain { text-decoration-color: currentcolor; }"
        ".x { text-decoration: underline red; "
        "text-decoration-color: blue; }")
    block = book.chapters[0].blocks[0]
    # A stated currentcolor (2, and 5 in the shorthand,
    # and initial at 9) returns the words to the usual
    # colour inside the red passage; a stated blue (4)
    # replaces the inherited red. The longhand wins over
    # the shorthand's colour in a sheet rule (6) and
    # inline (7, back to usual); a shorthand naming no
    # colour states nothing about it, so the longhand
    # beside it stands (8).
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1",
         frozenset({"u", "decoration-color:red"})),
        ("EpubEmphasis", "2", frozenset({"u"})),
        ("EpubEmphasis", "3",
         frozenset({"u", "decoration-color:red"})),
        ("EpubEmphasis", "4",
         frozenset({"u", "decoration-color:blue"})),
        ("EpubEmphasis", "5", frozenset({"u"})),
        ("EpubEmphasis", "6",
         frozenset({"u", "decoration-color:blue"})),
        ("EpubEmphasis", "7", frozenset({"u"})),
        ("EpubEmphasis", "8",
         frozenset({"u", "decoration-color:blue"})),
        ("EpubEmphasis", "9", frozenset({"u"})),
    ]


def test_cascade_and_unread_values():
    book = linked(
        '<p>a <span class="x" '
        'style="text-decoration-color: currentcolor">'
        "<u>1</u></span> "
        'b <span class="y" '
        'style="text-decoration-color: currentcolor">'
        "<u>2</u></span> "
        'c <span class="y" '
        'style="text-decoration-color: currentcolor '
        '!important"><u>3</u></span> '
        'd <span style="text-decoration: underline; '
        'text-decoration-color: rgb(255, 0, 0)">4</span> '
        'e <span style="text-decoration: underline; '
        'text-decoration-color: hsl(0, 100%, 50%)">5</span> '
        'f <span style="text-decoration: underline; '
        'text-decoration-color: var(--evil)">6</span> '
        'g <span style="text-decoration: underline; '
        'text-decoration-color: url(https://example.invalid/x)'
        '">7</span> '
        'h <span style="text-decoration: underline; '
        'text-decoration-color: #ff000080">8</span> '
        'i <span style="text-decoration: underline; '
        'text-decoration-color: inherit">9</span> '
        'j <span style="text-decoration: underline red blue">'
        "10</span> "
        'k <span style="text-decoration-line: underline red">'
        "11</span> "
        'l <span style="text-decoration: underline; '
        "text-decoration-color: red; "
        'background: url(https://example.invalid/x)">12</span> '
        'm <span style="text-decoration: underline; '
        "text-decoration-color: blue; "
        "text-decoration-color: bogus; "
        'text-decoration-color: red">13</span>'
        " fim.</p>",
        ".x { text-decoration-color: red; }"
        ".y { text-decoration-color: red !important; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1 usual colour); sheet
    # !important beats a normal inline (2); inline
    # !important beats everything (3 usual). A functional,
    # variable, url, alpha-hex, or inherit colour states
    # nothing while the underline beside it still shows
    # (4-9 plain underlines); a second colour in the
    # shorthand states nothing at all (10 plain text); a
    # colour in the line longhand likewise (11); the
    # valid declaration beside a hostile one counts (12);
    # the last valid declaration wins (13).
    plain = frozenset({"u"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", plain),
        ("EpubEmphasis", "2",
         frozenset({"u", "decoration-color:red"})),
        ("EpubEmphasis", "3", plain),
        ("EpubEmphasis", "4", plain),
        ("EpubEmphasis", "5", plain),
        ("EpubEmphasis", "6", plain),
        ("EpubEmphasis", "7", plain),
        ("EpubEmphasis", "8", plain),
        ("EpubEmphasis", "9", plain),
        ("EpubEmphasis", "12",
         frozenset({"u", "decoration-color:red"})),
        ("EpubEmphasis", "13",
         frozenset({"u", "decoration-color:red"})),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html
    assert "rgb(" not in html and "hsl(" not in html
    assert "var(" not in html and "bogus" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.red { text-decoration-color: red; }"
            "</style></head><body>"
            '<p>Um <span class="red"><u>texto um</u></span> e '
            '<span class="red"><u>a<span '
            'style="text-decoration-color: currentcolor">b'
            "</span>c</u></span> fim"
            '<p>Sem fechar <span class="red"><u>aberta aqui'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "texto um",
         frozenset({"u", "decoration-color:red"})),
        ("EpubEmphasis", "a",
         frozenset({"u", "decoration-color:red"})),
        ("EpubEmphasis", "b", frozenset({"u"})),
        ("EpubEmphasis", "c",
         frozenset({"u", "decoration-color:red"})),
    ]
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "aberta aqui",
        frozenset({"u", "decoration-color:red"}))
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the colour: a hand-built run
    # can only ever produce the canonical declaration,
    # several stated colours get the first usable one in
    # sorted order, and a hostile kind is never emitted.
    assert _emphasized_html(
        "x", frozenset({"u", "decoration-color:red",
                        "evil"})) == (
        '<u style="text-decoration-color: red">x</u>')
    assert _emphasized_html(
        "x", frozenset({"u", "decoration-color:#F00"})) == (
        '<u style="text-decoration-color: #ff0000">x</u>')
    assert _emphasized_html(
        "x", frozenset({"u", "decoration-color:red",
                        "decoration-color:#0000ff"})) == (
        '<u style="text-decoration-color: #0000ff">x</u>')
    assert _emphasized_html(
        "x", frozenset(
            {"u", "decoration-color:red;}</style>"
                  "<script>alert(1)</script>"})) == "<u>x</u>"
    assert _emphasized_html(
        "x", frozenset({"u",
                        "decoration-color:currentcolor"})
        ) == "<u>x</u>"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # A colour with no line of its own is shown as the
    # fixed declaration alone, as a style with no line
    # is; <ins> carries its own underline, so it takes
    # the colour too.
    assert _emphasized_html(
        "x", frozenset({"decoration-color:red"})) == (
        '<span style="text-decoration-color: red">x</span>')
    assert _emphasized_html(
        "x", frozenset({"decoration-wavy",
                        "decoration-color:red"})) == (
        '<span style="text-decoration-style: wavy; '
        'text-decoration-color: red">x</span>')
    assert _emphasized_html(
        "x", frozenset({"ins", "decoration-color:red"})) == (
        '<ins style="text-decoration-color: red">x</ins>')
