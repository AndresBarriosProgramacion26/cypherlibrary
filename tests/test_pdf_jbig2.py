"""PDF JBIG2Decode: generic regions and arithmetic symbol/text.

A scanned book's pages are often bilevel JBIG2 images, and they
used to be dropped as an unsupported codec — the scan opened as
nothing. Now the embedded segment stream PDF carries is parsed and
immediate generic regions coded with MMR (the Group 4 fax coding)
decode to PNG under the same dimension/pixel/size caps as every
other image, combined over the page's default pixel with the five
combination operators, T.88 polarity (1 = black) turned round into
PDF samples. Arithmetic-coded generic regions (MQ coder, templates 0-3,
adaptive-template pixels where the segment puts them) decode
too, typical prediction included (a row may repeat the row
above) and the extended template's twelve adaptive pixels
(T.88 amendment 2) included; arithmetic-coded symbol
dictionaries and text regions (every reference corner, strip
heights 1/2/4/8, transposed or not) decode too, and pattern dictionaries/
halftone regions decode too (MMR or arithmetic collective
patterns, Gray-coded gray-scale bitplanes, rotated grids and
the skip mask included), generic refinement regions decode
too (templates 0 and 1 against an intermediate region's
bitmap), refined text instances decode too (a stamped
bitmap re-coded against its dictionary symbol), and
refinement/aggregate dictionary symbols decode too (a new
symbol re-coded against an earlier one, or stamped together
from several, refined instances included), and refinement
typical prediction decodes too (a row may leave pixels whose
3x3 reference neighbourhood is uniform uncoded), while
Huffman-coded symbol/text decodes too, refined instances
in a Huffman text region included, and Huffman refinement/
aggregate dictionary symbols decode too — JPEG 2000 beside
JBIG2 decodes in its own named subset (test_pdf_jpx.py).

The MMR bitmap is the independent Group 4 vector from
``test_pdf_ccitt.py`` (same 16x8 pattern), wrapped here in JBIG2
segments built by hand from the T.88 header layout. The
arithmetic bitmaps are a 16x8 checkerboard coded with a test
encoder written from the same T.88 procedures and verified
pixel for pixel against an independent PDF renderer's JBIG2
decoder before the coded bytes were frozen here. That renderer
does not read the extended template at all, so its vectors rest
on amendment 2's figure 3(b) and table 5 instead: at their
nominal places the twelve adaptive pixels plus the four fixed
ones are exactly template 0's neighbourhood, and the nominal
extended vector codes to the same neighbourhoods (and, under
typical prediction, the same bytes) as template 0's.
"""

import struct
import zlib

import pytest

from cypherlibrary import extract_pdf_image, extract_pdf_text
from cypherlibrary.jbig2 import Jbig2Error, decode_jbig2
from test_pdf_ccitt import EXPECTED_ROWS, GROUP4
from test_pdf_images import book, image_obj, png_pixels


def segment(number, type_, data, page=1, referred=()):
    """One embedded-organisation segment: four-byte number, flags
    (type, one-byte page association), referred-to count in the
    short form, referred numbers (one byte each while the segment
    number is at most 256), page, four-byte data length."""
    assert number <= 256 and len(referred) < 7
    header = struct.pack(">I", number)
    header += bytes([type_, len(referred) << 5])
    header += bytes(referred)
    header += bytes([page])
    header += struct.pack(">I", len(data))
    return header + data


def page_info(width=16, height=8, default_pixel=0):
    flags = 0x04 if default_pixel else 0x00
    flags |= 0x40  # combination operator may be overridden
    return segment(1, 48, struct.pack(">IIII", width, height, 0, 0)
                   + bytes([flags]) + b"\x00\x00")


def generic_region(mmr=GROUP4, width=16, height=8, x=0, y=0,
                   operator=4, number=2, referred=()):
    data = struct.pack(">IIII", width, height, x, y)
    data += bytes([operator, 0x01])  # MMR-coded
    return segment(number, 38, data + mmr, referred=referred)


def jbig2_stream(*segments):
    return b"".join(segments)


def scanned(stream, extra=b"", width=16, height=8, bits_per=1,
            space=b"/DeviceGray", objects=None):
    extra_objects = {30: image_obj(
        width, height, space, bits_per, stream, extra=extra,
        filter_name=b"JBIG2Decode")}
    extra_objects.update(objects or {})
    return book([(b"q /Scan Do Q", {b"Scan": 30})],
                extra=extra_objects)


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


def test_mmr_generic_region_scanned_page_decodes():
    pdf = scanned(jbig2_stream(page_info(), generic_region(),
                               segment(3, 49, b"")))
    assert served_rows(pdf) == EXPECTED_ROWS


def test_decode_range_inverts_as_claimed():
    pdf = scanned(jbig2_stream(page_info(), generic_region()),
                  extra=b"/Decode [1 0]")
    rows = served_rows(pdf)
    assert rows == [bytes(255 - value for value in row)
                    for row in EXPECTED_ROWS]


def test_default_pixel_and_combination_operators():
    # A black page (default pixel 1) with the pattern XORed onto
    # it inverts the pattern; REPLACE ignores the default.
    pdf = scanned(jbig2_stream(page_info(default_pixel=1),
                               generic_region(operator=2)))
    assert served_rows(pdf) == [
        bytes(255 - value for value in row) for row in EXPECTED_ROWS]
    pdf = scanned(jbig2_stream(page_info(default_pixel=1),
                               generic_region(operator=4)))
    assert served_rows(pdf) == EXPECTED_ROWS


def test_region_placed_on_larger_page():
    # The 16x8 pattern at (0, 0) of a page whose lower half stays
    # at the default white: page height 16, region height 8.
    stream = jbig2_stream(page_info(height=16),
                          generic_region(height=8))
    pdf = scanned(stream, height=16)
    text = extract_pdf_text(pdf)
    assert [(i.width, i.height) for i in text.images] == [(16, 16)]
    served = extract_pdf_image(pdf, 0)
    assert served is not None
    _, _, _, rows = png_pixels(served[0])
    assert rows[:8] == EXPECTED_ROWS
    assert rows[8:] == [bytes([255]) * 16] * 8


def test_globals_stream_validated_and_tolerated():
    # A globals stream carrying bookkeeping the page does not
    # refer to: headers validated, page still paints.
    globals_data = segment(1, 52, b"\x00" * 10, page=0)
    pdf = scanned(
        jbig2_stream(page_info(), generic_region()),
        extra=b"/DecodeParms << /JBIG2Globals 31 0 R >>",
        objects={31: (b"<< /Length %d >>" % len(globals_data),
                      globals_data)})
    assert served_rows(pdf) == EXPECTED_ROWS
    # The same globals Flate-compressed, as producers write it.
    packed = zlib.compress(globals_data)
    pdf = scanned(
        jbig2_stream(page_info(), generic_region()),
        extra=b"/DecodeParms << /JBIG2Globals 31 0 R >>",
        objects={31: (b"<< /Length %d /Filter /FlateDecode >>"
                      % len(packed), packed)})
    assert served_rows(pdf) == EXPECTED_ROWS


CHECKERBOARD = [[(x + y) % 2 for x in range(16)] for y in range(8)]

# (template, adaptive pixels, coded bytes) for the checkerboard.
ARITHMETIC_VECTORS = [
    (0, [(3, -1), (-3, -1), (2, -2), (-2, -2)], "1d3eff24cea280"),
    (1, [(3, -1)], "1fba8618964c00"),
    (2, [(2, -1)], "1f4c5cd21800"),
    (3, [(2, -1)], "1d3f1a2ed000"),
    # Adaptive pixels moved off their nominal places, including
    # one on the current row and one five rows up.
    (2, [(-5, 0)], "1fff309b5c00"),
    (0, [(0, -5), (10, -1), (-10, -2), (-1, 0)],
     "1d3f3c73f6c3b380"),
]


def arithmetic_region(template, adaptive, coded_hex, flags_extra=0):
    data = struct.pack(">IIII", 16, 8, 0, 0)
    data += bytes([4, (template << 1) | flags_extra])
    for dx, dy in adaptive:
        data += struct.pack("bb", dx, dy)
    return segment(2, 38, data + bytes.fromhex(coded_hex))


def test_arithmetic_generic_regions_decode():
    for template, adaptive, coded in ARITHMETIC_VECTORS:
        stream = jbig2_stream(
            page_info(), arithmetic_region(template, adaptive, coded))
        rows = decode_jbig2(stream, 16, 8)
        assert [list(row) for row in rows] == CHECKERBOARD
    # And through the PDF image path, polarity turned round.
    template, adaptive, coded = ARITHMETIC_VECTORS[0]
    pdf = scanned(jbig2_stream(
        page_info(), arithmetic_region(template, adaptive, coded)))
    # PNG gray samples: black JBIG2 pixels serve as 0.
    assert [list(row) for row in served_rows(pdf)] == [
        [0 if pixel else 255 for pixel in row]
        for row in CHECKERBOARD]


# Rows A A B B B A C C: every template with typical prediction
# on, so most rows arrive as repeats of the row above.
TYPICAL_ROWS = [
    [int(bit) for bit in row] for row in (
        "1011001001101001", "1011001001101001",
        "0010111010001100", "0010111010001100",
        "0010111010001100", "1011001001101001",
        "1110000110101110", "1110000110101110")]
TYPICAL_VECTORS = [
    (0, [(3, -1), (-3, -1), (2, -2), (-2, -2)],
     "33bfe96fda1b59b33c5f"),
    (1, [(3, -1)], "3387497b2d0dacd99e2fff"),
    (2, [(2, -1)], "2df64aec686d697585ff"),
    (3, [(2, -1)], "33bfe96fda1b596843bfff"),
]


def test_typical_prediction_repeated_rows_decode():
    for template, adaptive, coded in TYPICAL_VECTORS:
        stream = jbig2_stream(
            page_info(),
            arithmetic_region(template, adaptive, coded,
                              flags_extra=0x08))
        rows = decode_jbig2(stream, 16, 8)
        assert [list(row) for row in rows] == TYPICAL_ROWS
    # A repeated first row copies the all-white row before it:
    # blank, blank, A, A, blank, blank, A, blank.
    stream = jbig2_stream(
        page_info(),
        arithmetic_region(2, [(2, -1)], "b9a188855cf9b842ff",
                          flags_extra=0x08))
    rows = decode_jbig2(stream, 16, 8)
    blank = [0] * 16
    assert [list(row) for row in rows] == [
        blank, blank, TYPICAL_ROWS[0], TYPICAL_ROWS[0],
        blank, blank, TYPICAL_ROWS[0], blank]


# The extended template (T.88 amendment 2): twelve adaptive
# pixels, A1..A12 in segment order. Nominal places from table 5,
# and a moved set reaching five rows up and eight columns left.
EXTENDED_NOMINAL = [(-2, 0), (0, -2), (-2, -1), (-1, -2),
                    (1, -2), (2, -1), (-3, 0), (-4, 0),
                    (2, -2), (3, -1), (-2, -2), (-3, -1)]
EXTENDED_MOVED = [(-5, 0), (0, -5), (-6, -1), (-1, -3),
                  (4, -2), (6, -1), (-7, 0), (-8, 0),
                  (5, -3), (7, -1), (-4, -2), (-5, -1)]


def test_extended_template_generic_regions_decode():
    vectors = [
        (EXTENDED_NOMINAL, CHECKERBOARD, "1d3eff24cea27fec", 0x10),
        (EXTENDED_MOVED, CHECKERBOARD, "1dbbda665c9b0f2380d8",
         0x10),
        (EXTENDED_NOMINAL, TYPICAL_ROWS, "33bfe96fda1b59b33c5f",
         0x18),
        (EXTENDED_MOVED, TYPICAL_ROWS, "3d30d8cda1b59b33c5",
         0x18),
    ]
    for adaptive, expected, coded, flags in vectors:
        stream = jbig2_stream(
            page_info(),
            arithmetic_region(0, adaptive, coded,
                              flags_extra=flags))
        rows = decode_jbig2(stream, 16, 8)
        assert [list(row) for row in rows] == expected
    # And through the PDF image path, polarity turned round.
    pdf = scanned(jbig2_stream(
        page_info(),
        arithmetic_region(0, EXTENDED_MOVED,
                          "1dbbda665c9b0f2380d8",
                          flags_extra=0x10)))
    assert [list(row) for row in served_rows(pdf)] == [
        [0 if pixel else 255 for pixel in row]
        for row in CHECKERBOARD]


def test_unsupported_machinery_refused_not_shown_wrong():
    # The extended template beside a template other than 0:
    # amendment 2 defines it for template 0 only.
    extended = arithmetic_region(1, [(3, -1)], "00",
                                 flags_extra=0x10)
    # An adaptive pixel below the current row reads pixels that
    # do not exist yet.
    out_of_field = arithmetic_region(2, [(0, 1)], "00")
    # A text region referring to a symbol dictionary.
    text_region = segment(2, 6, b"\x00" * 30, referred=(1,))
    for stream in (jbig2_stream(page_info(), extended),
                   jbig2_stream(page_info(), out_of_field),
                   jbig2_stream(page_info(), text_region)):
        pdf = scanned(stream)
        # Listed by header like a CCITT claim, but serving refuses
        # rather than painting a wrong page.
        assert extract_pdf_image(pdf, 0) is None
    with pytest.raises(Jbig2Error, match="extended template"):
        decode_jbig2(jbig2_stream(page_info(), extended), 16, 8)
    # An extended region whose twelve adaptive pixels run past
    # the segment, and one whose twelfth pixel sits below the
    # current row: both refused, never read as coded data.
    truncated = segment(
        2, 38, struct.pack(">IIII", 16, 8, 0, 0)
        + bytes([4, 0x10]) + b"\x00" * 10)
    below = arithmetic_region(
        0, EXTENDED_NOMINAL[:-1] + [(0, 1)], "00",
        flags_extra=0x10)
    for stream in (jbig2_stream(page_info(), truncated),
                   jbig2_stream(page_info(), below)):
        with pytest.raises(Jbig2Error):
            decode_jbig2(stream, 16, 8)
        assert extract_pdf_image(scanned(stream), 0) is None
    with pytest.raises(Jbig2Error, match="out of field"):
        decode_jbig2(jbig2_stream(page_info(), out_of_field), 16, 8)
    with pytest.raises(Jbig2Error, match="text region"):
        decode_jbig2(jbig2_stream(page_info(), text_region), 16, 8)


def test_hostile_or_mismatched_streams_refused():
    good = jbig2_stream(page_info(), generic_region())
    cases = [
        b"",                                   # nothing at all
        good[:20],                             # truncated segment
        jbig2_stream(generic_region()),        # no page information
        jbig2_stream(page_info(width=8),       # page/header mismatch
                     generic_region()),
        jbig2_stream(page_info(),              # region wider than page
                     generic_region(width=32)),
        jbig2_stream(page_info(),              # bad operator
                     generic_region(operator=7)),
        jbig2_stream(page_info(),              # paints nothing
                     segment(2, 49, b"")),
    ]
    for stream in cases:
        with pytest.raises(Jbig2Error):
            decode_jbig2(stream, 16, 8)
        assert extract_pdf_image(scanned(stream), 0) is None
    # Not bilevel / not gray: not even listed.
    for pdf in (scanned(good, bits_per=8),
                scanned(good, space=b"/DeviceRGB")):
        assert extract_pdf_text(pdf).images == []
    # A globals reference that resolves nowhere: not listed.
    pdf = scanned(good,
                  extra=b"/DecodeParms << /JBIG2Globals 99 0 R >>")
    assert extract_pdf_text(pdf).images == []


# Symbol-coded JBIG2 (the usual scanned-text encoding): a symbol
# dictionary with two glyphs in one height class, stamped by a
# text region in two strips. Coded with a test encoder written
# from the T.88 procedures and verified pixel for pixel against
# an independent PDF renderer's JBIG2 decoder before the bytes
# were frozen here, globals layout included.
SYMBOL_DICTIONARY = bytes.fromhex(
    "000000020000010000001b000003fffdff02fefefe"
    "00000002000000026631a2500143000000")
TEXT_REGION = bytes.fromhex(
    "00000003062002010000001f000000100000000800000000"
    "0000000004000000000003aea5e5a241000000")
SYMBOL_ROWS = [
    [int(bit) for bit in row] for row in (
        "0000000000000000",
        "0111000100100000",
        "0100000011000000",
        "0111000100100000",
        "0000000000000000",
        "0010010000000000",
        "0001100000000000",
        "0010010000000000")]


def test_symbol_dictionary_and_text_region_decode():
    stream = jbig2_stream(page_info(), SYMBOL_DICTIONARY,
                          TEXT_REGION)
    rows = decode_jbig2(stream, 16, 8)
    assert [list(row) for row in rows] == SYMBOL_ROWS
    # Through the PDF image path, polarity turned round.
    pdf = scanned(stream)
    assert [list(row) for row in served_rows(pdf)] == [
        [0 if pixel else 255 for pixel in row]
        for row in SYMBOL_ROWS]
    # The same dictionary in the globals stream, as producers
    # write it: the page stream carries only the text region.
    globals_data = bytearray(SYMBOL_DICTIONARY)
    globals_data[6] = 0  # page association: globals
    pdf = scanned(
        jbig2_stream(page_info(), TEXT_REGION),
        extra=b"/DecodeParms << /JBIG2Globals 31 0 R >>",
        objects={31: (b"<< /Length %d >>" % len(globals_data),
                      bytes(globals_data))})
    assert [list(row) for row in served_rows(pdf)] == [
        [0 if pixel else 255 for pixel in row]
        for row in SYMBOL_ROWS]



# Huffman-coded symbol dictionary and text region: two glyphs
# (3x4 and 4x4) in one height class, stamped side by side.
# Delta height/widths from standard tables B.4/B.2, the
# collective bitmap uncompressed (bitmap size zero) in the
# first vector and MMR-coded (the Group 4 pattern's halves,
# 8x8 each) in the second, export runs from table B.1; the
# text region states first S / delta S / delta T from tables
# B.6/B.8/B.11 and a run-coded symbol ID table (both IDs one
# bit), the procedure resuming on a byte boundary after it.
# The third vector states its delta widths from a custom
# tables segment instead. Coded with a test encoder written
# from the T.88 procedures and verified pixel for pixel
# against an independent PDF renderer's JBIG2 decoder before
# the bytes were frozen here.
HUFFMAN_DICTIONARY = bytes.fromhex(
    "000000020000000000001400010000000200000002"
    "e1c2fc00be52b25e0080")
HUFFMAN_TEXT_REGION = bytes.fromhex(
    "00000003062002010000002e000000100000000800000000"
    "00000000040011000000000002010000000000000000000000000000000000000d50")
HUFFMAN_ROWS = [
    [int(bit) for bit in row] for row in (
        "1010111100000000",
        "0100100100000000",
        "1010100100000000",
        "0100111100000000",
        "0000000000000000",
        "0000000000000000",
        "0000000000000000",
        "0000000000000000")]


def test_huffman_symbol_dictionary_and_text_region_decode():
    stream = jbig2_stream(page_info(), HUFFMAN_DICTIONARY,
                          HUFFMAN_TEXT_REGION)
    rows = decode_jbig2(stream, 16, 8)
    assert [list(row) for row in rows] == HUFFMAN_ROWS
    pdf = scanned(stream)
    assert [list(row) for row in served_rows(pdf)] == [
        [0 if pixel else 255 for pixel in row]
        for row in HUFFMAN_ROWS]
    # The same dictionary in the globals stream.
    pdf = scanned(
        jbig2_stream(page_info(), HUFFMAN_TEXT_REGION),
        extra=b"/DecodeParms << /JBIG2Globals 31 0 R >>",
        objects={31: (b"<< /Length %d >>" % len(HUFFMAN_DICTIONARY),
                      HUFFMAN_DICTIONARY)})
    assert [list(row) for row in served_rows(pdf)] == [
        [0 if pixel else 255 for pixel in row]
        for row in HUFFMAN_ROWS]


def test_huffman_mmr_collective_bitmap_decodes():
    dictionary = bytes.fromhex(
        "000000020000000000002200010000000200000002"
        "e9d5fc049b7822e8bf8d045d60bfb51193505c0040040080")
    text = bytes.fromhex(
        "00000003062002010000002e000000100000000800000000"
        "00000000040011000000000002010000000000000000000000000000000000000340")
    rows = decode_jbig2(
        jbig2_stream(page_info(), dictionary, text), 16, 8)
    # The two halves of the Group 4 pattern, stamped at x=0
    # and x=8, in T.88 polarity (1 = black).
    assert [''.join(str(pixel) for pixel in row) for row in rows] == [
        ''.join('1' if value == 0 else '0' for value in row)
        for row in EXPECTED_ROWS]


def test_huffman_custom_tables_segment_decodes():
    tables = bytes.fromhex(
        "000000023500000000000d05000000000000000486849100")
    dictionary = bytes.fromhex(
        "00000003002002000000001300310000000200000002"
        "e04400be52b25e0080")
    text = bytes.fromhex(
        "00000004062003010000002e000000100000000800000000"
        "00000000040011000000000002010000000000000000000000000000000000000d50")
    rows = decode_jbig2(
        jbig2_stream(page_info(), tables, dictionary, text), 16, 8)
    assert [list(row) for row in rows] == HUFFMAN_ROWS
    # A custom selector with no tables segment referred to is
    # refused, never read as a standard table.
    with pytest.raises(Jbig2Error, match="custom table"):
        decode_jbig2(jbig2_stream(
            page_info(), dictionary, text), 16, 8)
    # A truncated Huffman stream is refused, never padded
    # with invented integers.
    truncated = HUFFMAN_DICTIONARY[:-6]
    truncated = truncated[:7] + bytes([len(truncated) - 11]) \
        + truncated[8:]
    with pytest.raises(Jbig2Error):
        decode_jbig2(jbig2_stream(
            page_info(), truncated, HUFFMAN_TEXT_REGION), 16, 8)


# Huffman text region with refined instances (T.88 6.4.11):
# the refine flag is one plain bit, RDW/RDH/RDX/RDY and the
# refinement bitmap size come from tables B.14/B.1, then the
# arithmetic-coded refinement bitmap sits in that many bytes
# from the next byte boundary, the Huffman stream resuming
# after it. Two refined instances (growing 3x4 -> 4x5, and
# shrinking 4x4 -> 3x4 with offsets) and one unrefined stamp.
# Coded with a test encoder written from the T.88 procedures;
# the single-refined-instance form was verified pixel for
# pixel against an independent PDF renderer's JBIG2 decoder
# before freezing (that renderer does not advance past the
# stated bitmap size, so it misaligns a second instance --
# the advance here follows the procedure, not the renderer).
HUFFMAN_REFINED_TEXT_REGION = bytes.fromhex(
    "00000003062002010000003f000000100000000800000000"
    "000000000400130000ffffffff0000000301000000000000"
    "0000000000000000000000000ec100b2cc6fffebad46ddbfff8000")
HUFFMAN_REFINED_ROWS = [
    [int(bit) for bit in row] for row in (
        "1011001100001010",
        "0101001010000100",
        "1110000110001010",
        "0100001110000100",
        "1010000000000000",
        "0000000000000000",
        "0000000000000000",
        "0000000000000000")]


def test_huffman_refined_text_instances_decode():
    stream = jbig2_stream(page_info(), HUFFMAN_DICTIONARY,
                          HUFFMAN_REFINED_TEXT_REGION)
    rows = decode_jbig2(stream, 16, 8)
    assert [list(row) for row in rows] == HUFFMAN_REFINED_ROWS
    pdf = scanned(stream)
    assert [list(row) for row in served_rows(pdf)] == [
        [0 if pixel else 255 for pixel in row]
        for row in HUFFMAN_REFINED_ROWS]
    # A refinement bitmap size running past the segment is
    # refused, never read into the next segment.
    truncated = HUFFMAN_REFINED_TEXT_REGION[:-8]
    truncated = truncated[:7] + bytes([len(truncated) - 12]) \
        + truncated[8:]
    with pytest.raises(Jbig2Error):
        decode_jbig2(jbig2_stream(
            page_info(), HUFFMAN_DICTIONARY, truncated), 16, 8)


# Huffman-coded refinement/aggregate dictionary symbols
# (SDHUFF with SDREFAGG, T.88 6.5.8.2): a second dictionary
# referred to the Huffman dictionary above builds two new
# symbols from its glyphs — an aggregate stamped from three
# instances (the third refined, growing) by the text-region
# procedure under tables B.6/B.8/B.11 with fixed-length
# symbol IDs, and a single symbol re-coded against an earlier
# glyph at an offset — exports only the new pair, and a
# Huffman text region stamps both. The instance counts come
# from table B.1, delta widths from B.3, refinement deltas
# and offsets from B.15, and each refinement bitmap is
# arithmetic-coded in its stated-size block, the refinement
# contexts persisting from the aggregate's refined instance
# into the single symbol after it. Coded with a test encoder
# written from the T.88 procedures; the aggregate-only form
# was checked against an independent PDF renderer's JBIG2
# decoder before freezing (that renderer does not advance
# past a stated refinement bitmap size, so it misaligns
# whatever follows a refined instance — the advance here
# follows the procedure, not the renderer).
HUFFMAN_REFAGG_DICTIONARY = bytes.fromhex(
    "00000003002002010000002010130000000200000002"
    "e1e046000691340cc7f37f7fbe42d100ba577ffff842")
HUFFMAN_REFAGG_TEXT_REGION = bytes.fromhex(
    "00000004062003010000002f00000010000000080000"
    "00000000000004001100000000000201000000000000"
    "000000000000000000000000070010")
HUFFMAN_REFAGG_ROWS = (
    "1010111110010000", "0100100101100000",
    "1010100101100000", "0100111110010000",
    "1010100000000000", "0101000000000000",
    "1010100000000000", "0101000000000000")


def test_huffman_refinement_aggregate_dictionary_decode():
    stream = jbig2_stream(
        page_info(), HUFFMAN_DICTIONARY,
        HUFFMAN_REFAGG_DICTIONARY, HUFFMAN_REFAGG_TEXT_REGION)
    rows = decode_jbig2(stream, 16, 8)
    assert [''.join(str(pixel) for pixel in row)
            for row in rows] == list(HUFFMAN_REFAGG_ROWS)
    pdf = scanned(stream)
    assert [list(row) for row in served_rows(pdf)] == [
        [0 if pixel == '1' else 255 for pixel in row]
        for row in HUFFMAN_REFAGG_ROWS]
    # A truncated aggregate dictionary is refused, never
    # stamped at a guessed position.
    truncated = bytearray(HUFFMAN_REFAGG_DICTIONARY[:-6])
    truncated[8:12] = (len(truncated) - 12).to_bytes(4, "big")
    with pytest.raises(Jbig2Error):
        decode_jbig2(jbig2_stream(
            page_info(), HUFFMAN_DICTIONARY, bytes(truncated),
            HUFFMAN_REFAGG_TEXT_REGION), 16, 8)
    # An aggregate stating no instances, and a refined symbol
    # naming a symbol not yet decoded, are refused by name.
    for coded, message in (
            ("e1c000", "aggregate instance count"),
            ("e1c038", "not yet decoded")):
        dictionary = segment(
            3, 0,
            bytes.fromhex("10030000000100000001" + coded),
            referred=(2,))
        with pytest.raises(Jbig2Error, match=message):
            decode_jbig2(jbig2_stream(
                page_info(), HUFFMAN_DICTIONARY, dictionary),
                16, 8)


# The same machinery with the instance counts from a custom
# tables segment (SDHUFFAGGINST) and refinement template 0,
# whose two adaptive pixels follow the dictionary flags
# before the counts: an aggregate of two instances (the
# second refined) and a single refined symbol in a second
# height class, stamped side by side.
HUFFMAN_REFAGG_CUSTOM_TABLES = bytes.fromhex(
    "000000023500010000000a1200000000000000046b")
HUFFMAN_REFAGG_CUSTOM_INPUT = bytes.fromhex(
    "000000030000000000001400010000000200000002e1"
    "c2fc00be52b25e0080")
HUFFMAN_REFAGG_CUSTOM_DICTIONARY = bytes.fromhex(
    "000000040040020301000000210083ffffffff000000"
    "0200000002e1d10000580cfe3b7f7f71284084cd0fff"
    "fc42")
HUFFMAN_REFAGG_CUSTOM_TEXT_REGION = bytes.fromhex(
    "00000005062004010000002e00000010000000080000"
    "00000000000004001100000000000201000000000000"
    "0000000000000000000000000d40")
HUFFMAN_REFAGG_CUSTOM_ROWS = (
    "1011111010010000", "0101001001010000",
    "1011001000100000", "0101111001010000",
    "0000000010010000", "0000000000000000",
    "0000000000000000", "0000000000000000")


def test_huffman_refagg_custom_table_template0_decode():
    stream = jbig2_stream(
        page_info(), HUFFMAN_REFAGG_CUSTOM_TABLES,
        HUFFMAN_REFAGG_CUSTOM_INPUT,
        HUFFMAN_REFAGG_CUSTOM_DICTIONARY,
        HUFFMAN_REFAGG_CUSTOM_TEXT_REGION)
    rows = decode_jbig2(stream, 16, 8)
    assert [''.join(str(pixel) for pixel in row)
            for row in rows] == list(HUFFMAN_REFAGG_CUSTOM_ROWS)
    # The custom aggregate table referred to but missing is
    # refused, never read as a standard table.
    with pytest.raises(Jbig2Error, match="custom table"):
        decode_jbig2(jbig2_stream(
            page_info(), HUFFMAN_REFAGG_CUSTOM_INPUT,
            HUFFMAN_REFAGG_CUSTOM_DICTIONARY,
            HUFFMAN_REFAGG_CUSTOM_TEXT_REGION), 16, 8)


def test_symbol_machinery_beyond_the_slice_refused():
    # A text region referring to a dictionary that is not there.
    orphan = bytearray(TEXT_REGION)
    orphan[6] = 9  # referred-to segment number
    with pytest.raises(Jbig2Error, match="not a decoded"):
        decode_jbig2(jbig2_stream(
            page_info(), SYMBOL_DICTIONARY, bytes(orphan)), 16, 8)


# Text regions beyond the bottom-left, one-row-strip form: strip
# heights 4, 2 and 8 with an in-strip T offset per instance, the
# top-left, bottom-right and top-right reference corners, and
# transposed regions. Delta T is in strip units. Coded with the
# same test encoder and verified pixel for pixel against an
# independent PDF renderer's JBIG2 decoder before freezing.
TEXT_REGION_VARIANTS = [
    # Strip height 4, top-left corner.
    ("000000030620020100000020000000100000000800000000"
     "0000000004001800000003a91bd7566c1f000000",
     (".###............", ".#..............",
      ".####..#........", ".....##.........",
      "....#..#........", ".........#..#...",
      "..........##....", ".........#..#...")),
    # Strip height 2, bottom-right corner.
    ("000000030620020100000020000000100000000800000000"
     "0000000004002400000003c404805cd15f000000",
     ("..........#..#..", "......###..##...",
      "......#...#..#..", "......###.......",
      "....#..#........", ".....##.........",
      "....#..#........", "................")),
    # Transposed, strip height 8, top-right corner.
    ("000000030620020100000020000000100000000800000000"
     "0000000004007c00000003a90bb2323077000000",
     ("................", ".###............",
      ".#..............", ".###.#..#.......",
      "...#..##........", "....##..#.......",
      "...#..#.........", "................")),
    # Transposed, bottom-left corner, one-row strips.
    ("00000003062002010000001f000000100000000800000000"
     "0000000004004000000003ae859a813f000000",
     ("................", "................",
      "................", "................",
      "................", "...###..........",
      "...#.....#..#...", "...###....##....")),
]


def test_text_region_strips_corners_transposed_decode():
    for segment_hex, expected in TEXT_REGION_VARIANTS:
        stream = jbig2_stream(
            page_info(), SYMBOL_DICTIONARY,
            bytes.fromhex(segment_hex))
        rows = decode_jbig2(stream, 16, 8)
        assert [''.join('#' if v else '.' for v in row)
                for row in rows] == list(expected)


# Halftone regions: a pattern dictionary of four 2x2 patterns
# (blank, checker, three-quarter, solid) and a 4x2 grid of gray
# values [[0, 1, 2, 3], [3, 2, 1, 0]] coded as Gray-coded
# bitplanes, most significant first. Coded with the same test
# encoder (arithmetic) and an independent Group 4 encoder (MMR),
# and verified pixel for pixel against an independent PDF
# renderer's JBIG2 decoder before freezing — rotated grid and
# negative origin included. The skip-mask vector is the
# exception: that renderer paints it wrong, so it rests on the
# T.88 6.6.5.1 mask procedure (cells whose pattern falls
# entirely outside the region are not coded and read as 0).
PATTERN_DICTIONARY_MMR = bytes.fromhex(
    "000000021000010000000f010202000000032e88ed820a002002")
HALFTONE_MMR = bytes.fromhex(
    "000000031620020100000031000000100000000800000000"
    "0000000004010000000400000002000000000000000002000000"
    "0a105001001004bc004004")
PATTERN_DICTIONARY_ARITHMETIC = bytes.fromhex(
    "000000021000010000000d0002020000000339adfe8effac")
HALFTONE_ARITHMETIC = bytes.fromhex(
    "00000003162002010000002b000000100000000800000000"
    "0000000004000000000400000002000000000000000002000000"
    "35259affac")
HALFTONE_ROWS = (
    "..#.####........", "...##.##........",
    "#####...........", "###..#..........",
    "................", "................",
    "................", "................")


def test_halftone_regions_decode():
    for dictionary, region in (
            (PATTERN_DICTIONARY_MMR, HALFTONE_MMR),
            (PATTERN_DICTIONARY_ARITHMETIC, HALFTONE_ARITHMETIC),
            (PATTERN_DICTIONARY_MMR, HALFTONE_ARITHMETIC),
            (PATTERN_DICTIONARY_ARITHMETIC, HALFTONE_MMR)):
        stream = jbig2_stream(page_info(), dictionary, region)
        rows = decode_jbig2(stream, 16, 8)
        assert [''.join('#' if v else '.' for v in row)
                for row in rows] == list(HALFTONE_ROWS)
    # Through the PDF image path, polarity turned round.
    pdf = scanned(jbig2_stream(
        page_info(), PATTERN_DICTIONARY_MMR, HALFTONE_MMR))
    assert [list(row) for row in served_rows(pdf)] == [
        [0 if pixel == '#' else 255 for pixel in row]
        for row in HALFTONE_ROWS]
    # The dictionary in the globals stream, as producers may
    # write it: the page stream carries only the region.
    globals_data = bytearray(PATTERN_DICTIONARY_MMR)
    globals_data[6] = 0  # page association: globals
    pdf = scanned(
        jbig2_stream(page_info(), HALFTONE_MMR),
        extra=b"/DecodeParms << /JBIG2Globals 31 0 R >>",
        objects={31: (b"<< /Length %d >>" % len(globals_data),
                      bytes(globals_data))})
    assert [list(row) for row in served_rows(pdf)] == [
        [0 if pixel == '#' else 255 for pixel in row]
        for row in HALFTONE_ROWS]


def test_halftone_rotated_grid_and_skip_mask():
    # The same MMR halftone with grid vector (512, 256): each
    # column steps two pixels right and one up, each row one
    # right and two down.
    rotated = bytearray(HALFTONE_MMR)
    rotated[12 + 36:12 + 38] = (256).to_bytes(2, "big")
    stream = jbig2_stream(
        page_info(), PATTERN_DICTIONARY_MMR, bytes(rotated))
    rows = decode_jbig2(stream, 16, 8)
    assert [''.join('#' if v else '.' for v in row)
            for row in rows] == [
        "...#.#..........", "...##.#.........",
        ".###............", ".##.............",
        "................", "................",
        "................", "................"]
    # Skip mask: a 6x3 grid of the solid pattern starting two
    # cells left and one cell above the region; the cells that
    # fall entirely outside are not coded in the bitplanes.
    skip_region = bytes.fromhex(
        "00000003162002010000002b000000100000000800000000"
        "0000000004080000000600000003fffffc00fffffe0002000000"
        "fcad8dffac")
    stream = jbig2_stream(
        page_info(), PATTERN_DICTIONARY_ARITHMETIC, skip_region)
    rows = decode_jbig2(stream, 16, 8)
    assert [''.join('#' if v else '.' for v in row)
            for row in rows] == [
        "########........", "########........",
        "########........", "########........",
        "................", "................",
        "................", "................"]


def test_halftone_machinery_beyond_the_slice_refused():
    # A halftone region referring to a dictionary that is not
    # there, an intermediate halftone region, and a skip mask
    # beside MMR coding (which T.88 forbids): refused by name.
    orphan = bytearray(HALFTONE_MMR)
    orphan[6] = 9  # referred-to segment number
    with pytest.raises(Jbig2Error, match="pattern dictionary"):
        decode_jbig2(jbig2_stream(
            page_info(), PATTERN_DICTIONARY_MMR,
            bytes(orphan)), 16, 8)
    intermediate = bytearray(HALFTONE_MMR)
    intermediate[4] = 20  # intermediate halftone region type
    # An intermediate region paints nothing itself: alone, the
    # stream paints nothing and is refused; beside a painting
    # region it is kept, unpainted, as refinement reference.
    with pytest.raises(Jbig2Error, match="paints nothing"):
        decode_jbig2(jbig2_stream(
            page_info(), PATTERN_DICTIONARY_MMR,
            bytes(intermediate)), 16, 8)
    rows = decode_jbig2(jbig2_stream(
        page_info(), PATTERN_DICTIONARY_MMR, bytes(intermediate),
        generic_region(number=4)), 16, 8)
    # EXPECTED_ROWS is PNG polarity; decode_jbig2 is T.88's.
    assert [list(row) for row in rows] == [
        [0 if pixel else 1 for pixel in row]
        for row in EXPECTED_ROWS]
    mmr_skip = bytearray(HALFTONE_MMR)
    mmr_skip[12 + 17] |= 0x08  # HENABLESKIP beside HMMR
    with pytest.raises(Jbig2Error, match="skip mask"):
        decode_jbig2(jbig2_stream(
            page_info(), PATTERN_DICTIONARY_MMR,
            bytes(mmr_skip)), 16, 8)


# Generic refinement regions: an intermediate generic region's
# bitmap (a repeated glyph-like tile, so refinement contexts
# recur) re-coded into a corrected bitmap under refinement
# template 0 (nominal and moved adaptive pixels) and template 1.
# Coded with the same test encoder and verified pixel for pixel
# against an independent PDF renderer's JBIG2 decoder before
# freezing; that renderer does not read the non-lossless
# immediate refinement type (41) at all, so the vectors carry
# the lossless type (42) and both types decode here.
REFINEMENT_REFERENCE = bytes.fromhex(
    "000000022400010000002f000000180000000c000000000000000004"
    "0003fffdff02fefefe3e0267472facccd1fd567cef6755b61f4e1507"
    "ffac")
REFINEMENT_TEMPLATE0 = bytes.fromhex(
    "000000032a20020100000037000000180000000c0000000000000000"
    "0400ffffffffb7e74c9612e1f2692907455a595e1267ae7969467d9e"
    "023afd00d4be48babcffac")
REFINEMENT_TEMPLATE0_MOVED = bytes.fromhex(
    "000000032a20020100000036000000180000000c0000000000000000"
    "0400feff0201be41504cd18148525f265c96f26c92778ad4af1ebd6c"
    "4086ca0eb6906866ffac")
REFINEMENT_TEMPLATE1 = bytes.fromhex(
    "000000032a20020100000032000000180000000c0000000000000000"
    "0401b7e74c9330a40f002989595175ba885680bade55218365504c99"
    "a0903e12ffac")
REFINEMENT_ROWS = (
    "#.#.....##....###...#...",
    "........#.....#.....#.#.",
    ".#..#...#.......#......#",
    "##..####..##.#..####..##",
    ".....#.##.....#.....#..#",
    "#.#.....#...........#...",
    "....#.....#..#..##....#.",
    "##..####..####..####..##",
    "..#.....#.....#.....#...",
    "..#..##.#...#.#.....#...",
    "...##.#...##...#...#..#.",
    "#...####..####..###..###")


def test_refinement_regions_decode():
    for region in (REFINEMENT_TEMPLATE0,
                   REFINEMENT_TEMPLATE0_MOVED,
                   REFINEMENT_TEMPLATE1):
        stream = jbig2_stream(
            page_info(24, 12), REFINEMENT_REFERENCE, region)
        rows = decode_jbig2(stream, 24, 12)
        assert [''.join('#' if v else '.' for v in row)
                for row in rows] == list(REFINEMENT_ROWS)
    # The non-lossless immediate type (41) and an intermediate
    # refinement region feeding a second refinement decode the
    # same way.
    immediate = bytearray(REFINEMENT_TEMPLATE1)
    immediate[4] = 41
    rows = decode_jbig2(jbig2_stream(
        page_info(24, 12), REFINEMENT_REFERENCE,
        bytes(immediate)), 24, 12)
    assert [''.join('#' if v else '.' for v in row)
            for row in rows] == list(REFINEMENT_ROWS)


# Refinement typical prediction (TPGRON): each row's SLTP bit
# toggles LTP; while it is 1, pixels whose 3x3 reference
# neighbourhood is uniform arrive uncoded with that value.
# The reference is checkerboard-framed blocks (so border
# neighbourhoods are never uniform), the target differs only
# where the neighbourhood is not uniform, and LTP alternates
# 110010110100 over the rows. Coded with the test encoder
# under the T.88 6.3.5.6 procedure (SLTP under the reused
# context whose only set pixel is the reference centre,
# figures 14-15). The independent renderer used for the other
# vectors decodes template 1's TPGRON bit under a different
# context than figure 15 states, so these vectors rest on the
# procedure text instead of that renderer.
TPGRON_REFERENCE = bytes.fromhex(
    "0000000224000100000039000000180000000c000000000000000004"
    "0003fffdff02fefefe1d67468e869b517b9bfc0d2e7341d15233abb0"
    "e06040ce641736ec963fffac")
TPGRON_TEMPLATE1 = bytes.fromhex(
    "000000032a2002010000003a000000180000000c0000000000000000"
    "0403ee3cf776a604d5218cd9a5922ff28e5e88479cc1aa469e365f7"
    "2e6decae8c20422c2c5a4b4afffac")
TPGRON_TEMPLATE0 = bytes.fromhex(
    "000000032a2002010000003c000000180000000c0000000000000000"
    "0402ffffffffee3cf77ae6e75c35df54ea1b8190d4d7bb787795527"
    "38fa3e31bb1ba20b7fbb30b5e47b8ffac")
TPGRON_ROWS = (
    "##.#..###..#.#...#.#...#",
    ".##.#.#.#.#.##.##.###.#.",
    ".#......####.#..#.##.#..",
    "......#####.....#######.",
    "#.....#.####....#.######",
    "#......#######....##.###",
    ".#####.#..#.#.#.#.#..#.#",
    ".#####.#....####.#...##.",
    "...####......###.....#.#",
    ".####..#.##.###.......##",
    ".#.##.#......#.#.####..#",
    "#.##..#.###...#.###..#..")


def test_refinement_typical_prediction_decodes():
    for region in (TPGRON_TEMPLATE0, TPGRON_TEMPLATE1):
        rows = decode_jbig2(jbig2_stream(
            page_info(24, 12), TPGRON_REFERENCE, region), 24, 12)
        assert [''.join('#' if v else '.' for v in row)
                for row in rows] == list(TPGRON_ROWS)


def test_refinement_machinery_beyond_the_slice_refused():
    # A reference that is not there, and an adaptive current
    # pixel below the current row: refused by name, never
    # painted at a guess.
    orphan = bytearray(REFINEMENT_TEMPLATE1)
    orphan[6] = 9  # referred-to segment number
    with pytest.raises(Jbig2Error, match="intermediate region"):
        decode_jbig2(jbig2_stream(
            page_info(24, 12), REFINEMENT_REFERENCE,
            bytes(orphan)), 24, 12)
    below = bytearray(REFINEMENT_TEMPLATE0)
    below[12 + 18 + 1] = 1  # current adaptive pixel at (255, 1)
    with pytest.raises(Jbig2Error, match="out of field"):
        decode_jbig2(jbig2_stream(
            page_info(24, 12), REFINEMENT_REFERENCE,
            bytes(below)), 24, 12)


# Refined text instances (SBREFINE): a stamped bitmap re-coded
# against its dictionary symbol. The dictionary holds a 4x3 and
# a 5x5 glyph; each text region stamps the 5x5 refined, then
# the 4x3 plain, so the cursor advance over the refined size is
# checked too. Coded with the same test encoder and verified
# pixel for pixel against an independent PDF renderer's JBIG2
# decoder before freezing: the reference pixel for the refined
# bitmap's (x, y) sits at (x - (floor(delta/2) + offset), ...),
# established with growing, shrinking and offset instances.
REFINED_DICTIONARY = bytes.fromhex(
    "000000020000000000001e000003fffdff02fefefe"
    "000000020000000266007f5f862a4f491f000000")
REFINED_TEXT_VARIANTS = [
    # Template 1, growing 5x5 to 7x7 (deltas +2/+2, offsets
    # -1/-1), plain instance after it at x=9.
    ("000000030620020100000026000000100000000800000000"
     "0000000004801200000002a8ee097a5bee65be620606c5000000",
     (".#.....#.##.....",
      "..#.#.#....#....",
      "...###...#..#...",
      ".#.#.#.#........",
      "...#............",
      "..#..##.........",
      ".#..#..#........",
      "................")),
    # Template 0 with its adaptive pixels stated, same size
    # 5x5, plain instance at x=7.
    ("000000030620020100000027000000100000000800000000"
     "00000000040012ffffffff00000002a8ee6676f1ca8e0b87000000",
     ("..##...##.......",
      ".#..#....#......",
      "...#...#..#.....",
      ".##..#..........",
      "...##...........",
      "................",
      "................",
      "................")),
    # Template 1, shrinking 5x5 to 3x4 (deltas -2/-1, offsets
    # 0/+1), plain instance at x=5.
    ("000000030620020100000021000000100000000800000000"
     "0000000004801200000002a8eca03de7311f1b0000",
     (".##..##.........",
      "..#....#........",
      ".#.#.#..#.......",
      "..##............",
      "................",
      "................",
      "................",
      "................")),
]


def test_refined_text_instances_decode():
    for segment_hex, expected in REFINED_TEXT_VARIANTS:
        stream = jbig2_stream(
            page_info(), REFINED_DICTIONARY,
            bytes.fromhex(segment_hex))
        rows = decode_jbig2(stream, 16, 8)
        assert [''.join('#' if v else '.' for v in row)
                for row in rows] == list(expected)
    # A template-0 refined region whose adaptive pixels are cut
    # off is refused, never stamped at a guess.
    truncated = bytes.fromhex(REFINED_TEXT_VARIANTS[1][0])
    data = truncated[12:12 + 17 + 2 + 2]  # flags + half the AT
    with pytest.raises(Jbig2Error, match="truncated"):
        decode_jbig2(jbig2_stream(
            page_info(), REFINED_DICTIONARY,
            segment(3, 6, data, referred=(2,))), 16, 8)


# Refinement/aggregate dictionary symbols (SDREFAGG): a second
# dictionary referred to the first builds two new symbols from
# its glyphs — an aggregate stamped from three instances (one
# of them refined, growing) and a single symbol re-coded
# against an earlier glyph at an offset — exports only the new
# pair, and a text region stamps both. Coded with the same
# test encoder and verified pixel for pixel against an
# independent PDF renderer's JBIG2 decoder before freezing, in
# both refinement templates (template 0's adaptive pixels
# stated after the generic ones). The aggregate's strip ends
# with the out-of-band delta S even though the instance count
# is already reached: the text procedure checks the count only
# between strips, so a decoder that stops at the count loses
# sync with the symbols and export runs that follow.
REFAGG_DICTIONARIES = [
    # Refinement template 1.
    "00000003002002010000002b100203fffdff02fefefe0000"
    "0002000000026517179ceb25d499f4a4e5e0a0a97263bf00"
    "00000000000000",
    # Refinement template 0, adaptive pixels (-2, 0) and (2, 0).
    "00000003002002010000002f000203fffdff02fefefefe00"
    "020000000002000000026517179ceb25d49a059fdb7282a5"
    "ca9eff0000000000000000",
]
REFAGG_TEXT_REGION = bytes.fromhex(
    "00000004062003010000001c000000100000000800000000"
    "0000000004001000000002c424923f00")
REFAGG_ROWS = (
    "................",
    ".#..###.###.....",
    "..##.#.#.#......",
    ".#..###.###.....",
    "..###...........",
    "..#..#..........",
    ".###.#..........",
    ".#.##...........")


def test_refinement_aggregate_dictionary_symbols_decode():
    for dictionary_hex in REFAGG_DICTIONARIES:
        stream = jbig2_stream(
            page_info(), SYMBOL_DICTIONARY,
            bytes.fromhex(dictionary_hex), REFAGG_TEXT_REGION)
        rows = decode_jbig2(stream, 16, 8)
        assert [''.join('#' if v else '.' for v in row)
                for row in rows] == list(REFAGG_ROWS)
    # The aggregate dictionary referred to a dictionary that
    # is not there is refused, never stamped at a guess.
    orphan = bytearray(bytes.fromhex(REFAGG_DICTIONARIES[0]))
    orphan[6] = 9  # referred-to segment number
    with pytest.raises(Jbig2Error, match="not a decoded"):
        decode_jbig2(jbig2_stream(
            page_info(), bytes(orphan), REFAGG_TEXT_REGION), 16, 8)
