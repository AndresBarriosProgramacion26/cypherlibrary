"""EPUB ruby annotations: ``<ruby>``/``<rt>`` keep base and
annotation apart — furigana or pinyin flattened onto the line
runs into the word it annotates, so neither reader nor search
can tell which is which. Extraction coalesces consecutive ruby
runs into an ``EpubRuby`` group of base/annotation parts
(``<rb>`` is base, ``<rtc>`` groups annotations, the ``<rp>``
fallback parentheses are never read), the plain text states
``base(annotation)`` so full-text search agrees with what the
reader shows, and the reader rebuilds a bare ``<ruby>``/``<rt>``
around the escaped parts — no attribute or style from the book
is read, and the browser sets the annotation over the base at
its own default position. Emphasis and vetted internal links
inside or around the base or the annotation survive, hidden
ruby/annotation stays hidden, a stray ``<rt>`` reads as an
annotation with no base rather than crashing, and XHTML and
the HTML fallback read it the same way (sloppy HTML closing a
base/annotation by implication, an unclosed ruby ending with
its block)."""

from cypherlibrary import Identity, Node, extract_epub_text
from cypherlibrary.epub_text import EpubEmphasis, EpubLink, EpubRuby
from cypherlibrary.reader import Reader, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def shapes(block):
    return [
        (type(segment).__name__,
         [(role, getattr(part, "text", part),
           getattr(part, "emphasis", frozenset()))
          for role, part in segment.parts]
         if isinstance(segment, EpubRuby) else segment)
        for segment in block.segments
    ]


def test_ruby_pairs_plain_text_and_reader():
    book = extract_epub_text(make_book([(
        "c1", "cap1.xhtml", chapter(
            "Capítulo",
            "<p>antes <ruby>漢<rp>(</rp><rt>kan</rt><rp>)</rp>"
            "字<rt>ji</rt></ruby> depois</p>"))]))
    block = book.chapters[0].blocks[0]
    # The annotation states itself in parentheses in the plain
    # text (and so in search); the book's own <rp> fallback
    # parentheses are not doubled.
    assert str(block) == "antes 漢(kan)字(ji) depois"
    assert book.chapters[0].paragraphs == [str(block)]
    assert shapes(block) == [
        ("str", "antes"),
        ("str", " "),
        ("EpubRuby", [("base", "漢", frozenset()),
                      ("annotation", "kan", frozenset()),
                      ("base", "字", frozenset()),
                      ("annotation", "ji", frozenset())]),
        ("str", " depois"),
    ]
    # The reader shows the annotation over the base instead:
    # no parentheses, no <rp>.
    assert _segments_html(block.segments) == (
        "antes <ruby>漢<rt>kan</rt>字<rt>ji</rt></ruby> depois")


def test_rb_rtc_formatting_whitespace_and_authored_spaces():
    # <rb> is base, <rtc> groups its <rt> as annotation, and
    # the newline/indent a pretty-printed chapter puts between
    # base and annotation separates nothing.
    found = blocks(
        "<p><ruby>\n  <rb>base</rb>\n"
        "  <rtc><rt>note</rt></rtc>\n</ruby></p>")
    assert str(found[0]) == "base(note)"
    assert _segments_html(found[0].segments) == (
        "<ruby>base<rt>note</rt></ruby>")
    # An authored space inside the group still separates: a
    # multi-word base, then a second annotated word.
    found = blocks(
        "<p><ruby>hello <em>world</em><rt>h</rt>"
        " again<rt>a</rt></ruby></p>")
    assert str(found[0]) == "hello world(h) again(a)"
    assert _segments_html(found[0].segments) == (
        "<ruby>hello<em> world</em><rt>h</rt>"
        " again<rt>a</rt></ruby>")
    # Two groups a space apart stay two groups.
    found = blocks(
        "<p><ruby>漢<rt>kan</rt></ruby> "
        "<ruby>字<rt>ji</rt></ruby></p>")
    assert str(found[0]) == "漢(kan) 字(ji)"
    assert _segments_html(found[0].segments) == (
        "<ruby>漢<rt>kan</rt></ruby> "
        "<ruby>字<rt>ji</rt></ruby>")


def test_emphasis_and_links_inside_and_around_ruby():
    book = extract_epub_text(make_book([
        ("c1", "cap1.xhtml", chapter(
            "Um",
            '<p><a href="cap2.xhtml"><ruby>漢<rt>kan</rt>'
            "</ruby></a> "
            '<ruby><em>字</em><rt>j<em>i</em></rt></ruby> '
            '<ruby><a href="cap2.xhtml">語</a>'
            '<rt><a href="https://example.invalid/">go</a>'
            "</rt></ruby></p>")),
        ("c2", "cap2.xhtml", chapter("Dois", "<p>Notas.</p>")),
    ]))
    block = book.chapters[0].blocks[0]
    assert str(block) == "漢(kan) 字(ji) 語(go)"
    # A link around the whole group is a link part on each
    # side, vetted like any other; the external link inside an
    # annotation keeps its words and loses its click, its
    # address never kept.
    links = [part for segment in block.segments
             if isinstance(segment, EpubRuby)
             for _role, part in segment.parts
             if isinstance(part, EpubLink)]
    assert [(link.text, link.chapter, link.href)
            for link in links] == [
        ("漢", 1, ""), ("kan", 1, ""), ("語", 1, ""),
        ("go", None, "")]
    html = _segments_html(block.segments)
    assert html == (
        '<ruby><a href="#chapter-1">漢</a>'
        '<rt><a href="#chapter-1">kan</a></rt></ruby> '
        "<ruby><em>字</em><rt>j<em>i</em></rt></ruby> "
        '<ruby><a href="#chapter-1">語</a><rt>go</rt></ruby>')
    assert "example.invalid" not in html


def test_ruby_in_table_cells():
    found = blocks(
        "<table><tr><th>Palavra</th>"
        "<td><ruby>漢<rt>kan</rt></ruby> e "
        "<ruby>字<rt>ji</rt></ruby></td></tr></table>")
    row = found[0]
    assert str(row) == "Palavra | 漢(kan) e 字(ji)"
    assert row.cells[1].text == "漢(kan) e 字(ji)"
    assert _segments_html(row.cells[1].segments) == (
        "<ruby>漢<rt>kan</rt></ruby> e "
        "<ruby>字<rt>ji</rt></ruby>")


def test_hidden_ruby_and_annotation_stay_hidden():
    found = blocks(
        "<p>a <ruby style=\"display:none\">漢<rt>kan</rt></ruby>"
        " b <ruby>字<rt style=\"display:none\">ji</rt></ruby>"
        " c <ruby>語<rt style=\"visibility:hidden\">go</rt>"
        "</ruby>"
        " d <ruby hidden=\"hidden\">読<rt>doku</rt></ruby>"
        " e <ruby>書<rt style=\"opacity: 0\">sho</rt></ruby>"
        " f</p>")
    assert str(found[0]) == "a b 字 c 語 d e 書 f"
    assert "kan" not in str(found[0])
    # Stylesheet rules hide it the same way.
    book = linked(
        '<p>a <ruby class="gone">漢<rt>kan</rt></ruby> b '
        '<ruby>字<rt class="invis">ji</rt></ruby> c</p>',
        ".gone { display: none; }"
        ".invis { visibility: hidden; }")
    assert str(book.chapters[0].blocks[0]) == "a b 字 c"
    # Skipped markup states nothing.
    found = blocks(
        "<p>a</p><nav><ruby>漢<rt>kan</rt></ruby></nav><p>b</p>")
    assert [str(block) for block in found] == ["a", "b"]


def test_stray_rt_and_rb_do_not_crash_or_flatten():
    found = blocks(
        "<p>solto <rt>note</rt> e <rb>base</rb> fim</p>")
    assert str(found[0]) == "solto (note) e base fim"
    assert _segments_html(found[0].segments) == (
        "solto <ruby><rt>note</rt></ruby> e "
        "<ruby>base</ruby> fim")
    # A ruby with no annotation, and an empty one, are just
    # their base words.
    found = blocks("<p><ruby>漢</ruby> <ruby></ruby> fim</p>")
    assert str(found[0]) == "漢 fim"


def test_html_fallback_ruby_and_unclosed_ends_with_block():
    sloppy = (
        "<html><head><title>Solto</title></head><body>"
        "<p><ruby><rb>漢<rp>(</rp><rt>kan<rp>)</rp>"
        "<rb>字<rt>ji</ruby> depois"
        "<p>aberto <ruby>語<rt>go"
        "<p>seguinte sem anotação"
        "<table><tr><td><ruby>読<rt>doku</td><td>z</td></tr>"
        "</table>"
        "<script><ruby>書<rt>sho</rt></ruby></script>"
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)]))
    found = book.chapters[0].blocks
    assert [str(block) for block in found] == [
        "漢(kan)字(ji) depois",
        "aberto 語(go)",
        "seguinte sem anotação",
        "読(doku) | z",
    ]
    assert _segments_html(found[0].segments) == (
        "<ruby>漢<rt>kan</rt>字<rt>ji</rt></ruby> depois")
    # The unclosed ruby/annotation ends with its paragraph:
    # the next block carries no ruby segment.
    assert not any(isinstance(segment, EpubRuby)
                   for segment in found[2].segments)


def test_ruby_attributes_state_nothing_and_text_is_escaped():
    found = blocks(
        '<p><ruby class="furigana" style="color: rgb(255, 0, 0)" '
        'onclick="alert(1)">漢'
        '<rt title="evil" onmouseover="alert(2)">'
        "&lt;script&gt;alert(3)&lt;/script&gt;</rt></ruby></p>")
    html = _segments_html(found[0].segments)
    assert html == (
        "<ruby>漢<rt>&lt;script&gt;alert(3)"
        "&lt;/script&gt;</rt></ruby>")
    assert "onclick" not in html and "evil" not in html
    assert "<script>alert(3)</script>" not in html
    # A hand-built group carrying junk renders only its
    # allowlisted roles around escaped text, and a part's
    # emphasis is cleaned to the allowlist as elsewhere.
    segment = EpubRuby([
        ("base", EpubEmphasis("x", {"em", "script"})),
        ("annotation;evil", "y"),
        ("annotation", "<z>"),
        "junk",
    ])
    assert segment.text == "xy(<z>)"
    assert _segments_html([segment]) == (
        "<ruby><em>x</em>y<rt>&lt;z&gt;</rt></ruby>")
    assert _segments_html([EpubRuby(parts="junk")]) == "<ruby></ruby>"


def test_reader_page_and_full_text_search_agree():
    node = Node(name="ruby-shelf")
    record = node.add_work(
        make_book([("c1", "cap1.xhtml", chapter(
            "Capítulo",
            "<p>A palavra <ruby>漢字<rt>kanji</rt></ruby> "
            "aparece aqui.</p>"))]),
        Identity.generate(), title="Livro", format="epub",
        license="Public domain")
    page = Reader(node).read_page(record.work_id).decode()
    assert "<ruby>漢字<rt>kanji</rt></ruby>" in page
    assert "漢字(kanji)" not in page
    # Search reads the plain text: the annotation is findable
    # as its own word, and the snippet shows which is which.
    report = node.search_full_text("kanji")
    assert [hit.record.title for hit in report.hits] == ["Livro"]
    assert "漢字(kanji)" in report.hits[0].snippet
