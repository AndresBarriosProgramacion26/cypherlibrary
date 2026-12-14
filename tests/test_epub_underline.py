"""EPUB underline and overline: ``<u>`` (a name or term set
apart in the book) and CSS ``text-decoration: underline`` /
``overline`` flattened into plain text, losing the lines the
book drew. They now ride the emphasis allowlist as ``u`` /
``overline``, alone or combined with the strike in any order,
rebuilt around escaped text in the reader; a stated line adds
to an inherited one, ``none`` switches all three off, the
``text-decoration-line`` longhand wins over the shorthand, and
blink and a functional colour in the shorthand state
nothing.
Plain text for search is unchanged."""

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import EpubEmphasis
from cypherlibrary.reader import _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_u_tag_and_inline_decorations():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        "<p>Nome <u>Capitu</u> e "
        '<span style="text-decoration: underline">termo</span> e '
        '<span style="text-decoration: overline">título</span> e '
        '<span style="text-decoration: overline underline '
        'line-through">tudo</span> fim.</p>',
    ))]))
    block = book.chapters[0].blocks[0]
    assert str(block) == "Nome Capitu e termo e título e tudo fim."
    assert ("EpubEmphasis", "Capitu",
            frozenset({"u"})) in shapes(block)
    assert ("EpubEmphasis", "termo",
            frozenset({"u"})) in shapes(block)
    assert ("EpubEmphasis", "título",
            frozenset({"overline"})) in shapes(block)
    assert ("EpubEmphasis", "tudo",
            frozenset({"u", "overline", "s"})) in shapes(block)
    html = _segments_html(block.segments)
    assert "<u>Capitu</u>" in html
    assert ('<span style="text-decoration: overline">'
            "título</span>") in html
    assert "text-decoration: underline" not in html


def test_stylesheet_longhand_links_and_cells():
    book = linked(
        '<p>Texto <span class="un">nome</span> e '
        '<span class="ov">regra</span> e '
        '<a class="un" href="cap1.xhtml">nota</a> fim.</p>'
        '<table><tr><td><u>célula</u></td></tr></table>',
        ".un { text-decoration-line: underline; "
        "text-decoration: line-through; }"
        ".ov { text-decoration: overline; }")
    block, row = book.chapters[0].blocks
    assert ("EpubEmphasis", "nome",
            frozenset({"u"})) in shapes(block)
    assert ("EpubEmphasis", "regra",
            frozenset({"overline"})) in shapes(block)
    links = [s for s in block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota", frozenset({"u"}))]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in row.cells[0].segments] == [
        ("EpubEmphasis", "célula", frozenset({"u"}))]


def test_stated_line_adds_and_none_switches_all_off():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p><s>antes <span style="text-decoration: underline">'
        "ambos</span> depois</s> e "
        '<u>nome <span style="text-decoration: none">limpo</span>'
        "</u> fim.</p>",
    ))]))
    block = book.chapters[0].blocks[0]
    assert ("EpubEmphasis", "ambos",
            frozenset({"s", "u"})) in shapes(block)
    assert ("str", " limpo fim.", frozenset()) in shapes(block)


def test_unread_values_state_nothing():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p><span style="text-decoration: underline dotted rgb(255,0,0)">'
        "pontilhado</span> e "
        '<span style="text-decoration: blink">pisca</span> e '
        '<span style="text-decoration: underline underline">'
        "dobrado</span> fim.</p>",
    ))]))
    block = book.chapters[0].blocks[0]
    assert shapes(block) == [(
        "str", "pontilhado e pisca e dobrado fim.", frozenset())]
    html = _segments_html(block.segments)
    assert "dotted" not in html and "rgb(" not in html


def test_html_fallback_and_hostile_attributes():
    html_doc = ("<html><head><title>Capítulo</title></head><body>"
                '<p>Um <u onclick="evil()">nome</u> e '
                '<span style="text-decoration: overline">regra'
                "<p>Sem linha"
                "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html_doc)]))
    blocks = book.chapters[0].blocks
    assert ("EpubEmphasis", "nome",
            frozenset({"u"})) in shapes(blocks[0])
    assert shapes(blocks[0])[-1] == (
        "EpubEmphasis", "regra", frozenset({"overline"}))
    assert shapes(blocks[1]) == [("str", "Sem linha", frozenset())]
    assert "onclick" not in _segments_html(blocks[0].segments)


def test_reader_allowlist():
    segment = EpubEmphasis("x", {"u", "overline", "script"})
    assert segment.emphasis == frozenset({"u", "overline"})
    assert _segments_html([segment]) == (
        '<span style="text-decoration: overline"><u>x</u></span>')
    segment.emphasis = {"u;evil"}
    assert _segments_html([segment]) == "x"
