"""EPUB CSS font-feature-settings: the
low-level OpenType switches a book flips
in the font itself (``"smcp"`` small
capitals for a chapter opening, ``"onum"``
old-style figures in prose, ``"tnum"``
tabular figures in a column of numbers,
``"frac"`` fractions, ``"liga"``/``"kern"``
ligatures and kerning on or off) used to
flatten to the font's own defaults; the
block's touch action rode, its feature
settings did not. The reader now reads
``font-feature-settings`` from inline
styles and the chapter's stylesheets
under the same cascade as the touch
action, reduced to its canonical form —
at most sixteen settings, each a quoted
four-character tag of ASCII letters and
digits, lowercased, beside the integer it
is set to (a bare tag or ``on`` is 1,
``off`` is 0, a stated integer from 0 to
100 rides as stated), sorted by tag with
a repeated tag keeping its last stated
value — and no CSS text reaches the page.
``normal`` is the initial value, the
font's own defaults, so it rides as the
reset it is. An unquoted tag, a tag of
any other length or with a non-ASCII
character, an empty list or a trailing
comma, a negative, fractional, or
over-100 number, more than sixteen
settings, ``url()``, ``var()``, ``calc()``,
``revert``, a vendor-prefixed spelling,
and any other value are invalid
declarations that take no part in the
cascade — nothing is fetched. The
property inherits in a browser; this
reader carries it at block level as it
carries the scrollbar colours — a
container's settings are stamped on each
text block inside it, the nearest stated
list winning whole, a block's own over
its container's, and settings stated on
an inline element or an image alone are
not read. A stated ``normal`` or
``initial`` resets the settings away,
winning its cascade, and neither undoes a
container around the block; ``inherit``
and ``unset`` — ``unset`` states the
inherited value here, as the property
inherits — take the enclosing
container's settings where that is
stamped. The settings only change which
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
    EpubParagraph, normalize_font_feature_settings)
from cypherlibrary.reader import (
    _STYLE, _block_html,
    _font_feature_settings_declarations,
    _segments_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def settings(found):
    return [(str(block), block.font_feature_settings)
            for block in found]


def test_inline_and_stylesheet_font_feature_settings():
    book = linked(
        '<div style="touch-action: none">'
        '<p class="opening">abertura em versalete</p>'
        "<p style='font-feature-settings: \"onum\" on'>"
        "algarismos antigos</p>"
        "<p>prosa comum</p></div>",
        '.opening { font-feature-settings: "smcp" 1; }')
    found = book.chapters[0].blocks
    assert settings(found) == [
        ("abertura em versalete", '"smcp" 1'),
        ("algarismos antigos", '"onum" 1'),
        ("prosa comum", ""),
    ]
    # The opening keeps the container's touch
    # action beside its feature settings.
    assert found[0].touch_action == "none"
    html = _block_html(found[0], _segments_html(found[0].segments))
    assert 'font-feature-settings:"smcp" 1' in html
    html = _block_html(found[1], _segments_html(found[1].segments))
    assert 'font-feature-settings:"onum" 1' in html


def test_values_ride_canonically_and_resets_alone():
    found = blocks(
        "<p style='font-feature-settings: \"LIGA\"'>"
        "maiúsculas</p>"
        "<p style='font-feature-settings:  \"kern\"  '>"
        "espaços</p>"
        "<p style=\"font-feature-settings: 'frac' 2\">"
        "aspas simples</p>"
        '<p style="font-feature-settings: normal">'
        "comum</p>"
        '<p style="font-feature-settings: initial">'
        "inicial</p>"
        '<p style="font-feature-settings: unset">'
        "desfeito</p>")
    assert settings(found) == [
        # The tag rides lowercased in double
        # quotes however the book quoted it,
        # and a bare tag states 1.
        ("maiúsculas", '"liga" 1'),
        ("espaços", '"kern" 1'),
        ("aspas simples", '"frac" 2'),
        # Normal is the initial value: the
        # font's own defaults, riding as no
        # stated settings, as initial does;
        # unset states the inherited value
        # here, as the property inherits, and
        # with no container around it there is
        # none to take.
        ("comum", ""),
        ("inicial", ""),
        ("desfeito", ""),
    ]


def test_lists_sort_dedupe_and_state_on_off():
    found = blocks(
        "<p style='font-feature-settings: \"tnum\" on, "
        "\"liga\" off, \"smcp\"'>reordenado</p>"
        "<p style='font-feature-settings: \"frac\" 2, "
        "\"liga\" 1, \"liga\" 0'>repetido</p>"
        "<p style='font-feature-settings: \"a1b2\" 100, "
        "\"kern\" 0'>extremos</p>")
    assert settings(found) == [
        # A list rides sorted by tag however
        # the book ordered it; on and a bare
        # tag state 1, off states 0.
        ("reordenado",
         '"liga" 0, "smcp" 1, "tnum" 1'),
        # A repeated tag keeps its last stated
        # value.
        ("repetido", '"frac" 2, "liga" 0'),
        ("extremos", '"a1b2" 100, "kern" 0'),
    ]
    html = _block_html(found[0], _segments_html(found[0].segments))
    assert ('font-feature-settings:"liga" 0, '
            '"smcp" 1, "tnum" 1') in html


def test_cascade_specificity_source_order_and_important():
    book = linked(
        '<p class="x" style="font-feature-settings: '
        'normal">um</p>'
        '<p class="y" style="font-feature-settings: '
        'normal">dois</p>'
        '<p class="y" style="font-feature-settings: '
        'normal !important">três</p>'
        '<p id="z" class="x">quatro</p>'
        '<p class="late">cinco</p>'
        '<p class="early">seis</p>'
        "<p style='font-feature-settings: \"liga\" 0; "
        "font-feature-settings: \"smcp\" 1'>sete</p>"
        "<p style='font-feature-settings: \"liga\" 0; "
        "font-feature-settings: bogus'>oito</p>"
        '<p class="imp" style="font-feature-settings: '
        'normal">nove</p>',
        '.x { font-feature-settings: "smcp" 1; }'
        '.y { font-feature-settings: "tnum" 1 '
        '!important; }'
        '#z { font-feature-settings: "frac" 1; }'
        '.late { font-feature-settings: normal; }'
        '.late { font-feature-settings: "onum" 1; }'
        '.early { font-feature-settings: "onum" 1; }'
        '.early { font-feature-settings: normal; }'
        '.imp { font-feature-settings: "kern" 0 '
        '!important; }')
    assert settings(book.chapters[0].blocks) == [
        # A stated normal overrides the
        # stylesheet settings.
        ("um", ""),
        # A stylesheet !important beats a normal
        # inline normal; an inline !important
        # beats everything.
        ("dois", '"tnum" 1'),
        ("três", ""),
        # An id rule beats a class rule.
        ("quatro", '"frac" 1'),
        # Equal specificity: the later rule in
        # source order wins, reset included.
        ("cinco", '"onum" 1'),
        ("seis", ""),
        # Within one block the last valid
        # statement wins; an unread one states
        # nothing and the earlier list stands.
        ("sete", '"smcp" 1'),
        ("oito", '"liga" 0'),
        # A stylesheet !important beats a normal
        # inline reset too.
        ("nove", '"kern" 0'),
    ]


def test_resets_and_inherit():
    found = blocks(
        "<div style='font-feature-settings: \"onum\" 1'>"
        '<p style="font-feature-settings: inherit">'
        "herda</p>"
        '<p style="font-feature-settings: unset">'
        "desfaz</p>"
        '<p style="font-feature-settings: initial">'
        "reinicia</p>"
        '<p style="font-feature-settings: normal">'
        "comum</p>"
        "<p style='font-feature-settings: \"tnum\" 1'>"
        "próprio</p>"
        "</div>"
        '<p style="font-feature-settings: inherit">'
        "sem pai</p>")
    assert settings(found) == [
        # The settings are carried at block
        # level: inherit and unset take the
        # container's stamped list, as the
        # property inherits; a stated reset
        # removes only the block's own list,
        # not the container's.
        ("herda", '"onum" 1'),
        ("desfaz", '"onum" 1'),
        ("reinicia", '"onum" 1'),
        ("comum", '"onum" 1'),
        # A block's own list escapes the
        # container's whole.
        ("próprio", '"tnum" 1'),
        ("sem pai", ""),
    ]


def test_nested_inherit_and_own_value_inside_container():
    found = blocks(
        "<div style='font-feature-settings: \"onum\" 1'>"
        '<div style="font-feature-settings: unset">'
        "<p>aninhado</p></div>"
        '<div style="font-feature-settings: normal">'
        '<p style="font-feature-settings: inherit">'
        "herda perto</p>"
        "<p style='font-feature-settings: \"smcp\" 1'>"
        "próprio</p>"
        "</div></div>")
    assert settings(found) == [
        # A container's own unset resolves
        # against the container around it
        # before it stamps the blocks inside.
        ("aninhado", '"onum" 1'),
        # A nearer container stating only the
        # reset states no settings of its own,
        # so the outer container's list still
        # stamps the blocks inside it, and a
        # block's own list stands beside it.
        ("herda perto", '"onum" 1'),
        ("próprio", '"smcp" 1'),
    ]


def test_container_stamps_inner_blocks():
    book = linked(
        '<div class="figures"><p>dentro um</p>'
        '<p style="font-feature-settings: normal">'
        "próprio</p>"
        "<div style='font-feature-settings: "
        "\"smcp\" 1'><p>aninhado</p></div></div>"
        "<p>fora</p>",
        '.figures { font-feature-settings: "tnum" 1; }')
    assert settings(book.chapters[0].blocks) == [
        # A container's settings are stamped on
        # each block inside it; a block's own
        # reset removes only its own list, not
        # the container's, and the nearest
        # stated list wins whole.
        ("dentro um", '"tnum" 1'),
        ("próprio", '"tnum" 1'),
        ("aninhado", '"smcp" 1'),
        ("fora", ""),
    ]


def test_list_details_and_figure():
    found = blocks(
        "<ul style='font-feature-settings: \"tnum\" 1'>"
        "<li>item um</li>"
        '<li style="font-feature-settings: normal">'
        "item dois</li>"
        "</ul>"
        "<details style='font-feature-settings: "
        "\"smcp\" 1'>"
        "<summary>rótulo</summary><p>dentro</p>"
        "</details>"
        "<figure style='font-feature-settings: "
        "\"onum\" 1'>"
        "<figcaption>legenda</figcaption></figure>")
    items = [(block.kind, str(block),
              block.font_feature_settings)
             for block in found
             if block.kind == "li"]
    assert items == [
        ("li", "item um", '"tnum" 1'),
        # The item's own reset removes only its
        # own list, not the list's.
        ("li", "item dois", '"tnum" 1'),
    ]
    inner = []
    for block in found:
        for group in (getattr(block, "summary_blocks", []),
                      getattr(block, "blocks", []),
                      getattr(block, "ordered_blocks", [])):
            inner.extend(
                (str(part), part.font_feature_settings)
                for part in group
                if isinstance(part, EpubParagraph))
    assert inner == [
        ("rótulo", '"smcp" 1'),
        ("dentro", '"smcp" 1'),
        ("legenda", '"onum" 1'),
    ]


def test_hostile_and_unread_values_state_nothing():
    many = ", ".join(
        f'"a{index:03d}"' for index in range(17))
    found = blocks(
        '<p style="font-feature-settings: url(x)">'
        "imagem</p>"
        "<p style='font-feature-settings: liga 1'>"
        "sem aspas</p>"
        "<p style='font-feature-settings: \"lig\" 1'>"
        "curta</p>"
        "<p style='font-feature-settings: \"ligaa\" 1'>"
        "longa</p>"
        "<p style='font-feature-settings: \"líga\" 1'>"
        "acentuada</p>"
        "<p style='font-feature-settings: \"liga\",'>"
        "vírgula final</p>"
        "<p style='font-feature-settings: \"liga\" -1'>"
        "negativo</p>"
        "<p style='font-feature-settings: \"liga\" 101'>"
        "acima</p>"
        "<p style='font-feature-settings: \"liga\" 1.5'>"
        "fracionário</p>"
        f"<p style='font-feature-settings: {many}'>"
        "muitas</p>"
        '<p style="font-feature-settings: revert">'
        "revertido</p>"
        '<p style="font-feature-settings: var(--a)">'
        "variável</p>"
        "<p style='font-feature-settings: calc(1)'>"
        "calculado</p>"
        "<p style='-webkit-font-feature-settings: "
        "\"liga\" 0'>prefixo</p>"
        '<p style="touch-action: none">toque</p>'
        '<p style="font-feature-settings: ">vazio</p>'
        '<p style="font-feature-settings: bogus">'
        "desconhecido</p>"
        "<p style='font-feature-settings: \"liga\" 0; "
        "font-feature-settings: bogus'>antes válido</p>"
        "<p>antes <span style='font-feature-settings: "
        "\"smcp\" 1'>meio</span> depois</p>"
        '<p>antes <img src="x.png" alt="figura" '
        "style='font-feature-settings: \"smcp\" 1'/> "
        "depois</p>"
        "<table style='font-feature-settings: "
        "\"tnum\" 1'><tr>"
        "<td style='font-feature-settings: \"tnum\" 1'>"
        "célula</td>"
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
        ("acentuada", ""),
        ("vírgula final", ""),
        ("negativo", ""),
        ("acima", ""),
        ("fracionário", ""),
        ("muitas", ""),
        ("revertido", ""),
        ("variável", ""),
        ("calculado", ""),
        ("prefixo", ""),
        # The touch action is not read here;
        # only the feature settings are.
        ("toque", ""),
        ("vazio", ""),
        ("desconhecido", ""),
        ("antes válido", '"liga" 0'),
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
        "style='font-feature-settings: \"smcp\" 1'>"
        "<head>"
        "<title>Capítulo</title></head>"
        "<body style='font-feature-settings: "
        "\"smcp\" 1'>"
        "<p>prosa</p>"
        "<p style='font-feature-settings: \"smcp\" 1'>"
        "quadro</p>"
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", xhtml)]))
    assert settings(book.chapters[0].blocks) == [
        # The page's own frame is the reader's
        # to choose: a book cannot set every
        # glyph in the chapter from the frame.
        ("prosa", ""),
        ("quadro", '"smcp" 1'),
    ]


def test_reader_revalidates_a_forged_block_value():
    assert normalize_font_feature_settings(
        '"smcp" 1') == '"smcp" 1'
    assert normalize_font_feature_settings(
        ' "TNUM" ON, "liga" off ') == (
            '"liga" 0, "tnum" 1')
    assert normalize_font_feature_settings(
        '"liga" 1, "liga" 0') == '"liga" 0'
    assert normalize_font_feature_settings("normal") == ""
    assert normalize_font_feature_settings("initial") == ""
    assert normalize_font_feature_settings("unset") == ""
    assert normalize_font_feature_settings("inherit") == ""
    assert normalize_font_feature_settings("revert") == ""
    assert normalize_font_feature_settings("liga 1") == ""
    assert normalize_font_feature_settings('"lig" 1') == ""
    assert normalize_font_feature_settings(
        '"liga" 101') == ""
    assert normalize_font_feature_settings(
        '"liga" 1; background:url(x)') == ""
    assert normalize_font_feature_settings(None) == ""
    assert _font_feature_settings_declarations(
        EpubParagraph(
            "x", font_feature_settings='"smcp" 1')) == [
                'font-feature-settings:"smcp" 1']
    assert _font_feature_settings_declarations(
        EpubParagraph("x")) == []
    # A hand-built block carrying hostile text
    # can only ever produce the canonical
    # list.
    forged = SimpleNamespace(
        font_feature_settings='"smcp" 1; } body { '
        "display:none")
    assert _font_feature_settings_declarations(forged) == []
    forged = SimpleNamespace(
        font_feature_settings='"TNUM" on, "liga" off')
    assert _font_feature_settings_declarations(forged) == [
        'font-feature-settings:"liga" 0, "tnum" 1']
    forged = SimpleNamespace(
        font_feature_settings="normal")
    assert _font_feature_settings_declarations(forged) == []
    # The print stylesheet still resets every
    # feature setting, so the emitted
    # declaration never reaches paper.
    print_block = _STYLE.split("@media print{", 1)[1]
    assert ("font-feature-settings:normal!important"
            in print_block)


def test_plain_text_and_search_are_unchanged():
    found = blocks(
        "<p style='font-feature-settings: \"smcp\" 1'>"
        "palavra procurada</p>")
    assert [str(block) for block in found] == [
        "palavra procurada"]
    assert found[0].font_feature_settings == '"smcp" 1'


def test_html_fallback_reads_it_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        '<style>.opening { font-feature-settings: '
        '"smcp" 1; }</style>'
        "</head><body>"
        '<p class="opening">quadro solto'
        "<div style='font-feature-settings:\"tnum\" 1'>"
        "<p>dentro"
        '<p style="font-feature-settings:unset">'
        "herda</div>"
        '<div style="font-feature-settings:normal">'
        "<ul style='font-feature-settings:\"onum\" 1'>"
        "<li>item aninhado</ul></div>"
        "<ul style='font-feature-settings:\"frac\" 1'>"
        "<li>item solto"
        "<li>outro item</ul>"
        "<p>fora</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block),
             block.font_feature_settings)
            for block in book.chapters[0].blocks] == [
        ("p", "quadro solto", '"smcp" 1'),
        ("p", "dentro", '"tnum" 1'),
        # An unset in the fallback takes the
        # container's settings the same way,
        # as the property inherits.
        ("p", "herda", '"tnum" 1'),
        # The list inside the container states
        # the settings the container's reset
        # does not, so the item carries them.
        ("li", "item aninhado", '"onum" 1'),
        ("li", "item solto", '"frac" 1'),
        ("li", "outro item", '"frac" 1'),
        ("p", "fora", ""),
    ]
