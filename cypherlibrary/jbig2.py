"""JBIG2 (ITU-T T.88) decoding for scanned PDF images, first slice.

A scanned book's pages are often bilevel JBIG2 images
(``JBIG2Decode`` in PDF). This module decodes the embedded
organisation PDF carries — a sequence of segments, no file header,
shared segments possibly in a separate globals stream — for the
subset that needs no arithmetic coder: a page information segment
plus immediate generic regions coded with MMR (the Group 4 fax
coding, decoded by :mod:`cypherlibrary.ccitt`), combined onto the
page with the five combination operators over the page's default
pixel value. Rows come back as bytearrays of 0/1 with 1 = black,
the T.88 convention; turning that into PDF sample polarity is the
caller's job.

Everything else JBIG2 defines — arithmetic-coded generic regions,
symbol dictionaries and text regions (the usual scanned-text
encoding), pattern dictionaries and halftone regions, refinement
regions — raises :class:`Jbig2Error` rather than guessing, so the
reader drops such an image instead of showing a wrong page. The
segment parser is the shared foundation those later slices build
on: it validates every header field it walks over, including in a
globals stream whose segments this slice does not use.

The input is hostile: segment counts, referred-to counts, region
sizes and the page size are all bounded by the caller's stated
dimensions before anything is allocated, a segment whose data runs
past the stream is refused, and an unknown-length segment (only an
immediate generic region may state one) is refused rather than
swallowing whatever follows it.
"""

from __future__ import annotations

from .ccitt import CcittError, decode_ccitt


class Jbig2Error(ValueError):
    """The JBIG2 stream does not decode as claimed, or uses a part
    of T.88 this module does not decode yet."""


# Segment types (T.88 table 33) this slice knows by name.
_SYMBOL_DICTIONARY = 0
_INTERMEDIATE_TEXT_REGION = 4
_IMMEDIATE_TEXT_REGION = 6
_IMMEDIATE_LOSSLESS_TEXT_REGION = 7
_PATTERN_DICTIONARY = 16
_INTERMEDIATE_HALFTONE_REGION = 20
_IMMEDIATE_HALFTONE_REGION = 22
_IMMEDIATE_LOSSLESS_HALFTONE_REGION = 23
_INTERMEDIATE_GENERIC_REGION = 36
_IMMEDIATE_GENERIC_REGION = 38
_IMMEDIATE_LOSSLESS_GENERIC_REGION = 39
_INTERMEDIATE_GENERIC_REFINEMENT_REGION = 40
_IMMEDIATE_GENERIC_REFINEMENT_REGION = 41
_IMMEDIATE_LOSSLESS_GENERIC_REFINEMENT_REGION = 42
_PAGE_INFORMATION = 48
_END_OF_PAGE = 49
_END_OF_STRIPE = 50
_END_OF_FILE = 51
_PROFILES = 52
_TABLES = 53
_EXTENSION = 62

# Segments that paint (or prepare painting) with machinery this
# slice does not decode. Meeting one means the page would come out
# wrong, so the whole image is refused, never partially shown.
_UNSUPPORTED_PAINTING = {
    _SYMBOL_DICTIONARY: "symbol dictionary",
    _INTERMEDIATE_TEXT_REGION: "text region",
    _IMMEDIATE_TEXT_REGION: "text region",
    _IMMEDIATE_LOSSLESS_TEXT_REGION: "text region",
    _PATTERN_DICTIONARY: "pattern dictionary",
    _INTERMEDIATE_HALFTONE_REGION: "halftone region",
    _IMMEDIATE_HALFTONE_REGION: "halftone region",
    _IMMEDIATE_LOSSLESS_HALFTONE_REGION: "halftone region",
    _INTERMEDIATE_GENERIC_REFINEMENT_REGION: "refinement region",
    _IMMEDIATE_GENERIC_REFINEMENT_REGION: "refinement region",
    _IMMEDIATE_LOSSLESS_GENERIC_REFINEMENT_REGION:
        "refinement region",
    _TABLES: "custom Huffman tables",
}

_MAX_SEGMENTS = 4096
_MAX_REFERRED = 4096
_UNKNOWN_LENGTH = 0xFFFFFFFF
_UNKNOWN_HEIGHT = 0xFFFFFFFF


class _Segment:
    __slots__ = ("number", "type", "page", "referred", "data")

    def __init__(self, number, type_, page, referred, data):
        self.number = number
        self.type = type_
        self.page = page
        self.referred = referred
        self.data = data


def _parse_segments(data: bytes) -> list[_Segment]:
    """Walk an embedded-organisation segment sequence, validating
    each header (T.88 7.2): four-byte segment number, flags byte
    (type in the low six bits, page-association size in bit 6),
    referred-to count/retention flags (short form, or the long form
    when the count field reads 7), referred-to segment numbers
    sized by this segment's own number, page association, and a
    four-byte data length the stream must actually hold."""
    segments: list[_Segment] = []
    pos = 0
    while pos < len(data):
        if len(segments) >= _MAX_SEGMENTS:
            raise Jbig2Error("too many JBIG2 segments")
        if len(data) - pos < 11:  # smallest possible header
            raise Jbig2Error("truncated JBIG2 segment header")
        number = int.from_bytes(data[pos:pos + 4], "big")
        if number == 0:
            raise Jbig2Error("JBIG2 segment number zero")
        flags = data[pos + 4]
        type_ = flags & 0x3F
        rtscarf = data[pos + 5]
        offset = pos + 6
        if rtscarf >> 5 == 7:  # long form: 29-bit count + bitmap
            if len(data) - pos < 9:
                raise Jbig2Error("truncated JBIG2 segment header")
            count = int.from_bytes(data[pos + 5:pos + 9],
                                   "big") & 0x1FFFFFFF
            offset = pos + 9 + (count + 1) // 8
        else:
            count = rtscarf >> 5
        if count > _MAX_REFERRED:
            raise Jbig2Error("too many referred-to JBIG2 segments")
        referred_size = 1 if number <= 256 else 2 if number <= 65536 \
            else 4
        page_size = 4 if flags & 0x40 else 1
        header_end = offset + count * referred_size + page_size + 4
        if header_end > len(data):
            raise Jbig2Error("truncated JBIG2 segment header")
        referred = [
            int.from_bytes(
                data[offset + i * referred_size:
                     offset + (i + 1) * referred_size], "big")
            for i in range(count)
        ]
        offset += count * referred_size
        page = int.from_bytes(data[offset:offset + page_size], "big")
        offset += page_size
        length = int.from_bytes(data[offset:offset + 4], "big")
        offset += 4
        if length == _UNKNOWN_LENGTH:
            raise Jbig2Error(
                "JBIG2 segment of unknown length is not decoded")
        if offset + length > len(data):
            raise Jbig2Error("JBIG2 segment data runs past the stream")
        segments.append(_Segment(number, type_, page, referred,
                                 data[offset:offset + length]))
        pos = offset + length
    return segments


def _combine(page: list[bytearray], region: list[bytearray],
             x: int, y: int, operator: int) -> None:
    """Paint ``region`` onto ``page`` at (x, y), clipped to the
    page, under a T.88 combination operator: 0 OR, 1 AND, 2 XOR,
    3 XNOR, 4 REPLACE."""
    height = len(page)
    width = len(page[0]) if height else 0
    for row_at, region_row in enumerate(region):
        target_y = y + row_at
        if not 0 <= target_y < height:
            continue
        page_row = page[target_y]
        for col_at, pixel in enumerate(region_row):
            target_x = x + col_at
            if not 0 <= target_x < width:
                continue
            current = page_row[target_x]
            if operator == 0:
                page_row[target_x] = current | pixel
            elif operator == 1:
                page_row[target_x] = current & pixel
            elif operator == 2:
                page_row[target_x] = current ^ pixel
            elif operator == 3:
                page_row[target_x] = 1 ^ (current ^ pixel)
            else:  # REPLACE, validated by the caller
                page_row[target_x] = pixel


def _generic_region(segment: _Segment, page_width: int,
                    page_height: int) -> tuple[list[bytearray],
                                                int, int, int]:
    """One immediate generic region segment (T.88 7.4.6): region
    information (size, position, combination operator), generic
    flags, then the coded bitmap. Only the MMR coding is decoded
    here; arithmetic coding raises, naming the limit."""
    data = segment.data
    if len(data) < 18:
        raise Jbig2Error("truncated JBIG2 generic region")
    width = int.from_bytes(data[0:4], "big")
    height = int.from_bytes(data[4:8], "big")
    x = int.from_bytes(data[8:12], "big")
    y = int.from_bytes(data[12:16], "big")
    operator = data[16] & 0x07
    if operator > 4:
        raise Jbig2Error("bad JBIG2 combination operator")
    if width == 0 or height == 0 \
            or width > page_width or height > page_height \
            or x > page_width or y > page_height:
        raise Jbig2Error("JBIG2 generic region outside the page")
    flags = data[17]
    if not flags & 0x01:
        raise Jbig2Error(
            "arithmetic-coded JBIG2 generic region is not decoded yet")
    try:
        rows = decode_ccitt(data[18:], width, height, k=-1)
    except CcittError as error:
        raise Jbig2Error(str(error)) from error
    return rows, x, y, operator


def decode_jbig2(data: bytes, width: int, height: int,
                 globals_data: bytes = b"") -> list[bytearray]:
    """Decode a PDF ``JBIG2Decode`` stream to ``height`` rows of
    ``width`` pixels (1 = black, 0 = white, T.88 polarity).

    ``width``/``height`` are the image dictionary's stated size,
    which caps everything the stream may claim: the page
    information segment must agree (its height may be the unknown
    striped value, in which case the stated height stands), and no
    region may exceed the page. ``globals_data`` is the decoded
    ``/JBIG2Globals`` stream when present; its segment headers are
    validated, but this slice paints only from the page's own
    segments, so a page segment referring into the globals (a
    symbol dictionary, typically) is refused by name.
    """
    if width <= 0 or height <= 0:
        raise Jbig2Error("JBIG2 image has no size")
    if globals_data:
        _parse_segments(globals_data)  # validated, not painted from
    segments = _parse_segments(data)
    page: list[bytearray] | None = None
    painted = False
    for segment in segments:
        if segment.type == _PAGE_INFORMATION:
            if page is not None:
                raise Jbig2Error("second JBIG2 page in one image")
            if len(segment.data) != 19:
                raise Jbig2Error("bad JBIG2 page information segment")
            page_width = int.from_bytes(segment.data[0:4], "big")
            page_height = int.from_bytes(segment.data[4:8], "big")
            if page_width != width or page_height not in (
                    height, _UNKNOWN_HEIGHT):
                raise Jbig2Error(
                    "JBIG2 page size disagrees with the image header")
            default_pixel = 1 if segment.data[16] & 0x04 else 0
            page = [bytearray([default_pixel]) * width
                    for _ in range(height)]
        elif segment.type in (_IMMEDIATE_GENERIC_REGION,
                              _IMMEDIATE_LOSSLESS_GENERIC_REGION):
            if page is None:
                raise Jbig2Error(
                    "JBIG2 region before its page information")
            if segment.referred:
                raise Jbig2Error(
                    "JBIG2 generic region referring to other segments "
                    "is not decoded yet")
            rows, x, y, operator = _generic_region(
                segment, width, height)
            _combine(page, rows, x, y, operator)
            painted = True
        elif segment.type in (_END_OF_PAGE, _END_OF_FILE,
                              _END_OF_STRIPE, _PROFILES, _EXTENSION):
            continue  # bookkeeping; nothing paints
        elif segment.type in _UNSUPPORTED_PAINTING:
            raise Jbig2Error(
                f"JBIG2 {_UNSUPPORTED_PAINTING[segment.type]} "
                "is not decoded yet")
        elif segment.type == _INTERMEDIATE_GENERIC_REGION:
            raise Jbig2Error(
                "JBIG2 intermediate generic region is not decoded yet")
        else:
            raise Jbig2Error(
                f"unknown JBIG2 segment type {segment.type}")
    if page is None:
        raise Jbig2Error("JBIG2 stream has no page information")
    if not painted:
        raise Jbig2Error("JBIG2 stream paints nothing")
    return page
