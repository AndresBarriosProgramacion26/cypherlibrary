"""EPUB CSS object-position: where
inside its box the browser places the
book's images, flattened to whatever
the reader's browser chooses. The
reader now reads ``object-position``
from inline styles and the chapter's
stylesheets under the same cascade as
the other stated presentation,
reduced to one canonical
``object-position:<value>`` entry —
one or two tokens, each
``left``/``center``/``right``/
``top``/``bottom`` or a percentage
from ``0%`` to ``100%`` with bounded
decimals, lowercase however the book
cased it, a keyword pair written
horizontal first however the book
ordered it (``top left`` read as
``left top``), a single token carried
as stated (``left`` alone, as CSS
reads it, placing the image at the
left and centred vertically, and
``center`` as stated), and a
percentage pair keeping its stated
order, the first across and the
second down — carried on the run
inside the element stating it — the
property does not inherit, so, as
with ``float``, the carried value
rides only inside that element — and
stamped on each image inside the
passage, the image's own stated value
winning, and shown as the one fixed
``object-position`` declaration it
names, on the run and on the
``<img>`` the reader already renders;
``50% 50%`` is the initial value and
rides as stated — a stated
``initial`` stating that same
``50% 50%`` again — so an image
stated back to it inside a container
stated ``left top`` keeps its own
placing; ``inherit``/``unset`` state
nothing and keep the enclosing value,
lengths, the three- and four-token
offset forms, a keyword twice or
beside its opposite on the same axis,
and a hostile value state nothing
while the images beside it still
show, and no CSS text reaches the
page. The value only governs where
the browser places images the reader
already renders inside their box — it
matters when ``object-fit`` crops or
letterboxes, and no image is invented
or cropped by the reader — so at an
image's natural size, where the box
follows the image's own size and
shape, and in a browser without
support for the property, it may
change nothing shown, and no
shorthand is read as resetting it."""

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
    return [(image.alt, image.object_position)
            for image in book.images]


def test_inline_values():
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter(
            "Capítulo",
            "<p>Um "
            + img("um",
                  ' style="object-position: left top"')
            + img("dois",
                  ' style="object-position: TOP LEFT"')
            + img("três",
                  ' style="object-position: 25% 75%"')
            + img("quatro",
                  ' style="object-position: '
                  '025.50% .5%"')
            + img("cinco",
                  ' style="object-position: left"')
            + img("seis",
                  ' style="object-position: center"')
            + img("sete",
                  ' style="object-position: 50% 50%"')
            + img("oito",
                  ' style="object-position: INITIAL"')
            + img("nove")
            + ' <span style="object-position: '
              'top right">dez</span> fim.</p>',
        ))],
        manifest_extra=IMG_ITEM, files_extra=IMG_FILE))
    # Each placing is kept in canonical form,
    # lowercase however the book cased it: a
    # keyword pair written horizontal first
    # however the book ordered it (dois), a
    # percentage pair keeping its stated order
    # with its decimals canonicalized (três,
    # quatro), a single token carried as
    # stated (cinco, seis). ``50% 50%`` rides
    # as stated: it is the initial value, and
    # a stated ``initial`` states that same
    # ``50% 50%`` again, so both images carry
    # it; an image stating nothing carries
    # nothing.
    assert shown(book) == [
        ("um", "left top"), ("dois", "left top"),
        ("três", "25% 75%"), ("quatro", "25.5% 0.5%"),
        ("cinco", "left"), ("seis", "center"),
        ("sete", "50% 50%"), ("oito", "50% 50%"),
        ("nove", "")]
    blocks = book.chapters[0].blocks
    assert ("EpubEmphasis", "dez",
            frozenset({"object-position:right top"})
            ) in shapes(blocks[-1])
    html = _segments_html(blocks[-1].segments)
    assert ('<span style="object-position: '
            'right top">dez</span>') in html


def test_stylesheet_container_links_cells_and_lists():
    book = book_with(
        '<div class="lt"><p>' + img("container") + "</p></div>"
        '<p><a class="lt" href="cap1.xhtml">'
        + img("link") + "</a></p>"
        '<figure class="lt">' + img("figura")
        + "<figcaption>Legenda.</figcaption></figure>"
        '<table class="rb"><tr class="lt">'
        "<td>" + img("célula") + "</td>"
        '<td><span class="reset">' + img("reset")
        + "</span></td></tr></table>"
        '<ul><li class="pct">' + img("item") + "</li></ul>"
        "<p>" + img("própria", ' class="rb"') + "</p>"
        '<details><summary class="lt">' + img("resumo")
        + "Etiqueta</summary><p>Texto.</p></details>"
        '<p><svg class="lt" '
        'xmlns="http://www.w3.org/2000/svg" '
        'viewBox="0 0 10 10">'
        '<rect width="10" height="10"/></svg></p>'
        '<p><svg class="rb" '
        'xmlns="http://www.w3.org/2000/svg" '
        'viewBox="0 0 10 10">'
        '<image href="images/a.png" width="10" '
        'height="10"/></svg></p>',
        ".lt { object-position: top left; }"
        ".rb { object-position: right bottom; }"
        ".reset { object-position: 50% 50%; }"
        ".pct { object-position: 25% 75%; }")
    # Stated on the container, link, figure, row,
    # list item, or summary label around an image,
    # the value rides the passage and is stamped
    # on the image inside; a nearer statement in a
    # cell wins, ``50% 50%`` resetting the row's
    # value as stated; a value stated on the image
    # itself by class is its own; and an inline
    # drawing, or the raster a cover shape wraps,
    # shows with the value stated on the ``<svg>``
    # around it. The stylesheet's ``top left`` is
    # canonicalized horizontal first.
    assert shown(book) == [
        ("container", "left top"), ("link", "left top"),
        ("figura", "left top"), ("célula", "left top"),
        ("reset", "50% 50%"), ("item", "25% 75%"),
        ("própria", "right bottom"),
        ("resumo", "left top"),
        ("", "left top"), ("", "right bottom")]


def test_cascade_specificity_and_important():
    book = book_with(
        "<p>"
        + img("um", ' class="x" '
                    'style="object-position: 50% 50%"')
        + img("dois",
              ' class="y" '
              'style="object-position: 50% 50%"')
        + img("três", ' class="y" '
                      'style="object-position: '
                      '50% 50% !important"')
        + img("quatro")
        + img("cinco", ' class="c"')
        + img("seis", ' class="c" id="i"')
        + img("sete", ' style="object-position: '
                      'left top; '
                      'object-position: bogus; '
                      'object-position: 50% 50%"')
        + img("oito", ' style="object-position: '
                      'left top; '
                      'background: '
                      'url(https://example.invalid/x)"')
        + "</p>",
        ".x { object-position: left top; }"
        ".y { object-position: left top !important; }"
        "img { object-position: left top; }"
        ".c { object-position: 50% 50%; }"
        "#i { object-position: right bottom; }")
    # Inline beats the normal rule (um); sheet
    # !important beats a normal inline (dois);
    # inline !important beats everything (três).
    # Specificity: element (quatro), class over
    # element (cinco), id over class (seis). The
    # last valid declaration wins (sete); the valid
    # declaration beside a hostile one counts
    # (oito). A winning ``50% 50%`` rides as
    # stated.
    assert shown(book) == [
        ("um", "50% 50%"), ("dois", "left top"),
        ("três", "50% 50%"), ("quatro", "left top"),
        ("cinco", "50% 50%"),
        ("seis", "right bottom"),
        ("sete", "50% 50%"), ("oito", "left top")]


def test_initial_replaces_and_restores():
    book = book_with(
        '<div class="lt"><p>'
        + img("um")
        + '<span class="reset">' + img("dois") + "</span>"
        + img("três")
        + '<span class="rb">' + img("quatro") + "</span>"
        + img("cinco",
              ' style="object-position: inherit"')
        + img("seis",
              ' style="object-position: initial"')
        + img("sete",
              ' style="object-position: unset"')
        + "</p></div>",
        ".lt { object-position: left top; }"
        ".reset { object-position: 50% 50%; }"
        ".rb { object-position: right bottom; }")
    # A stated ``50% 50%`` (dois) is the explicit
    # reset inside the container stated
    # ``left top``, riding as stated, and the
    # enclosing value resumes after it (três); a
    # nearer stated value (quatro) replaces the
    # carried one rather than stacking with it.
    # ``inherit``/``unset`` (cinco, sete) state
    # nothing, so the enclosing value is kept
    # through them, while ``initial`` (seis)
    # states the initial ``50% 50%`` again.
    assert shown(book) == [
        ("um", "left top"), ("dois", "50% 50%"),
        ("três", "left top"),
        ("quatro", "right bottom"),
        ("cinco", "left top"), ("seis", "50% 50%"),
        ("sete", "left top")]


def test_composes_with_other_stated_presentation():
    book = book_with(
        '<p>a <span style="image-rendering: pixelated; '
        'object-fit: cover; '
        'object-position: left top">1</span> '
        'b <span style="object-position: left top; '
        'object-fit: cover; '
        'image-rendering: pixelated">2</span>'
        " fim.</p>",
        "")
    block = book.chapters[0].blocks[0]
    # The image placing, the image fitting, and
    # the image scaling compose either way
    # round: each longhand shows as its own
    # fixed declaration.
    stated = frozenset(
        {"image-rendering:pixelated",
         "object-fit:cover",
         "object-position:left top"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", stated),
        ("EpubEmphasis", "2", stated),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="object-position: '
            'left top">'
            '<span style="object-fit: '
            'cover">'
            '<span style="image-rendering: '
            'pixelated">'
            "1</span></span></span>") in html


def test_unread_values_state_nothing():
    book = book_with(
        "<p>"
        + img("um", ' style="object-position: 10px"')
        + img("dois", ' style="object-position: '
                      'right 10px bottom"')
        + img("três", ' style="object-position: '
                      'left right"')
        + img("quatro", ' style="object-position: '
                        'top bottom"')
        + img("cinco", ' style="object-position: '
                       'left left"')
        + img("seis", ' style="object-position: '
                      'inherit"')
        + img("sete", ' style="object-position: '
                      'unset"')
        + img("oito", ' style="object-position: '
                      'revert"')
        + img("nove", ' style="object-position: '
                      'var(--evil)"')
        + img("dez", ' style="object-position: '
                     'calc(25%)"')
        + img("onze", ' style="object-position: '
                      'url(https://example.invalid/x)"')
        + img("doze",
              " style=\"object-position: 'left top'\"")
        + img("treze", ' style="-webkit-object-'
                       'position: left top"')
        + img("catorze", ' style="object-position: '
                         '101%"')
        + img("quinze", ' style="object-position: '
                        '25% left"')
        + img("dezesseis",
              ' style="object-position: top 25%"')
        + "</p>"
        '<div class="lt"><p>'
        + img("dezessete", ' style="object-position: '
                           '10px"')
        + img("dezoito", ' style="object-position: '
                         'initial"')
        + img("dezenove", ' style="object-position: '
                          'var(--evil)"')
        + "</p></div>",
        ".lt { object-position: left top; }")
    # A length, the offset form, a keyword beside
    # its opposite or twice, inherit/unset/revert,
    # a quoted or functional value, a
    # vendor-prefixed spelling, a percentage past
    # ``100%``, and a percentage on the same axis
    # as the keyword beside it state nothing
    # (um-dezesseis carry no value, and still
    # show).
    assert shown(book)[:16] == [
        (alt, "") for alt in (
            "um", "dois", "três", "quatro", "cinco",
            "seis", "sete", "oito", "nove", "dez",
            "onze", "doze", "treze", "catorze",
            "quinze", "dezesseis")]
    # An unread value states nothing at all: the
    # enclosing ``left top`` value stands through
    # it (dezessete, dezenove), while the
    # ``initial`` between them (dezoito) states
    # the initial ``50% 50%``, riding as stated.
    assert shown(book)[16:] == [
        ("dezessete", "left top"),
        ("dezoito", "50% 50%"),
        ("dezenove", "left top")]


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.lt { object-position: "
            "left top; }"
            "</style></head><body>"
            '<p class="lt">'
            '<img src="images/a.png" alt="um">'
            '<span style="object-position: 50% 50%">'
            '<img src="images/a.png" alt="dois"></span>'
            '<img src="images/a.png" alt="três" '
            'style="object-position: right bottom">'
            '<img src="images/a.png" alt="quatro" '
            'style="object-position: inherit">'
            "</p>"
            '<p>Sem fechar <span class="lt">'
            '<img src="images/a.png" alt="cinco">'
            "<p>Também sem"
            "</body></html>")
    data = make_book(
        [("c1", "cap1.xhtml", html)],
        manifest_extra=IMG_ITEM, files_extra=IMG_FILE)
    book = extract_epub_text(data)
    # The HTML fallback carries the same way:
    # ``50% 50%`` resets the enclosing
    # ``left top`` for its image (dois), a nearer
    # stated value replaces it (três),
    # ``inherit`` keeps it (quatro), and an
    # unclosed passage still carries it (cinco).
    assert shown(book) == [
        ("um", "left top"), ("dois", "50% 50%"),
        ("três", "right bottom"),
        ("quatro", "left top"),
        ("cinco", "left top")]
    # The reader page emits the one fixed
    # declaration on the image it already renders.
    node = Node(name="illustrated-shelf")
    record = node.add_work(
        data, Identity.generate(), title="Livro Ilustrado",
        format="epub", license="Public domain")
    page = Reader(node).read_page(record.work_id).decode()
    assert ('style="max-width:100%;'
            'object-position: left top"') in page
    assert ('style="max-width:100%;'
            'object-position: 50% 50%"') in page
    assert "example.invalid" not in page
    # The reader re-checks the value: a hand-built
    # run or image can only ever produce the
    # canonical declaration, several stated values
    # get the first usable one in sorted order,
    # and a length, an offset form, a keyword
    # beside its opposite, and a hostile kind are
    # never emitted, while each canonical placing
    # is emitted as stated, lowercase and
    # horizontal first however it was cased,
    # ordered, or padded.
    assert _emphasized_html(
        "x", frozenset(
            {"object-position:left top",
             "evil"})) == (
        '<span style="object-position: '
        'left top">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"object-position: TOP LEFT "})) == (
        '<span style="object-position: '
        'left top">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"object-position:left top",
             "object-position:25% 75%"})) == (
        '<span style="object-position: '
        '25% 75%">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"object-position:10px"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"object-position:right 10px bottom"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"object-position:left right"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"object-position:left top;}</style>"
             "<script>alert(1)</script>"})) == "x"
    # ``50% 50%`` is the initial value and rides
    # as stated, so a forged ``50% 50%`` or
    # ``initial`` marker emits it;
    # ``inherit``/``unset`` state nothing and
    # emit nothing.
    assert _emphasized_html(
        "x", frozenset(
            {"object-position:50% 50%"})) == (
        '<span style="object-position: '
        '50% 50%">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"object-position:initial"})) == (
        '<span style="object-position: '
        '50% 50%">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"object-position:inherit"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"object-position:unset"})) == "x"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # The same re-check guards the image itself,
    # however it was built or mutated, and the
    # placing composes with the fitting and the
    # scaling on the one ``style`` attribute.
    assert _image_style(EpubImage(
        0, "a.png", object_position="left top")) == (
        ' style="max-width:100%;'
        'object-position: left top"')
    assert _image_style(EpubImage(
        0, "a.png", image_rendering="pixelated",
        object_fit="cover",
        object_position="left top")) == (
        ' style="max-width:100%;'
        'image-rendering: pixelated;'
        'object-fit: cover;'
        'object-position: left top"')
    assert EpubImage(
        0, "a.png",
        object_position="bogus").object_position == ""
    forged = EpubImage(0, "a.png")
    forged.object_position = (
        "left top;}</style><script>alert(1)</script>")
    assert _image_style(forged) == ' style="max-width:100%"'
    # The image placing, the image fitting, the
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
                        "object-position:left top"})) == (
        '<span style="object-position: left top">'
        '<span style="object-fit: cover">'
        '<span style="image-rendering: pixelated">'
        '<span style="unicode-bidi: isolate">'
        '<span style="text-autospace: no-autospace">'
        '<span style="text-spacing-trim: trim-all">'
        '<span style="font-size-adjust: 0.5">'
        "x</span></span></span></span></span>"
        "</span></span>")
