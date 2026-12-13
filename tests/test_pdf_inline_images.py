"""PDF inline images (BI … ID … EI) in the reader.

Plenty of producers paint small pictures inline in the content
stream instead of as XObjects. Those used to be skipped whole —
and worse, their bytes were tokenized as if they were operators.
Now an inline image goes through the same vetting and serving
path as an image XObject: abbreviated dictionary keys are
translated, the data end is believed only where the bytes decode
as the dictionary claims (image bytes may contain the letters
EI), unsupported codecs and masks are skipped without listing,
and the page text around the picture still reads.
"""

import base64
import struct
import zlib

from cypherlibrary import extract_pdf_image, extract_pdf_text

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 32 + b"\xff\xd9"


def make_pdf(objects, root=1):
    out = [b"%PDF-1.7\n"]
    for number in sorted(objects):
        value = objects[number]
        out.append(b"%d 0 obj\n" % number)
        if isinstance(value, tuple):
            dictionary, stream = value
            out.append(dictionary + b"\nstream\n" + stream
                       + b"\nendstream\n")
        else:
            out.append(value + b"\n")
        out.append(b"endobj\n")
    out.append(b"trailer\n<< /Root %d 0 R >>\n%%%%EOF\n" % root)
    return b"".join(out)


def book(pages, extra=None):
    """pages: list of (content bytes, {name: object number})."""
    objects = {1: b"<< /Type /Catalog /Pages 2 0 R >>"}
    kids = []
    for index, (content, xobjects) in enumerate(pages):
        page_obj = 10 + index * 2
        content_obj = page_obj + 1
        kids.append(b"%d 0 R" % page_obj)
        names = b" ".join(b"/%s %d 0 R" % (name, ref)
                           for name, ref in xobjects.items())
        objects[page_obj] = (
            b"<< /Type /Page /Parent 2 0 R /Contents %d 0 R "
            b"/Resources << /XObject << %s >> >> >>"
            % (content_obj, names))
        objects[content_obj] = (b"<< /Length %d >>" % len(content),
                                content)
    objects[2] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (
        b" ".join(kids), len(pages))
    objects.update(extra or {})
    return make_pdf(objects)


def png_pixels(data):
    assert data.startswith(b"\x89PNG\r\n\x1a\n")
    pos = 8
    idat = b""
    width = height = color_type = None
    while pos < len(data):
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        kind = data[pos + 4:pos + 8]
        payload = data[pos + 8:pos + 8 + length]
        if kind == b"IHDR":
            width, height, depth, color_type = struct.unpack(
                ">IIBB", payload[:10])
            assert depth == 8
        elif kind == b"IDAT":
            idat += payload
        pos += 12 + length
    raw = zlib.decompress(idat)
    channels = {0: 1, 2: 3, 4: 2, 6: 4}[color_type]
    stride = width * channels
    rows = []
    for y in range(height):
        row = raw[y * (stride + 1):(y + 1) * (stride + 1)]
        assert row[0] == 0
        rows.append(row[1:])
    return width, height, color_type, rows


def inline(dictionary: bytes, data: bytes) -> bytes:
    return b"q BI " + dictionary + b" ID\n" + data + b" EI Q"


RGB_2X1 = inline(b"/W 2 /H 1 /CS /RGB /BPC 8",
                 bytes((255, 0, 0, 0, 255, 0)))


def test_raw_inline_image_in_flow_and_served():
    pdf = book([(b"BT (antes) Tj ET " + RGB_2X1
                 + b" BT (depois) Tj ET", {})])
    text = extract_pdf_text(pdf)
    page = text.pages[0]
    assert page.lines == ["antes", "depois"]
    assert [(i.index, i.width, i.height) for i in page.images] == [
        (0, 2, 1)]
    # The picture sits where the page paints it.
    assert [type(b).__name__ for b in page.blocks] == [
        "str", "PdfImage", "str"]
    served = extract_pdf_image(pdf, 0)
    assert served is not None and served[1] == "image/png"
    assert png_pixels(served[0]) == (
        2, 1, 2, [bytes((255, 0, 0, 0, 255, 0))])


def test_flate_inline_with_predictor_and_full_key_names():
    # 2x2 RGB, PNG Sub then Up rows, like the XObject tests.
    predicted = bytes((1, 255, 0, 0, 1, 255, 0,
                       2, 1, 0, 255, 255, 0, 0))
    image = inline(
        b"/Width 2 /Height 2 /ColorSpace /DeviceRGB "
        b"/BitsPerComponent 8 /Filter /FlateDecode "
        b"/DecodeParms << /Predictor 15 /Columns 2 /Colors 3 >>",
        zlib.compress(predicted))
    pdf = book([(image, {})])
    served = extract_pdf_image(pdf, 0)
    assert served is not None
    assert png_pixels(served[0]) == (
        2, 2, 2, [bytes((255, 0, 0, 0, 255, 0)),
                  bytes((0, 0, 255, 255, 255, 0))])


def test_jpeg_and_ascii85_inline_images():
    jpeg = inline(b"/W 4 /H 3 /CS /RGB /BPC 8 /F /DCT", JPEG)
    gray = inline(b"/W 2 /H 1 /CS /G /BPC 8 /F /A85",
                  base64.a85encode(bytes((10, 200)), adobe=True))
    pdf = book([(jpeg + b" " + gray, {})])
    text = extract_pdf_text(pdf)
    assert [i.index for i in text.images] == [0, 1]
    assert extract_pdf_image(pdf, 0) == (JPEG, "image/jpeg")
    served = extract_pdf_image(pdf, 1)
    assert served is not None
    assert png_pixels(served[0]) == (2, 1, 0, [bytes((10, 200))])


def test_indexed_and_inverted_inline_images():
    indexed = inline(
        b"/W 2 /H 1 /CS [/I /RGB 1 <FF000000FF00>] /BPC 8",
        bytes((0, 1)))
    inverted = inline(b"/W 2 /H 1 /CS /G /BPC 8 /D [1 0]",
                      bytes((0, 255)))
    pdf = book([(indexed + b" " + inverted, {})])
    served = extract_pdf_image(pdf, 0)
    assert served is not None
    assert png_pixels(served[0]) == (
        2, 1, 2, [bytes((255, 0, 0, 0, 255, 0))])
    served = extract_pdf_image(pdf, 1)
    assert served is not None
    assert png_pixels(served[0]) == (2, 1, 0, [bytes((255, 0))])


def test_image_bytes_containing_ei_and_operators_do_not_leak():
    # The data itself contains " EI " and a fake text operator.
    # The first EI candidate does not decode as 20 gray pixels,
    # so the real end is used and nothing inside is page text.
    data = b" EI (invasor) Tj " + b"\x07" * 3
    assert len(data) == 20
    image = inline(b"/W 20 /H 1 /CS /G /BPC 8", data)
    pdf = book([(b"BT (real) Tj ET " + image, {})])
    text = extract_pdf_text(pdf)
    assert text.pages[0].lines == ["real"]
    served = extract_pdf_image(pdf, 0)
    assert served is not None
    assert png_pixels(served[0]) == (20, 1, 0, [data])


def test_unsupported_and_oversized_inline_images_skipped():
    ccitt = inline(b"/W 8 /H 1 /CS /G /BPC 1 /F /CCF", b"\xaa")
    # An eight-bit stencil claims a mask it cannot be (a real
    # one-bit inline stencil is served; see test_pdf_image_mask.py).
    mask = inline(b"/W 8 /H 1 /IM true /BPC 8", b"\xaa")
    huge = inline(b"/W 20001 /H 1 /CS /G /BPC 8", b"\xaa")
    content = (ccitt + b" " + mask + b" " + huge
               + b" BT (sobrevive) Tj ET")
    pdf = book([(content, {})])
    text = extract_pdf_text(pdf)
    assert text.images == []
    assert text.pages[0].lines == ["sobrevive"]
    assert extract_pdf_image(pdf, 0) is None


def test_corrupt_inline_image_not_listed_and_page_reads_on():
    # Claims Flate, bytes are not: no EI candidate validates.
    broken = inline(b"/W 2 /H 1 /CS /RGB /BPC 8 /F /Fl",
                    b"not zlib at all")
    pdf = book([(broken + b" BT (depois) Tj ET", {})])
    text = extract_pdf_text(pdf)
    assert text.images == []
    assert text.pages[0].lines == ["depois"]


def test_malformed_inline_dictionary_does_not_crash_or_leak():
    content = (b"BI /W xyz ID bytes EI "
               b"BT (depois) Tj ET")
    pdf = book([(content, {})])
    text = extract_pdf_text(pdf)
    assert text.images == []
    assert text.pages[0].lines == ["depois"]


def test_shown_string_mentioning_bi_is_text_not_an_image():
    pdf = book([(b"BT (BI /W 1 ID x EI) Tj ET", {})])
    text = extract_pdf_text(pdf)
    assert text.images == []
    assert text.pages[0].lines == ["BI /W 1 ID x EI"]


def test_same_inline_image_on_two_pages_keeps_one_index():
    pdf = book([(RGB_2X1, {}), (RGB_2X1, {})])
    text = extract_pdf_text(pdf)
    assert [i.index for i in text.images] == [0]
    assert [i.index for i in text.pages[1].images] == [0]
    assert extract_pdf_image(pdf, 0) is not None
    assert extract_pdf_image(pdf, 1) is None


def test_inline_and_xobject_images_interleave_in_painting_order():
    xobject = (
        b"<< /Type /XObject /Subtype /Image /Width 4 /Height 3 "
        b"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Length %d "
        b"/Filter /DCTDecode >>" % len(JPEG), JPEG)
    content = RGB_2X1 + b" q /Foto Do Q"
    pdf = book([(content, {b"Foto": 30})], extra={30: xobject})
    text = extract_pdf_text(pdf)
    assert [(i.index, i.width) for i in text.images] == [(0, 2), (1, 4)]
    assert extract_pdf_image(pdf, 1) == (JPEG, "image/jpeg")
