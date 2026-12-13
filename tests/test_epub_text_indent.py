"""EPUB CSS text-indent: the classic book paragraph states its
first-line indent by class (``p { text-indent: 1.5em }``) and a
bibliography states a hanging indent (``.ref { text-indent:
-1.5em; padding-left: 1.5em }``); both flattened into flush-left
blocks. The reader now reads ``text-indent`` from inline styles
and the chapter's stylesheets under the same cascade as
``text-align``, reduced to the allowlisted ``indent``/``hanging``
words on the block — the stated length itself is never kept,
only its sign, shown at one fixed indent. It inherits from
containers (and from the html/body elements) as in a browser, a
stated zero switches an inherited indent off, a unitless nonzero
value is not a CSS length and states nothing, the
``hanging``/``each-line`` keywords are not read, and no CSS text
reaches the page. Plain text for search is unchanged."""

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import EpubParagraph
from cypherlibrary.reader import _block_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def indents(book):
    return [(getattr(block, "indent", "image"), str(block))
            for block in book.chapters[0].blocks]


def test_stylesheet_paragraph_and_hanging_bibliography():
    book = linked(
        '<p>Um.</p><p class="first">Dois.</p>'
        '<p class="ref">Autor, Título, 1900.</p>',
        "p { text-indent: 1.5em; }"
        ".first { text-indent: 0; }"
        ".ref { text-indent: -1.5em; }")
    assert indents(book) == [
        ("indent", "Um."), ("", "Dois."), ("hanging", "Autor, Título, 1900."),
    ]
    blocks = book.chapters[0].blocks
    assert _block_html(blocks[0], _segments_html(
        blocks[0].segments)) == (
        '<p style="text-indent:1.5em">Um.</p>')
    assert _block_html(blocks[2], _segments_html(
        blocks[2].segments)) == (
        '<p style="padding-left:1.5em;text-indent:-1.5em">'
        "Autor, Título, 1900.</p>")


def test_inline_inheritance_and_stated_zero():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<div style="text-indent: 2em"><p>Um.</p>'
        '<p style="text-indent: 0">Dois.</p>'
        '<p style="text-indent: -2em">Três.</p></div>'
        "<p>Quatro.</p>",
    ))]))
    assert indents(book) == [
        ("indent", "Um."), ("", "Dois."),
        ("hanging", "Três."), ("", "Quatro."),
    ]


def test_cascade_important_and_last_valid_wins():
    book = linked(
        '<p class="a" style="text-indent: 0">Um.</p>'
        '<p class="b" style="text-indent: 1em !important">Dois.</p>'
        '<p style="text-indent: 1em; text-indent: bogus;'
        ' text-indent: -1em">Três.</p>',
        ".a { text-indent: 1.5em !important; }"
        ".b { text-indent: -1.5em !important; }")
    # Sheet !important beats a normal inline zero; inline
    # !important beats sheet !important; invalid declarations
    # are ignored and the last valid one wins.
    assert indents(book) == [
        ("indent", "Um."), ("indent", "Dois."),
        ("hanging", "Três."),
    ]


def test_unitless_keywords_and_hostile_values_state_nothing():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p style="text-indent: 2">Um.</p>'
        '<p style="text-indent: hanging">Dois.</p>'
        '<p style="text-indent: 1em each-line">Três.</p>'
        '<p style="text-indent: 1em&quot; onclick=&quot;evil">'
        "Quatro.</p>"
        '<p style="text-indent: 10%">Cinco.</p>',
    ))]))
    assert indents(book) == [
        ("", "Um."), ("", "Dois."), ("", "Três."),
        ("", "Quatro."), ("indent", "Cinco."),
    ]
    # A hand-built block carrying anything else renders flush.
    assert EpubParagraph("x", indent="1em;evil").indent == ""
    assert _block_html(EpubParagraph("x", indent="evil"), "x") == "<p>x</p>"


def test_html_fallback_and_list_items():
    book = extract_epub_text(make_book([("c1", "cap1.html",
        "<html><head><title>Capítulo</title><style>"
        "p { text-indent: 1.5em; } .ref { text-indent: -1em; }"
        "</style></head><body>"
        "<p>Um.<p class=ref>Dois."
        "<ul><li style='text-indent: 1em'>item</li></ul>"
        "</body></html>")]))
    assert indents(book) == [
        ("indent", "Um."), ("hanging", "Dois."),
        ("indent", "item"),
    ]


def test_align_and_indent_share_one_style_attribute():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p style="text-align: justify; text-indent: 1.5em">'
        "Um.</p>",
    ))]))
    block = book.chapters[0].blocks[0]
    assert (block.align, block.indent) == ("justify", "indent")
    assert _block_html(block, _segments_html(block.segments)) == (
        '<p style="text-align:justify;text-indent:1.5em">Um.</p>')
    # The book's stated length never reaches the page.
    assert "1.5em" not in _block_html(
        block, _segments_html(block.segments)).replace(
            "text-indent:1.5em", "")
