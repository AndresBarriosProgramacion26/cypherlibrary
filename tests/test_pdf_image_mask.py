"""PDF image masks in the reader: stencils painted, not dropped.

A scanned page is often stored as a one-bit image mask painted
with the current colour, and such pages used to open as nothing.
Now a painted stencil is served as black where it paints and
transparent where it does not (the fill colour is not
recovered), an explicit /Mask stencil on a picture becomes its
alpha, and a header claiming a stencil it cannot be — eight
bits, a colour space, a JPEG — is not listed.
"""

import zlib

from cypherlibrary import extract_pdf_image, extract_pdf_text
from test_pdf_ccitt import GROUP4, PATTERN
from test_pdf_images import book, image_obj, png_pixels


def stencil_obj(width, height, stream, extra=b"", filter_name=None):
    dictionary = (
        b"<< /Type /XObject /Subtype /Image /Width %d /Height %d "
        b"/ImageMask true /Length %d %s %s >>"
        % (width, height, len(stream),
           b"/Filter /" + filter_name if filter_name else b"", extra))
    return dictionary, stream


def served(pdf, index=0):
    result = extract_pdf_image(pdf, index)
    assert result is not None
    data, media_type = result
    assert media_type == "image/png"
    return png_pixels(data)


def test_painted_stencil_is_black_on_transparency():
    # Default /Decode [0 1]: zero bits paint, one bits do not.
    pdf = book(
        [(b"q /Scan Do Q", {b"Scan": 30})],
        extra={30: stencil_obj(8, 2, bytes((0b10101010, 0b00001111)))})
    text = extract_pdf_text(pdf)
    assert [(i.width, i.height) for i in text.images] == [(8, 2)]
    width, height, color_type, rows = served(pdf)
    assert (width, height, color_type) == (8, 2, 4)  # gray + alpha
    assert rows == [
        bytes((0, 0, 0, 255, 0, 0, 0, 255,
               0, 0, 0, 255, 0, 0, 0, 255)),
        bytes((0, 255, 0, 255, 0, 255, 0, 255,
               0, 0, 0, 0, 0, 0, 0, 0)),
    ]


def test_decode_range_reverses_the_stencil():
    pdf = book(
        [(b"q /Scan Do Q", {b"Scan": 30})],
        extra={30: stencil_obj(4, 1, bytes((0b10100000,)),
                               extra=b"/Decode [1 0]")})
    _, _, _, rows = served(pdf)
    assert rows == [bytes((0, 255, 0, 0, 0, 255, 0, 0))]


def test_flate_and_inline_stencils():
    pdf = book(
        [(b"q /Scan Do Q", {b"Scan": 30})],
        extra={30: stencil_obj(4, 1, zlib.compress(bytes((0b01010000,))),
                               filter_name=b"FlateDecode")})
    _, _, _, rows = served(pdf)
    assert rows == [bytes((0, 255, 0, 0, 0, 255, 0, 0))]

    # An inline stencil states no colour space and may omit the
    # bits per component: one bit is what a stencil is.
    content = b"q BI /W 4 /H 1 /IM true ID " + bytes((0b01010000,)) \
        + b" EI Q"
    pdf = book([(content, {})])
    _, _, color_type, rows = served(pdf)
    assert color_type == 4
    assert rows == [bytes((0, 255, 0, 0, 0, 255, 0, 0))]


def test_ccitt_stencil_scanned_page():
    pdf = book(
        [(b"q /Scan Do Q", {b"Scan": 30})],
        extra={30: stencil_obj(
            16, 8, GROUP4,
            extra=b"/DecodeParms << /K -1 /Columns 16 >>",
            filter_name=b"CCITTFaxDecode")})
    _, _, color_type, rows = served(pdf)
    assert color_type == 4
    expected = [
        b"".join(bytes((0, 255 if char == "#" else 0)) for char in row)
        for row in PATTERN]
    assert rows == expected


def test_explicit_mask_becomes_the_pictures_alpha():
    # The stencil is mapped to the same square as the picture,
    # so a half-width stencil still covers it, sampled nearest.
    pdf = book(
        [(b"q /Foto Do Q", {b"Foto": 30})],
        extra={
            30: image_obj(4, 1, b"/DeviceRGB", 8,
                          bytes((255, 0, 0, 0, 255, 0,
                                 0, 0, 255, 255, 255, 0)),
                          extra=b"/Mask 31 0 R"),
            31: stencil_obj(2, 1, bytes((0b01000000,))),
        })
    _, _, color_type, rows = served(pdf)
    assert color_type == 6  # RGB + alpha
    assert rows == [bytes((255, 0, 0, 255, 0, 255, 0, 255,
                           0, 0, 255, 0, 255, 255, 0, 0))]


def test_broken_or_colour_key_mask_leaves_picture_opaque():
    for extra, mask_obj in (
        # A colour-key /Mask array is not read.
        (b"/Mask [0 0 0 0 0 0]", None),
        # A stencil whose bytes are shorter than its header.
        (b"/Mask 31 0 R", stencil_obj(64, 64, b"\x00")),
        # A soft mask claiming to be a stencil is not an SMask.
        (b"/SMask 31 0 R", stencil_obj(2, 1, bytes((0,)))),
    ):
        objects = {30: image_obj(2, 1, b"/DeviceRGB", 8,
                                 bytes((255, 0, 0, 0, 255, 0)),
                                 extra=extra)}
        if mask_obj is not None:
            objects[31] = mask_obj
        pdf = book([(b"q /Foto Do Q", {b"Foto": 30})], extra=objects)
        _, _, color_type, rows = served(pdf)
        assert color_type == 2
        assert rows == [bytes((255, 0, 0, 0, 255, 0))]


def test_headers_claiming_an_impossible_stencil_not_listed():
    jpeg = b"\xff\xd8\xff\xe0" + b"\x00" * 32 + b"\xff\xd9"
    for obj in (
        # Eight bits is not a stencil.
        image_obj(8, 1, b"/DeviceGray", 8, b"\x00" * 8,
                  extra=b"/ImageMask true"),
        # Neither is a colour picture.
        image_obj(8, 1, b"/DeviceRGB", 1, b"\x00",
                  extra=b"/ImageMask true"),
        # Nor a JPEG.
        stencil_obj(8, 1, jpeg, filter_name=b"DCTDecode"),
        # Nor a non-boolean claim.
        image_obj(8, 1, b"/DeviceGray", 1, b"\x00",
                  extra=b"/ImageMask /yes"),
    ):
        pdf = book([(b"q /Scan Do Q", {b"Scan": 30})],
                   extra={30: obj})
        assert extract_pdf_text(pdf).images == []
        assert extract_pdf_image(pdf, 0) is None
