"""Deeply nested EPUB chapters: skipped with a note, never a crash.

A chapter of a thousand nested <div>/<span>/<em> elements is about
a kilobyte of markup, and the extraction walks recurse per nesting
level — so before the depth cap this raised RecursionError out of
extract_epub_text, closing the reader's /read page without a
response and breaking full-text search for the whole shelf. The
oracle here is behaviour, as for every other bad chapter: the
hostile chapter is skipped with a note, the normal chapter beside
it still reads, search still answers, and a legitimately (if
unusually) deep chapter below the cap still reads whole.
"""

from cypherlibrary import Identity, Node, extract_epub_text
from cypherlibrary.reader import Reader
from tests.test_epub_text import chapter, make_book

DEEP = 5_000


def hostile_book():
    """One chapter nested DEEP elements deep around a word, one
    ordinary chapter after it."""
    deep = "<div>" * DEEP + "<p>segredoprofundo</p>" + "</div>" * DEEP
    return make_book([
        ("bad", "bad.xhtml", chapter("Profundo", deep)),
        ("ok", "ok.xhtml", chapter(
            "Normal", "<h1>Normal</h1><p>O farol guarda a costa.</p>")),
    ])


def test_deep_div_chapter_skipped_normal_chapter_reads():
    book = extract_epub_text(hostile_book())
    hostile, normal = book.chapters
    assert hostile.paragraphs == []
    assert "nest" in hostile.note
    assert normal.paragraphs == ["O farol guarda a costa."]
    assert normal.note == ""
    assert book.skipped == 1


def test_deep_inline_and_html_fallback_chapters_skipped():
    # Inline nesting inside a paragraph (XHTML path) and a sloppy
    # HTML chapter that only the fallback parser reads: both meet
    # the same cap instead of the recursion limit.
    inline = chapter(
        "Inline",
        "<p>" + "<span><em>" * (DEEP // 2) + "segredoprofundo"
        + "</em></span>" * (DEEP // 2) + "</p>")
    sloppy = "<html><body>" + "<div>" * DEEP + "segredoprofundo"
    book = extract_epub_text(make_book([
        ("inline", "inline.xhtml", inline),
        ("sloppy", "sloppy.html", sloppy),
        ("ok", "ok.xhtml", chapter("Normal", "<p>Presente.</p>")),
    ]))
    assert [c.paragraphs for c in book.chapters[:2]] == [[], []]
    assert all("nest" in c.note for c in book.chapters[:2])
    assert book.chapters[2].paragraphs == ["Presente."]


def test_moderately_deep_chapter_still_reads():
    # Well past any real book's nesting, well below the cap: the
    # words are the book's and they read as before.
    body = "<div>" * 60 + "<p> fundo alcançável </p>" + "</div>" * 60
    book = extract_epub_text(make_book([
        ("deep", "deep.xhtml", chapter("Fundo", body))]))
    assert book.chapters[0].paragraphs == ["fundo alcançável"]
    assert book.chapters[0].note == ""


def test_full_text_search_survives_hostile_work():
    node, curator = Node(name="deep-shelf"), Identity.generate()
    node.add_work(hostile_book(), curator, title="Hostil",
                  author="Autora Exemplo", format="epub",
                  license="Public domain")
    node.add_work("Outro farol aceso.".encode(), curator,
                  title="Simples", author="Autora Exemplo",
                  format="txt", license="Public domain")
    # The normal chapter of the hostile work is searched, the
    # other work still answers, and nothing is counted skipped:
    # the work parsed, only its deep chapter was refused.
    report = node.search_full_text("farol")
    assert {hit.record.title for hit in report.hits} == {
        "Hostil", "Simples"}
    assert report.skipped == 0
    # The word buried past the cap is simply not found; asking
    # for it breaks nothing either.
    assert node.search_full_text("segredoprofundo").hits == []


def test_reader_page_for_hostile_work_answers():
    node = Node(name="deep-reader")
    record = node.add_work(hostile_book(), Identity.generate(),
                           title="Hostil", format="epub",
                           license="Public domain")
    page = Reader(node).read_page(record.work_id).decode()
    assert "O farol guarda a costa." in page
    assert "nests more than" in page  # the skipped chapter's note
