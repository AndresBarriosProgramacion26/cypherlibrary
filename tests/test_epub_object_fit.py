"""EPUB CSS object-fit: how the browser
fits the book's images into their box,
flattened to whatever the reader's
browser chooses. The reader now reads
``object-fit`` from inline styles and
the chapter's stylesheets under the
same cascade as the other stated
presentation, reduced to one canonical
``object-fit:<value>`` entry (only
``fill``, ``contain``, ``cover``,
``none``, or ``scale-down``, lowercase
however the book cased it) carried on
the run inside the element stating it
— the property does not inherit, so,
as with ``float``, the carried value
rides only inside that element — and
stamped on each image inside the
passage, the image's own stated value
winning, and shown as the one fixed
``object-fit`` declaration it names, on
the run and on the ``<img>`` the reader
already renders; ``fill`` is the
initial value and rides as stated — a
stated ``initial`` stating that same
``fill`` again — so an image stated
back to ``fill`` inside a container
stated ``cover`` keeps its own fitting;
``inherit``/``unset`` state nothing and
keep the enclosing value, a keyword
beside another, a keyword twice, and a
hostile value state nothing while the
images beside it still show, and no CSS
text reaches the page. The value only
governs how the browser fits images
the reader already renders into their
box — no image is invented or cropped
by the reader — so where the box
follows the image's own size and
shape, and in a browser without
support for the property, it changes
nothing shown, and no shorthand is
read as resetting it."""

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
    return [(image.alt, image.object_fit)
            for image in book.images]


def test_inline_values():
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter(
            "Capítulo",
            "<p>Um "
            + img("um", ' style="object-fit: cover"')
            + img("dois", ' style="object-fit: CONTAIN"')
            + img("três", ' style="object-fit: none"')
            + img("quatro",
                  ' style="object-fit: scale-down"')
            + img("cinco", ' style="object-fit: fill"')
            + img("seis", ' style="object-fit: INITIAL"')
            + img("sete")
            + ' <span style="object-fit: cover">'
              "oito</span> fim.</p>",
        ))],
        manifest_extra=IMG_ITEM, files_extra=IMG_FILE))
    # Each allowlisted keyword is kept as stated,
    # lowercase however the book cased it. ``fill``
    # rides as stated: it is the initial value, and
    # a stated ``initial`` states that same ``fill``
    # again, so both images carry it; an image
    # stating nothing carries nothing.
    assert shown(book) == [
        ("um", "cover"), ("dois", "contain"),
        ("três", "none"), ("quatro", "scale-down"),
        ("cinco", "fill"), ("seis", "fill"), ("sete", "")]
    blocks = book.chapters[0].blocks
    assert ("EpubEmphasis", "oito",
            frozenset({"object-fit:cover"})
            ) in shapes(blocks[-1])
    html = _segments_html(blocks[-1].segments)
    assert ('<span style="object-fit: '
            'cover">oito</span>') in html


def test_stylesheet_container_links_cells_and_lists():
    book = book_with(
        '<div class="cov"><p>' + img("container") + "</p></div>"
        '<p><a class="cov" href="cap1.xhtml">'
        + img("link") + "</a></p>"
        '<figure class="cov">' + img("figura")
        + "<figcaption>Legenda.</figcaption></figure>"
        '<table class="con"><tr class="cov">'
        "<td>" + img("célula") + "</td>"
        '<td><span class="fill">' + img("reset")
        + "</span></td></tr></table>"
        '<ul><li class="none">' + img("item") + "</li></ul>"
        "<p>" + img("própria", ' class="cov"') + "</p>"
        '<details><summary class="cov">' + img("resumo")
        + "Etiqueta</summary><p>Texto.</p></details>"
        '<p><svg class="cov" '
        'xmlns="http://www.w3.org/2000/svg" '
        'viewBox="0 0 10 10">'
        '<rect width="10" height="10"/></svg></p>'
        '<p><svg class="con" '
        'xmlns="http://www.w3.org/2000/svg" '
        'viewBox="0 0 10 10">'
        '<image href="images/a.png" width="10" '
        'height="10"/></svg></p>',
        ".cov { object-fit: cover; }"
        ".con { object-fit: contain; }"
        ".fill { object-fit: fill; }"
        ".none { object-fit: none; }")
    # Stated on the container, link, figure, row,
    # list item, or summary label around an image,
    # the value rides the passage and is stamped
    # on the image inside; a nearer statement in a
    # cell wins, ``fill`` resetting the row's value
    # as stated; a value stated on the image itself
    # by class is its own; and an inline drawing,
    # or the raster a cover shape wraps, shows with
    # the value stated on the ``<svg>`` around it.
    assert shown(book) == [
        ("container", "cover"), ("link", "cover"),
        ("figura", "cover"), ("célula", "cover"),
        ("reset", "fill"), ("item", "none"),
        ("própria", "cover"), ("resumo", "cover"),
        ("", "cover"), ("", "contain")]


def test_cascade_specificity_and_important():
    book = book_with(
        "<p>"
        + img("um", ' class="x" style="object-fit: fill"')
        + img("dois",
              ' class="y" style="object-fit: fill"')
        + img("três", ' class="y" style="object-fit: '
                      'fill !important"')
        + img("quatro")
        + img("cinco", ' class="c"')
        + img("seis", ' class="c" id="i"')
        + img("sete", ' style="object-fit: cover; '
                      'object-fit: bogus; '
                      'object-fit: fill"')
        + img("oito", ' style="object-fit: cover; '
                      'background: '
                      'url(https://example.invalid/x)"')
        + "</p>",
        ".x { object-fit: cover; }"
        ".y { object-fit: cover !important; }"
        "img { object-fit: cover; }"
        ".c { object-fit: fill; }"
        "#i { object-fit: contain; }")
    # Inline beats the normal rule (um); sheet
    # !important beats a normal inline (dois);
    # inline !important beats everything (três).
    # Specificity: element (quatro), class over
    # element (cinco), id over class (seis). The
    # last valid declaration wins (sete); the valid
    # declaration beside a hostile one counts
    # (oito). A winning ``fill`` rides as stated.
    assert shown(book) == [
        ("um", "fill"), ("dois", "cover"),
        ("três", "fill"), ("quatro", "cover"),
        ("cinco", "fill"), ("seis", "contain"),
        ("sete", "fill"), ("oito", "cover")]


def test_fill_replaces_and_restores():
    book = book_with(
        '<div class="cov"><p>'
        + img("um")
        + '<span class="fill">' + img("dois") + "</span>"
        + img("três")
        + '<span class="con">' + img("quatro") + "</span>"
        + img("cinco", ' style="object-fit: inherit"')
        + img("seis", ' style="object-fit: initial"')
        + img("sete", ' style="object-fit: unset"')
        + "</p></div>",
        ".cov { object-fit: cover; }"
        ".fill { object-fit: fill; }"
        ".con { object-fit: contain; }")
    # A stated ``fill`` (dois) is the explicit
    # reset inside the container stated
    # ``cover``, riding as stated, and the
    # enclosing value resumes after it (três); a
    # nearer stated value (quatro) replaces the
    # carried one rather than stacking with it.
    # ``inherit``/``unset`` (cinco, sete) state
    # nothing, so the enclosing value is kept
    # through them, while ``initial`` (seis)
    # states the initial ``fill`` again.
    assert shown(book) == [
        ("um", "cover"), ("dois", "fill"),
        ("três", "cover"), ("quatro", "contain"),
        ("cinco", "cover"), ("seis", "fill"),
        ("sete", "cover")]


def test_composes_with_other_stated_presentation():
    book = book_with(
        '<p>a <span style="image-rendering: pixelated; '
        'object-fit: cover">1</span> '
        'b <span style="object-fit: cover; '
        'image-rendering: pixelated">2</span>'
        " fim.</p>",
        "")
    block = book.chapters[0].blocks[0]
    # The image fitting and the image scaling
    # compose either way round: each longhand
    # shows as its own fixed declaration.
    stated = frozenset(
        {"image-rendering:pixelated",
         "object-fit:cover"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", stated),
        ("EpubEmphasis", "2", stated),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="object-fit: '
            'cover">'
            '<span style="image-rendering: '
            'pixelated">'
            "1</span></span>") in html


def test_unread_values_state_nothing():
    book = book_with(
        "<p>"
        + img("um", ' style="object-fit: '
                    'cover cover"')
        + img("dois", ' style="object-fit: '
                      'cover contain"')
        + img("três", ' style="object-fit: inherit"')
        + img("quatro", ' style="object-fit: unset"')
        + img("cinco", ' style="object-fit: revert"')
        + img("seis", ' style="object-fit: var(--evil)"')
        + img("sete", ' style="object-fit: calc(1)"')
        + img("oito", ' style="object-fit: '
                      'url(https://example.invalid/x)"')
        + img("nove", " style=\"object-fit: 'cover'\"")
        + img("dez", ' style="-webkit-object-fit: '
                     'cover"')
        + img("onze", ' style="object-fit: bogus"')
        + "</p>"
        '<div class="cov"><p>'
        + img("doze", ' style="object-fit: '
                      'cover cover"')
        + img("treze", ' style="object-fit: initial"')
        + img("catorze", ' style="object-fit: '
                         'var(--evil)"')
        + "</p></div>",
        ".cov { object-fit: cover; }")
    # A keyword twice, a keyword beside another,
    # inherit/unset/revert, a quoted or functional
    # value, a vendor-prefixed spelling, and an
    # unknown keyword state nothing (um-onze carry
    # no value, and still show).
    assert shown(book)[:11] == [
        (alt, "") for alt in (
            "um", "dois", "três", "quatro", "cinco",
            "seis", "sete", "oito", "nove", "dez", "onze")]
    # An unread value states nothing at all: the
    # enclosing ``cover`` value stands through
    # it (doze, catorze), while the ``initial``
    # between them (treze) states the initial
    # ``fill``, riding as stated.
    assert shown(book)[11:] == [
        ("doze", "cover"), ("treze", "fill"),
        ("catorze", "cover")]


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.cov { object-fit: "
            "cover; }"
            "</style></head><body>"
            '<p class="cov">'
            '<img src="images/a.png" alt="um">'
            '<span style="object-fit: fill">'
            '<img src="images/a.png" alt="dois"></span>'
            '<img src="images/a.png" alt="três" '
            'style="object-fit: contain">'
            '<img src="images/a.png" alt="quatro" '
            'style="object-fit: inherit">'
            "</p>"
            '<p>Sem fechar <span class="cov">'
            '<img src="images/a.png" alt="cinco">'
            "<p>Também sem"
            "</body></html>")
    data = make_book(
        [("c1", "cap1.xhtml", html)],
        manifest_extra=IMG_ITEM, files_extra=IMG_FILE)
    book = extract_epub_text(data)
    # The HTML fallback carries the same way:
    # ``fill`` resets the enclosing ``cover``
    # for its image (dois), a nearer stated value
    # replaces it (três), ``inherit`` keeps it
    # (quatro), and an unclosed passage still
    # carries it (cinco).
    assert shown(book) == [
        ("um", "cover"), ("dois", "fill"),
        ("três", "contain"), ("quatro", "cover"),
        ("cinco", "cover")]
    # The reader page emits the one fixed
    # declaration on the image it already renders.
    node = Node(name="illustrated-shelf")
    record = node.add_work(
        data, Identity.generate(), title="Livro Ilustrado",
        format="epub", license="Public domain")
    page = Reader(node).read_page(record.work_id).decode()
    assert ('style="max-width:100%;'
            'object-fit: cover"') in page
    assert ('style="max-width:100%;'
            'object-fit: fill"') in page
    assert "example.invalid" not in page
    # The reader re-checks the value: a hand-built
    # run or image can only ever produce the
    # canonical declaration, several stated values
    # get the first usable one in sorted order,
    # and a keyword beside another, a keyword
    # twice, and a hostile kind are never emitted,
    # while each allowlisted value — ``fill``
    # included — is emitted as stated, lowercase
    # however it was cased or padded.
    assert _emphasized_html(
        "x", frozenset(
            {"object-fit:cover",
             "evil"})) == (
        '<span style="object-fit: '
        'cover">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"object-fit: COVER "})) == (
        '<span style="object-fit: '
        'cover">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"object-fit:cover",
             "object-fit:contain"})) == (
        '<span style="object-fit: '
        'contain">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"object-fit:cover cover"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"object-fit:cover contain"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"object-fit:cover;}</style>"
             "<script>alert(1)</script>"})) == "x"
    # ``fill`` is the initial value and rides as
    # stated, so a forged ``fill`` or ``initial``
    # marker emits it; ``inherit``/``unset`` state
    # nothing and emit nothing.
    assert _emphasized_html(
        "x", frozenset(
            {"object-fit:fill"})) == (
        '<span style="object-fit: fill">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"object-fit:initial"})) == (
        '<span style="object-fit: fill">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"object-fit:inherit"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"object-fit:unset"})) == "x"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # The same re-check guards the image itself,
    # however it was built or mutated, and the
    # fitting composes with the scaling on the
    # one ``style`` attribute.
    assert _image_style(EpubImage(
        0, "a.png", object_fit="cover")) == (
        ' style="max-width:100%;'
        'object-fit: cover"')
    assert _image_style(EpubImage(
        0, "a.png", image_rendering="pixelated",
        object_fit="cover")) == (
        ' style="max-width:100%;'
        'image-rendering: pixelated;'
        'object-fit: cover"')
    assert EpubImage(
        0, "a.png",
        object_fit="bogus").object_fit == ""
    forged = EpubImage(0, "a.png")
    forged.object_fit = (
        "cover;}</style><script>alert(1)</script>")
    assert _image_style(forged) == ' style="max-width:100%"'
    # The image fitting, the image scaling, the
    # bidirectional ordering, the automatic
    # spacing, the punctuation trimming, and the
    # fallback ratio compose: each longhand shows
    # as its own fixed declaration.
    assert _emphasized_html(
        "x", frozenset({"font-size-adjust:0.5",
                        "text-spacing-trim:trim-all",
                        "text-autospace:no-autospace",
                        "unicode-bidi:isolate",
                        "image-rendering:pixelated",
                        "object-fit:cover"})) == (
        '<span style="object-fit: cover">'
        '<span style="image-rendering: pixelated">'
        '<span style="unicode-bidi: isolate">'
        '<span style="text-autospace: no-autospace">'
        '<span style="text-spacing-trim: trim-all">'
        '<span style="font-size-adjust: 0.5">'
        "x</span></span></span></span></span></span>")
