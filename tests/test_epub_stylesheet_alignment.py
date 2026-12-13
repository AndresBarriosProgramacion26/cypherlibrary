"""EPUB stylesheet alignment: most books state a centred title
page as a class rule in a linked stylesheet, not inline. The
reader now reads a chapter's linked and embedded stylesheets —
inside the archive only, bounded — and reduces them to alignment
rules for simple element/class/id selectors under the browser
cascade. No other CSS property, and no CSS text, reaches the page;
at-rules, combinators, and pseudo-classes are not read."""

from cypherlibrary import Identity, Node, extract_epub_text
from cypherlibrary.epub_text import MAX_STYLESHEET_BYTES
from cypherlibrary.reader import Reader

from tests.test_epub_text import make_book

CSS_ITEM = ('<item id="css" href="style.css" '
            'media-type="text/css"/>')


def aligns(book):
    return [(getattr(block, "align", "image"), str(block))
            for block in book.chapters[0].blocks]


def linked(body, css, *, href="style.css", manifest_extra=CSS_ITEM,
           files_extra=None):
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml"><head>'
        f'<title>Capítulo</title><link rel="stylesheet" '
        f'href="{href}"/></head><body>{body}</body></html>')
    files = {"OEBPS/style.css": css}
    files.update(files_extra or {})
    return extract_epub_text(make_book(
        [("c1", "cap1.xhtml", xhtml)],
        manifest_extra=manifest_extra, files_extra=files))


def test_linked_sheet_class_element_and_id_rules():
    book = linked(
        '<p class="center">Um.</p><p>Dois.</p>'
        '<p id="fim">Três.</p><h2 class="center">Quatro.</h2>',
        "p { text-align: justify; }"
        ".center { text-align: center; }"
        "#fim { text-align: right; }")
    assert aligns(book) == [
        ("center", "Um."), ("justify", "Dois."),
        ("right", "Três."), ("center", "Quatro."),
    ]


def test_specificity_and_source_order():
    book = linked(
        '<p class="a b">Um.</p><p class="a">Dois.</p>'
        '<p class="b">Três.</p>',
        # Two classes beat one; at equal specificity the later
        # rule wins; p.b (element+class) beats .b alone.
        ".a { text-align: left; }"
        ".b { text-align: right; }"
        ".a.b { text-align: center; }"
        "p.b { text-align: justify; }"
        ".a { text-align: right; }")
    assert aligns(book) == [
        ("center", "Um."), ("right", "Dois."),
        ("justify", "Três."),
    ]


def test_cascade_against_inline_and_align_attribute():
    book = linked(
        '<p class="c" style="text-align: left">Um.</p>'
        '<p class="i" style="text-align: left">Dois.</p>'
        '<p class="i" style="text-align: left !important">Três.</p>'
        '<p class="c" align="right">Quatro.</p>',
        ".c { text-align: center; }"
        ".i { text-align: center !important; }")
    assert aligns(book) == [
        ("left", "Um."),       # inline beats a normal rule
        ("center", "Dois."),   # sheet !important beats inline
        ("left", "Três."),     # inline !important beats all
        ("center", "Quatro."),  # any rule beats the align hint
    ]


def test_container_class_inherits_and_embedded_style():
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml"><head>'
        "<title>Capítulo</title>"
        "<style>.centrado { text-align: center; }</style>"
        '</head><body><div class="centrado"><p>Um.</p>'
        '<p style="text-align: left">Dois.</p></div>'
        "<p>Três.</p></body></html>")
    book = extract_epub_text(make_book([("c1", "cap1.xhtml", xhtml)]))
    assert aligns(book) == [
        ("center", "Um."), ("left", "Dois."), ("", "Três."),
    ]


def test_unread_selectors_and_at_rules_state_nothing():
    book = linked(
        '<div><p class="c">Um.</p></div><p class="c">Dois.</p>',
        "div p { text-align: right; }"          # combinator
        "p:first-child { text-align: right; }"  # pseudo-class
        "p[class] { text-align: right; }"       # attribute
        "@media print { .c { text-align: right; } }"
        "@import 'other.css';"
        "/* .c { text-align: right; } */"
        ".c { color: red; background: url(x); }")
    assert aligns(book) == [("", "Um."), ("", "Dois.")]


def test_sheet_outside_the_book_loads_nothing():
    for href in ("https://example.invalid/style.css",
                 "../style.css", "/style.css", "file:///style.css"):
        book = linked('<p class="c">Um.</p>',
                      ".c { text-align: center; }", href=href)
        assert aligns(book) == [("", "Um.")], href


def test_manifest_contradiction_and_oversized_sheet_refused():
    contradicted = linked(
        '<p class="c">Um.</p>', ".c { text-align: center; }",
        manifest_extra='<item id="css" href="style.css" '
                       'media-type="image/png"/>')
    assert aligns(contradicted) == [("", "Um.")]
    oversized = linked(
        '<p class="c">Um.</p>',
        ".c { text-align: center; }" + " " * MAX_STYLESHEET_BYTES)
    assert aligns(oversized) == [("", "Um.")]


def test_html_fallback_linked_and_embedded_sheets():
    html = (
        "<html><head><title>Capítulo</title>"
        '<link rel="stylesheet" href="style.css">'
        "<style>.e { text-align: right; }</style></head><body>"
        '<p class="c">Um<p class="e">Dois<p>Três</body></html>')
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", html)], manifest_extra=CSS_ITEM,
        files_extra={"OEBPS/style.css":
                     ".c { text-align: center; }"}))
    assert aligns(book) == [
        ("center", "Um"), ("right", "Dois"), ("", "Três"),
    ]


def test_reader_renders_stylesheet_alignment():
    xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml"><head>'
        '<title>Capítulo</title><link rel="stylesheet" '
        'href="style.css"/></head><body>'
        '<p class="center">Centrado.</p></body></html>')
    node = Node(name="stylesheet-shelf")
    record = node.add_work(
        make_book([("c1", "cap1.xhtml", xhtml)],
                  manifest_extra=CSS_ITEM,
                  files_extra={"OEBPS/style.css":
                               ".center { text-align: center; }"}),
        Identity.generate(), title="Livro", format="epub",
        license="Public domain")
    page = Reader(node).read_page(record.work_id).decode()
    assert '<p style="text-align:center">Centrado.</p>' in page
