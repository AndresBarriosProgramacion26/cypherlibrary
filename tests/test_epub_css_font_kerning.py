"""EPUB CSS font-kerning on boxed blocks:
whether the font's own kerning pairs —
the tighter fit of an ``AV`` or a ``To`` —
shape a block's words (``normal`` asks
for them, ``none`` switches them off for
a passage set letter by letter) used to
ride only on the runs inside a block; the
boxed block itself, beside its language
override, carried none. The reader now
also reads ``font-kerning`` for the block
from inline styles and the chapter's
stylesheets under the same cascade as the
language override, reduced to its
canonical form — the one keyword,
lowercased however the book cased it —
and no CSS text reaches the page.
``auto`` is the initial value, the reader
letting the font decide, so it rides as
the reset it is. Two keywords, a length,
a quoted keyword, a backslash escape,
``url()``, ``var()``, ``calc()``,
``revert``, a vendor-prefixed spelling,
and any other value are invalid
declarations that take no part in the
cascade — nothing is fetched. This reader
carries the kerning at block level as it
carries the language override — a
container's kerning is stamped on each
text block inside it, the nearest stated
keyword winning whole, a block's own over
its container's, and kerning stated on an
inline element or an image alone stamps
no block (a run inside the block still
carries its own stated kerning, as runs
always have). A stated ``auto`` or
``initial`` resets the kerning away,
winning its cascade, and neither undoes a
container around the block; ``inherit``
— or ``unset``, which states the same
for an inherited property — takes the
enclosing container's kerning where that
is stamped. The kerning only changes how
closely the reader's font fits the
block's letters; the words stay on the
page, in search, and in the plain text,
the reader's own controls outside the
block are unaffected, kerning on the page
frame, a table, or a cell stamps no
block, and the print stylesheet resets
it to ``auto``.
"""

from types import SimpleNamespace

from cypherlibrary import extract_epub_text
from cypherlibrary.epub_text import (
    EpubParagraph, normalize_font_kerning)
from cypherlibrary.reader import (
    _STYLE, _block_html,
    _font_kerning_declarations,
    _segments_html)

from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def blocks(body):
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter("Capítulo", body))]))
    return book.chapters[0].blocks


def kernings(found):
    return [(str(block), block.font_kerning)
            for block in found]


def test_inline_and_stylesheet_font_kerning():
    book = linked(
        '<div style="font-feature-settings: '
        '\'smcp\' 1">'
        '<p class="off">abertura sem pares</p>'
        '<p style="font-kerning: normal">'
        "com pares</p>"
        "<p>prosa comum</p></div>",
        '.off { font-kerning: none; }')
    found = book.chapters[0].blocks
    assert kernings(found) == [
        ("abertura sem pares", "none"),
        ("com pares", "normal"),
        ("prosa comum", ""),
    ]
    # The opening keeps the container's feature
    # settings beside its kerning.
    assert found[0].font_feature_settings == '"smcp" 1'
    html = _block_html(found[0], _segments_html(found[0].segments))
    assert "font-kerning:none" in html
    html = _block_html(found[1], _segments_html(found[1].segments))
    assert "font-kerning:normal" in html


def test_values_ride_canonically_and_resets_alone():
    found = blocks(
        '<p style="font-kerning: NORMAL">maiúsculas</p>'
        '<p style="font-kerning:  None ">misturado</p>'
        '<p style="font-kerning: auto">automático</p>'
        '<p style="font-kerning: initial">inicial</p>'
        '<p style="font-kerning: unset">desfeito</p>'
        '<p style="font-kerning: inherit">herdado</p>')
    assert kernings(found) == [
        # The keyword rides lowercase however
        # the book cased it.
        ("maiúsculas", "normal"),
        ("misturado", "none"),
        # Auto is the initial value: the reader
        # letting the font decide, riding as no
        # stated kerning, as initial does; unset
        # and inherit with no container around
        # them have none to take.
        ("automático", ""),
        ("inicial", ""),
        ("desfeito", ""),
        ("herdado", ""),
    ]


def test_cascade_specificity_source_order_and_important():
    book = linked(
        '<p class="x" style="font-kerning: auto">um</p>'
        '<p class="y" style="font-kerning: auto">dois</p>'
        '<p class="y" style="font-kerning: '
        'auto !important">três</p>'
        '<p id="z" class="x">quatro</p>'
        '<p class="late">cinco</p>'
        '<p class="early">seis</p>'
        '<p style="font-kerning: none; '
        'font-kerning: normal">sete</p>'
        '<p style="font-kerning: none; '
        'font-kerning: bogus">oito</p>'
        '<p class="imp" style="font-kerning: unset">'
        "nove</p>"
        '<p class="x" style="font-kerning: unset">dez</p>',
        '.x { font-kerning: none; }'
        '.y { font-kerning: normal !important; }'
        '#z { font-kerning: normal; }'
        '.late { font-kerning: auto; }'
        '.late { font-kerning: none; }'
        '.early { font-kerning: none; }'
        '.early { font-kerning: auto; }'
        '.imp { font-kerning: normal !important; }')
    assert kernings(book.chapters[0].blocks) == [
        # A stated auto overrides the stylesheet
        # kerning: it is the initial value, and
        # stating it wins the element's own
        # cascade as a reset.
        ("um", ""),
        # A stylesheet !important beats a normal
        # inline auto; an inline !important
        # beats everything.
        ("dois", "normal"),
        ("três", ""),
        # An id rule beats a class rule.
        ("quatro", "normal"),
        # Equal specificity: the later rule in
        # source order wins, reset included.
        ("cinco", "none"),
        ("seis", ""),
        # Within one block the last valid
        # statement wins; an unread one states
        # nothing and the earlier keyword stands.
        ("sete", "normal"),
        ("oito", "none"),
        # A stylesheet !important beats a normal
        # inline unset too, and a stated unset
        # takes no kerning from the stylesheet
        # where nothing stronger stands: the
        # property inherits, so unset states
        # inherit, not the stylesheet's keyword.
        ("nove", "normal"),
        ("dez", ""),
    ]


def test_resets_and_inherit():
    found = blocks(
        '<div style="font-kerning: none">'
        '<p style="font-kerning: inherit">herda</p>'
        '<p style="font-kerning: unset">desfaz</p>'
        '<p style="font-kerning: initial">reinicia</p>'
        '<p style="font-kerning: auto">automático</p>'
        '<p style="font-kerning: normal">próprio</p>'
        "</div>"
        '<p style="font-kerning: inherit">sem pai</p>')
    assert kernings(found) == [
        # The kerning is carried at block level:
        # inherit and unset take the container's
        # stamped keyword, and a stated reset
        # removes only the block's own keyword,
        # not the container's.
        ("herda", "none"),
        ("desfaz", "none"),
        ("reinicia", "none"),
        ("automático", "none"),
        # A block's own keyword escapes the
        # container's whole.
        ("próprio", "normal"),
        ("sem pai", ""),
    ]


def test_nested_inherit_and_own_value_inside_container():
    found = blocks(
        '<div style="font-kerning: none">'
        '<div style="font-kerning: unset">'
        "<p>aninhado</p></div>"
        '<div style="font-kerning: auto">'
        '<p style="font-kerning: inherit">'
        "herda perto</p>"
        '<p style="font-kerning: normal">próprio</p>'
        "</div></div>")
    assert kernings(found) == [
        # A container stating only a reset or an
        # unset states no kerning of its own, so
        # the outer container's keyword still
        # stamps the blocks inside it, and a
        # block's own keyword stands beside it.
        ("aninhado", "none"),
        ("herda perto", "none"),
        ("próprio", "normal"),
    ]


def test_container_stamps_inner_blocks():
    book = linked(
        '<div class="off"><p>dentro um</p>'
        '<p style="font-kerning: auto">próprio</p>'
        '<div style="font-kerning: normal">'
        "<p>aninhado</p></div></div>"
        "<p>fora</p>",
        '.off { font-kerning: none; }')
    assert kernings(book.chapters[0].blocks) == [
        # A container's kerning is stamped on
        # each block inside it; a block's own
        # reset removes only its own keyword,
        # not the container's, and the nearest
        # stated keyword wins whole.
        ("dentro um", "none"),
        ("próprio", "none"),
        ("aninhado", "normal"),
        ("fora", ""),
    ]


def test_list_details_and_figure():
    found = blocks(
        '<ul style="font-kerning: none">'
        "<li>item um</li>"
        '<li style="font-kerning: auto">item dois</li>'
        "</ul>"
        '<details style="font-kerning: normal">'
        "<summary>rótulo</summary><p>dentro</p>"
        "</details>"
        '<figure style="font-kerning: none">'
        "<figcaption>legenda</figcaption></figure>")
    items = [(block.kind, str(block), block.font_kerning)
             for block in found
             if block.kind == "li"]
    assert items == [
        ("li", "item um", "none"),
        # The item's own reset removes only its
        # own keyword, not the list's.
        ("li", "item dois", "none"),
    ]
    inner = []
    for block in found:
        for group in (getattr(block, "summary_blocks", []),
                      getattr(block, "blocks", []),
                      getattr(block, "ordered_blocks", [])):
            inner.extend(
                (str(part), part.font_kerning)
                for part in group
                if isinstance(part, EpubParagraph))
    assert inner == [
        ("rótulo", "normal"),
        ("dentro", "normal"),
        ("legenda", "none"),
    ]


def test_hostile_and_unread_values_state_nothing():
    found = blocks(
        '<p style="font-kerning: url(x)">imagem</p>'
        '<p style="font-kerning: none normal">duas</p>'
        '<p style="font-kerning: none none">dobrada</p>'
        '<p style="font-kerning: 1em">comprimento</p>'
        "<p style=\"font-kerning: 'none'\">citado</p>"
        '<p style="font-kerning: norm\\61l">escape</p>'
        '<p style="font-kerning: revert">revertido</p>'
        '<p style="font-kerning: var(--a)">variável</p>'
        '<p style="font-kerning: calc(1)">calculado</p>'
        '<p style="-webkit-font-kerning: none">'
        "prefixo</p>"
        '<p style="font-feature-settings: '
        '\'smcp\' 1">recurso</p>'
        "<p style='font-language-override: "
        "\"TRK\"'>língua</p>"
        '<p style="font-kerning: ">vazio</p>'
        '<p style="font-kerning: bogus">desconhecido</p>'
        '<p style="font-kerning: none; '
        'font-kerning: bogus">antes válido</p>'
        '<p>antes <span style="font-kerning: none">'
        "meio</span> depois</p>"
        '<p>antes <img src="x.png" alt="figura" '
        'style="font-kerning: none"/> depois</p>'
        '<table style="font-kerning: none"><tr>'
        '<td style="font-kerning: none">célula</td>'
        "</tr></table>")
    assert kernings(found) == [
        # One invalid component invalidates the
        # whole declaration, as in CSS; a
        # vendor-prefixed spelling is not read
        # either, and nothing is fetched.
        ("imagem", ""),
        ("duas", ""),
        ("dobrada", ""),
        ("comprimento", ""),
        ("citado", ""),
        ("escape", ""),
        ("revertido", ""),
        ("variável", ""),
        ("calculado", ""),
        ("prefixo", ""),
        # The feature settings and the language
        # override are not read here; only the
        # kerning is.
        ("recurso", ""),
        ("língua", ""),
        ("vazio", ""),
        ("desconhecido", ""),
        ("antes válido", "none"),
        # Kerning on an inline element alone, an
        # image, a table, or a cell stamps no
        # block: it rides at block level beside
        # the runs' own.
        ("antes meio depois", ""),
        ("antes", ""),
        ("depois", ""),
        ("célula", ""),
    ]


def test_page_frame_is_not_read():
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'style="font-kerning: none">'
        "<head>"
        "<title>Capítulo</title></head>"
        '<body style="font-kerning: none">'
        "<p>prosa</p>"
        '<p style="font-kerning: none">quadro</p>'
        "</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", xhtml)]))
    assert kernings(book.chapters[0].blocks) == [
        # The page's own frame is the reader's
        # to choose: a book cannot set every
        # block's kerning in the chapter from
        # the frame.
        ("prosa", ""),
        ("quadro", "none"),
    ]


def test_reader_revalidates_a_forged_block_value():
    assert normalize_font_kerning("normal") == "normal"
    assert normalize_font_kerning(" NONE ") == "none"
    # The shared normalizer keeps the reset
    # itself; the block reading rides it as
    # no stated kerning.
    assert normalize_font_kerning("auto") == "auto"
    assert normalize_font_kerning("initial") == ""
    assert normalize_font_kerning("unset") == ""
    assert normalize_font_kerning("inherit") == ""
    assert normalize_font_kerning("revert") == ""
    assert normalize_font_kerning("none normal") == ""
    assert normalize_font_kerning("1em") == ""
    assert normalize_font_kerning("'none'") == ""
    assert normalize_font_kerning("norm\\61l") == ""
    assert normalize_font_kerning(
        "none; background:url(x)") == ""
    assert normalize_font_kerning(None) == ""
    assert _font_kerning_declarations(
        EpubParagraph("x", font_kerning="none")) == [
            "font-kerning:none"]
    assert _font_kerning_declarations(
        EpubParagraph("x")) == []
    assert _font_kerning_declarations(
        EpubParagraph("x", font_kerning="auto")) == []
    # A hand-built block carrying hostile text
    # can only ever produce the canonical
    # keyword.
    forged = SimpleNamespace(
        font_kerning="none; } body { display:none")
    assert _font_kerning_declarations(forged) == []
    forged = SimpleNamespace(font_kerning=" NONE ")
    assert _font_kerning_declarations(forged) == [
        "font-kerning:none"]
    forged = SimpleNamespace(font_kerning="auto")
    assert _font_kerning_declarations(forged) == []
    # The print stylesheet still resets every
    # kerning, so the emitted declaration
    # never reaches paper.
    print_block = _STYLE.split("@media print{", 1)[1]
    assert "font-kerning:auto!important" in print_block


def test_plain_text_and_search_are_unchanged():
    found = blocks(
        '<p style="font-kerning: none">'
        "palavra procurada</p>")
    assert [str(block) for block in found] == [
        "palavra procurada"]
    assert found[0].font_kerning == "none"


def test_html_fallback_reads_it_the_same_way():
    sloppy = (
        "<html><head><title>Solto</title>"
        '<style>.off { font-kerning: none; }</style>'
        "</head><body>"
        '<p class="off">quadro solto'
        '<div style="font-kerning:normal">'
        "<p>dentro"
        '<p style="font-kerning:inherit">herda'
        '<p style="font-kerning:unset">desfaz</div>'
        '<div style="font-kerning:auto">'
        '<ul style="font-kerning:none">'
        "<li>item aninhado</ul></div>"
        '<ul style="font-kerning:normal">'
        "<li>item solto"
        "<li>outro item</ul>"
        "<p>fora</body></html>")
    book = extract_epub_text(make_book(
        [("c1", "cap1.html", sloppy)]))
    assert [(block.kind, str(block), block.font_kerning)
            for block in book.chapters[0].blocks] == [
        ("p", "quadro solto", "none"),
        ("p", "dentro", "normal"),
        # An inherit and an unset in the
        # fallback take the container's kerning
        # the same way.
        ("p", "herda", "normal"),
        ("p", "desfaz", "normal"),
        # The list inside the container states
        # the kerning the container's reset does
        # not, so the item carries it.
        ("li", "item aninhado", "none"),
        ("li", "item solto", "normal"),
        ("li", "outro item", "normal"),
        ("p", "fora", ""),
    ]
