"""EPUB CSS ``white-space``: verse or code set by class
(``.verse { white-space: pre-wrap; }``) states that its line
breaks are the author's, and flattening them into flowing
prose loses the lines themselves. The reader now reads
``white-space`` from inline styles and the chapter's
stylesheets under the same cascade as ``text-align``, reduced
to an allowlisted word on the block — ``pre``/``pre-wrap``/
``break-spaces`` preserve breaks and runs of spaces,
``pre-line`` preserves breaks while space runs collapse, and
a stated ``normal``/``nowrap`` switches off preservation an
enclosing element stated, as ``white-space`` inherits in a
browser. Preserved breaks survive in the extracted plain
text and its segments alike (search reads the same words),
blank lines at a block's edges are dropped and at most one
empty line stands in a row inside it, and the reader shows
every preserved block at one fixed ``white-space:pre-wrap``
around escaped text, so a stated ``pre`` wraps long lines
instead of overflowing the column. A ``<pre>`` block
preserves its breaks even when no CSS states it, as a
browser's own stylesheet states ``pre`` for it; a stated
``normal``/``nowrap`` flattens it again. ``nowrap``'s own
no-wrap showing is not rendered, a ``white-space`` stated on
an inline element or a table cell is not read, and neither
are the ``white-space-collapse``/``text-wrap-mode``/
``text-wrap-style`` longhands. No
CSS text reaches the page."""

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import EpubParagraph
from cypherlibrary.reader import _block_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(book):
    return [(getattr(block, "white_space", "image"), str(block))
            for block in book.chapters[0].blocks]


def test_stylesheet_verse_keeps_its_lines():
    book = linked(
        '<p class="verse">linha um\n  linha dois\n\n'
        "linha &lt;quatro&gt;</p>"
        "<p>prosa\nquebrada</p>",
        ".verse { white-space: pre-wrap; }")
    assert blocks(book) == [
        ("pre-wrap", "linha um\n  linha dois\n\nlinha <quatro>"),
        ("", "prosa quebrada"),
    ]
    block = book.chapters[0].blocks[0]
    # The segments are the same lines, breaks included, and
    # the reader rebuilds one fixed style around escaped text.
    assert "".join(
        segment.text if hasattr(segment, "text") else segment
        for segment in block.segments) == str(block)
    assert _block_html(block, _segments_html(block.segments)) == (
        '<p style="white-space:pre-wrap">linha um\n'
        "  linha dois\n\nlinha &lt;quatro&gt;</p>")


def test_inline_inheritance_and_stated_switch_off():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<div style="white-space: pre"><p>um\ndois</p>'
        '<p style="white-space: normal">três\nquatro</p>'
        '<p style="white-space: nowrap">cinco\nseis</p></div>'
        '<p style="white-space: break-spaces">sete\n  oito</p>'
        "<p>nove\ndez</p>",
    ))]))
    assert blocks(book) == [
        ("pre", "um\ndois"), ("", "três quatro"),
        ("", "cinco seis"), ("break-spaces", "sete\n  oito"),
        ("", "nove dez"),
    ]


def test_pre_line_collapses_spaces_and_blank_lines_are_bounded():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p style="white-space: pre-line">\n\num   dois\n'
        "   três\n\n\n\nquatro\n\n</p>"
        '<p style="white-space: pre-wrap">um   dois\n'
        "   três</p>",
    ))]))
    assert blocks(book) == [
        # pre-line: breaks kept, space runs collapsed, edge
        # blank lines dropped, at most one empty line inside.
        ("pre-line", "um dois\ntrês\n\nquatro"),
        # pre-wrap: the author's spacing is kept as stated.
        ("pre-wrap", "um   dois\n   três"),
    ]


def test_pre_block_preserves_unstated_and_normal_flattens_it():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        "<pre>código\n    indentado</pre>"
        '<pre style="white-space: normal">um\ndois</pre>',
    ))]))
    assert blocks(book) == [
        ("pre", "código\n    indentado"), ("", "um dois"),
    ]
    block = book.chapters[0].blocks[0]
    # The page's own stylesheet already sets pre blocks to
    # pre-wrap, so no declaration is added for the kind.
    assert _block_html(block, _segments_html(block.segments)) == (
        "<pre>código\n    indentado</pre>")


def test_cascade_important_and_last_valid_wins():
    book = linked(
        '<p class="a" style="white-space: pre-wrap">um\ndois</p>'
        '<p class="b" style="white-space: pre-wrap !important">'
        "três\nquatro</p>"
        '<p style="white-space: pre; white-space: bogus;'
        ' white-space: pre-line">cinco   seis\nsete</p>',
        ".a { white-space: normal !important; }"
        ".b { white-space: normal !important; }")
    # Sheet !important beats a normal inline pre-wrap; inline
    # !important beats sheet !important; invalid declarations
    # are ignored and the last valid one wins.
    assert blocks(book) == [
        ("", "um dois"), ("pre-wrap", "três\nquatro"),
        ("pre-line", "cinco seis\nsete"),
    ]


def test_hostile_and_unread_values_state_nothing():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p style="white-space: expression(evil)">um\ndois</p>'
        '<p style="white-space: -webkit-pre-wrap">três\nquatro</p>'
        '<p style="white-space: pre-wrap&quot; onclick=&quot;evil">'
        "cinco\nseis</p>"
        '<p style="white-space-collapse: preserve">sete\noito</p>'
        '<p>span <span style="white-space: pre-wrap">nove\ndez'
        "</span></p>",
    ))]))
    # None of these states a preserved block: unknown values,
    # a vendor value, a quote breaking out of the declaration,
    # the longhand, and an inline element's white-space (the
    # block is the unit here, as with text-indent).
    assert blocks(book) == [
        ("", "um dois"), ("", "três quatro"), ("", "cinco seis"),
        ("", "sete oito"), ("", "span nove dez"),
    ]
    # A hand-built block carrying anything else renders plain.
    assert EpubParagraph(
        "x", white_space="pre-wrap;evil").white_space == ""
    assert _block_html(
        EpubParagraph("x", white_space="evil"), "x") == "<p>x</p>"


def test_html_fallback_list_items_and_emphasis():
    book = extract_epub_text(make_book([("c1", "cap1.html",
        "<html><head><title>Capítulo</title><style>"
        ".verse { white-space: pre-wrap; }"
        "</style></head><body>"
        "<p class=verse>um <em>dois</em>\ntrês"
        "<ul><li style='white-space: pre-wrap'>item um\n"
        "item dois</li></ul>"
        "<pre>fixo\n  aqui</pre>"
        "</body></html>")]))
    assert blocks(book) == [
        ("pre-wrap", "um dois\ntrês"),
        ("pre-wrap", "item um\nitem dois"),
        ("pre", "fixo\n  aqui"),
    ]
    block = book.chapters[0].blocks[0]
    assert "".join(
        segment.text if hasattr(segment, "text") else segment
        for segment in block.segments) == str(block)
    assert "<em>dois</em>\ntrês" in _block_html(
        block, _segments_html(block.segments))
