"""EPUB CSS ruby-align: how the book spreads a
ruby annotation against its base when their
lengths differ — flush with the start, centred,
or spread to the edges — flattened to the
browser's own default spacing around it. The
reader now reads ``ruby-align`` from inline
styles and the chapter's stylesheets under the
same cascade as the other stated presentation,
reduced to one canonical
``ruby-align:<alignment>`` entry (only
``start``, ``center``, or ``space-between``,
lowercase however the book cased it) and shown
as the one fixed ``ruby-align`` declaration it
names, on the run and on the rebuilt ruby
group; ``space-around`` is the initial
alignment, so it rides unstated and stating it
— or ``initial`` — only resets an inherited
alignment, while ``inherit``/``unset`` state
nothing and keep the enclosing alignment,
there is no ``normal`` alignment, a multiple
or hostile value states nothing while the
words beside it still show, and no CSS text
reaches the page. The alignment only spreads
a ruby annotation the book itself states; no
annotation is invented."""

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
        '<p>Um <span style="ruby-align: '
        'start">dois</span> e '
        '<span style="ruby-align: '
        'CENTER">três</span> e '
        '<span style="ruby-align: '
        'space-between">quatro</span> e '
        '<span style="ruby-align: space-around">'
        "cinco</span> fim.</p>"
        '<p>antes <ruby style="ruby-align: '
        'center">漢<rt>kan</rt></ruby> depois</p>',
    ))]))
    block, ruby_block = book.chapters[0].blocks
    # The words themselves are never rewritten; only
    # the showing is stated, lowercase however the
    # book cased it. A stated ``space-around`` is
    # the initial alignment and rides unstated
    # (cinco plain).
    assert str(block) == (
        "Um dois e três e quatro e cinco fim.")
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "dois",
         frozenset({"ruby-align:start"})),
        ("EpubEmphasis", "três",
         frozenset({"ruby-align:center"})),
        ("EpubEmphasis", "quatro",
         frozenset({"ruby-align:space-between"})),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="ruby-align: '
            'center">três</span>') in html
    assert ('<span style="ruby-align: '
            'space-between">quatro</span>') in html
    # Stated on the ruby element itself, the
    # alignment rides its base and annotation parts
    # and is shown on the rebuilt group, where it
    # spreads the annotation; the plain text still
    # states the annotation in parentheses.
    assert str(ruby_block) == "antes 漢(kan) depois"
    center = frozenset({"ruby-align:center"})
    assert ruby_parts(ruby_block) == [
        [("base", "漢", center),
         ("annotation", "kan", center)]]
    assert _segments_html(ruby_block.segments) == (
        'antes <ruby style="ruby-align: center">'
        "漢<rt>kan</rt></ruby> depois")


def test_stylesheet_container_links_cells_and_lists():
    book = linked(
        '<div class="ctr"><p>Texto '
        "<ruby>漢<rt>kan</rt></ruby>.</p></div>"
        '<p>Texto <a class="ctr" href="cap1.xhtml">'
        "nota um</a> fim.</p>"
        '<table class="around"><tr class="ctr">'
        "<td>célula um</td>"
        '<td><span class="around">célula um</span></td>'
        "</tr></table>"
        '<ul><li><span class="ctr">item um</span></li>'
        "</ul>",
        ".ctr { ruby-align: center; }"
        ".around { ruby-align: space-around; }")
    block, linked_block, row, item = book.chapters[0].blocks
    # Stated on the container around the prose, the
    # alignment is carried into the paragraph and
    # the ruby group inside it.
    center = frozenset({"ruby-align:center"})
    assert ("EpubEmphasis", "Texto",
            center) in shapes(block)
    assert ruby_parts(block) == [
        [("base", "漢", center),
         ("annotation", "kan", center)]]
    assert ('<ruby style="ruby-align: center">'
            in _segments_html(block.segments))
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um", center)]
    # An alignment stated on the row replaces the
    # table's for its cells; a nearer statement in
    # a cell wins, and a stated ``space-around``
    # there resets back to the initial alignment,
    # riding unstated.
    first, second = row.cells
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula um", center)]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in second.segments] == [
        ("str", "célula um", frozenset())]
    assert ("EpubEmphasis", "item um",
            center) in shapes(item)


def test_cascade_specificity_and_important():
    book = linked(
        '<p>a <span class="x" '
        'style="ruby-align: space-around">1</span> '
        'b <span class="y" '
        'style="ruby-align: space-around">2</span> '
        'c <span class="y" style="ruby-align: '
        'space-around !important">3</span> '
        'd <span>4</span> e <span class="c">5</span> '
        'f <span class="c" id="i">6</span> '
        'g <span style="ruby-align: start; '
        'ruby-align: bogus; '
        'ruby-align: space-between">7</span> '
        'h <span style="ruby-align: center; '
        "background: url(https://example.invalid/x)\">8"
        "</span> fim.</p>",
        ".x { ruby-align: center; }"
        ".y { ruby-align: center !important; }"
        "span { ruby-align: center; }"
        ".c { ruby-align: space-around; }"
        "#i { ruby-align: center; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1, reset to
    # the initial ``space-around`` and so
    # unstated); sheet !important beats a normal
    # inline (2); inline !important beats
    # everything (3). Specificity: element (4),
    # class over element (5), id over class (6).
    # The last valid declaration wins (7); the
    # valid declaration beside a hostile one
    # counts (8).
    center = frozenset({"ruby-align:center"})
    between = frozenset({"ruby-align:space-between"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "2", center),
        ("EpubEmphasis", "4", center),
        ("EpubEmphasis", "6", center),
        ("EpubEmphasis", "7", between),
        ("EpubEmphasis", "8", center),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_space_around_and_initial_reset_and_restore():
    book = linked(
        '<p>a <span class="ctr">1<span class="around">2'
        "</span>3</span> b "
        '<span class="around">'
        '<span style="ruby-align: '
        'space-between">4</span>'
        "</span> c "
        '<span class="ctr">'
        '<span style="ruby-align: initial">5</span>'
        '<span style="ruby-align: inherit">6</span>'
        '<span style="ruby-align: unset">7</span>'
        '<span style="ruby-align: normal">8</span>'
        "</span> fim.</p>",
        ".ctr { ruby-align: center; }"
        ".around { ruby-align: space-around; }")
    block = book.chapters[0].blocks[0]
    # A stated ``space-around`` (2) resets the
    # enclosing ``center`` back to the initial
    # alignment, riding unstated, and the
    # enclosing alignment resumes after it (3); a
    # stated ``space-between`` (4) replaces the
    # inherited alignment rather than stacking
    # with it. ``initial`` (5) states that same
    # ``space-around`` and resets likewise, while
    # ``inherit``/``unset`` (6-7) state nothing,
    # so the enclosing alignment is kept through
    # them — and ``normal`` (8) is not a ruby
    # alignment at all, so it states nothing
    # either and the enclosing alignment stands.
    center = frozenset({"ruby-align:center"})
    between = frozenset({"ruby-align:space-between"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", center),
        ("EpubEmphasis", "3", center),
        ("EpubEmphasis", "4", between),
        ("EpubEmphasis", "678", center),
    ]


def test_composes_with_ruby_position():
    book = linked(
        '<p>a <span style="ruby-position: under; '
        'ruby-align: center">1</span> '
        'b <span style="ruby-align: center; '
        'ruby-position: under">2</span> fim.</p>'
        '<p>antes <ruby style="ruby-position: under; '
        'ruby-align: center">漢<rt>kan</rt></ruby>'
        " depois</p>",
        "")
    block, ruby_block = book.chapters[0].blocks
    # The ruby alignment and the ruby position
    # compose either way round: each longhand
    # shows as its own fixed declaration, and on
    # the rebuilt ruby group both ride the one
    # ``<ruby>`` element.
    stated = frozenset(
        {"ruby-position:under", "ruby-align:center"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", stated),
        ("EpubEmphasis", "2", stated),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="ruby-align: center">'
            '<span style="ruby-position: under">'
            "1</span></span>") in html
    assert ruby_parts(ruby_block) == [
        [("base", "漢", stated),
         ("annotation", "kan", stated)]]
    assert _segments_html(ruby_block.segments) == (
        'antes <ruby style="ruby-position: under; '
        'ruby-align: center">漢<rt>kan</rt></ruby>'
        " depois")


def test_unread_values_state_nothing():
    book = linked(
        '<p>a <span style="ruby-align: '
        'center start">1</span> '
        'b <span style="ruby-align: '
        'center center">2</span> '
        'c <span style="ruby-align: '
        'normal">3</span> '
        'd <span style="ruby-align: '
        'inherit">4</span> '
        'e <span style="ruby-align: '
        'unset">5</span> '
        'f <span style="ruby-align: '
        'revert">6</span> '
        'g <span style="ruby-align: '
        'var(--evil)">7</span> '
        'h <span style="ruby-align: '
        'calc(1)">8</span> '
        'i <span style="ruby-align: '
        'url(https://example.invalid/x)">9</span> '
        "j <span style=\"ruby-align: "
        "'center'\">10</span> "
        'k <span style="-webkit-ruby-align: '
        'center">11</span> '
        'l <span style="ruby-align: '
        'bogus">12</span> fim.</p>'
        '<p class="ctr">m <span style="ruby-align: '
        'normal">13</span> '
        'n <span style="ruby-align: '
        'var(--evil)">14</span> fim.</p>',
        ".ctr { ruby-align: center; }")
    first, second = book.chapters[0].blocks
    # Two alignments, an alignment twice,
    # ``normal`` (not a ruby alignment),
    # inherit/unset/revert, a quoted or
    # functional value, a vendor-prefixed
    # spelling, and an unknown value state
    # nothing (1-12 plain text).
    assert [shape for shape in shapes(first)
            if shape[0] == "EpubEmphasis"] == []
    # An unread value states nothing at all: the
    # enclosing ``center`` alignment stands
    # through it (13-14).
    assert shapes(second) == [
        ("EpubEmphasis",
         "m 13 n 14 fim.",
         frozenset({"ruby-align:center"}))]
    html = (_segments_html(first.segments)
            + _segments_html(second.segments))
    assert "var(" not in html and "url(" not in html
    assert "example.invalid" not in html
    assert "bogus" not in html
    assert "-webkit" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.ctr { ruby-align: center; }"
            "</style></head><body>"
            '<p>Um <span class="ctr">1</span> e '
            '<ruby class="ctr">漢<rt>kan</rt></ruby> e '
            '<span class="ctr">a<span '
            'style="ruby-align: space-around">b'
            "</span>c</span> e "
            '<span class="ctr">d<span '
            'style="ruby-align: initial">e'
            "</span>f</span> e "
            '<span class="ctr"><span '
            'style="ruby-align: inherit">g</span></span> e '
            '<span class="ctr"><span '
            'style="ruby-align: normal">h</span></span> fim'
            '<p>Sem fechar <span class="ctr">2 aberta'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    center = frozenset({"ruby-align:center"})
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", center),
        ("EpubEmphasis", "a", center),
        ("EpubEmphasis", "c", center),
        # ``initial`` states the initial
        # ``space-around``, so e resets unstated
        # between d and f.
        ("EpubEmphasis", "d", center),
        ("EpubEmphasis", "f", center),
        ("EpubEmphasis", "g", center),
        # ``normal`` is not a ruby alignment, so
        # h keeps the enclosing ``center``.
        ("EpubEmphasis", "h", center),
    ]
    assert ruby_parts(blocks[0]) == [
        [("base", "漢", center),
         ("annotation", "kan", center)]]
    assert ('<ruby style="ruby-align: center">'
            in _segments_html(blocks[0].segments))
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "2 aberta", center)
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the alignment: a
    # hand-built run can only ever produce the
    # canonical declaration, several stated
    # alignments get the first usable one in
    # sorted order, and a multiple or hostile
    # kind is never emitted, while each alignment
    # is emitted as stated however it was cased;
    # the initial ``space-around`` needs no
    # declaration.
    assert _emphasized_html(
        "x", frozenset(
            {"ruby-align:center", "evil"})) == (
        '<span style="ruby-align: center">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"ruby-align:SPACE-BETWEEN"})) == (
        '<span style="ruby-align: '
        'space-between">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"ruby-align:start",
             "ruby-align:center"})) == (
        '<span style="ruby-align: center">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"ruby-align:center start"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"ruby-align:center center"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"ruby-align:center;}</style>"
             "<script>alert(1)</script>"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"ruby-align:space-around"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"ruby-align:initial"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"ruby-align:normal"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"ruby-align:inherit"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"ruby-align:unset"})) == "x"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # A hand-built ruby group likewise: the base
    # part's carried alignment is shown on the
    # group, a forged marker value never reaches
    # the page, and a group with no base falls
    # back to the annotation's alignment.
    def group(base_marker, annotation_marker=""):
        base = EpubEmphasis("漢", frozenset())
        base.emphasis = frozenset(
            {base_marker} if base_marker else set())
        annotation = EpubEmphasis("kan", frozenset())
        annotation.emphasis = frozenset(
            {annotation_marker} if annotation_marker
            else set())
        return EpubRuby(parts=[("base", base),
                               ("annotation", annotation)])

    assert _segments_html([group("ruby-align:center")]) == (
        '<ruby style="ruby-align: center">'
        "漢<rt>kan</rt></ruby>")
    assert _segments_html(
        [group("ruby-align:center;}</style>"
               "<script>alert(1)</script>")]) == (
        "<ruby>漢<rt>kan</rt></ruby>")
    assert _segments_html(
        [group("ruby-align:space-around")]) == (
        "<ruby>漢<rt>kan</rt></ruby>")
    # The base's alignment wins over a differing
    # annotation's: the container's inherited
    # alignment is the one that spreads it.
    assert _segments_html(
        [group("ruby-align:center",
               "ruby-align:start")]) == (
        '<ruby style="ruby-align: center">'
        "漢<rt>kan</rt></ruby>")
    stray = EpubEmphasis("kan", frozenset())
    stray.emphasis = frozenset({"ruby-align:center"})
    assert _segments_html(
        [EpubRuby(parts=[("annotation", stray)])]) == (
        '<ruby style="ruby-align: center">'
        "<rt>kan</rt></ruby>")
    # Position and alignment compose on the
    # group, and a forged alignment beside a
    # valid position leaves the position showing
    # on its own.
    both = EpubEmphasis("漢", frozenset())
    both.emphasis = frozenset(
        {"ruby-position:under", "ruby-align:center"})
    annotation = EpubEmphasis("kan", frozenset())
    assert _segments_html(
        [EpubRuby(parts=[("base", both),
                         ("annotation", annotation)])]) == (
        '<ruby style="ruby-position: under; '
        'ruby-align: center">漢<rt>kan</rt></ruby>')
    forged = EpubEmphasis("漢", frozenset())
    forged.emphasis = frozenset(
        {"ruby-position:under",
         "ruby-align:center;}</style>"
         "<script>alert(1)</script>"})
    assert _segments_html(
        [EpubRuby(parts=[("base", forged),
                         ("annotation", annotation)])]) == (
        '<ruby style="ruby-position: under">'
        "漢<rt>kan</rt></ruby>")
    # The ruby alignment, the ruby position, the
    # rendering hint, the emoji presentation, and
    # the small caps compose: each longhand shows
    # as its own fixed declaration.
    assert _emphasized_html(
        "x", frozenset({"small-caps",
                        "font-variant-emoji:text",
                        "text-rendering:"
                        "optimizeLegibility",
                        "ruby-position:under",
                        "ruby-align:center"})) == (
        '<span style="ruby-align: center">'
        '<span style="ruby-position: under">'
        '<span style="text-rendering: '
        'optimizeLegibility">'
        '<span style="font-variant-emoji: text">'
        '<span style="font-variant-caps: small-caps">'
        "x</span></span></span></span></span>")
