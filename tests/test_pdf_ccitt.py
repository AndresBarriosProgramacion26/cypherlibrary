"""PDF CCITTFaxDecode: scanned pages in the reader.

A scanned book's pages are usually bilevel CCITT fax images
(Group 4, or Group 3 one-/two-dimensional), and they used to be
dropped as an unsupported codec — the scan opened as nothing.
Now they decode to PNG under the same dimension/pixel/size caps
as every other image, with the DecodeParms (K, Columns, BlackIs1,
EndOfLine, EncodedByteAlign) honoured and a stream that does not
decode as claimed refused rather than shown broken.

The long vectors were produced by an independent TIFF fax encoder
(Group 3 and Group 4 of the same 16x8 pattern), not by this
module; the small hand-built bit strings cover the shapes the
vectors do not (two-dimensional MR rows, byte alignment).
"""

import pytest

from cypherlibrary import extract_pdf_image, extract_pdf_text
from cypherlibrary.ccitt import CcittError, decode_ccitt
from test_pdf_images import book, image_obj, png_pixels

PATTERN = [
    "................",
    "....####........",
    "....#..#..##....",
    "....####.#..#...",
    "....#....#..#...",
    "....#.....##....",
    "................",
    "################",
]
GROUP3 = bytes.fromhex(
    "001a8006dcc006d3a7ec006d8e9d4000dab4ea0006d67600350009a82e")
GROUP4 = bytes.fromhex("9b7822e8bf8d045d60bfb51193505c004004")
EXPECTED_ROWS = [
    bytes(0 if char == "#" else 255 for char in row) for row in PATTERN]


def bits(text):
    text += "0" * (-len(text) % 8)
    return int(text, 2).to_bytes(len(text) // 8, "big")


def scanned(stream, parms, extra=b"", width=16, height=8,
            space=b"/DeviceGray", bits_per=1):
    return book(
        [(b"q /Scan Do Q", {b"Scan": 30})],
        extra={30: image_obj(
            width, height, space, bits_per, stream,
            extra=b"/DecodeParms << " + parms + b" >> " + extra,
            filter_name=b"CCITTFaxDecode")})


def served_rows(pdf):
    text = extract_pdf_text(pdf)
    assert [(i.width, i.height) for i in text.images] == [(16, 8)]
    served = extract_pdf_image(pdf, 0)
    assert served is not None
    data, media_type = served
    assert media_type == "image/png"
    width, height, color_type, rows = png_pixels(data)
    assert (width, height, color_type) == (16, 8, 0)
    return rows


def test_group4_scanned_page_decodes():
    pdf = scanned(GROUP4, b"/K -1 /Columns 16 /Rows 8")
    assert served_rows(pdf) == EXPECTED_ROWS


def test_group3_scanned_page_decodes_with_eol():
    pdf = scanned(GROUP3, b"/K 0 /Columns 16 /EndOfLine true")
    assert served_rows(pdf) == EXPECTED_ROWS


def test_black_is_1_and_decode_range_compose():
    # BlackIs1 true with an inverted /Decode range is how many
    # scanners state it: black bits are 1, and 1 maps to black.
    pdf = scanned(GROUP4, b"/K -1 /Columns 16 /BlackIs1 true",
                  extra=b"/Decode [1 0]")
    assert served_rows(pdf) == EXPECTED_ROWS
    # The same stream without the inverted range renders inverted,
    # exactly as the header claims.
    pdf = scanned(GROUP4, b"/K -1 /Columns 16 /BlackIs1 true")
    rows = served_rows(pdf)
    assert rows == [bytes(255 - value for value in row)
                    for row in EXPECTED_ROWS]


def test_group3_two_dimensional_rows():
    # Row 1 one-dimensional (white 4, black 4, white 8), row 2
    # two-dimensional repeating it with three aligned verticals.
    eol = "000000000001"
    row1 = eol + "1" + "1011" + "011" + "10011"  # tag 1 = 1D
    row2 = eol + "0" + "111"                    # tag 0 = 2D, V0 x3
    data = bits(row1 + row2)
    rows = decode_ccitt(data, 16, 2, k=2)
    expected = bytearray(16)
    expected[4:8] = b"\x01" * 4
    assert rows == [expected, expected]


def test_encoded_byte_align_rows():
    # Two Group 3 rows, each starting on a byte boundary:
    # white 4 / black 4 / white 8, then all white 16.
    row1 = bits("1011" + "011" + "10011")
    row2 = bits("101010")  # white 16, one terminating code
    data = row1 + row2
    rows = decode_ccitt(data, 16, 2, k=0, encoded_byte_align=True)
    expected = bytearray(16)
    expected[4:8] = b"\x01" * 4
    assert rows == [expected, bytearray(16)]


def test_columns_wider_than_width_are_cropped():
    pdf = scanned(GROUP4, b"/K -1 /Columns 16", width=8)
    text = extract_pdf_text(pdf)
    assert [(i.width, i.height) for i in text.images] == [(8, 8)]
    served = extract_pdf_image(pdf, 0)
    assert served is not None
    _, _, _, rows = png_pixels(served[0])
    assert rows == [row[:8] for row in EXPECTED_ROWS]


def test_inline_ccitt_image():
    content = (b"q BI /W 16 /H 8 /CS /G /BPC 1 /F /CCF "
               b"/DP << /K -1 /Columns 16 >> ID " + GROUP4 + b" EI Q")
    pdf = book([(content, {})])
    assert served_rows(pdf) == EXPECTED_ROWS


def test_hostile_or_mismatched_headers_not_listed():
    for pdf in (
        # Not bilevel.
        scanned(GROUP4, b"/K -1 /Columns 16", bits_per=8),
        # A colour space fax cannot be.
        scanned(GROUP4, b"/K -1 /Columns 16", space=b"/DeviceRGB"),
        # Columns demanding more pixels than the cap allows.
        scanned(GROUP4, b"/K -1 /Columns 20000", height=2000),
        # A stated parameter that is not a boolean.
        scanned(GROUP4, b"/K -1 /Columns 16 /BlackIs1 maybe"),
    ):
        assert extract_pdf_text(pdf).images == []
        assert extract_pdf_image(pdf, 0) is None


def test_stream_that_does_not_decode_is_refused():
    # Horizontal mode claiming a white run of 63 in 16 columns.
    pdf = scanned(bits("001" + "00110100"), b"/K -1 /Columns 16")
    assert extract_pdf_image(pdf, 0) is None
    with pytest.raises(CcittError):
        decode_ccitt(GROUP4[:4], 16, 8, k=-1)  # truncated
    with pytest.raises(CcittError):
        # A white run of 63 in a 16-wide row overruns the width.
        decode_ccitt(bits("00110100"), 16, 1, k=0)
    with pytest.raises(CcittError):
        decode_ccitt(b"", 16, 1, k=0)
