"""EPUB inserted text and sample output: ``<ins>`` (text
inserted into the work — the other half of an edit whose
``<del>`` half already reads as struck through) and ``<samp>``
(sample output from a program) flattened into plain text,
losing what each run is. They now ride the emphasis allowlist
as ``ins``/``samp``, rebuilt around escaped text in the reader;
attributes (an insertion's ``cite``/``datetime``, event
handlers) are never read."""

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import EpubEmphasis
from cypherlibrary.reader import _segments_html

from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_ins_and_samp_tags():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        "<p>Preço <del>dez</del> <ins>doze</ins>; a tela mostra "
        "<samp>pronto</samp>.</p>",
    ))]))
    block = book.chapters[0].blocks[0]
    assert str(block) == "Preço dez doze; a tela mostra pronto."
    assert ("EpubEmphasis", "dez",
            frozenset({"s"})) in shapes(block)
    assert ("EpubEmphasis", "doze",
            frozenset({"ins"})) in shapes(block)
    assert ("EpubEmphasis", "pronto",
            frozenset({"samp"})) in shapes(block)
    html = _segments_html(block.segments)
    assert "<ins>doze</ins>" in html
    assert "<samp>pronto</samp>" in html


def test_nesting_links_and_cells():
    book = extract_epub_text(make_book([
        ("c1", "cap1.xhtml", chapter(
            "Um",
            "<p><strong><ins>novo</ins></strong> e "
            '<samp><a href="cap2.xhtml">saída</a></samp> e '
            '<a href="cap2.xhtml"><ins>trecho</ins></a></p>'
            "<table><tr><td><samp>ok</samp></td></tr>"
            "</table>")),
        ("c2", "cap2.xhtml", chapter("Dois", "<p>Notas.</p>")),
    ]))
    block, row = book.chapters[0].blocks
    assert ("EpubEmphasis", "novo",
            frozenset({"strong", "ins"})) in shapes(block)
    links = [s for s in block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("saída", frozenset({"samp"})),
        ("trecho", frozenset({"ins"}))]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in row.cells[0].segments] == [
        ("EpubEmphasis", "ok", frozenset({"samp"}))]


def test_html_fallback_and_unclosed_does_not_leak():
    html = ("<html><head><title>Capítulo</title></head><body>"
            "<p>Um <ins>acréscimo</ins> e <samp>saída"
            "<p>Sem tela <ins>trecho"
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    assert ("EpubEmphasis", "acréscimo",
            frozenset({"ins"})) in shapes(blocks[0])
    assert shapes(blocks[0])[-1] == (
        "EpubEmphasis", "saída", frozenset({"samp"}))
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "trecho", frozenset({"ins"}))
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]


def test_hostile_attributes_never_rendered():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p><ins cite="https://example.invalid/segredo" '
        'datetime="2026-01-01" onmouseover="evil()">novo</ins> e '
        '<samp class="x&quot; onclick=&quot;evil()">'
        "&lt;b&gt;</samp> fim.</p>",
    ))]))
    block = book.chapters[0].blocks[0]
    assert str(block) == "novo e <b> fim."
    html = _segments_html(block.segments)
    assert "<ins>novo</ins>" in html
    assert "<samp>&lt;b&gt;</samp>" in html
    assert "cite" not in html
    assert "datetime" not in html
    assert "segredo" not in html
    assert "onmouseover" not in html
    assert "onclick" not in html


def test_reader_allowlist():
    segment = EpubEmphasis("x", {"ins", "samp", "script"})
    assert segment.emphasis == frozenset({"ins", "samp"})
    assert _segments_html([segment]) == "<samp><ins>x</ins></samp>"
    segment.emphasis = {"ins;evil"}
    assert _segments_html([segment]) == "x"
