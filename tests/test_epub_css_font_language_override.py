"""EPUB CSS font-language-override: the
OpenType language system a book asks the
font to use for a passage instead of the
one its language would pick (``"TRK"`` so
a Turkish passage gets its dotted and
dotless i forms, ``"SRB"`` for Serbian
Cyrillic letter shapes, ``"AZE"`` for
Azerbaijani) used to flatten to the
passage's own language system; the block's
feature and variation settings rode, its
language override did not. The reader now
reads ``font-language-override`` from
inline styles and the chapter's
stylesheets under the same cascade as the
feature settings, reduced to its canonical
form — one quoted tag of one to eight
ASCII letters and digits, uppercased
however the book cased it (registered
OpenType language tags are uppercase),
with the padding spaces a registered tag
is stated with (``"TRK "``) trimmed away
— and no CSS text reaches the page.
``normal`` is the initial value, the
language system the passage's own
language picks, so it rides as the reset
it is. An unquoted tag, an empty string,
a tag over eight characters or with a
space inside it, a quote, a backslash
escape, or a non-ASCII character in it,
more than one string, ``url()``,
``var()``, ``calc()``, ``revert``, a
vendor-prefixed spelling, and any other
value are invalid declarations that take
no part in the cascade — nothing is
fetched. This reader carries the override
at block level as it carries the feature
settings — a container's override is
stamped on each text block inside it, the
nearest stated tag winning whole, a
block's own over its container's, and an
override stated on an inline element or
an image alone is not read. A stated
``normal`` or ``initial`` resets the
override away, winning its cascade, and
neither undoes a container around the
block; ``inherit`` — or ``unset``, which
states the same for an inherited property
— takes the enclosing container's
override where that is stamped. The
override only changes which glyphs the
reader's font shows; the words stay on
the page, in search, and in the plain
text, the reader's own controls outside
the block are unaffected, an override on
the page frame, an inline element, an
image, a table, or a cell states nothing,
and the print stylesheet resets it to
``normal``.
"""

from types import SimpleNamespace

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import (
    EpubParagraph, normalize_font_language_override)
from cypherlibrary.reader import (
    _STYLE, _block_html,
    _font_language_override_declarations,
    _segments_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def overrides(found):
    return [(str(block), block.font_language_override)
            for block in found]


def test_inline_and_stylesheet_font_language_override():
    book = linked(
        '<div style="font-feature-settings: '
        '\'smcp\' 1">'
        '<p class="turkish">abertura turca</p>'
        "<p style='font-language-override: "
        "\"SRB\"'>cirílico sérvio</p>"
        "<p>prosa comum</p></div>",
        '.turkish { font-language-override: '
        '"TRK"; }')
    found = book.chapters[0].blocks
    assert overrides(found) == [
        ("abertura turca", '"TRK"'),
        ("cirílico sérvio", '"SRB"'),
        ("prosa comum", ""),
    ]
    # The opening keeps the container's feature
    # settings beside its language override.
    assert found[0].font_feature_settings == '"smcp" 1'
    html = _block_html(found[0], _segments_html(found[0].segments))
    assert "font-language-override:'TRK'" in html
    html = _block_html(found[1], _segments_html(found[1].segments))
    assert "font-language-override:'SRB'" in html


def test_values_ride_canonically_and_resets_alone():
    found = blocks(
        "<p style='font-language-override: "
        "\"trk\"'>minúsculas</p>"
        "<p style='font-language-override:  "
        "\"AZE \" '>"
        "preenchimento</p>"
        '<p style="font-language-override: '
        "'srb'\">aspas simples</p>"
        "<p style='font-language-override: "
        "\"A\"'>uma letra</p>"
        "<p style='font-language-override: "
        "\"Ab3dEf7h\"'>oito</p>"
        '<p style="font-language-override: normal">'
        "comum</p>"
        '<p style="font-language-override: initial">'
        "inicial</p>"
        '<p style="font-language-override: unset">'
        "desfeito</p>"
        '<p style="font-language-override: inherit">'
        "herdado</p>")
    assert overrides(found) == [
        # The tag rides uppercase however the
        # book cased it: registered OpenType
        # language tags are uppercase, and the
        # padding spaces one is stated with
        # are trimmed away.
        ("minúsculas", '"TRK"'),
        ("preenchimento", '"AZE"'),
        ("aspas simples", '"SRB"'),
        ("uma letra", '"A"'),
        ("oito", '"AB3DEF7H"'),
        # Normal is the initial value: the
        # language system the passage's own
        # language picks, riding as no stated
        # override, as initial does; unset and
        # inherit with no container around
        # them have none to take.
        ("comum", ""),
        ("inicial", ""),
        ("desfeito", ""),
        ("herdado", ""),
    ]


def test_cascade_specificity_source_order_and_important():
    book = linked(
        '<p class="x" style="font-language-override: '
        'normal">um</p>'
        '<p class="y" style="font-language-override: '
        'normal">dois</p>'
        '<p class="y" style="font-language-override: '
        'normal !important">três</p>'
        '<p id="z" class="x">quatro</p>'
        '<p class="late">cinco</p>'
        '<p class="early">seis</p>'
        "<p style='font-language-override: "
        "\"TRK\"; "
        "font-language-override: \"SRB\"'>"
        "sete</p>"
        "<p style='font-language-override: "
        "\"TRK\"; "
        "font-language-override: bogus'>oito</p>"
        '<p class="imp" style="font-language-override: '
        'unset">nove</p>'
        '<p class="x" style="font-language-override: '
        'unset">dez</p>',
        '.x { font-language-override: "TRK"; }'
        '.y { font-language-override: "SRB" '
        '!important; }'
        '#z { font-language-override: "AZE"; }'
        '.late { font-language-override: normal; }'
        '.late { font-language-override: "TRK"; }'
        '.early { font-language-override: "TRK"; }'
        '.early { font-language-override: normal; }'
        '.imp { font-language-override: "SRB" '
        '!important; }')
    assert overrides(book.chapters[0].blocks) == [
        # A stated normal overrides the
        # stylesheet override.
        ("um", ""),
        # A stylesheet !important beats a normal
        # inline normal; an inline !important
        # beats everything.
        ("dois", '"SRB"'),
        ("três", ""),
        # An id rule beats a class rule.
        ("quatro", '"AZE"'),
        # Equal specificity: the later rule in
        # source order wins, reset included.
        ("cinco", '"TRK"'),
        ("seis", ""),
        # Within one block the last valid
        # statement wins; an unread one states
        # nothing and the earlier tag stands.
        ("sete", '"SRB"'),
        ("oito", '"TRK"'),
        # A stylesheet !important beats a normal
        # inline unset too, and a stated unset
        # takes no override from the stylesheet
        # where nothing stronger stands: the
        # property inherits, so unset states
        # inherit, not the stylesheet's tag.
        ("nove", '"SRB"'),
        ("dez", ""),
    ]


def test_resets_and_inherit():
    found = blocks(
        "<div style='font-language-override: "
        "\"TRK\"'>"
        '<p style="font-language-override: inherit">'
        "herda</p>"
        '<p style="font-language-override: unset">'
        "desfaz</p>"
        '<p style="font-language-override: initial">'
        "reinicia</p>"
        '<p style="font-language-override: normal">'
        "comum</p>"
        "<p style='font-language-override: "
        "\"SRB\"'>próprio</p>"
        "</div>"
        '<p style="font-language-override: inherit">'
        "sem pai</p>")
    assert overrides(found) == [
        # The override is carried at block
        # level: inherit and unset take the
        # container's stamped tag, and a stated
        # reset removes only the block's own
        # tag, not the container's.
        ("herda", '"TRK"'),
        ("desfaz", '"TRK"'),
        ("reinicia", '"TRK"'),
        ("comum", '"TRK"'),
        # A block's own tag escapes the
        # container's whole.
        ("próprio", '"SRB"'),
        ("sem pai", ""),
    ]


def test_nested_inherit_and_own_value_inside_container():
    found = blocks(
        "<div style='font-language-override: "
        "\"TRK\"'>"
        '<div style="font-language-override: unset">'
        "<p>aninhado</p></div>"
        '<div style="font-language-override: normal">'
        '<p style="font-language-override: inherit">'
        "herda perto</p>"
        "<p style='font-language-override: "
        "\"SRB\"'>próprio</p>"
        "</div></div>")
    assert overrides(found) == [
        # A container stating only a reset or
        # an unset states no override of its
        # own, so the outer container's tag
        # still stamps the blocks inside it,
        # and a block's own tag stands beside
        # it.
        ("aninhado", '"TRK"'),
        ("herda perto", '"TRK"'),
        ("próprio", '"SRB"'),
    ]


def test_container_stamps_inner_blocks():
    book = linked(
        '<div class="turkish"><p>dentro um</p>'
        '<p style="font-language-override: normal">'
        "próprio</p>"
        "<div style='font-language-override: "
        "\"SRB\"'><p>aninhado</p></div></div>"
        "<p>fora</p>",
        '.turkish { font-language-override: '
        '"TRK"; }')
    assert overrides(book.chapters[0].blocks) == [
        # A container's override is stamped on
        # each block inside it; a block's own
        # reset removes only its own tag, not
        # the container's, and the nearest
        # stated tag wins whole.
        ("dentro um", '"TRK"'),
        ("próprio", '"TRK"'),
        ("aninhado", '"SRB"'),
        ("fora", ""),
    ]


def test_list_details_and_figure():
    found = blocks(
        "<ul style='font-language-override: "
        "\"TRK\"'>"
        "<li>item um</li>"
        '<li style="font-language-override: normal">'
        "item dois</li>"
        "</ul>"
        "<details style='font-language-override: "
        "\"SRB\"'>"
        "<summary>rótulo</summary><p>dentro</p>"
        "</details>"
        "<figure style='font-language-override: "
        "\"AZE\"'>"
        "<figcaption>legenda</figcaption></figure>")
    items = [(block.kind, str(block),
              block.font_language_override)
             for block in found
             if block.kind == "li"]
    assert items == [
        ("li", "item um", '"TRK"'),
        # The item's own reset removes only its
        # own tag, not the list's.
        ("li", "item dois", '"TRK"'),
    ]
    inner = []
    for block in found:
        for group in (getattr(block, "summary_blocks", []),
                      getattr(block, "blocks", []),
                      getattr(block, "ordered_blocks", [])):
            inner.extend(
                (str(part), part.font_language_override)
                for part in group
                if isinstance(part, EpubParagraph))
    assert inner == [
        ("rótulo", '"SRB"'),
        ("dentro", '"SRB"'),
        ("legenda", '"AZE"'),
    ]


def test_hostile_and_unread_values_state_nothing():
    found = blocks(
        '<p style="font-language-override: url(x)">'
        "imagem</p>"
        "<p style='font-language-override: TRK'>"
        "sem aspas</p>"
        "<p style='font-language-override: "
        "\"\"'>vazia</p>"
        "<p style='font-language-override: "
        "\"ABCDEFGHI\"'>longa</p>"
        "<p style='font-language-override: "
        "\"TR K\"'>espaço dentro</p>"
        "<p style='font-language-override: "
        "\"TRK\" \"SRB\"'>duas</p>"
        "<p style='font-language-override: "
        "\"TR\\K\"'>escape</p>"
        "<p style='font-language-override: "
        "\"TR\x01K\"'>controle</p>"
        '<p style="font-language-override: revert">'
        "revertido</p>"
        '<p style="font-language-override: var(--a)">'
        "variável</p>"
        '<p style="font-language-override: '
        'calc(&quot;TRK&quot;)">calculado</p>'
        "<p style='-webkit-font-language-override: "
        "\"TRK\"'>prefixo</p>"
        '<p style="font-feature-settings: '
        '\'smcp\' 1">recurso</p>'
        "<p style='font-variation-settings: "
        "\"wght\" 700'>variação</p>"
        '<p style="font-language-override: ">vazio</p>'
        '<p style="font-language-override: bogus">'
        "desconhecido</p>"
        "<p style='font-language-override: "
        "\"TRK\"; "
        "font-language-override: bogus'>"
        "antes válido</p>"
        "<p>antes <span style='font-language-override: "
        "\"TRK\"'>meio</span> depois</p>"
        '<p>antes <img src="x.png" alt="figura" '
        "style='font-language-override: "
        "\"TRK\"'/> depois</p>"
        "<table style='font-language-override: "
        "\"TRK\"'><tr>"
        "<td style='font-language-override: "
        "\"TRK\"'>célula</td>"
        "</tr></table>")
    assert overrides(found) == [
        # One invalid component invalidates the
        # whole declaration, as in CSS; a
        # vendor-prefixed spelling is not read
        # either, and nothing is fetched.
        ("imagem", ""),
        ("sem aspas", ""),
        ("vazia", ""),
        ("longa", ""),
        ("espaço dentro", ""),
        ("duas", ""),
        ("escape", ""),
        ("controle", ""),
        ("revertido", ""),
        ("variável", ""),
        ("calculado", ""),
        ("prefixo", ""),
        # The feature and variation settings are
        # not read here; only the language
        # override is.
        ("recurso", ""),
        ("variação", ""),
        ("vazio", ""),
        ("desconhecido", ""),
        ("antes válido", '"TRK"'),
        # An override on an inline element
        # alone, an image, a table, or a cell
        # is not read: it rides at block level.
        ("antes meio depois", ""),
        ("antes", ""),
        ("depois", ""),
        ("célula", ""),
    ]


def test_page_frame_is_not_read():
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        "style='font-language-override: "
        "\"TRK\"'>"
        "<head>"
        "<title>Capítulo</title></head>"
        "<body style='font-language-override: "
        "\"TRK\"'>"
        "<p>prosa</p>"
        "<p style='font-language-override: "
        "\"TRK\"'>quadro</p>"
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", xhtml)]))
    assert overrides(book.chapters[0].blocks) == [
        # The page's own frame is the reader's
        # to choose: a book cannot set every
        # language system in the chapter from
        # the frame.
        ("prosa", ""),
        ("quadro", '"TRK"'),
    ]


def test_reader_revalidates_a_forged_block_value():
    assert normalize_font_language_override(
        '"TRK"') == '"TRK"'
    assert normalize_font_language_override(
        " 'trk ' ") == '"TRK"'
    assert normalize_font_language_override(
        '"Ab3dEf7h"') == '"AB3DEF7H"'
    assert normalize_font_language_override("normal") == ""
    assert normalize_font_language_override("initial") == ""
    assert normalize_font_language_override("unset") == ""
    assert normalize_font_language_override("inherit") == ""
    assert normalize_font_language_override("revert") == ""
    assert normalize_font_language_override("TRK") == ""
    assert normalize_font_language_override('""') == ""
    assert normalize_font_language_override(
        '"ABCDEFGHI"') == ""
    assert normalize_font_language_override(
        '"TR K"') == ""
    assert normalize_font_language_override(
        '"TRK" "SRB"') == ""
    assert normalize_font_language_override(
        '"TR\\K"') == ""
    assert normalize_font_language_override(
        '"TR\x01K"') == ""
    assert normalize_font_language_override(
        '"TRK"; background:url(x)') == ""
    assert normalize_font_language_override(None) == ""
    assert _font_language_override_declarations(
        EpubParagraph(
            "x", font_language_override='"TRK"')) == [
                "font-language-override:'TRK'"]
    assert _font_language_override_declarations(
        EpubParagraph("x")) == []
    # A hand-built block carrying hostile text
    # can only ever produce the canonical tag.
    forged = SimpleNamespace(
        font_language_override='"TRK"; } body { '
        "display:none")
    assert _font_language_override_declarations(forged) == []
    forged = SimpleNamespace(
        font_language_override=" 'trk ' ")
    assert _font_language_override_declarations(forged) == [
        "font-language-override:'TRK'"]
    forged = SimpleNamespace(
        font_language_override="normal")
    assert _font_language_override_declarations(forged) == []
    # The print stylesheet still resets every
    # language override, so the emitted
    # declaration never reaches paper.
    print_block = _STYLE.split("@media print{", 1)[1]
    assert ("font-language-override:normal!important"
            in print_block)


def test_plain_text_and_search_are_unchanged():
    found = blocks(
        "<p style='font-language-override: "
        "\"TRK\"'>palavra procurada</p>")
    assert [str(block) for block in found] == [
        "palavra procurada"]
    assert found[0].font_language_override == '"TRK"'


def test_html_fallback_reads_it_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        '<style>.turkish { font-language-override: '
        '"TRK"; }</style>'
        "</head><body>"
        '<p class="turkish">quadro solto'
        "<div style='font-language-override:"
        "\"SRB\"'>"
        "<p>dentro"
        '<p style="font-language-override:inherit">'
        "herda"
        '<p style="font-language-override:unset">'
        "desfaz</div>"
        '<div style="font-language-override:normal">'
        "<ul style='font-language-override:"
        "\"AZE\"'>"
        "<li>item aninhado</ul></div>"
        "<ul style='font-language-override:"
        "\"TRK\"'>"
        "<li>item solto"
        "<li>outro item</ul>"
        "<p>fora</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block),
             block.font_language_override)
            for block in book.chapters[0].blocks] == [
        ("p", "quadro solto", '"TRK"'),
        ("p", "dentro", '"SRB"'),
        # An inherit and an unset in the
        # fallback take the container's
        # override the same way.
        ("p", "herda", '"SRB"'),
        ("p", "desfaz", '"SRB"'),
        # The list inside the container states
        # the override the container's reset
        # does not, so the item carries it.
        ("li", "item aninhado", '"AZE"'),
        ("li", "item solto", '"TRK"'),
        ("li", "outro item", '"TRK"'),
        ("p", "fora", ""),
    ]
