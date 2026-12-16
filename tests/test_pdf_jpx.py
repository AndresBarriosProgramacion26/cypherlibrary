"""PDF JPXDecode: JPEG 2000 images in the reader.

A scanned or illustrated book's JPEG 2000 pages used to be
dropped as an unsupported codec. Now the codestream (or JP2 file)
a JPXDecode stream carries decodes through tier-1 and the
inverse wavelet to PNG under the same dimension/pixel/size caps
as every other image, with ISO 32000 7.4.9's inverted authority:
a stated /ColorSpace wins over the JP2 colour box, an omitted
one leaves the colour to the codestream, /BitsPerComponent and
/Decode are ignored (the latter except on an image mask), and
/SMaskInData asks for the codestream's opacity channel. The
vectors are the real-encoder streams of
``test_jpeg2000_decode.py``, whose source pixels are stated
formulae, so the served PNG rows are asserted against the
source image, not against the decoder's own output. What the
subset refuses — a size contradicting the codestream, an
Indexed/Lab colour space, position-based progression, an
opacity claim the data does not carry — is not listed rather
than shown broken.
"""

import base64

from cypherlibrary import extract_pdf_image, extract_pdf_text
from cypherlibrary.jpeg2000 import unwrap_jp2
from test_jpeg2000_decode import (
    GRAY16_LOSSLESS,
    GRAY_GRADIENT,
    LA_LOSSLESS,
    RGB_MCT_LOSSLESS,
    RGB_MCT_LOSSY,
    RGB_MCT_LOSSY_PIXELS,
    RGB_RPCL,
    RGBA_LOSSLESS,
    YUV420,
    cdef_box,
    jp2_wrap,
)
from test_jpeg2000_packets import GRAY_LOSSLESS, GRAY_NL0, RGB_LOSSLESS
from test_pdf_images import book, image_obj, png_pixels


def jpx_obj(width, height, stream, extra=b"", space=None, bits=None):
    """An image XObject dictionary the way JPX producers write
    it: colour space and bit depth only when stated."""
    dictionary = (
        b"<< /Type /XObject /Subtype /Image /Width %d /Height %d "
        b"/Length %d /Filter /JPXDecode %s %s %s >>"
        % (width, height, len(stream),
           b"/ColorSpace " + space if space else b"",
           b"/BitsPerComponent %d" % bits if bits is not None else b"",
           extra))
    return dictionary, stream


def pictured(obj, objects=None):
    extra = {30: obj}
    extra.update(objects or {})
    return book([(b"q /Foto Do Q", {b"Foto": 30})], extra=extra)


def served(pdf):
    """(width, height, PNG colour type, rows) of the one listed
    image, asserting it is listed and served as PNG."""
    text = extract_pdf_text(pdf)
    assert len(text.images) == 1
    result = extract_pdf_image(pdf, 0)
    assert result is not None
    data, media_type = result
    assert media_type == "image/png"
    return png_pixels(data)


def not_listed(pdf):
    assert extract_pdf_text(pdf).images == []
    assert extract_pdf_image(pdf, 0) is None


def rows_of(plane, width):
    return [plane[y * width:(y + 1) * width]
            for y in range(len(plane) // width)]


def interleaved_rows(planes, width, height):
    return [bytes(plane[y * width + x]
                  for x in range(width) for plane in planes)
            for y in range(height)]


def test_gray_jp2_with_dictionary_colour_space():
    pdf = pictured(image_obj(
        16, 12, b"/DeviceGray", 8, GRAY_LOSSLESS,
        filter_name=b"JPXDecode"))
    assert served(pdf) == (16, 12, 0, rows_of(GRAY_GRADIENT, 16))


def test_rgb_colour_comes_from_the_codestream_when_omitted():
    # No /ColorSpace, no /BitsPerComponent: the JP2 colr box
    # (sRGB) and the codestream depth decide.
    pdf = pictured(jpx_obj(13, 11, RGB_LOSSLESS))
    planes = tuple(
        bytes(formula(x, y) for y in range(11) for x in range(13))
        for formula in (lambda x, y: 19 * x,
                        lambda x, y: 23 * y,
                        lambda x, y: 11 * (x + y)))
    assert served(pdf) == (13, 11, 2, interleaved_rows(planes, 13, 11))


def test_raw_codestream_and_dictionary_colour_space():
    raw = unwrap_jp2(RGB_MCT_LOSSLESS).codestream
    pdf = pictured(jpx_obj(17, 13, raw, space=b"/DeviceRGB"))
    planes = tuple(
        bytes(formula(x, y) % 256
              for y in range(13) for x in range(17))
        for formula in (lambda x, y: 13 * x + 7 * y,
                        lambda x, y: 3 * x + 17 * y,
                        lambda x, y: 11 * x + 5 * y))
    assert served(pdf) == (17, 13, 2, interleaved_rows(planes, 17, 13))


def test_lossy_ict_pixels_served_exactly():
    pdf = pictured(jpx_obj(17, 13, RGB_MCT_LOSSY))
    assert served(pdf) == (
        17, 13, 2, rows_of(RGB_MCT_LOSSY_PIXELS, 17 * 3))


def test_bits_per_component_and_decode_are_ignored():
    # Both are stated wrong on purpose: the codestream depth
    # wins over /BitsPerComponent 1, and /Decode [1 0] does not
    # invert a JPX image that is not a mask.
    pdf = pictured(jpx_obj(
        16, 12, GRAY_LOSSLESS, space=b"/DeviceGray", bits=1,
        extra=b"/Decode [1 0]"))
    assert served(pdf) == (16, 12, 0, rows_of(GRAY_GRADIENT, 16))


def test_16_bit_gray_served_as_high_byte():
    pdf = pictured(jpx_obj(10, 8, GRAY16_LOSSLESS))
    expected = bytes(
        ((6000 * x + 3000 * y) % 65536) >> 8
        for y in range(8) for x in range(10))
    assert served(pdf) == (10, 8, 0, rows_of(expected, 10))


def test_smask_in_data_keeps_the_opacity_channel():
    pdf = pictured(jpx_obj(
        9, 7, RGBA_LOSSLESS,
        extra=b"/DecodeParms << /SMaskInData 1 >>"))
    planes = tuple(
        bytes(formula(x, y) % 256
              for y in range(7) for x in range(9))
        for formula in (lambda x, y: 27 * x,
                        lambda x, y: 36 * y,
                        lambda x, y: 18 * (x + y),
                        lambda x, y: 40 + 20 * x + 10 * y))
    assert served(pdf) == (9, 7, 6, interleaved_rows(planes, 9, 7))


def test_opacity_channel_dropped_when_not_asked_for():
    pdf = pictured(jpx_obj(9, 7, RGBA_LOSSLESS))
    width, height, colour_type, rows = served(pdf)
    assert (width, height, colour_type) == (9, 7, 2)
    assert rows[0][:6] == bytes([0, 0, 0, 27, 0, 18])


def test_gray_alpha_with_smask_in_data():
    pdf = pictured(jpx_obj(
        10, 8, LA_LOSSLESS,
        extra=b"/DecodeParms << /SMaskInData 1 >>"))
    planes = (
        bytes(25 * x % 256 for y in range(8) for x in range(10)),
        bytes(30 * y % 256 for y in range(8) for x in range(10)),
    )
    assert served(pdf) == (10, 8, 4, interleaved_rows(planes, 10, 8))


def test_premultiplied_opacity_is_undone():
    # The RGBA vector's cdef re-stated as premultiplied opacity
    # (type 2) with /SMaskInData 2: the straight-alpha PNG must
    # carry colour / alpha, clamped.
    raw = unwrap_jp2(RGBA_LOSSLESS).codestream
    wrapped = jp2_wrap(
        raw, 9, 7, 4,
        extra_header=cdef_box(
            [(0, 0, 1), (1, 0, 2), (2, 0, 3), (3, 2, 0)]))
    pdf = pictured(jpx_obj(
        9, 7, wrapped,
        extra=b"/DecodeParms << /SMaskInData 2 >>"))
    width, height, colour_type, rows = served(pdf)
    assert (width, height, colour_type) == (9, 7, 6)
    # Pixel (1, 0): straight colour (27, 0, 18), alpha 60, so
    # un-premultiplying the stated samples gives 27*255/60.
    assert rows[0][4:8] == bytes(
        [min(255, (27 * 255 + 30) // 60), 0,
         min(255, (18 * 255 + 30) // 60), 60])


def test_cmyk_dictionary_over_four_components():
    raw = unwrap_jp2(RGBA_LOSSLESS).codestream
    pdf = pictured(jpx_obj(9, 7, raw, space=b"/DeviceCMYK"))
    width, height, colour_type, rows = served(pdf)
    assert (width, height, colour_type) == (9, 7, 2)
    # Pixel (1, 1) is CMYK (27, 36, 36, 70) by the source
    # formulae; the reader's CMYK -> RGB mapping applies.
    c, m, y, k = 27, 36, 36, 70
    assert rows[1][3:6] == bytes((
        (255 - c) * (255 - k) // 255,
        (255 - m) * (255 - k) // 255,
        (255 - y) * (255 - k) // 255))


def test_sycc_colour_box_converts_to_rgb():
    raw = unwrap_jp2(RGB_LOSSLESS).codestream
    wrapped = jp2_wrap(raw, 13, 11, 3, enumcs=18)
    pdf = pictured(jpx_obj(13, 11, wrapped))
    width, height, colour_type, rows = served(pdf)
    assert (width, height, colour_type) == (13, 11, 2)
    # Pixel (2, 1): Y = 38, Cb = 23, Cr = 33 by the formulae,
    # chroma centred on 128, Annex G ICT constants.
    y_value, cb, cr = 38, 23 - 128, 33 - 128
    assert rows[1][6:9] == bytes((
        min(255, max(0, int(y_value + 1.402 * cr + 0.5))),
        min(255, max(0, int(
            y_value - 0.34413 * cb - 0.71414 * cr + 0.5))),
        min(255, max(0, int(y_value + 1.772 * cb + 0.5)))))


def test_subsampled_components_replicated_to_full_size():
    pdf = pictured(jpx_obj(16, 12, YUV420, space=b"/DeviceRGB"))
    width, height, colour_type, rows = served(pdf)
    assert (width, height, colour_type) == (16, 12, 2)
    # Pixel (3, 3): Y from (3, 3), chroma from cell (1, 1).
    assert rows[3][9:12] == bytes((
        (16 * 3 + 7 * 3) % 256,
        (100 + 10 * 1 + 20 * 1) % 256,
        (200 - 5 * 1 - 15 * 1) % 256))


def test_ascii85_chain_before_jpx():
    encoded = base64.a85encode(GRAY_LOSSLESS, adobe=True)
    dictionary = (
        b"<< /Type /XObject /Subtype /Image /Width 16 /Height 12 "
        b"/ColorSpace /DeviceGray /Length %d "
        b"/Filter [/ASCII85Decode /JPXDecode] >>" % len(encoded))
    pdf = pictured((dictionary, encoded))
    assert served(pdf) == (16, 12, 0, rows_of(GRAY_GRADIENT, 16))


def test_inline_jpx_image():
    content = (b"q BI /W 16 /H 12 /CS /DeviceGray /F /JPXDecode ID "
               + GRAY_LOSSLESS + b" EI Q")
    pdf = book([(content, {})])
    assert served(pdf) == (16, 12, 0, rows_of(GRAY_GRADIENT, 16))


def test_jpx_image_mask_stencil():
    # The undecomposed gradient vector with its SIZ depth
    # re-stated as one bit: samples clamp to 1 where the
    # gradient reaches 128, and a mask paints where the sample
    # is 0. /Decode [1 0] reverses the stencil.
    bilevel = GRAY_NL0.replace(
        b"\x00\x01\x07\x01\x01\xff\x52",
        b"\x00\x01\x00\x01\x01\xff\x52")
    assert bilevel != GRAY_NL0
    for extra, paints in ((b"", lambda value: value < 128),
                          (b"/Decode [1 0]",
                           lambda value: value >= 128)):
        pdf = pictured(jpx_obj(
            16, 12, bilevel,
            extra=b"/ImageMask true " + extra))
        width, height, colour_type, rows = served(pdf)
        assert (width, height, colour_type) == (16, 12, 4)
        expected = [
            bytes(channel
                  for x in range(16)
                  for channel in (0, 255 if paints(
                      (16 * x + 7 * y) % 256) else 0))
            for y in range(12)]
        assert rows == expected


def test_jpx_gray_as_external_smask():
    pdf = pictured(
        image_obj(16, 12, b"/DeviceRGB", 8,
                  bytes([200, 100, 50]) * (16 * 12),
                  extra=b"/SMask 31 0 R"),
        objects={31: jpx_obj(16, 12, GRAY_LOSSLESS,
                             space=b"/DeviceGray")})
    width, height, colour_type, rows = served(pdf)
    assert (width, height, colour_type) == (16, 12, 6)
    assert rows[0][:8] == bytes([200, 100, 50, 0, 200, 100, 50, 16])


def test_size_contradicting_the_codestream_not_listed():
    not_listed(pictured(jpx_obj(15, 12, GRAY_LOSSLESS)))
    not_listed(pictured(jpx_obj(16, 11, GRAY_LOSSLESS)))


def test_unsupported_claims_not_listed():
    # Position-based progression.
    not_listed(pictured(jpx_obj(17, 13, RGB_RPCL)))
    # Indexed and Lab colour spaces over a JPX stream.
    not_listed(pictured(jpx_obj(
        16, 12, GRAY_LOSSLESS,
        space=b"[/Indexed /DeviceRGB 1 <000000FFFFFF>]")))
    not_listed(pictured(jpx_obj(
        16, 12, GRAY_LOSSLESS,
        space=b"[/Lab << /WhitePoint [1 1 1] >>]")))
    # Dictionary colour count the codestream does not carry.
    not_listed(pictured(jpx_obj(
        16, 12, GRAY_LOSSLESS, space=b"/DeviceRGB")))
    # /SMaskInData asking for opacity the data does not carry,
    # and a value outside 0..2.
    not_listed(pictured(jpx_obj(
        16, 12, GRAY_LOSSLESS,
        extra=b"/DecodeParms << /SMaskInData 1 >>")))
    not_listed(pictured(jpx_obj(
        9, 7, RGBA_LOSSLESS,
        extra=b"/DecodeParms << /SMaskInData 3 >>")))
    # cdef says straight opacity, dictionary says premultiplied.
    not_listed(pictured(jpx_obj(
        9, 7, RGBA_LOSSLESS,
        extra=b"/DecodeParms << /SMaskInData 2 >>")))
    # Junk bytes claiming JPXDecode.
    not_listed(pictured(jpx_obj(1, 1, b"junk")))


def test_corrupt_packet_data_listed_but_not_served():
    # Header intact, packet bytes cut short (tile-part length
    # adjusted to match): the listing stands, serving refuses,
    # as with a CCITT stream that does not decode as claimed.
    raw = bytearray(unwrap_jp2(GRAY_LOSSLESS).codestream)
    sot = raw.index(b"\xff\x90")
    part_length = int.from_bytes(raw[sot + 6:sot + 10], "big")
    raw[sot + 6:sot + 10] = (part_length - 40).to_bytes(4, "big")
    cut = bytes(raw[:-42]) + b"\xff\xd9"
    pdf = pictured(jpx_obj(16, 12, cut, space=b"/DeviceGray"))
    text = extract_pdf_text(pdf)
    assert [(i.width, i.height) for i in text.images] == [(16, 12)]
    assert extract_pdf_image(pdf, 0) is None
