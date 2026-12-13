"""EPUB CSS vertical-align: many books raise a footnote marker
with a class (``.fn { vertical-align: super; }``) instead of a
``<sup>`` tag, and flattening it onto the line reads as a number
in the sentence. The reader now reads ``vertical-align`` from
inline styles and the chapter's stylesheets under the same
cascade as ``text-align``, reduced to the allowlisted positions
``sup``/``sub``/``baseline`` — lengths, percentages, table-cell
values, and every other property state nothing, and no CSS text
reaches the page. Plain text for search is unchanged."""

from cypherlibrary import Identity, Node, extract_epub_text
from cypherlibrary.reader import Reader, _segments_html

from tests.test_epub_stylesheet_alignment import CSS_ITEM, linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_inline_vertical_align_super_and_sub():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Nota<span style="vertical-align: super">1</span> e '
        'H<span style="vertical-align:sub">2</span>O fim.</p>',
    ))]))
    block = book.chapters[0].blocks[0]
    assert str(block) == "Nota1 e H2O fim."
    assert ("EpubEmphasis", "1", frozenset({"sup"})) in shapes(block)
    assert ("EpubEmphasis", "2", frozenset({"sub"})) in shapes(block)
    html = _segments_html(block.segments)
    assert "<sup>1</sup>" in html and "<sub>2</sub>" in html
    assert "vertical-align" not in html


def test_stylesheet_class_raises_footnote_marker():
    book = linked(
        '<p>Texto<span class="fn">1</span> e '
        '<a class="fn" href="cap1.xhtml">2</a> fim.</p>',
        ".fn { vertical-align: super; font-size: 70%; }")
    block = book.chapters[0].blocks[0]
    # The class's relative font-size rides along as ``small``
    # beside the raised position.
    assert ("EpubEmphasis", "1",
            frozenset({"sup", "small"})) in shapes(block)
    links = [s for s in block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("2", frozenset({"sup", "small"}))]


def test_cascade_specificity_and_important():
    book = linked(
        '<p>a<span class="x">1</span>'
        'b<span class="x" style="vertical-align: sub">2</span>'
        'c<span class="y" style="vertical-align: sub">3</span>'
        'd<span class="y" '
        'style="vertical-align: sub !important">4</span></p>',
        ".x { vertical-align: super; }"
        "span.x { vertical-align: baseline; }"
        ".y { vertical-align: super !important; }")
    block = book.chapters[0].blocks[0]
    # span.x (element+class) beats .x: 1 sits on the line.
    assert ("EpubEmphasis", "1", frozenset({"sup"})) \
        not in shapes(block)
    # Inline beats the normal rule; sheet !important beats a
    # normal inline; inline !important beats everything.
    assert ("EpubEmphasis", "2", frozenset({"sub"})) in shapes(block)
    assert ("EpubEmphasis", "3", frozenset({"sup"})) in shapes(block)
    assert ("EpubEmphasis", "4", frozenset({"sub"})) in shapes(block)


def test_baseline_and_opposite_position_win_over_tags():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>a<sup style="vertical-align: baseline">1</sup>'
        'b<sub><span style="vertical-align: super">2</span></sub>'
        'c<em class="fn">3</em> fim.</p>',
    ))]))
    # No stylesheet here, so the class on <em> states nothing;
    # baseline puts the marker back on the line and a stated
    # super inside <sub> is raised, not both.
    block = book.chapters[0].blocks[0]
    assert ("EpubEmphasis", "1", frozenset({"sup"})) \
        not in shapes(block)
    assert ("EpubEmphasis", "2", frozenset({"sup"})) in shapes(block)
    assert ("EpubEmphasis", "3", frozenset({"em"})) in shapes(block)


def test_vertical_align_in_table_cells():
    book = linked(
        '<table><tr><th>Fórmula</th>'
        '<td>CO<span class="baixa">2</span> e '
        'm<span style="vertical-align: super">3</span></td>'
        "</tr></table>",
        ".baixa { vertical-align: sub; }")
    row = book.chapters[0].blocks[0]
    cell_shapes = [
        (type(s).__name__, getattr(s, "text", s),
         getattr(s, "emphasis", frozenset()))
        for s in row.cells[1].segments]
    assert ("EpubEmphasis", "2", frozenset({"sub"})) in cell_shapes
    assert ("EpubEmphasis", "3", frozenset({"sup"})) in cell_shapes


def test_hostile_or_unread_values_state_nothing():
    book = linked(
        '<p>a<span class="a">1</span>b<span class="b">2</span>'
        'c<span style="vertical-align: 10px">3</span>'
        'd<span style="vertical-align: super; '
        'background: url(https://example.invalid/x)">4</span></p>',
        ".a { vertical-align: top; }"
        ".b { vertical-align: 50%; }"
        "div .a { vertical-align: super; }"
        "@media print { .b { vertical-align: super; } }")
    block = book.chapters[0].blocks[0]
    for digit in "123":
        assert ("EpubEmphasis", digit, frozenset({"sup"})) \
            not in shapes(block)
        assert ("EpubEmphasis", digit, frozenset({"sub"})) \
            not in shapes(block)
    # The valid declaration beside a hostile one still counts,
    # and nothing of the hostile text reaches the page.
    assert ("EpubEmphasis", "4", frozenset({"sup"})) in shapes(block)
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_html_fallback_vertical_align_and_unclosed_span():
    html = (
        "<html><head><title>Capítulo</title>"
        '<link rel="stylesheet" href="style.css"></head><body>'
        '<p>Nota<span class="fn">1</span> e '
        'H<span style="vertical-align: sub">2</span>O'
        '<p>Aberta<span class="fn">3'
        "<p>Também sem"
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", html)], manifest_extra=CSS_ITEM,
        files_extra={"OEBPS/style.css":
                     ".fn { vertical-align: super; }"}))
    blocks = book.chapters[0].blocks
    assert ("EpubEmphasis", "1", frozenset({"sup"})) \
        in shapes(blocks[0])
    assert ("EpubEmphasis", "2", frozenset({"sub"})) \
        in shapes(blocks[0])
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "3", frozenset({"sup"}))
    # The unclosed span ends with its paragraph.
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]


def test_reader_renders_vertical_align_from_allowlist_only():
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml"><head>'
        '<title>Capítulo</title><link rel="stylesheet" '
        'href="style.css"/></head><body>'
        '<p>Nota<span class="fn" onclick="evil()">1</span> '
        "fim.</p></body></html>")
    node = Node(name="vertical-align-shelf")
    record = node.add_work(
        make_book([("c1", "cap1.xhtml", xhtml)],
                  manifest_extra=CSS_ITEM,
                  files_extra={"OEBPS/style.css":
                               ".fn { vertical-align: super; }"}),
        Identity.generate(), title="Livro", format="epub",
        license="public domain")
    page = Reader(node).read_page(record.work_id).decode()
    assert "<sup>1</sup>" in page
    # The book's own declaration/class never reaches the page
    # (the reader's own stylesheet legitimately says
    # vertical-align:top for table headers).
    assert "vertical-align: super" not in page
    assert 'class="fn"' not in page
    assert "evil" not in page and "onclick" not in page
