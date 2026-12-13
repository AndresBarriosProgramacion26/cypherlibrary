"""EPUB CSS ``line-height``: verse set close by class
(``.verse { line-height: 1.1; }``) and a large-print chapter
set open (``line-height: 2``) used to flatten into the
reader's one leading. The reader now reads a stated
``line-height`` from inline styles and the chapter's
stylesheets under the same cascade as ``text-align``,
reduced to the allowlisted ``tight``/``loose`` words — the
stated value itself is never kept, only which side of
ordinary leading it falls, shown at one fixed leading each
way; ``normal`` (or an ordinary leading) returns a block to
the reader's leading over inheritance, absolute lengths
state a leading against a base this reader does not share
and are not read, a zero/negative value would crush the
lines and states nothing, and no CSS text reaches the
page."""

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import EpubParagraph
from cypherlibrary.reader import _align_attr, _block_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def test_inline_tight_and_loose_shown_not_kept():
    found = blocks(
        '<p style="line-height: 1.1">verso um<br/>verso dois</p>'
        '<p style="line-height: 200%">letra grande</p>'
        "<p>prosa comum</p>")
    assert [(str(block), block.line_height) for block in found] == [
        ("verso um\nverso dois", "tight"),
        ("letra grande", "loose"),
        ("prosa comum", ""),
    ]
    html = _block_html(found[0], _segments_html(found[0].segments))
    assert html == (
        '<p style="line-height:1.25;white-space:pre-line">'
        "verso um\nverso dois</p>")
    html = _block_html(found[1], _segments_html(found[1].segments))
    assert html == '<p style="line-height:1.9">letra grande</p>'
    # The book's stated values never reach the page.
    assert "1.1" not in html and "200%" not in html


def test_stylesheet_inheritance_and_normal_switch_off():
    book = linked(
        '<div class="verse"><p>verso um</p>'
        '<p class="plain">prosa dentro</p>'
        '<p style="line-height: 1.5">também prosa</p></div>'
        '<ul class="open"><li>item um</li></ul>'
        "<p>fora</p>",
        ".verse { line-height: 1.2em; }"
        ".plain { line-height: normal; }"
        ".open { line-height: 1.9rem; }")
    found = book.chapters[0].blocks
    assert [(str(block), block.line_height) for block in found] == [
        # Inherited from the container, as in a browser.
        ("verso um", "tight"),
        # A stated normal, and an ordinary leading, each
        # switch the inherited tight leading off.
        ("prosa dentro", ""),
        ("também prosa", ""),
        ("item um", "loose"),
        ("fora", ""),
    ]


def test_cascade_and_unread_values():
    book = linked(
        '<p class="x" style="line-height: normal">um</p>'
        '<p class="y" style="line-height: normal">dois</p>'
        '<p class="y" style="line-height: normal !important">'
        "três</p>"
        '<p style="line-height: 14px">quatro</p>'
        '<p style="line-height: 0">cinco</p>'
        '<p style="line-height: -1">seis</p>'
        '<p style="line-height: 1.1; '
        'background: url(https://example.invalid/x)">sete</p>'
        '<p style="font: italic 2em/1 serif">oito</p>',
        ".x { line-height: 1.1; }"
        ".y { line-height: 2 !important; }")
    found = book.chapters[0].blocks
    # Inline beats the normal rule (um); sheet !important
    # beats a normal inline (dois); inline !important beats
    # everything (três); an absolute length, a stated zero,
    # and a negative value state nothing here (quatro-seis);
    # the valid declaration beside a hostile one counts
    # (sete); the font shorthand is not read (oito).
    assert [block.line_height for block in found] == [
        "", "loose", "", "", "", "", "tight", ""]
    html = "".join(
        _block_html(block, _segments_html(block.segments))
        for block in found)
    assert "example.invalid" not in html and "url(" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.verse { line-height: 1.1; }"
            "body { line-height: 2; }</style></head><body>"
            '<div class="verse"><p>verso um'
            '<p style="line-height: normal">prosa</div>'
            "<p>letra grande"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    found = book.chapters[0].blocks
    assert [(str(block), block.line_height) for block in found] == [
        ("verso um", "tight"),
        ("prosa", ""),
        # The body-stated loose leading is inherited.
        ("letra grande", "loose"),
    ]
    # The reader re-checks the allowlist: a hand-built block
    # can only ever produce a fixed leading or none.
    assert _align_attr(EpubParagraph(
        "x", line_height="tight")) == ' style="line-height:1.25"'
    assert _align_attr(EpubParagraph(
        "x", line_height="evil")) == ""
