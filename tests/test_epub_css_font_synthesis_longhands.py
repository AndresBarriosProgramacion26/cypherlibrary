"""EPUB CSS font-synthesis longhands:
``font-synthesis-weight``, ``font-synthesis-style``,
``font-synthesis-small-caps``, and
``font-synthesis-position``, each ``auto``/``none``.
Read from inline styles and stylesheets under the
same cascade as the shorthand, one component at a
time: the shorthand resets all four components, a
later longhand overrides just its component, a
later shorthand overrides earlier longhands, and
across rules the cascade decides per component.
The result still rides as the one canonical
``font-synthesis:<tokens>`` entry (``position``
joining ``weight``/``style``/``small-caps``) and is
shown as the one fixed declaration it names;
``initial`` states a longhand's own initial
component, ``inherit``/``unset`` keep the enclosing
component, a hostile value states nothing while the
words still show, and no CSS text reaches the
page."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_font_synthesis import emphases
from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def inline_book(body):
    return extract_epub_text(make_book([(
        "c1", "cap1.xhtml", chapter("Capítulo", body))]))


def got_by_word(block):
    return {text: emphasis
            for _, text, emphasis in emphases(block)}


def test_each_longhand_inline():
    book = inline_book(
        "<p>Um "
        '<span style="font-synthesis-weight: none">'
        "dois</span> e "
        '<span style="font-synthesis-style: none">'
        "três</span> e "
        '<span style="font-synthesis-small-caps: auto">'
        "quatro</span> e "
        '<span style="font-synthesis-position: auto">'
        "cinco</span> e "
        '<span style="FONT-SYNTHESIS-WEIGHT: NONE">'
        "seis</span> e "
        '<span style="font-synthesis-weight: auto">'
        "sete</span> e "
        '<span style="font-synthesis-small-caps: none">'
        "oito</span> fim.</p>")
    block = book.chapters[0].blocks[0]
    assert str(block) == (
        "Um dois e três e quatro e cinco e seis e "
        "sete e oito fim.")
    assert emphases(block) == [
        ("EpubEmphasis", "dois",
         frozenset({"font-synthesis:style"})),
        ("EpubEmphasis", "três",
         frozenset({"font-synthesis:weight"})),
        ("EpubEmphasis", "quatro",
         frozenset(
             {"font-synthesis:weight style small-caps"})),
        ("EpubEmphasis", "cinco",
         frozenset(
             {"font-synthesis:weight style position"})),
        ("EpubEmphasis", "seis",
         frozenset({"font-synthesis:style"})),
    ]
    # A longhand stating its initial component rides
    # as no word at all.
    html = _segments_html(block.segments)
    assert ('<span style="font-synthesis: '
            'weight style position">cinco</span>') in html
    assert "sete" in html and "oito" in html


def test_shorthand_longhand_order_inline():
    book = inline_book(
        "<p>a "
        '<span style="font-synthesis: none; '
        'font-synthesis-weight: auto">1</span> b '
        '<span style="font-synthesis-weight: auto; '
        'font-synthesis: none">2</span> c '
        '<span style="font-synthesis: weight style '
        'small-caps position; '
        'font-synthesis-style: none">3</span> d '
        '<span style="font-synthesis-small-caps: auto; '
        'font-synthesis: weight">4</span> e '
        '<span style="font-synthesis: position">5</span>'
        " fim.</p>")
    got = got_by_word(book.chapters[0].blocks[0])
    assert got == {
        "1": frozenset({"font-synthesis:weight"}),
        "2": frozenset({"font-synthesis:none"}),
        "3": frozenset(
            {"font-synthesis:weight small-caps position"}),
        # The later shorthand resets the small-caps
        # component the earlier longhand stated.
        "4": frozenset({"font-synthesis:weight"}),
        "5": frozenset({"font-synthesis:position"}),
    }


def test_important_within_one_block():
    book = inline_book(
        "<p>a "
        '<span style="font-synthesis-weight: none '
        '!important; font-synthesis: weight style">'
        "1</span> b "
        '<span style="font-synthesis: none !important; '
        'font-synthesis-weight: auto">2</span> c '
        '<span style="font-synthesis: none; '
        'font-synthesis-position: auto !important; '
        'font-synthesis-position: none">3</span>'
        " fim.</p>")
    got = got_by_word(book.chapters[0].blocks[0])
    assert got == {
        "1": frozenset({"font-synthesis:style"}),
        "2": frozenset({"font-synthesis:none"}),
        "3": frozenset({"font-synthesis:position"}),
    }


def test_stylesheet_longhands_and_block_order():
    book = linked(
        '<div class="nofake"><p>Um '
        '<span class="w">dois</span> três '
        '<span class="sc">quatro</span> cinco.</p></div>'
        '<p>a <span class="late">1</span> b '
        '<span class="early">2</span> c '
        '<a class="pos" href="cap1.xhtml">nota</a> fim.</p>'
        '<table><tr><td class="cell">célula</td></tr></table>',
        ".nofake { font-synthesis: none; }"
        ".w { font-synthesis-weight: auto; }"
        ".sc { font-synthesis-small-caps: auto; }"
        ".late { font-synthesis: none; "
        "font-synthesis-position: auto; }"
        ".early { font-synthesis-position: auto; "
        "font-synthesis: none; }"
        ".pos { font-synthesis-position: auto; "
        "font-synthesis-weight: none; "
        "font-synthesis-style: none; }"
        ".cell { font-synthesis-style: none; }")
    block, linked_block, row = book.chapters[0].blocks
    got = got_by_word(block)
    assert got["dois"] == frozenset(
        {"font-synthesis:weight"})
    assert got["quatro"] == frozenset(
        {"font-synthesis:small-caps"})
    for word in ("Um", "três", "cinco."):
        assert got[word] == frozenset(
            {"font-synthesis:none"}), word
    got = got_by_word(linked_block)
    assert got["1"] == frozenset(
        {"font-synthesis:position"})
    assert got["2"] == frozenset(
        {"font-synthesis:none"})
    links = [s for s in linked_block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota", frozenset({"font-synthesis:position"}))]
    assert row.cells[0].segments[0].emphasis == frozenset(
        {"font-synthesis:weight"})


def test_cascade_per_component_across_rules():
    book = linked(
        '<p>a <span class="x" id="i">1</span> b '
        '<span class="y" id="j">2</span> c '
        '<span class="a b">3</span> d '
        '<span class="c d">4</span> fim.</p>',
        ".x { font-synthesis: none; }"
        "#i { font-synthesis-weight: auto; }"
        "#j { font-synthesis: none; }"
        ".y { font-synthesis-weight: auto; }"
        ".a { font-synthesis-weight: none; }"
        ".b { font-synthesis: weight style; }"
        ".c { font-synthesis: weight style; }"
        ".d { font-synthesis-weight: none; }")
    got = got_by_word(book.chapters[0].blocks[0])
    # The id longhand beats the class shorthand's
    # weight component; the other components keep
    # the shorthand's ``none``.
    assert got["1"] == frozenset(
        {"font-synthesis:weight"})
    # The id shorthand beats the class longhand.
    assert got["2"] == frozenset(
        {"font-synthesis:none"})
    # Same specificity: the later rule wins, and a
    # shorthand there resets the earlier longhand
    # back to the initial setting, riding plain.
    assert "3" not in got
    assert got["4"] == frozenset(
        {"font-synthesis:style"})


def test_inline_against_stylesheet():
    book = linked(
        '<p>a <span class="x" '
        'style="font-synthesis-weight: auto">1</span> b '
        '<span class="y" '
        'style="font-synthesis: weight style">2</span> c '
        '<span class="z" style="font-synthesis-position: '
        'auto !important">3</span> d '
        '<span class="z" '
        'style="font-synthesis-position: auto">4</span>'
        " fim.</p>",
        ".x { font-synthesis: none; }"
        ".y { font-synthesis-weight: none !important; }"
        ".z { font-synthesis: none !important; }")
    got = got_by_word(book.chapters[0].blocks[0])
    assert got == {
        # Inline longhand over sheet shorthand: only
        # its component moves.
        "1": frozenset({"font-synthesis:weight"}),
        # Sheet ``!important`` longhand over inline
        # shorthand: only its component moves.
        "2": frozenset({"font-synthesis:style"}),
        # Inline ``!important`` longhand over sheet
        # ``!important`` shorthand.
        "3": frozenset({"font-synthesis:position"}),
        # Sheet ``!important`` shorthand over a
        # normal inline longhand.
        "4": frozenset({"font-synthesis:none"}),
    }


def test_initial_inherit_unset_per_longhand():
    book = inline_book(
        '<div style="font-synthesis: none"><p>Um '
        '<span style="font-synthesis-weight: initial">'
        "dois</span> três "
        '<span style="font-synthesis-small-caps: initial">'
        "quatro</span> cinco "
        '<span style="font-synthesis-position: initial">'
        "seis</span> sete "
        '<span style="font-synthesis-style: inherit">'
        "oito</span> nove "
        '<span style="font-synthesis-weight: unset">'
        "dez</span> onze.</p></div>"
        '<div style="font-synthesis: weight style '
        'small-caps position"><p>Um '
        '<span style="font-synthesis-small-caps: initial">'
        "dois</span> três "
        '<span style="font-synthesis-position: initial">'
        "quatro</span> cinco "
        '<span style="font-synthesis-style: unset">'
        "seis</span> sete.</p></div>")
    first, second = book.chapters[0].blocks
    got = got_by_word(first)
    # ``initial`` states the longhand's own initial
    # component: weight back to ``auto``, small-caps
    # and position staying ``none``.
    assert got["dois"] == frozenset(
        {"font-synthesis:weight"})
    for word in ("Um",
                 "três quatro cinco seis sete oito "
                 "nove dez onze."):
        assert got[word] == frozenset(
            {"font-synthesis:none"}), word
    got = got_by_word(second)
    assert got["dois"] == frozenset(
        {"font-synthesis:weight style position"})
    assert got["quatro"] == frozenset(
        {"font-synthesis:weight style small-caps"})
    assert got["cinco seis sete."] == frozenset(
        {"font-synthesis:weight style small-caps "
         "position"})


def test_nested_component_and_restore():
    book = inline_book(
        '<div style="font-synthesis-weight: none"><p>Um '
        '<span style="font-synthesis-position: auto">'
        "dois</span> três.</p></div>")
    got = got_by_word(book.chapters[0].blocks[0])
    assert got == {
        "Um": frozenset({"font-synthesis:style"}),
        "dois": frozenset(
            {"font-synthesis:style position"}),
        "três.": frozenset({"font-synthesis:style"}),
    }


def test_hostile_longhand_values_state_nothing():
    hostile = [
        "url(https://example.invalid)", "var(--x)",
        "calc(1)", "auto none", "'auto'", "-webkit-auto",
        "revert", "bogus", "au\\74o", "auto, none",
    ]
    spans = " ".join(
        f'<span style="font-synthesis-weight: {value}">'
        f"w{i}</span>"
        for i, value in enumerate(hostile))
    book = inline_book(
        '<div style="font-synthesis: none"><p>'
        + spans
        + ' <span style="-webkit-font-synthesis-weight: '
          'auto">vendor</span>'
          ' <span style="font-synthesis-weight: auto; '
          'font-synthesis: bogus">kept</span>'
          ' <span style="font-synthesis: weight; '
          'font-synthesis-style: bogus">also</span>'
          "</p></div>")
    block = book.chapters[0].blocks[0]
    got = got_by_word(block)
    # Every unread value keeps the enclosing
    # setting; the words still show, merged into
    # the enclosing ``none`` run.
    for i in range(len(hostile)):
        assert f"w{i}" in str(block)
    merged = " ".join(
        [f"w{i}" for i in range(len(hostile))]
        + ["vendor"])
    assert got[merged] == frozenset(
        {"font-synthesis:none"})
    # An unread shorthand does not reset the
    # longhand beside it, and an unread longhand
    # does not move the shorthand's component.
    assert got["kept"] == frozenset(
        {"font-synthesis:weight"})
    assert got["also"] == frozenset(
        {"font-synthesis:weight"})
    html = _segments_html(block.segments)
    for leak in ("url(", "var(", "calc(",
                 "example.invalid", "bogus", "-webkit"):
        assert leak not in html


def test_html_fallback_longhands():
    html = ("<html><head><title>Capítulo</title>"
            "</head><body>"
            '<div style="font-synthesis: none"><p>Um '
            '<span style="font-synthesis-small-caps: auto">'
            "dois</span> três "
            '<span style="font-synthesis-position: auto; '
            'font-synthesis: weight">quatro</span> cinco '
            '<span style="font-synthesis-weight: none">'
            "seis</span>.</p></div>"
            "</body></html>")
    book = extract_epub_text(
        make_book([("c1", "cap1.xhtml", html)]))
    block = book.chapters[0].blocks[0]
    assert str(block) == "Um dois três quatro cinco seis."
    got = got_by_word(block)
    assert got["dois"] == frozenset(
        {"font-synthesis:small-caps"})
    assert got["quatro"] == frozenset(
        {"font-synthesis:weight"})
    assert got["cinco seis."] == frozenset(
        {"font-synthesis:none"})


def test_reader_recheck_position():
    # Hand-built runs are re-validated through the
    # same allowlist, ``position`` included.
    assert _emphasized_html("x", frozenset(
        {"font-synthesis:position"})) == (
        '<span style="font-synthesis: position">x</span>')
    assert _emphasized_html("x", frozenset(
        {"font-synthesis:position weight"})) == (
        '<span style="font-synthesis: '
        'weight position">x</span>')
    assert _emphasized_html("x", frozenset(
        {"font-synthesis:position evil"})) == "x"
    assert _emphasized_html("x", frozenset(
        {"font-synthesis:weight style position"})) == (
        '<span style="font-synthesis: '
        'weight style position">x</span>')


def test_plain_text_and_search_unchanged():
    book = inline_book(
        '<p>Um <span style="font-synthesis-weight: none; '
        'font-synthesis-position: auto">dois</span> '
        "três.</p>")
    block = book.chapters[0].blocks[0]
    assert str(block) == "Um dois três."
    assert emphases(block) == [
        ("EpubEmphasis", "dois",
         frozenset({"font-synthesis:style position"}))]
