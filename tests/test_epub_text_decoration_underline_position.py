"""EPUB CSS text-underline-position: an underline set
on the book's stated side of the words flattened to
the usual side. The reader now reads
``text-underline-position`` from inline styles and the
chapter's stylesheets under the same cascade as the
lines themselves, reduced to one allowlisted keyword
or keyword pair carried as
``decoration-underline-position:<position>`` and shown
as the one fixed declaration it names, on the element
carrying the line; ``auto`` switches an inherited
position back to the usual side, ``from-font`` and
functional/hostile values state nothing while the
line beside them still shows, and no CSS text reaches
the page."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def position(value):
    return f"decoration-underline-position:{value}"


def test_inline_shown_not_kept_and_composes():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Um <span style="text-decoration: underline; '
        'text-underline-position: under">termo</span> e '
        '<span style="text-decoration: underline; '
        'text-underline-position: LEFT">nome</span> e '
        '<span style="text-decoration: overline wavy 2px red; '
        'text-decoration-skip-ink: none; '
        'text-underline-offset: 0.2em; '
        'text-underline-position: under right">título</span> e '
        '<span style="text-underline-position: right">'
        "<u>preço</u></span> fim.</p>",
    ))]))
    block = book.chapters[0].blocks[0]
    assert str(block) == "Um termo e nome e título e preço fim."
    assert ("EpubEmphasis", "termo",
            frozenset({"u", position("under")})) in shapes(block)
    assert ("EpubEmphasis", "nome",
            frozenset({"u", position("left")})) in shapes(block)
    # Style, thickness, colour, skip-ink, offset, and
    # position compose on the one element carrying
    # the line.
    assert ("EpubEmphasis", "título",
            frozenset({"overline", "decoration-wavy",
                       "decoration-thickness-013",
                       "decoration-color:red",
                       "decoration-skip-ink-none",
                       "decoration-underline-offset:0.2em",
                       position("under right")})
            ) in shapes(block)
    # Stated around the line, the position is carried
    # into it, as the style, thickness, colour,
    # skip-ink choice, and offset are.
    assert ("EpubEmphasis", "preço",
            frozenset({"u", position("right")})) in shapes(block)
    html = _segments_html(block.segments)
    assert ('<u style="text-underline-position: under">'
            "termo</u>") in html
    assert ('<u style="text-underline-position: left">'
            "nome</u>") in html
    assert ('<span style="text-decoration: overline wavy; '
            'text-decoration-thickness: 0.13em; '
            'text-decoration-color: red; '
            'text-decoration-skip-ink: none; '
            'text-underline-offset: 0.2em; '
            'text-underline-position: under right">'
            "título</span>") in html


def test_stylesheet_container_links_cells_and_lists():
    book = linked(
        '<div class="below"><p>Texto <u>um</u>.</p></div>'
        '<p>Texto <a class="below" href="cap1.xhtml">'
        "<u>nota um</u></a> fim.</p>"
        '<table><tr><td><span class="below"><u>célula um</u>'
        "</span></td></tr></table>"
        '<ul><li><span class="below"><u>item um</u></span>'
        "</li></ul>",
        ".below { text-underline-position: under left; }")
    block, linked_block, row, item = book.chapters[0].blocks
    # Stated on the container around the prose, the
    # position is carried into the paragraph inside,
    # so the line stated there is drawn on that side.
    assert ("EpubEmphasis", "um",
            frozenset({"u", position("under left")})
            ) in shapes(block)
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um", frozenset({"u", position("under left")}))]
    cell = row.cells[0]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in cell.segments] == [
        ("EpubEmphasis", "célula um",
         frozenset({"u", position("under left")}))]
    assert ("EpubEmphasis", "item um",
            frozenset({"u", position("under left")})
            ) in shapes(item)


def test_auto_resets_replaces_and_shorthand_states_nothing():
    book = linked(
        '<p>a <span class="below"><u>1<span class="plain">2'
        "</span>3</u></span> b "
        '<span class="below"><u>'
        '<span style="text-underline-position: left">4</span>'
        "</u></span> c "
        '<span class="below">'
        '<span style="text-decoration: underline">5</span>'
        "</span> d "
        '<span style="text-underline-position: auto">'
        "<u>6</u></span> fim.</p>",
        ".below { text-underline-position: under; }"
        ".plain { text-underline-position: auto; }")
    block = book.chapters[0].blocks[0]
    # A stated auto (2) returns the words to the usual
    # side inside the positioned passage, and the
    # words after it (3) return to the enclosing
    # position; a stated left (4) replaces the
    # enclosing under. The text-decoration shorthand
    # names no position, so the underline it states
    # (5) keeps the enclosing one. A stated auto with
    # nothing around it (6) is the usual side and
    # rides as no word.
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1",
         frozenset({"u", position("under")})),
        ("EpubEmphasis", "2", frozenset({"u"})),
        ("EpubEmphasis", "3",
         frozenset({"u", position("under")})),
        ("EpubEmphasis", "4",
         frozenset({"u", position("left")})),
        ("EpubEmphasis", "5",
         frozenset({"u", position("under")})),
        ("EpubEmphasis", "6", frozenset({"u"})),
    ]


def test_combos_normalized_and_unread_pairs():
    values = ["under", "left", "right", "under left",
              "under  right", "UNDER\tLEFT"]
    spans = " ".join(
        f'<span style="text-decoration: underline; '
        f'text-underline-position: {value}">{index}</span>'
        for index, value in enumerate(values, 1))
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo", f"<p>{spans} fim.</p>"))]))
    block = book.chapters[0].blocks[0]
    # Every allowlisted keyword and pair is kept in
    # canonical single-spaced lowercase form, however
    # the book spaced or cased it.
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1",
         frozenset({"u", position("under")})),
        ("EpubEmphasis", "2",
         frozenset({"u", position("left")})),
        ("EpubEmphasis", "3",
         frozenset({"u", position("right")})),
        ("EpubEmphasis", "4",
         frozenset({"u", position("under left")})),
        ("EpubEmphasis", "5",
         frozenset({"u", position("under right")})),
        ("EpubEmphasis", "6",
         frozenset({"u", position("under left")})),
    ]


def test_cascade_and_unread_values():
    book = linked(
        '<p>a <span class="x" '
        'style="text-underline-position: auto">'
        "<u>1</u></span> "
        'b <span class="y" '
        'style="text-underline-position: auto">'
        "<u>2</u></span> "
        'c <span class="y" '
        'style="text-underline-position: auto '
        '!important"><u>3</u></span> '
        'd <span style="text-decoration: underline; '
        'text-underline-position: from-font">4</span> '
        'e <span style="text-decoration: underline; '
        'text-underline-position: inherit">5</span> '
        'f <span style="text-decoration: underline; '
        'text-underline-position: unset">6</span> '
        'g <span style="text-decoration: underline; '
        'text-underline-position: initial">7</span> '
        'h <span style="text-decoration: underline; '
        'text-underline-position: var(--evil)">8</span> '
        'i <span style="text-decoration: underline; '
        'text-underline-position: calc(1)">9</span> '
        'j <span style="text-decoration: underline; '
        'text-underline-position: '
        'url(https://example.invalid/x)">10</span> '
        'k <span style="text-decoration: underline; '
        'text-underline-position: under under">11</span> '
        'l <span style="text-decoration: underline; '
        'text-underline-position: left right">12</span> '
        'm <span style="text-decoration: underline; '
        'text-underline-position: left under">13</span> '
        'n <span style="text-decoration: underline; '
        '-webkit-text-underline-position: under">14</span> '
        'o <span style="text-decoration: underline; '
        "text-underline-position: under; "
        'background: url(https://example.invalid/x)">15</span> '
        'p <span style="text-decoration: underline; '
        "text-underline-position: auto; "
        "text-underline-position: bogus; "
        'text-underline-position: under">16</span> '
        'q <span style="text-decoration: underline; '
        "text-underline-position: under !important; "
        'text-underline-position: auto">17</span>'
        " fim.</p>",
        ".x { text-underline-position: under; }"
        ".y { text-underline-position: under !important; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1 usual side);
    # sheet !important beats a normal inline (2);
    # inline !important beats everything (3 usual).
    # From-font, inherit, unset, initial, a functional
    # value, a keyword named twice, a pair the
    # property does not allow, or a vendor-prefixed
    # spelling states nothing while the underline
    # beside it still shows (4-14 plain underlines);
    # the valid declaration beside a hostile one
    # counts (15); the last valid declaration wins
    # (16), and an !important one wins wherever it
    # sits (17).
    plain = frozenset({"u"})
    stated = frozenset({"u", position("under")})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", plain),
        ("EpubEmphasis", "2", stated),
        ("EpubEmphasis", "3", plain),
        ("EpubEmphasis", "4", plain),
        ("EpubEmphasis", "5", plain),
        ("EpubEmphasis", "6", plain),
        ("EpubEmphasis", "7", plain),
        ("EpubEmphasis", "8", plain),
        ("EpubEmphasis", "9", plain),
        ("EpubEmphasis", "10", plain),
        ("EpubEmphasis", "11", plain),
        ("EpubEmphasis", "12", plain),
        ("EpubEmphasis", "13", plain),
        ("EpubEmphasis", "14", plain),
        ("EpubEmphasis", "15", stated),
        ("EpubEmphasis", "16", stated),
        ("EpubEmphasis", "17", stated),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html
    assert "var(" not in html and "calc(" not in html
    assert "bogus" not in html and "-webkit-" not in html
    assert "from-font" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.below { text-underline-position: under; }"
            "</style></head><body>"
            '<p>Um <span class="below"><u>texto um</u></span> e '
            '<span class="below"><u>a<span '
            'style="text-underline-position: auto">b'
            "</span>c</u></span> fim"
            '<p>Sem fechar <span class="below"><u>aberta aqui'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "texto um",
         frozenset({"u", position("under")})),
        ("EpubEmphasis", "a",
         frozenset({"u", position("under")})),
        ("EpubEmphasis", "b", frozenset({"u"})),
        ("EpubEmphasis", "c",
         frozenset({"u", position("under")})),
    ]
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "aberta aqui",
        frozenset({"u", position("under")}))
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]
    # The reader re-validates the position: a
    # hand-built run can only ever produce the
    # allowlisted declaration, several stated
    # positions get the first usable one in sorted
    # order, and a hostile or unread kind is never
    # emitted.
    assert _emphasized_html(
        "x", frozenset({"u", position("under left"),
                        "evil"})) == (
        '<u style="text-underline-position: under left">'
        "x</u>")
    assert _emphasized_html(
        "x", frozenset({"u", position("under"),
                        position("left")})) == (
        '<u style="text-underline-position: left">x</u>')
    assert _emphasized_html(
        "x", frozenset(
            {"u", position("under;}</style>"
                           "<script>alert(1)</script>")})
        ) == "<u>x</u>"
    assert _emphasized_html(
        "x", frozenset({"u", position("from-font")})
        ) == "<u>x</u>"
    assert _emphasized_html(
        "x", frozenset({"u", position("auto")})) == "<u>x</u>"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # A position with no line of its own is shown as
    # the fixed declaration alone, as a style with no
    # line is; <ins> carries its own underline, so it
    # takes the position too.
    assert _emphasized_html(
        "x", frozenset({position("under")})) == (
        '<span style="text-underline-position: under">'
        "x</span>")
    assert _emphasized_html(
        "x", frozenset({"decoration-wavy",
                        position("under")})) == (
        '<span style="text-decoration-style: wavy; '
        'text-underline-position: under">x</span>')
    assert _emphasized_html(
        "x", frozenset({"ins", position("under")})) == (
        '<ins style="text-underline-position: under">'
        "x</ins>")
    assert _emphasized_html(
        "x", frozenset({"overline", position("under")})) == (
        '<span style="text-decoration: overline; '
        'text-underline-position: under">x</span>')
