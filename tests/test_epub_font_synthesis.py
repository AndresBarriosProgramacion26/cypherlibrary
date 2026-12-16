"""EPUB CSS font-synthesis: whether the browser may
fake a missing bold, italic, or small-caps face.
Read from inline styles and stylesheets under the
same cascade as other stated presentation, reduced
to one canonical ``font-synthesis:<tokens>`` entry
(``none``, or ``weight``/``style``/``small-caps``
in that order however the book ordered them) and
shown as the one fixed declaration it names;
``weight style`` — the initial setting, which a
stated ``initial`` also states — switches an
inherited setting back to the usual faking,
``inherit``/``unset`` keep the enclosing setting,
a conflicting, duplicated, or hostile value states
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
        '<p>Um <span style="font-synthesis: none">'
        "dois</span> e "
        '<span style="font-synthesis: weight">'
        "três</span> e "
        '<span style="font-synthesis: small-caps style">'
        "quatro</span> e "
        '<span style="font-synthesis: '
        'SMALL-CAPS STYLE WEIGHT">cinco</span> e '
        '<span style="font-synthesis: weight style">'
        "seis</span> e "
        '<span style="font-synthesis: initial">'
        "sete</span> fim.</p>",
    ))]))
    block = book.chapters[0].blocks[0]
    assert str(block) == (
        "Um dois e três e quatro e cinco e seis e "
        "sete fim.")
    assert emphases(block) == [
        ("EpubEmphasis", "dois",
         frozenset({"font-synthesis:none"})),
        ("EpubEmphasis", "três",
         frozenset({"font-synthesis:weight"})),
        ("EpubEmphasis", "quatro",
         frozenset({"font-synthesis:style small-caps"})),
        ("EpubEmphasis", "cinco",
         frozenset(
             {"font-synthesis:weight style small-caps"})),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="font-synthesis: '
            'none">dois</span>') in html
    assert ('<span style="font-synthesis: '
            'style small-caps">quatro</span>') in html


def test_stylesheet_container_links_and_cells():
    book = linked(
        '<div class="nofake"><p>Texto um.</p></div>'
        '<p>Texto <a class="w" href="cap1.xhtml">'
        "nota um</a> fim.</p>"
        '<table class="w"><tr class="nofake">'
        "<td>célula um</td>"
        '<td><span class="w">célula um</span></td>'
        "</tr></table>",
        ".w { font-synthesis: weight; }"
        ".nofake { font-synthesis: none; }")
    block, linked_block, row = book.chapters[0].blocks
    assert ("EpubEmphasis", "Texto um.",
            frozenset({"font-synthesis:none"})
            ) in shapes(block)
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um",
         frozenset({"font-synthesis:weight"}))]
    first, second = row.cells
    assert first.segments[0].emphasis == frozenset(
        {"font-synthesis:none"})
    assert second.segments[0].emphasis == frozenset(
        {"font-synthesis:weight"})


def test_cascade_and_important():
    book = linked(
        '<p>a <span class="x" '
        'style="font-synthesis: weight">1</span> '
        'b <span class="y" '
        'style="font-synthesis: weight">2</span> '
        'c <span class="y" style="font-synthesis: '
        'weight !important">3</span> '
        'd <span class="c" id="i">4</span></p>',
        ".x { font-synthesis: none; }"
        ".y { font-synthesis: none !important; }"
        ".c { font-synthesis: style; }"
        "#i { font-synthesis: small-caps; }")
    got = {text: emphasis
           for _, text, emphasis
           in emphases(book.chapters[0].blocks[0])}
    assert got == {
        "1": frozenset({"font-synthesis:weight"}),
        "2": frozenset({"font-synthesis:none"}),
        "3": frozenset({"font-synthesis:weight"}),
        "4": frozenset({"font-synthesis:small-caps"}),
    }


def test_reset_replace_inherit_and_restore():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<div style="font-synthesis: none"><p>Um '
        '<span style="font-synthesis: weight style">'
        "dois</span> três "
        '<span style="font-synthesis: initial">'
        "quatro</span> cinco "
        '<span style="font-synthesis: inherit">'
        "seis</span> sete "
        '<span style="font-synthesis: unset">'
        "oito</span> nove "
        '<span style="font-synthesis: style">'
        "dez</span> onze.</p></div>",
    ))]))
    got = {text: emphasis
           for _, text, emphasis
           in emphases(book.chapters[0].blocks[0])}
    # Reset words ride plain; inherit/unset and the
    # words after a nested statement keep the
    # enclosing ``none``.
    assert "dois" not in got and "quatro" not in got
    for word in ("Um", "três",
                 "cinco seis sete oito nove", "onze."):
        assert got[word] == frozenset(
            {"font-synthesis:none"}), word
    assert got["dez"] == frozenset(
        {"font-synthesis:style"})


def test_unread_values_state_nothing():
    hostile = [
        "none weight", "weight weight",
        "position position",
        "revert", "var(--x)", "url(https://example.invalid)",
        "'none'", "-webkit-none", "weight, style",
        "bogus",
    ]
    spans = " ".join(
        f'<span style="font-synthesis: {value}">w{i}</span>'
        for i, value in enumerate(hostile))
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<div style="font-synthesis: none"><p>'
        + spans + "</p></div>",
    ))]))
    block = book.chapters[0].blocks[0]
    # Every unread value keeps the enclosing setting;
    # the words still show.
    for _, _, emphasis in emphases(block):
        assert emphasis == frozenset(
            {"font-synthesis:none"})
    html = _segments_html(block.segments)
    for leak in ("var(", "url(", "example.invalid",
                 "bogus", "-webkit"):
        assert leak not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "</head><body>"
            '<p>Um <span style="font-synthesis: none">'
            "dois</span> três "
            '<span style="font-synthesis: weight style">'
            "quatro</span>.</p>"
            "</body></html>")
    book = extract_epub_text(
        make_book([("c1", "cap1.xhtml", html)]))
    assert emphases(book.chapters[0].blocks[0]) == [
        ("EpubEmphasis", "dois",
         frozenset({"font-synthesis:none"}))]
    # Hand-built runs are re-validated: canonical
    # order, first usable in sorted order, resets
    # and hostile entries never emitted.
    assert _emphasized_html("x", frozenset(
        {"font-synthesis:small-caps weight"})) == (
        '<span style="font-synthesis: '
        'weight small-caps">x</span>')
    assert _emphasized_html("x", frozenset(
        {"font-synthesis:weight style"})) == "x"
    assert _emphasized_html("x", frozenset(
        {"font-synthesis:initial"})) == "x"
    assert _emphasized_html("x", frozenset(
        {"font-synthesis:none weight"})) == "x"
    assert _emphasized_html("x", frozenset(
        {"font-synthesis:style",
         "font-synthesis:none"})) == (
        '<span style="font-synthesis: none">x</span>')
    assert _emphasized_html("x", frozenset(
        {"font-synthesis:evil"})) == "x"
