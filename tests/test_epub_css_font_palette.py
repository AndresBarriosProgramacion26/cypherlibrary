"""EPUB CSS font-palette: the palette
of a colour font a passage is set
with (``.dark { font-palette: dark; }``
for the font's own dark palette, or a
custom palette name the book states,
``font-palette: --my-palette``) used
to flatten to the font's own default
palette; the words rode, the palette
did not. The reader now reads
``font-palette`` from inline styles
and the chapter's stylesheets under
the same cascade as the margin trim,
reduced to the one canonical keyword
— ``normal``, ``light``, or ``dark``,
lowercased however the book spelled
it — or the custom name as a bounded
dashed identifier with its case
preserved, as CSS custom identifiers
are case-sensitive, and no other CSS
text reaches the page. The
``@font-palette-values`` rules that
would define a custom palette are not
read, so a stated custom name rides
as the book's stated name and the
browser resolves it only if it is
defined there. ``normal`` is the
initial value, the font's own default
palette, so it rides as the reset it
is, as ``initial`` and ``unset`` do;
``none``, ``auto``, and ``revert`` are
not values of this property in CSS,
so a stated one is an invalid
declaration that takes no part in the
cascade, and a second keyword or name
beside the first, a global keyword
beside another value, a quoted value,
``url()``, ``var()``, ``calc()``, a
backslash escape, a vendor-prefixed
spelling, an overlong or malformed
dashed identifier, and any other
value likewise state nothing. In a
browser the property inherits and
applies to every element; this reader
carries it at block level, as it
carries the margin trim — a
container's palette is stamped on
each text block inside it, the
nearest stated palette winning whole,
a block's own over its container's,
and a palette stated on an inline
element or an image alone is not
read. Because the property inherits,
a stated ``normal``, ``initial``, or
``unset`` is stated, not absent: it
switches off a palette an enclosing
container stated, as a stated
``normal`` does for the other
inherited settings this reader
carries; ``inherit`` takes the
enclosing container's palette where
that is stamped. The palette only
ever chooses among the colour font's
own palettes — no colour is invented,
no word is moved, hidden, or taken
from the text, and where the browser
or the font does not support the
property the block reads in the
font's own palette; a palette on the
page frame, an inline element, an
image, a scene break, a table, or a
cell states nothing, the plain text
and search never see it, and the
print stylesheet's reset still wins
over the emitted declaration.
"""

from types import SimpleNamespace

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import (
    EpubParagraph, normalize_font_palette)
from cypherlibrary.reader import (
    _STYLE, _block_html,
    _font_palette_declarations,
    _segments_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def palettes(found):
    return [(str(block), block.font_palette)
            for block in found]


def test_inline_and_stylesheet_palette():
    book = linked(
        '<p class="dark">folha escura</p>'
        '<p style="font-palette: light">'
        "clara</p>"
        '<p style="font-palette: --Minha-Paleta">'
        "própria</p>"
        "<p>prosa comum</p>",
        ".dark { font-palette: dark; }"
        "@font-palette-values --Minha-Paleta {"
        " font-family: Exemplo;"
        " base-palette: 1; }")
    found = book.chapters[0].blocks
    assert palettes(found) == [
        ("folha escura", "dark"),
        ("clara", "light"),
        # A custom name rides as stated, its
        # case preserved; the
        # @font-palette-values definition is
        # not read, so the browser resolves
        # the name only if defined there.
        ("própria", "--Minha-Paleta"),
        ("prosa comum", ""),
    ]
    html = _block_html(found[0], _segments_html(found[0].segments))
    assert html == (
        '<p style="font-palette:dark">'
        "folha escura</p>")


def test_keywords_ride_canonically_and_reset_alone():
    found = blocks(
        '<p style="font-palette:  DARK  ">'
        "escura</p>"
        '<p style="font-palette: Light">'
        "clara</p>"
        '<p style="font-palette: --Outra_Paleta-2">'
        "própria</p>"
        '<p style="font-palette: NORMAL">'
        "normal</p>"
        '<p style="font-palette: initial">'
        "inicial</p>"
        '<p style="font-palette: unset">'
        "desfeito</p>")
    assert palettes(found) == [
        # Keywords ride lowercased however
        # the book spelled them; a custom
        # name keeps its case.
        ("escura", "dark"),
        ("clara", "light"),
        ("própria", "--Outra_Paleta-2"),
        # Normal is the initial value: it
        # rides as the stated reset it is,
        # as initial and unset do.
        ("normal", "normal"),
        ("inicial", "normal"),
        ("desfeito", "normal"),
    ]


def test_cascade_specificity_source_order_and_important():
    book = linked(
        '<p class="x" '
        'style="font-palette: normal">um</p>'
        '<p class="y" '
        'style="font-palette: normal">dois</p>'
        '<p class="y" '
        'style="font-palette: normal '
        '!important">três</p>'
        '<p id="z" class="x">quatro</p>'
        '<p class="late">cinco</p>'
        '<p class="early">seis</p>'
        '<p style="font-palette: dark; '
        'font-palette: light">sete</p>'
        '<p style="font-palette: dark; '
        'font-palette: bogus">oito</p>'
        '<p style="font-palette: dark; '
        'font-palette: none">nove</p>',
        ".x { font-palette: dark; }"
        ".y { font-palette: dark !important; }"
        "#z { font-palette: light; }"
        ".late { font-palette: light; }"
        ".late { font-palette: --Tardia; }"
        ".early { font-palette: --Cedo; }"
        ".early { font-palette: normal; }")
    assert palettes(book.chapters[0].blocks) == [
        # A stated normal reset overrides
        # the stylesheet palette.
        ("um", "normal"),
        # A stylesheet !important beats a
        # normal inline reset; an inline
        # !important beats everything.
        ("dois", "dark"),
        ("três", "normal"),
        # An id rule beats a class rule.
        ("quatro", "light"),
        # Equal specificity: the later rule
        # in source order wins, reset and
        # custom name included.
        ("cinco", "--Tardia"),
        ("seis", "normal"),
        # Within one block the last valid
        # statement wins; an unread one
        # states nothing and the earlier
        # palette stands. A stated none is
        # not a value of this property, so
        # it states nothing the same way.
        ("sete", "light"),
        ("oito", "dark"),
        ("nove", "dark"),
    ]


def test_resets_and_inherit():
    found = blocks(
        '<div style="font-palette: dark">'
        '<p style="font-palette: inherit">'
        "herda</p>"
        '<p style="font-palette: initial">'
        "reinicia</p>"
        '<p style="font-palette: unset">'
        "desfaz</p>"
        '<p style="font-palette: normal">'
        "anula</p>"
        "<p>sem declarar</p>"
        "</div>"
        '<p style="font-palette: inherit">'
        "sem pai</p>")
    assert palettes(found) == [
        # The property inherits, so inherit
        # and an unstated block take the
        # container's stamped palette, and
        # a stated reset is stated, not
        # absent: it switches the
        # container's palette off for that
        # block, as a stated normal does
        # for the other inherited settings
        # this reader carries.
        ("herda", "dark"),
        ("reinicia", "normal"),
        ("desfaz", "normal"),
        ("anula", "normal"),
        ("sem declarar", "dark"),
        ("sem pai", ""),
    ]


def test_container_palette_stamps_inner_blocks():
    book = linked(
        '<div class="dark"><p>dentro um</p>'
        '<p style="font-palette: light">'
        "próprio</p>"
        '<div style="font-palette: --Aninhada">'
        "<p>aninhado</p></div></div>"
        "<p>fora</p>",
        ".dark { font-palette: dark; }")
    assert palettes(book.chapters[0].blocks) == [
        # A container's palette is stamped
        # on each block inside it, the
        # nearest stated palette winning
        # whole where containers nest, a
        # block's own over its container's,
        # as with the margin trim.
        ("dentro um", "dark"),
        ("próprio", "light"),
        ("aninhado", "--Aninhada"),
        ("fora", ""),
    ]


def test_list_items_carry_the_list_palette():
    book = linked(
        '<ul class="dark"><li>item um</li>'
        '<li style="font-palette: light">'
        "item dois</li>"
        "</ul><p>fora</p>",
        ".dark { font-palette: dark; }")
    found = book.chapters[0].blocks
    assert [(block.kind, str(block),
             block.font_palette)
            for block in found] == [
        ("li", "item um", "dark"),
        ("li", "item dois", "light"),
        ("p", "fora", ""),
    ]


def test_details_and_figure_inner_blocks():
    found = blocks(
        '<details style="font-palette: dark">'
        "<summary>rótulo</summary><p>dentro</p>"
        "</details>"
        '<figure style="font-palette: light">'
        "<figcaption>legenda</figcaption></figure>")
    inner = []
    for block in found:
        for group in (getattr(block, "summary_blocks", []),
                      getattr(block, "blocks", []),
                      getattr(block, "ordered_blocks", [])):
            inner.extend(
                (str(part), part.font_palette)
                for part in group
                if isinstance(part, EpubParagraph))
    assert inner == [
        ("rótulo", "dark"),
        ("dentro", "dark"),
        ("legenda", "light"),
    ]


def test_hostile_and_unread_values_state_nothing():
    found = blocks(
        '<p style="font-palette: none">'
        "nenhuma</p>"
        '<p style="font-palette: auto">'
        "automática</p>"
        '<p style="font-palette: revert">'
        "revertida</p>"
        '<p style="font-palette: revert-layer">'
        "camada</p>"
        '<p style="font-palette: dark light">'
        "duas</p>"
        '<p style="font-palette: --a --b">'
        "dois nomes</p>"
        '<p style="font-palette: dark --a">'
        "palavra e nome</p>"
        '<p style="font-palette: initial dark">'
        "global junto</p>"
        '<p style="font-palette: inherit dark">'
        "herda junto</p>"
        "<p style=\"font-palette: 'dark'\">"
        "citada</p>"
        '<p style="font-palette: url(#b)">'
        "referência</p>"
        '<p style="font-palette: var(--a)">'
        "variável</p>"
        '<p style="font-palette: calc(1)">'
        "calculada</p>"
        '<p style="font-palette: --a\\-b">'
        "escape</p>"
        '<p style="-webkit-font-palette: dark">'
        "prefixo</p>"
        '<p style="font-palette: --1abc">'
        "dígito</p>"
        '<p style="font-palette: ---a">'
        "três traços</p>"
        '<p style="font-palette: --a.b">'
        "ponto</p>"
        '<p style="font-palette: --">'
        "só traços</p>"
        '<p style="font-palette: -dark">'
        "um traço</p>"
        '<p style="font-palette: --' + "a" * 63 + '">'
        "longa demais</p>"
        '<p style="font-palette: ">vazia</p>'
        '<p style="font-palette: bogus">'
        "desconhecida</p>")
    assert palettes(found) == [
        ("nenhuma", ""),
        ("automática", ""),
        ("revertida", ""),
        ("camada", ""),
        # One invalid component invalidates
        # the whole declaration, as in CSS:
        # a second keyword or name, and a
        # global keyword beside another
        # value, state nothing.
        ("duas", ""),
        ("dois nomes", ""),
        ("palavra e nome", ""),
        ("global junto", ""),
        ("herda junto", ""),
        ("citada", ""),
        ("referência", ""),
        ("variável", ""),
        ("calculada", ""),
        ("escape", ""),
        ("prefixo", ""),
        # A custom name is one bounded
        # dashed identifier: a digit or a
        # third dash after the two, a dot,
        # the bare dashes, a single dash,
        # and an overlong name state
        # nothing.
        ("dígito", ""),
        ("três traços", ""),
        ("ponto", ""),
        ("só traços", ""),
        ("um traço", ""),
        ("longa demais", ""),
        ("vazia", ""),
        ("desconhecida", ""),
    ]


def test_inline_image_table_and_scene_break_state_nothing():
    found = blocks(
        '<p>antes <span '
        'style="font-palette: dark">'
        "meio</span> depois</p>"
        '<p>antes <img src="x.png" alt="figura" '
        'style="font-palette: dark"/> '
        "depois</p>"
        '<hr style="font-palette: dark"/>'
        '<table style="font-palette: dark">'
        "<tr>"
        '<td style="font-palette: dark">'
        "célula</td>"
        "</tr></table>")
    # A palette on an inline element
    # alone, an image, a scene break, a
    # table, or a cell is not read: it
    # rides at block level, as the margin
    # trim does.
    assert [(block.kind, str(block),
             block.font_palette)
            for block in found] == [
        ("p", "antes meio depois", ""),
        ("p", "antes", ""),
        ("p", "depois", ""),
        ("hr", "* * *", ""),
        ("tr", "célula", ""),
    ]


def test_page_frame_is_not_read():
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'style="font-palette: dark"><head>'
        "<title>Capítulo</title></head>"
        '<body style="font-palette: dark">'
        "<p>prosa</p>"
        '<p style="font-palette: dark">'
        "escura</p>"
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", xhtml)]))
    assert palettes(book.chapters[0].blocks) == [
        # The page's own frame is the
        # reader's to choose.
        ("prosa", ""),
        ("escura", "dark"),
    ]


def test_reader_revalidates_a_forged_block_value():
    assert normalize_font_palette("dark") == "dark"
    assert normalize_font_palette(
        " LIGHT ") == "light"
    assert normalize_font_palette(
        "--Minha-Paleta") == "--Minha-Paleta"
    assert normalize_font_palette("normal") == "normal"
    assert normalize_font_palette("initial") == "normal"
    assert normalize_font_palette("unset") == "normal"
    assert normalize_font_palette("none") == ""
    assert normalize_font_palette("auto") == ""
    assert normalize_font_palette("revert") == ""
    assert normalize_font_palette("revert-layer") == ""
    assert normalize_font_palette("inherit") == ""
    assert normalize_font_palette("dark light") == ""
    assert normalize_font_palette("--a --b") == ""
    assert normalize_font_palette("initial dark") == ""
    assert normalize_font_palette("--1abc") == ""
    assert normalize_font_palette("url(x)") == ""
    assert normalize_font_palette(
        "dark; background:url(x)") == ""
    assert normalize_font_palette(None) == ""
    assert _font_palette_declarations(
        EpubParagraph(
            "x", font_palette="--Minha-Paleta")) == [
                "font-palette:--Minha-Paleta"]
    assert _font_palette_declarations(
        EpubParagraph("x")) == []
    # A hand-built block carrying hostile
    # text can only ever produce the one
    # canonical keyword or bounded name.
    forged = SimpleNamespace(
        font_palette="dark; } body { display:none")
    assert _font_palette_declarations(forged) == []
    forged = SimpleNamespace(
        font_palette=" DARK ")
    assert _font_palette_declarations(
        forged) == ["font-palette:dark"]
    # The print stylesheet still resets
    # every palette, so the emitted
    # declaration never reaches paper.
    print_block = _STYLE.split("@media print{", 1)[1]
    assert "font-palette:normal!important" \
        in print_block


def test_plain_text_and_search_are_unchanged():
    found = blocks(
        '<p style="font-palette: dark">'
        "palavra procurada</p>")
    assert [str(block) for block in found] == [
        "palavra procurada"]
    assert found[0].font_palette == "dark"


def test_html_fallback_reads_palette_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        "<style>.dark { font-palette: dark; }"
        "</style>"
        "</head><body>"
        '<p class="dark">escura solta'
        '<div style="font-palette:light">'
        "<p>dentro"
        '<p style="font-palette:normal">'
        "reiniciada</div>"
        '<div style="font-palette:light">'
        '<ul style="font-palette:dark">'
        "<li>item aninhado</ul></div>"
        '<ul style="font-palette:--Solta">'
        "<li>item solto"
        "<li>outro item</ul>"
        "<p>fora</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block),
             block.font_palette)
            for block in book.chapters[0].blocks] == [
        ("p", "escura solta", "dark"),
        ("p", "dentro", "light"),
        # A stated normal reset inside a
        # paletted container switches the
        # container's palette off, as in
        # the XML path.
        ("p", "reiniciada", "normal"),
        # The list inside the container is
        # the nearer stated palette, so it
        # wins over the div's.
        ("li", "item aninhado", "dark"),
        ("li", "item solto", "--Solta"),
        ("li", "outro item", "--Solta"),
        ("p", "fora", ""),
    ]
