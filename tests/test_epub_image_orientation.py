"""EPUB CSS image-orientation: whether
the browser applies the EXIF
orientation metadata of the book's
images when it shows them, flattened
to whatever the reader's browser
chooses. The reader now reads
``image-orientation`` from inline
styles and the chapter's stylesheets
under the same cascade as the other
stated presentation, reduced to one
canonical ``image-orientation:<value>``
entry (only ``none`` or
``from-image``, lowercase however the
book cased it) carried on the run
inside the element stating it — the
property does not inherit, so, as
with ``float``, the carried value
rides only inside that element — and
stamped on each image inside the
passage, the image's own stated value
winning, and shown as the one fixed
``image-orientation`` declaration it
names, on the run and on the ``<img>``
the reader already renders;
``from-image`` is the initial value
and rides as stated — a stated
``initial`` stating that same
``from-image`` again — so an image
stated back to ``from-image`` inside
a container stated ``none`` keeps its
own orientation handling;
``inherit``/``unset`` state nothing
and keep the enclosing value, the
deprecated angle and flip forms, a
keyword beside another, a keyword
twice, and a hostile value state
nothing while the images beside it
still show, and no CSS text reaches
the page. The value only governs
whether the browser applies EXIF
orientation to images the reader
already renders — no image is
invented or rotated by the reader —
so an image without EXIF orientation
metadata, and a browser without
support for the property, is
unaffected, and no shorthand is read
as resetting it."""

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
    return [(image.alt, image.image_orientation)
            for image in book.images]


def test_inline_values():
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter(
            "Capítulo",
            "<p>Um "
            + img("um", ' style="image-orientation: none"')
            + img("dois",
                  ' style="image-orientation: FROM-IMAGE"')
            + img("três",
                  ' style="image-orientation: INITIAL"')
            + img("quatro")
            + ' <span style="image-orientation: none">'
              "cinco</span> fim.</p>",
        ))],
        manifest_extra=IMG_ITEM, files_extra=IMG_FILE))
    # Each allowlisted keyword is kept as stated,
    # lowercase however the book cased it.
    # ``from-image`` rides as stated: it is the
    # initial value, and a stated ``initial``
    # states that same ``from-image`` again, so
    # both images carry it; an image stating
    # nothing carries nothing.
    assert shown(book) == [
        ("um", "none"), ("dois", "from-image"),
        ("três", "from-image"), ("quatro", "")]
    blocks = book.chapters[0].blocks
    assert ("EpubEmphasis", "cinco",
            frozenset({"image-orientation:none"})
            ) in shapes(blocks[-1])
    html = _segments_html(blocks[-1].segments)
    assert ('<span style="image-orientation: '
            'none">cinco</span>') in html


def test_stylesheet_container_links_cells_and_lists():
    book = book_with(
        '<div class="non"><p>' + img("container") + "</p></div>"
        '<p><a class="non" href="cap1.xhtml">'
        + img("link") + "</a></p>"
        '<figure class="non">' + img("figura")
        + "<figcaption>Legenda.</figcaption></figure>"
        '<table class="from"><tr class="non">'
        "<td>" + img("célula") + "</td>"
        '<td><span class="from">' + img("reset")
        + "</span></td></tr></table>"
        '<ul><li class="from">' + img("item") + "</li></ul>"
        "<p>" + img("própria", ' class="non"') + "</p>"
        '<details><summary class="non">' + img("resumo")
        + "Etiqueta</summary><p>Texto.</p></details>"
        '<p><svg class="non" '
        'xmlns="http://www.w3.org/2000/svg" '
        'viewBox="0 0 10 10">'
        '<rect width="10" height="10"/></svg></p>'
        '<p><svg class="from" '
        'xmlns="http://www.w3.org/2000/svg" '
        'viewBox="0 0 10 10">'
        '<image href="images/a.png" width="10" '
        'height="10"/></svg></p>',
        ".non { image-orientation: none; }"
        ".from { image-orientation: from-image; }")
    # Stated on the container, link, figure, row,
    # list item, or summary label around an image,
    # the value rides the passage and is stamped
    # on the image inside; a nearer statement in a
    # cell wins, ``from-image`` resetting the row's
    # value as stated; a value stated on the image
    # itself by class is its own; and an inline
    # drawing, or the raster a cover shape wraps,
    # shows with the value stated on the ``<svg>``
    # around it.
    assert shown(book) == [
        ("container", "none"), ("link", "none"),
        ("figura", "none"), ("célula", "none"),
        ("reset", "from-image"), ("item", "from-image"),
        ("própria", "none"), ("resumo", "none"),
        ("", "none"), ("", "from-image")]


def test_cascade_specificity_and_important():
    book = book_with(
        "<p>"
        + img("um", ' class="x" '
                    'style="image-orientation: from-image"')
        + img("dois",
              ' class="y" '
              'style="image-orientation: from-image"')
        + img("três", ' class="y" '
                      'style="image-orientation: '
                      'from-image !important"')
        + img("quatro")
        + img("cinco", ' class="c"')
        + img("seis", ' class="c" id="i"')
        + img("sete", ' style="image-orientation: none; '
                      'image-orientation: bogus; '
                      'image-orientation: from-image"')
        + img("oito", ' style="image-orientation: none; '
                      'background: '
                      'url(https://example.invalid/x)"')
        + "</p>",
        ".x { image-orientation: none; }"
        ".y { image-orientation: none !important; }"
        "img { image-orientation: none; }"
        ".c { image-orientation: from-image; }"
        "#i { image-orientation: none; }")
    # Inline beats the normal rule (um); sheet
    # !important beats a normal inline (dois);
    # inline !important beats everything (três).
    # Specificity: element (quatro), class over
    # element (cinco), id over class (seis). The
    # last valid declaration wins (sete); the valid
    # declaration beside a hostile one counts
    # (oito). A winning ``from-image`` rides as
    # stated.
    assert shown(book) == [
        ("um", "from-image"), ("dois", "none"),
        ("três", "from-image"), ("quatro", "none"),
        ("cinco", "from-image"), ("seis", "none"),
        ("sete", "from-image"), ("oito", "none")]


def test_from_image_replaces_and_restores():
    book = book_with(
        '<div class="non"><p>'
        + img("um")
        + '<span class="from">' + img("dois") + "</span>"
        + img("três")
        + '<span class="ini">' + img("quatro") + "</span>"
        + img("cinco", ' style="image-orientation: inherit"')
        + img("seis", ' style="image-orientation: initial"')
        + img("sete", ' style="image-orientation: unset"')
        + "</p></div>",
        ".non { image-orientation: none; }"
        ".from { image-orientation: from-image; }"
        ".ini { image-orientation: initial; }")
    # A stated ``from-image`` (dois) is the
    # explicit reset inside the container stated
    # ``none``, riding as stated, and the
    # enclosing value resumes after it (três); a
    # stated ``initial`` (quatro) states that same
    # ``from-image`` again. ``inherit``/``unset``
    # (cinco, sete) state nothing, so the
    # enclosing value is kept through them, while
    # ``initial`` on the image itself (seis)
    # states the initial ``from-image`` again.
    assert shown(book) == [
        ("um", "none"), ("dois", "from-image"),
        ("três", "none"), ("quatro", "from-image"),
        ("cinco", "none"), ("seis", "from-image"),
        ("sete", "none")]


def test_composes_with_other_stated_presentation():
    book = book_with(
        '<p>a <span style="object-fit: cover; '
        'image-orientation: none">1</span> '
        'b <span style="image-orientation: none; '
        'object-fit: cover">2</span>'
        " fim.</p>",
        "")
    block = book.chapters[0].blocks[0]
    # The orientation handling and the image
    # fitting compose either way round: each
    # longhand shows as its own fixed declaration.
    stated = frozenset(
        {"object-fit:cover",
         "image-orientation:none"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", stated),
        ("EpubEmphasis", "2", stated),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="image-orientation: '
            'none">'
            '<span style="object-fit: '
            'cover">'
            "1</span></span>") in html


def test_unread_values_state_nothing():
    book = book_with(
        "<p>"
        + img("um", ' style="image-orientation: '
                    'none none"')
        + img("dois", ' style="image-orientation: '
                      'none from-image"')
        + img("três", ' style="image-orientation: inherit"')
        + img("quatro", ' style="image-orientation: unset"')
        + img("cinco", ' style="image-orientation: revert"')
        + img("seis",
              ' style="image-orientation: var(--evil)"')
        + img("sete", ' style="image-orientation: calc(1)"')
        + img("oito", ' style="image-orientation: '
                      'url(https://example.invalid/x)"')
        + img("nove",
              " style=\"image-orientation: 'none'\"")
        + img("dez", ' style="-webkit-image-orientation: '
                     'none"')
        + img("onze", ' style="image-orientation: bogus"')
        + img("doze", ' style="image-orientation: 90deg"')
        + img("treze", ' style="image-orientation: flip"')
        + img("catorze",
              ' style="image-orientation: -90deg flip"')
        + "</p>"
        '<div class="non"><p>'
        + img("quinze", ' style="image-orientation: '
                        '90deg"')
        + img("dezesseis",
              ' style="image-orientation: initial"')
        + img("dezessete", ' style="image-orientation: '
                           'var(--evil)"')
        + "</p></div>",
        ".non { image-orientation: none; }")
    # A keyword twice, a keyword beside another,
    # inherit/unset/revert, a quoted or functional
    # value, a vendor-prefixed spelling, an unknown
    # keyword, and the deprecated angle and flip
    # forms state nothing (um-catorze carry no
    # value, and still show).
    assert shown(book)[:14] == [
        (alt, "") for alt in (
            "um", "dois", "três", "quatro", "cinco",
            "seis", "sete", "oito", "nove", "dez", "onze",
            "doze", "treze", "catorze")]
    # An unread value states nothing at all: the
    # enclosing ``none`` value stands through it
    # (quinze, dezessete), while the ``initial``
    # between them (dezesseis) states the initial
    # ``from-image``, riding as stated.
    assert shown(book)[14:] == [
        ("quinze", "none"), ("dezesseis", "from-image"),
        ("dezessete", "none")]


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.non { image-orientation: "
            "none; }"
            "</style></head><body>"
            '<p class="non">'
            '<img src="images/a.png" alt="um">'
            '<span style="image-orientation: from-image">'
            '<img src="images/a.png" alt="dois"></span>'
            '<img src="images/a.png" alt="três" '
            'style="image-orientation: from-image">'
            '<img src="images/a.png" alt="quatro" '
            'style="image-orientation: inherit">'
            "</p>"
            '<p>Sem fechar <span class="non">'
            '<img src="images/a.png" alt="cinco">'
            "<p>Também sem"
            "</body></html>")
    data = make_book(
        [("c1", "cap1.xhtml", html)],
        manifest_extra=IMG_ITEM, files_extra=IMG_FILE)
    book = extract_epub_text(data)
    # The HTML fallback carries the same way:
    # ``from-image`` resets the enclosing ``none``
    # for its image (dois), a nearer stated value
    # replaces it (três), ``inherit`` keeps it
    # (quatro), and an unclosed passage still
    # carries it (cinco).
    assert shown(book) == [
        ("um", "none"), ("dois", "from-image"),
        ("três", "from-image"), ("quatro", "none"),
        ("cinco", "none")]
    # The reader page emits the one fixed
    # declaration on the image it already renders.
    node = Node(name="illustrated-shelf")
    record = node.add_work(
        data, Identity.generate(), title="Livro Ilustrado",
        format="epub", license="Public domain")
    page = Reader(node).read_page(record.work_id).decode()
    assert ('style="max-width:100%;'
            'image-orientation: none"') in page
    assert ('style="max-width:100%;'
            'image-orientation: from-image"') in page
    assert "example.invalid" not in page
    # The reader re-checks the value: a hand-built
    # run or image can only ever produce the
    # canonical declaration, several stated values
    # get the first usable one in sorted order,
    # and a keyword beside another, a keyword
    # twice, a deprecated angle or flip form, and
    # a hostile kind are never emitted, while each
    # allowlisted value — ``from-image`` included
    # — is emitted as stated, lowercase however it
    # was cased or padded.
    assert _emphasized_html(
        "x", frozenset(
            {"image-orientation:none",
             "evil"})) == (
        '<span style="image-orientation: '
        'none">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"image-orientation: NONE "})) == (
        '<span style="image-orientation: '
        'none">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"image-orientation:none",
             "image-orientation:from-image"})) == (
        '<span style="image-orientation: '
        'from-image">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"image-orientation:none none"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"image-orientation:none from-image"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"image-orientation:90deg"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"image-orientation:flip"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"image-orientation:none;}</style>"
             "<script>alert(1)</script>"})) == "x"
    # ``from-image`` is the initial value and
    # rides as stated, so a forged ``from-image``
    # or ``initial`` marker emits it;
    # ``inherit``/``unset`` state nothing and emit
    # nothing.
    assert _emphasized_html(
        "x", frozenset(
            {"image-orientation:from-image"})) == (
        '<span style="image-orientation: '
        'from-image">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"image-orientation:initial"})) == (
        '<span style="image-orientation: '
        'from-image">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"image-orientation:inherit"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"image-orientation:unset"})) == "x"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # The same re-check guards the image itself,
    # however it was built or mutated, and the
    # orientation handling composes with the
    # fitting on the one ``style`` attribute.
    assert _image_style(EpubImage(
        0, "a.png", image_orientation="none")) == (
        ' style="max-width:100%;'
        'image-orientation: none"')
    assert _image_style(EpubImage(
        0, "a.png", object_fit="cover",
        image_orientation="none")) == (
        ' style="max-width:100%;'
        'object-fit: cover;'
        'image-orientation: none"')
    assert EpubImage(
        0, "a.png",
        image_orientation="90deg").image_orientation == ""
    forged = EpubImage(0, "a.png")
    forged.image_orientation = (
        "none;}</style><script>alert(1)</script>")
    assert _image_style(forged) == ' style="max-width:100%"'
    # The orientation handling, the image fitting,
    # the image scaling, the bidirectional
    # ordering, the automatic spacing, the
    # punctuation trimming, and the fallback ratio
    # compose: each longhand shows as its own
    # fixed declaration.
    assert _emphasized_html(
        "x", frozenset({"font-size-adjust:0.5",
                        "text-spacing-trim:trim-all",
                        "text-autospace:no-autospace",
                        "unicode-bidi:isolate",
                        "image-rendering:pixelated",
                        "object-fit:cover",
                        "image-orientation:none"})) == (
        '<span style="image-orientation: none">'
        '<span style="object-fit: cover">'
        '<span style="image-rendering: pixelated">'
        '<span style="unicode-bidi: isolate">'
        '<span style="text-autospace: no-autospace">'
        '<span style="text-spacing-trim: trim-all">'
        '<span style="font-size-adjust: 0.5">'
        "x</span></span></span></span></span></span>"
        "</span>")
