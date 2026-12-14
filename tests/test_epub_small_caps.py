"""EPUB CSS small caps: a chapter-opening line set in small
caps by class (``.opening { font-variant: small-caps; }``)
flattened into the author's stored casing, so the opening read
as ordinary sentence text. The reader now reads
``font-variant``/``font-variant-caps`` from inline styles and
the chapter's stylesheets under the same cascade as
``text-align``, reduced to the allowlisted
``small-caps``/``all-small-caps`` words — shown, not rewritten:
the extracted plain text keeps the author's own casing for
search, ``normal`` switches small caps off over inheritance,
the other caps values and the shorthand's other
sub-properties state nothing, the shorthand resetting
the caps and the numeric setting together (a combined
caps-and-figures value states both), and no CSS text
reaches the page."""

from cypherlibrary import extract_epub_text
from cypherlibrary.reader import _emphasized_html, _segments_html

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_sub_sup import shapes
from tests.test_epub_text import chapter, make_book


def test_inline_small_caps_shown_not_rewritten():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p>Era <span style="font-variant: small-caps">uma vez'
        '</span> e <span style="font-variant-caps: '
        'all-small-caps">DOM CASMURRO</span> fim.</p>',
    ))]))
    block = book.chapters[0].blocks[0]
    # Plain text keeps the author's casing; only the showing
    # is small caps.
    assert str(block) == "Era uma vez e DOM CASMURRO fim."
    assert ("EpubEmphasis", "uma vez",
            frozenset({"small-caps"})) in shapes(block)
    assert ("EpubEmphasis", "DOM CASMURRO",
            frozenset({"all-small-caps"})) in shapes(block)
    html = _segments_html(block.segments)
    assert ('<span style="font-variant-caps: small-caps">'
            "uma vez</span>") in html
    assert ('<span style="font-variant-caps: all-small-caps">'
            "DOM CASMURRO</span>") in html


def test_stylesheet_opening_links_and_cells():
    book = linked(
        '<p class="opening">era uma vez</p>'
        '<p>Texto <a class="opening" href="cap1.xhtml">nota</a> '
        'fim.</p>'
        '<table><tr><td><span class="opening">célula</span></td>'
        "</tr></table>",
        ".opening { font-variant: small-caps; }")
    opening, block, row = book.chapters[0].blocks
    assert ("EpubEmphasis", "era uma vez",
            frozenset({"small-caps"})) in shapes(opening)
    links = [s for s in block.segments
             if type(s).__name__ == "EpubLink"]
    assert [(link.text, link.emphasis) for link in links] == [
        ("nota", frozenset({"small-caps"}))]
    cell = row.cells[0]
    assert [(type(s).__name__, getattr(s, "text", s),
             getattr(s, "emphasis", frozenset()))
            for s in cell.segments] == [
        ("EpubEmphasis", "célula", frozenset({"small-caps"}))]


def test_normal_and_nested_replace_inheritance():
    book = linked(
        '<p>a <span class="sc">1<span class="plain">2</span>3'
        '</span> b <span class="sc">'
        '<span style="font-variant-caps: all-small-caps">4'
        '</span></span> c <span class="sc">'
        '<span style="font-variant: normal">5</span></span>'
        " fim.</p>",
        ".sc { font-variant: small-caps; }"
        ".plain { font-variant-caps: normal; }")
    block = book.chapters[0].blocks[0]
    # A stated normal — longhand (2) or shorthand (5) — switches
    # the inherited small caps off; a nested stated caps
    # replaces the inherited one rather than stacking (4 is
    # all-small-caps, never both).
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", frozenset({"small-caps"})),
        ("EpubEmphasis", "3", frozenset({"small-caps"})),
        ("EpubEmphasis", "4", frozenset({"all-small-caps"})),
    ]
    plain = "".join(text for kind, text, _e in shapes(block)
                    if kind == "str")
    assert "2" in plain and "5" in plain


def test_cascade_shorthand_resets_and_unread_values():
    book = linked(
        '<p>a <span class="x" style="font-variant: normal">1'
        '</span> b <span class="y" '
        'style="font-variant: normal">2</span> '
        'c <span class="y" '
        'style="font-variant: normal !important">3</span> '
        'd <span class="x" '
        'style="font-variant-caps: normal">4</span> '
        'e <span class="z" style="font-variant: small-caps">5'
        '</span> '
        'f <span style="font-variant: petite-caps">6</span> '
        'g <span style="font-variant: super">7</span> '
        'h <span style="font-variant: small-caps tabular-nums">'
        '8</span> '
        'i <span style="font-variant: small-caps; '
        'background: url(https://example.invalid/x)">9</span>'
        " fim.</p>",
        ".x { font-variant: small-caps; }"
        ".y { font-variant: small-caps !important; }"
        ".z { font-variant-caps: all-small-caps; }")
    block = book.chapters[0].blocks[0]
    # Inline beats the normal rule (1 plain); sheet !important
    # beats a normal inline (2); inline !important beats
    # everything (3 plain). The shorthand expands to the
    # caps and numeric longhands it resets together, so
    # declaration order and the cascade decide per
    # longhand: the inline caps longhand beats the sheet
    # shorthand (4 plain), and the inline shorthand beats
    # the sheet caps longhand (5 small-caps, not the
    # sheet's all-small-caps). Petite-caps is not
    # read, and a shorthand naming it states nothing
    # at all (6 plain); a shorthand naming only a
    # position is read now that position is (7
    # superscript forms, caps reset); a
    # combined caps-and-figures shorthand states both
    # (8); the valid declaration beside a hostile one
    # counts (9).
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "2", frozenset({"small-caps"})),
        ("EpubEmphasis", "5", frozenset({"small-caps"})),
        ("EpubEmphasis", "7",
         frozenset({"variant-position:super"})),
        ("EpubEmphasis", "8",
         frozenset({"small-caps",
                    "numeric:tabular-nums"})),
        ("EpubEmphasis", "9", frozenset({"small-caps"})),
    ]
    html = _segments_html(block.segments)
    assert "example.invalid" not in html and "url(" not in html


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.sc { font-variant: small-caps; }"
            "</style></head><body>"
            '<p>Um <span class="sc">título</span> e '
            '<span class="sc">a<span '
            'style="font-variant: normal">b</span>c</span> fim'
            '<p>Sem fechar <span class="sc">aberta'
            "<p>Também sem"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    assert [shape for shape in shapes(blocks[0])
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "título", frozenset({"small-caps"})),
        ("EpubEmphasis", "a", frozenset({"small-caps"})),
        ("EpubEmphasis", "c", frozenset({"small-caps"})),
    ]
    assert shapes(blocks[1])[-1] == (
        "EpubEmphasis", "aberta", frozenset({"small-caps"}))
    assert shapes(blocks[2]) == [("str", "Também sem", frozenset())]
    # The reader re-checks the allowlist: a hand-built run
    # carrying both caps words, or words outside it, can only
    # ever produce the one fixed style.
    assert _emphasized_html(
        "x", frozenset({"all-small-caps", "small-caps",
                        "evil"})) == (
        '<span style="font-variant-caps: small-caps">x</span>')
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
