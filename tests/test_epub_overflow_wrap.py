"""EPUB CSS ``overflow-wrap``/``word-break``: a long URL or
identifier the book set to break (or CJK text it set to
keep whole) flattened to the usual breaking, so the word
could overflow the reader on a narrow screen — the
reader's own prose states no breaking of its own, only
``pre`` breaks long words. The reader now reads both
properties from inline styles and the chapter's
stylesheets under the same cascade as ``hyphens``,
reduced to the allowlisted
``overflow-wrap-break-word``/``overflow-wrap-anywhere``/
``word-break-all``/``word-break-keep-all`` words and shown
as the one fixed declaration each names; the legacy
``word-wrap`` name is the same property as
``overflow-wrap``, the deprecated ``word-break:
break-word`` is read as ``word-break: normal`` with
``overflow-wrap: anywhere``, ``normal`` switches an
inherited breaking off, an unknown or vendor-prefixed
value states nothing, and no CSS text reaches the page."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def emphasis_shapes(block):
    return [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"]


def test_inline_word_breaking_shown_not_kept():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p style="overflow-wrap: anywhere">'
        "https://example.invalid/um/caminho/muito/comprido"
        "</p>"
        '<p>Um <span style="overflow-wrap: break-word">'
        "identificadorcomprido</span> e "
        '<span style="word-break: keep-all">'
        "palavra junta</span> fim.</p>",
    ))]))
    anywhere, mixed = book.chapters[0].blocks
    assert str(anywhere) == (
        "https://example.invalid/um/caminho/muito/comprido")
    assert emphasis_shapes(anywhere) == [(
        "EpubEmphasis",
        "https://example.invalid/um/caminho/muito/comprido",
        frozenset({"overflow-wrap-anywhere"}))]
    assert emphasis_shapes(mixed) == [
        ("EpubEmphasis", "identificadorcomprido",
         frozenset({"overflow-wrap-break-word"})),
        ("EpubEmphasis", "palavra junta",
         frozenset({"word-break-keep-all"})),
    ]
    html = _segments_html(anywhere.segments)
    assert html == (
        '<span style="overflow-wrap: anywhere">'
        "https://example.invalid/um/caminho/muito/comprido"
        "</span>")
    html = _segments_html(mixed.segments)
    assert ('<span style="overflow-wrap: break-word">'
            "identificadorcomprido</span>") in html
    assert ('<span style="word-break: keep-all">'
            "palavra junta</span>") in html


def test_stylesheet_container_links_cells_and_lists():
    book = linked(
        '<div class="urls"><p>endereço um</p></div>'
        '<p>Texto <a class="urls" href="cap1.xhtml">nota um</a> '
        'fim.</p>'
        "<ul><li class=\"cjk\">項目 um</li></ul>"
        '<table><tr><td><span class="urls">célula um</span></td>'
        "</tr></table>",
        ".urls { overflow-wrap: anywhere; }"
        ".cjk { word-break: break-all; }")
    block, linked_block, item, row = book.chapters[0].blocks
    # Stated on the container around the prose, it inherits
    # into the paragraph inside, as in a browser.
    assert emphasis_shapes(block) == [(
        "EpubEmphasis", "endereço um",
        frozenset({"overflow-wrap-anywhere"}))]
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um", frozenset({"overflow-wrap-anywhere"}))]
    assert emphasis_shapes(item) == [(
        "EpubEmphasis", "項目 um",
        frozenset({"word-break-all"}))]
    cell = row.cells[0]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in cell.segments] == [
        ("EpubEmphasis", "célula um",
         frozenset({"overflow-wrap-anywhere"}))]


def test_switching_off_and_replacing():
    book = linked(
        '<p>a <span class="anywhere">1'
        '<span class="plain">2</span>3</span> '
        'b <span class="all">4'
        '<span style="word-break: normal">5</span>6</span> '
        'c <span class="keep">'
        '<span style="word-break: break-all">7</span></span>'
        " fim.</p>",
        ".anywhere { overflow-wrap: anywhere; }"
        ".plain { overflow-wrap: normal; }"
        ".all { word-break: break-all; }"
        ".keep { word-break: keep-all; }")
    block = book.chapters[0].blocks[0]
    # A stated normal (2, 5) switches the inherited
    # breaking off; a stated break-all (7) replaces the
    # inherited keep-all.
    assert emphasis_shapes(block) == [
        ("EpubEmphasis", "1",
         frozenset({"overflow-wrap-anywhere"})),
        ("EpubEmphasis", "3",
         frozenset({"overflow-wrap-anywhere"})),
        ("EpubEmphasis", "4", frozenset({"word-break-all"})),
        ("EpubEmphasis", "6", frozenset({"word-break-all"})),
        ("EpubEmphasis", "7", frozenset({"word-break-all"})),
    ]


def test_legacy_aliases():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>a <span style="word-wrap: break-word">1</span> '
        'b <span style="word-break: break-all">'
        '<span style="word-break: break-word">2</span></span> '
        'c <span style="overflow-wrap: normal; '
        'word-break: break-word">3</span> '
        'd <span style="word-break: break-word; '
        'overflow-wrap: normal">4</span> '
        'e <span style="word-wrap: anywhere; '
        'overflow-wrap: break-word">5</span> fim.</p>',
    ))]))
    block = book.chapters[0].blocks[0]
    # ``word-wrap`` is ``overflow-wrap`` under its legacy
    # name (1, and 5 where the later modern name wins).
    # The deprecated ``word-break: break-word`` is the
    # pair a browser computes — word-break normal with
    # overflow-wrap anywhere — so it takes an inherited
    # break-all away (2), wins over an earlier stated
    # overflow-wrap (3), and loses to a later one (4).
    assert emphasis_shapes(block) == [
        ("EpubEmphasis", "1",
         frozenset({"overflow-wrap-break-word"})),
        ("EpubEmphasis", "2",
         frozenset({"overflow-wrap-anywhere"})),
        ("EpubEmphasis", "3",
         frozenset({"overflow-wrap-anywhere"})),
        ("EpubEmphasis", "5",
         frozenset({"overflow-wrap-break-word"})),
    ]


def test_cascade_and_unread_values():
    book = linked(
        '<p>a <span class="x" style="overflow-wrap: normal">1'
        '</span> b <span class="y" '
        'style="overflow-wrap: normal">2</span> '
        'c <span class="y" '
        'style="overflow-wrap: normal !important">3</span> '
        'd <span style="overflow-wrap: always">4</span> '
        'e <span style="-webkit-overflow-wrap: anywhere">5</span> '
        'f <span style="word-break: break-all; '
        'background: url(https://example.invalid/x)">6</span> '
        'g <span style="overflow-wrap: var(--wrap)">7</span> '
        'h <span style="word-break: break-all; '
        'word-break: bogus; word-break: keep-all">8</span>'
        " fim.</p>",
        ".x { overflow-wrap: anywhere; }"
        ".y { overflow-wrap: anywhere !important; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1 plain); sheet
    # !important beats a normal inline (2); inline
    # !important beats everything (3 plain); unknown,
    # vendor-prefixed, and expression values state
    # nothing (4, 5, 7 plain); the valid declaration
    # beside a hostile one counts (6); the last valid
    # declaration wins (8).
    assert emphasis_shapes(block) == [
        ("EpubEmphasis", "2",
         frozenset({"overflow-wrap-anywhere"})),
        ("EpubEmphasis", "6", frozenset({"word-break-all"})),
        ("EpubEmphasis", "8",
         frozenset({"word-break-keep-all"})),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html
    assert "var(" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.urls { overflow-wrap: anywhere; }"
            "</style></head><body>"
            '<p>Um <span class="urls">endereço um</span> e '
            '<span class="urls">a<span '
            'style="overflow-wrap: normal">b</span>c</span> fim'
            '<p>Sem fechar <span class="urls">aberta aqui'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    assert emphasis_shapes(blocks[0]) == [
        ("EpubEmphasis", "endereço um",
         frozenset({"overflow-wrap-anywhere"})),
        ("EpubEmphasis", "a",
         frozenset({"overflow-wrap-anywhere"})),
        ("EpubEmphasis", "c",
         frozenset({"overflow-wrap-anywhere"})),
    ]
    assert emphasis_shapes(blocks[1])[-1] == (
        "EpubEmphasis", "aberta aqui",
        frozenset({"overflow-wrap-anywhere"}))
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the allowlist: a hand-built run
    # can only ever produce the fixed declarations, and
    # carrying both values of a property gets the first.
    assert _emphasized_html(
        "x", frozenset({"word-break-keep-all", "evil"})) == (
        '<span style="word-break: keep-all">x</span>')
    assert _emphasized_html(
        "x", frozenset({"overflow-wrap-anywhere",
                        "overflow-wrap-break-word"})) == (
        '<span style="overflow-wrap: break-word">x</span>')
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
