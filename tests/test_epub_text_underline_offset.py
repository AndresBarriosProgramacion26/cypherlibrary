"""EPUB CSS text-underline-offset: an underline set at
the book's stated distance flattened to the usual one.
The reader now reads ``text-underline-offset`` from
inline styles and the chapter's stylesheets under the
same cascade as the lines themselves, reduced to one
canonical bounded em value carried as
``decoration-underline-offset:<offset>`` and shown as
the one fixed declaration it names, on the element
carrying the line; ``auto`` switches an inherited
offset back to the usual distance, a stated offset
beyond the bound and functional/hostile values state
nothing while the line beside them still shows, and
no CSS text reaches the page."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def offset(value):
    return f"decoration-underline-offset:{value}"


def test_inline_shown_not_kept_and_composes():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Um <span style="text-decoration: underline; '
        'text-underline-offset: 0.2em">termo</span> e '
        '<span style="text-decoration: underline; '
        'text-underline-offset: 3px">nome</span> e '
        '<span style="text-decoration: overline wavy 2px red; '
        'text-decoration-skip-ink: none; '
        'text-underline-offset: 20%">título</span> e '
        '<span style="text-underline-offset: -0.1em">'
        "<u>preço</u></span> fim.</p>",
    ))]))
    block = book.chapters[0].blocks[0]
    assert str(block) == "Um termo e nome e título e preço fim."
    assert ("EpubEmphasis", "termo",
            frozenset({"u", offset("0.2em")})) in shapes(block)
    # 3px at a 16px base is 0.1875em, rounded to the
    # nearest hundredth; 20% of the font size is 0.2em.
    assert ("EpubEmphasis", "nome",
            frozenset({"u", offset("0.19em")})) in shapes(block)
    # Style, thickness, colour, skip-ink, and offset
    # compose on the one element carrying the line.
    assert ("EpubEmphasis", "título",
            frozenset({"overline", "decoration-wavy",
                       "decoration-thickness-013",
                       "decoration-color:red",
                       "decoration-skip-ink-none",
                       offset("0.2em")})) in shapes(block)
    # Stated around the line, a negative offset (the
    # line drawn closer, as CSS allows) is carried
    # into it, as the style, thickness, colour, and
    # skip-ink choice are.
    assert ("EpubEmphasis", "preço",
            frozenset({"u", offset("-0.1em")})) in shapes(block)
    html = _segments_html(block.segments)
    assert ('<u style="text-underline-offset: 0.2em">'
            "termo</u>") in html
    assert ('<u style="text-underline-offset: 0.19em">'
            "nome</u>") in html
    assert ('<span style="text-decoration: overline wavy; '
            'text-decoration-thickness: 0.13em; '
            'text-decoration-color: red; '
            'text-decoration-skip-ink: none; '
            'text-underline-offset: 0.2em">título</span>'
            ) in html


def test_stylesheet_container_links_cells_and_lists():
    book = linked(
        '<div class="clear"><p>Texto <u>um</u>.</p></div>'
        '<p>Texto <a class="clear" href="cap1.xhtml">'
        "<u>nota um</u></a> fim.</p>"
        '<table><tr><td><span class="clear"><u>célula um</u>'
        "</span></td></tr></table>"
        '<ul><li><span class="clear"><u>item um</u></span>'
        "</li></ul>",
        ".clear { text-underline-offset: 0.25rem; }")
    block, linked_block, row, item = book.chapters[0].blocks
    # Stated on the container around the prose, the
    # offset is carried into the paragraph inside, so
    # the line stated there is drawn at it.
    assert ("EpubEmphasis", "um",
            frozenset({"u", offset("0.25em")})) in shapes(block)
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um", frozenset({"u", offset("0.25em")}))]
    cell = row.cells[0]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in cell.segments] == [
        ("EpubEmphasis", "célula um",
         frozenset({"u", offset("0.25em")}))]
    assert ("EpubEmphasis", "item um",
            frozenset({"u", offset("0.25em")})) in shapes(item)


def test_auto_resets_replaces_and_shorthand_states_nothing():
    book = linked(
        '<p>a <span class="clear"><u>1<span class="plain">2'
        "</span>3</u></span> b "
        '<span class="clear"><u>'
        '<span style="text-underline-offset: 0.1em">4</span>'
        "</u></span> c "
        '<span class="clear">'
        '<span style="text-decoration: underline">5</span>'
        "</span> d "
        '<span style="text-underline-offset: auto">'
        "<u>6</u></span> fim.</p>",
        ".clear { text-underline-offset: 0.2em; }"
        ".plain { text-underline-offset: auto; }")
    block = book.chapters[0].blocks[0]
    # A stated auto (2) returns the words to the usual
    # distance inside the offset passage, and the words
    # after it (3) return to the enclosing offset; a
    # stated 0.1em (4) replaces the enclosing 0.2em.
    # The text-decoration shorthand names no offset,
    # so the underline it states (5) keeps the
    # enclosing one. A stated auto with nothing around
    # it (6) is the usual distance and rides as no word.
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1",
         frozenset({"u", offset("0.2em")})),
        ("EpubEmphasis", "2", frozenset({"u"})),
        ("EpubEmphasis", "3",
         frozenset({"u", offset("0.2em")})),
        ("EpubEmphasis", "4",
         frozenset({"u", offset("0.1em")})),
        ("EpubEmphasis", "5",
         frozenset({"u", offset("0.2em")})),
        ("EpubEmphasis", "6", frozenset({"u"})),
    ]


def test_bounds_and_conversion():
    values = ["-8px", "16px", "0", "-50%", "100%",
              "6pt", ".15em", "+0.05em"]
    spans = " ".join(
        f'<span style="text-decoration: underline; '
        f'text-underline-offset: {value}">{index}</span>'
        for index, value in enumerate(values, 1))
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo", f"<p>{spans} fim.</p>"))]))
    block = book.chapters[0].blocks[0]
    # Converted approximately to em (px/16, pt at
    # 4/3px, %/100) and rounded to the nearest
    # hundredth; the bounds themselves (-0.5em and
    # 1em) are kept, and a unitless zero is the stated
    # offset CSS allows, carried as 0em.
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1",
         frozenset({"u", offset("-0.5em")})),
        ("EpubEmphasis", "2",
         frozenset({"u", offset("1em")})),
        ("EpubEmphasis", "3",
         frozenset({"u", offset("0em")})),
        ("EpubEmphasis", "4",
         frozenset({"u", offset("-0.5em")})),
        ("EpubEmphasis", "5",
         frozenset({"u", offset("1em")})),
        ("EpubEmphasis", "6",
         frozenset({"u", offset("0.5em")})),
        ("EpubEmphasis", "7",
         frozenset({"u", offset("0.15em")})),
        ("EpubEmphasis", "8",
         frozenset({"u", offset("0.05em")})),
    ]


def test_cascade_and_unread_values():
    huge = "9" * 400
    book = linked(
        '<p>a <span class="x" '
        'style="text-underline-offset: auto">'
        "<u>1</u></span> "
        'b <span class="y" '
        'style="text-underline-offset: auto">'
        "<u>2</u></span> "
        'c <span class="y" '
        'style="text-underline-offset: auto '
        '!important"><u>3</u></span> '
        'd <span style="text-decoration: underline; '
        'text-underline-offset: 2em">4</span> '
        'e <span style="text-decoration: underline; '
        'text-underline-offset: -0.6em">5</span> '
        'f <span style="text-decoration: underline; '
        'text-underline-offset: 2">6</span> '
        'g <span style="text-decoration: underline; '
        'text-underline-offset: 2vw">7</span> '
        'h <span style="text-decoration: underline; '
        'text-underline-offset: from-font">8</span> '
        'i <span style="text-decoration: underline; '
        'text-underline-offset: inherit">9</span> '
        'j <span style="text-decoration: underline; '
        'text-underline-offset: unset">10</span> '
        'k <span style="text-decoration: underline; '
        'text-underline-offset: var(--evil)">11</span> '
        'l <span style="text-decoration: underline; '
        'text-underline-offset: calc(0.2em)">12</span> '
        'm <span style="text-decoration: underline; '
        'text-underline-offset: '
        'url(https://example.invalid/x)">13</span> '
        'n <span style="text-decoration: underline; '
        '-webkit-text-underline-offset: 0.2em">14</span> '
        'o <span style="text-decoration: underline; '
        f'text-underline-offset: {huge}px">15</span> '
        'p <span style="text-decoration: underline; '
        "text-underline-offset: 0.2em; "
        'background: url(https://example.invalid/x)">16</span> '
        'q <span style="text-decoration: underline; '
        "text-underline-offset: auto; "
        "text-underline-offset: bogus; "
        'text-underline-offset: 0.2em">17</span> '
        'r <span style="text-decoration: underline; '
        "text-underline-offset: 0.2em !important; "
        'text-underline-offset: auto">18</span>'
        " fim.</p>",
        ".x { text-underline-offset: 0.2em; }"
        ".y { text-underline-offset: 0.2em !important; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1 usual distance);
    # sheet !important beats a normal inline (2);
    # inline !important beats everything (3 usual).
    # Beyond the bound either way, unitless nonzero,
    # viewport-unit, from-font, inherit, unset, a
    # functional value, a vendor-prefixed spelling, or
    # a non-finite amount states nothing while the
    # underline beside it still shows (4-15 plain
    # underlines); the valid declaration beside a
    # hostile one counts (16); the last valid
    # declaration wins (17), and an !important one
    # wins wherever it sits (18).
    plain = frozenset({"u"})
    stated = frozenset({"u", offset("0.2em")})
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
        ("EpubEmphasis", "15", plain),
        ("EpubEmphasis", "16", stated),
        ("EpubEmphasis", "17", stated),
        ("EpubEmphasis", "18", stated),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html
    assert "var(" not in html and "calc(" not in html
    assert "bogus" not in html and "-webkit-" not in html
    assert huge not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.clear { text-underline-offset: 0.2em; }"
            "</style></head><body>"
            '<p>Um <span class="clear"><u>texto um</u></span> e '
            '<span class="clear"><u>a<span '
            'style="text-underline-offset: auto">b'
            "</span>c</u></span> fim"
            '<p>Sem fechar <span class="clear"><u>aberta aqui'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "texto um",
         frozenset({"u", offset("0.2em")})),
        ("EpubEmphasis", "a",
         frozenset({"u", offset("0.2em")})),
        ("EpubEmphasis", "b", frozenset({"u"})),
        ("EpubEmphasis", "c",
         frozenset({"u", offset("0.2em")})),
    ]
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "aberta aqui",
        frozenset({"u", offset("0.2em")}))
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]
    # The reader re-validates the offset: a hand-built
    # run can only ever produce the canonical bounded
    # declaration, several stated offsets get the
    # first usable one in sorted order, and a hostile
    # or out-of-bound kind is never emitted.
    assert _emphasized_html(
        "x", frozenset({"u", offset("0.2em"), "evil"})) == (
        '<u style="text-underline-offset: 0.2em">x</u>')
    assert _emphasized_html(
        "x", frozenset({"u", offset("0.30em"),
                        offset("-0.1em")})) == (
        '<u style="text-underline-offset: -0.1em">x</u>')
    assert _emphasized_html(
        "x", frozenset(
            {"u", offset("0.2em;}</style>"
                         "<script>alert(1)</script>")})
        ) == "<u>x</u>"
    assert _emphasized_html(
        "x", frozenset({"u", offset("2em")})) == "<u>x</u>"
    assert _emphasized_html(
        "x", frozenset({"u", offset("auto")})) == "<u>x</u>"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # An offset with no line of its own is shown as
    # the fixed declaration alone, as a style with no
    # line is; <ins> carries its own underline, so it
    # takes the offset too.
    assert _emphasized_html(
        "x", frozenset({offset("0.2em")})) == (
        '<span style="text-underline-offset: 0.2em">'
        "x</span>")
    assert _emphasized_html(
        "x", frozenset({"decoration-wavy",
                        offset("0.2em")})) == (
        '<span style="text-decoration-style: wavy; '
        'text-underline-offset: 0.2em">x</span>')
    assert _emphasized_html(
        "x", frozenset({"ins", offset("0.2em")})) == (
        '<ins style="text-underline-offset: 0.2em">'
        "x</ins>")
    assert _emphasized_html(
        "x", frozenset({"overline", offset("0.2em")})) == (
        '<span style="text-decoration: overline; '
        'text-underline-offset: 0.2em">x</span>')
