"""EPUB CSS ``text-box`` shorthand: the
trim and the edges named together
(``.flush { text-box: trim-both cap
alphabetic; }``) used to flatten to no
trim and the browser's chosen edge, even
though both longhands rode. The reader
now expands the shorthand to the
``text-box-trim``/``text-box-edge``
longhands in declaration order, inline
and stylesheet alike: at most one trim
keyword and at most two edge keywords
(or ``auto`` alone as the edge) in
either order, a longhand the shorthand
omits reset to its initial value, so a
later shorthand overrides an earlier
longhand on both and a later longhand
overrides the shorthand's beside it,
``!important`` winning its longhand
wherever it sits. Two trim keywords, a
third edge keyword, ``auto`` beside an
edge keyword, a global keyword beside
another, a quoted value, ``url()``,
``var()``, ``calc()``, a vendor-prefixed
spelling, and any other value state
nothing, as one invalid component
invalidates the whole declaration; the
plain text and search never see it.
"""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import (
    _STYLE, _block_html, _segments_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def pairs(found):
    return [(str(block), block.text_box_trim,
             block.text_box_edge) for block in found]


def test_inline_and_stylesheet_shorthand():
    book = linked(
        '<p class="flush">Título justo</p>'
        '<p style="text-box: trim-start ex">'
        "abertura</p>"
        "<p>prosa comum</p>",
        ".flush { text-box: trim-both cap alphabetic; }")
    found = book.chapters[0].blocks
    assert pairs(found) == [
        ("Título justo", "trim-both", "cap alphabetic"),
        ("abertura", "trim-start", "ex"),
        ("prosa comum", "", ""),
    ]
    html = _block_html(found[0], _segments_html(found[0].segments))
    assert html == (
        '<p style="text-box-trim:trim-both;'
        'text-box-edge:cap alphabetic">'
        "Título justo</p>")


def test_either_order_and_omitted_longhand_resets():
    found = blocks(
        '<p style="text-box: cap alphabetic trim-end">'
        "borda primeiro</p>"
        '<p style="text-box: trim-both">só corte</p>'
        '<p style="text-box: cap">só borda</p>'
        '<p style="text-box: none cap">sem corte</p>'
        '<p style="text-box: trim-both auto">auto</p>'
        '<p style="text-box:  TRIM-BOTH   Cap  Cap ">'
        "caixa e espaço</p>")
    assert pairs(found) == [
        ("borda primeiro", "trim-end", "cap alphabetic"),
        # An omitted longhand is its initial
        # value: no edge, no trim.
        ("só corte", "trim-both", ""),
        ("só borda", "", "cap"),
        ("sem corte", "", "cap"),
        ("auto", "trim-both", ""),
        ("caixa e espaço", "trim-both", "cap"),
    ]


def test_shorthand_and_longhands_cascade_in_order():
    found = blocks(
        '<p style="text-box-trim: trim-both;'
        ' text-box-edge: ex; text-box: cap">um</p>'
        '<p style="text-box: trim-both cap;'
        ' text-box-edge: ex">dois</p>'
        '<p style="text-box: trim-both cap;'
        ' text-box-trim: none">três</p>'
        '<p style="text-box: trim-both cap !important;'
        ' text-box-edge: ex">quatro</p>'
        '<p style="text-box-edge: ex !important;'
        ' text-box: trim-both cap">cinco</p>'
        '<p style="text-box: trim-both cap;'
        ' text-box: bogus">seis</p>')
    assert pairs(found) == [
        # A later shorthand overrides both
        # earlier longhands, the omitted trim
        # resetting to none.
        ("um", "", "cap"),
        # A later longhand overrides only its
        # own beside the shorthand.
        ("dois", "trim-both", "ex"),
        ("três", "", "cap"),
        # !important wins its longhand wherever
        # it sits, per longhand.
        ("quatro", "trim-both", "cap"),
        ("cinco", "trim-both", "ex"),
        # An unread shorthand states nothing
        # and the earlier pair stands.
        ("seis", "trim-both", "cap"),
    ]


def test_stylesheet_shorthand_cascade():
    book = linked(
        '<p class="x" style="text-box: none">um</p>'
        '<p class="y" style="text-box: trim-end">dois</p>'
        '<p class="y" style="text-box: trim-end'
        ' !important">três</p>'
        '<p class="late">quatro</p>'
        '<p class="mix">cinco</p>',
        ".x { text-box: trim-both cap; }"
        ".y { text-box: trim-both cap !important; }"
        ".late { text-box: trim-both cap; }"
        ".late { text-box-edge: ex; }"
        ".mix { text-box-edge: ex;"
        " text-box: trim-start; }")
    assert pairs(book.chapters[0].blocks) == [
        ("um", "", ""),
        ("dois", "trim-both", "cap"),
        ("três", "trim-end", ""),
        ("quatro", "trim-both", "ex"),
        ("cinco", "trim-start", ""),
    ]


def test_global_keywords():
    found = blocks(
        '<div style="text-box: trim-both cap">'
        '<p style="text-box: inherit">herda</p>'
        '<p style="text-box: initial">reinicia</p>'
        '<p style="text-box: unset">desfaz</p>'
        "</div>"
        '<p style="text-box: inherit">sem pai</p>')
    assert pairs(found) == [
        # Carried at block level like the
        # longhands: inherit takes the
        # container's stamped pair, and a
        # stated reset removes only the
        # block's own, not the container's.
        ("herda", "trim-both", "cap"),
        ("reinicia", "trim-both", "cap"),
        ("desfaz", "trim-both", "cap"),
        ("sem pai", "", ""),
    ]


def test_invalid_shorthands_state_nothing():
    values = [
        "trim-both trim-end", "cap ex text",
        "auto cap", "cap auto", "none none",
        "initial cap", "inherit trim-both",
        "normal", "trim", "bogus", "'cap'",
        "url(x)", "var(--x)", "calc(1)",
        "-webkit-trim-both", "trim-both, cap",
        "revert", "trim-both cap alphabetic ex",
    ]
    body = "".join(
        f'<p style="text-box: {value}">v{i}</p>'
        for i, value in enumerate(values))
    assert pairs(blocks(body)) == [
        (f"v{i}", "", "") for i in range(len(values))]


def test_container_shorthand_stamps_inner_blocks():
    book = linked(
        '<div class="flush"><p>dentro</p>'
        '<p style="text-box-edge: ex">próprio</p>'
        "</div><p>fora</p>",
        ".flush { text-box: trim-both cap alphabetic; }")
    assert pairs(book.chapters[0].blocks) == [
        ("dentro", "trim-both", "cap alphabetic"),
        ("próprio", "trim-both", "ex"),
        ("fora", "", ""),
    ]


def test_inline_element_and_frame_state_nothing():
    found = blocks(
        '<p><span style="text-box: trim-both cap">'
        "trecho</span></p>")
    assert pairs(found) == [("trecho", "", "")]


def test_plain_text_unchanged_and_print_reset_wins():
    found = blocks(
        '<p style="text-box: trim-both cap">'
        "palavras ficam</p>")
    assert str(found[0]) == "palavras ficam"
    assert "text-box-trim:none!important" in _STYLE
    assert "text-box-edge:auto!important" in _STYLE
