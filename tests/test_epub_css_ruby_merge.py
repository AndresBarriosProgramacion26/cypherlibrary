"""EPUB CSS ruby-merge: whether the book
keeps each ruby annotation with its own base
or lets annotations over neighbouring bases
merge into one — flattened to the browser's
own default grouping. The reader now reads
``ruby-merge`` from inline styles and the
chapter's stylesheets under the same cascade
as the other stated presentation, reduced to
one canonical ``ruby-merge:<value>`` entry
(``separate`` or ``collapse``, lowercase
however the book cased it) and shown as the
one fixed ``ruby-merge`` declaration it
names, on the run and on the rebuilt ruby
group; ``auto`` is the initial value, so it
rides unstated and stating it — or
``initial`` — only resets an inherited
value, while ``inherit``/``unset`` state
nothing and keep the enclosing value, there
is no ``normal`` or ``none`` merge, a
multiple or hostile value states nothing
while the words beside it still show, and no
CSS text reaches the page. The value only
groups a ruby annotation the book itself
states; no annotation is invented."""

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import EpubEmphasis, EpubRuby
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book

SEPARATE = frozenset({"ruby-merge:separate"})
COLLAPSE = frozenset({"ruby-merge:collapse"})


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
        '<p>Um <span style="ruby-merge: '
        'separate">dois</span> e '
        '<span style="ruby-merge: '
        'COLLAPSE">três</span> e '
        '<span style="ruby-merge: auto">'
        "quatro</span> fim.</p>",
    ))]))
    block = book.chapters[0].blocks[0]
    # The words themselves are never rewritten;
    # only the showing is stated, lowercase
    # however the book cased it, and both
    # ``separate`` and ``collapse`` ride as
    # stated. A stated ``auto`` is the initial
    # value and rides unstated (quatro plain),
    # so the plain text and search see the same
    # words.
    assert str(block) == "Um dois e três e quatro fim."
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "dois", SEPARATE),
        ("EpubEmphasis", "três", COLLAPSE),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="ruby-merge: '
            'separate">dois</span>') in html
    assert ('<span style="ruby-merge: '
            'collapse">três</span>') in html
    assert "quatro" in html
    assert html.count("ruby-merge") == 2


def test_inline_on_ruby_element():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>antes <ruby style="ruby-merge: '
        'collapse">漢<rt>kan</rt></ruby> depois</p>',
    ))]))
    block = book.chapters[0].blocks[0]
    # Stated on the ruby element itself, the
    # value rides its base and annotation parts
    # and is shown on the rebuilt group, where
    # it groups the annotation; the plain text
    # still states the annotation in
    # parentheses.
    assert str(block) == "antes 漢(kan) depois"
    assert ruby_parts(block) == [
        [("base", "漢", COLLAPSE),
         ("annotation", "kan", COLLAPSE)]]
    assert _segments_html(block.segments) == (
        'antes <ruby style="ruby-merge: collapse">'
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
        ".ctr { ruby-merge: separate; }"
        ".around { ruby-merge: auto; }")
    block, linked_block, row, item = book.chapters[0].blocks
    # Stated on the container around the prose,
    # the value is carried into the paragraph
    # and the ruby group inside it.
    assert ("EpubEmphasis", "Texto", SEPARATE) in shapes(block)
    assert ruby_parts(block) == [
        [("base", "漢", SEPARATE),
         ("annotation", "kan", SEPARATE)]]
    assert ('<ruby style="ruby-merge: separate">'
            in _segments_html(block.segments))
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota um", SEPARATE)]
    # A value stated on the row replaces the
    # table's for its cells; a nearer statement
    # in a cell wins, and a stated ``auto``
    # there resets back to the initial value,
    # riding unstated.
    first, second = row.cells
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in first.segments] == [
        ("EpubEmphasis", "célula um", SEPARATE)]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in second.segments] == [
        ("str", "célula um", frozenset())]
    assert ("EpubEmphasis", "item um", SEPARATE) in shapes(item)


def test_cascade_specificity_and_important():
    book = linked(
        '<p>a <span class="x" '
        'style="ruby-merge: auto">1</span> '
        'b <span class="y" '
        'style="ruby-merge: auto">2</span> '
        'c <span class="y" style="ruby-merge: '
        'auto !important">3</span> '
        'd <span>4</span> e <span class="c">5</span> '
        'f <span class="c" id="i">6</span> '
        'g <span style="ruby-merge: auto; '
        'ruby-merge: bogus; '
        'ruby-merge: separate">7</span> '
        'h <span style="ruby-merge: separate; '
        "background: url(https://example.invalid/x)\">8"
        "</span> fim.</p>",
        ".x { ruby-merge: separate; }"
        ".y { ruby-merge: separate !important; }"
        "span { ruby-merge: separate; }"
        ".c { ruby-merge: auto; }"
        "#i { ruby-merge: collapse; }")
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
        ("EpubEmphasis", "2", SEPARATE),
        ("EpubEmphasis", "4", SEPARATE),
        ("EpubEmphasis", "6", COLLAPSE),
        ("EpubEmphasis", "7", SEPARATE),
        ("EpubEmphasis", "8", SEPARATE),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_auto_and_initial_reset_and_restore():
    book = linked(
        '<p>a <span class="ctr">1<span class="around">2'
        "</span>3</span> b "
        '<span class="ctr">'
        '<span style="ruby-merge: initial">5</span>'
        '<span style="ruby-merge: inherit">6</span>'
        '<span style="ruby-merge: unset">7</span>'
        '<span style="ruby-merge: normal">8</span>'
        '<span style="ruby-merge: none">9</span>'
        "</span> fim.</p>",
        ".ctr { ruby-merge: separate; }"
        ".around { ruby-merge: auto; }")
    block = book.chapters[0].blocks[0]
    # A stated ``auto`` (2) resets the
    # enclosing ``separate`` back to the
    # initial value, riding unstated, and the
    # enclosing value resumes after it (3).
    # ``initial`` (5) states that same ``auto``
    # and resets likewise, while
    # ``inherit``/``unset`` (6-7) state
    # nothing, so the enclosing value is kept
    # through them — and ``normal``/``none``
    # (8-9) are not ruby merges at all, so
    # they state nothing either and the
    # enclosing value stands.
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", SEPARATE),
        ("EpubEmphasis", "3", SEPARATE),
        ("EpubEmphasis", "6789", SEPARATE),
    ]


def test_composes_with_ruby_position_align_and_overhang():
    book = linked(
        '<p>a <span style="ruby-position: under; '
        'ruby-align: center; '
        'ruby-overhang: none; '
        'ruby-merge: collapse">1</span> '
        'b <span style="ruby-merge: collapse; '
        'ruby-overhang: none; '
        'ruby-align: center; '
        'ruby-position: under">2</span> fim.</p>'
        '<p>antes <ruby style="ruby-position: under; '
        'ruby-align: center; '
        'ruby-overhang: none; '
        'ruby-merge: collapse">漢<rt>kan</rt></ruby>'
        " depois</p>",
        "")
    block, ruby_block = book.chapters[0].blocks
    # The ruby merge, the ruby overhang, the
    # ruby alignment, and the ruby position
    # compose either way round: each longhand
    # shows as its own fixed declaration, and
    # on the rebuilt ruby group all four ride
    # the one ``<ruby>`` element.
    stated = frozenset(
        {"ruby-position:under", "ruby-align:center",
         "ruby-overhang:none", "ruby-merge:collapse"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", stated),
        ("EpubEmphasis", "2", stated),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="ruby-merge: collapse">'
            '<span style="ruby-overhang: none">'
            '<span style="ruby-align: center">'
            '<span style="ruby-position: under">'
            "1</span></span></span></span>") in html
    assert ruby_parts(ruby_block) == [
        [("base", "漢", stated),
         ("annotation", "kan", stated)]]
    assert _segments_html(ruby_block.segments) == (
        'antes <ruby style="ruby-position: under; '
        'ruby-align: center; '
        'ruby-overhang: none; '
        'ruby-merge: collapse">漢<rt>kan</rt></ruby>'
        " depois")


def test_unread_values_state_nothing():
    book = linked(
        '<p>a <span style="ruby-merge: '
        'separate collapse">1</span> '
        'b <span style="ruby-merge: '
        'separate separate">2</span> '
        'c <span style="ruby-merge: '
        'normal">3</span> '
        'd <span style="ruby-merge: '
        'none">4</span> '
        'e <span style="ruby-merge: '
        'inherit">5</span> '
        'f <span style="ruby-merge: '
        'unset">6</span> '
        'g <span style="ruby-merge: '
        'revert">7</span> '
        'h <span style="ruby-merge: '
        'var(--evil)">8</span> '
        'i <span style="ruby-merge: '
        'calc(1)">9</span> '
        'j <span style="ruby-merge: '
        'url(https://example.invalid/x)">10</span> '
        "k <span style=\"ruby-merge: "
        "'separate'\">11</span> "
        'l <span style="-webkit-ruby-merge: '
        'separate">12</span> '
        'm <span style="ruby-merge: '
        'bogus">13</span> '
        'n <span style="ruby-merge: '
        '\\73 eparate">14</span> fim.</p>'
        '<p class="ctr">o <span style="ruby-merge: '
        'normal">15</span> '
        'p <span style="ruby-merge: '
        'var(--evil)">16</span> fim.</p>',
        ".ctr { ruby-merge: separate; }")
    first, second = book.chapters[0].blocks
    # Two values, a value twice, ``normal``/
    # ``none`` (not ruby merges), inherit/
    # unset/revert, a quoted, escaped, or
    # functional value, a vendor-prefixed
    # spelling, and an unknown value state
    # nothing (1-14 plain text).
    assert [shape for shape in shapes(first)
            if shape[0] == "EpubEmphasis"] == []
    # An unread value states nothing at all:
    # the enclosing ``separate`` value stands
    # through it (15-16).
    assert shapes(second) == [
        ("EpubEmphasis",
         "o 15 p 16 fim.",
         SEPARATE)]
    html = (_segments_html(first.segments)
            + _segments_html(second.segments))
    assert "var(" not in html and "url(" not in html
    assert "example.invalid" not in html
    assert "bogus" not in html
    assert "-webkit" not in html


def test_html_fallback():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.ctr { ruby-merge: separate; }"
            "</style></head><body>"
            '<p>Um <span class="ctr">1</span> e '
            '<ruby class="ctr">漢<rt>kan</rt></ruby> e '
            '<span class="ctr">a<span '
            'style="ruby-merge: auto">b'
            "</span>c</span> e "
            '<span class="ctr">d<span '
            'style="ruby-merge: initial">e'
            "</span>f</span> e "
            '<span class="ctr"><span '
            'style="ruby-merge: inherit">g</span></span> e '
            '<span class="ctr"><span '
            'style="ruby-merge: normal">h</span></span> fim'
            '<p>Sem fechar <span class="ctr">2 aberta'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", SEPARATE),
        ("EpubEmphasis", "a", SEPARATE),
        ("EpubEmphasis", "c", SEPARATE),
        # ``initial`` states the initial
        # ``auto``, so e resets unstated
        # between d and f.
        ("EpubEmphasis", "d", SEPARATE),
        ("EpubEmphasis", "f", SEPARATE),
        ("EpubEmphasis", "g", SEPARATE),
        # ``normal`` is not a ruby merge, so
        # h keeps the enclosing ``separate``.
        ("EpubEmphasis", "h", SEPARATE),
    ]
    assert ruby_parts(blocks[0]) == [
        [("base", "漢", SEPARATE),
         ("annotation", "kan", SEPARATE)]]
    assert ('<ruby style="ruby-merge: separate">'
            in _segments_html(blocks[0].segments))
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "2 aberta", SEPARATE)
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]


def test_reader_recheck():
    # The reader re-checks the value: a
    # hand-built run can only ever produce the
    # canonical declaration, several stated
    # values get the first usable one in sorted
    # order, and a multiple or hostile kind is
    # never emitted, while ``separate`` and
    # ``collapse`` are emitted as stated
    # however they were cased; the initial
    # ``auto`` needs no declaration.
    assert _emphasized_html(
        "x", frozenset(
            {"ruby-merge:separate", "evil"})) == (
        '<span style="ruby-merge: separate">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"ruby-merge:COLLAPSE"})) == (
        '<span style="ruby-merge: collapse">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"ruby-merge:separate",
             "ruby-merge:collapse"})) == (
        '<span style="ruby-merge: collapse">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"ruby-merge:auto",
             "ruby-merge:separate"})) == (
        '<span style="ruby-merge: separate">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"ruby-merge:separate collapse"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"ruby-merge:separate separate"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"ruby-merge:separate;}</style>"
             "<script>alert(1)</script>"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"ruby-merge:auto"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"ruby-merge:initial"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"ruby-merge:normal"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"ruby-merge:none"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"ruby-merge:inherit"})) == "x"
    assert _emphasized_html(
        "x", frozenset({"ruby-merge:unset"})) == "x"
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

    assert _segments_html([group("ruby-merge:separate")]) == (
        '<ruby style="ruby-merge: separate">'
        "漢<rt>kan</rt></ruby>")
    assert _segments_html([group("ruby-merge:collapse")]) == (
        '<ruby style="ruby-merge: collapse">'
        "漢<rt>kan</rt></ruby>")
    assert _segments_html(
        [group("ruby-merge:separate;}</style>"
               "<script>alert(1)</script>")]) == (
        "<ruby>漢<rt>kan</rt></ruby>")
    assert _segments_html(
        [group("ruby-merge:auto")]) == (
        "<ruby>漢<rt>kan</rt></ruby>")
    # The base's value wins over a differing
    # annotation's: the container's inherited
    # value is the one that groups it.
    assert _segments_html(
        [group("ruby-merge:separate",
               "ruby-merge:collapse")]) == (
        '<ruby style="ruby-merge: separate">'
        "漢<rt>kan</rt></ruby>")
    stray = EpubEmphasis("kan", frozenset())
    stray.emphasis = frozenset({"ruby-merge:collapse"})
    assert _segments_html(
        [EpubRuby(parts=[("annotation", stray)])]) == (
        '<ruby style="ruby-merge: collapse">'
        "<rt>kan</rt></ruby>")
    # Position, alignment, overhang, and merge
    # compose on the group, and a forged merge
    # beside a valid position leaves the
    # position showing on its own.
    both = EpubEmphasis("漢", frozenset())
    both.emphasis = frozenset(
        {"ruby-position:under", "ruby-align:center",
         "ruby-overhang:none", "ruby-merge:collapse"})
    annotation = EpubEmphasis("kan", frozenset())
    assert _segments_html(
        [EpubRuby(parts=[("base", both),
                         ("annotation", annotation)])]) == (
        '<ruby style="ruby-position: under; '
        'ruby-align: center; '
        'ruby-overhang: none; '
        'ruby-merge: collapse">漢<rt>kan</rt></ruby>')
    forged = EpubEmphasis("漢", frozenset())
    forged.emphasis = frozenset(
        {"ruby-position:under",
         "ruby-merge:separate;}</style>"
         "<script>alert(1)</script>"})
    assert _segments_html(
        [EpubRuby(parts=[("base", forged),
                         ("annotation", annotation)])]) == (
        '<ruby style="ruby-position: under">'
        "漢<rt>kan</rt></ruby>")


def test_reader_composes_with_other_settings():
    # The ruby merge, the ruby overhang, the
    # ruby alignment, the ruby position, the
    # rendering hint, the emoji presentation,
    # and the small caps compose: each longhand
    # shows as its own fixed declaration.
    assert _emphasized_html(
        "x", frozenset({"small-caps",
                        "font-variant-emoji:text",
                        "text-rendering:"
                        "optimizeLegibility",
                        "ruby-position:under",
                        "ruby-align:center",
                        "ruby-overhang:none",
                        "ruby-merge:separate"})) == (
        '<span style="ruby-merge: separate">'
        '<span style="ruby-overhang: none">'
        '<span style="ruby-align: center">'
        '<span style="ruby-position: under">'
        '<span style="text-rendering: '
        'optimizeLegibility">'
        '<span style="font-variant-emoji: text">'
        '<span style="font-variant-caps: small-caps">'
        "x</span></span></span></span></span></span></span>")


def test_plain_text_unchanged():
    # The value never rewrites the words: the
    # plain text a reader searches is the same
    # with the statement as without it, and no
    # annotation is invented where the book
    # states none.
    stated = extract_epub_text(make_book([(
        "c1", "cap1.xhtml", chapter(
            "Capítulo",
            '<p>Um <span style="ruby-merge: '
            'separate">dois</span> três.</p>'))]))
    plain = extract_epub_text(make_book([(
        "c1", "cap1.xhtml", chapter(
            "Capítulo", "<p>Um dois três.</p>"))]))
    assert str(stated.chapters[0].blocks[0]) == (
        str(plain.chapters[0].blocks[0]))
    assert str(stated.chapters[0].blocks[0]) == (
        "Um dois três.")
    assert "<ruby" not in _segments_html(
        stated.chapters[0].blocks[0].segments)
