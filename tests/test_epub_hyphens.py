"""EPUB CSS hyphens: justified prose set to hyphenate (or a
heading/URL where the book forbids breaks) flattened to the
default manual breaking. The reader now reads ``hyphens``
from inline styles and the chapter's stylesheets under the
same cascade as ``text-align``, reduced to the allowlisted
``hyphens-auto``/``hyphens-none`` words and shown as the one
fixed declaration each names; ``manual`` switches an
inherited hyphenation off, an unknown or vendor-prefixed
value states nothing, and no CSS text reaches the page."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_inline_hyphens_shown_not_kept():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p style="text-align: justify; hyphens: auto">'
        "Uma palavra comprida "
        '<span style="hyphens: none">'
        "https://example.invalid/caminho</span> fim.</p>",
    ))]))
    block = book.chapters[0].blocks[0]
    assert str(block) == (
        "Uma palavra comprida "
        "https://example.invalid/caminho fim.")
    assert ("EpubEmphasis", "Uma palavra comprida",
            frozenset({"hyphens-auto"})) in shapes(block)
    assert ("EpubEmphasis",
            "https://example.invalid/caminho",
            frozenset({"hyphens-none"})) in shapes(block)
    html = _segments_html(block.segments)
    assert ('<span style="hyphens: auto">'
            "Uma palavra comprida</span>") in html
    assert ('<span style="hyphens: none">'
            "https://example.invalid/caminho</span>") in html


def test_stylesheet_container_links_and_cells():
    book = linked(
        '<div class="just"><p>Texto justificado um.</p></div>'
        '<p>Texto <a class="just" href="cap1.xhtml">nota um</a> '
        'fim.</p>'
        '<table><tr><td><span class="just">célula um</span></td>'
        "</tr></table>",
        ".just { hyphens: auto; }")
    block, linked_block, row = book.chapters[0].blocks
    # Stated on the container around the prose, it inherits
    # into the paragraph inside, as in a browser.
    assert ("EpubEmphasis", "Texto justificado um.",
            frozenset({"hyphens-auto"})) in shapes(block)
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um", frozenset({"hyphens-auto"}))]
    cell = row.cells[0]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in cell.segments] == [
        ("EpubEmphasis", "célula um",
         frozenset({"hyphens-auto"}))]


def test_switching_off_and_replacing():
    book = linked(
        '<p>a <span class="auto">1<span class="plain">2</span>3'
        '</span> b <span class="auto">'
        '<span style="hyphens: none">4</span></span> '
        'c <span class="none">'
        '<span style="hyphens: auto">5</span></span>'
        " fim.</p>",
        ".auto { hyphens: auto; }"
        ".plain { hyphens: manual; }"
        ".none { hyphens: none; }")
    block = book.chapters[0].blocks[0]
    # A stated manual (2) switches the inherited auto off;
    # a stated none (4) or auto (5) replaces the inherited
    # opposite.
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", frozenset({"hyphens-auto"})),
        ("EpubEmphasis", "3", frozenset({"hyphens-auto"})),
        ("EpubEmphasis", "4", frozenset({"hyphens-none"})),
        ("EpubEmphasis", "5", frozenset({"hyphens-auto"})),
    ]


def test_cascade_and_unread_values():
    book = linked(
        '<p>a <span class="x" style="hyphens: manual">1'
        '</span> b <span class="y" '
        'style="hyphens: manual">2</span> '
        'c <span class="y" '
        'style="hyphens: manual !important">3</span> '
        'd <span style="hyphens: always">4</span> '
        'e <span style="-webkit-hyphens: auto">5</span> '
        'f <span style="hyphens: auto; '
        'background: url(https://example.invalid/x)">6</span> '
        'g <span style="hyphens: none; hyphens: bogus; '
        'hyphens: auto">7</span>'
        " fim.</p>",
        ".x { hyphens: auto; }"
        ".y { hyphens: auto !important; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1 plain); sheet
    # !important beats a normal inline (2); inline
    # !important beats everything (3 plain); unknown and
    # vendor-prefixed values state nothing (4, 5 plain);
    # the valid declaration beside a hostile one counts
    # (6); the last valid declaration wins (7).
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "2", frozenset({"hyphens-auto"})),
        ("EpubEmphasis", "6", frozenset({"hyphens-auto"})),
        ("EpubEmphasis", "7", frozenset({"hyphens-auto"})),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.auto { hyphens: auto; }"
            "</style></head><body>"
            '<p>Um <span class="auto">texto um</span> e '
            '<span class="auto">a<span '
            'style="hyphens: manual">b</span>c</span> fim'
            '<p>Sem fechar <span class="auto">aberta aqui'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "texto um",
         frozenset({"hyphens-auto"})),
        ("EpubEmphasis", "a", frozenset({"hyphens-auto"})),
        ("EpubEmphasis", "c", frozenset({"hyphens-auto"})),
    ]
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "aberta aqui",
        frozenset({"hyphens-auto"}))
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the allowlist: a hand-built run
    # can only ever produce the fixed declarations.
    assert _emphasized_html(
        "x", frozenset({"hyphens-none", "evil"})) == (
        '<span style="hyphens: none">x</span>')
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
