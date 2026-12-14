"""EPUB CSS text-decoration-thickness: a heavy or fine
underline (or strike, or overline) flattened to the usual
weight. The reader now reads
``text-decoration-thickness`` — and the thickness token in
a stated ``text-decoration`` shorthand — from inline styles
and the chapter's stylesheets under the same cascade as the
lines themselves, converted approximately to em, clamped,
and bucketed to the allowlisted
``decoration-thickness-<hundredths>`` /
``decoration-thickness-from-font`` words, shown as the one
fixed declaration each names, on the element carrying the
line; ``auto`` switches an inherited thickness back to the
usual weight, an invalid value or a functional colour
in the shorthand states nothing, and no CSS text
reaches the page."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_inline_longhand_and_shorthand_shown_not_kept():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Um <span style="text-decoration: underline; '
        'text-decoration-thickness: 3px">termo</span> e '
        '<span style="text-decoration: underline double 2px">'
        "nome</span> e "
        '<span style="text-decoration: line-through; '
        'text-decoration-thickness: from-font">preço</span> e '
        '<span style="text-decoration: 0.09em dashed overline">'
        "título</span> fim.</p>",
    ))]))
    block = book.chapters[0].blocks[0]
    assert str(block) == "Um termo e nome e preço e título fim."
    # 3px at a 16px base is 0.1875em, bucketed to the
    # 0.19em step; 2px is 0.125em, bucketed to 0.13em.
    assert ("EpubEmphasis", "termo",
            frozenset({"u",
                       "decoration-thickness-019"})) in shapes(block)
    assert ("EpubEmphasis", "nome",
            frozenset({"u", "decoration-double",
                       "decoration-thickness-013"})) in shapes(block)
    assert ("EpubEmphasis", "preço",
            frozenset({"s",
                       "decoration-thickness-from-font"})
            ) in shapes(block)
    assert ("EpubEmphasis", "título",
            frozenset({"overline", "decoration-dashed",
                       "decoration-thickness-009"})) in shapes(block)
    html = _segments_html(block.segments)
    assert ('<u style="text-decoration-thickness: 0.19em">'
            "termo</u>") in html
    # Style and thickness compose on the line's element.
    assert ('<u style="text-decoration-style: double; '
            'text-decoration-thickness: 0.13em">nome</u>') in html
    assert ('<s style="text-decoration-thickness: from-font">'
            "preço</s>") in html
    assert ('<span style="text-decoration: overline dashed; '
            'text-decoration-thickness: 0.09em">'
            "título</span>") in html


def test_stylesheet_container_links_cells_and_lists():
    book = linked(
        '<div class="heavy"><p>Texto <u>um</u>.</p></div>'
        '<p>Texto <a class="heavy" href="cap1.xhtml">'
        "<u>nota um</u></a> fim.</p>"
        '<table><tr><td><span class="heavy"><u>célula um</u>'
        "</span></td></tr></table>"
        '<ul><li><span class="heavy"><u>item um</u></span>'
        "</li></ul>",
        ".heavy { text-decoration-thickness: 12%; }")
    block, linked_block, row, item = book.chapters[0].blocks
    # 12% of the font size is 0.12em, bucketed to 0.13em.
    # Stated on the container around the prose, the
    # thickness is carried into the paragraph inside, so
    # the line stated there is drawn at it.
    assert ("EpubEmphasis", "um",
            frozenset({"u",
                       "decoration-thickness-013"})) in shapes(block)
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um", frozenset({"u",
                               "decoration-thickness-013"}))]
    cell = row.cells[0]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in cell.segments] == [
        ("EpubEmphasis", "célula um",
         frozenset({"u", "decoration-thickness-013"}))]
    assert ("EpubEmphasis", "item um",
            frozenset({"u",
                       "decoration-thickness-013"})) in shapes(item)


def test_auto_resets_replaces_and_longhand_wins():
    book = linked(
        '<p>a <span class="heavy"><u>1<span class="plain">2'
        "</span>3</u></span> b "
        '<span class="heavy"><u>'
        '<span style="text-decoration-thickness: 1px">4</span>'
        "</u></span> c "
        '<span class="heavy">'
        '<span style="text-decoration: underline auto">5'
        "</span></span> d "
        '<span class="x">6</span> e '
        '<span style="text-decoration: underline 3px; '
        'text-decoration-thickness: auto">7</span> f '
        '<span style="text-decoration-thickness: 2px; '
        'text-decoration: underline">8</span> fim.</p>',
        ".heavy { text-decoration-thickness: 3px; }"
        ".plain { text-decoration-thickness: auto; }"
        ".x { text-decoration: underline 3px; "
        "text-decoration-thickness: 1px; }")
    block = book.chapters[0].blocks[0]
    # A stated auto (2, and 5 in the shorthand) returns the
    # words to the usual weight inside the heavy passage;
    # a stated 1px (4) replaces the inherited 3px. The
    # longhand wins over the shorthand's thickness in a
    # sheet rule (6) and inline (7, back to usual); a
    # shorthand naming no thickness states nothing about
    # it, so the longhand beside it stands (8).
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1",
         frozenset({"u", "decoration-thickness-019"})),
        ("EpubEmphasis", "2", frozenset({"u"})),
        ("EpubEmphasis", "3",
         frozenset({"u", "decoration-thickness-019"})),
        ("EpubEmphasis", "4",
         frozenset({"u", "decoration-thickness-006"})),
        ("EpubEmphasis", "5", frozenset({"u"})),
        ("EpubEmphasis", "6",
         frozenset({"u", "decoration-thickness-006"})),
        ("EpubEmphasis", "7", frozenset({"u"})),
        ("EpubEmphasis", "8",
         frozenset({"u", "decoration-thickness-013"})),
    ]


def test_bucketing_and_clamping():
    values = ["0.5px", "1px", "1.5pt", "0.1rem", "25%",
              "9pt", "200%", "0.01em"]
    spans = " ".join(
        f'<span style="text-decoration: underline; '
        f'text-decoration-thickness: {value}">{index}</span>'
        for index, value in enumerate(values, 1))
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo", f"<p>{spans} fim.</p>"))]))
    block = book.chapters[0].blocks[0]
    # Converted approximately to em (px/16, pt at 4/3px,
    # %/100), clamped to a sane range, then bucketed to
    # the nearest fixed step: the finest stated weights
    # land on the 0.04em step and the heaviest — 9pt and
    # 200% alike — on the 0.28em one, never beyond it.
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1",
         frozenset({"u", "decoration-thickness-004"})),
        ("EpubEmphasis", "2",
         frozenset({"u", "decoration-thickness-006"})),
        ("EpubEmphasis", "3",
         frozenset({"u", "decoration-thickness-013"})),
        ("EpubEmphasis", "4",
         frozenset({"u", "decoration-thickness-009"})),
        ("EpubEmphasis", "5",
         frozenset({"u", "decoration-thickness-028"})),
        ("EpubEmphasis", "6",
         frozenset({"u", "decoration-thickness-028"})),
        ("EpubEmphasis", "7",
         frozenset({"u", "decoration-thickness-028"})),
        ("EpubEmphasis", "8",
         frozenset({"u", "decoration-thickness-004"})),
    ]


def test_cascade_and_unread_values():
    huge = "9" * 400
    book = linked(
        '<p>a <span class="x" '
        'style="text-decoration-thickness: auto"><u>1</u></span> '
        'b <span class="y" '
        'style="text-decoration-thickness: auto"><u>2</u></span> '
        'c <span class="y" '
        'style="text-decoration-thickness: auto !important">'
        "<u>3</u></span> "
        'd <span style="text-decoration: underline; '
        'text-decoration-thickness: 0">4</span> '
        'e <span style="text-decoration: underline; '
        'text-decoration-thickness: -2px">5</span> '
        'f <span style="text-decoration: underline; '
        'text-decoration-thickness: 2">6</span> '
        'g <span style="text-decoration: underline; '
        'text-decoration-thickness: 2vw">7</span> '
        'h <span style="text-decoration: underline; '
        '-webkit-text-decoration-thickness: 3px">8</span> '
        'i <span style="text-decoration: underline; '
        f'text-decoration-thickness: {huge}px">9</span> '
        'j <span style="text-decoration: underline 2px rgb(255,0,0)">'
        "10</span> "
        'k <span style="text-decoration: underline 2px 3px">'
        "11</span> "
        'l <span style="text-decoration-line: underline 2px">'
        "12</span> "
        'm <span style="text-decoration: underline; '
        "text-decoration-thickness: 2px; "
        'background: url(https://example.invalid/x)">13</span> '
        'n <span style="text-decoration: underline; '
        "text-decoration-thickness: 1px; "
        "text-decoration-thickness: bogus; "
        'text-decoration-thickness: 3px">14</span>'
        " fim.</p>",
        ".x { text-decoration-thickness: 3px; }"
        ".y { text-decoration-thickness: 3px !important; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1 usual weight); sheet
    # !important beats a normal inline (2); inline
    # !important beats everything (3 usual). Zero,
    # negative, unitless, viewport-unit, vendor-prefixed,
    # and non-finite thicknesses state nothing (4-9 plain
    # underlines); a functional colour or a second
    # thickness in the
    # shorthand states nothing at all (10, 11 plain text);
    # a thickness in the line longhand likewise (12); the
    # valid declaration beside a hostile one counts (13);
    # the last valid declaration wins (14).
    plain = frozenset({"u"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", plain),
        ("EpubEmphasis", "2",
         frozenset({"u", "decoration-thickness-019"})),
        ("EpubEmphasis", "3", plain),
        ("EpubEmphasis", "4", plain),
        ("EpubEmphasis", "5", plain),
        ("EpubEmphasis", "6", plain),
        ("EpubEmphasis", "7", plain),
        ("EpubEmphasis", "8", plain),
        ("EpubEmphasis", "9", plain),
        ("EpubEmphasis", "13",
         frozenset({"u", "decoration-thickness-013"})),
        ("EpubEmphasis", "14",
         frozenset({"u", "decoration-thickness-019"})),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html
    assert "rgb(" not in html and huge not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.heavy { text-decoration-thickness: 3px; }"
            "</style></head><body>"
            '<p>Um <span class="heavy"><u>texto um</u></span> e '
            '<span class="heavy"><u>a<span '
            'style="text-decoration-thickness: auto">b</span>c</u>'
            "</span> fim"
            '<p>Sem fechar <span class="heavy"><u>aberta aqui'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "texto um",
         frozenset({"u", "decoration-thickness-019"})),
        ("EpubEmphasis", "a",
         frozenset({"u", "decoration-thickness-019"})),
        ("EpubEmphasis", "b", frozenset({"u"})),
        ("EpubEmphasis", "c",
         frozenset({"u", "decoration-thickness-019"})),
    ]
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "aberta aqui",
        frozenset({"u", "decoration-thickness-019"}))
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the allowlist: a hand-built run
    # can only ever produce the fixed declarations, several
    # stated thicknesses get the first in fixed order, and
    # a hostile kind is never emitted.
    assert _emphasized_html(
        "x", frozenset({"u", "decoration-thickness-019",
                        "evil"})) == (
        '<u style="text-decoration-thickness: 0.19em">x</u>')
    assert _emphasized_html(
        "x", frozenset({"u", "decoration-thickness-028",
                        "decoration-thickness-004",
                        "decoration-thickness-from-font"})) == (
        '<u style="text-decoration-thickness: 0.04em">x</u>')
    assert _emphasized_html(
        "x", frozenset({"u",
                        "decoration-thickness-999"})) == "<u>x</u>"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # A thickness with no line of its own is shown as the
    # fixed declaration alone, as a style with no line is;
    # <ins> carries its own underline, so it takes the
    # thickness (and style) too.
    assert _emphasized_html(
        "x", frozenset({"decoration-thickness-013"})) == (
        '<span style="text-decoration-thickness: 0.13em">'
        "x</span>")
    assert _emphasized_html(
        "x", frozenset({"decoration-wavy",
                        "decoration-thickness-013"})) == (
        '<span style="text-decoration-style: wavy; '
        'text-decoration-thickness: 0.13em">x</span>')
    assert _emphasized_html(
        "x", frozenset({"ins", "decoration-thickness-006"})) == (
        '<ins style="text-decoration-thickness: 0.06em">'
        "x</ins>")
