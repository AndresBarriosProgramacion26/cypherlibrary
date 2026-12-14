"""EPUB per-passage language: a foreign passage inside the
book stated its language with ``lang``/``xml:lang``, but
extraction flattened it, so hyphenation and screen readers
used the work's catalog language for those words. The
stated language now rides each run (one normalized
``lang:<tag>`` entry, as direction rides as ``rtl``/``ltr``)
and its block/cell, nested statements replace enclosing
ones and the words after an element closes return to the
enclosing language; free-text, hostile, or overlong claims
state nothing, and the reader re-validates the tag before
emitting it. The language is the book's claim, never
verified against the words."""

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import EpubCell, EpubEmphasis, EpubParagraph
from cypherlibrary.reader import (
    _block_html,
    _emphasized_html,
    _paragraph_html,
    _row_html,
    _segments_html,
    _stated_lang_attr,
)

from tests.test_epub_text import chapter, make_book


def _blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def _html(block):
    return _block_html(block, _paragraph_html(block))


def test_inline_foreign_passage_keeps_its_language():
    (block,) = _blocks(
        '<p>Ele disse <span lang="fr">bonjour le monde</span> '
        "e saiu.</p>")
    # Plain text/search unchanged; the passage alone is a
    # run carrying its language.
    assert str(block) == "Ele disse bonjour le monde e saiu."
    assert block.language == ""
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in block.segments] == [
        ("str", "Ele disse", frozenset()),
        ("str", " ", frozenset()),
        ("EpubEmphasis", "bonjour le monde",
         frozenset({"lang:fr"})),
        ("str", " e saiu.", frozenset()),
    ]
    assert _html(block) == (
        '<p>Ele disse <span lang="fr">bonjour le monde</span> '
        "e saiu.</p>")


def test_block_heading_and_chapter_language():
    intro, heading, block = _blocks(
        "<p>Intro.</p>"
        '<h2 lang="fr">Bonjour</h2>'
        '<p lang="PT-br">Texto brasileiro.</p>')
    assert str(intro) == "Intro." and intro.language == ""
    assert heading.language == "fr"
    assert _html(heading) == '<h4 lang="fr">Bonjour</h4>'
    # Normalized like the catalog language; stated once on
    # the block, not repeated on its runs.
    assert block.language == "pt-BR"
    assert _html(block) == (
        '<p lang="pt-BR">Texto brasileiro.</p>')
    # A language on the chapter's html element applies to
    # its blocks; a block stating its own wins.
    book = extract_epub_text(make_book([("c1", "cap1.xhtml",
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" lang="fr">'
        "<head><title>Chapitre</title></head><body>"
        "<p>Bonjour monde.</p>"
        '<p xml:lang="ar">مرحبا بالعالم</p>'
        "</body></html>")]))
    first, second = book.chapters[0].blocks
    assert first.language == "fr"
    assert _html(first) == '<p lang="fr">Bonjour monde.</p>'
    assert second.language == "ar"
    assert _html(second) == '<p lang="ar">مرحبا بالعالم</p>'


def test_nesting_replaces_and_closing_restores():
    (block,) = _blocks(
        '<div lang="fr"><p>Bonjour '
        '<span xml:lang="ar">مرحبا</span> monde, '
        '<a href="cap1.xhtml" lang="de">Freund</a> !</p></div>')
    # The container's language is the block's; the nested
    # passages state their own (a link's included), and the
    # words after each closes return to French.
    assert block.language == ""
    assert _html(block) == (
        '<p><span lang="fr">Bonjour</span> '
        '<span lang="ar">مرحبا</span> '
        '<span lang="fr">monde,</span> '
        '<a href="#chapter-0"><span lang="de">Freund</span></a> '
        '<span lang="fr">!</span></p>')


def test_ruby_and_table_cells_keep_their_language():
    ruby_block, row = _blocks(
        '<p><ruby lang="ja">漢<rt>かん</rt></ruby> e '
        '<span lang="fr">mot</span>.</p>'
        '<table lang="fr"><tr><td>cellule</td>'
        '<td lang="ar">خلية</td></tr></table>')
    assert str(ruby_block) == "漢(かん) e mot."
    assert _html(ruby_block) == (
        '<p><ruby><span lang="ja">漢</span>'
        '<rt><span lang="ja">かん</span></rt></ruby> e '
        '<span lang="fr">mot</span>.</p>')
    assert [(cell.text, cell.language) for cell in row.cells] == [
        ("cellule", "fr"), ("خلية", "ar")]
    assert _row_html(row, _paragraph_html(row)) == (
        '<tr><td lang="fr">cellule</td>'
        '<td lang="ar">خلية</td></tr>')


def test_free_text_and_hostile_language_state_nothing():
    (block,) = _blocks(
        "<p>Um "
        '<span lang="fr&quot;><script>alert(1)</script>">dois</span> '
        '<span lang="Portuguese">três</span> '
        '<span lang="x">quatro</span> '
        f'<span lang="{"fr-" * 20}">cinco</span>.</p>')
    assert str(block) == "Um dois três quatro cinco."
    assert block.language == ""
    html = _html(block)
    assert "lang=" not in html
    assert "<script>" not in html and "alert" not in html


def test_html_fallback_language():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml",
        "<html lang='fr'><head><title>Chapitre</title></head>"
        "<body><p>Bonjour <span lang='ar'>مرحبا</span> monde"
        "<div lang='de'><p>Guten Tag</div>"
        "<ul lang='es'><li>hola<li>adios</ul>"
        "<table lang='fr'><tr><td>cellule"
        "<td lang='ar'>خلية</table>"
        "</body></html>")]))
    blocks = book.chapters[0].blocks
    assert [str(block) for block in blocks] == [
        "Bonjour مرحبا monde", "Guten Tag", "hola", "adios",
        "cellule | خلية"]
    assert _html(blocks[0]) == (
        '<p lang="fr">Bonjour <span lang="ar">مرحبا</span> '
        "monde</p>")
    assert blocks[1].language == "de"
    assert [block.language for block in blocks[2:4]] == [
        "es", "es"]
    row = blocks[4]
    assert [(cell.text, cell.language) for cell in row.cells] == [
        ("cellule", "fr"), ("خلية", "ar")]


def test_reader_revalidates_hand_built_language():
    # Extraction already normalizes; the reader checks
    # again, so a hand-built run/block/cell can only ever
    # produce a short well-formed tag or nothing.
    assert _emphasized_html(
        "x", frozenset({"lang:PT-br"})) == (
        '<span lang="pt-BR">x</span>')
    for hostile in ('lang:fr"><script>alert(1)</script>',
                    "lang:Portuguese", "lang:", "lang:x",
                    "lang:" + "fr-" * 20):
        assert _emphasized_html(
            "x", frozenset({hostile})) == "x", hostile
    assert _segments_html([
        EpubEmphasis("x", frozenset(
            {"lang:fr", 'lang:ar"><script>'}))]) == (
        '<span lang="fr">x</span>')
    block = EpubParagraph("x", ["x"], language='fr"><script>')
    assert block.language == ""
    assert _stated_lang_attr(block) == ""
    block.language = 'fr"><script>alert(1)</script>'
    assert _stated_lang_attr(block) == ""
    cell = EpubCell(text="x", language="Portuguese")
    assert cell.language == ""
    assert _stated_lang_attr(cell) == ""
