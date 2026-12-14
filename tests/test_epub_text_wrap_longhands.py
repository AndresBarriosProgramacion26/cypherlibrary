"""EPUB CSS ``text-wrap-mode``/``text-wrap-style``:
the longhands under the ``text-wrap`` shorthand —
the mode (``wrap``/``nowrap``) and the style
(``auto``/``balance``/``pretty``/``stable``)
stated one component at a time. Read from inline
styles and stylesheets under the same cascade as
other stated presentation, the shorthand expanded
to the two longhands it resets together so
declaration order decides between a shorthand and
a longhand beside it, each longhand cascading on
its own across the inline style and the sheets.
The pair rides as the one canonical
``text-wrap:<setting>`` entry the shorthand slice
already carried — ``nowrap``/``balance``/
``pretty``/``stable`` as before, and
``nowrap-balance``/``nowrap-pretty``/
``nowrap-stable`` for a no-wrap mode carrying a
stated style under it, so a nested passage
stating the mode back to ``wrap`` alone finds the
style still there — and is shown as the fixed
declaration(s) it names; ``wrap`` with ``auto``
(the initial pair, which a stated ``initial``
also states, for the shorthand both components
at once and for a longhand its own) switches an
inherited setting back to the usual wrapping,
``inherit``/``unset`` keep the enclosing
component, a combined, duplicated, wrong-component,
or hostile value states nothing while the words
still show, and no CSS text reaches the page."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def emphases(block):
    return [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"]


def got(body):
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo", body))]))
    return {text: emphasis
            for _, text, emphasis
            in emphases(book.chapters[0].blocks[0])}


def test_inline_longhand_values():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Um <span style="text-wrap-mode: nowrap">'
        "dois</span> e "
        '<span style="text-wrap-style: balance">'
        "três</span> e "
        '<span style="text-wrap-style: PRETTY">'
        "quatro</span> e "
        '<span style="text-wrap-mode: nowrap; '
        'text-wrap-style: stable">cinco</span> e '
        '<span style="text-wrap-mode: wrap">'
        "seis</span> e "
        '<span style="text-wrap-style: auto">'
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
         frozenset({"text-wrap:nowrap-stable"})),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="text-wrap-mode: nowrap; '
            'text-wrap-style: stable">cinco</span>'
            ) in html
    assert ('<span style="text-wrap: '
            'balance">três</span>') in html


def test_shorthand_longhand_declaration_order():
    result = got(
        "<p>"
        '<span style="text-wrap: balance; '
        'text-wrap-mode: nowrap">1</span> '
        '<span style="text-wrap-mode: nowrap; '
        'text-wrap: balance">2</span> '
        '<span style="text-wrap: nowrap; '
        'text-wrap-style: pretty">3</span> '
        '<span style="text-wrap-style: pretty; '
        'text-wrap: nowrap">4</span> '
        '<span style="text-wrap: balance; '
        'text-wrap-style: auto">5</span> '
        '<span style="text-wrap-style: balance; '
        'text-wrap: wrap">6</span>'
        "</p>")
    # A later longhand overrides the shorthand's
    # component beside it; a later shorthand resets
    # the component it omits, so 2 wraps again and
    # 4 carries no style under its nowrap.
    assert result == {
        "1": frozenset({"text-wrap:nowrap-balance"}),
        "2": frozenset({"text-wrap:balance"}),
        "3": frozenset({"text-wrap:nowrap-pretty"}),
        "4": frozenset({"text-wrap:nowrap"}),
    }


def test_stylesheet_container_links_cells_and_lists():
    book = linked(
        '<div class="bal"><p>Texto um.</p></div>'
        '<p>Texto <a class="nw" href="cap1.xhtml">'
        "nota um</a> fim.</p>"
        '<table class="nw"><tr class="bal">'
        "<td>célula um</td>"
        '<td><span class="nw">célula um</span></td>'
        "</tr></table>"
        '<ul class="bal"><li>item um</li></ul>'
        '<p><span class="sh" '
        'style="text-wrap-mode: nowrap">x</span> '
        '<span class="nw" '
        'style="text-wrap: balance">y</span></p>',
        ".nw { text-wrap-mode: nowrap; }"
        ".bal { text-wrap-style: balance; }"
        ".sh { text-wrap: balance; }")
    block, linked_block, row, listing, cross = (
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
    # The row's stated style rides under the
    # table's stated mode in the first cell; the
    # span stating the mode again keeps both.
    assert first.segments[0].emphasis == frozenset(
        {"text-wrap:nowrap-balance"})
    assert second.segments[0].emphasis == frozenset(
        {"text-wrap:nowrap-balance"})
    assert ("EpubEmphasis", "item um",
            frozenset({"text-wrap:balance"})
            ) in shapes(listing)
    # Across origins each longhand cascades on its
    # own: an inline mode beside a sheet shorthand
    # keeps the sheet's style, and an inline
    # shorthand resets a sheet longhand's mode.
    cross_got = {text: emphasis
                 for _, text, emphasis
                 in emphases(cross)}
    assert cross_got == {
        "x": frozenset({"text-wrap:nowrap-balance"}),
        "y": frozenset({"text-wrap:balance"}),
    }


def test_cascade_and_important():
    book = linked(
        '<p>a <span class="imp" '
        'style="text-wrap: nowrap">1</span> '
        'b <span class="sh" style="text-wrap-mode: '
        'nowrap !important">2</span> '
        'c <span class="c" id="i">3</span> '
        'd <span style="text-wrap: balance '
        '!important; text-wrap-mode: nowrap">4</span> '
        'e <span style="text-wrap-mode: nowrap '
        '!important; text-wrap: balance">5</span></p>',
        ".imp { text-wrap-style: balance !important; }"
        ".sh { text-wrap: balance; }"
        ".c { text-wrap-style: pretty; }"
        "#i { text-wrap-style: stable; }")
    result = {text: emphasis
              for _, text, emphasis
              in emphases(book.chapters[0].blocks[0])}
    assert result == {
        # The sheet's important style stands under
        # the inline shorthand's mode.
        "1": frozenset({"text-wrap:nowrap-balance"}),
        "2": frozenset({"text-wrap:nowrap-balance"}),
        "3": frozenset({"text-wrap:stable"}),
        # Within one block an important shorthand
        # beats a later plain longhand, and an
        # important longhand beats a later plain
        # shorthand's component.
        "4": frozenset({"text-wrap:balance"}),
        "5": frozenset({"text-wrap:nowrap-balance"}),
    }


def test_reset_inherit_and_style_resurfacing():
    result = got(
        '<div style="text-wrap-style: balance"><p>Um '
        '<span style="text-wrap-mode: nowrap">dois '
        '<span style="text-wrap-mode: wrap">três'
        "</span> quatro</span> cinco "
        '<span style="text-wrap-style: auto">'
        "seis</span> sete "
        '<span style="text-wrap-style: initial">'
        "oito</span> nove "
        '<span style="text-wrap-mode: inherit; '
        'text-wrap-style: unset">dez</span> onze '
        '<span style="text-wrap: initial">'
        "doze</span> treze.</p></div>")
    # The style rides under the nested nowrap and
    # resurfaces when the mode alone wraps again;
    # resetting the style alone (``auto`` or
    # ``initial``) or both at once rides plain.
    assert result["dois"] == frozenset(
        {"text-wrap:nowrap-balance"})
    assert result["três"] == frozenset(
        {"text-wrap:balance"})
    assert result["quatro"] == frozenset(
        {"text-wrap:nowrap-balance"})
    for word in ("seis", "oito", "doze"):
        assert word not in result, word
    for word in ("Um", "cinco", "sete",
                 "nove dez onze", "treze."):
        assert result[word] == frozenset(
            {"text-wrap:balance"}), word
    # Resetting the mode alone under a carried
    # pair keeps the style, and the reverse.
    pair = got(
        '<div style="text-wrap-mode: nowrap; '
        'text-wrap-style: pretty"><p>Um '
        '<span style="text-wrap-mode: initial">'
        "dois</span> três "
        '<span style="text-wrap-style: initial">'
        "quatro</span> fim.</p></div>")
    assert pair["dois"] == frozenset(
        {"text-wrap:pretty"})
    assert pair["quatro"] == frozenset(
        {"text-wrap:nowrap"})


def test_unread_values_state_nothing():
    hostile = [
        "text-wrap-mode: balance",
        "text-wrap-style: nowrap",
        "text-wrap-mode: wrap nowrap",
        "text-wrap-style: balance balance",
        "text-wrap-mode: auto",
        "text-wrap-style: wrap",
        "text-wrap-mode: revert",
        "text-wrap-style: var(--x)",
        "text-wrap-mode: url(https://example.invalid)",
        "text-wrap-style: 'balance'",
        "text-wrap-mode: -webkit-nowrap",
        "text-wrap-style: bogus",
    ]
    spans = " ".join(
        f'<span style="{value}">w{i}</span>'
        for i, value in enumerate(hostile))
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<div style="text-wrap-style: balance"><p>'
        + spans
        + ' <span style="text-wrap-mode: bogus; '
          'text-wrap-style: pretty">ok</span>'
        + ' <span style="text-wrap: wrap balance; '
          'text-wrap-mode: nowrap">joint</span>'
        + "</p></div>",
    ))]))
    block = book.chapters[0].blocks[0]
    # Every unread value keeps the enclosing
    # setting; the words still show. A hostile
    # component beside a stated one states
    # nothing about its own, and the combined
    # shorthand still states nothing while the
    # longhand beside it applies.
    result = {text: emphasis
              for _, text, emphasis in emphases(block)}
    # The hostile spans merge into the enclosing
    # balance run around them.
    merged = " ".join(f"w{i}"
                       for i in range(len(hostile)))
    assert result[merged] == frozenset(
        {"text-wrap:balance"})
    assert result["ok"] == frozenset(
        {"text-wrap:pretty"})
    assert result["joint"] == frozenset(
        {"text-wrap:nowrap-balance"})
    html = _segments_html(block.segments)
    for leak in ("var(", "url(", "example.invalid",
                 "bogus", "-webkit"):
        assert leak not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "</head><body>"
            '<div style="text-wrap-style: balance">'
            '<p>Um <span style="text-wrap-mode: '
            'nowrap">dois <span style="text-wrap-mode: '
            'wrap">três</span> quatro</span> cinco '
            '<span style="text-wrap-style: auto">'
            "seis</span>.</p></div>"
            "</body></html>")
    book = extract_epub_text(
        make_book([("c1", "cap1.xhtml", html)]))
    result = {text: emphasis
              for _, text, emphasis
              in emphases(book.chapters[0].blocks[0])}
    assert result["dois"] == frozenset(
        {"text-wrap:nowrap-balance"})
    assert result["três"] == frozenset(
        {"text-wrap:balance"})
    assert result["quatro"] == frozenset(
        {"text-wrap:nowrap-balance"})
    assert "seis" not in result
    # Hand-built runs are re-validated: first usable
    # in sorted order, resets and hostile entries
    # never emitted, a no-wrap pair shown as the
    # two fixed longhand declarations it names.
    assert _emphasized_html("x", frozenset(
        {"text-wrap:NOWRAP-BALANCE"})) == (
        '<span style="text-wrap-mode: nowrap; '
        'text-wrap-style: balance">x</span>')
    assert _emphasized_html("x", frozenset(
        {"text-wrap:nowrap-wrap"})) == "x"
    assert _emphasized_html("x", frozenset(
        {"text-wrap:nowrap-auto"})) == "x"
    assert _emphasized_html("x", frozenset(
        {"text-wrap:wrap-balance"})) == "x"
    assert _emphasized_html("x", frozenset(
        {"text-wrap:auto"})) == "x"
    assert _emphasized_html("x", frozenset(
        {"text-wrap:nowrap-evil"})) == "x"
    assert _emphasized_html("x", frozenset(
        {"text-wrap:nowrap-balance",
         "text-wrap:balance"})) == (
        '<span style="text-wrap: balance">x</span>')
    assert _emphasized_html("x", frozenset(
        {"text-wrap:nowrap-pretty",
         "text-wrap:nowrap"})) == (
        '<span style="text-wrap: nowrap">x</span>')
