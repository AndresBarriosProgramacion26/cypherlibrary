"""EPUB CSS image-rendering: how the
browser scales the book's images when it
shows them larger or smaller than their
own size, flattened to whatever the
reader's browser chooses. The reader now
reads ``image-rendering`` from inline
styles and the chapter's stylesheets
under the same cascade as the other
stated presentation, reduced to one
canonical ``image-rendering:<value>``
entry (only ``auto``, ``smooth``,
``high-quality``, ``crisp-edges``, or
``pixelated``, lowercase however the
book cased it) carried on the run as the
inherited value and stamped on each
image inside the passage, the image's
own stated value winning, and shown as
the one fixed ``image-rendering``
declaration it names, on the run and on
the ``<img>`` the reader already
renders; ``auto`` is the initial value
and rides as stated — a stated
``initial`` stating that same ``auto``
again — so an image stated back to
``auto`` inside a container stated
``pixelated`` keeps its own scaling;
``inherit``/``unset`` state nothing and
keep the enclosing value, a keyword
beside another, a keyword twice, and a
hostile value state nothing while the
images beside it still show, and no CSS
text reaches the page. The value only
governs how the browser scales images
the reader already renders — no image
is invented or upscaled by the reader —
so at an image's own size, and in a
browser without support for the
property, it changes nothing shown, and
no shorthand is read as resetting it."""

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
    return [(image.alt, image.image_rendering)
            for image in book.images]


def test_inline_values():
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter(
            "Capítulo",
            "<p>Um "
            + img("um", ' style="image-rendering: pixelated"')
            + img("dois", ' style="image-rendering: CRISP-EDGES"')
            + img("três", ' style="image-rendering: smooth"')
            + img("quatro",
                  ' style="image-rendering: high-quality"')
            + img("cinco", ' style="image-rendering: auto"')
            + img("seis", ' style="image-rendering: INITIAL"')
            + img("sete")
            + ' <span style="image-rendering: pixelated">'
              "oito</span> fim.</p>",
        ))],
        manifest_extra=IMG_ITEM, files_extra=IMG_FILE))
    # Each allowlisted keyword is kept as stated,
    # lowercase however the book cased it. ``auto``
    # rides as stated: it is the initial value, and
    # a stated ``initial`` states that same ``auto``
    # again, so both images carry it; an image
    # stating nothing carries nothing.
    assert shown(book) == [
        ("um", "pixelated"), ("dois", "crisp-edges"),
        ("três", "smooth"), ("quatro", "high-quality"),
        ("cinco", "auto"), ("seis", "auto"), ("sete", "")]
    blocks = book.chapters[0].blocks
    assert ("EpubEmphasis", "oito",
            frozenset({"image-rendering:pixelated"})
            ) in shapes(blocks[-1])
    html = _segments_html(blocks[-1].segments)
    assert ('<span style="image-rendering: '
            'pixelated">oito</span>') in html


def test_stylesheet_container_links_cells_and_lists():
    book = book_with(
        '<div class="pix"><p>' + img("container") + "</p></div>"
        '<p><a class="pix" href="cap1.xhtml">'
        + img("link") + "</a></p>"
        '<figure class="pix">' + img("figura")
        + "<figcaption>Legenda.</figcaption></figure>"
        '<table class="smooth"><tr class="pix">'
        "<td>" + img("célula") + "</td>"
        '<td><span class="auto">' + img("reset")
        + "</span></td></tr></table>"
        '<ul><li class="crisp">' + img("item") + "</li></ul>"
        "<p>" + img("própria", ' class="pix"') + "</p>",
        ".pix { image-rendering: pixelated; }"
        ".smooth { image-rendering: smooth; }"
        ".auto { image-rendering: auto; }"
        ".crisp { image-rendering: crisp-edges; }")
    # Stated on the container, link, figure, row,
    # or list item around an image, the value is
    # inherited by the image inside; a nearer
    # statement in a cell wins, ``auto`` resetting
    # the row's value as stated; and a value stated
    # on the image itself by class is its own.
    assert shown(book) == [
        ("container", "pixelated"), ("link", "pixelated"),
        ("figura", "pixelated"), ("célula", "pixelated"),
        ("reset", "auto"), ("item", "crisp-edges"),
        ("própria", "pixelated")]


def test_cascade_specificity_and_important():
    book = book_with(
        "<p>"
        + img("um", ' class="x" style="image-rendering: auto"')
        + img("dois",
              ' class="y" style="image-rendering: auto"')
        + img("três", ' class="y" style="image-rendering: '
                      'auto !important"')
        + img("quatro")
        + img("cinco", ' class="c"')
        + img("seis", ' class="c" id="i"')
        + img("sete", ' style="image-rendering: pixelated; '
                      'image-rendering: bogus; '
                      'image-rendering: auto"')
        + img("oito", ' style="image-rendering: pixelated; '
                      'background: '
                      'url(https://example.invalid/x)"')
        + "</p>",
        ".x { image-rendering: pixelated; }"
        ".y { image-rendering: pixelated !important; }"
        "img { image-rendering: pixelated; }"
        ".c { image-rendering: auto; }"
        "#i { image-rendering: crisp-edges; }")
    # Inline beats the normal rule (um); sheet
    # !important beats a normal inline (dois);
    # inline !important beats everything (três).
    # Specificity: element (quatro), class over
    # element (cinco), id over class (seis). The
    # last valid declaration wins (sete); the valid
    # declaration beside a hostile one counts
    # (oito). A winning ``auto`` rides as stated.
    assert shown(book) == [
        ("um", "auto"), ("dois", "pixelated"),
        ("três", "auto"), ("quatro", "pixelated"),
        ("cinco", "auto"), ("seis", "crisp-edges"),
        ("sete", "auto"), ("oito", "pixelated")]


def test_auto_replaces_and_restores():
    book = book_with(
        '<div class="pix"><p>'
        + img("um")
        + '<span class="auto">' + img("dois") + "</span>"
        + img("três")
        + '<span class="crisp">' + img("quatro") + "</span>"
        + img("cinco", ' style="image-rendering: inherit"')
        + img("seis", ' style="image-rendering: initial"')
        + img("sete", ' style="image-rendering: unset"')
        + "</p></div>",
        ".pix { image-rendering: pixelated; }"
        ".auto { image-rendering: auto; }"
        ".crisp { image-rendering: crisp-edges; }")
    # A stated ``auto`` (dois) is the explicit
    # reset inside the container stated
    # ``pixelated``, riding as stated, and the
    # enclosing value resumes after it (três); a
    # nearer stated value (quatro) replaces the
    # inherited one rather than stacking with it.
    # ``inherit``/``unset`` (cinco, sete) state
    # nothing, so the enclosing value is kept
    # through them, while ``initial`` (seis)
    # states the initial ``auto`` again.
    assert shown(book) == [
        ("um", "pixelated"), ("dois", "auto"),
        ("três", "pixelated"), ("quatro", "crisp-edges"),
        ("cinco", "pixelated"), ("seis", "auto"),
        ("sete", "pixelated")]


def test_composes_with_other_stated_presentation():
    book = book_with(
        '<p>a <span style="font-size-adjust: 0.5; '
        'image-rendering: pixelated">1</span> '
        'b <span style="image-rendering: pixelated; '
        'font-size-adjust: 0.5">2</span>'
        " fim.</p>",
        "")
    block = book.chapters[0].blocks[0]
    # The image scaling and the fallback ratio
    # compose either way round: each longhand
    # shows as its own fixed declaration.
    stated = frozenset(
        {"font-size-adjust:0.5",
         "image-rendering:pixelated"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", stated),
        ("EpubEmphasis", "2", stated),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="image-rendering: '
            'pixelated">'
            '<span style="font-size-adjust: 0.5">'
            "1</span></span>") in html


def test_unread_values_state_nothing():
    book = book_with(
        "<p>"
        + img("um", ' style="image-rendering: '
                    'pixelated pixelated"')
        + img("dois", ' style="image-rendering: '
                      'pixelated smooth"')
        + img("três", ' style="image-rendering: inherit"')
        + img("quatro", ' style="image-rendering: unset"')
        + img("cinco", ' style="image-rendering: revert"')
        + img("seis", ' style="image-rendering: var(--evil)"')
        + img("sete", ' style="image-rendering: calc(1)"')
        + img("oito", ' style="image-rendering: '
                      'url(https://example.invalid/x)"')
        + img("nove", " style=\"image-rendering: 'pixelated'\"")
        + img("dez", ' style="-webkit-image-rendering: '
                     'pixelated"')
        + img("onze", ' style="image-rendering: bogus"')
        + "</p>"
        '<div class="pix"><p>'
        + img("doze", ' style="image-rendering: '
                      'pixelated pixelated"')
        + img("treze", ' style="image-rendering: initial"')
        + img("catorze", ' style="image-rendering: '
                         'var(--evil)"')
        + "</p></div>",
        ".pix { image-rendering: pixelated; }")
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
    # enclosing ``pixelated`` value stands through
    # it (doze, catorze), while the ``initial``
    # between them (treze) states the initial
    # ``auto``, riding as stated.
    assert shown(book)[11:] == [
        ("doze", "pixelated"), ("treze", "auto"),
        ("catorze", "pixelated")]


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.pix { image-rendering: "
            "pixelated; }"
            "</style></head><body>"
            '<p class="pix">'
            '<img src="images/a.png" alt="um">'
            '<span style="image-rendering: auto">'
            '<img src="images/a.png" alt="dois"></span>'
            '<img src="images/a.png" alt="três" '
            'style="image-rendering: crisp-edges">'
            '<img src="images/a.png" alt="quatro" '
            'style="image-rendering: inherit">'
            "</p>"
            '<p>Sem fechar <span class="pix">'
            '<img src="images/a.png" alt="cinco">'
            "<p>Também sem"
            "</body></html>")
    data = make_book(
        [("c1", "cap1.xhtml", html)],
        manifest_extra=IMG_ITEM, files_extra=IMG_FILE)
    book = extract_epub_text(data)
    # The HTML fallback inherits the same way:
    # ``auto`` resets the enclosing ``pixelated``
    # for its image (dois), a nearer stated value
    # replaces it (três), ``inherit`` keeps it
    # (quatro), and an unclosed passage still
    # carries it (cinco).
    assert shown(book) == [
        ("um", "pixelated"), ("dois", "auto"),
        ("três", "crisp-edges"), ("quatro", "pixelated"),
        ("cinco", "pixelated")]
    # The reader page emits the one fixed
    # declaration on the image it already renders.
    node = Node(name="illustrated-shelf")
    record = node.add_work(
        data, Identity.generate(), title="Livro Ilustrado",
        format="epub", license="Public domain")
    page = Reader(node).read_page(record.work_id).decode()
    assert ('style="max-width:100%;'
            'image-rendering: pixelated"') in page
    assert ('style="max-width:100%;'
            'image-rendering: auto"') in page
    assert "example.invalid" not in page
    # The reader re-checks the value: a hand-built
    # run or image can only ever produce the
    # canonical declaration, several stated values
    # get the first usable one in sorted order,
    # and a keyword beside another, a keyword
    # twice, and a hostile kind are never emitted,
    # while each allowlisted value — ``auto``
    # included — is emitted as stated, lowercase
    # however it was cased or padded.
    assert _emphasized_html(
        "x", frozenset(
            {"image-rendering:pixelated",
             "evil"})) == (
        '<span style="image-rendering: '
        'pixelated">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"image-rendering: PIXELATED "})) == (
        '<span style="image-rendering: '
        'pixelated">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"image-rendering:pixelated",
             "image-rendering:auto"})) == (
        '<span style="image-rendering: '
        'auto">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"image-rendering:pixelated pixelated"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"image-rendering:pixelated smooth"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"image-rendering:pixelated;}</style>"
             "<script>alert(1)</script>"})) == "x"
    # ``auto`` is the initial value and rides as
    # stated, so a forged ``auto`` or ``initial``
    # marker emits it; ``inherit``/``unset`` state
    # nothing and emit nothing.
    assert _emphasized_html(
        "x", frozenset(
            {"image-rendering:auto"})) == (
        '<span style="image-rendering: auto">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"image-rendering:initial"})) == (
        '<span style="image-rendering: auto">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"image-rendering:inherit"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"image-rendering:unset"})) == "x"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # The same re-check guards the image itself,
    # however it was built or mutated.
    assert _image_style(EpubImage(
        0, "a.png", image_rendering="pixelated")) == (
        ' style="max-width:100%;'
        'image-rendering: pixelated"')
    assert EpubImage(
        0, "a.png",
        image_rendering="bogus").image_rendering == ""
    forged = EpubImage(0, "a.png")
    forged.image_rendering = (
        "pixelated;}</style><script>alert(1)</script>")
    assert _image_style(forged) == ' style="max-width:100%"'
    # The image scaling, the bidirectional
    # ordering, the automatic spacing, the
    # punctuation trimming, and the fallback
    # ratio compose: each longhand shows as its
    # own fixed declaration.
    assert _emphasized_html(
        "x", frozenset({"font-size-adjust:0.5",
                        "text-spacing-trim:trim-all",
                        "text-autospace:no-autospace",
                        "unicode-bidi:isolate",
                        "image-rendering:pixelated"})) == (
        '<span style="image-rendering: pixelated">'
        '<span style="unicode-bidi: isolate">'
        '<span style="text-autospace: no-autospace">'
        '<span style="text-spacing-trim: trim-all">'
        '<span style="font-size-adjust: 0.5">'
        "x</span></span></span></span></span>")
