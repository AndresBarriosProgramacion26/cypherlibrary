"""EPUB CSS font-family: a typewriter letter or terminal
transcript set monospaced by class (``.typewriter {
font-family: "My Typewriter", monospace; }``) flattened into
the surrounding text. The reader now reads a stated CSS
``font-family`` from inline styles and the chapter's
stylesheets under the same cascade as ``text-align``,
reduced to the allowlisted ``mono`` word when the first
generic family in the list is ``monospace``/``ui-monospace``
— only the generic word is read, never a named family, so
no font name from the book reaches the page. A stated
family whose first generic is another kind (or ``initial``)
switches monospace off over inheritance and over a
``<code>``/``<kbd>``/``<samp>`` tag; a named family alone, a
quoted ``"monospace"``, and the ``font`` shorthand are not
read."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_inline_monospace_shown_not_kept():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Carta: <span style="font-family: monospace">'
        "querida ana</span> e "
        '<span style="font-family: \'My Typewriter\', '
        'ui-monospace">transcrição um</span> fim.</p>',
    ))]))
    block = book.chapters[0].blocks[0]
    assert str(block) == (
        "Carta: querida ana e transcrição um fim.")
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "querida ana", frozenset({"mono"})),
        ("EpubEmphasis", "transcrição um", frozenset({"mono"})),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="font-family: monospace">'
            "querida ana</span>") in html
    # The book's named fonts never reach the page.
    assert "Typewriter" not in html


def test_stylesheet_monospace_links_and_cells():
    book = linked(
        '<p class="typewriter">carta um</p>'
        '<p>Texto <a class="term" href="cap1.xhtml">saída um</a> '
        "fim.</p>"
        '<table><tr><td><span class="typewriter">célula um'
        "</span></td></tr></table>",
        '.typewriter { font-family: "My Typewriter", monospace; }'
        ".term { font-family: monospace; }")
    heading, block, row = book.chapters[0].blocks
    assert ("EpubEmphasis", "carta um",
            frozenset({"mono"})) in shapes(heading)
    links = [s for s in block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("saída um", frozenset({"mono"}))]
    cell = row.cells[0]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in cell.segments] == [
        ("EpubEmphasis", "célula um", frozenset({"mono"}))]


def test_other_family_switches_monospace_off():
    book = linked(
        '<p>a <span class="typewriter">1'
        '<span class="plain">2</span>3</span> b '
        '<code>4<span style="font-family: serif">5</span>6'
        "</code> c "
        '<span class="typewriter">'
        '<span style="font-family: initial">7</span></span> '
        'd <kbd style="font-family: sans-serif">8</kbd> fim.</p>',
        ".typewriter { font-family: monospace; }"
        ".plain { font-family: My Serif, serif; }")
    block = book.chapters[0].blocks[0]
    # A stated serif family returns words to the surrounding
    # text (2, and 7 by ``initial``), the words after return
    # to monospace (3); it also wins over the ``<code>`` tag
    # (5 plain, 4 and 6 code) and the ``<kbd>`` tag (8).
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", frozenset({"mono"})),
        ("EpubEmphasis", "3", frozenset({"mono"})),
        ("EpubEmphasis", "4", frozenset({"code"})),
        ("EpubEmphasis", "6", frozenset({"code"})),
    ]


def test_cascade_and_unread_values():
    book = linked(
        '<p>a <span class="x" style="font-family: serif">1'
        '</span> b <span class="y" '
        'style="font-family: serif">2</span> '
        'c <span class="y" '
        'style="font-family: serif !important">3</span> '
        'd <span style="font-family: \'My Typewriter\'">4</span> '
        'e <span style="font-family: \'monospace\'">5</span> '
        'f <span style="font-family: My Serif, serif, '
        'monospace">6</span> '
        'g <span style="font-family: inherit">7</span> '
        'h <span style="font-family: monospace; '
        'background: url(https://example.invalid/x)">8</span> '
        'i <span style="font: 1em monospace">9</span> fim.</p>',
        ".x { font-family: monospace; }"
        ".y { font-family: monospace !important; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1 plain); sheet
    # !important beats a normal inline (2); inline
    # !important beats everything (3 plain); a named family
    # alone (4), a quoted "monospace" (5 — a named family,
    # not the generic), a stack whose first generic is serif
    # with monospace trailing (6), and ``inherit`` (7) state
    # nothing here; the valid declaration beside a hostile
    # one counts (8); the font shorthand is not read (9).
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "2", frozenset({"mono"})),
        ("EpubEmphasis", "8", frozenset({"mono"})),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html
    assert "My Serif" not in html and "Typewriter" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.typewriter { font-family: monospace; }"
            ".plain { font-family: serif; }"
            "</style></head><body>"
            '<p>Carta <span class="typewriter">um</span> e '
            '<span class="typewriter">a<span class="plain">b'
            "</span>c</span> fim"
            '<p>Sem fechar <span class="typewriter">aberta aqui'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "um", frozenset({"mono"})),
        ("EpubEmphasis", "a", frozenset({"mono"})),
        ("EpubEmphasis", "c", frozenset({"mono"})),
    ]
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "aberta aqui", frozenset({"mono"}))
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the allowlist: a hand-built run can
    # only ever produce the one fixed monospace showing.
    assert _emphasized_html(
        "x", frozenset({"mono", "evil"})) == (
        '<span style="font-family: monospace">x</span>')
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
