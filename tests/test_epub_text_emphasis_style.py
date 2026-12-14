"""EPUB CSS text-emphasis-style: emphasis marks set
beside the book's words flattened to no marks at
all. The reader now reads ``text-emphasis-style``
(and the style tokens of the ``text-emphasis``
shorthand) from inline styles and the chapter's
stylesheets under the same cascade as the
decoration properties, reduced to one allowlisted
fill and/or shape keyword carried as
``emphasis-style:<style>`` and shown as the one
fixed declaration it names; ``none`` switches
enclosing marks back off, the string form and
functional/hostile values state nothing while the
words beside them still show, and no CSS text
reaches the page."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def style(value):
    return f"emphasis-style:{value}"


def test_inline_shown_not_kept_and_composes():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Um <span style="text-emphasis-style: filled dot">'
        "termo</span> e "
        '<span style="text-emphasis-style: OPEN CIRCLE">'
        "nome</span> e "
        '<span style="text-decoration: underline wavy; '
        'text-emphasis-style: sesame">título</span> e '
        '<span style="text-emphasis: open triangle red">'
        "preço</span> fim.</p>",
    ))]))
    block = book.chapters[0].blocks[0]
    assert str(block) == "Um termo e nome e título e preço fim."
    assert ("EpubEmphasis", "termo",
            frozenset({style("filled dot")})) in shapes(block)
    assert ("EpubEmphasis", "nome",
            frozenset({style("open circle")})) in shapes(block)
    # The marks compose with a stated decoration on
    # the same words.
    assert ("EpubEmphasis", "título",
            frozenset({"u", "decoration-wavy",
                       style("sesame")})) in shapes(block)
    # The shorthand's style tokens state the marks
    # and its colour token their colour.
    assert ("EpubEmphasis", "preço",
            frozenset({style("open triangle"),
                       "emphasis-color:red"})
            ) in shapes(block)
    html = _segments_html(block.segments)
    assert ('<span style="text-emphasis-style: filled dot">'
            "termo</span>") in html
    assert ('<span style="text-emphasis-style: open circle">'
            "nome</span>") in html
    assert ('<span style="text-emphasis-style: '
            'open triangle; text-emphasis-color: red">'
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
        ".marked { text-emphasis-style: filled sesame; }")
    block, linked_block, row, item = book.chapters[0].blocks
    # Stated on the container around the prose, the
    # marks are carried into the paragraph inside.
    assert ("EpubEmphasis", "Texto um.",
            frozenset({style("filled sesame")})
            ) in shapes(block)
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um", frozenset({style("filled sesame")}))]
    cell = row.cells[0]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in cell.segments] == [
        ("EpubEmphasis", "célula um",
         frozenset({style("filled sesame")}))]
    assert ("EpubEmphasis", "item um",
            frozenset({style("filled sesame")})
            ) in shapes(item)


def test_none_resets_replaces_and_order_wins():
    book = linked(
        '<p>a <span class="marked">1<span class="plain">2'
        "</span>3</span> b "
        '<span class="marked">'
        '<span style="text-emphasis-style: open circle">4'
        "</span></span> c "
        '<span class="marked">'
        '<span style="text-emphasis: red">5</span>'
        "</span> d "
        '<span style="text-emphasis-style: none">6</span> e '
        '<span style="text-emphasis: filled dot; '
        'text-emphasis-style: open sesame">7</span>'
        " fim.</p>",
        ".marked { text-emphasis-style: filled dot; }"
        ".plain { text-emphasis-style: none; }")
    block = book.chapters[0].blocks[0]
    # A stated none (2) takes the marks away inside
    # the marked passage, and the words after it (3)
    # return to the enclosing marks; a stated style
    # (4) replaces the enclosing one. A shorthand
    # naming only a colour (5) resets the style to
    # none beside the colour it states, as CSS
    # states the shorthand, so the enclosing marks
    # go and only the colour rides. A stated none
    # with nothing around it (6) is no marks and
    # rides as no word. A longhand after the
    # shorthand (7) overrides the shorthand's style
    # component beside it.
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1",
         frozenset({style("filled dot")})),
        ("EpubEmphasis", "3",
         frozenset({style("filled dot")})),
        ("EpubEmphasis", "4",
         frozenset({style("open circle")})),
        ("EpubEmphasis", "5",
         frozenset({"emphasis-color:red"})),
        ("EpubEmphasis", "7",
         frozenset({style("open sesame")})),
    ]
    assert "a 1" in str(block) and "2" in str(block)


def test_combos_normalized_and_bare_halves():
    values = ["dot", "circle", "double-circle", "triangle",
              "sesame", "filled", "open", "filled dot",
              "circle open", "OPEN  DOUBLE-CIRCLE",
              "sesame\tfilled"]
    spans = " ".join(
        f'<span style="text-emphasis-style: {value}">'
        f"{index}</span>"
        for index, value in enumerate(values, 1))
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo", f"<p>{spans} fim.</p>"))]))
    block = book.chapters[0].blocks[0]
    # Every allowlisted shape and fill is kept in
    # canonical single-spaced lowercase form, the
    # fill before the shape however the book ordered
    # them; a bare shape or bare fill is kept as
    # stated, the omitted half left to the browser.
    expected = ["dot", "circle", "double-circle",
                "triangle", "sesame", "filled", "open",
                "filled dot", "open circle",
                "open double-circle", "filled sesame"]
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", str(index),
         frozenset({style(value)}))
        for index, value in enumerate(expected, 1)]


def test_cascade_and_unread_values():
    book = linked(
        '<p>a <span class="x" '
        'style="text-emphasis-style: none">1</span> '
        'b <span class="y" '
        'style="text-emphasis-style: none">2</span> '
        'c <span class="y" '
        'style="text-emphasis-style: none '
        '!important">3</span> '
        'd <span style="text-emphasis-style: '
        '&quot;x&quot;">4</span> '
        'e <span style="text-emphasis-style: inherit">5</span> '
        'f <span style="text-emphasis-style: unset">6</span> '
        'g <span style="text-emphasis-style: initial">7</span> '
        'h <span style="text-emphasis-style: var(--evil)">8</span> '
        'i <span style="text-emphasis-style: calc(1)">9</span> '
        'j <span style="text-emphasis-style: '
        'url(https://example.invalid/x)">10</span> '
        'k <span style="text-emphasis-style: dot circle">11</span> '
        'l <span style="text-emphasis-style: '
        'filled open dot">12</span> '
        'm <span style="text-emphasis-style: none dot">13</span> '
        'n <span style="-webkit-text-emphasis-style: dot">14</span> '
        'o <span style="text-emphasis-style: dot; '
        'background: url(https://example.invalid/x)">15</span> '
        'p <span style="text-emphasis-style: none; '
        "text-emphasis-style: bogus; "
        'text-emphasis-style: dot">16</span> '
        'q <span style="text-emphasis-style: dot !important; '
        'text-emphasis-style: none">17</span>'
        " fim.</p>",
        ".x { text-emphasis-style: filled dot; }"
        ".y { text-emphasis-style: filled dot !important; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1 no marks);
    # sheet !important beats a normal inline (2);
    # inline !important beats everything (3 none).
    # The string form, inherit, unset, initial, a
    # functional value, a shape or fill named twice,
    # none beside a keyword, or a vendor-prefixed
    # spelling states nothing (4-14 plain words);
    # the valid declaration beside a hostile one
    # counts (15); the last valid declaration wins
    # (16), and an !important one wins wherever it
    # sits (17).
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "2",
         frozenset({style("filled dot")})),
        ("EpubEmphasis", "15", frozenset({style("dot")})),
        ("EpubEmphasis", "16", frozenset({style("dot")})),
        ("EpubEmphasis", "17", frozenset({style("dot")})),
    ]
    assert str(block).startswith("a 1 b 2 c 3 d 4")
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html
    assert "var(" not in html and "calc(" not in html
    assert "bogus" not in html and "-webkit-" not in html


def test_shorthand_unread_forms_state_nothing():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p><span style="text-emphasis: &quot;x&quot; red">1'
        "</span> "
        '<span style="text-emphasis: dot rgb(255, 0, 0)">2'
        "</span> "
        '<span style="text-emphasis: dot circle red">3</span> '
        '<span style="text-emphasis: dot red blue">4</span> '
        '<span style="text-emphasis: inherit">5</span> '
        '<span style="text-emphasis: #c00 open">6</span> '
        '<span style="text-emphasis: none red">7</span>'
        " fim.</p>",
    ))]))
    block = book.chapters[0].blocks[0]
    # A shorthand naming a string, a functional
    # colour, a shape twice, a colour twice, or
    # inherit states nothing (1-5 plain words); a
    # hex colour beside a bare fill states the fill
    # and the canonical colour (6); none beside a
    # colour is the style reset, the colour still
    # carried (7).
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "6",
         frozenset({style("open"),
                    "emphasis-color:#cc0000"})),
        ("EpubEmphasis", "7",
         frozenset({"emphasis-color:red"})),
    ]
    html = _segments_html(block.segments)
    assert "rgb(" not in html and "#c00;" not in html
    assert "text-emphasis-color: #cc0000" in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.marked { text-emphasis-style: filled dot; }"
            "</style></head><body>"
            '<p>Um <span class="marked">texto um</span> e '
            '<span class="marked">a<span '
            'style="text-emphasis-style: none">b'
            "</span>c</span> fim"
            '<p>Sem fechar <span class="marked">aberta aqui'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "texto um",
         frozenset({style("filled dot")})),
        ("EpubEmphasis", "a",
         frozenset({style("filled dot")})),
        ("EpubEmphasis", "c",
         frozenset({style("filled dot")})),
    ]
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "aberta aqui",
        frozenset({style("filled dot")}))
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]
    # The reader re-validates the style: a hand-built
    # run can only ever produce the allowlisted
    # declaration, several stated styles get the
    # first usable one in sorted order, and a hostile
    # or unread kind is never emitted.
    assert _emphasized_html(
        "x", frozenset({style("open circle"), "evil"})) == (
        '<span style="text-emphasis-style: open circle">'
        "x</span>")
    assert _emphasized_html(
        "x", frozenset({style("sesame"), style("dot")})) == (
        '<span style="text-emphasis-style: dot">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {style("dot;}</style>"
                   "<script>alert(1)</script>")})
        ) == "x"
    assert _emphasized_html(
        "x", frozenset({style('"x"')})) == "x"
    assert _emphasized_html(
        "x", frozenset({style("none")})) == "x"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # The marks compose with a line on the same run:
    # the one fixed declaration wraps the underlined
    # words, drawing nothing of its own but the marks.
    assert _emphasized_html(
        "x", frozenset({"u", style("filled dot")})) == (
        '<span style="text-emphasis-style: filled dot">'
        "<u>x</u></span>")
