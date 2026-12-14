"""EPUB CSS clear: the heading after a pull quote and the
section after a floated sidebar (``.below { clear: both; }``,
or the empty ``.clear { clear: both; }`` spacer between them)
wrapped beside the float instead of starting below it. The
reader now reads ``clear`` from inline styles and the
chapter's stylesheets under the same cascade as
``text-align``, reduced to the allowlisted
``left``/``right``/``both`` words on the block; ``none``
states no clearing, the logical ``inline-start``/
``inline-end`` values are not read, a clear inside a table
is not read (a cell is one place in the grid), and no CSS
text reaches the page. Clear does not inherit and the
reader has no container box, so a container's clear is
carried to the first text block inside it and consumed
there, and an empty cleared spacer lends its clear to the
next text block instead of standing as an empty paragraph
search and the text cap would see."""

from types import SimpleNamespace

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import EpubParagraph
from cypherlibrary.reader import (
    _align_attr, _block_html, _clear_declarations,
    _segments_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def test_inline_heading_and_empty_spacer():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p><span style="float: right">nota lateral</span>'
        "Texto que contorna a nota.</p>"
        '<h2 style="clear: both">Nova seção</h2>'
        '<div style="clear: both"></div>'
        "<p>Depois do espaçador.</p>",
    ))]))
    blocks = book.chapters[0].blocks
    # The spacer stands as no empty paragraph: its clear is
    # carried to the paragraph after it, so the plain text
    # and search never see it.
    assert [(str(block), block.kind, block.clear)
            for block in blocks] == [
        ("nota lateralTexto que contorna a nota.", "p", ""),
        ("Nova seção", "h2", "both"),
        ("Depois do espaçador.", "p", "both"),
    ]
    html = _block_html(blocks[1], _segments_html(blocks[1].segments))
    assert html == '<h4 style="clear:both">Nova seção</h4>'


def test_stylesheet_container_list_and_blockquote():
    book = linked(
        '<aside class="side"><p>Nota lateral.</p></aside>'
        '<h2 class="below">Nova seção</h2>'
        '<div class="below"><p>Um dentro.</p>'
        "<p>Dois dentro.</p></div>"
        '<ul><li class="below">Item um</li>'
        "<li>Item dois</li></ul>"
        '<blockquote class="below"><p>Citação.</p></blockquote>',
        ".side { float: right; }"
        ".below { clear: both; }")
    blocks = book.chapters[0].blocks
    # A container's clear is carried to its first text block
    # only — clear does not inherit, so the second block
    # inside it states none — and a list item and a
    # quotation carry their own.
    assert [(str(block), block.kind, block.clear)
            for block in blocks] == [
        ("Nota lateral.", "p", ""),
        ("Nova seção", "h2", "both"),
        ("Um dentro.", "p", "both"),
        ("Dois dentro.", "p", ""),
        ("Item um", "li", "both"),
        ("Item dois", "li", ""),
        ("Citação.", "blockquote", "both"),
    ]
    assert _align_attr(blocks[4]) == ' style="clear:both"'


def test_cascade_and_unread_values():
    book = linked(
        '<p class="x" style="clear: none">Um.</p>'
        '<p class="y" style="clear: none">Dois.</p>'
        '<p class="y" style="clear: none !important">Três.</p>'
        '<p style="clear: inline-start">Quatro.</p>'
        '<p style="clear: inline-end">Cinco.</p>'
        '<p style="clear: both; '
        'background: url(https://example.invalid/x)">Seis.</p>'
        '<p>a <span style="clear: both">inline</span> fim.</p>',
        ".x { clear: left; }"
        ".y { clear: right !important; }")
    blocks = book.chapters[0].blocks
    # Inline none beats the normal rule (Um); sheet
    # !important beats a normal inline (Dois); inline
    # !important beats everything (Três); the logical values
    # state nothing here (Quatro, Cinco); the valid
    # declaration beside a hostile one counts (Seis); a
    # clear on an inline element states nothing, as in a
    # browser.
    assert [(str(block), block.clear) for block in blocks] == [
        ("Um.", ""), ("Dois.", "right"), ("Três.", ""),
        ("Quatro.", ""), ("Cinco.", ""), ("Seis.", "both"),
        ("a inline fim.", ""),
    ]
    html = _block_html(blocks[5], _segments_html(blocks[5].segments))
    assert "example.invalid" not in html and "url(" not in html


def test_clear_inside_a_table_is_not_read():
    book = linked(
        '<table><tr><td><p class="below">célula um</p></td>'
        "</tr></table>"
        '<p class="below">Depois da tabela.</p>',
        ".below { clear: both; }")
    row, after = book.chapters[0].blocks
    # A clear inside a table is not read: the cell keeps its
    # place in the grid, and nothing leaks to the block
    # after the table beyond its own stated clear.
    assert (row.kind, row.clear) == ("tr", "")
    assert (str(after), after.clear) == (
        "Depois da tabela.", "both")


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.side { float: right; }"
            ".below { clear: both; }</style></head><body>"
            '<p>Um <span class="side">nota lateral</span> '
            "contorna.</p>"
            '<h2 class="below">Nova seção</h2>'
            '<div class="below"></div>'
            "<p>Depois do espaçador.</p>"
            '<div class="below"><p>Um dentro.</p>'
            "<p>Dois dentro.</p></div>"
            '<table><tr><td><p class="below">célula</p></td>'
            "</tr></table>"
            '<p>Sem fechar <span class="side">aberta aqui'
            '<p class="below">Também sem fechar'
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    assert [(str(block), block.kind, block.clear)
            for block in blocks] == [
        ("Um nota lateral contorna.", "p", ""),
        ("Nova seção", "h2", "both"),
        ("Depois do espaçador.", "p", "both"),
        ("Um dentro.", "p", "both"),
        ("Dois dentro.", "p", ""),
        ("célula", "tr", ""),
        ("Sem fechar aberta aqui", "p", ""),
        ("Também sem fechar", "p", "both"),
    ]
    # The reader re-checks the allowlist: a hand-built block
    # can only ever produce one fixed clear declaration.
    assert _clear_declarations(
        SimpleNamespace(clear="left")) == ["clear:left"]
    assert _clear_declarations(
        SimpleNamespace(clear="both;evil")) == []
    assert EpubParagraph("x", clear="evil").clear == ""
    assert _align_attr(EpubParagraph("x", clear="right")) == (
        ' style="clear:right"')
