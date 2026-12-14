"""EPUB CSS text-decoration-style: a wavy/double/dotted/
dashed underline (or strike, or overline) flattened to the
plain solid line. The reader now reads
``text-decoration-style`` — and the style word in a stated
``text-decoration`` shorthand — from inline styles and the
chapter's stylesheets under the same cascade as the lines
themselves, reduced to the allowlisted ``decoration-double``/
``decoration-dotted``/``decoration-dashed``/
``decoration-wavy`` words and shown as the one fixed
declaration each names, on the element carrying the line;
``solid`` switches an inherited style back to the plain
line, an unknown value or a functional colour in the
shorthand states nothing, and no CSS text reaches the
page."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_inline_style_and_shorthand_shown_not_kept():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Um <span style="text-decoration: underline; '
        'text-decoration-style: wavy">termo</span> e '
        '<span style="text-decoration: underline double">'
        "nome</span> e "
        '<span style="text-decoration: line-through; '
        'text-decoration-style: dotted">preço</span> e '
        '<span style="text-decoration: dashed overline">'
        "título</span> fim.</p>",
    ))]))
    block = book.chapters[0].blocks[0]
    assert str(block) == "Um termo e nome e preço e título fim."
    assert ("EpubEmphasis", "termo",
            frozenset({"u", "decoration-wavy"})) in shapes(block)
    assert ("EpubEmphasis", "nome",
            frozenset({"u", "decoration-double"})) in shapes(block)
    assert ("EpubEmphasis", "preço",
            frozenset({"s", "decoration-dotted"})) in shapes(block)
    assert ("EpubEmphasis", "título",
            frozenset({"overline",
                       "decoration-dashed"})) in shapes(block)
    html = _segments_html(block.segments)
    assert ('<u style="text-decoration-style: wavy">'
            "termo</u>") in html
    assert ('<u style="text-decoration-style: double">'
            "nome</u>") in html
    assert ('<s style="text-decoration-style: dotted">'
            "preço</s>") in html
    assert ('<span style="text-decoration: overline dashed">'
            "título</span>") in html


def test_stylesheet_container_links_and_cells():
    book = linked(
        '<div class="wavy"><p>Texto <u>um</u>.</p></div>'
        '<p>Texto <a class="wavy" href="cap1.xhtml">'
        "<u>nota um</u></a> fim.</p>"
        '<table><tr><td><span class="wavy"><u>célula um</u>'
        "</span></td></tr></table>",
        ".wavy { text-decoration-style: wavy; }")
    block, linked_block, row = book.chapters[0].blocks
    # Stated on the container around the prose, the style
    # is carried into the paragraph inside, so the line
    # stated there is drawn in it.
    assert ("EpubEmphasis", "um",
            frozenset({"u", "decoration-wavy"})) in shapes(block)
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um", frozenset({"u", "decoration-wavy"}))]
    cell = row.cells[0]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in cell.segments] == [
        ("EpubEmphasis", "célula um",
         frozenset({"u", "decoration-wavy"}))]


def test_solid_resets_and_stated_style_replaces():
    book = linked(
        '<p>a <span class="wavy"><u>1<span class="plain">2'
        "</span>3</u></span> b "
        '<span class="wavy"><u>'
        '<span style="text-decoration-style: double">4</span>'
        "</u></span> c "
        '<span style="text-decoration: underline solid">5'
        "</span> fim.</p>",
        ".wavy { text-decoration-style: wavy; }"
        ".plain { text-decoration-style: solid; }")
    block = book.chapters[0].blocks[0]
    # A stated solid (2) returns the words to the plain
    # line inside the wavy passage; a stated double (4)
    # replaces the inherited wavy; solid with no enclosing
    # style (5) is just the plain underline.
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1",
         frozenset({"u", "decoration-wavy"})),
        ("EpubEmphasis", "2", frozenset({"u"})),
        ("EpubEmphasis", "3",
         frozenset({"u", "decoration-wavy"})),
        ("EpubEmphasis", "4",
         frozenset({"u", "decoration-double"})),
        ("EpubEmphasis", "5", frozenset({"u"})),
    ]


def test_longhand_wins_over_shorthand():
    book = linked(
        '<p>a <span class="x">1</span> b '
        '<span style="text-decoration: underline wavy; '
        'text-decoration-style: solid">2</span> c '
        '<span style="text-decoration-style: dotted; '
        'text-decoration: underline">3</span> fim.</p>',
        ".x { text-decoration: underline wavy; "
        "text-decoration-style: dashed; }")
    block = book.chapters[0].blocks[0]
    # The longhand wins over the shorthand's style word in
    # a sheet rule (1) and inline (2, back to plain); a
    # shorthand naming no style states nothing about it,
    # so the longhand beside it stands (3).
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1",
         frozenset({"u", "decoration-dashed"})),
        ("EpubEmphasis", "2", frozenset({"u"})),
        ("EpubEmphasis", "3",
         frozenset({"u", "decoration-dotted"})),
    ]


def test_cascade_and_unread_values():
    book = linked(
        '<p>a <span class="x" '
        'style="text-decoration-style: solid"><u>1</u></span> '
        'b <span class="y" '
        'style="text-decoration-style: solid"><u>2</u></span> '
        'c <span class="y" '
        'style="text-decoration-style: solid !important">'
        "<u>3</u></span> "
        'd <span style="text-decoration: underline; '
        'text-decoration-style: squiggly">4</span> '
        'e <span style="text-decoration: underline wavy rgb(255,0,0)">'
        "5</span> "
        'f <span style="text-decoration-line: underline wavy">'
        "6</span> "
        'g <span style="text-decoration: underline; '
        "text-decoration-style: wavy; "
        'background: url(https://example.invalid/x)">7</span> '
        'h <span style="text-decoration: underline; '
        "text-decoration-style: dotted; "
        'text-decoration-style: bogus; '
        'text-decoration-style: dashed">8</span>'
        " fim.</p>",
        ".x { text-decoration-style: wavy; }"
        ".y { text-decoration-style: wavy !important; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1 plain); sheet
    # !important beats a normal inline (2); inline
    # !important beats everything (3 plain); an unknown
    # style states nothing (4 plain underline); a
    # functional colour in the shorthand states nothing
    # at all (5 plain
    # text); a style word in the line longhand likewise
    # (6); the valid declaration beside a hostile one
    # counts (7); the last valid declaration wins (8).
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", frozenset({"u"})),
        ("EpubEmphasis", "2",
         frozenset({"u", "decoration-wavy"})),
        ("EpubEmphasis", "3", frozenset({"u"})),
        ("EpubEmphasis", "4", frozenset({"u"})),
        ("EpubEmphasis", "7",
         frozenset({"u", "decoration-wavy"})),
        ("EpubEmphasis", "8",
         frozenset({"u", "decoration-dashed"})),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html
    assert "rgb(" not in html and "squiggly" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.wavy { text-decoration-style: wavy; }"
            "</style></head><body>"
            '<p>Um <span class="wavy"><u>texto um</u></span> e '
            '<span class="wavy"><u>a<span '
            'style="text-decoration-style: solid">b</span>c</u>'
            "</span> fim"
            '<p>Sem fechar <span class="wavy"><u>aberta aqui'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "texto um",
         frozenset({"u", "decoration-wavy"})),
        ("EpubEmphasis", "a",
         frozenset({"u", "decoration-wavy"})),
        ("EpubEmphasis", "b", frozenset({"u"})),
        ("EpubEmphasis", "c",
         frozenset({"u", "decoration-wavy"})),
    ]
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "aberta aqui",
        frozenset({"u", "decoration-wavy"}))
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the allowlist: a hand-built run
    # can only ever produce the fixed declarations, and
    # several stated styles get the first in fixed order.
    assert _emphasized_html(
        "x", frozenset({"u", "decoration-wavy", "evil"})) == (
        '<u style="text-decoration-style: wavy">x</u>')
    assert _emphasized_html(
        "x", frozenset({"u", "decoration-wavy",
                        "decoration-double"})) == (
        '<u style="text-decoration-style: double">x</u>')
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
