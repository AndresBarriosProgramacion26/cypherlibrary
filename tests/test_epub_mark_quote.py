"""EPUB highlighted and quoted text: ``<mark>`` (highlighted/
relevant text) and ``<q>`` (an inline quotation) flattened into
plain text. They now ride the emphasis allowlist as ``mark``/
``q``, rebuilt around escaped text in the reader; attributes
(a ``cite`` source, event handlers) are never read. The browser
shows quotation marks around ``<q>`` itself, so the extracted
plain text for search gains no quote characters."""

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import EpubEmphasis
from cypherlibrary.reader import _STYLE, _segments_html

from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_mark_and_quote_tags():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        "<p>Veja <mark>este trecho</mark>, ele disse "
        "<q>volto já</q> e saiu.</p>",
    ))]))
    block = book.chapters[0].blocks[0]
    # Plain text unchanged: no quotation marks are invented.
    assert str(block) == "Veja este trecho, ele disse volto já e saiu."
    assert ("EpubEmphasis", "este trecho",
            frozenset({"mark"})) in shapes(block)
    assert ("EpubEmphasis", "volto já",
            frozenset({"q"})) in shapes(block)
    html = _segments_html(block.segments)
    assert "<mark>este trecho</mark>" in html
    assert "<q>volto já</q>" in html


def test_nesting_links_and_cells():
    book = extract_epub_text(make_book([
        ("c1", "cap1.xhtml", chapter(
            "Um",
            "<p><strong><mark>alerta</mark></strong> e "
            '<mark><a href="cap2.xhtml">grifado</a></mark> e '
            '<a href="cap2.xhtml"><q>citado</q></a></p>'
            "<table><tr><td><q>na célula</q></td></tr>"
            "</table>")),
        ("c2", "cap2.xhtml", chapter("Dois", "<p>Notas.</p>")),
    ]))
    block, row = book.chapters[0].blocks
    assert ("EpubEmphasis", "alerta",
            frozenset({"strong", "mark"})) in shapes(block)
    links = [s for s in block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("grifado", frozenset({"mark"})),
        ("citado", frozenset({"q"}))]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in row.cells[0].segments] == [
        ("EpubEmphasis", "na célula", frozenset({"q"}))]


def test_html_fallback_and_unclosed_does_not_leak():
    html = ("<html><head><title>Capítulo</title></head><body>"
            "<p>Um <q>disse ela</q> e <mark>grifo"
            "<p>Sem grifo <q>citação"
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    assert ("EpubEmphasis", "disse ela",
            frozenset({"q"})) in shapes(blocks[0])
    assert shapes(blocks[0])[-1] == (
        "EpubEmphasis", "grifo", frozenset({"mark"}))
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "citação", frozenset({"q"}))
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]


def test_hostile_attributes_never_rendered():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p><q cite="https://example.invalid/fonte" '
        'onmouseover="evil()">palavras</q> e '
        '<mark class="x&quot; onclick=&quot;evil()">'
        "&lt;b&gt;</mark> fim.</p>",
    ))]))
    block = book.chapters[0].blocks[0]
    assert str(block) == "palavras e <b> fim."
    html = _segments_html(block.segments)
    assert "<q>palavras</q>" in html
    assert "<mark>&lt;b&gt;</mark>" in html
    assert "cite" not in html
    assert "example.invalid" not in html
    assert "onmouseover" not in html
    assert "onclick" not in html


def test_reader_allowlist_and_mark_style():
    segment = EpubEmphasis("x", {"mark", "q", "script"})
    assert segment.emphasis == frozenset({"mark", "q"})
    assert _segments_html([segment]) == "<q><mark>x</mark></q>"
    segment.emphasis = {"mark;evil"}
    assert _segments_html([segment]) == "x"
    # The highlight is styled to stay visible and readable on the
    # reader's light background, keeping the inherited text color.
    assert "mark{" in _STYLE
    assert "color:inherit" in _STYLE
