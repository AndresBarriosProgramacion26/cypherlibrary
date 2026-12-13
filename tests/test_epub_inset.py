"""EPUB CSS block inset: a quotation, letter, or verse stanza
set in from the margin by class (``.quote { margin-left: 2em;
margin-right: 2em; }``) used to flatten to the margin in the
reader. The reader now reads a stated positive margin/padding
on the inline sides — longhands and the ``margin``/``padding``/
``margin-inline``/``padding-inline`` shorthands expanded in
declaration order — from inline styles and the chapter's
stylesheets under the same cascade as ``text-align``, reduced
to the allowlisted ``left``/``right``/``both`` words: the
stated length itself is never kept, only which side is inset,
shown at one fixed inset each way. An inset does not inherit,
but a container's margin shifts everything inside it, so a
block carries the union of its containers' and its own
insets; ``auto``, ``calc()``, a unitless nonzero value, a
negative padding, and a shorthand with an invalid component
state nothing, and no CSS text reaches the page."""

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import EpubParagraph
from cypherlibrary.reader import (
    _block_html, _inset_declarations, _segments_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def insets(found):
    return [(str(block), block.inset) for block in found]


def test_inline_and_stylesheet_inset_shown_not_kept():
    book = linked(
        '<p class="quote">citação recuada</p>'
        '<p style="margin-left: 3em">verso recuado</p>'
        '<p style="padding-right: 10%">nota à direita</p>'
        "<p>prosa comum</p>",
        ".quote { margin-left: 2em; margin-right: 2em; }")
    found = book.chapters[0].blocks
    assert insets(found) == [
        ("citação recuada", "both"),
        ("verso recuado", "left"),
        ("nota à direita", "right"),
        ("prosa comum", ""),
    ]
    html = _block_html(found[0], _segments_html(found[0].segments))
    assert html == (
        '<p style="margin-left:2em;margin-right:2em">'
        "citação recuada</p>")
    html = _block_html(found[1], _segments_html(found[1].segments))
    assert html == '<p style="margin-left:2em">verso recuado</p>'
    # The book's stated lengths never reach the page.
    assert "3em" not in html and "10%" not in html


def test_container_inset_shifts_blocks_inside_it():
    found = blocks(
        '<div style="margin-left: 2em"><p>dentro um</p>'
        '<p style="margin-left: 0">zero não volta</p>'
        '<p style="margin-right: 2em">os dois lados</p></div>'
        "<p>fora</p>")
    assert insets(found) == [
        # The container's margin shifts the block, as in a
        # browser, even though the inset itself does not
        # inherit.
        ("dentro um", "left"),
        # A stated zero on the block does not pull it out of
        # the shifted container.
        ("zero não volta", "left"),
        ("os dois lados", "both"),
        ("fora", ""),
    ]


def test_shorthands_expand_in_declaration_order():
    found = blocks(
        '<p style="margin: 1em 2em">margem dos dois</p>'
        '<p style="margin: 0 0 0 2em">só esquerda</p>'
        '<p style="margin-left: 2em; margin: 0">resetado</p>'
        '<p style="margin: 0; margin-left: 2em">depois</p>'
        '<p style="padding-inline: 2em 0">padding lógico</p>'
        '<p style="margin-inline: 0 2em">fim lógico</p>')
    assert insets(found) == [
        ("margem dos dois", "both"),
        ("só esquerda", "left"),
        # A shorthand after a longhand resets its side, and a
        # longhand after a shorthand wins its side.
        ("resetado", ""),
        ("depois", "left"),
        ("padding lógico", "left"),
        ("fim lógico", "right"),
    ]


def test_logical_sides_resolve_against_direction():
    found = blocks(
        '<div dir="rtl"><p style="margin-inline-start: 2em">'
        "início rtl</p>"
        '<p style="margin-left: 2em">esquerda física</p></div>'
        '<p style="margin-inline-start: 2em">início ltr</p>')
    assert insets(found) == [
        # Inline-start is the right in a right-to-left
        # passage; a physical margin-left stays the left.
        ("início rtl", "right"),
        ("esquerda física", "left"),
        ("início ltr", "left"),
    ]


def test_cascade_and_stated_zero_override():
    book = linked(
        '<p class="x" style="margin-left: 0">um</p>'
        '<p class="y" style="margin-left: 0">dois</p>'
        '<p class="y" style="margin-left: 0 !important">três</p>'
        '<p class="x" style="padding-left: 2em">quatro</p>',
        ".x { margin-left: 2em; }"
        ".y { margin-left: 2em !important; }")
    assert insets(book.chapters[0].blocks) == [
        # A stated inline zero overrides the stylesheet inset.
        ("um", ""),
        # A stylesheet !important beats a normal inline zero;
        # an inline !important beats everything.
        ("dois", "left"),
        ("três", ""),
        # Margin and padding add rather than override.
        ("quatro", "left"),
    ]


def test_unread_values_and_places():
    found = blocks(
        '<p style="margin-left: auto">auto</p>'
        '<p style="margin-left: calc(2em)">calc</p>'
        '<p style="margin-left: 2">sem unidade</p>'
        '<p style="padding-left: -2em">padding negativo</p>'
        '<p style="margin: 1em bogus">shorthand inválido</p>'
        '<p style="width: 50%; margin: 0 auto">centrado</p>'
        '<p>antes <span style="margin-left: 2em">meio</span>'
        " depois</p>"
        '<table style="margin-left: 2em"><tr>'
        '<td style="margin-left: 2em">célula</td></tr></table>')
    assert insets(found) == [
        ("auto", ""), ("calc", ""), ("sem unidade", ""),
        ("padding negativo", ""), ("shorthand inválido", ""),
        # Centering against a stated width is not read: the
        # auto margins state no inset here.
        ("centrado", ""),
        # An inset on an inline element, a table, or a cell
        # is not read.
        ("antes meio depois", ""),
        ("célula", ""),
    ]


def test_list_items_carry_the_list_inset():
    book = linked(
        '<ul class="inset"><li>item um</li>'
        '<li style="margin-right: 2em">item dois</li></ul>'
        "<p>fora</p>",
        ".inset { margin-left: 2em; }")
    found = book.chapters[0].blocks
    assert [(block.kind, str(block), block.inset)
            for block in found] == [
        ("li", "item um", "left"),
        ("li", "item dois", "both"),
        ("p", "fora", ""),
    ]
    assert _inset_declarations(found[1]) == [
        "margin-left:2em", "margin-right:2em"]


def test_hand_built_block_inset_is_allowlisted():
    assert EpubParagraph("x", inset="both").inset == "both"
    assert EpubParagraph("x", inset="evil").inset == ""
    assert _inset_declarations(
        EpubParagraph("x", inset="right")) == ["margin-right:2em"]


def test_html_fallback_reads_inset_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        "<style>.quote { margin: 0 2em; }</style></head><body>"
        '<p class="quote">citação solta'
        '<div style="margin-left:2em"><p>dentro'
        "<p> ainda dentro</div>"
        '<ul style="margin-left:2em"><li>item solto'
        "<li>outro item</ul>"
        "<p>fora</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block), block.inset)
            for block in book.chapters[0].blocks] == [
        ("p", "citação solta", "both"),
        ("p", "dentro", "left"),
        ("p", "ainda dentro", "left"),
        ("li", "item solto", "left"),
        ("li", "outro item", "left"),
        ("p", "fora", ""),
    ]
