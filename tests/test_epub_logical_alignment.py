"""EPUB logical text alignment: modern books state a signature,
date, or epigraph attribution with ``text-align: end`` (and body
text with ``start``) instead of the physical left/right, so the
same book sets correctly in either direction. Those blocks
flattened to the reader's default. The reader now keeps
``start``/``end`` as stated — inline or stylesheet, under the
same cascade as the physical alignments — without resolving
them at extraction, so the browser sets them against the
block's own stated direction: ``end`` is the right in a
left-to-right passage and the left in a right-to-left one.
The older ``align`` attribute never carried the logical
values, so ``align="start"`` states nothing; ``match-parent``
and ``justify-all`` are not read. Plain text for search is
unchanged and no CSS text reaches the page."""

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import EpubParagraph
from cypherlibrary.reader import _block_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def aligns(book):
    return [(getattr(block, "align", "image"), str(block))
            for block in book.chapters[0].blocks]


def test_inline_start_end_and_inheritance():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p style="text-align: start">Começo.</p>'
        '<p style="text-align: end">Assinatura.</p>'
        '<div style="text-align: end"><p>Data.</p>'
        '<p style="text-align: left">Físico.</p></div>'
        "<p>Sem alinhamento.</p>",
    ))]))
    assert aligns(book) == [
        ("start", "Começo."), ("end", "Assinatura."),
        ("end", "Data."), ("left", "Físico."),
        ("", "Sem alinhamento."),
    ]


def test_stylesheet_class_and_cascade():
    book = linked(
        '<p class="sig">Assinatura.</p>'
        '<p class="sig" style="text-align: start">Inline.</p>'
        '<p class="keep" style="text-align: start">Importante.</p>',
        ".sig { text-align: end; }"
        ".keep { text-align: end !important; }")
    # The class states it, a normal inline style beats the
    # class, and a stylesheet !important beats the inline.
    assert aligns(book) == [
        ("end", "Assinatura."), ("start", "Inline."),
        ("end", "Importante."),
    ]


def test_align_attribute_and_unread_values_state_nothing():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p align="start">Um.</p>'
        '<p align="end">Dois.</p>'
        '<p style="text-align: match-parent">Três.</p>'
        '<p style="text-align: justify-all">Quatro.</p>'
        '<p style="text-align: end&quot; onclick=&quot;evil">'
        "Cinco.</p>"
        # Last valid declaration wins; an invalid later one is
        # ignored, as in a browser.
        '<p style="text-align: end; text-align: bogus">Seis.</p>',
    ))]))
    assert aligns(book) == [
        ("", "Um."), ("", "Dois."), ("", "Três."),
        ("", "Quatro."), ("", "Cinco."), ("end", "Seis."),
    ]
    assert EpubParagraph("x", align="end;evil").align == ""
    assert EpubParagraph("x", align="end").align == "end"


def test_html_fallback_logical_alignment():
    html = ("<html><head><title>Capítulo</title></head><body>"
            '<div style="text-align:end"><p>Um<p>Dois</div>'
            '<p style="text-align:start">Três &amp; fim'
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    assert aligns(book) == [
        ("end", "Um"), ("end", "Dois"), ("start", "Três & fim"),
    ]


def test_reader_sets_end_against_stated_direction():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p dir="rtl" style="text-align: end">Assinatura.</p>'
        '<ul><li style="text-align: end">Item.</li></ul>',
    ))]))
    block = book.chapters[0].blocks[0]
    # Kept as stated, not resolved to a physical side: the
    # browser sets ``end`` against the block's rtl direction.
    assert _block_html(block, _segments_html(block.segments)) == (
        '<p dir="rtl" style="text-align:end">'
        '<span dir="rtl">Assinatura.</span></p>')
    # A hand-built block carrying anything else renders no
    # alignment at all.
    hostile = EpubParagraph("x")
    hostile.align = "end;evil"
    assert _block_html(hostile, "x") == "<p>x</p>"
