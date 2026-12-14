"""EPUB CSS ruby-position: where the book sets a
ruby annotation against its base — below it,
between its characters, or over/under with a
stated side — flattened to the browser's own
default over the base. The reader now reads
``ruby-position`` from inline styles and the
chapter's stylesheets under the same cascade
as the other stated presentation, reduced to
one canonical ``ruby-position:<position>``
entry (only ``under``, ``inter-character``,
``over left``, ``over right``, ``under left``,
or ``under right``, in canonical order however
the book ordered or cased them) and shown as
the one fixed ``ruby-position`` declaration it
names, on the run and on the rebuilt ruby
group; ``over`` alone is the initial position,
so it rides unstated and stating it — or
``initial`` — only resets an inherited
position, while ``inherit``/``unset`` state
nothing and keep the enclosing position, a
multiple or hostile value states nothing while
the words beside it still show, and no CSS
text reaches the page. The position only
places a ruby annotation the book itself
states; no annotation is invented."""

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import EpubEmphasis, EpubRuby
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def ruby_parts(block):
    return [
        [(role, getattr(part, "text", part),
          getattr(part, "emphasis", frozenset()))
         for role, part in segment.parts]
        for segment in block.segments
        if isinstance(segment, EpubRuby)]


def test_inline_values():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Um <span style="ruby-position: '
        'under">dois</span> e '
        '<span style="ruby-position: '
        'INTER-CHARACTER">três</span> e '
        '<span style="ruby-position: '
        'right over">quatro</span> e '
        '<span style="ruby-position: '
        'under  LEFT">cinco</span> e '
        '<span style="ruby-position: over">'
        "seis</span> fim.</p>"
        '<p>antes <ruby style="ruby-position: '
        'under">漢<rt>kan</rt></ruby> depois</p>',
    ))]))
    block, ruby_block = book.chapters[0].blocks
    # The words themselves are never rewritten; only
    # the showing is stated, in canonical order
    # however the book ordered or cased it. A
    # stated ``over`` alone is the initial
    # position and rides unstated (seis plain).
    assert str(block) == (
        "Um dois e três e quatro e cinco e seis fim.")
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "dois",
         frozenset({"ruby-position:under"})),
        ("EpubEmphasis", "três",
         frozenset({"ruby-position:inter-character"})),
        ("EpubEmphasis", "quatro",
         frozenset({"ruby-position:over right"})),
        ("EpubEmphasis", "cinco",
         frozenset({"ruby-position:under left"})),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="ruby-position: '
            'under">dois</span>') in html
    assert ('<span style="ruby-position: '
            'over right">quatro</span>') in html
    # Stated on the ruby element itself, the
    # position rides its base and annotation parts
    # and is shown on the rebuilt group, where it
    # places the annotation; the plain text still
    # states the annotation in parentheses.
    assert str(ruby_block) == "antes 漢(kan) depois"
    under = frozenset({"ruby-position:under"})
    assert ruby_parts(ruby_block) == [
        [("base", "漢", under),
         ("annotation", "kan", under)]]
    assert _segments_html(ruby_block.segments) == (
        'antes <ruby style="ruby-position: under">'
        "漢<rt>kan</rt></ruby> depois")


def test_stylesheet_container_links_cells_and_lists():
    book = linked(
        '<div class="und"><p>Texto '
        "<ruby>漢<rt>kan</rt></ruby>.</p></div>"
        '<p>Texto <a class="und" href="cap1.xhtml">'
        "nota um</a> fim.</p>"
        '<table class="ovr"><tr class="und">'
        "<td>célula um</td>"
        '<td><span class="ovr">célula um</span></td>'
        "</tr></table>"
        '<ul><li><span class="und">item um</span></li>'
        "</ul>",
        ".und { ruby-position: under; }"
        ".ovr { ruby-position: over; }")
    block, linked_block, row, item = book.chapters[0].blocks
    # Stated on the container around the prose, the
    # position is carried into the paragraph and
    # the ruby group inside it.
    under = frozenset({"ruby-position:under"})
    assert ("EpubEmphasis", "Texto",
            under) in shapes(block)
    assert ruby_parts(block) == [
        [("base", "漢", under),
         ("annotation", "kan", under)]]
    assert ('<ruby style="ruby-position: under">'
            in _segments_html(block.segments))
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um", under)]
    # A position stated on the row replaces the
    # table's for its cells; a nearer statement in
    # a cell wins, and a stated ``over`` there
    # resets back to the initial position, riding
    # unstated.
    first, second = row.cells
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula um", under)]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in second.segments] == [
        ("str", "célula um", frozenset())]
    assert ("EpubEmphasis", "item um",
            under) in shapes(item)


def test_cascade_specificity_and_important():
    book = linked(
        '<p>a <span class="x" '
        'style="ruby-position: over">1</span> '
        'b <span class="y" '
        'style="ruby-position: over">2</span> '
        'c <span class="y" style="ruby-position: '
        'over !important">3</span> '
        'd <span>4</span> e <span class="c">5</span> '
        'f <span class="c" id="i">6</span> '
        'g <span style="ruby-position: under; '
        'ruby-position: bogus; '
        'ruby-position: inter-character">7</span> '
        'h <span style="ruby-position: under; '
        "background: url(https://example.invalid/x)\">8"
        "</span> fim.</p>",
        ".x { ruby-position: under; }"
        ".y { ruby-position: under !important; }"
        "span { ruby-position: under; }"
        ".c { ruby-position: over; }"
        "#i { ruby-position: under; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1, reset to
    # the initial ``over`` and so unstated); sheet
    # !important beats a normal inline (2); inline
    # !important beats everything (3).
    # Specificity: element (4), class over element
    # (5), id over class (6). The last valid
    # declaration wins (7); the valid declaration
    # beside a hostile one counts (8).
    under = frozenset({"ruby-position:under"})
    inter = frozenset({"ruby-position:inter-character"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "2", under),
        ("EpubEmphasis", "4", under),
        ("EpubEmphasis", "6", under),
        ("EpubEmphasis", "7", inter),
        ("EpubEmphasis", "8", under),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_over_and_initial_reset_and_restore():
    book = linked(
        '<p>a <span class="und">1<span class="ovr">2'
        "</span>3</span> b "
        '<span class="ovr">'
        '<span style="ruby-position: '
        'inter-character">4</span>'
        "</span> c "
        '<span class="und">'
        '<span style="ruby-position: initial">5</span>'
        '<span style="ruby-position: inherit">6</span>'
        '<span style="ruby-position: unset">7</span>'
        "</span> fim.</p>",
        ".und { ruby-position: under; }"
        ".ovr { ruby-position: over; }")
    block = book.chapters[0].blocks[0]
    # A stated ``over`` (2) resets the enclosing
    # ``under`` back to the initial position,
    # riding unstated, and the enclosing position
    # resumes after it (3); a stated
    # ``inter-character`` (4) replaces the
    # inherited position rather than stacking with
    # it. ``initial`` (5) states that same
    # ``over`` and resets likewise, while
    # ``inherit``/``unset`` (6-7) state nothing,
    # so the enclosing position is kept through
    # them.
    under = frozenset({"ruby-position:under"})
    inter = frozenset({"ruby-position:inter-character"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", under),
        ("EpubEmphasis", "3", under),
        ("EpubEmphasis", "4", inter),
        ("EpubEmphasis", "67", under),
    ]


def test_composes_with_other_stated_presentation():
    book = linked(
        '<p>a <span style="text-rendering: '
        'geometricPrecision; '
        'ruby-position: under">1</span> '
        'b <span style="ruby-position: under; '
        'text-rendering: geometricPrecision">2</span>'
        " fim.</p>",
        "")
    block = book.chapters[0].blocks[0]
    # The ruby position and the rendering hint
    # compose either way round: each longhand
    # shows as its own fixed declaration.
    stated = frozenset(
        {"text-rendering:geometricPrecision",
         "ruby-position:under"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", stated),
        ("EpubEmphasis", "2", stated),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="ruby-position: under">'
            '<span style="text-rendering: '
            'geometricPrecision">'
            "1</span></span>") in html


def test_unread_values_state_nothing():
    book = linked(
        '<p>a <span style="ruby-position: '
        'over under">1</span> '
        'b <span style="ruby-position: '
        'under under">2</span> '
        'c <span style="ruby-position: '
        'left">3</span> '
        'd <span style="ruby-position: '
        'inter-character left">4</span> '
        'e <span style="ruby-position: '
        'alternate">5</span> '
        'f <span style="ruby-position: '
        'inherit">6</span> '
        'g <span style="ruby-position: '
        'unset">7</span> '
        'h <span style="ruby-position: '
        'revert">8</span> '
        'i <span style="ruby-position: '
        'var(--evil)">9</span> '
        'j <span style="ruby-position: '
        'calc(1)">10</span> '
        'k <span style="ruby-position: '
        'url(https://example.invalid/x)">11</span> '
        "l <span style=\"ruby-position: "
        "'under'\">12</span> "
        'm <span style="-webkit-ruby-position: '
        'under">13</span> '
        'n <span style="ruby-position: '
        'bogus">14</span> fim.</p>'
        '<p class="und">o <span style="ruby-position: '
        'over under">15</span> '
        'p <span style="ruby-position: '
        'var(--evil)">16</span> fim.</p>',
        ".und { ruby-position: under; }")
    first, second = book.chapters[0].blocks
    # Two conflicting positions, a keyword twice,
    # a lone side, ``inter-character`` beside a
    # side, ``alternate``, inherit/unset/revert,
    # a quoted or functional value, a
    # vendor-prefixed spelling, and an unknown
    # value state nothing (1-14 plain text).
    assert [shape for shape in shapes(first)
            if shape[0] == "EpubEmphasis"] == []
    # An unread value states nothing at all: the
    # enclosing ``under`` position stands through
    # it (15-16).
    assert shapes(second) == [
        ("EpubEmphasis",
         "o 15 p 16 fim.",
         frozenset({"ruby-position:under"}))]
    html = (_segments_html(first.segments)
            + _segments_html(second.segments))
    assert "var(" not in html and "url(" not in html
    assert "example.invalid" not in html
    assert "bogus" not in html
    assert "-webkit" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.und { ruby-position: under; }"
            "</style></head><body>"
            '<p>Um <span class="und">1</span> e '
            '<ruby class="und">漢<rt>kan</rt></ruby> e '
            '<span class="und">a<span '
            'style="ruby-position: over">b'
            "</span>c</span> e "
            '<span class="und">d<span '
            'style="ruby-position: initial">e'
            "</span>f</span> e "
            '<span class="und"><span '
            'style="ruby-position: inherit">g</span></span> fim'
            '<p>Sem fechar <span class="und">2 aberta'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    under = frozenset({"ruby-position:under"})
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", under),
        ("EpubEmphasis", "a", under),
        ("EpubEmphasis", "c", under),
        # ``initial`` states the initial ``over``,
        # so e resets unstated between d and f.
        ("EpubEmphasis", "d", under),
        ("EpubEmphasis", "f", under),
        ("EpubEmphasis", "g", under),
    ]
    assert ruby_parts(blocks[0]) == [
        [("base", "漢", under),
         ("annotation", "kan", under)]]
    assert ('<ruby style="ruby-position: under">'
            in _segments_html(blocks[0].segments))
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "2 aberta", under)
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the position: a
    # hand-built run can only ever produce the
    # canonical declaration, several stated
    # positions get the first usable one in sorted
    # order, and a multiple or hostile kind is
    # never emitted, while each position is
    # emitted as stated in canonical order however
    # it was ordered or cased; the initial
    # ``over`` needs no declaration.
    assert _emphasized_html(
        "x", frozenset(
            {"ruby-position:under", "evil"})) == (
        '<span style="ruby-position: under">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"ruby-position:RIGHT  OVER"})) == (
        '<span style="ruby-position: '
        'over right">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"ruby-position:under",
             "ruby-position:inter-character"})) == (
        '<span style="ruby-position: '
        'inter-character">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"ruby-position:over under"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"ruby-position:under under"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"ruby-position:under;}</style>"
             "<script>alert(1)</script>"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"ruby-position:over"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"ruby-position:initial"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"ruby-position:inherit"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"ruby-position:unset"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"ruby-position:left"})) == "x"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # A hand-built ruby group likewise: the base
    # part's carried position is shown on the
    # group, a forged marker value never reaches
    # the page, and a group with no base falls
    # back to the annotation's position.
    def group(base_marker, annotation_marker=""):
        base = EpubEmphasis("漢", frozenset())
        base.emphasis = frozenset({base_marker})
        annotation = EpubEmphasis("kan", frozenset())
        annotation.emphasis = frozenset(
            {annotation_marker} if annotation_marker
            else set())
        return EpubRuby(parts=[("base", base),
                               ("annotation", annotation)])

    assert _segments_html([group("ruby-position:under")]) == (
        '<ruby style="ruby-position: under">'
        "漢<rt>kan</rt></ruby>")
    assert _segments_html(
        [group("ruby-position:under;}</style>"
               "<script>alert(1)</script>")]) == (
        "<ruby>漢<rt>kan</rt></ruby>")
    assert _segments_html([group("ruby-position:over")]) == (
        "<ruby>漢<rt>kan</rt></ruby>")
    # The base's position wins over a differing
    # annotation's: the container's inherited
    # position is the one that places it.
    assert _segments_html(
        [group("ruby-position:under",
               "ruby-position:inter-character")]) == (
        '<ruby style="ruby-position: under">'
        "漢<rt>kan</rt></ruby>")
    stray = EpubEmphasis("kan", frozenset())
    stray.emphasis = frozenset({"ruby-position:under"})
    assert _segments_html(
        [EpubRuby(parts=[("annotation", stray)])]) == (
        '<ruby style="ruby-position: under">'
        "<rt>kan</rt></ruby>")
    # The ruby position, the rendering hint, the
    # emoji presentation, and the small caps
    # compose: each longhand shows as its own
    # fixed declaration.
    assert _emphasized_html(
        "x", frozenset({"small-caps",
                        "font-variant-emoji:text",
                        "text-rendering:"
                        "optimizeLegibility",
                        "ruby-position:under"})) == (
        '<span style="ruby-position: under">'
        '<span style="text-rendering: '
        'optimizeLegibility">'
        '<span style="font-variant-emoji: text">'
        '<span style="font-variant-caps: small-caps">'
        "x</span></span></span></span>")
