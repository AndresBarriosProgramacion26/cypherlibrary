"""EPUB CSS ruby-overhang: whether the book
lets a ruby annotation wider than its base
overhang the words beside it — kept over its
own base, or allowed to overhang — flattened
to the browser's own default overhang. The
reader now reads ``ruby-overhang`` from
inline styles and the chapter's stylesheets
under the same cascade as the other stated
presentation, reduced to one canonical
``ruby-overhang:<value>`` entry (only
``none``, lowercase however the book cased
it) and shown as the one fixed
``ruby-overhang`` declaration it names, on
the run and on the rebuilt ruby group;
``auto`` is the initial value, so it rides
unstated and stating it — or ``initial`` —
only resets an inherited value, while
``inherit``/``unset`` state nothing and keep
the enclosing value, there is no ``normal``
overhang, a multiple or hostile value states
nothing while the words beside it still
show, and no CSS text reaches the page. The
value only bounds a ruby annotation the book
itself states; no annotation is invented."""

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import EpubEmphasis, EpubRuby
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book

NONE = frozenset({"ruby-overhang:none"})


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
        '<p>Um <span style="ruby-overhang: '
        'none">dois</span> e '
        '<span style="ruby-overhang: '
        'NONE">três</span> e '
        '<span style="ruby-overhang: auto">'
        "quatro</span> fim.</p>",
    ))]))
    block = book.chapters[0].blocks[0]
    # The words themselves are never rewritten;
    # only the showing is stated, lowercase
    # however the book cased it. A stated
    # ``auto`` is the initial value and rides
    # unstated (quatro plain), so the plain
    # text and search see the same words.
    assert str(block) == "Um dois e três e quatro fim."
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "dois", NONE),
        ("EpubEmphasis", "três", NONE),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="ruby-overhang: '
            'none">três</span>') in html
    assert "quatro" in html
    assert html.count("ruby-overhang") == 2


def test_inline_on_ruby_element():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>antes <ruby style="ruby-overhang: '
        'none">漢<rt>kan</rt></ruby> depois</p>',
    ))]))
    block = book.chapters[0].blocks[0]
    # Stated on the ruby element itself, the
    # value rides its base and annotation parts
    # and is shown on the rebuilt group, where
    # it bounds the annotation; the plain text
    # still states the annotation in
    # parentheses.
    assert str(block) == "antes 漢(kan) depois"
    assert ruby_parts(block) == [
        [("base", "漢", NONE),
         ("annotation", "kan", NONE)]]
    assert _segments_html(block.segments) == (
        'antes <ruby style="ruby-overhang: none">'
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
        ".ctr { ruby-overhang: none; }"
        ".around { ruby-overhang: auto; }")
    block, linked_block, row, item = book.chapters[0].blocks
    # Stated on the container around the prose,
    # the value is carried into the paragraph
    # and the ruby group inside it.
    assert ("EpubEmphasis", "Texto", NONE) in shapes(block)
    assert ruby_parts(block) == [
        [("base", "漢", NONE),
         ("annotation", "kan", NONE)]]
    assert ('<ruby style="ruby-overhang: none">'
            in _segments_html(block.segments))
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um", NONE)]
    # A value stated on the row replaces the
    # table's for its cells; a nearer statement
    # in a cell wins, and a stated ``auto``
    # there resets back to the initial value,
    # riding unstated.
    first, second = row.cells
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula um", NONE)]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in second.segments] == [
        ("str", "célula um", frozenset())]
    assert ("EpubEmphasis", "item um", NONE) in shapes(item)


def test_cascade_specificity_and_important():
    book = linked(
        '<p>a <span class="x" '
        'style="ruby-overhang: auto">1</span> '
        'b <span class="y" '
        'style="ruby-overhang: auto">2</span> '
        'c <span class="y" style="ruby-overhang: '
        'auto !important">3</span> '
        'd <span>4</span> e <span class="c">5</span> '
        'f <span class="c" id="i">6</span> '
        'g <span style="ruby-overhang: auto; '
        'ruby-overhang: bogus; '
        'ruby-overhang: none">7</span> '
        'h <span style="ruby-overhang: none; '
        "background: url(https://example.invalid/x)\">8"
        "</span> fim.</p>",
        ".x { ruby-overhang: none; }"
        ".y { ruby-overhang: none !important; }"
        "span { ruby-overhang: none; }"
        ".c { ruby-overhang: auto; }"
        "#i { ruby-overhang: none; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1, reset to
    # the initial ``auto`` and so unstated);
    # sheet !important beats a normal inline
    # (2); inline !important beats everything
    # (3). Specificity: element (4), class over
    # element (5), id over class (6). The last
    # valid declaration wins (7); the valid
    # declaration beside a hostile one counts
    # (8).
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "2", NONE),
        ("EpubEmphasis", "4", NONE),
        ("EpubEmphasis", "6", NONE),
        ("EpubEmphasis", "7", NONE),
        ("EpubEmphasis", "8", NONE),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_auto_and_initial_reset_and_restore():
    book = linked(
        '<p>a <span class="ctr">1<span class="around">2'
        "</span>3</span> b "
        '<span class="ctr">'
        '<span style="ruby-overhang: initial">5</span>'
        '<span style="ruby-overhang: inherit">6</span>'
        '<span style="ruby-overhang: unset">7</span>'
        '<span style="ruby-overhang: normal">8</span>'
        "</span> fim.</p>",
        ".ctr { ruby-overhang: none; }"
        ".around { ruby-overhang: auto; }")
    block = book.chapters[0].blocks[0]
    # A stated ``auto`` (2) resets the
    # enclosing ``none`` back to the initial
    # value, riding unstated, and the enclosing
    # value resumes after it (3). ``initial``
    # (5) states that same ``auto`` and resets
    # likewise, while ``inherit``/``unset``
    # (6-7) state nothing, so the enclosing
    # value is kept through them — and
    # ``normal`` (8) is not a ruby overhang at
    # all, so it states nothing either and the
    # enclosing value stands.
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", NONE),
        ("EpubEmphasis", "3", NONE),
        ("EpubEmphasis", "678", NONE),
    ]


def test_composes_with_ruby_position_and_align():
    book = linked(
        '<p>a <span style="ruby-position: under; '
        'ruby-align: center; '
        'ruby-overhang: none">1</span> '
        'b <span style="ruby-overhang: none; '
        'ruby-align: center; '
        'ruby-position: under">2</span> fim.</p>'
        '<p>antes <ruby style="ruby-position: under; '
        'ruby-align: center; '
        'ruby-overhang: none">漢<rt>kan</rt></ruby>'
        " depois</p>",
        "")
    block, ruby_block = book.chapters[0].blocks
    # The ruby overhang, the ruby alignment,
    # and the ruby position compose either way
    # round: each longhand shows as its own
    # fixed declaration, and on the rebuilt
    # ruby group all three ride the one
    # ``<ruby>`` element.
    stated = frozenset(
        {"ruby-position:under", "ruby-align:center",
         "ruby-overhang:none"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", stated),
        ("EpubEmphasis", "2", stated),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="ruby-overhang: none">'
            '<span style="ruby-align: center">'
            '<span style="ruby-position: under">'
            "1</span></span></span>") in html
    assert ruby_parts(ruby_block) == [
        [("base", "漢", stated),
         ("annotation", "kan", stated)]]
    assert _segments_html(ruby_block.segments) == (
        'antes <ruby style="ruby-position: under; '
        'ruby-align: center; '
        'ruby-overhang: none">漢<rt>kan</rt></ruby>'
        " depois")


def test_unread_values_state_nothing():
    book = linked(
        '<p>a <span style="ruby-overhang: '
        'none auto">1</span> '
        'b <span style="ruby-overhang: '
        'none none">2</span> '
        'c <span style="ruby-overhang: '
        'normal">3</span> '
        'd <span style="ruby-overhang: '
        'inherit">4</span> '
        'e <span style="ruby-overhang: '
        'unset">5</span> '
        'f <span style="ruby-overhang: '
        'revert">6</span> '
        'g <span style="ruby-overhang: '
        'var(--evil)">7</span> '
        'h <span style="ruby-overhang: '
        'calc(1)">8</span> '
        'i <span style="ruby-overhang: '
        'url(https://example.invalid/x)">9</span> '
        "j <span style=\"ruby-overhang: "
        "'none'\">10</span> "
        'k <span style="-webkit-ruby-overhang: '
        'none">11</span> '
        'l <span style="ruby-overhang: '
        'bogus">12</span> '
        'm <span style="ruby-overhang: '
        '\\6e one">13</span> fim.</p>'
        '<p class="ctr">n <span style="ruby-overhang: '
        'normal">14</span> '
        'o <span style="ruby-overhang: '
        'var(--evil)">15</span> fim.</p>',
        ".ctr { ruby-overhang: none; }")
    first, second = book.chapters[0].blocks
    # Two values, a value twice, ``normal``
    # (not a ruby overhang), inherit/unset/
    # revert, a quoted, escaped, or functional
    # value, a vendor-prefixed spelling, and an
    # unknown value state nothing (1-13 plain
    # text).
    assert [shape for shape in shapes(first)
            if shape[0] == "EpubEmphasis"] == []
    # An unread value states nothing at all:
    # the enclosing ``none`` value stands
    # through it (14-15).
    assert shapes(second) == [
        ("EpubEmphasis",
         "n 14 o 15 fim.",
         NONE)]
    html = (_segments_html(first.segments)
            + _segments_html(second.segments))
    assert "var(" not in html and "url(" not in html
    assert "example.invalid" not in html
    assert "bogus" not in html
    assert "-webkit" not in html


def test_html_fallback():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.ctr { ruby-overhang: none; }"
            "</style></head><body>"
            '<p>Um <span class="ctr">1</span> e '
            '<ruby class="ctr">漢<rt>kan</rt></ruby> e '
            '<span class="ctr">a<span '
            'style="ruby-overhang: auto">b'
            "</span>c</span> e "
            '<span class="ctr">d<span '
            'style="ruby-overhang: initial">e'
            "</span>f</span> e "
            '<span class="ctr"><span '
            'style="ruby-overhang: inherit">g</span></span> e '
            '<span class="ctr"><span '
            'style="ruby-overhang: normal">h</span></span> fim'
            '<p>Sem fechar <span class="ctr">2 aberta'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", NONE),
        ("EpubEmphasis", "a", NONE),
        ("EpubEmphasis", "c", NONE),
        # ``initial`` states the initial
        # ``auto``, so e resets unstated
        # between d and f.
        ("EpubEmphasis", "d", NONE),
        ("EpubEmphasis", "f", NONE),
        ("EpubEmphasis", "g", NONE),
        # ``normal`` is not a ruby overhang, so
        # h keeps the enclosing ``none``.
        ("EpubEmphasis", "h", NONE),
    ]
    assert ruby_parts(blocks[0]) == [
        [("base", "漢", NONE),
         ("annotation", "kan", NONE)]]
    assert ('<ruby style="ruby-overhang: none">'
            in _segments_html(blocks[0].segments))
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "2 aberta", NONE)
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]


def test_reader_recheck():
    # The reader re-checks the value: a
    # hand-built run can only ever produce the
    # canonical declaration, several stated
    # values get the first usable one in sorted
    # order, and a multiple or hostile kind is
    # never emitted, while ``none`` is emitted
    # as stated however it was cased; the
    # initial ``auto`` needs no declaration.
    assert _emphasized_html(
        "x", frozenset(
            {"ruby-overhang:none", "evil"})) == (
        '<span style="ruby-overhang: none">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"ruby-overhang:NONE"})) == (
        '<span style="ruby-overhang: none">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"ruby-overhang:auto",
             "ruby-overhang:none"})) == (
        '<span style="ruby-overhang: none">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"ruby-overhang:none auto"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"ruby-overhang:none none"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"ruby-overhang:none;}</style>"
             "<script>alert(1)</script>"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"ruby-overhang:auto"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"ruby-overhang:initial"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"ruby-overhang:normal"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"ruby-overhang:inherit"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"ruby-overhang:unset"})) == "x"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"


def test_reader_recheck_ruby_group():
    # A hand-built ruby group likewise: the
    # base part's carried value is shown on the
    # group, a forged marker value never
    # reaches the page, and a group with no
    # base falls back to the annotation's
    # value.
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

    assert _segments_html([group("ruby-overhang:none")]) == (
        '<ruby style="ruby-overhang: none">'
        "漢<rt>kan</rt></ruby>")
    assert _segments_html(
        [group("ruby-overhang:none;}</style>"
               "<script>alert(1)</script>")]) == (
        "<ruby>漢<rt>kan</rt></ruby>")
    assert _segments_html(
        [group("ruby-overhang:auto")]) == (
        "<ruby>漢<rt>kan</rt></ruby>")
    # The base's value wins over a differing
    # annotation's: the container's inherited
    # value is the one that bounds it.
    assert _segments_html(
        [group("ruby-overhang:none",
               "ruby-overhang:auto")]) == (
        '<ruby style="ruby-overhang: none">'
        "漢<rt>kan</rt></ruby>")
    stray = EpubEmphasis("kan", frozenset())
    stray.emphasis = frozenset({"ruby-overhang:none"})
    assert _segments_html(
        [EpubRuby(parts=[("annotation", stray)])]) == (
        '<ruby style="ruby-overhang: none">'
        "<rt>kan</rt></ruby>")
    # Position, alignment, and overhang compose
    # on the group, and a forged overhang
    # beside a valid position leaves the
    # position showing on its own.
    both = EpubEmphasis("漢", frozenset())
    both.emphasis = frozenset(
        {"ruby-position:under", "ruby-align:center",
         "ruby-overhang:none"})
    annotation = EpubEmphasis("kan", frozenset())
    assert _segments_html(
        [EpubRuby(parts=[("base", both),
                         ("annotation", annotation)])]) == (
        '<ruby style="ruby-position: under; '
        'ruby-align: center; '
        'ruby-overhang: none">漢<rt>kan</rt></ruby>')
    forged = EpubEmphasis("漢", frozenset())
    forged.emphasis = frozenset(
        {"ruby-position:under",
         "ruby-overhang:none;}</style>"
         "<script>alert(1)</script>"})
    assert _segments_html(
        [EpubRuby(parts=[("base", forged),
                         ("annotation", annotation)])]) == (
        '<ruby style="ruby-position: under">'
        "漢<rt>kan</rt></ruby>")


def test_reader_composes_with_other_settings():
    # The ruby overhang, the ruby alignment,
    # the ruby position, the rendering hint,
    # the emoji presentation, and the small
    # caps compose: each longhand shows as its
    # own fixed declaration.
    assert _emphasized_html(
        "x", frozenset({"small-caps",
                        "font-variant-emoji:text",
                        "text-rendering:"
                        "optimizeLegibility",
                        "ruby-position:under",
                        "ruby-align:center",
                        "ruby-overhang:none"})) == (
        '<span style="ruby-overhang: none">'
        '<span style="ruby-align: center">'
        '<span style="ruby-position: under">'
        '<span style="text-rendering: '
        'optimizeLegibility">'
        '<span style="font-variant-emoji: text">'
        '<span style="font-variant-caps: small-caps">'
        "x</span></span></span></span></span></span>")


def test_plain_text_unchanged():
    # The value never rewrites the words: the
    # plain text a reader searches is the same
    # with the statement as without it, and no
    # annotation is invented where the book
    # states none.
    stated = extract_epub_text(make_book([(
        "c1", "cap1.xhtml", chapter(
            "Capítulo",
            '<p>Um <span style="ruby-overhang: '
            'none">dois</span> três.</p>'))]))
    plain = extract_epub_text(make_book([(
        "c1", "cap1.xhtml", chapter(
            "Capítulo", "<p>Um dois três.</p>"))]))
    assert str(stated.chapters[0].blocks[0]) == (
        str(plain.chapters[0].blocks[0]))
    assert str(stated.chapters[0].blocks[0]) == (
        "Um dois três.")
    assert "<ruby" not in _segments_html(
        stated.chapters[0].blocks[0].segments)
