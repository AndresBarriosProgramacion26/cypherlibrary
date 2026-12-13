"""EPUB inline terms: ``<abbr>`` (an abbreviation), ``<dfn>``
(the term being defined), ``<cite>`` (a cited work's title),
``<kbd>`` (a key to press exactly), and ``<var>`` (a variable)
flattened into plain text, losing what each run is — what a
screen reader announces. They now ride the emphasis allowlist
as ``abbr``/``dfn``/``cite``/``kbd``/``var``, rebuilt around
escaped text in the reader; attributes (an abbreviation's
``title`` expansion, event handlers) are never read."""

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import EpubEmphasis
from cypherlibrary.reader import _segments_html

from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_inline_term_tags():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        "<p>A <abbr>ONU</abbr> define <dfn>prateleira</dfn> em "
        "<cite>Notas</cite>; aperte <kbd>Ctrl</kbd> e some "
        "<var>x</var>.</p>",
    ))]))
    block = book.chapters[0].blocks[0]
    assert str(block) == ("A ONU define prateleira em Notas; "
                          "aperte Ctrl e some x.")
    for text, kind in [("ONU", "abbr"), ("prateleira", "dfn"),
                       ("Notas", "cite"), ("Ctrl", "kbd"),
                       ("x", "var")]:
        assert ("EpubEmphasis", text,
                frozenset({kind})) in shapes(block)
    html = _segments_html(block.segments)
    for text, kind in [("ONU", "abbr"), ("prateleira", "dfn"),
                       ("Notas", "cite"), ("Ctrl", "kbd"),
                       ("x", "var")]:
        assert f"<{kind}>{text}</{kind}>" in html


def test_nesting_links_and_cells():
    book = extract_epub_text(make_book([
        ("c1", "cap1.xhtml", chapter(
            "Um",
            "<p><strong><kbd>Enter</kbd></strong> e "
            '<abbr><a href="cap2.xhtml">SIGLA</a></abbr> e '
            '<a href="cap2.xhtml"><cite>Obra</cite></a></p>'
            "<table><tr><td><var>y</var></td></tr>"
            "</table>")),
        ("c2", "cap2.xhtml", chapter("Dois", "<p>Notas.</p>")),
    ]))
    block, row = book.chapters[0].blocks
    assert ("EpubEmphasis", "Enter",
            frozenset({"strong", "kbd"})) in shapes(block)
    links = [s for s in block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("SIGLA", frozenset({"abbr"})),
        ("Obra", frozenset({"cite"}))]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in row.cells[0].segments] == [
        ("EpubEmphasis", "y", frozenset({"var"}))]


def test_html_fallback_and_unclosed_does_not_leak():
    html = ("<html><head><title>Capítulo</title></head><body>"
            "<p>Um <dfn>termo</dfn> e <kbd>Esc"
            "<p>Sem tecla <cite>Obra"
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    assert ("EpubEmphasis", "termo",
            frozenset({"dfn"})) in shapes(blocks[0])
    assert shapes(blocks[0])[-1] == (
        "EpubEmphasis", "Esc", frozenset({"kbd"}))
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "Obra", frozenset({"cite"}))
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]


def test_hostile_attributes_never_rendered():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p><abbr title="expansão secreta" '
        'onmouseover="evil()">SIGLA</abbr> e '
        '<kbd class="x&quot; onclick=&quot;evil()">'
        "&lt;b&gt;</kbd> fim.</p>",
    ))]))
    block = book.chapters[0].blocks[0]
    assert str(block) == "SIGLA e <b> fim."
    html = _segments_html(block.segments)
    assert "<abbr>SIGLA</abbr>" in html
    assert "<kbd>&lt;b&gt;</kbd>" in html
    assert "title" not in html
    assert "secreta" not in html
    assert "onmouseover" not in html
    assert "onclick" not in html


def test_reader_allowlist():
    segment = EpubEmphasis(
        "x", {"abbr", "dfn", "cite", "kbd", "var", "script"})
    assert segment.emphasis == frozenset(
        {"abbr", "dfn", "cite", "kbd", "var"})
    assert _segments_html([segment]) == (
        "<var><kbd><cite><dfn><abbr>x</abbr></dfn></cite>"
        "</kbd></var>")
    segment.emphasis = {"abbr;evil"}
    assert _segments_html([segment]) == "x"
