"""EPUB CSS column rule: a passage the book sets in
columns with a rule between them (the index ruled down
the middle, the newspaper's dotted divide) kept its
columns but lost the rule. The reader now reads
``column-rule`` and its width/style/color longhands
from inline styles and the chapter's stylesheets under
the same cascade as the columns themselves, reduced to
a style and a width bucket riding in the allowlisted
column kind, and draws the rule in its own text color;
the stated color is never kept, a stated ``none``/
``hidden``, zero width, or transparent color shows no
rule, hostile values state nothing, and no CSS text
reaches the page. The rule belongs to the multi-column
box, so it shows only where the columns do: a rule
stated without columns on the same element states
nothing and does not undo an enclosing container's."""

from cypherlibrary import Node, extract_epub_text
from cypherlibrary.epub_text import EpubCell, EpubParagraph
from cypherlibrary.reader import (
    Reader, _columns_declarations, _row_html)

from tests.test_epub_images import PNG
from tests.test_epub_stylesheet_alignment import linked
from tests.test_epub_text import chapter, make_book


def kept(book):
    return [(str(block), block.kind, block.columns)
            for block in book.chapters[0].blocks]


def test_inline_container_and_single_block():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<div style="column-count: 2; '
        'column-rule: thick dotted red">'
        "<p>verbete um</p><p>verbete dois</p></div>"
        '<p style="columns: 3; column-rule-style: dashed">'
        "passagem longa</p>"
        "<p>Depois.</p>",
    ))]))
    # The shorthand's style and width ride with the
    # container's columns; a style longhand alone shows
    # at the initial medium width; the stated color is
    # not kept.
    assert kept(book) == [
        ("verbete um", "p", "2:dotted-thick"),
        ("verbete dois", "p", "2:dotted-thick"),
        ("passagem longa", "p", "3:dashed-medium"),
        ("Depois.", "p", ""),
    ]
    reader = Reader(Node(name="column-rule-shelf"))
    state = {"budget": 1000, "truncated": False, "cut": False}
    html = reader._epub_blocks_html(
        book.chapters[0].blocks, "work", state)
    assert html == (
        '<div style="column-count:2;column-width:14em;'
        'column-gap:2em;column-rule:thick dotted '
        'currentColor"><p>verbete um</p>'
        "<p>verbete dois</p></div>"
        '<div style="column-count:3;column-width:14em;'
        'column-gap:2em;column-rule:medium dashed '
        'currentColor"><p>passagem longa</p></div>'
        "<p>Depois.</p>")
    assert "red" not in html


def test_stylesheet_longhands_and_width_buckets():
    book = linked(
        '<div class="index"><p>verbete um</p>'
        "<p>verbete dois</p></div>"
        '<p class="paper">jornal</p>'
        '<p class="fine">fina</p>'
        '<p class="heavy">pesada</p>'
        '<p class="wide">largura</p>',
        ".index { columns: 2; column-rule: 1px solid #999; }"
        ".paper { column-count: 3; "
        "column-rule-style: double; "
        "column-rule-width: thin; "
        "column-rule-color: rgb(200, 0, 0); }"
        ".fine { columns: 18em; column-rule: 0.05em groove; }"
        ".heavy { column-count: 2; column-rule: 8px ridge; }"
        ".wide { column-width: 200px; "
        "column-rule: inset; }")
    # Stylesheet shorthand and longhands alike; stated
    # lengths bucketed (1px and 0.05em thin, 8px thick),
    # never kept; a width-stated column box carries its
    # rule the same way.
    assert [(text, kind) for text, _k, kind in kept(book)] == [
        ("verbete um", "2:solid-thin"),
        ("verbete dois", "2:solid-thin"),
        ("jornal", "3:double-thin"),
        ("fina", "w18:groove-thin"),
        ("pesada", "2:ridge-thick"),
        ("largura", "w14:inset-medium"),
    ]
    reader = Reader(Node(name="column-rule-sheet"))
    state = {"budget": 1000, "truncated": False, "cut": False}
    html = reader._epub_blocks_html(
        book.chapters[0].blocks, "work", state)
    assert "column-rule:thin solid currentColor" in html
    assert "column-rule:thin double currentColor" in html
    assert "#999" not in html and "rgb(" not in html


def test_shorthand_resets_and_declaration_order():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p style="column-count: 2; '
        'column-rule-style: dotted; column-rule: thick">'
        "Um.</p>"
        '<p style="column-count: 2; column-rule: thick; '
        'column-rule-style: dotted">Dois.</p>'
        '<p style="column-count: 2; '
        'column-rule: dotted thick; '
        'column-rule-width: thin">Três.</p>'
        '<p style="column-count: 2; '
        'column-rule: solid; column-rule: none">'
        "Quatro.</p>"
        '<p style="column-count: 2; '
        'column-rule: none; column-rule: solid">'
        "Cinco.</p>",
    ))]))
    # The shorthand resets the longhands it omits, so a
    # width alone after a stated style shows nothing
    # (Um); a later longhand wins over the shorthand
    # (Dois, Três); the last shorthand wins (Quatro,
    # Cinco).
    assert [(text, kind) for text, _k, kind in kept(book)] == [
        ("Um.", "2"), ("Dois.", "2:dotted-thick"),
        ("Três.", "2:dotted-thin"), ("Quatro.", "2"),
        ("Cinco.", "2:solid-medium"),
    ]


def test_cascade_reset_and_important():
    book = linked(
        '<p class="x" style="column-rule: none">Um.</p>'
        '<p class="y" style="column-rule: none">Dois.</p>'
        '<p class="y" style="column-rule: none !important">'
        "Três.</p>"
        '<p class="z" style="column-rule-style: dotted">'
        "Quatro.</p>"
        '<p class="w" style="column-count: 3">Cinco.</p>'
        '<p class="v" '
        'style="column-rule-color: transparent">Seis.</p>',
        ".x { column-count: 2; column-rule: dotted; }"
        ".y { column-count: 2; "
        "column-rule: dotted !important; }"
        ".z { column-count: 2; column-rule: thick solid; }"
        ".w { column-rule: dashed thin; }"
        ".v { column-count: 2; column-rule: solid; }")
    # Inline none beats the normal rule (Um); sheet
    # !important beats a normal inline reset (Dois);
    # inline !important reset beats everything (Três);
    # an inline style longhand joins the sheet width
    # (Quatro); a sheet rule joins an inline count
    # (Cinco); a transparent color longhand hides the
    # sheet rule (Seis).
    assert [(text, kind) for text, _k, kind in kept(book)] == [
        ("Um.", "2"), ("Dois.", "2:dotted-medium"),
        ("Três.", "2"), ("Quatro.", "2:dotted-thick"),
        ("Cinco.", "3:dashed-thin"), ("Seis.", "2"),
    ]


def test_nested_innermost_wins_and_rule_without_columns():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<div style="column-count: 2; column-rule: dotted">'
        "<p>externo um</p>"
        '<div style="column-count: 3"><p>interno</p></div>'
        '<div style="column-count: 3; column-rule: none">'
        "<p>interno sem regra</p></div>"
        '<div style="column-rule: solid"><p>só regra</p></div>'
        "<p>externo dois</p></div>"
        '<p style="column-rule: solid">sem colunas</p>',
    ))]))
    # The innermost columns container's own rule (or
    # stated lack of one) wins for its blocks; a rule
    # stated without columns belongs to no multi-column
    # box, so it neither shows nor undoes the enclosing
    # container's rule.
    assert [(text, kind) for text, _k, kind in kept(book)] == [
        ("externo um", "2:dotted-medium"),
        ("interno", "3"),
        ("interno sem regra", "3"),
        ("só regra", "2:dotted-medium"),
        ("externo dois", "2:dotted-medium"),
        ("sem colunas", ""),
    ]
    # Consecutive blocks under a different rule sit in
    # a different box; the rule shows only with columns.
    reader = Reader(Node(name="column-rule-nested"))
    state = {"budget": 1000, "truncated": False, "cut": False}
    html = reader._epub_blocks_html(
        book.chapters[0].blocks, "work", state)
    assert html.count("column-rule:") == 2
    assert html.endswith("<p>sem colunas</p>")


def test_no_rule_styles_widths_and_colors():
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", chapter(
        "Capítulo",
        '<p style="column-count: 2; column-rule: hidden">'
        "Um.</p>"
        '<p style="column-count: 2; '
        'column-rule: 0 solid">Dois.</p>'
        '<p style="column-count: 2; '
        'column-rule: solid transparent">Três.</p>'
        '<p style="column-count: 2; '
        'column-rule: solid rgba(0, 0, 0, 0)">Quatro.</p>'
        '<p style="column-count: 2; '
        'column-rule: solid #0000">Cinco.</p>'
        '<p style="column-count: 2; '
        'column-rule: solid currentcolor">Seis.</p>'
        '<p style="column-count: 2; '
        'column-rule-width: 0; '
        'column-rule-style: solid">Sete.</p>',
    ))]))
    # Hidden, zero width, and transparent stated three
    # ways show no rule, as in a browser; currentcolor
    # shows one, drawn in the reader's own text color.
    assert [(text, kind) for text, _k, kind in kept(book)] == [
        ("Um.", "2"), ("Dois.", "2"), ("Três.", "2"),
        ("Quatro.", "2"), ("Cinco.", "2"),
        ("Seis.", "2:solid-medium"), ("Sete.", "2"),
    ]


def test_hostile_and_unread_values():
    book = linked(
        '<p style="column-count: 2; '
        'column-rule: url(https://example.invalid/x)">'
        "Um.</p>"
        '<p style="column-count: 2; '
        'column-rule: solid var(--rule)">Dois.</p>'
        '<p style="column-count: 2; '
        'column-rule: solid dotted">Três.</p>'
        '<p style="column-count: 2; '
        'column-rule: wavy">Quatro.</p>'
        '<p style="column-count: 2; '
        'column-rule: -2px solid">Cinco.</p>'
        '<p style="column-count: 2; '
        'column-rule: 50% solid">Seis.</p>'
        '<p style="column-count: 2; '
        'column-rule: 3 solid">Sete.</p>'
        '<p style="column-count: 2; '
        'column-rule-width: 3; '
        'column-rule-style: solid">Sete e meio.</p>'
        '<p style="column-count: 2; '
        '-webkit-column-rule: solid">Oito.</p>'
        '<p style="column-count: 2">a '
        '<span style="column-rule: solid">inline</span>'
        " fim.</p>"
        '<p style="column-count: 2; column-rule: dotted; '
        'background: url(https://example.invalid/x)">'
        "Nove.</p>",
        "body { column-count: 3; column-rule: solid; }")
    # Url, expression, two styles, an unknown style, a
    # negative/percentage/unitless width in the
    # shorthand, a vendor-prefixed spelling, and an
    # inline element's rule state nothing, and the
    # chapter body's own columns and rule are not read;
    # an invalid width longhand is dropped while the
    # valid style beside it counts at the initial width
    # (Sete e meio), as does the valid rule beside a
    # hostile declaration (Nove).
    assert [(text, kind) for text, _k, kind in kept(book)] == [
        ("Um.", "2"), ("Dois.", "2"), ("Três.", "2"),
        ("Quatro.", "2"), ("Cinco.", "2"), ("Seis.", "2"),
        ("Sete.", "2"), ("Sete e meio.", "2:solid-medium"),
        ("Oito.", "2"),
        ("a inline fim.", "2"), ("Nove.", "2:dotted-medium"),
    ]
    reader = Reader(Node(name="column-rule-hostile"))
    state = {"budget": 1000, "truncated": False, "cut": False}
    html = reader._epub_blocks_html(
        book.chapters[0].blocks, "work", state)
    assert "example.invalid" not in html and "url(" not in html
    assert html.count("column-rule:") == 2


def test_list_table_cell_caption_figure_details_image():
    book = linked(
        '<ul class="index"><li>item um</li>'
        "<li>item dois</li></ul>"
        "<table><caption class=\"cap\">Legenda</caption>"
        '<tr><td class="cell">célula longa</td>'
        "<td>plain</td></tr></table>"
        '<figure class="fig"><p>conteúdo</p>'
        "<figcaption>legenda</figcaption></figure>"
        '<div class="index"><figure><p>dentro</p>'
        "<figcaption>rótulo</figcaption></figure></div>"
        '<details class="fig"><summary>seção</summary>'
        "<p>dentro da seção</p></details>"
        '<div class="index"><details>'
        "<summary>rótulo</summary><p>dentro</p>"
        "</details></div>",
        ".index { column-count: 2; column-rule: dotted; }"
        ".cap { column-count: 3; column-rule: dashed thin; }"
        ".cell { column-count: 2; "
        "column-rule: groove thick; }"
        ".fig { column-count: 2; "
        "column-rule: 1px solid #999; }")
    blocks = book.chapters[0].blocks
    (item_one, item_two, caption, row, figure, wrapped,
     details, wrapped_details) = blocks
    assert [block.columns for block in (item_one, item_two)] == [
        "2:dotted-medium", "2:dotted-medium"]
    assert (str(caption), caption.columns) == (
        "Legenda", "3:dashed-thin")
    assert [(cell.text, cell.columns) for cell in row.cells] == [
        ("célula longa", "2:groove-thick"), ("plain", "")]
    assert _row_html(row, "célula longa | plain") == (
        "<tr>"
        '<td style="column-count:2;column-width:14em;'
        'column-gap:2em;column-rule:thick groove '
        'currentColor">célula longa</td>'
        "<td>plain</td></tr>")
    # A figure's or section's own columns and rule stamp
    # its blocks; a container around the group stamps
    # the group itself.
    assert figure.columns == ""
    assert [block.columns
            for block in figure.ordered_blocks] == [
                "2:solid-thin", "2:solid-thin"]
    assert wrapped.columns == "2:dotted-medium"
    assert [block.columns
            for block in wrapped.ordered_blocks] == ["", ""]
    assert details.columns == ""
    assert [block.columns for block in
            details.summary_blocks + details.blocks] == [
                "2:solid-thin", "2:solid-thin"]
    assert wrapped_details.columns == "2:dotted-medium"
    # An image inside the ruled columns flows in them.
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter(
            "Capítulo",
            '<div style="column-count: 2; '
            'column-rule: dotted"><p>antes</p>'
            '<p><img src="images/mapa.png" alt="Mapa"/></p>'
            "<p>depois</p></div>"))],
        manifest_extra=(
            '<item id="i1" href="images/mapa.png" '
            'media-type="image/png"/>'),
        files_extra={"OEBPS/images/mapa.png": PNG}))
    assert [getattr(block, "columns", "")
            for block in book.chapters[0].blocks] == [
                "2:dotted-medium"] * 3
    reader = Reader(Node(name="column-rule-image"))
    state = {"budget": 1000, "truncated": False, "cut": False}
    html = reader._epub_blocks_html(
        book.chapters[0].blocks, "work", state)
    assert html.startswith(
        '<div style="column-count:2;column-width:14em;'
        'column-gap:2em;column-rule:medium dotted '
        'currentColor"><p>antes</p><figure><img ')
    assert html.endswith("<p>depois</p></div>")


def test_loose_words_and_link_inside_ruled_columns():
    book = extract_epub_text(make_book([
        ("c1", "cap1.xhtml", chapter(
            "Capítulo",
            '<div style="column-count: 2; '
            'column-rule: dotted">verbete solto<br/>'
            'outro verbete <a href="cap2.xhtml">ver</a></div>'
            "<p>depois</p>")),
        ("c2", "cap2.xhtml", chapter("Dois", "<p>alvo</p>")),
    ]))
    blocks = book.chapters[0].blocks
    assert [(str(block), block.columns) for block in blocks] == [
        ("verbete solto\noutro verbete ver",
         "2:dotted-medium"),
        ("depois", ""),
    ]
    reader = Reader(Node(name="column-rule-link"))
    state = {"budget": 1000, "truncated": False, "cut": False}
    html = reader._epub_blocks_html(blocks, "work", state)
    assert html.startswith(
        '<div style="column-count:2;column-width:14em;'
        'column-gap:2em;column-rule:medium dotted '
        'currentColor"><p')
    assert ">ver</a>" in html and html.endswith("<p>depois</p>")


def test_html_fallback_column_rule():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.index { column-count: 2; "
            "column-rule: dashed thin; }</style>"
            "</head><body>"
            '<div class="index"><p>verbete um<p>verbete dois</div>'
            '<ul style="column-count: 3; '
            'column-rule-style: double"><li>item um'
            "<li>item dois</ul>"
            '<table style="column-count: 2; '
            'column-rule: solid">'
            '<caption style="column-count: 3; '
            'column-rule: dotted">legenda</caption>'
            '<tr><td style="column-count: 2; '
            'column-rule: groove thick">célula'
            "<td>plain</table>"
            '<figure style="column-count: 2; '
            'column-rule: ridge"><p>conteúdo'
            "<figcaption>legenda</figure>"
            '<details style="column-count: 2; '
            'column-rule: inset"><summary>rótulo</summary>'
            "<p>dentro</details>"
            "<p>fora"
            "</body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", html)]))
    blocks = book.chapters[0].blocks
    assert [(str(block), block.columns) for block in blocks] == [
        ("verbete um", "2:dashed-thin"),
        ("verbete dois", "2:dashed-thin"),
        ("item um", "3:double-medium"),
        ("item dois", "3:double-medium"),
        ("legenda", "3:dotted-medium"),
        ("célula | plain", "2:solid-medium"),
        ("conteúdo\nlegenda", ""),
        ("rótulo\ndentro", ""),
        ("fora", ""),
    ]
    row = blocks[5]
    assert [(cell.text, cell.columns) for cell in row.cells] == [
        ("célula", "2:groove-thick"), ("plain", "")]
    figure = blocks[6]
    assert [block.columns
            for block in figure.ordered_blocks] == [
                "2:ridge-medium", "2:ridge-medium"]
    details = blocks[7]
    assert [block.columns for block in
            details.summary_blocks + details.blocks] == [
                "2:inset-medium", "2:inset-medium"]


def test_reader_rechecks_hand_built_column_rule():
    # Extraction already reduces the kind to the
    # allowlist; the reader checks again, so a
    # hand-built block/cell can only ever produce the
    # fixed declarations, and a rule without columns
    # produces none.
    block = EpubParagraph(
        "x", ["x"],
        columns='2:solid-thick"><script>alert(1)</script>')
    assert block.columns == ""
    assert _columns_declarations(block) == []
    block.columns = '2:solid-thick"><script>alert(1)</script>'
    assert _columns_declarations(block) == []
    block.columns = "2:evil-thick"
    assert _columns_declarations(block) == []
    block.columns = ":solid-thick"
    assert _columns_declarations(block) == []
    block = EpubParagraph("x", ["x"], columns="w18:dotted-thin")
    assert _columns_declarations(block) == [
        "column-count:4", "column-width:18em",
        "column-gap:2em",
        "column-rule:thin dotted currentColor"]
    cell = EpubCell(text="x", columns="3:solid-huge")
    assert cell.columns == ""
    assert _columns_declarations(cell) == []
    cell = EpubCell(text="x", columns="3w10:dashed-medium")
    assert _columns_declarations(cell) == [
        "column-count:3", "column-width:10em",
        "column-gap:2em",
        "column-rule:medium dashed currentColor"]
    # A hand-built flow mixing rules groups each run of
    # one kind in its own box.
    reader = Reader(Node(name="column-rule-hand"))
    flow = [EpubParagraph("um", ["um"],
                          columns="2:dotted-medium"),
            EpubParagraph("dois", ["dois"],
                          columns="2:dotted-medium"),
            EpubParagraph("três", ["três"], columns="2"),
            EpubParagraph("quatro", ["quatro"])]
    state = {"budget": 1000, "truncated": False, "cut": False}
    assert reader._epub_blocks_html(flow, "work", state) == (
        '<div style="column-count:2;column-width:14em;'
        'column-gap:2em;column-rule:medium dotted '
        'currentColor"><p>um</p><p>dois</p></div>'
        '<div style="column-count:2;column-width:14em;'
        'column-gap:2em"><p>três</p></div>'
        "<p>quatro</p>")
