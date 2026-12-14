"""EPUB CSS text-wrap: how the book breaks its
lines — a heading or label kept on one line, a
heading's lines evened out, kinder breaks in a
paragraph, breaks kept put as content changes.
Read from inline styles and stylesheets under the
same cascade as other stated presentation, reduced
to one canonical ``text-wrap:<setting>`` entry
(``nowrap``/``balance``/``pretty``/``stable``) and
shown as the one fixed declaration it names;
``wrap`` — the initial setting, which a stated
``initial`` also states — switches an inherited
setting back to the usual wrapping,
``inherit``/``unset`` keep the enclosing setting,
a combined, duplicated, or hostile value states
nothing while the words still show, and no CSS
text reaches the page."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def emphases(block):
    return [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"]


def test_inline_values():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Um <span style="text-wrap: nowrap">'
        "dois</span> e "
        '<span style="text-wrap: balance">'
        "três</span> e "
        '<span style="text-wrap: pretty">'
        "quatro</span> e "
        '<span style="text-wrap: STABLE">'
        "cinco</span> e "
        '<span style="text-wrap: wrap">'
        "seis</span> e "
        '<span style="text-wrap: initial">'
        "sete</span> fim.</p>",
    ))]))
    block = book.chapters[0].blocks[0]
    assert str(block) == (
        "Um dois e três e quatro e cinco e seis e "
        "sete fim.")
    assert emphases(block) == [
        ("EpubEmphasis", "dois",
         frozenset({"text-wrap:nowrap"})),
        ("EpubEmphasis", "três",
         frozenset({"text-wrap:balance"})),
        ("EpubEmphasis", "quatro",
         frozenset({"text-wrap:pretty"})),
        ("EpubEmphasis", "cinco",
         frozenset({"text-wrap:stable"})),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="text-wrap: '
            'nowrap">dois</span>') in html
    assert ('<span style="text-wrap: '
            'balance">três</span>') in html


def test_stylesheet_container_links_cells_and_lists():
    book = linked(
        '<div class="bal"><p>Texto um.</p></div>'
        '<p>Texto <a class="nw" href="cap1.xhtml">'
        "nota um</a> fim.</p>"
        '<table class="nw"><tr class="bal">'
        "<td>célula um</td>"
        '<td><span class="nw">célula um</span></td>'
        "</tr></table>"
        '<ul class="bal"><li>item um</li></ul>',
        ".nw { text-wrap: nowrap; }"
        ".bal { text-wrap: balance; }")
    block, linked_block, row, listing = (
        book.chapters[0].blocks)
    assert ("EpubEmphasis", "Texto um.",
            frozenset({"text-wrap:balance"})
            ) in shapes(block)
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um",
         frozenset({"text-wrap:nowrap"}))]
    first, second = row.cells
    assert first.segments[0].emphasis == frozenset(
        {"text-wrap:balance"})
    assert second.segments[0].emphasis == frozenset(
        {"text-wrap:nowrap"})
    assert ("EpubEmphasis", "item um",
            frozenset({"text-wrap:balance"})
            ) in shapes(listing)


def test_cascade_and_important():
    book = linked(
        '<p>a <span class="x" '
        'style="text-wrap: nowrap">1</span> '
        'b <span class="y" '
        'style="text-wrap: nowrap">2</span> '
        'c <span class="y" style="text-wrap: '
        'nowrap !important">3</span> '
        'd <span class="c" id="i">4</span></p>',
        ".x { text-wrap: balance; }"
        ".y { text-wrap: balance !important; }"
        ".c { text-wrap: pretty; }"
        "#i { text-wrap: stable; }")
    got = {text: emphasis
           for _, text, emphasis
           in emphases(book.chapters[0].blocks[0])}
    assert got == {
        "1": frozenset({"text-wrap:nowrap"}),
        "2": frozenset({"text-wrap:balance"}),
        "3": frozenset({"text-wrap:nowrap"}),
        "4": frozenset({"text-wrap:stable"}),
    }


def test_reset_replace_inherit_and_restore():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<div style="text-wrap: balance"><p>Um '
        '<span style="text-wrap: wrap">'
        "dois</span> três "
        '<span style="text-wrap: initial">'
        "quatro</span> cinco "
        '<span style="text-wrap: inherit">'
        "seis</span> sete "
        '<span style="text-wrap: unset">'
        "oito</span> nove "
        '<span style="text-wrap: nowrap">'
        "dez</span> onze.</p></div>",
    ))]))
    got = {text: emphasis
           for _, text, emphasis
           in emphases(book.chapters[0].blocks[0])}
    # Reset words ride plain; inherit/unset and the
    # words after a nested statement keep the
    # enclosing ``balance``.
    assert "dois" not in got and "quatro" not in got
    for word in ("Um", "três",
                 "cinco seis sete oito nove", "onze."):
        assert got[word] == frozenset(
            {"text-wrap:balance"}), word
    assert got["dez"] == frozenset(
        {"text-wrap:nowrap"})


def test_unread_values_state_nothing():
    hostile = [
        "wrap balance", "balance balance", "auto",
        "revert", "var(--x)", "url(https://example.invalid)",
        "'balance'", "-webkit-balance", "balance, pretty",
        "bogus",
    ]
    spans = " ".join(
        f'<span style="text-wrap: {value}">w{i}</span>'
        for i, value in enumerate(hostile))
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<div style="text-wrap: balance"><p>'
        + spans + "</p></div>",
    ))]))
    block = book.chapters[0].blocks[0]
    # Every unread value keeps the enclosing setting;
    # the words still show.
    for _, _, emphasis in emphases(block):
        assert emphasis == frozenset(
            {"text-wrap:balance"})
    html = _segments_html(block.segments)
    for leak in ("var(", "url(", "example.invalid",
                 "bogus", "-webkit"):
        assert leak not in html


def test_longhands_now_read():
    # Semantics changed when the longhand slice
    # landed: the mode/style longhands are read
    # (see tests/test_epub_text_wrap_longhands.py),
    # where this test once asserted the documented
    # limit that they stated nothing.
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Um <span style="text-wrap-mode: nowrap">'
        "dois</span> e "
        '<span style="text-wrap-style: balance">'
        "três</span> fim.</p>",
    ))]))
    assert emphases(book.chapters[0].blocks[0]) == [
        ("EpubEmphasis", "dois",
         frozenset({"text-wrap:nowrap"})),
        ("EpubEmphasis", "três",
         frozenset({"text-wrap:balance"})),
    ]


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "</head><body>"
            '<p>Um <span style="text-wrap: balance">'
            "dois</span> três "
            '<span style="text-wrap: wrap">'
            "quatro</span>.</p>"
            "</body></html>")
    book = extract_epub_text(
        make_book([("c1", "cap1.xhtml", html)]))
    assert emphases(book.chapters[0].blocks[0]) == [
        ("EpubEmphasis", "dois",
         frozenset({"text-wrap:balance"}))]
    # Hand-built runs are re-validated: first usable
    # in sorted order, resets and hostile entries
    # never emitted.
    assert _emphasized_html("x", frozenset(
        {"text-wrap:BALANCE"})) == (
        '<span style="text-wrap: balance">x</span>')
    assert _emphasized_html("x", frozenset(
        {"text-wrap:wrap"})) == "x"
    assert _emphasized_html("x", frozenset(
        {"text-wrap:initial"})) == "x"
    assert _emphasized_html("x", frozenset(
        {"text-wrap:wrap balance"})) == "x"
    assert _emphasized_html("x", frozenset(
        {"text-wrap:nowrap",
         "text-wrap:balance"})) == (
        '<span style="text-wrap: balance">x</span>')
    assert _emphasized_html("x", frozenset(
        {"text-wrap:evil"})) == "x"
