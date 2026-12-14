"""EPUB CSS font emphasis: many books state italics/bold with a
class (``.italic { font-style: italic; }``) instead of ``<em>``/
``<strong>`` tags, and flattening those runs loses the meaning
the emphasis carries. The reader now reads ``font-style``/
``font-weight`` from inline styles and the chapter's stylesheets
under the same cascade as ``text-align``, reduced to the
allowlisted ``em``/``strong`` words — ``normal`` switches the
emphasis off over a tag or inheritance, while ``lighter``, an
``oblique`` angle, a variable-font weight, and every other
property state nothing, and no CSS text reaches the page. Plain
text for search is unchanged."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_inline_font_style_and_weight():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Leia <span style="font-style: italic">Dom Casmurro</span> '
        'e <span style="font-weight: bold">atenção</span> e '
        '<span style="font-style: oblique; font-weight: 700">'
        'ambos</span> fim.</p>',
    ))]))
    block = book.chapters[0].blocks[0]
    assert str(block) == "Leia Dom Casmurro e atenção e ambos fim."
    assert ("EpubEmphasis", "Dom Casmurro",
            frozenset({"em"})) in shapes(block)
    assert ("EpubEmphasis", "atenção",
            frozenset({"strong"})) in shapes(block)
    assert ("EpubEmphasis", "ambos",
            frozenset({"em", "strong"})) in shapes(block)
    html = _segments_html(block.segments)
    assert "<em>Dom Casmurro</em>" in html
    assert "<strong>atenção</strong>" in html
    assert "font-style" not in html and "font-weight" not in html


def test_stylesheet_classes_in_links_and_cells():
    book = linked(
        '<p>Texto <span class="it">título</span> e '
        '<a class="bd" href="cap1.xhtml">nota</a> fim.</p>'
        '<table><tr><td><span class="it bd">célula</span></td>'
        '</tr></table>',
        ".it { font-style: italic; }"
        ".bd { font-weight: bolder; font-family: serif; }")
    block, row = book.chapters[0].blocks
    assert ("EpubEmphasis", "título",
            frozenset({"em"})) in shapes(block)
    links = [s for s in block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota", frozenset({"strong"}))]
    cell = row.cells[0]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in cell.segments] == [
        ("EpubEmphasis", "célula", frozenset({"em", "strong"}))]


def test_normal_switches_off_over_tag_and_inheritance():
    book = linked(
        '<p>a <em style="font-style: normal">1</em>'
        ' b <strong><span class="plain">2</span>3</strong>'
        ' c <span class="it">4<span class="plain">5</span>6</span>'
        ' d <strong style="font-weight: 400">7</strong> fim.</p>',
        ".it { font-style: italic; }"
        ".plain { font-style: normal; font-weight: normal; }")
    block = book.chapters[0].blocks[0]
    # A stated normal wins over the tag and over inheritance
    # (1, 2, 5, 7 read as plain text); the surrounding emphasis
    # resumes after the span (3, 6).
    assert shapes(block) == [
        ("str", "a 1 b 2", frozenset()),
        ("EpubEmphasis", "3", frozenset({"strong"})),
        ("str", " c", frozenset()),
        ("str", " ", frozenset()),
        ("EpubEmphasis", "4", frozenset({"em"})),
        ("str", "5", frozenset()),
        ("EpubEmphasis", "6", frozenset({"em"})),
        ("str", " d 7 fim.", frozenset()),
    ]


def test_cascade_specificity_and_important():
    book = linked(
        '<p>a <span class="x">1</span> '
        'b <span class="x" style="font-style: normal">2</span>'
        ' c <span class="y" style="font-style: normal">3</span>'
        ' d <span class="y" '
        'style="font-style: normal !important">4</span>'
        ' e <span class="z">5</span> fim.</p>',
        ".x { font-style: italic; }"
        "span.x { font-weight: bold; }"
        ".y { font-style: italic !important; }"
        ".z { font-weight: 500; }")
    block = book.chapters[0].blocks[0]
    # span.x adds bold without removing the class's italic (1).
    # Inline beats the normal rule (2 keeps only the bold);
    # sheet !important beats a normal inline (3); inline
    # !important beats everything (4, plain). 500 is not a
    # weight a browser renders bold (5, plain).
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", frozenset({"em", "strong"})),
        ("EpubEmphasis", "2", frozenset({"strong"})),
        ("EpubEmphasis", "3", frozenset({"em"})),
    ]
    assert str(block).endswith("d 4 e 5 fim.")


def test_unread_values_state_nothing():
    book = linked(
        '<p>a <span class="a">1</span> b <span class="b">2</span> '
        'c <span style="font-weight: lighter">3</span> '
        'd <span style="font-style: oblique 10deg">4</span> '
        'e <span style="font-weight: 350">5</span> '
        'f <span style="font-style: italic; '
        'background: url(https://example.invalid/x)">6</span>'
        ' fim.</p>',
        ".a { font-style: italic; font-weight: bold; }"
        "div .a { font-style: normal; }"
        "@media print { .b { font-style: italic; } }"
        ".b { font-family: serif; color: rgb(255, 0, 0); }")
    block = book.chapters[0].blocks[0]
    # Only 1 (the class rule; the combinator rule is not read)
    # and 6 carry emphasis; 2-5 read as plain text.
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", frozenset({"em", "strong"})),
        ("EpubEmphasis", "6", frozenset({"em"})),
    ]
    # The valid declaration beside a hostile one still counts,
    # and nothing of the hostile text reaches the page.
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_html_fallback_font_emphasis_and_unclosed_span():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.it { font-style: italic; }</style></head>"
            "<body>"
            '<p>Um <span class="it">título</span> e '
            '<span style="font-weight: 900">forte</span> e '
            '<em><span style="font-style: normal">plano</span>'
            "</em> fim"
            '<p>Sem fechar <span class="it">aberta'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "título", frozenset({"em"})),
        ("EpubEmphasis", "forte", frozenset({"strong"})),
    ]
    # The stated normal inside <em> reads as plain text.
    assert " plano" in [text for _k, text, _e in shapes(blocks[0])]
    # The unclosed span ends with its paragraph.
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "aberta", frozenset({"em"}))
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]
