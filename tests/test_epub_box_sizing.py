"""EPUB CSS box-sizing: whether a stated
width or height covers the content
alone or the padding and border too,
flattened to the reader browser's own
counting. The reader now reads
``box-sizing`` from inline styles and
the chapter's stylesheets under the
same cascade as the other stated
presentation, reduced to one
allowlisted ``box-sizing:<value>``
entry (only ``content-box`` and
``border-box``, lowercase however the
book cased them) carried on the run
inside the element stating it — the
property does not inherit, so, as with
``float``, the carried value rides
only inside that element — and stamped
on each image inside the passage, the
image's own stated value winning, and
shown as the one fixed ``box-sizing``
declaration it names, on the run and
on the ``<img>`` the reader already
renders; ``content-box`` is the
initial value and rides as stated — a
stated ``initial`` stating that same
``content-box`` again — so a passage
or image stated back to
``content-box`` inside a container
stated ``border-box`` (the
universal-selector reset many books
state for every box) keeps its own
sizing; ``inherit``/``unset`` state
nothing and keep the enclosing value,
a keyword beside another, a keyword
twice, ``revert``, quoted or
functional values, vendor-prefixed
spellings, and a hostile value state
nothing while the images beside it
still show, and no CSS text reaches
the page. The value only governs how
a stated width or height is counted
for boxes the reader already renders
with width, border, or padding — no
box, width, border, or padding is
invented by the reader, and the
container box itself is not recreated
— so where a box states no width or
height, or has no padding or border
to count, and in a browser without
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
    return [(image.alt, image.box_sizing)
            for image in book.images]


def test_inline_values():
    book = extract_epub_text(make_book(
        [("c1", "cap1.xhtml", chapter(
            "Capítulo",
            "<p>Um "
            + img("um", ' style="box-sizing: border-box"')
            + img("dois", ' style="box-sizing: CONTENT-BOX"')
            + img("três", ' style="box-sizing: initial"')
            + img("quatro", ' style="box-sizing: INITIAL"')
            + img("cinco")
            + ' <span style="box-sizing: border-box">'
              "seis</span> fim.</p>",
        ))],
        manifest_extra=IMG_ITEM, files_extra=IMG_FILE))
    # Each stated sizing is kept as that one
    # allowlisted keyword, lowercase however
    # the book cased it. ``content-box``
    # rides as stated: it is the initial
    # value, and a stated ``initial`` states
    # that same ``content-box`` again, so
    # both images carry it; an image stating
    # nothing carries nothing.
    assert shown(book) == [
        ("um", "border-box"), ("dois", "content-box"),
        ("três", "content-box"), ("quatro", "content-box"),
        ("cinco", "")]
    blocks = book.chapters[0].blocks
    assert ("EpubEmphasis", "seis",
            frozenset({"box-sizing:border-box"})
            ) in shapes(blocks[-1])
    html = _segments_html(blocks[-1].segments)
    assert ('<span style="box-sizing: '
            'border-box">seis</span>') in html


def test_stylesheet_container_links_cells_and_lists():
    book = book_with(
        '<div class="wide"><p>' + img("container") + "</p></div>"
        '<p><a class="wide" href="cap1.xhtml">'
        + img("link") + "</a></p>"
        '<figure class="wide">' + img("figura")
        + "<figcaption>Legenda.</figcaption></figure>"
        '<table class="plain"><tr class="wide">'
        "<td>" + img("célula") + "</td>"
        '<td><span class="plain">' + img("reset")
        + "</span></td></tr></table>"
        '<ul><li class="wide">' + img("item") + "</li></ul>"
        "<p>" + img("própria", ' class="wide"') + "</p>"
        '<details><summary class="wide">' + img("resumo")
        + "Etiqueta</summary><p>Texto.</p></details>"
        '<p><svg class="wide" '
        'xmlns="http://www.w3.org/2000/svg" '
        'viewBox="0 0 10 10">'
        '<rect width="10" height="10"/></svg></p>'
        '<p><svg class="plain" '
        'xmlns="http://www.w3.org/2000/svg" '
        'viewBox="0 0 10 10">'
        '<image href="images/a.png" width="10" '
        'height="10"/></svg></p>',
        ".wide { box-sizing: border-box; }"
        ".plain { box-sizing: content-box; }")
    # Stated on the container, link, figure, row,
    # list item, or summary label around an image,
    # the value rides the passage and is stamped
    # on the image inside; a nearer statement in a
    # cell wins, ``content-box`` resetting the
    # row's value as stated; a value stated on the
    # image itself by class is its own; and an
    # inline drawing, or the raster a cover shape
    # wraps, shows with the value stated on the
    # ``<svg>`` around it.
    assert shown(book) == [
        ("container", "border-box"), ("link", "border-box"),
        ("figura", "border-box"), ("célula", "border-box"),
        ("reset", "content-box"), ("item", "border-box"),
        ("própria", "border-box"), ("resumo", "border-box"),
        ("", "border-box"), ("", "content-box")]
    # The universal-selector reset many books
    # state for every box is read the same way:
    # it reaches the image itself, and a nearer
    # class statement on a passage still wins
    # for the words inside it.
    book = book_with(
        '<p><span class="plain">palavra</span> '
        + img("tudo") + "</p>",
        "* { box-sizing: border-box; }"
        ".plain { box-sizing: content-box; }")
    assert shown(book) == [("tudo", "border-box")]
    assert ("EpubEmphasis", "palavra",
            frozenset({"box-sizing:content-box"})
            ) in [shape
                  for block in book.chapters[0].blocks
                  if hasattr(block, "segments")
                  for shape in shapes(block)]


def test_cascade_specificity_and_important():
    book = book_with(
        "<p>"
        + img("um", ' class="x" style="box-sizing: content-box"')
        + img("dois",
              ' class="y" style="box-sizing: content-box"')
        + img("três", ' class="y" style="box-sizing: '
                      'content-box !important"')
        + img("quatro")
        + img("cinco", ' class="c"')
        + img("seis", ' class="c" id="i"')
        + img("sete", ' style="box-sizing: border-box; '
                      'box-sizing: bogus; '
                      'box-sizing: content-box"')
        + img("oito", ' style="box-sizing: border-box; '
                      'background: '
                      'url(https://example.invalid/x)"')
        + "</p>",
        ".x { box-sizing: border-box; }"
        ".y { box-sizing: border-box !important; }"
        "img { box-sizing: content-box; }"
        ".c { box-sizing: border-box; }"
        "#i { box-sizing: content-box; }")
    # Inline beats the normal rule (um); sheet
    # !important beats a normal inline (dois);
    # inline !important beats everything (três).
    # Specificity: element (quatro), class over
    # element (cinco), id over class (seis). The
    # last valid declaration wins (sete); the valid
    # declaration beside a hostile one counts
    # (oito). A winning ``content-box`` rides as
    # stated.
    assert shown(book) == [
        ("um", "content-box"), ("dois", "border-box"),
        ("três", "content-box"), ("quatro", "content-box"),
        ("cinco", "border-box"), ("seis", "content-box"),
        ("sete", "content-box"), ("oito", "border-box")]


def test_content_box_replaces_and_restores():
    book = book_with(
        '<div class="wide"><p>'
        + img("um")
        + '<span class="plain">' + img("dois") + "</span>"
        + img("três")
        + '<span class="plain"><span class="wide">'
        + img("quatro") + "</span></span>"
        + img("cinco", ' style="box-sizing: inherit"')
        + img("seis", ' style="box-sizing: initial"')
        + img("sete", ' style="box-sizing: unset"')
        + "</p></div>",
        ".wide { box-sizing: border-box; }"
        ".plain { box-sizing: content-box; }")
    # A stated ``content-box`` (dois) is the
    # explicit reset inside the container
    # stated ``border-box``, riding as stated,
    # and the enclosing value resumes after it
    # (três); a nearer stated value (quatro)
    # replaces the carried one rather than
    # stacking with it. ``inherit``/``unset``
    # (cinco, sete) state nothing, so the
    # enclosing value is kept through them,
    # while ``initial`` (seis) states the
    # initial ``content-box`` again.
    assert shown(book) == [
        ("um", "border-box"), ("dois", "content-box"),
        ("três", "border-box"), ("quatro", "border-box"),
        ("cinco", "border-box"), ("seis", "content-box"),
        ("sete", "border-box")]


def test_composes_with_other_stated_presentation():
    book = book_with(
        '<p>a <span style="object-fit: cover; '
        'aspect-ratio: 4/3; '
        'box-sizing: border-box">1</span> '
        'b <span style="box-sizing: border-box; '
        'aspect-ratio: 4/3; '
        'object-fit: cover">2</span>'
        " fim.</p>",
        "")
    block = book.chapters[0].blocks[0]
    # The sizing, the shape, and the fitting
    # compose either way round: each longhand
    # shows as its own fixed declaration.
    stated = frozenset(
        {"object-fit:cover",
         "aspect-ratio:4 / 3",
         "box-sizing:border-box"})
    assert [shape for shape in shapes(block)
            if shape[0] == "EpubEmphasis"] == [
        ("EpubEmphasis", "1", stated),
        ("EpubEmphasis", "2", stated),
    ]
    html = _segments_html(block.segments)
    assert ('<span style="box-sizing: '
            'border-box">'
            '<span style="aspect-ratio: '
            '4 / 3">'
            '<span style="object-fit: '
            'cover">'
            "1</span></span></span>") in html


def test_unread_values_state_nothing():
    book = book_with(
        "<p>"
        + img("um", ' style="box-sizing: inherit"')
        + img("dois", ' style="box-sizing: unset"')
        + img("três", ' style="box-sizing: revert"')
        + img("quatro",
              ' style="box-sizing: var(--evil)"')
        + img("cinco",
              ' style="box-sizing: calc(border-box)"')
        + img("seis", ' style="box-sizing: '
                      'url(https://example.invalid/x)"')
        + img("sete",
              " style=\"box-sizing: 'border-box'\"")
        + img("oito", ' style="-webkit-box-sizing: '
                     'border-box"')
        + img("nove", ' style="-moz-box-sizing: '
                     'border-box"')
        + img("dez", ' style="box-sizing: padding-box"')
        + img("onze",
              ' style="box-sizing: border-box border-box"')
        + img("doze",
              ' style="box-sizing: border-box content-box"')
        + img("treze", ' style="box-sizing: bogus"')
        + img("catorze", ' style="box-sizing:"')
        + "</p>"
        '<div class="wide"><p>'
        + img("quinze", ' style="box-sizing: var(--evil)"')
        + img("dezesseis",
              ' style="box-sizing: initial"')
        + img("dezessete",
              ' style="box-sizing: inherit"')
        + "</p></div>",
        ".wide { box-sizing: border-box; }")
    # inherit/unset/revert, a quoted or
    # functional value, a vendor-prefixed
    # spelling, the unread ``padding-box``, a
    # keyword beside another or stated twice,
    # an unknown keyword, and an empty value
    # state nothing (um-catorze carry no
    # value, and still show).
    assert shown(book)[:14] == [
        (alt, "") for alt in (
            "um", "dois", "três", "quatro", "cinco",
            "seis", "sete", "oito", "nove", "dez",
            "onze", "doze", "treze", "catorze")]
    # An unread value states nothing at all: the
    # enclosing ``border-box`` value stands
    # through it (quinze, dezessete), while the
    # ``initial`` between them (dezesseis)
    # states the initial ``content-box``,
    # riding as stated.
    assert shown(book)[14:] == [
        ("quinze", "border-box"),
        ("dezesseis", "content-box"),
        ("dezessete", "border-box")]


def test_html_fallback_and_reader_recheck():
    html = ("<html><head><title>Capítulo</title>"
            "<style>.wide { box-sizing: "
            "border-box; }"
            "</style></head><body>"
            '<p class="wide">'
            '<img src="images/a.png" alt="um">'
            '<span style="box-sizing: content-box">'
            '<img src="images/a.png" alt="dois"></span>'
            '<img src="images/a.png" alt="três" '
            'style="box-sizing: border-box">'
            '<img src="images/a.png" alt="quatro" '
            'style="box-sizing: inherit">'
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
    # ``content-box`` resets the enclosing
    # ``border-box`` for its image (dois), a
    # nearer stated value replaces it (três),
    # ``inherit`` keeps it (quatro), and an
    # unclosed passage still carries it (cinco).
    assert shown(book) == [
        ("um", "border-box"), ("dois", "content-box"),
        ("três", "border-box"), ("quatro", "border-box"),
        ("cinco", "border-box")]
    # The reader page emits the one fixed
    # declaration on the image it already renders.
    node = Node(name="illustrated-shelf")
    record = node.add_work(
        data, Identity.generate(), title="Livro Ilustrado",
        format="epub", license="Public domain")
    page = Reader(node).read_page(record.work_id).decode()
    assert ('style="max-width:100%;'
            'box-sizing: border-box"') in page
    assert ('style="max-width:100%;'
            'box-sizing: content-box"') in page
    assert "example.invalid" not in page
    # The reader re-checks the value: a hand-built
    # run or image can only ever produce the
    # allowlisted declaration, several stated
    # values get the first usable one in sorted
    # order, and a keyword beside another, a
    # keyword twice, and a hostile kind are
    # never emitted, while each allowlisted
    # value — ``content-box`` included — is
    # emitted as stated, lowercase however it
    # was cased or padded.
    assert _emphasized_html(
        "x", frozenset(
            {"box-sizing:border-box",
             "evil"})) == (
        '<span style="box-sizing: '
        'border-box">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"box-sizing: BORDER-BOX "})) == (
        '<span style="box-sizing: '
        'border-box">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"box-sizing:content-box",
             "box-sizing:border-box"})) == (
        '<span style="box-sizing: '
        'border-box">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"box-sizing:border-box border-box"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"box-sizing:border-box content-box"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"box-sizing:border-box;}</style>"
             "<script>alert(1)</script>"})) == "x"
    # ``content-box`` is the initial value and
    # rides as stated, so a forged
    # ``content-box`` or ``initial`` marker
    # emits it; ``inherit``/``unset`` state
    # nothing and emit nothing.
    assert _emphasized_html(
        "x", frozenset(
            {"box-sizing:content-box"})) == (
        '<span style="box-sizing: content-box">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"box-sizing:initial"})) == (
        '<span style="box-sizing: content-box">x</span>')
    assert _emphasized_html(
        "x", frozenset(
            {"box-sizing:inherit"})) == "x"
    assert _emphasized_html(
        "x", frozenset(
            {"box-sizing:unset"})) == "x"
    assert _emphasized_html("x", frozenset({"evil"})) == "x"
    # The same re-check guards the image itself,
    # however it was built or mutated, and the
    # sizing composes with the scaling, the
    # fitting, the placing, the shape, and the
    # orientation handling on the one ``style``
    # attribute.
    assert _image_style(EpubImage(
        0, "a.png", box_sizing="border-box")) == (
        ' style="max-width:100%;'
        'box-sizing: border-box"')
    assert _image_style(EpubImage(
        0, "a.png", image_rendering="pixelated",
        object_fit="cover",
        object_position="left top",
        aspect_ratio="auto 4 / 3",
        image_orientation="none",
        box_sizing="border-box")) == (
        ' style="max-width:100%;'
        'image-rendering: pixelated;'
        'object-fit: cover;'
        'object-position: left top;'
        'aspect-ratio: auto 4 / 3;'
        'image-orientation: none;'
        'box-sizing: border-box"')
    assert EpubImage(
        0, "a.png",
        box_sizing="bogus").box_sizing == ""
    forged = EpubImage(0, "a.png")
    forged.box_sizing = (
        "border-box;}</style><script>alert(1)</script>")
    assert _image_style(forged) == ' style="max-width:100%"'
    # The sizing, the orientation handling, the
    # shape, the placing, the fitting, and the
    # image scaling compose: each longhand
    # shows as its own fixed declaration.
    assert _emphasized_html(
        "x", frozenset({"image-rendering:pixelated",
                        "object-fit:cover",
                        "object-position:left top",
                        "aspect-ratio:4 / 3",
                        "image-orientation:none",
                        "box-sizing:border-box"})) == (
        '<span style="box-sizing: border-box">'
        '<span style="image-orientation: none">'
        '<span style="aspect-ratio: 4 / 3">'
        '<span style="object-position: left top">'
        '<span style="object-fit: cover">'
        '<span style="image-rendering: pixelated">'
        "x</span></span></span></span></span></span>")
