"""EPUB CSS text-transform: a chapter heading set in capitals
by class (``.caps { text-transform: uppercase; }``) or a
small-caps opening line flattened into the author's stored
casing, so the heading read as ordinary sentence text. The
reader now reads ``text-transform`` from inline styles and the
chapter's stylesheets under the same cascade as ``text-align``,
reduced to the allowlisted ``upper``/``lower``/``capitalize``
words — shown, not rewritten: the extracted plain text keeps
the author's own casing for search, ``none`` returns words to
that casing over inheritance, ``full-width`` and every other
property state nothing, and no CSS text reaches the page."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_inline_transforms_shown_not_rewritten():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Leia <span style="text-transform: uppercase">capítulo '
        'um</span> e <span style="text-transform: lowercase">'
        'GRITO</span> e <span style="text-transform: capitalize">'
        'dom casmurro</span> fim.</p>',
    ))]))
    block = book.chapters[0].blocks[0]
    # Plain text keeps the author's casing; only the showing
    # is transformed.
    assert str(block) == ("Leia capítulo um e GRITO e "
                          "dom casmurro fim.")
    assert ("EpubEmphasis", "capítulo um",
            frozenset({"upper"})) in shapes(block)
    assert ("EpubEmphasis", "GRITO",
            frozenset({"lower"})) in shapes(block)
    assert ("EpubEmphasis", "dom casmurro",
            frozenset({"capitalize"})) in shapes(block)
    html = _segments_html(block.segments)
    assert ('<span style="text-transform: uppercase">'
            "capítulo um</span>") in html
    assert ('<span style="text-transform: lowercase">GRITO'
            "</span>") in html
    assert ('<span style="text-transform: capitalize">'
            "dom casmurro</span>") in html


def test_stylesheet_heading_links_and_cells():
    book = linked(
        '<p class="caps">capítulo dois</p>'
        '<p>Texto <a class="caps" href="cap1.xhtml">nota</a> '
        'fim.</p>'
        '<table><tr><td><span class="caps">célula</span></td>'
        "</tr></table>",
        ".caps { text-transform: uppercase; }")
    heading, block, row = book.chapters[0].blocks
    assert ("EpubEmphasis", "capítulo dois",
            frozenset({"upper"})) in shapes(heading)
    links = [s for s in block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota", frozenset({"upper"}))]
    cell = row.cells[0]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in cell.segments] == [
        ("EpubEmphasis", "célula", frozenset({"upper"}))]


def test_none_and_nested_replace_inheritance():
    book = linked(
        '<p>a <span class="caps">1<span class="plain">2</span>3'
        '</span> b <span class="caps">'
        '<span style="text-transform: lowercase">4</span></span>'
        " fim.</p>",
        ".caps { text-transform: uppercase; }"
        ".plain { text-transform: none; }")
    block = book.chapters[0].blocks[0]
    # A stated none returns the words to their own casing (2);
    # a nested stated transform replaces the inherited one
    # rather than stacking (4 is lower, never both).
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", frozenset({"upper"})),
        ("EpubEmphasis", "3", frozenset({"upper"})),
        ("EpubEmphasis", "4", frozenset({"lower"})),
    ]
    assert "2" in [text for _k, text, _e in shapes(block)]


def test_cascade_and_unread_values():
    book = linked(
        '<p>a <span class="x" style="text-transform: none">1'
        '</span> b <span class="y" '
        'style="text-transform: none">2</span> '
        'c <span class="y" '
        'style="text-transform: none !important">3</span> '
        'd <span style="text-transform: full-width">4</span> '
        'e <span style="text-transform: uppercase; '
        'background: url(https://example.invalid/x)">5</span>'
        " fim.</p>",
        ".x { text-transform: uppercase; }"
        ".y { text-transform: uppercase !important; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1 plain); sheet !important
    # beats a normal inline (2); inline !important beats
    # everything (3 plain); full-width is not read (4 plain);
    # the valid declaration beside a hostile one counts (5).
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "2", frozenset({"upper"})),
        ("EpubEmphasis", "5", frozenset({"upper"})),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.caps { text-transform: uppercase; }"
            "</style></head><body>"
            '<p>Um <span class="caps">título</span> e '
            '<span class="caps">a<span '
            'style="text-transform: none">b</span>c</span> fim'
            '<p>Sem fechar <span class="caps">aberta'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "título", frozenset({"upper"})),
        ("EpubEmphasis", "a", frozenset({"upper"})),
        ("EpubEmphasis", "c", frozenset({"upper"})),
    ]
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "aberta", frozenset({"upper"}))
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the allowlist: a hand-built run
    # carrying several transforms, or words outside it, can
    # only ever produce the one fixed style.
    assert _emphasized_html(
        "x", frozenset({"lower", "upper", "evil"})) == (
        '<span style="text-transform: uppercase">x</span>')
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
