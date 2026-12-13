"""PDF LZWDecode: older books' text and images, decoded under caps.

LZW was the standard PDF compression before Flate, so a shelf of
older books opened with their pages noted as unreadable and their
pictures unlisted. Now content streams and image samples decode
through the same caps as Flate. The long vectors below were produced
by an independent TIFF LZW encoder (the same EarlyChange=1 code
stream PDF uses), not by this module, and cross the 9-to-10-bit
code-width boundary; the small encoder here only builds short
streams that stay at 9 bits, for shapes (EarlyChange 0, predictors,
filter chains) the vectors do not cover.
"""

import base64
import struct
import zlib

import pytest

from cypherlibrary import extract_pdf_image, extract_pdf_text
from cypherlibrary import pdf_text

# Independent-encoder vectors (TIFF LZW, EarlyChange=1).
CONTENT = b"BT /F1 24 Tf 72 720 Td (Hello LZW world, hello hello " \
          b"hello) Tj ET " * 4
CONTENT_LZW = bytes.fromhex(
    "80108a820179186220190d04054330806e32870c8610b320805048329b0d86"
    "f10130b457101dcde7236190582034466372895472531a378a6166a1011607"
    "028241a110a8644623132a4562f2d8ec7e432392c9e5f2ba5cba5b322a4d26"
    "c209c4160f0985c361f3f8a45a3130a2c824524934b2c14db346ea1529bc0e"
    "ad3baccfa1f40a157e571eb1522cb68be53e673581c040")
GRAY_64X8 = bytes((i * i // 7 + i) % 256 for i in range(64 * 8))
GRAY_64X8_LZW = bytes.fromhex(
    "80000020202018100b0704428180e0804a2a178d0744023134a85b311a8e47"
    "a41a312a9e542c978c769375d0f4000303226199009c5c351e51097532d98c"
    "d673be0121a160f8a0633b22538b062361da020b8b084583721538b365389f"
    "41215910ba76482a988df7d054604c3421142be6dbe02c34291c520af673b8"
    "1c2e279c122b26a3d8303b2f20548c8760406a5a3fa9194f00b0f4c88b5936"
    "8042a299f14ace7c088987751335f024281f152d6018c0bc8c5d3a430473b2"
    "99ac061b9a132ca7e0b8c093633e458604a321fa3233a71a4081f1d558e30d"
    "14914c27d8d0daa670068a88f65014807c5c3d0626e55ba04c6451384405f4"
    "f3783c5e4fb80426252398506b573c468785e0008a8a67850b4a0730b4e8bb"
    "0112924da119b16a7f090491b8138e45e8102a14076072431a6100dc5e0142"
    "c9507b88c4b1cc1b10e6c0523d1980f0e06182c34978080c85c01a3116e060"
    "c45c01c32978098d46103439196120fa6b060451c81f9347a8a05601032182"
    "0f0f66c06c4a1e428960078dc6705c471de28162090e86b0704d9fc3098814"
    "118780aa5d03e421d42816c0e908758a45d044451e62e18a17130010d86b88"
    "456830421e02e1921b146080fc760b4648705382c431ec331ae24172151380"
    "7100798cc6c898600685403a4900e3e1e4341bc2a9982197419154111360a1"
    "1a031007d0e8778d4728c06e0b06a0a2670966408c62084608805f87c5f57a"
    "1f980209842218c24196271a22a1b02e1c0329d4379e83d0004301a4a03651"
    "05459074618986a8bc740e47e10e0913a14168201982c9cc39800470385507"
    "2640ae730ec0312c13970249b4361fc480465b2020")


def lzw_encode_small(data: bytes) -> bytes:
    """Greedy LZW for short inputs: the table stays under 512
    entries, so every code is 9 bits and EarlyChange never bites."""
    table = {bytes((value,)): value for value in range(256)}
    next_code = 258
    codes = [256]
    current = b""
    for byte in data:
        candidate = current + bytes((byte,))
        if candidate in table:
            current = candidate
        else:
            codes.append(table[current])
            assert next_code < 512
            table[candidate] = next_code
            next_code += 1
            current = bytes((byte,))
    if current:
        codes.append(table[current])
    codes.append(257)
    out = bytearray()
    accumulator = 0
    held = 0
    for code in codes:
        accumulator = (accumulator << 9) | code
        held += 9
        while held >= 8:
            held -= 8
            out.append((accumulator >> held) & 0xFF)
    if held:
        out.append((accumulator << (8 - held)) & 0xFF)
    return bytes(out)


def make_pdf(objects):
    out = [b"%PDF-1.4\n"]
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
    out.append(b"trailer\n<< /Root 1 0 R >>\n%%EOF\n")
    return b"".join(out)


def book(content_dictionary, content_stream, extra=None, xobjects=None):
    names = b" ".join(b"/%s %d 0 R" % (name, ref)
                      for name, ref in (xobjects or {}).items())
    objects = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: b"<< /Type /Pages /Kids [10 0 R] /Count 1 >>",
        10: b"<< /Type /Page /Parent 2 0 R /Contents 11 0 R "
            b"/Resources << /XObject << " + names + b" >> >> >>",
        11: (content_dictionary, content_stream),
    }
    objects.update(extra or {})
    return make_pdf(objects)


def image_obj(width, height, space, bits, stream, extra=b""):
    return (b"<< /Type /XObject /Subtype /Image /Width %d /Height %d "
            b"/ColorSpace %s /BitsPerComponent %d /Length %d "
            b"/Filter /LZWDecode %s >>"
            % (width, height, space, bits, len(stream), extra), stream)


def png_rows(data):
    assert data.startswith(b"\x89PNG\r\n\x1a\n")
    pos = 8
    idat = b""
    width = height = color_type = None
    while pos < len(data):
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        kind = data[pos + 4:pos + 8]
        payload = data[pos + 8:pos + 8 + length]
        if kind == b"IHDR":
            width, height, _depth, color_type = struct.unpack(
                ">IIBB", payload[:10])
        elif kind == b"IDAT":
            idat += payload
        pos += 12 + length
    raw = zlib.decompress(idat)
    channels = {0: 1, 2: 3, 4: 2, 6: 4}[color_type]
    stride = width * channels
    return width, height, color_type, [
        raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)]
        for y in range(height)]


def test_independent_vector_decodes_across_code_width_boundary():
    assert pdf_text._lzw_decode(CONTENT_LZW, 1 << 20) == CONTENT
    assert pdf_text._lzw_decode(GRAY_64X8_LZW, 1 << 20) == GRAY_64X8


def test_lzw_content_stream_reads_as_text():
    pdf = book(b"<< /Length %d /Filter /LZWDecode >>" % len(CONTENT_LZW),
               CONTENT_LZW)
    text = extract_pdf_text(pdf)
    assert text.has_text
    assert "Hello LZW world" in " ".join(text.pages[0].lines)


def test_lzw_image_listed_and_served():
    pdf = book(b"<< /Length 13 >>", b"q /Foto Do Q",
               extra={30: image_obj(64, 8, b"/DeviceGray", 8,
                                    GRAY_64X8_LZW)},
               xobjects={b"Foto": 30})
    text = extract_pdf_text(pdf)
    assert [(i.index, i.width, i.height) for i in text.images] == [
        (0, 64, 8)]
    served = extract_pdf_image(pdf, 0)
    assert served is not None and served[1] == "image/png"
    width, height, color_type, rows = png_rows(served[0])
    assert (width, height, color_type) == (64, 8, 0)
    assert b"".join(rows) == GRAY_64X8


def test_lzw_image_with_predictor_and_early_change_zero():
    # 2x2 RGB, PNG-predicted rows (Sub, then Up), EarlyChange 0
    # stated in DecodeParms; short enough to stay at 9-bit codes.
    predicted = bytes((1, 255, 0, 0, 1, 255, 0,
                       2, 1, 0, 255, 255, 0, 0))
    pdf = book(b"<< /Length 13 >>", b"q /Foto Do Q",
               extra={30: image_obj(
                   2, 2, b"/DeviceRGB", 8, lzw_encode_small(predicted),
                   extra=b"/DecodeParms << /Predictor 15 /Columns 2 "
                         b"/Colors 3 /EarlyChange 0 >>")},
               xobjects={b"Foto": 30})
    served = extract_pdf_image(pdf, 0)
    assert served is not None
    assert png_rows(served[0]) == (
        2, 2, 2, [bytes((255, 0, 0, 0, 255, 0)),
                  bytes((0, 0, 255, 255, 255, 0))])


def test_lzw_behind_ascii85_chain():
    content = b"BT (Encadeado) Tj ET"
    stream = base64.a85encode(lzw_encode_small(content), adobe=True)
    pdf = book(b"<< /Length %d /Filter [/ASCII85Decode /LZWDecode] >>"
               % len(stream), stream)
    text = extract_pdf_text(pdf)
    assert "Encadeado" in " ".join(text.pages[0].lines)


def test_corrupt_and_oversized_lzw_refused_not_truncated():
    # Clear, 'A', then code 400: an entry the table does not hold.
    codes = [256, 65, 400, 257]
    packed = bytearray()
    accumulator = held = 0
    for code in codes:
        accumulator = (accumulator << 9) | code
        held += 9
        while held >= 8:
            held -= 8
            packed.append((accumulator >> held) & 0xFF)
    with pytest.raises(pdf_text._StreamProblem):
        pdf_text._lzw_decode(bytes(packed), 1 << 20)
    with pytest.raises(pdf_text._StreamProblem):
        pdf_text._lzw_decode(CONTENT_LZW, 10)  # cap below output
    with pytest.raises(pdf_text._StreamProblem):
        pdf_text._early_change(b"<< /EarlyChange 2 >>")


def test_bad_early_change_image_not_listed_and_page_still_reads():
    pdf = book(b"<< /Length 22 >>", b"BT (Sobrevive) Tj ET",
               extra={30: image_obj(
                   2, 2, b"/DeviceRGB", 8, lzw_encode_small(b"\x00" * 12),
                   extra=b"/DecodeParms << /EarlyChange 7 >>")},
               xobjects={b"Foto": 30})
    text = extract_pdf_text(pdf)
    assert "Sobrevive" in " ".join(text.pages[0].lines)
    # The content paints no image, and the bad header lists none.
    assert text.images == []
    assert extract_pdf_image(pdf, 0) is None
