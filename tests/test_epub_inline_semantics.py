"""EPUB inline semantics: ``<code>`` (a command to copy exactly),
``<small>`` (fine print), and ``<s>``/``<del>``/``<strike>``
(struck-through text — a crossed-out price is not the price)
flattened into plain text, as did CSS ``text-decoration:
line-through`` stated by a class. They now ride the emphasis
allowlist as ``code``/``small``/``s``; ``text-decoration: none``
switches the strikethrough off over a tag or inheritance, while
underline/overline and every other property state nothing, and
no CSS or attribute text reaches the page. Plain text for
search is unchanged."""

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import EpubEmphasis
from cypherlibrary.reader import _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_code_small_and_struck_tags():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        "<p>Rode <code>sync --all</code>, de <s>R$ 90</s> por "
        "R$ 60 <small>(só hoje)</small> e <del>removido</del> "
        "<strike>velho</strike> fim.</p>",
    ))]))
    block = book.chapters[0].blocks[0]
    assert str(block) == (
        "Rode sync --all, de R$ 90 por R$ 60 (só hoje) e "
        "removido velho fim.")
    assert ("EpubEmphasis", "sync --all",
            frozenset({"code"})) in shapes(block)
    assert ("EpubEmphasis", "R$ 90",
            frozenset({"s"})) in shapes(block)
    assert ("EpubEmphasis", "(só hoje)",
            frozenset({"small"})) in shapes(block)
    assert ("EpubEmphasis", "removido",
            frozenset({"s"})) in shapes(block)
    assert ("EpubEmphasis", "velho",
            frozenset({"s"})) in shapes(block)
    html = _segments_html(block.segments)
    assert "<code>sync --all</code>" in html
    assert "<s>R$ 90</s>" in html
    assert "<small>(só hoje)</small>" in html


def test_nesting_links_and_cells():
    book = extract_epub_text(make_book([
        ("c1", "cap1.xhtml", chapter(
            "Um",
            '<p><strong><code>ls</code></strong> e '
            '<a href="cap2.xhtml"><s>nota</s></a></p>'
            "<table><tr><td><small>miúdo</small></td></tr>"
            "</table>")),
        ("c2", "cap2.xhtml", chapter("Dois", "<p>Notas.</p>")),
    ]))
    block, row = book.chapters[0].blocks
    assert ("EpubEmphasis", "ls",
            frozenset({"strong", "code"})) in shapes(block)
    links = [s for s in block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota", frozenset({"s"}))]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in row.cells[0].segments] == [
        ("EpubEmphasis", "miúdo", frozenset({"small"}))]


def test_css_line_through_inline_and_stylesheet():
    book = linked(
        '<p>a <span style="text-decoration: line-through">1</span>'
        ' b <span class="gone">2</span>'
        ' c <span class="gone2">3</span>'
        ' d <span style="text-decoration: underline">4</span>'
        ' e <span style="text-decoration: overline">5</span>'
        " fim.</p>",
        ".gone { text-decoration: line-through; }"
        ".gone2 { text-decoration-line: underline line-through; }")
    block = book.chapters[0].blocks[0]
    assert ("EpubEmphasis", "1", frozenset({"s"})) in shapes(block)
    assert ("EpubEmphasis", "2", frozenset({"s"})) in shapes(block)
    assert ("EpubEmphasis", "3", frozenset({"s"})) in shapes(block)
    # Underline/overline alone state nothing this reader renders.
    assert "4" in str(block) and "5" in str(block)
    assert not [shape for shape in shapes(block)
                if shape[1] in ("4", "5")
                and shape[0] == "EpubEmphasis"]
    html = _segments_html(block.segments)
    assert "text-decoration" not in html


def test_none_switches_off_and_longhand_wins():
    book = linked(
        '<p>a <s style="text-decoration: none">1</s>'
        ' b <span class="gone">2<span class="plain">3</span>4</span>'
        ' c <span style="text-decoration: none; '
        'text-decoration-line: line-through">5</span> fim.</p>',
        ".gone { text-decoration: line-through; }"
        ".plain { text-decoration: none; }")
    block = book.chapters[0].blocks[0]
    assert ("EpubEmphasis", "2", frozenset({"s"})) in shapes(block)
    assert ("EpubEmphasis", "4", frozenset({"s"})) in shapes(block)
    assert ("EpubEmphasis", "5", frozenset({"s"})) in shapes(block)
    assert not [shape for shape in shapes(block)
                if shape[1] in ("1", "3")
                and shape[0] == "EpubEmphasis"]


def test_html_fallback_and_unclosed_does_not_leak():
    html = ("<html><head><title>Capítulo</title></head><body>"
            "<p>Um <code>ls -la</code> e <s>velho"
            "<p>Sem tachado <small>miúdo"
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    assert ("EpubEmphasis", "ls -la",
            frozenset({"code"})) in shapes(blocks[0])
    assert shapes(blocks[0])[-1] == (
        "EpubEmphasis", "velho", frozenset({"s"}))
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "miúdo", frozenset({"small"}))
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]


def test_reader_allowlist_and_hostile_attributes():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p><code class="x&quot; onclick=&quot;evil()">&lt;b&gt;'
        "</code> fim.</p>",
    ))]))
    html = _segments_html(book.chapters[0].blocks[0].segments)
    assert "<code>&lt;b&gt;</code>" in html
    assert "onclick" not in html
    segment = EpubEmphasis("x", {"code", "script"})
    assert segment.emphasis == frozenset({"code"})
    segment.emphasis = {"s;evil"}
    assert _segments_html([segment]) == "x"
