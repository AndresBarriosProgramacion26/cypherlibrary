"""EPUB CSS font-variation-settings: the
named axes of a variable font a book sets
for a passage (``"wght"`` weight, ``"wdth"``
width, ``"opsz"`` optical size, ``"slnt"``
slant, a custom axis such as ``"GRAD"``
grade) used to flatten to the font's own
default axis positions; the block's feature
settings rode, its variation settings did
not. The reader now reads
``font-variation-settings`` from inline
styles and the chapter's stylesheets under
the same cascade as the feature settings,
reduced to its canonical form — at most
sixteen axes, each a quoted four-character
tag of printable ASCII beside the finite
number it is set to, the tag's case
preserved (a registered axis is lowercase,
a custom one uppercase, and the two are
different axes), the number bounded to
-10000 to 10000 and written plainly with no
exponent and no trailing zeros, sorted by
tag with a repeated tag keeping its last
stated value — and no CSS text reaches the
page. ``normal`` is the initial value, the
font's own defaults, so it rides as the
reset it is. An unquoted tag, a tag of any
other length or with a quote, a backslash,
or a control character in it, a missing,
non-finite, or out-of-bounds number, an
empty list or a trailing comma, more than
sixteen axes, ``url()``, ``var()``,
``calc()``, ``revert``, a vendor-prefixed
spelling, and any other value are invalid
declarations that take no part in the
cascade — nothing is fetched. This reader
carries the settings at block level as it
carries the feature settings — a
container's settings are stamped on each
text block inside it, the nearest stated
list winning whole, a block's own over its
container's, and settings stated on an
inline element or an image alone are not
read. A stated ``normal``, ``initial``, or
``unset`` resets the settings away, winning
its cascade, and neither undoes a container
around the block; ``inherit`` takes the
enclosing container's settings where that
is stamped. The settings only change which
glyphs the reader's font shows; the words
stay on the page, in search, and in the
plain text, the reader's own controls
outside the block are unaffected, a
setting on the page frame, an inline
element, an image, a table, or a cell
states nothing, and the print stylesheet
resets it to ``normal``.
"""

from types import SimpleNamespace

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import (
    EpubParagraph, normalize_font_variation_settings)
from cypherlibrary.reader import (
    _STYLE, _block_html,
    _font_variation_settings_declarations,
    _segments_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def settings(found):
    return [(str(block), block.font_variation_settings)
            for block in found]


def test_inline_and_stylesheet_font_variation_settings():
    book = linked(
        '<div style="font-feature-settings: '
        '\'smcp\' 1">'
        '<p class="opening">abertura pesada</p>'
        "<p style='font-variation-settings: "
        "\"GRAD\" 50'>grau próprio</p>"
        "<p>prosa comum</p></div>",
        '.opening { font-variation-settings: '
        '"wght" 700; }')
    found = book.chapters[0].blocks
    assert settings(found) == [
        ("abertura pesada", '"wght" 700'),
        # A custom axis keeps its capitals: the
        # value is read as stated, never
        # lowercased on its way through the
        # cascade.
        ("grau próprio", '"GRAD" 50'),
        ("prosa comum", ""),
    ]
    # The opening keeps the container's feature
    # settings beside its variation settings.
    assert found[0].font_feature_settings == '"smcp" 1'
    html = _block_html(found[0], _segments_html(found[0].segments))
    assert "font-variation-settings:'wght' 700" in html
    html = _block_html(found[1], _segments_html(found[1].segments))
    assert "font-variation-settings:'GRAD' 50" in html


def test_values_ride_canonically_and_resets_alone():
    found = blocks(
        "<p style='font-variation-settings: "
        "\"wght\" +700.0'>sinal e zeros</p>"
        "<p style='font-variation-settings:  "
        "\"wdth\"  87.500 '>"
        "espaços</p>"
        "<p style=\"font-variation-settings: "
        "'opsz' 1.44e1\">aspas simples</p>"
        "<p style='font-variation-settings: "
        "\"slnt\" -.5'>meio</p>"
        "<p style='font-variation-settings: "
        "\"wght\" -0'>zero</p>"
        '<p style="font-variation-settings: normal">'
        "comum</p>"
        '<p style="font-variation-settings: initial">'
        "inicial</p>"
        '<p style="font-variation-settings: unset">'
        "desfeito</p>"
        '<p style="font-variation-settings: inherit">'
        "herdado</p>")
    assert settings(found) == [
        # The number rides plainly however the
        # book stated it: no leading sign, no
        # trailing zeros, no exponent, no
        # negative zero, and a bare fraction
        # gains its leading zero.
        ("sinal e zeros", '"wght" 700'),
        ("espaços", '"wdth" 87.5'),
        ("aspas simples", '"opsz" 14.4'),
        ("meio", '"slnt" -0.5'),
        ("zero", '"wght" 0'),
        # Normal is the initial value: the
        # font's own default axis positions,
        # riding as no stated settings, as
        # initial and unset do; inherit with
        # no container around it has none to
        # take.
        ("comum", ""),
        ("inicial", ""),
        ("desfeito", ""),
        ("herdado", ""),
    ]


def test_lists_sort_dedupe_and_keep_case_apart():
    found = blocks(
        "<p style='font-variation-settings: "
        "\"wght\" 700, \"GRAD\" 50, \"wdth\" 87.5'>"
        "reordenado</p>"
        "<p style='font-variation-settings: "
        "\"wght\" 700, \"wght\" 400, \"WGHT\" 100'>"
        "repetido</p>"
        "<p style='font-variation-settings: "
        "\"wght\" 10000, \"wdth\" -10000'>"
        "extremos</p>")
    assert settings(found) == [
        # A list rides sorted by tag however
        # the book ordered it.
        ("reordenado",
         '"GRAD" 50, "wdth" 87.5, "wght" 700'),
        # A repeated tag keeps its last stated
        # value, and the uppercase tag is a
        # different axis from the lowercase
        # one, so both ride.
        ("repetido", '"WGHT" 100, "wght" 400'),
        ("extremos", '"wdth" -10000, "wght" 10000'),
    ]
    html = _block_html(found[0], _segments_html(found[0].segments))
    assert ("font-variation-settings:'GRAD' 50, "
            "'wdth' 87.5, 'wght' 700") in html


def test_punctuation_inside_a_tag_rides():
    book = linked(
        "<p style='font-variation-settings: "
        "\"a,bc\" 1, \"a;bc\" 2, \"a:bc\" 3'>"
        "inline</p>"
        '<p class="punct">folha</p>',
        '.punct { font-variation-settings: '
        '"a}bc" 4, "a/*b" 5; }')
    assert settings(book.chapters[0].blocks) == [
        # A tag is four printable characters,
        # punctuation included: a comma, a
        # semicolon, or a colon inside the
        # quotes separates nothing.
        ("inline", '"a,bc" 1, "a:bc" 3, "a;bc" 2'),
        # Nor does a brace close the rule early
        # or comment marks inside the quotes
        # open a comment.
        ("folha", '"a/*b" 5, "a}bc" 4'),
    ]


def test_cascade_specificity_source_order_and_important():
    book = linked(
        '<p class="x" style="font-variation-settings: '
        'normal">um</p>'
        '<p class="y" style="font-variation-settings: '
        'normal">dois</p>'
        '<p class="y" style="font-variation-settings: '
        'normal !important">três</p>'
        '<p id="z" class="x">quatro</p>'
        '<p class="late">cinco</p>'
        '<p class="early">seis</p>'
        "<p style='font-variation-settings: "
        "\"wght\" 700; "
        "font-variation-settings: \"wdth\" 87.5'>"
        "sete</p>"
        "<p style='font-variation-settings: "
        "\"wght\" 700; "
        "font-variation-settings: bogus'>oito</p>"
        '<p class="imp" style="font-variation-settings: '
        'unset">nove</p>'
        '<p class="x" style="font-variation-settings: '
        'unset">dez</p>',
        '.x { font-variation-settings: "wght" 700; }'
        '.y { font-variation-settings: "wdth" 87.5 '
        '!important; }'
        '#z { font-variation-settings: "opsz" 14; }'
        '.late { font-variation-settings: normal; }'
        '.late { font-variation-settings: "wght" 700; }'
        '.early { font-variation-settings: "wght" 700; }'
        '.early { font-variation-settings: normal; }'
        '.imp { font-variation-settings: "GRAD" 50 '
        '!important; }')
    assert settings(book.chapters[0].blocks) == [
        # A stated normal overrides the
        # stylesheet settings.
        ("um", ""),
        # A stylesheet !important beats a normal
        # inline normal; an inline !important
        # beats everything.
        ("dois", '"wdth" 87.5'),
        ("três", ""),
        # An id rule beats a class rule.
        ("quatro", '"opsz" 14'),
        # Equal specificity: the later rule in
        # source order wins, reset included.
        ("cinco", '"wght" 700'),
        ("seis", ""),
        # Within one block the last valid
        # statement wins; an unread one states
        # nothing and the earlier list stands.
        ("sete", '"wdth" 87.5'),
        ("oito", '"wght" 700'),
        # A stylesheet !important beats a normal
        # inline reset too, and a stated unset
        # resets the stylesheet list away where
        # nothing stronger stands.
        ("nove", '"GRAD" 50'),
        ("dez", ""),
    ]


def test_resets_and_inherit():
    found = blocks(
        "<div style='font-variation-settings: "
        "\"wght\" 700'>"
        '<p style="font-variation-settings: inherit">'
        "herda</p>"
        '<p style="font-variation-settings: unset">'
        "desfaz</p>"
        '<p style="font-variation-settings: initial">'
        "reinicia</p>"
        '<p style="font-variation-settings: normal">'
        "comum</p>"
        "<p style='font-variation-settings: "
        "\"wdth\" 87.5'>próprio</p>"
        "</div>"
        '<p style="font-variation-settings: inherit">'
        "sem pai</p>")
    assert settings(found) == [
        # The settings are carried at block
        # level: inherit takes the container's
        # stamped list, and a stated reset
        # removes only the block's own list,
        # not the container's.
        ("herda", '"wght" 700'),
        ("desfaz", '"wght" 700'),
        ("reinicia", '"wght" 700'),
        ("comum", '"wght" 700'),
        # A block's own list escapes the
        # container's whole.
        ("próprio", '"wdth" 87.5'),
        ("sem pai", ""),
    ]


def test_nested_inherit_and_own_value_inside_container():
    found = blocks(
        "<div style='font-variation-settings: "
        "\"wght\" 700'>"
        '<div style="font-variation-settings: unset">'
        "<p>aninhado</p></div>"
        '<div style="font-variation-settings: normal">'
        '<p style="font-variation-settings: inherit">'
        "herda perto</p>"
        "<p style='font-variation-settings: "
        "\"wdth\" 87.5'>próprio</p>"
        "</div></div>")
    assert settings(found) == [
        # A container stating only a reset
        # states no settings of its own, so
        # the outer container's list still
        # stamps the blocks inside it, and a
        # block's own list stands beside it.
        ("aninhado", '"wght" 700'),
        ("herda perto", '"wght" 700'),
        ("próprio", '"wdth" 87.5'),
    ]


def test_container_stamps_inner_blocks():
    book = linked(
        '<div class="display"><p>dentro um</p>'
        '<p style="font-variation-settings: normal">'
        "próprio</p>"
        "<div style='font-variation-settings: "
        "\"wdth\" 87.5'><p>aninhado</p></div></div>"
        "<p>fora</p>",
        '.display { font-variation-settings: '
        '"wght" 700; }')
    assert settings(book.chapters[0].blocks) == [
        # A container's settings are stamped on
        # each block inside it; a block's own
        # reset removes only its own list, not
        # the container's, and the nearest
        # stated list wins whole.
        ("dentro um", '"wght" 700'),
        ("próprio", '"wght" 700'),
        ("aninhado", '"wdth" 87.5'),
        ("fora", ""),
    ]


def test_list_details_and_figure():
    found = blocks(
        "<ul style='font-variation-settings: "
        "\"wght\" 700'>"
        "<li>item um</li>"
        '<li style="font-variation-settings: normal">'
        "item dois</li>"
        "</ul>"
        "<details style='font-variation-settings: "
        "\"wdth\" 87.5'>"
        "<summary>rótulo</summary><p>dentro</p>"
        "</details>"
        "<figure style='font-variation-settings: "
        "\"opsz\" 14'>"
        "<figcaption>legenda</figcaption></figure>")
    items = [(block.kind, str(block),
              block.font_variation_settings)
             for block in found
             if block.kind == "li"]
    assert items == [
        ("li", "item um", '"wght" 700'),
        # The item's own reset removes only its
        # own list, not the list's.
        ("li", "item dois", '"wght" 700'),
    ]
    inner = []
    for block in found:
        for group in (getattr(block, "summary_blocks", []),
                      getattr(block, "blocks", []),
                      getattr(block, "ordered_blocks", [])):
            inner.extend(
                (str(part), part.font_variation_settings)
                for part in group
                if isinstance(part, EpubParagraph))
    assert inner == [
        ("rótulo", '"wdth" 87.5'),
        ("dentro", '"wdth" 87.5'),
        ("legenda", '"opsz" 14'),
    ]


def test_hostile_and_unread_values_state_nothing():
    many = ", ".join(
        f'"a{index:03d}" {index}' for index in range(17))
    found = blocks(
        '<p style="font-variation-settings: url(x)">'
        "imagem</p>"
        "<p style='font-variation-settings: wght 700'>"
        "sem aspas</p>"
        "<p style='font-variation-settings: "
        "\"wgh\" 700'>curta</p>"
        "<p style='font-variation-settings: "
        "\"wghts\" 700'>longa</p>"
        "<p style='font-variation-settings: "
        "\"wght\"'>sem número</p>"
        "<p style='font-variation-settings: "
        "\"wght\" 700,'>vírgula final</p>"
        "<p style='font-variation-settings: "
        "\"wght\" 10000.1'>acima</p>"
        "<p style='font-variation-settings: "
        "\"wght\" -10001'>abaixo</p>"
        "<p style='font-variation-settings: "
        "\"wght\" 1e999999'>enorme</p>"
        "<p style='font-variation-settings: "
        "\"wght\" 700px'>unidade</p>"
        "<p style='font-variation-settings: "
        "\"wg\\ht\" 700'>escape</p>"
        f"<p style='font-variation-settings: {many}'>"
        "muitas</p>"
        '<p style="font-variation-settings: revert">'
        "revertido</p>"
        '<p style="font-variation-settings: var(--a)">'
        "variável</p>"
        "<p style='font-variation-settings: "
        "\"wght\" calc(700)'>calculado</p>"
        "<p style='-webkit-font-variation-settings: "
        "\"wght\" 700'>prefixo</p>"
        '<p style="font-feature-settings: '
        '\'smcp\' 1">recurso</p>'
        '<p style="font-variation-settings: ">vazio</p>'
        '<p style="font-variation-settings: bogus">'
        "desconhecido</p>"
        "<p style='font-variation-settings: "
        "\"wght\" 700; "
        "font-variation-settings: bogus'>"
        "antes válido</p>"
        "<p>antes <span style='font-variation-settings: "
        "\"wght\" 700'>meio</span> depois</p>"
        '<p>antes <img src="x.png" alt="figura" '
        "style='font-variation-settings: "
        "\"wght\" 700'/> depois</p>"
        "<table style='font-variation-settings: "
        "\"wght\" 700'><tr>"
        "<td style='font-variation-settings: "
        "\"wght\" 700'>célula</td>"
        "</tr></table>")
    assert settings(found) == [
        # One invalid component invalidates the
        # whole declaration, as in CSS; a
        # vendor-prefixed spelling is not read
        # either, and nothing is fetched.
        ("imagem", ""),
        ("sem aspas", ""),
        ("curta", ""),
        ("longa", ""),
        ("sem número", ""),
        ("vírgula final", ""),
        ("acima", ""),
        ("abaixo", ""),
        ("enorme", ""),
        ("unidade", ""),
        ("escape", ""),
        ("muitas", ""),
        ("revertido", ""),
        ("variável", ""),
        ("calculado", ""),
        ("prefixo", ""),
        # The feature settings are not read
        # here; only the variation settings
        # are.
        ("recurso", ""),
        ("vazio", ""),
        ("desconhecido", ""),
        ("antes válido", '"wght" 700'),
        # Settings on an inline element alone,
        # an image, a table, or a cell are not
        # read: they ride at block level.
        ("antes meio depois", ""),
        ("antes", ""),
        ("depois", ""),
        ("célula", ""),
    ]


def test_page_frame_is_not_read():
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        "style='font-variation-settings: "
        "\"wght\" 700'>"
        "<head>"
        "<title>Capítulo</title></head>"
        "<body style='font-variation-settings: "
        "\"wght\" 700'>"
        "<p>prosa</p>"
        "<p style='font-variation-settings: "
        "\"wght\" 700'>quadro</p>"
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", xhtml)]))
    assert settings(book.chapters[0].blocks) == [
        # The page's own frame is the reader's
        # to choose: a book cannot set every
        # axis in the chapter from the frame.
        ("prosa", ""),
        ("quadro", '"wght" 700'),
    ]


def test_reader_revalidates_a_forged_block_value():
    assert normalize_font_variation_settings(
        '"wght" 700') == '"wght" 700'
    assert normalize_font_variation_settings(
        ' "GRAD" 50, "wght" 700.0 ') == (
            '"GRAD" 50, "wght" 700')
    assert normalize_font_variation_settings(
        '"wght" 700, "wght" 400') == '"wght" 400'
    assert normalize_font_variation_settings("normal") == ""
    assert normalize_font_variation_settings("initial") == ""
    assert normalize_font_variation_settings("unset") == ""
    assert normalize_font_variation_settings("inherit") == ""
    assert normalize_font_variation_settings("revert") == ""
    assert normalize_font_variation_settings("wght 700") == ""
    assert normalize_font_variation_settings('"wgh" 700') == ""
    assert normalize_font_variation_settings(
        '"wght" 10001') == ""
    assert normalize_font_variation_settings(
        '"wght" 1e-999999') == ""
    assert normalize_font_variation_settings(
        '"wght" 1e100000000000000000000') == ""
    assert normalize_font_variation_settings(
        '"wg\x01ht" 700') == ""
    assert normalize_font_variation_settings(
        '"wght" 700; background:url(x)') == ""
    assert normalize_font_variation_settings(None) == ""
    assert _font_variation_settings_declarations(
        EpubParagraph(
            "x", font_variation_settings='"wght" 700')) == [
                "font-variation-settings:'wght' 700"]
    assert _font_variation_settings_declarations(
        EpubParagraph("x")) == []
    # A hand-built block carrying hostile text
    # can only ever produce the canonical
    # list.
    forged = SimpleNamespace(
        font_variation_settings='"wght" 700; } body { '
        "display:none")
    assert _font_variation_settings_declarations(forged) == []
    forged = SimpleNamespace(
        font_variation_settings='"GRAD" 50, "wght" 700.0')
    assert _font_variation_settings_declarations(forged) == [
        "font-variation-settings:'GRAD' 50, 'wght' 700"]
    forged = SimpleNamespace(
        font_variation_settings="normal")
    assert _font_variation_settings_declarations(forged) == []
    # A tag carrying an entity's spelling is
    # escaped on emission, so the browser
    # hands the CSS parser the tag as stated
    # rather than the character it names.
    forged = SimpleNamespace(
        font_variation_settings='"&lt;" 1')
    assert _font_variation_settings_declarations(forged) == [
        "font-variation-settings:'&amp;lt;' 1"]
    # The print stylesheet still resets every
    # variation setting, so the emitted
    # declaration never reaches paper.
    print_block = _STYLE.split("@media print{", 1)[1]
    assert ("font-variation-settings:normal!important"
            in print_block)


def test_plain_text_and_search_are_unchanged():
    found = blocks(
        "<p style='font-variation-settings: "
        "\"wght\" 700'>palavra procurada</p>")
    assert [str(block) for block in found] == [
        "palavra procurada"]
    assert found[0].font_variation_settings == '"wght" 700'


def test_html_fallback_reads_it_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        '<style>.opening { font-variation-settings: '
        '"wght" 700; }</style>'
        "</head><body>"
        '<p class="opening">quadro solto'
        "<div style='font-variation-settings:"
        "\"GRAD\" 50'>"
        "<p>dentro"
        '<p style="font-variation-settings:inherit">'
        "herda</div>"
        '<div style="font-variation-settings:normal">'
        "<ul style='font-variation-settings:"
        "\"wdth\" 87.5'>"
        "<li>item aninhado</ul></div>"
        "<ul style='font-variation-settings:"
        "\"opsz\" 14'>"
        "<li>item solto"
        "<li>outro item</ul>"
        "<p>fora</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block),
             block.font_variation_settings)
            for block in book.chapters[0].blocks] == [
        ("p", "quadro solto", '"wght" 700'),
        # A custom axis keeps its capitals in
        # the fallback too.
        ("p", "dentro", '"GRAD" 50'),
        # An inherit in the fallback takes the
        # container's settings the same way.
        ("p", "herda", '"GRAD" 50'),
        # The list inside the container states
        # the settings the container's reset
        # does not, so the item carries them.
        ("li", "item aninhado", '"wdth" 87.5'),
        ("li", "item solto", '"opsz" 14'),
        ("li", "outro item", '"opsz" 14'),
        ("p", "fora", ""),
    ]
