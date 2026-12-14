"""EPUB CSS text-decoration-skip-ink: an underline drawn
through descenders flattened to the usual breaking around
them. The reader now reads ``text-decoration-skip-ink``
from inline styles and the chapter's stylesheets under
the same cascade as the lines themselves, reduced to the
one normalized ``decoration-skip-ink-none`` marker and
shown as the one fixed declaration it names, on the
element carrying the line; ``auto`` switches an inherited
``none`` back to the usual breaking, ``all``/``inherit``/
``unset`` and functional/hostile values state nothing
while the line beside them still shows, and no CSS text
reaches the page."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book

NONE = "decoration-skip-ink-none"


def test_inline_shown_not_kept_and_composes():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Um <span style="text-decoration: underline; '
        'text-decoration-skip-ink: none">termo</span> e '
        '<span style="text-decoration: line-through; '
        'text-decoration-skip-ink: NONE">preço</span> e '
        '<span style="text-decoration: overline wavy 2px red; '
        'text-decoration-skip-ink: none">título</span> e '
        '<span style="text-decoration-skip-ink: none">'
        "<u>nome</u></span> fim.</p>",
    ))]))
    block = book.chapters[0].blocks[0]
    assert str(block) == "Um termo e preço e título e nome fim."
    assert ("EpubEmphasis", "termo",
            frozenset({"u", NONE})) in shapes(block)
    assert ("EpubEmphasis", "preço",
            frozenset({"s", NONE})) in shapes(block)
    # Style, thickness, colour, and skip-ink compose on
    # the one element carrying the line.
    assert ("EpubEmphasis", "título",
            frozenset({"overline", "decoration-wavy",
                       "decoration-thickness-013",
                       "decoration-color:red", NONE})
            ) in shapes(block)
    # Stated around the line, the choice is carried into
    # it, as the style, thickness, and colour are.
    assert ("EpubEmphasis", "nome",
            frozenset({"u", NONE})) in shapes(block)
    html = _segments_html(block.segments)
    assert ('<u style="text-decoration-skip-ink: none">'
            "termo</u>") in html
    assert ('<s style="text-decoration-skip-ink: none">'
            "preço</s>") in html
    assert ('<span style="text-decoration: overline wavy; '
            'text-decoration-thickness: 0.13em; '
            'text-decoration-color: red; '
            'text-decoration-skip-ink: none">título</span>'
            ) in html


def test_stylesheet_container_links_cells_and_lists():
    book = linked(
        '<div class="solid"><p>Texto <u>um</u>.</p></div>'
        '<p>Texto <a class="solid" href="cap1.xhtml">'
        "<u>nota um</u></a> fim.</p>"
        '<table><tr><td><span class="solid"><u>célula um</u>'
        "</span></td></tr></table>"
        '<ul><li><span class="solid"><u>item um</u></span>'
        "</li></ul>",
        ".solid { text-decoration-skip-ink: none; }")
    block, linked_block, row, item = book.chapters[0].blocks
    # Stated on the container around the prose, the
    # choice is carried into the paragraph inside, so
    # the line stated there is drawn with it.
    assert ("EpubEmphasis", "um",
            frozenset({"u", NONE})) in shapes(block)
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um", frozenset({"u", NONE}))]
    cell = row.cells[0]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in cell.segments] == [
        ("EpubEmphasis", "célula um",
         frozenset({"u", NONE}))]
    assert ("EpubEmphasis", "item um",
            frozenset({"u", NONE})) in shapes(item)


def test_auto_resets_and_shorthand_states_nothing():
    book = linked(
        '<p>a <span class="solid"><u>1<span class="plain">2'
        "</span>3</u></span> b "
        '<span class="solid">'
        '<span style="text-decoration: underline">4</span>'
        "</span> c "
        '<span style="text-decoration-skip-ink: auto">'
        "<u>5</u></span> fim.</p>",
        ".solid { text-decoration-skip-ink: none; }"
        ".plain { text-decoration-skip-ink: auto; }")
    block = book.chapters[0].blocks[0]
    # A stated auto (2) returns the words to the usual
    # breaking inside the solid passage, and the words
    # after it (3) return to the enclosing choice. The
    # text-decoration shorthand names no skip-ink
    # choice, so the underline it states (4) keeps the
    # enclosing none. A stated auto with nothing around
    # it (5) is the usual breaking and rides as no word.
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", frozenset({"u", NONE})),
        ("EpubEmphasis", "2", frozenset({"u"})),
        ("EpubEmphasis", "3", frozenset({"u", NONE})),
        ("EpubEmphasis", "4", frozenset({"u", NONE})),
        ("EpubEmphasis", "5", frozenset({"u"})),
    ]


def test_cascade_and_unread_values():
    book = linked(
        '<p>a <span class="x" '
        'style="text-decoration-skip-ink: auto">'
        "<u>1</u></span> "
        'b <span class="y" '
        'style="text-decoration-skip-ink: auto">'
        "<u>2</u></span> "
        'c <span class="y" '
        'style="text-decoration-skip-ink: auto '
        '!important"><u>3</u></span> '
        'd <span style="text-decoration: underline; '
        'text-decoration-skip-ink: all">4</span> '
        'e <span style="text-decoration: underline; '
        'text-decoration-skip-ink: inherit">5</span> '
        'f <span style="text-decoration: underline; '
        'text-decoration-skip-ink: unset">6</span> '
        'g <span style="text-decoration: underline; '
        'text-decoration-skip-ink: initial">7</span> '
        'h <span style="text-decoration: underline; '
        'text-decoration-skip-ink: var(--evil)">8</span> '
        'i <span style="text-decoration: underline; '
        'text-decoration-skip-ink: calc(1)">9</span> '
        'j <span style="text-decoration: underline; '
        'text-decoration-skip-ink: '
        'url(https://example.invalid/x)">10</span> '
        'k <span style="text-decoration: underline; '
        '-webkit-text-decoration-skip-ink: none">11</span> '
        'l <span style="text-decoration: underline; '
        "text-decoration-skip-ink: none; "
        'background: url(https://example.invalid/x)">12</span> '
        'm <span style="text-decoration: underline; '
        "text-decoration-skip-ink: auto; "
        "text-decoration-skip-ink: bogus; "
        'text-decoration-skip-ink: none">13</span> '
        'n <span style="text-decoration: underline; '
        "text-decoration-skip-ink: none !important; "
        'text-decoration-skip-ink: auto">14</span>'
        " fim.</p>",
        ".x { text-decoration-skip-ink: none; }"
        ".y { text-decoration-skip-ink: none !important; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1 usual breaking);
    # sheet !important beats a normal inline (2); inline
    # !important beats everything (3 usual). All,
    # inherit, unset, initial, a functional value, or a
    # vendor-prefixed spelling states nothing while the
    # underline beside it still shows (4-11 plain
    # underlines); the valid declaration beside a
    # hostile one counts (12); the last valid
    # declaration wins (13), and an !important one wins
    # wherever it sits (14).
    plain = frozenset({"u"})
    solid = frozenset({"u", NONE})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", plain),
        ("EpubEmphasis", "2", solid),
        ("EpubEmphasis", "3", plain),
        ("EpubEmphasis", "4", plain),
        ("EpubEmphasis", "5", plain),
        ("EpubEmphasis", "6", plain),
        ("EpubEmphasis", "7", plain),
        ("EpubEmphasis", "8", plain),
        ("EpubEmphasis", "9", plain),
        ("EpubEmphasis", "10", plain),
        ("EpubEmphasis", "11", plain),
        ("EpubEmphasis", "12", solid),
        ("EpubEmphasis", "13", solid),
        ("EpubEmphasis", "14", solid),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html
    assert "var(" not in html and "calc(" not in html
    assert "bogus" not in html and "-webkit-" not in html
    assert "skip-ink: all" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.solid { text-decoration-skip-ink: none; }"
            "</style></head><body>"
            '<p>Um <span class="solid"><u>texto um</u></span> e '
            '<span class="solid"><u>a<span '
            'style="text-decoration-skip-ink: auto">b'
            "</span>c</u></span> fim"
            '<p>Sem fechar <span class="solid"><u>aberta aqui'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "texto um",
         frozenset({"u", NONE})),
        ("EpubEmphasis", "a", frozenset({"u", NONE})),
        ("EpubEmphasis", "b", frozenset({"u"})),
        ("EpubEmphasis", "c", frozenset({"u", NONE})),
    ]
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "aberta aqui",
        frozenset({"u", NONE}))
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the marker by exact
    # membership: a hand-built run can only ever produce
    # the one fixed declaration, and a hostile kind is
    # never emitted.
    assert _emphasized_html(
        "x", frozenset({"u", NONE, "evil"})) == (
        '<u style="text-decoration-skip-ink: none">x</u>')
    assert _emphasized_html(
        "x", frozenset(
            {"u", "decoration-skip-ink-none;}</style>"
                  "<script>alert(1)</script>"})) == "<u>x</u>"
    assert _emphasized_html(
        "x", frozenset({"u",
                        "decoration-skip-ink-auto"})
        ) == "<u>x</u>"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # A choice with no line of its own is shown as the
    # fixed declaration alone, as a style with no line
    # is; <ins> carries its own underline, so it takes
    # the choice too.
    assert _emphasized_html(
        "x", frozenset({NONE})) == (
        '<span style="text-decoration-skip-ink: none">'
        "x</span>")
    assert _emphasized_html(
        "x", frozenset({"decoration-wavy", NONE})) == (
        '<span style="text-decoration-style: wavy; '
        'text-decoration-skip-ink: none">x</span>')
    assert _emphasized_html(
        "x", frozenset({"ins", NONE})) == (
        '<ins style="text-decoration-skip-ink: none">'
        "x</ins>")
    assert _emphasized_html(
        "x", frozenset({"overline", NONE})) == (
        '<span style="text-decoration: overline; '
        'text-decoration-skip-ink: none">x</span>')
