"""EPUB CSS aspect-ratio: the shape the
browser gives the box of the book's
images and containers, flattened to
whatever shape the reader's browser
chooses. The reader now reads
``aspect-ratio`` from inline styles and
the chapter's stylesheets under the
same cascade as the other stated
presentation, reduced to one canonical
``aspect-ratio:<value>`` entry (only
``auto``, a bounded ratio such as
``4 / 3`` — each side a positive
number no more than 10000 with bounded
decimals, padding dropped, a
whole-number ratio reduced to its
simplest terms, the quotient itself
between 1/100 and 100 — or ``auto``
beside that ratio, written ``auto``
first however the book ordered it)
carried on the run inside the element
stating it — the property does not
inherit, so, as with ``float``, the
carried value rides only inside that
element — and stamped on each image
inside the passage, the image's own
stated value winning, and shown as the
one fixed ``aspect-ratio`` declaration
it names, on the run and on the
``<img>`` the reader already renders;
``auto`` is the initial value and rides
as stated — a stated ``initial`` stating
that same ``auto`` again — so an image
stated back to ``auto`` inside a
container stated ``4 / 3`` keeps its
own shape; ``inherit``/``unset`` state
nothing and keep the enclosing value, a
ratio stated twice, ``auto`` twice or
beside anything but one ratio, a zero,
negative, or out-of-bounds side or
quotient, and a hostile value state
nothing while the images beside it
still show, and no CSS text reaches the
page. The value only governs the shape
of the box of images and passages the
reader already renders — no image is
invented or resized by the reader, and
the container box itself is not
recreated — so where the box follows
the image's own size and shape, and in
a browser without support for the
property, it may change nothing shown,
and no shorthand is read as resetting
it."""

from cypherlibrary import Identity, Node, extract_epub_text
from cypherlibrary.epub_text import EpubImage
from cypherlibrary.reader import (
    Reader, _emphasized_html, _image_style, _segments_html)

from tests.test_epub_images import PNG, chapter, make_book
from tests.test_epub_stylesheet_alignment import CSS_ITEM, linked
from tests.test_epub_sub_sup import shapes

IMG_ITEM = ('<item id="img" href="images/a.png" '
            'media-type="image/png"/>')
IMG_FILE = {"OEBPS/images/a.png": PNG}


def img(alt, attrs=""):
    return (f'<img src="images/a.png" alt="{alt}"{attrs}/>')


def book_with(body, css=""):
    return linked(
        body, css, manifest_extra=CSS_ITEM + IMG_ITEM,
        files_extra=IMG_FILE)


def shown(book):
    return [(image.alt, image.aspect_ratio)
            for image in book.images]


def test_inline_values():
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter(
            "Capítulo",
            "<p>Um "
            + img("um", ' style="aspect-ratio: 4/3"')
            + img("dois", ' style="aspect-ratio: 16 / 9"')
            + img("três", ' style="aspect-ratio: 8/6"')
            + img("quatro",
                  ' style="aspect-ratio: auto 3/2"')
            + img("cinco",
                  ' style="aspect-ratio: 2/1 AUTO"')
            + img("seis", ' style="aspect-ratio: auto"')
            + img("sete", ' style="aspect-ratio: INITIAL"')
            + img("oito",
                  ' style="aspect-ratio: 1.50 / 1"')
            + img("nove")
            + ' <span style="aspect-ratio: 4/3">'
              "dez</span> fim.</p>",
        ))],
        manifest_extra=IMG_ITEM, files_extra=IMG_FILE))
    # Each stated shape is kept in canonical
    # form: ``4 / 3`` spaced however the book
    # wrote it, a whole-number ratio reduced
    # (oito's neighbour três: 8/6 read as
    # 4 / 3), ``auto`` beside a ratio written
    # ``auto`` first either way round, and
    # padding dropped (oito). ``auto`` rides
    # as stated: it is the initial value, and
    # a stated ``initial`` states that same
    # ``auto`` again, so both images carry
    # it; an image stating nothing carries
    # nothing.
    assert shown(book) == [
        ("um", "4 / 3"), ("dois", "16 / 9"),
        ("três", "4 / 3"), ("quatro", "auto 3 / 2"),
        ("cinco", "auto 2 / 1"), ("seis", "auto"),
        ("sete", "auto"), ("oito", "1.5 / 1"),
        ("nove", "")]
    blocks = book.chapters[0].blocks
    assert ("EpubEmphasis", "dez",
            frozenset({"aspect-ratio:4 / 3"})
            ) in shapes(blocks[-1])
    html = _segments_html(blocks[-1].segments)
    assert ('<span style="aspect-ratio: '
            '4 / 3">dez</span>') in html


def test_stylesheet_container_links_cells_and_lists():
    book = book_with(
        '<div class="wide"><p>' + img("container") + "</p></div>"
        '<p><a class="wide" href="cap1.xhtml">'
        + img("link") + "</a></p>"
        '<figure class="wide">' + img("figura")
        + "<figcaption>Legenda.</figcaption></figure>"
        '<table class="tall"><tr class="wide">'
        "<td>" + img("célula") + "</td>"
        '<td><span class="plain">' + img("reset")
        + "</span></td></tr></table>"
        '<ul><li class="sq">' + img("item") + "</li></ul>"
        "<p>" + img("própria", ' class="wide"') + "</p>"
        '<details><summary class="wide">' + img("resumo")
        + "Etiqueta</summary><p>Texto.</p></details>"
        '<p><svg class="wide" '
        'xmlns="http://www.w3.org/2000/svg" '
        'viewBox="0 0 10 10">'
        '<rect width="10" height="10"/></svg></p>'
        '<p><svg class="tall" '
        'xmlns="http://www.w3.org/2000/svg" '
        'viewBox="0 0 10 10">'
        '<image href="images/a.png" width="10" '
        'height="10"/></svg></p>',
        ".wide { aspect-ratio: 4/3; }"
        ".tall { aspect-ratio: 3/4; }"
        ".plain { aspect-ratio: auto; }"
        ".sq { aspect-ratio: 1/1; }")
    # Stated on the container, link, figure, row,
    # list item, or summary label around an image,
    # the value rides the passage and is stamped
    # on the image inside; a nearer statement in a
    # cell wins, ``auto`` resetting the row's value
    # as stated; a value stated on the image itself
    # by class is its own; and an inline drawing,
    # or the raster a cover shape wraps, shows with
    # the value stated on the ``<svg>`` around it.
    assert shown(book) == [
        ("container", "4 / 3"), ("link", "4 / 3"),
        ("figura", "4 / 3"), ("célula", "4 / 3"),
        ("reset", "auto"), ("item", "1 / 1"),
        ("própria", "4 / 3"), ("resumo", "4 / 3"),
        ("", "4 / 3"), ("", "3 / 4")]


def test_cascade_specificity_and_important():
    book = book_with(
        "<p>"
        + img("um", ' class="x" style="aspect-ratio: auto"')
        + img("dois",
              ' class="y" style="aspect-ratio: auto"')
        + img("três", ' class="y" style="aspect-ratio: '
                      'auto !important"')
        + img("quatro")
        + img("cinco", ' class="c"')
        + img("seis", ' class="c" id="i"')
        + img("sete", ' style="aspect-ratio: 4/3; '
                      'aspect-ratio: bogus; '
                      'aspect-ratio: auto"')
        + img("oito", ' style="aspect-ratio: 4/3; '
                      'background: '
                      'url(https://example.invalid/x)"')
        + "</p>",
        ".x { aspect-ratio: 4/3; }"
        ".y { aspect-ratio: 4/3 !important; }"
        "img { aspect-ratio: 4/3; }"
        ".c { aspect-ratio: auto; }"
        "#i { aspect-ratio: 3/4; }")
    # Inline beats the normal rule (um); sheet
    # !important beats a normal inline (dois);
    # inline !important beats everything (três).
    # Specificity: element (quatro), class over
    # element (cinco), id over class (seis). The
    # last valid declaration wins (sete); the valid
    # declaration beside a hostile one counts
    # (oito). A winning ``auto`` rides as stated.
    assert shown(book) == [
        ("um", "auto"), ("dois", "4 / 3"),
        ("três", "auto"), ("quatro", "4 / 3"),
        ("cinco", "auto"), ("seis", "3 / 4"),
        ("sete", "auto"), ("oito", "4 / 3")]


def test_auto_replaces_and_restores():
    book = book_with(
        '<div class="wide"><p>'
        + img("um")
        + '<span class="plain">' + img("dois") + "</span>"
        + img("três")
        + '<span class="tall">' + img("quatro") + "</span>"
        + img("cinco", ' style="aspect-ratio: inherit"')
        + img("seis", ' style="aspect-ratio: initial"')
        + img("sete", ' style="aspect-ratio: unset"')
        + "</p></div>",
        ".wide { aspect-ratio: 4/3; }"
        ".plain { aspect-ratio: auto; }"
        ".tall { aspect-ratio: 3/4; }")
    # A stated ``auto`` (dois) is the explicit
    # reset inside the container stated
    # ``4 / 3``, riding as stated, and the
    # enclosing value resumes after it (três); a
    # nearer stated value (quatro) replaces the
    # carried one rather than stacking with it.
    # ``inherit``/``unset`` (cinco, sete) state
    # nothing, so the enclosing value is kept
    # through them, while ``initial`` (seis)
    # states the initial ``auto`` again.
    assert shown(book) == [
        ("um", "4 / 3"), ("dois", "auto"),
        ("três", "4 / 3"), ("quatro", "3 / 4"),
        ("cinco", "4 / 3"), ("seis", "auto"),
        ("sete", "4 / 3")]


def test_composes_with_other_stated_presentation():
    book = book_with(
        '<p>a <span style="object-fit: cover; '
        'object-position: left top; '
        'aspect-ratio: 4/3">1</span> '
        'b <span style="aspect-ratio: 4/3; '
        'object-position: left top; '
        'object-fit: cover">2</span>'
        " fim.</p>",
        "")
    block = book.chapters[0].blocks[0]
    # The shape, the fitting, and the placing
    # compose either way round: each longhand
    # shows as its own fixed declaration.
    stated = frozenset(
        {"object-fit:cover",
         "object-position:left top",
         "aspect-ratio:4 / 3"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", stated),
        ("EpubEmphasis", "2", stated),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="aspect-ratio: '
            '4 / 3">'
            '<span style="object-position: '
            'left top">'
            '<span style="object-fit: '
            'cover">'
            "1</span></span></span>") in html


def test_unread_values_state_nothing():
    book = book_with(
        "<p>"
        + img("um", ' style="aspect-ratio: 0/3"')
        + img("dois", ' style="aspect-ratio: 3/0"')
        + img("três", ' style="aspect-ratio: -4/3"')
        + img("quatro", ' style="aspect-ratio: 101/1"')
        + img("cinco", ' style="aspect-ratio: 1/101"')
        + img("seis",
              ' style="aspect-ratio: 10001/10001"')
        + img("sete", ' style="aspect-ratio: 4"')
        + img("oito", ' style="aspect-ratio: 4/3/2"')
        + img("nove", ' style="aspect-ratio: auto auto"')
        + img("dez",
              ' style="aspect-ratio: auto 4/3 auto"')
        + img("onze", ' style="aspect-ratio: inherit"')
        + img("doze", ' style="aspect-ratio: unset"')
        + img("treze", ' style="aspect-ratio: revert"')
        + img("catorze",
              ' style="aspect-ratio: var(--evil)"')
        + img("quinze",
              ' style="aspect-ratio: calc(4 / 3)"')
        + img("dezesseis", ' style="aspect-ratio: '
                      'url(https://example.invalid/x)"')
        + img("dezessete",
              " style=\"aspect-ratio: '4/3'\"")
        + img("dezoito", ' style="-webkit-aspect-ratio: '
                     '4/3"')
        + img("dezenove", ' style="aspect-ratio: bogus"')
        + "</p>"
        '<div class="wide"><p>'
        + img("vinte", ' style="aspect-ratio: 0/3"')
        + img("vinte e um",
              ' style="aspect-ratio: initial"')
        + img("vinte e dois",
              ' style="aspect-ratio: var(--evil)"')
        + "</p></div>",
        ".wide { aspect-ratio: 4/3; }")
    # A zero or negative side, an out-of-bounds
    # quotient or side, a bare number, a ratio
    # stated twice, ``auto`` twice or beside a
    # second ``auto``, inherit/unset/revert, a
    # quoted or functional value, a
    # vendor-prefixed spelling, and an unknown
    # keyword state nothing (um-dezenove carry
    # no value, and still show).
    assert shown(book)[:19] == [
        (alt, "") for alt in (
            "um", "dois", "três", "quatro", "cinco",
            "seis", "sete", "oito", "nove", "dez",
            "onze", "doze", "treze", "catorze",
            "quinze", "dezesseis", "dezessete",
            "dezoito", "dezenove")]
    # An unread value states nothing at all: the
    # enclosing ``4 / 3`` value stands through
    # it (vinte, vinte e dois), while the
    # ``initial`` between them (vinte e um)
    # states the initial ``auto``, riding as
    # stated.
    assert shown(book)[19:] == [
        ("vinte", "4 / 3"), ("vinte e um", "auto"),
        ("vinte e dois", "4 / 3")]


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.wide { aspect-ratio: "
            "4/3; }"
            "</style></head><body>"
            '<p class="wide">'
            '<img src="images/a.png" alt="um">'
            '<span style="aspect-ratio: auto">'
            '<img src="images/a.png" alt="dois"></span>'
            '<img src="images/a.png" alt="três" '
            'style="aspect-ratio: 3/4">'
            '<img src="images/a.png" alt="quatro" '
            'style="aspect-ratio: inherit">'
            "</p>"
            '<p>Sem fechar <span class="wide">'
            '<img src="images/a.png" alt="cinco">'
            "<p>Também sem"
            "</body></html>")
    data = make_book(
        [("c1", "cap1.xhtml", html)],
        manifest_extra=IMG_ITEM, files_extra=IMG_FILE)
    book = extract_epub_text(data)
    # The HTML fallback carries the same way:
    # ``auto`` resets the enclosing ``4 / 3``
    # for its image (dois), a nearer stated value
    # replaces it (três), ``inherit`` keeps it
    # (quatro), and an unclosed passage still
    # carries it (cinco).
    assert shown(book) == [
        ("um", "4 / 3"), ("dois", "auto"),
        ("três", "3 / 4"), ("quatro", "4 / 3"),
        ("cinco", "4 / 3")]
    # The reader page emits the one fixed
    # declaration on the image it already renders.
    node = Node(name="illustrated-shelf")
    record = node.add_work(
        data, Identity.generate(), title="Livro Ilustrado",
        format="epub", license="Public domain")
    page = Reader(node).read_page(record.work_id).decode()
    assert ('style="max-width:100%;'
            'aspect-ratio: 4 / 3"') in page
    assert ('style="max-width:100%;'
            'aspect-ratio: auto"') in page
    assert "example.invalid" not in page
    # The reader re-checks the value: a hand-built
    # run or image can only ever produce the
    # canonical declaration, several stated values
    # get the first usable one in sorted order,
    # and a ratio stated twice, ``auto`` twice,
    # an out-of-bounds quotient, and a hostile
    # kind are never emitted, while each
    # canonical shape — ``auto`` included — is
    # emitted as stated, lowercase and reduced
    # however it was cased or padded.
    assert _emphasized_html(
        "x", frozenset(
            {"aspect-ratio:4 / 3",
             "evil"})) == (
        '<span style="aspect-ratio: '
        '4 / 3">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"aspect-ratio: 08/6 "})) == (
        '<span style="aspect-ratio: '
        '4 / 3">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"aspect-ratio:4 / 3",
             "aspect-ratio:3 / 4"})) == (
        '<span style="aspect-ratio: '
        '3 / 4">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"aspect-ratio:4/3 4/3"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"aspect-ratio:auto auto"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"aspect-ratio:101 / 1"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"aspect-ratio:4/3;}</style>"
             "<script>alert(1)</script>"})) == "x"
    # ``auto`` is the initial value and rides as
    # stated, so a forged ``auto`` or ``initial``
    # marker emits it; ``inherit``/``unset`` state
    # nothing and emit nothing.
    assert _emphasized_html(
        "x", frozenset(
            {"aspect-ratio:auto"})) == (
        '<span style="aspect-ratio: auto">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"aspect-ratio:initial"})) == (
        '<span style="aspect-ratio: auto">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"aspect-ratio:inherit"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"aspect-ratio:unset"})) == "x"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # The same re-check guards the image itself,
    # however it was built or mutated, and the
    # shape composes with the scaling, the
    # fitting, and the placing on the one
    # ``style`` attribute.
    assert _image_style(EpubImage(
        0, "a.png", aspect_ratio="4 / 3")) == (
        ' style="max-width:100%;'
        'aspect-ratio: 4 / 3"')
    assert _image_style(EpubImage(
        0, "a.png", image_rendering="pixelated",
        object_fit="cover",
        object_position="left top",
        aspect_ratio="auto 4 / 3")) == (
        ' style="max-width:100%;'
        'image-rendering: pixelated;'
        'object-fit: cover;'
        'object-position: left top;'
        'aspect-ratio: auto 4 / 3"')
    assert EpubImage(
        0, "a.png",
        aspect_ratio="bogus").aspect_ratio == ""
    forged = EpubImage(0, "a.png")
    forged.aspect_ratio = (
        "4/3;}</style><script>alert(1)</script>")
    assert _image_style(forged) == ' style="max-width:100%"'
    # The shape, the placing, the fitting, the
    # image scaling, the bidirectional ordering,
    # the automatic spacing, the punctuation
    # trimming, and the fallback ratio compose:
    # each longhand shows as its own fixed
    # declaration.
    assert _emphasized_html(
        "x", frozenset({"font-size-adjust:0.5",
                        "text-spacing-trim:trim-all",
                        "text-autospace:no-autospace",
                        "unicode-bidi:isolate",
                        "image-rendering:pixelated",
                        "object-fit:cover",
                        "object-position:left top",
                        "aspect-ratio:4 / 3"})) == (
        '<span style="aspect-ratio: 4 / 3">'
        '<span style="object-position: left top">'
        '<span style="object-fit: cover">'
        '<span style="image-rendering: pixelated">'
        '<span style="unicode-bidi: isolate">'
        '<span style="text-autospace: no-autospace">'
        '<span style="text-spacing-trim: trim-all">'
        '<span style="font-size-adjust: 0.5">'
        "x</span></span></span></span></span></span>"
        "</span></span>")
