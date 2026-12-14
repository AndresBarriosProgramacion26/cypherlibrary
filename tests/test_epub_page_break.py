"""EPUB CSS page breaks: a stated ``break-before``/
``break-after`` (or the legacy ``page-break-before``/
``page-break-after``) flattened into the flow, so the part
title a book starts on a fresh page and the section after
a part's end lost their separation. The reader now reads
them from inline styles and the chapter's stylesheets
under the same cascade as ``clear``, reduced to one bit on
the first text block after the break; ``auto``/``avoid``/
``none`` state no forced break, the page-side
``left``/``right``/``recto``/``verso`` values map to the
same bit (no facing pages to keep parity for), the
column/region values are not read (``break-inside`` is
read, but states no forced break), a
break inside a table or on an inline element is not read,
and no CSS text reaches the page. A break does not
inherit and the reader has no container box, so a
container's ``break-before`` is carried to its first text
block and an empty spacer's to the next, a ``break-after``
to the first text block after the element stating it, and
a break before the chapter's first block or with no text
block after it states nothing — no empty paragraph stands
in the text for search or the cap to see."""

from types import SimpleNamespace

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import EpubParagraph
from cypherlibrary.reader import (
    _align_attr, _block_html, _page_break_declarations,
    _segments_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def breaks(book):
    return [(str(block), block.kind, block.page_break_before)
            for block in book.chapters[0].blocks]


def test_inline_and_legacy_breaks():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        "<p>Fim da parte um.</p>"
        '<h2 style="break-before: page">Parte dois</h2>'
        '<p style="page-break-after: always">Fim da parte dois.</p>'
        "<p>Parte três.</p>",
    ))]))
    assert breaks(book) == [
        ("Fim da parte um.", "p", False),
        ("Parte dois", "h2", True),
        ("Fim da parte dois.", "p", False),
        ("Parte três.", "p", True),
    ]
    # The marker carries no words: the plain text search
    # reads is exactly the book's words.
    assert book.chapters[0].paragraphs == [
        "Fim da parte um.", "Parte dois",
        "Fim da parte dois.", "Parte três."]
    blocks = book.chapters[0].blocks
    html = _block_html(blocks[1], _segments_html(blocks[1].segments))
    assert html == (
        '<h4 style="break-before:page;margin-top:3em">'
        "Parte dois</h4>")


def test_stylesheet_container_spacer_list_and_blockquote():
    book = linked(
        "<p>Um.</p>"
        '<div class="part"><p>Dois dentro.</p>'
        "<p>Três dentro.</p></div>"
        '<div class="end"></div>'
        "<p>Depois do espaçador.</p>"
        '<ul><li class="end">Item um</li>'
        "<li>Item dois</li></ul>"
        '<blockquote class="part"><p>Citação.</p></blockquote>'
        '<div class="end"><p>Dentro do fim.</p>'
        "<p>Também dentro.</p></div>"
        "<p>Depois do fim.</p>",
        ".part { break-before: page; }"
        ".end { page-break-after: always; }")
    # A container's break-before is carried to its first
    # text block only — a break does not inherit — an empty
    # spacer's break-after to the next block, a list item's
    # break-after to the next item, and a container's
    # break-after past everything it held.
    assert breaks(book) == [
        ("Um.", "p", False),
        ("Dois dentro.", "p", True),
        ("Três dentro.", "p", False),
        ("Depois do espaçador.", "p", True),
        ("Item um", "li", False),
        ("Item dois", "li", True),
        ("Citação.", "blockquote", True),
        ("Dentro do fim.", "p", False),
        ("Também dentro.", "p", False),
        ("Depois do fim.", "p", True),
    ]
    item = book.chapters[0].blocks[5]
    assert _align_attr(item) == (
        ' style="break-before:page;margin-top:3em"')


def test_no_leading_trailing_or_duplicate_breaks():
    book = linked(
        '<div class="part"><p>Começo do capítulo.</p></div>'
        "<p>Texto.</p>"
        '<p class="end">Fim de parte.</p>'
        '<div class="part"></div>'
        '<h2 class="part">Parte dois</h2>'
        "<p>Texto da parte dois.</p>"
        '<div class="end"></div>',
        ".part { break-before: page; }"
        ".end { break-after: page; }")
    # The chapter already starts fresh, so its first block
    # states no break; three stated breaks in a row (after,
    # spacer, before) are one break on the heading; the
    # trailing spacer states nothing and stands as no
    # empty paragraph.
    assert breaks(book) == [
        ("Começo do capítulo.", "p", False),
        ("Texto.", "p", False),
        ("Fim de parte.", "p", False),
        ("Parte dois", "h2", True),
        ("Texto da parte dois.", "p", False),
    ]


def test_cascade_and_unread_values():
    book = linked(
        "<p>Antes.</p>"
        '<p class="x" style="break-before: auto">Um.</p>'
        '<p class="y" style="break-before: none">Dois.</p>'
        '<p class="y" style="break-before: avoid !important">'
        "Três.</p>"
        '<p style="break-before: column">Quatro.</p>'
        '<p style="break-before: region">Cinco.</p>'
        '<p style="break-inside: avoid">Seis.</p>'
        '<p style="break-before: recto">Sete.</p>'
        '<p style="page-break-before: left">Oito.</p>'
        '<p style="break-before: page; '
        'background: url(https://example.invalid/x)">Nove.</p>'
        '<p style="break-before: page; break-before: auto">'
        "Dez.</p>"
        '<p style="page-break-before: always; '
        'break-before: auto">Onze.</p>'
        '<p>a <span style="break-before: page">inline</span>'
        " fim.</p>",
        ".x { break-before: page; }"
        ".y { break-before: page !important; }")
    # Inline auto beats the normal rule (Um); sheet
    # !important beats a normal inline none (Dois); inline
    # !important avoid beats everything (Três); the
    # column/region values state no forced break, and
    # neither does break-inside (Quatro, Cinco, Seis);
    # the page-side values map
    # to the same break (Sete, Oito); the valid declaration
    # beside a hostile one counts (Nove); within one style
    # the last valid declaration wins, the legacy alias
    # included (Dez, Onze); a break on an inline element
    # states nothing.
    assert [(text, stated) for text, _kind, stated
            in breaks(book)] == [
        ("Antes.", False), ("Um.", False), ("Dois.", True),
        ("Três.", False), ("Quatro.", False),
        ("Cinco.", False), ("Seis.", False), ("Sete.", True),
        ("Oito.", True), ("Nove.", True), ("Dez.", False),
        ("Onze.", False), ("a inline fim.", False),
    ]
    block = book.chapters[0].blocks[9]
    html = _block_html(block, _segments_html(block.segments))
    assert "example.invalid" not in html and "url(" not in html


def test_break_inside_a_table_is_not_read():
    book = linked(
        "<p>Antes.</p>"
        '<table class="end"><tr><td><p class="part">célula um</p>'
        "</td></tr></table>"
        "<p>Depois da tabela.</p>",
        ".part { break-before: page; }"
        ".end { break-after: page; }")
    before, row, after = book.chapters[0].blocks
    # A break inside a table is not read: the cell keeps
    # its place in the grid. The table's own break-after
    # is carried to the text block after it.
    assert (str(before), before.page_break_before) == (
        "Antes.", False)
    assert (row.kind, row.page_break_before) == ("tr", False)
    assert (str(after), after.page_break_before) == (
        "Depois da tabela.", True)


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.part { break-before: page; }"
            ".end { page-break-after: always; }</style></head>"
            "<body>"
            "<p>Um.</p>"
            '<h2 class="part">Parte dois</h2>'
            '<div class="end"></div>'
            "<p>Depois do espaçador.</p>"
            '<div class="part"><p>Um dentro.</p>'
            "<p>Dois dentro.</p></div>"
            '<table><tr><td><p class="part">célula</p></td>'
            "</tr></table>"
            '<p style="break-after: page">Sem fechar'
            '<p class="part">Também sem fechar'
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    assert breaks(book) == [
        ("Um.", "p", False),
        ("Parte dois", "h2", True),
        ("Depois do espaçador.", "p", True),
        ("Um dentro.", "p", True),
        ("Dois dentro.", "p", False),
        ("célula", "tr", False),
        ("Sem fechar", "p", False),
        ("Também sem fechar", "p", True),
    ]
    # The reader re-checks the bit itself: a hand-built
    # block can only ever produce the fixed declarations.
    assert _page_break_declarations(
        SimpleNamespace(page_break_before=True)) == [
            "break-before:page", "margin-top:3em"]
    assert _page_break_declarations(
        SimpleNamespace(page_break_before="page;evil")) == []
    assert EpubParagraph(
        "x", page_break_before="evil").page_break_before is False
    assert _align_attr(EpubParagraph(
        "x", page_break_before=True)) == (
            ' style="break-before:page;margin-top:3em"')
