"""PDF colour-key masks in the reader: the cutout background goes.

A picture can carry /Mask as an array of per-component ranges
instead of a stencil: a pixel inside every range is not painted
(the classic white-background cutout). That array used to be
ignored, so the background the author cut away showed as a solid
box. Now it becomes the picture's alpha, ranged over raw sample
values; a malformed array is ignored like a broken stencil.
"""

import zlib

from cypherlibrary import extract_pdf_image
from test_pdf_images import book, image_obj, png_pixels


def served(pdf, index=0):
    result = extract_pdf_image(pdf, index)
    assert result is not None
    data, media_type = result
    assert media_type == "image/png"
    return png_pixels(data)


def test_white_background_cutout_becomes_transparent():
    # Near-white keyed out, the red pixel and a gray pixel whose
    # blue component falls below the range stay.
    pdf = book(
        [(b"q /Foto Do Q", {b"Foto": 30})],
        extra={30: image_obj(
            3, 1, b"/DeviceRGB", 8,
            bytes((255, 255, 255, 255, 0, 0, 250, 250, 200)),
            extra=b"/Mask [240 255 240 255 240 255]")})
    _, _, color_type, rows = served(pdf)
    assert color_type == 6  # RGB + alpha
    assert rows == [bytes((255, 255, 255, 0, 255, 0, 0, 255,
                           250, 250, 200, 255))]


def test_gray_and_indexed_keys():
    pdf = book(
        [(b"q /Foto Do Q", {b"Foto": 30})],
        extra={30: image_obj(3, 1, b"/DeviceGray", 8,
                             bytes((0, 128, 255)),
                             extra=b"/Mask [255 255]")})
    _, _, color_type, rows = served(pdf)
    assert color_type == 4  # gray + alpha
    assert rows == [bytes((0, 255, 128, 255, 255, 0))]

    # Indexed: the key ranges over the palette index, not the
    # colour it stands for.
    pdf = book(
        [(b"q /Foto Do Q", {b"Foto": 30})],
        extra={30: image_obj(
            3, 1, b"[/Indexed /DeviceRGB 1 <FF0000 00FF00>]", 8,
            bytes((0, 1, 0)), extra=b"/Mask [1 1]")})
    _, _, color_type, rows = served(pdf)
    assert color_type == 6
    assert rows == [bytes((255, 0, 0, 255, 0, 255, 0, 0,
                           255, 0, 0, 255))]


def test_key_ranges_over_raw_values_not_displayed_ones():
    # 16-bit gray with an inverted /Decode: the key [0 0] names
    # the raw zero sample, which displays as white; the raw
    # 0xFFFF sample displays as black and stays.
    pdf = book(
        [(b"q /Foto Do Q", {b"Foto": 30})],
        extra={30: image_obj(
            2, 1, b"/DeviceGray", 16, b"\x00\x00\xff\xff",
            extra=b"/Decode [1 0] /Mask [0 0]")})
    _, _, color_type, rows = served(pdf)
    assert color_type == 4
    assert rows == [bytes((255, 0, 0, 255))]

    # Sub-byte gray: raw values 0..3, keyed on raw 3 alone.
    pdf = book(
        [(b"q /Foto Do Q", {b"Foto": 30})],
        extra={30: image_obj(4, 1, b"/DeviceGray", 2,
                             bytes((0b00011011,)),
                             extra=b"/Mask [3 3]")})
    _, _, _, rows = served(pdf)
    assert rows == [bytes((0, 255, 85, 255, 170, 255, 255, 0))]


def test_flate_and_inline_colour_key():
    stream = zlib.compress(bytes((255, 255, 255, 0, 0, 0)))
    pdf = book(
        [(b"q /Foto Do Q", {b"Foto": 30})],
        extra={30: image_obj(
            2, 1, b"/DeviceRGB", 8, stream,
            extra=b"/Mask [255 255 255 255 255 255]",
            filter_name=b"FlateDecode")})
    _, _, _, rows = served(pdf)
    assert rows == [bytes((255, 255, 255, 0, 0, 0, 0, 255))]

    content = (b"q BI /W 2 /H 1 /CS /RGB /BPC 8 "
               b"/Mask [255 255 255 255 255 255] ID "
               + bytes((255, 255, 255, 0, 0, 0)) + b" EI Q")
    pdf = book([(content, {})])
    _, _, color_type, rows = served(pdf)
    assert color_type == 6
    assert rows == [bytes((255, 255, 255, 0, 0, 0, 0, 255))]


def test_malformed_key_leaves_picture_opaque():
    for extra in (
        b"/Mask [255 255]",                    # too few ranges
        b"/Mask [0 255 0 255 0 255 0 255]",    # too many
        b"/Mask [255 0 0 255 0 255]",          # min above max
        b"/Mask [0 256 0 255 0 255]",          # out of sample range
        b"/Mask [0.5 255 0 255 0 255]",        # not an integer
        b"/Mask [/red 255 0 255 0 255]",       # not a number
        b"/Mask [0 255 0 255 0",               # unterminated
    ):
        pdf = book(
            [(b"q /Foto Do Q", {b"Foto": 30})],
            extra={30: image_obj(1, 1, b"/DeviceRGB", 8,
                                 bytes((255, 255, 255)), extra=extra)})
        _, _, color_type, rows = served(pdf)
        assert color_type == 2, extra
        assert rows == [bytes((255, 255, 255))], extra
