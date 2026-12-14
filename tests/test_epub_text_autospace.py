"""EPUB CSS text-autospace: whether the
browser puts a small automatic space
between CJK ideographs and neighbouring
Latin letters, digits, or punctuation,
flattened to whatever the reader's
browser chooses. The reader now reads
``text-autospace`` from inline styles
and the chapter's stylesheets under the
same cascade as the other stated
presentation, reduced to one canonical
``text-autospace:<value>`` entry (only
``no-autospace``, or the allowlisted
tokens ``ideograph-alpha``,
``ideograph-numeric``, and
``punctuation`` in that canonical
order, each at most once, however the
book ordered or cased them) and shown
as the one fixed ``text-autospace``
declaration it names; ``normal`` is the
initial value and rides unstated — a
stated ``initial`` stating that same
``normal`` again — so a passage stated
back to ``normal`` inside one stated
``no-autospace`` keeps its own showing
by stating nothing; ``inherit``/
``unset`` state nothing and keep the
enclosing value, a token twice,
``normal`` or ``no-autospace`` beside
another token, and a hostile value
state nothing while the words beside
it still show, and no CSS text reaches
the page. The value only governs the
spacing between CJK ideographs and
neighbouring Latin letters, digits, or
punctuation, so elsewhere — and in a
browser without support for the
property — it changes nothing shown,
and no shorthand is read as resetting
it."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_inline_values():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Um <span style="text-autospace: '
        'no-autospace">dois</span> e '
        '<span style="text-autospace: '
        'IDEOGRAPH-ALPHA">três</span> e '
        '<span style="text-autospace: '
        'punctuation Ideograph-Numeric">quatro</span> e '
        '<span style="text-autospace: '
        'punctuation ideograph-numeric '
        'ideograph-alpha">cinco</span> e '
        '<span style="text-autospace: normal">'
        "seis</span> e "
        '<span style="text-autospace: INITIAL">'
        "sete</span> fim.</p>",
    ))]))
    block = book.chapters[0].blocks[0]
    # The words themselves are never rewritten; only
    # the showing is stated, the tokens in canonical
    # order and lowercase however the book ordered
    # or cased them. A stated ``normal`` rides
    # unstated: it is the initial value, and a
    # stated ``initial`` states that same
    # ``normal`` again, so neither passage carries
    # an entry.
    assert str(block) == (
        "Um dois e três e quatro e cinco e seis e "
        "sete fim.")
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "dois",
         frozenset({"text-autospace:no-autospace"})),
        ("EpubEmphasis", "três",
         frozenset({"text-autospace:ideograph-alpha"})),
        ("EpubEmphasis", "quatro",
         frozenset(
             {"text-autospace:ideograph-numeric "
              "punctuation"})),
        ("EpubEmphasis", "cinco",
         frozenset(
             {"text-autospace:ideograph-alpha "
              "ideograph-numeric punctuation"})),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="text-autospace: '
            'no-autospace">dois</span>') in html
    assert ('<span style="text-autospace: '
            'ideograph-alpha ideograph-numeric '
            'punctuation">cinco</span>') in html
    assert "text-autospace: normal" not in html


def test_stylesheet_container_links_cells_and_lists():
    book = linked(
        '<div class="no"><p>Texto um.</p></div>'
        '<p>Texto <a class="no" href="cap1.xhtml">'
        "nota um</a> fim.</p>"
        '<table class="nor"><tr class="no">'
        "<td>célula um</td>"
        '<td><span class="nor">célula um</span></td>'
        "</tr></table>"
        '<ul><li><span class="no">item um</span></li>'
        "</ul>",
        ".no { text-autospace: no-autospace; }"
        ".nor { text-autospace: normal; }")
    block, linked_block, row, item = book.chapters[0].blocks
    # Stated on the container around the prose, the
    # value is carried into the paragraph inside.
    assert ("EpubEmphasis", "Texto um.",
            frozenset({"text-autospace:no-autospace"})
            ) in shapes(block)
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um",
         frozenset({"text-autospace:no-autospace"}))]
    # A value stated on the row replaces the
    # table's for its cells; a nearer statement in a
    # cell wins, ``normal`` resetting the row's
    # value back to unstated.
    first, second = row.cells
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula um",
         frozenset({"text-autospace:no-autospace"}))]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in second.segments] == [
        ("str", "célula um", frozenset())]
    assert ("EpubEmphasis", "item um",
            frozenset({"text-autospace:no-autospace"})
            ) in shapes(item)


def test_cascade_specificity_and_important():
    book = linked(
        '<p>a <span class="x" '
        'style="text-autospace: normal">1</span> '
        'b <span class="y" '
        'style="text-autospace: normal">2</span> '
        'c <span class="y" style="text-autospace: '
        'normal !important">3</span> '
        'd <span>4</span> e <span class="c">5</span> '
        'f <span class="c" id="i">6</span> '
        'g <span style="text-autospace: no-autospace; '
        'text-autospace: bogus; '
        'text-autospace: normal">7</span> '
        'h <span style="text-autospace: no-autospace; '
        "background: url(https://example.invalid/x)\">8"
        "</span> fim.</p>",
        ".x { text-autospace: no-autospace; }"
        ".y { text-autospace: no-autospace "
        "!important; }"
        "span { text-autospace: no-autospace; }"
        ".c { text-autospace: normal; }"
        "#i { text-autospace: no-autospace; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1); sheet
    # !important beats a normal inline (2); inline
    # !important beats everything (3).
    # Specificity: element (4), class over element
    # (5), id over class (6). The last valid
    # declaration wins (7); the valid declaration
    # beside a hostile one counts (8). A winning
    # ``normal`` rides unstated, so 1, 3, 5, and 7
    # are plain text.
    assert str(block) == (
        "a 1 b 2 c 3 d 4 e 5 f 6 g 7 h 8 fim.")
    no = frozenset({"text-autospace:no-autospace"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "2", no),
        ("EpubEmphasis", "4", no),
        ("EpubEmphasis", "6", no),
        ("EpubEmphasis", "8", no),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_normal_replaces_and_restores():
    book = linked(
        '<p>a <span class="no">1<span class="nor">2'
        "</span>3</span> b "
        '<span class="nor">'
        '<span style="text-autospace: '
        'punctuation ideograph-alpha">4</span>'
        "</span> c "
        '<span class="no">'
        '<span style="text-autospace: inherit">5</span>'
        '<span style="text-autospace: initial">6</span>'
        '<span style="text-autospace: unset">7</span>'
        "</span> fim.</p>",
        ".no { text-autospace: no-autospace; }"
        ".nor { text-autospace: normal; }")
    block = book.chapters[0].blocks[0]
    # A stated ``normal`` (2) is the explicit reset
    # inside the passage stated ``no-autospace``,
    # riding unstated, and the enclosing value
    # resumes after it (3); a stated combination
    # (4) replaces the inherited value rather than
    # stacking with it, its tokens canonicalized.
    # ``inherit``/``unset`` (5, 7) state nothing,
    # so the enclosing value is kept through them,
    # while ``initial`` (6) states the initial
    # ``normal`` again.
    no = frozenset({"text-autospace:no-autospace"})
    combo = frozenset(
        {"text-autospace:ideograph-alpha punctuation"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", no),
        ("EpubEmphasis", "3", no),
        ("EpubEmphasis", "4", combo),
        ("EpubEmphasis", "5", no),
        ("EpubEmphasis", "7", no),
    ]
    assert ("str", "2", frozenset()) in shapes(block)
    assert ("str", "6", frozenset()) in shapes(block)


def test_composes_with_other_stated_presentation():
    book = linked(
        '<p>a <span style="font-size-adjust: 0.5; '
        'text-autospace: no-autospace">1</span> '
        'b <span style="text-autospace: no-autospace; '
        'font-size-adjust: 0.5">2</span>'
        " fim.</p>",
        "")
    block = book.chapters[0].blocks[0]
    # The automatic spacing and the fallback
    # ratio compose either way round: each
    # longhand shows as its own fixed declaration.
    stated = frozenset(
        {"font-size-adjust:0.5",
         "text-autospace:no-autospace"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", stated),
        ("EpubEmphasis", "2", stated),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="text-autospace: '
            'no-autospace">'
            '<span style="font-size-adjust: 0.5">'
            "1</span></span>") in html


def test_unread_values_state_nothing():
    book = linked(
        '<p>a <span style="text-autospace: '
        'punctuation punctuation">1</span> '
        'b <span style="text-autospace: '
        'no-autospace punctuation">2</span> '
        'c <span style="text-autospace: '
        'normal punctuation">3</span> '
        'd <span style="text-autospace: '
        'inherit">4</span> '
        'e <span style="text-autospace: '
        'unset">5</span> '
        'f <span style="text-autospace: '
        'revert">6</span> '
        'g <span style="text-autospace: '
        'var(--evil)">7</span> '
        'h <span style="text-autospace: '
        'calc(1)">8</span> '
        'i <span style="text-autospace: '
        'url(https://example.invalid/x)">9</span> '
        "j <span style=\"text-autospace: "
        "'no-autospace'\">10</span> "
        'k <span style="-webkit-text-autospace: '
        'no-autospace">11</span> '
        'l <span style="text-autospace: '
        'ideograph-alpha bogus">12</span> fim.</p>'
        '<p class="no">m <span style="text-autospace: '
        'punctuation punctuation">13</span> '
        'n <span style="text-autospace: '
        'initial">14</span> '
        'o <span style="text-autospace: '
        'var(--evil)">15</span> fim.</p>',
        ".no { text-autospace: no-autospace; }")
    first, second = book.chapters[0].blocks
    # A token twice, ``no-autospace`` or
    # ``normal`` beside another token,
    # inherit/unset/revert, a quoted or
    # functional value, a vendor-prefixed spelling,
    # and an unknown token state nothing (1-12
    # plain text).
    assert [shape for shape in shapes(first)
            if shape[0] == "EpubEmphasis"] == []
    # An unread value states nothing at all: the
    # enclosing ``no-autospace`` value stands
    # through it (13, 15), while the ``initial``
    # between them (14) states the initial
    # ``normal``, riding unstated.
    assert shapes(second) == [
        ("EpubEmphasis", "m 13 n",
         frozenset({"text-autospace:no-autospace"})),
        ("str", " 14", frozenset()),
        ("str", " ", frozenset()),
        ("EpubEmphasis", "o 15 fim.",
         frozenset({"text-autospace:no-autospace"}))]
    html = (_segments_html(first.segments)
            + _segments_html(second.segments))
    assert "var(" not in html and "url(" not in html
    assert "example.invalid" not in html
    assert "bogus" not in html
    assert "-webkit" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.no { text-autospace: "
            "no-autospace; }"
            "</style></head><body>"
            '<p>Um <span class="no">1</span> e '
            '<span class="no">a<span '
            'style="text-autospace: normal">b'
            "</span>c</span> e "
            '<span class="no">d<span '
            'style="text-autospace: '
            'punctuation ideograph-alpha">e'
            "</span>f</span> e "
            '<span class="no"><span '
            'style="text-autospace: inherit">g</span></span> fim'
            '<p>Sem fechar <span class="no">2 aberta'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    no = frozenset({"text-autospace:no-autospace"})
    combo = frozenset(
        {"text-autospace:ideograph-alpha punctuation"})
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", no),
        ("EpubEmphasis", "a", no),
        # ``normal`` states the initial value
        # again, riding unstated, so the enclosing
        # ``no-autospace`` is reset through it (b,
        # plain text) and resumes after it (c); a
        # stated combination (e) replaces it, its
        # tokens canonicalized.
        ("EpubEmphasis", "c", no),
        ("EpubEmphasis", "d", no),
        ("EpubEmphasis", "e", combo),
        ("EpubEmphasis", "f", no),
        ("EpubEmphasis", "g", no),
    ]
    assert ("str", "b", frozenset()) in shapes(blocks[0])
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "2 aberta", no)
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the value: a hand-built
    # run can only ever produce the canonical
    # declaration, several stated values get the
    # first usable one in sorted order, and a
    # token twice, ``normal`` or ``no-autospace``
    # beside another token, and a hostile kind are
    # never emitted, while each value is emitted
    # as stated, its tokens canonicalized and
    # lowercase however they were ordered or cased.
    assert _emphasized_html(
        "x", frozenset(
            {"text-autospace:no-autospace",
             "evil"})) == (
        '<span style="text-autospace: '
        'no-autospace">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"text-autospace:PUNCTUATION "
             "IDEOGRAPH-ALPHA"})) == (
        '<span style="text-autospace: '
        'ideograph-alpha punctuation">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"text-autospace:punctuation",
             "text-autospace:ideograph-alpha"})) == (
        '<span style="text-autospace: '
        'ideograph-alpha">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"text-autospace:punctuation "
             "punctuation"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"text-autospace:no-autospace "
             "punctuation"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"text-autospace:normal "
             "punctuation"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"text-autospace:no-autospace;}</style>"
             "<script>alert(1)</script>"})) == "x"
    # ``normal`` is the initial value and needs
    # no declaration, so a forged ``normal`` or
    # ``initial`` marker emits nothing.
    assert _emphasized_html(
        "x", frozenset(
            {"text-autospace:normal"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"text-autospace:initial"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"text-autospace:inherit"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"text-autospace:unset"})) == "x"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # The automatic spacing, the punctuation
    # trimming, the fallback ratio, the rendering
    # hint, and the emoji presentation compose:
    # each longhand shows as its own fixed
    # declaration.
    assert _emphasized_html(
        "x", frozenset({"font-variant-emoji:text",
                        "text-rendering:"
                        "optimizeLegibility",
                        "font-size-adjust:0.5",
                        "text-spacing-trim:trim-all",
                        "text-autospace:no-autospace"})) == (
        '<span style="text-autospace: no-autospace">'
        '<span style="text-spacing-trim: trim-all">'
        '<span style="font-size-adjust: 0.5">'
        '<span style="text-rendering: '
        'optimizeLegibility">'
        '<span style="font-variant-emoji: text">'
        "x</span></span></span></span></span>")
