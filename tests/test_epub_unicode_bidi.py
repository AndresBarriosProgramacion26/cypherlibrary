"""EPUB CSS unicode-bidi: how a passage
takes part in the bidirectional ordering
of mixed-direction text, flattened to
whatever the reader's browser chooses.
The reader now reads ``unicode-bidi``
from inline styles and the chapter's
stylesheets under the same cascade as
the other stated presentation, reduced
to one canonical
``unicode-bidi:<value>`` entry (only
``embed``, ``isolate``,
``bidi-override``, ``isolate-override``,
or ``plaintext``, lowercase however the
book cased it) and shown as the one
fixed ``unicode-bidi`` declaration it
names; ``normal`` is the initial value
and rides unstated — a stated
``initial`` stating that same
``normal`` again, and ``unset`` too,
as the property does not inherit — so
a passage stated back to ``normal``
inside one stated ``isolate`` keeps its
own ordering by stating nothing, while
``inherit`` states nothing and keeps
the carried enclosing value, a keyword
beside another, a keyword twice, and a
hostile value state nothing while the
words beside it still show, and no CSS
text reaches the page. The value only
governs the bidirectional ordering of
mixed-direction text, so in
single-direction text it changes
nothing shown, no shorthand is read as
resetting it, and the ``<bdi>``/``<bdo>``
elements are still not read.
"""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_inline_values():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Um <span style="unicode-bidi: '
        'embed">dois</span> e '
        '<span style="unicode-bidi: '
        'ISOLATE">três</span> e '
        '<span style="unicode-bidi: '
        'bidi-override">quatro</span> e '
        '<span style="unicode-bidi: '
        'isolate-override">cinco</span> e '
        '<span style="unicode-bidi: '
        'plaintext">seis</span> e '
        '<span style="unicode-bidi: normal">'
        "sete</span> e "
        '<span style="unicode-bidi: INITIAL">'
        "oito</span> e "
        '<span style="unicode-bidi: unset">'
        "nove</span> e "
        "<bdi>dez</bdi> e "
        '<bdo dir="rtl">onze</bdo> fim.</p>',
    ))]))
    block = book.chapters[0].blocks[0]
    # The words themselves are never rewritten; only
    # the ordering is stated, lowercase however the
    # book cased it. A stated ``normal`` rides
    # unstated: it is the initial value, and a
    # stated ``initial`` — or ``unset``, as the
    # property does not inherit — states that same
    # ``normal`` again, so none of those passages
    # carries an entry. The ``<bdi>``/``<bdo>``
    # elements are not read either: neither their
    # isolation/override nor the ``dir`` on
    # ``<bdo>`` is honoured (documented limit).
    assert str(block) == (
        "Um dois e três e quatro e cinco e seis e "
        "sete e oito e nove e dez e onze fim.")
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "dois",
         frozenset({"unicode-bidi:embed"})),
        ("EpubEmphasis", "três",
         frozenset({"unicode-bidi:isolate"})),
        ("EpubEmphasis", "quatro",
         frozenset({"unicode-bidi:bidi-override"})),
        ("EpubEmphasis", "cinco",
         frozenset(
             {"unicode-bidi:isolate-override"})),
        ("EpubEmphasis", "seis",
         frozenset({"unicode-bidi:plaintext"})),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="unicode-bidi: '
            'isolate">três</span>') in html
    assert ('<span style="unicode-bidi: '
            'plaintext">seis</span>') in html
    assert "unicode-bidi: normal" not in html


def test_stylesheet_container_links_cells_and_lists():
    book = linked(
        '<div class="iso"><p>Texto um.</p></div>'
        '<p>Texto <a class="iso" href="cap1.xhtml">'
        "nota um</a> fim.</p>"
        '<table class="nor"><tr class="iso">'
        "<td>célula um</td>"
        '<td><span class="nor">célula um</span></td>'
        "</tr></table>"
        '<ul><li><span class="iso">item um</span></li>'
        "</ul>",
        ".iso { unicode-bidi: isolate; }"
        ".nor { unicode-bidi: normal; }")
    block, linked_block, row, item = book.chapters[0].blocks
    # Stated on the container around the prose, the
    # value is carried into the paragraph inside,
    # though the property does not inherit: the
    # runs inside the element stating it are that
    # element's words, until it closes.
    assert ("EpubEmphasis", "Texto um.",
            frozenset({"unicode-bidi:isolate"})
            ) in shapes(block)
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um",
         frozenset({"unicode-bidi:isolate"}))]
    # A value stated on the row replaces the
    # table's for its cells; a nearer statement in a
    # cell wins, ``normal`` resetting the row's
    # value back to unstated.
    first, second = row.cells
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula um",
         frozenset({"unicode-bidi:isolate"}))]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in second.segments] == [
        ("str", "célula um", frozenset())]
    assert ("EpubEmphasis", "item um",
            frozenset({"unicode-bidi:isolate"})
            ) in shapes(item)


def test_cascade_specificity_and_important():
    book = linked(
        '<p>a <span class="x" '
        'style="unicode-bidi: normal">1</span> '
        'b <span class="y" '
        'style="unicode-bidi: normal">2</span> '
        'c <span class="y" style="unicode-bidi: '
        'normal !important">3</span> '
        'd <span>4</span> e <span class="c">5</span> '
        'f <span class="c" id="i">6</span> '
        'g <span style="unicode-bidi: isolate; '
        'unicode-bidi: bogus; '
        'unicode-bidi: normal">7</span> '
        'h <span style="unicode-bidi: isolate; '
        "background: url(https://example.invalid/x)\">8"
        "</span> fim.</p>",
        ".x { unicode-bidi: isolate; }"
        ".y { unicode-bidi: isolate "
        "!important; }"
        "span { unicode-bidi: isolate; }"
        ".c { unicode-bidi: normal; }"
        "#i { unicode-bidi: isolate; }")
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
    iso = frozenset({"unicode-bidi:isolate"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "2", iso),
        ("EpubEmphasis", "4", iso),
        ("EpubEmphasis", "6", iso),
        ("EpubEmphasis", "8", iso),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_normal_replaces_and_restores():
    book = linked(
        '<p>a <span class="iso">1<span class="nor">2'
        "</span>3</span> b "
        '<span class="nor">'
        '<span style="unicode-bidi: '
        'bidi-override">4</span>'
        "</span> c "
        '<span class="iso">'
        '<span style="unicode-bidi: inherit">5</span>'
        '<span style="unicode-bidi: initial">6</span>'
        '<span style="unicode-bidi: unset">7</span>'
        '<span style="unicode-bidi: embed">8</span>'
        "</span> fim.</p>",
        ".iso { unicode-bidi: isolate; }"
        ".nor { unicode-bidi: normal; }")
    block = book.chapters[0].blocks[0]
    # A stated ``normal`` (2) is the explicit reset
    # inside the passage stated ``isolate``,
    # riding unstated, and the enclosing value
    # resumes after it (3); a stated
    # ``bidi-override`` (4) replaces the carried
    # value rather than stacking with it.
    # ``inherit`` (5) states nothing, so the
    # carried enclosing value is kept through it,
    # while ``initial`` (6) and ``unset`` (7) —
    # the initial value again, as the property
    # does not inherit — reset it, and a stated
    # ``embed`` (8) replaces it.
    iso = frozenset({"unicode-bidi:isolate"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", iso),
        ("EpubEmphasis", "3", iso),
        ("EpubEmphasis", "4",
         frozenset({"unicode-bidi:bidi-override"})),
        ("EpubEmphasis", "5", iso),
        ("EpubEmphasis", "8",
         frozenset({"unicode-bidi:embed"})),
    ]
    assert ("str", "2", frozenset()) in shapes(block)
    # 6 and 7 are adjacent plain text, so they
    # merge into one run.
    assert ("str", "67", frozenset()) in shapes(block)


def test_composes_with_other_stated_presentation():
    book = linked(
        '<p>a <span style="direction: rtl; '
        'unicode-bidi: isolate-override; '
        'text-autospace: no-autospace">1</span> '
        'b <span style="text-autospace: no-autospace; '
        'unicode-bidi: isolate-override; '
        'direction: rtl">2</span>'
        " fim.</p>",
        "")
    block = book.chapters[0].blocks[0]
    # The bidirectional isolation, the direction it
    # acts on, and the automatic spacing compose
    # either way round: each longhand shows as its
    # own fixed declaration.
    stated = frozenset(
        {"rtl",
         "text-autospace:no-autospace",
         "unicode-bidi:isolate-override"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", stated),
        ("EpubEmphasis", "2", stated),
    ]
    html = _segments_html(block.segments)
    assert ('<span dir="rtl">'
            '<span style="unicode-bidi: '
            'isolate-override">'
            '<span style="text-autospace: '
            'no-autospace">1</span></span></span>'
            ) in html


def test_unread_values_state_nothing():
    book = linked(
        '<p>a <span style="unicode-bidi: '
        'isolate isolate">1</span> '
        'b <span style="unicode-bidi: '
        'isolate embed">2</span> '
        'c <span style="unicode-bidi: '
        'normal isolate">3</span> '
        'd <span style="unicode-bidi: '
        'inherit">4</span> '
        'e <span style="unicode-bidi: '
        'revert">5</span> '
        'f <span style="unicode-bidi: '
        'revert-layer">6</span> '
        'g <span style="unicode-bidi: '
        'var(--evil)">7</span> '
        'h <span style="unicode-bidi: '
        'calc(1)">8</span> '
        'i <span style="unicode-bidi: '
        'url(https://example.invalid/x)">9</span> '
        "j <span style=\"unicode-bidi: "
        "'isolate'\">10</span> "
        'k <span style="-webkit-unicode-bidi: '
        'isolate">11</span> '
        'l <span style="unicode-bidi: '
        'bogus">12</span> fim.</p>'
        '<p class="iso">m <span style="unicode-bidi: '
        'var(--evil)">13</span> '
        'n <span style="unicode-bidi: '
        'unset">14</span> '
        'o <span style="unicode-bidi: '
        'inherit">15</span> fim.</p>',
        ".iso { unicode-bidi: isolate; }")
    first, second = book.chapters[0].blocks
    # A keyword twice, a keyword beside another,
    # inherit/revert/revert-layer, a quoted or
    # functional value, a vendor-prefixed spelling,
    # and an unknown keyword state nothing (1-12
    # plain text).
    assert [shape for shape in shapes(first)
            if shape[0] == "EpubEmphasis"] == []
    # An unread value states nothing at all: the
    # enclosing ``isolate`` value stands through
    # it (13) and through ``inherit`` (15), while
    # the ``unset`` between them (14) states the
    # initial ``normal``, riding unstated, as the
    # property does not inherit.
    assert shapes(second) == [
        ("EpubEmphasis", "m 13 n",
         frozenset({"unicode-bidi:isolate"})),
        ("str", " 14", frozenset()),
        ("str", " ", frozenset()),
        ("EpubEmphasis", "o 15 fim.",
         frozenset({"unicode-bidi:isolate"}))]
    html = (_segments_html(first.segments)
            + _segments_html(second.segments))
    assert "var(" not in html and "url(" not in html
    assert "example.invalid" not in html
    assert "bogus" not in html
    assert "-webkit" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.iso { unicode-bidi: "
            "isolate; }"
            "</style></head><body>"
            '<p>Um <span class="iso">1</span> e '
            '<span class="iso">a<span '
            'style="unicode-bidi: normal">b'
            "</span>c</span> e "
            '<span class="iso">d<span '
            'style="unicode-bidi: '
            'bidi-override">e'
            "</span>f</span> e "
            '<span class="iso"><span '
            'style="unicode-bidi: inherit">g</span>'
            '<span style="unicode-bidi: unset">h</span>'
            "</span> fim"
            '<p>Sem fechar <span class="iso">2 aberta'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    iso = frozenset({"unicode-bidi:isolate"})
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", iso),
        ("EpubEmphasis", "a", iso),
        # ``normal`` states the initial value
        # again, riding unstated, so the enclosing
        # ``isolate`` is reset through it (b,
        # plain text) and resumes after it (c); a
        # stated ``bidi-override`` (e) replaces it.
        ("EpubEmphasis", "c", iso),
        ("EpubEmphasis", "d", iso),
        ("EpubEmphasis", "e",
         frozenset({"unicode-bidi:bidi-override"})),
        ("EpubEmphasis", "f", iso),
        # ``inherit`` (g) keeps the carried value;
        # ``unset`` (h) resets it to the initial
        # ``normal``, as the property does not
        # inherit.
        ("EpubEmphasis", "g", iso),
    ]
    assert ("str", "b", frozenset()) in shapes(blocks[0])
    assert ("str", "h", frozenset()) in shapes(blocks[0])
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "2 aberta", iso)
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the value: a hand-built
    # run can only ever produce the canonical
    # declaration, several stated values get the
    # first usable one in sorted order, and a
    # keyword beside another, a keyword twice, and
    # a hostile kind are never emitted, while each
    # value is emitted as stated, lowercase however
    # it was cased or padded.
    assert _emphasized_html(
        "x", frozenset(
            {"unicode-bidi:isolate",
             "evil"})) == (
        '<span style="unicode-bidi: '
        'isolate">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"unicode-bidi: ISOLATE-OVERRIDE "})) == (
        '<span style="unicode-bidi: '
        'isolate-override">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"unicode-bidi:plaintext",
             "unicode-bidi:embed"})) == (
        '<span style="unicode-bidi: '
        'embed">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"unicode-bidi:isolate embed"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"unicode-bidi:isolate isolate"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"unicode-bidi:isolate;}</style>"
             "<script>alert(1)</script>"})) == "x"
    # ``normal`` is the initial value and needs
    # no declaration, so a forged ``normal``,
    # ``initial``, or ``unset`` marker emits
    # nothing, and neither does ``inherit``.
    assert _emphasized_html(
        "x", frozenset(
            {"unicode-bidi:normal"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"unicode-bidi:initial"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"unicode-bidi:unset"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"unicode-bidi:inherit"})) == "x"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # The bidirectional isolation, the automatic
    # spacing, the punctuation trimming, and the
    # fallback ratio compose: each longhand shows
    # as its own fixed declaration.
    assert _emphasized_html(
        "x", frozenset({"font-size-adjust:0.5",
                        "text-spacing-trim:trim-all",
                        "text-autospace:no-autospace",
                        "unicode-bidi:isolate"})) == (
        '<span style="unicode-bidi: isolate">'
        '<span style="text-autospace: no-autospace">'
        '<span style="text-spacing-trim: trim-all">'
        '<span style="font-size-adjust: 0.5">'
        "x</span></span></span></span>")
