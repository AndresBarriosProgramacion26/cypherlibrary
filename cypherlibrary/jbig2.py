"""JBIG2 (ITU-T T.88) decoding for scanned PDF images, first slice.

A scanned book's pages are often bilevel JBIG2 images
(``JBIG2Decode`` in PDF). This module decodes the embedded
organisation PDF carries — a sequence of segments, no file header,
shared segments possibly in a separate globals stream — for the
a page information segment plus immediate generic regions, coded
either with MMR (the Group 4 fax coding, decoded by
:mod:`cypherlibrary.ccitt`) or with the MQ arithmetic coder under
generic templates 0-3 and the adaptive-template pixels the segment
states — twelve of them under the extended template (T.88
amendment 2, template 0 only, where twelve of the sixteen context
pixels may move instead of four) — with typical prediction (a row
may repeat the row above instead of coding every pixel), combined
onto the page with the five combination operators over the page's
default pixel value. Rows come back as bytearrays
of 0/1 with 1 = black, the T.88 convention; turning that into PDF
sample polarity is the caller's job.

Arithmetic-coded symbol dictionaries and text regions — the
usual scanned-text encoding, dictionary in the globals stream or
the page stream — decode too, in every reference corner, with
strips of 1, 2, 4 or 8 rows, transposed or not, refined
instances included (a stamped bitmap re-coded against its
dictionary symbol, growing, shrinking or offset), and so do
refinement/aggregate dictionary symbols: a new symbol re-coded
against an earlier one, or built by stamping several earlier
symbols (refined instances included) into one bitmap. Pattern
dictionaries and halftone regions decode too — MMR or arithmetic
collective patterns and Gray-coded gray-scale bitplanes on a
grid at any offset or angle, with the skip mask for cells that
fall entirely outside the region. Generic refinement regions
decode too — a region re-coded against an intermediate region's
bitmap (generic, text, halftone or refinement) under refinement
templates 0 (thirteen context pixels, two of them adaptive, one
in each bitmap) and 1 (ten), typical prediction included (a row
may leave every pixel whose 3x3 reference neighbourhood is
uniform uncoded, taking that uniform value).
Huffman-coded symbol dictionaries and text regions decode
too — the standard tables B.1 to B.15, custom tables from
tables segments, collective bitmaps MMR-coded or
uncompressed, the run-coded symbol ID table a Huffman
text region carries, and refined instances in a Huffman text
region (the refinement bitmap arithmetic-coded in its own
stated-size block after a byte boundary), and Huffman coding
combined with refinement/aggregate dictionary symbols too: the
instance count comes from the selected aggregate table, symbol
IDs are plain fixed-length fields, an aggregate stamps its
instances by the text-region procedure under the standard
tables T.88 names for it, and a single refined symbol states
its reference offsets and bitmap size before the same kind of
stated-size arithmetic refinement block.

The input is hostile: segment counts, referred-to counts, region
sizes and the page size are all bounded by the caller's stated
dimensions before anything is allocated, a segment whose data runs
past the stream is refused, and an unknown-length segment (only an
immediate generic region may state one) is refused rather than
swallowing whatever follows it.
"""

from __future__ import annotations

from .ccitt import CcittError, decode_ccitt, decode_ccitt_prefix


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

_UNSUPPORTED_PAINTING = {}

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


# --- MQ arithmetic decoder (T.88 annex G) ---------------------------
#
# The probability-estimation table: for each of the 47 states, the
# LPS interval size Qe, the next state after an MPS / an LPS, and
# whether an LPS swaps which symbol is the MPS. A context starts in
# state 0 with MPS 0.
_QE = (
    0x5601, 0x3401, 0x1801, 0x0AC1, 0x0521, 0x0221, 0x5601, 0x5401,
    0x4801, 0x3801, 0x3001, 0x2401, 0x1C01, 0x1601, 0x5601, 0x5401,
    0x5101, 0x4801, 0x3801, 0x3401, 0x3001, 0x2801, 0x2401, 0x2201,
    0x1C01, 0x1801, 0x1601, 0x1401, 0x1201, 0x1101, 0x0AC1, 0x09C1,
    0x08A1, 0x0521, 0x0441, 0x02A1, 0x0221, 0x0141, 0x0111, 0x0085,
    0x0049, 0x0025, 0x0015, 0x0009, 0x0005, 0x0001, 0x5601,
)
_NMPS = (
    1, 2, 3, 4, 5, 38, 7, 8, 9, 10, 11, 12, 13, 29, 15, 16,
    17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30,
    31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44,
    45, 45, 46,
)
_NLPS = (
    1, 6, 9, 12, 29, 33, 6, 14, 14, 14, 17, 18, 20, 21, 14, 14,
    15, 16, 17, 18, 19, 19, 20, 21, 22, 23, 24, 25, 26, 27,
    28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41,
    42, 43, 46,
)
_SWITCH = (
    1, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 1, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)


class _MqDecoder:
    """The MQ binary arithmetic decoder over one coded stream.

    The code register holds the complement of the coded value
    (the software convention of T.88 annex F): bytes enter it
    complemented, so the MPS interval is the lower one and the
    comparison against the interval size needs no subtraction
    first. Bytes past the end read as the 0xFF 0xAC termination
    marker, which feeds an endless run of padding bits; the
    caller bounds how many symbols are ever asked for, so a
    truncated stream decodes within the stated page size, never
    to unbounded work. A 0xFF byte followed by a byte above
    0x8F is that marker, not data: it is not consumed. After a
    0xFF data byte the next byte carries only seven bits (byte
    stuffing keeps coded data from looking like a marker).
    """

    __slots__ = ("data", "pos", "b", "c", "a", "ct", "index", "mps")

    def __init__(self, data: bytes, contexts: int) -> None:
        self.data = data
        self.pos = 0
        self.index = bytearray(contexts)
        self.mps = bytearray(contexts)
        self.b = self._next()
        self.c = (0xFF - self.b) << 16
        self.ct = 0
        self._byte_in()
        self.c = (self.c << 7) & 0xFFFFFFFF
        self.ct -= 7
        self.a = 0x8000

    def _next(self) -> int:
        if self.pos < len(self.data):
            value = self.data[self.pos]
            self.pos += 1
            return value
        return 0xFF

    def _peek(self) -> int:
        if self.pos < len(self.data):
            return self.data[self.pos]
        return 0xAC

    def _byte_in(self) -> None:
        if self.b == 0xFF:
            following = self._peek()
            if following > 0x8F:
                self.ct = 8
                return
            self.b = self._next()
            self.c = (self.c + 0xFE00 - (self.b << 9)) & 0xFFFFFFFF
            self.ct = 7
        else:
            self.b = self._next()
            self.c = (self.c + 0xFF00 - (self.b << 8)) & 0xFFFFFFFF
            self.ct = 8

    def _renormalize(self) -> None:
        while True:
            if self.ct == 0:
                self._byte_in()
            self.a <<= 1
            self.c = (self.c << 1) & 0xFFFFFFFF
            self.ct -= 1
            if self.a >= 0x8000:
                return

    def decode(self, context: int) -> int:
        index = self.index[context]
        mps = self.mps[context]
        qe = _QE[index]
        # Interval sizes A-Qe (lower) and Qe (upper); the symbols
        # swap intervals when A-Qe < Qe, so the smaller interval
        # always belongs to the LPS (conditional exchange).
        self.a -= qe
        if (self.c >> 16) < self.a:
            if self.a & 0x8000:
                return mps
            if self.a < qe:
                decision = 1 - mps
                if _SWITCH[index]:
                    self.mps[context] = 1 - mps
                self.index[context] = _NLPS[index]
            else:
                decision = mps
                self.index[context] = _NMPS[index]
            self._renormalize()
            return decision
        self.c = (self.c - (self.a << 16)) & 0xFFFFFFFF
        if self.a < qe:
            decision = mps
            self.index[context] = _NMPS[index]
        else:
            decision = 1 - mps
            if _SWITCH[index]:
                self.mps[context] = 1 - mps
            self.index[context] = _NLPS[index]
        self.a = qe
        self._renormalize()
        return decision


# Generic-region templates (T.88 6.2.5.3): fixed context pixels as
# (dx, dy) in context-bit order, with ``None`` where an adaptive
# pixel stated by the segment sits. Bit order is this module's own
# choice only in the sense that the encoder and decoder must agree
# on the set of pixels per context value — the set itself is the
# standard's, and each distinct neighbourhood must map to the same
# context the encoder used, so the ordering follows the figures:
# current row right-to-left, then the row above, then two above,
# adaptive pixels interleaved where the figures place them.
_TEMPLATES = (
    # Template 0, 16 bits, four adaptive pixels.
    ((-1, 0), (-2, 0), (-3, 0), (-4, 0), None,
     (2, -1), (1, -1), (0, -1), (-1, -1), (-2, -1), None, None,
     (1, -2), (0, -2), (-1, -2), None),
    # Template 1, 13 bits, one adaptive pixel.
    ((-1, 0), (-2, 0), (-3, 0), None,
     (2, -1), (1, -1), (0, -1), (-1, -1), (-2, -1),
     (2, -2), (1, -2), (0, -2), (-1, -2)),
    # Template 2, 10 bits, one adaptive pixel.
    ((-1, 0), (-2, 0), None,
     (1, -1), (0, -1), (-1, -1), (-2, -1),
     (1, -2), (0, -2), (-1, -2)),
    # Template 3, 10 bits, one adaptive pixel.
    ((-1, 0), (-2, 0), (-3, 0), (-4, 0), None,
     (1, -1), (0, -1), (-1, -1), (-2, -1), (-3, -1)),
)


# The extended template (T.88 amendment 2, figure 3(b)): the same
# sixteen context pixels as template 0 at their nominal places,
# but twelve are adaptive instead of four — only the four pixels
# nearest the current one stay fixed. ``None`` slots take the
# segment's twelve adaptive pixels in the order the slots appear
# here (A1, A7, A8, A10, A6, A3, A12, A9, A5, A2, A4, A11 in the
# amendment's numbering), which is the same right-to-left,
# bottom-to-top context order the other templates use.
_EXTENDED_TEMPLATE = (
    (-1, 0), None, None, None,
    None, None, (1, -1), (0, -1), (-1, -1), None, None,
    None, None, None, None, None,
)
# Which of the segment's adaptive pixels (A1..A12, zero-based)
# fills each ``None`` slot above, in slot order.
_EXTENDED_ADAPTIVE_ORDER = (0, 6, 7, 9, 5, 2, 11, 8, 4, 1, 3, 10)


# Typical prediction (T.88 6.2.5.7): at the start of every row,
# the first included, one SLTP bit is decoded under a fixed
# context per template; it toggles LTP, and while LTP is 1 the
# row is a copy of the row above (all white before the first row)
# and no pixels are coded for it. Encoders set this on scanned
# pages, where blank and repeated rows are common.
_SLTP_CONTEXT = (0x9B25, 0x0795, 0x00E5, 0x0195)


def _arithmetic_generic_region(
        data: bytes, width: int, height: int,
        template: int, adaptive: list[tuple[int, int]],
        typical: bool = False, extended: bool = False,
        decoder: _MqDecoder | None = None, context_offset: int = 0,
        skip: list[bytearray] | None = None,
) -> list[bytearray]:
    """Decode an arithmetic-coded generic region bitmap.

    Pixels outside the region read as 0, as T.88 states. Each
    adaptive pixel must fall in the field of already-decoded
    pixels (above, or left on the same row); one outside it would
    let a segment read pixels that do not exist yet, so the region
    is refused. ``decoder``/``context_offset`` let a symbol
    dictionary decode its symbols on the same arithmetic stream
    (and the same generic contexts) as the integers around them,
    which is how T.88 lays that segment out.
    """
    for dx, dy in adaptive:
        if dy > 0 or dy < -128 or dx < -255 or dx > 127 \
                or (dy == 0 and dx >= 0):
            raise Jbig2Error(
                "JBIG2 adaptive template pixel out of field")
    if extended:
        taken = iter(adaptive[i]
                     for i in _EXTENDED_ADAPTIVE_ORDER)
        entries = _EXTENDED_TEMPLATE
    else:
        taken = iter(adaptive)
        entries = _TEMPLATES[template]
    layout = []
    for entry in entries:
        layout.append(next(taken) if entry is None else entry)
    if decoder is None:
        decoder = _MqDecoder(data, 1 << len(layout))
    rows: list[bytearray] = []
    ltp = 0
    for y in range(height):
        if typical:
            ltp ^= decoder.decode(
                context_offset + _SLTP_CONTEXT[template])
            if ltp:
                rows.append(bytearray(rows[-1]) if rows
                            else bytearray(width))
                continue
        row = bytearray(width)
        rows.append(row)
        for x in range(width):
            if skip is not None and skip[y][x]:
                continue  # not coded; reads as 0 (T.88 6.2.5.2)
            context = 0
            for bit, (dx, dy) in enumerate(layout):
                px, py = x + dx, y + dy
                if 0 <= px < width and 0 <= py < y + 1:
                    if rows[py][px]:
                        context |= 1 << bit
            row[x] = decoder.decode(context_offset + context)
    return rows


# --- Integer arithmetic decoding (T.88 6.4) --------------------------
#
# Symbol dictionaries and text regions code their integers (deltas,
# positions, export runs) with the MQ coder under a 512-context set
# per named integer decoder: a sign bit, a unary prefix choosing
# how many offset bits follow (2/4/6/8/12, bases 0/4/20/84/340),
# then the offset. The context is the previous nine bits decoded
# for this integer, starting from a lone 1. A negative zero is the
# out-of-band value that ends a height class or a strip.
def _ia_decode(decoder: _MqDecoder, offset: int) -> int | None:
    prev = 1

    def bit() -> int:
        nonlocal prev
        value = decoder.decode(offset + prev)
        prev = (prev << 1) | value
        if prev >= 0x200:
            prev = (prev & 0x1FF) | 0x100
        return value

    sign = bit()
    if bit() == 0:
        width, base = 2, 0
    elif bit() == 0:
        width, base = 4, 4
    elif bit() == 0:
        width, base = 6, 20
    elif bit() == 0:
        width, base = 8, 84
    else:
        width, base = 12, 340
    offset_value = 0
    for _ in range(width):
        offset_value = (offset_value << 1) | bit()
    value = base + offset_value
    if sign:
        return None if value == 0 else -value
    return value


def _iaid_decode(decoder: _MqDecoder, offset: int,
                 length: int) -> int:
    """A symbol ID (T.88 6.4): ``length`` bits, most significant
    first, each under the context of the bits before it."""
    prev = 1
    for _ in range(length):
        prev = (prev << 1) | decoder.decode(offset + prev)
    return prev - (1 << length)



# --- Huffman decoding (T.88 annex B) --------------------------------
#
# A Huffman table is a list of lines (value, prefix length, range
# length, prefix). Decoding reads a prefix, then ``range length``
# plain bits added to the line's value. Two range lengths are
# special: _HUFF_OOB is the out-of-band value (returned as None,
# ending a width class or a strip) and _HUFF_LOW reads a 32-bit
# offset subtracted from the line's value, covering everything
# below the table's stated range. The standard tables B.1 to
# B.15 below are transcribed from annex B.5; their prefixes are
# the canonical ones annex B.3 assigns from the prefix lengths
# (in B.3 the large-width line's seven-bit prefix is 1111110).
_HUFF_OOB = -1
_HUFF_LOW = -2

_HUFFMAN_TABLES = {
    # B.1: bitmap sizes, aggregate instance counts, export runs.
    1: ((0, 1, 4, 0x0), (16, 2, 8, 0x2), (272, 3, 16, 0x6),
        (65808, 3, 32, 0x7)),
    # B.2: symbol delta widths.
    2: ((0, 1, 0, 0x0), (1, 2, 0, 0x2), (2, 3, 0, 0x6),
        (3, 4, 3, 0xe), (11, 5, 6, 0x1e), (75, 6, 32, 0x3e),
        (0, 6, _HUFF_OOB, 0x3f)),
    # B.3: symbol delta widths, negative deltas allowed.
    3: ((0, 1, 0, 0x0), (1, 2, 0, 0x2), (2, 3, 0, 0x6),
        (3, 4, 3, 0xe), (11, 5, 6, 0x1e), (0, 6, _HUFF_OOB, 0x3e),
        (75, 7, 32, 0x7e), (-256, 8, 8, 0xfe),
        (-257, 8, _HUFF_LOW, 0xff)),
    # B.4: symbol delta heights.
    4: ((1, 1, 0, 0x0), (2, 2, 0, 0x2), (3, 3, 0, 0x6),
        (4, 4, 3, 0xe), (12, 5, 6, 0x1e), (76, 5, 32, 0x1f)),
    # B.5: symbol delta heights, negative deltas allowed.
    5: ((1, 1, 0, 0x0), (2, 2, 0, 0x2), (3, 3, 0, 0x6),
        (4, 4, 3, 0xe), (12, 5, 6, 0x1e), (76, 6, 32, 0x3e),
        (-255, 7, 8, 0x7e), (-256, 7, _HUFF_LOW, 0x7f)),
    # B.6 / B.7: first S of a text strip.
    6: ((0, 2, 7, 0x0), (128, 3, 7, 0x2), (256, 3, 8, 0x3),
        (-1024, 4, 9, 0x8), (-512, 4, 8, 0x9), (-256, 4, 7, 0xa),
        (-32, 4, 5, 0xb), (512, 4, 9, 0xc), (1024, 4, 10, 0xd),
        (-2048, 5, 10, 0x1c), (-128, 5, 6, 0x1d), (-64, 5, 5, 0x1e),
        (-2049, 6, _HUFF_LOW, 0x3e), (2048, 6, 32, 0x3f)),
    7: ((-512, 3, 8, 0x0), (256, 3, 8, 0x1), (512, 3, 9, 0x2),
        (1024, 3, 10, 0x3), (-1024, 4, 9, 0x8), (-256, 4, 7, 0x9),
        (-32, 4, 5, 0xa), (0, 4, 5, 0xb), (128, 4, 7, 0xc),
        (-128, 5, 6, 0x1a), (-64, 5, 5, 0x1b), (32, 5, 5, 0x1c),
        (64, 5, 6, 0x1d), (-1025, 5, _HUFF_LOW, 0x1e),
        (2048, 5, 32, 0x1f)),
    # B.8 / B.9 / B.10: subsequent S deltas in a text strip.
    8: ((0, 2, 1, 0x0), (0, 2, _HUFF_OOB, 0x1), (4, 3, 4, 0x4),
        (-1, 4, 0, 0xa), (22, 4, 4, 0xb), (38, 4, 5, 0xc),
        (2, 5, 0, 0x1a), (70, 5, 6, 0x1b), (134, 5, 7, 0x1c),
        (3, 6, 0, 0x3a), (20, 6, 1, 0x3b), (262, 6, 7, 0x3c),
        (646, 6, 10, 0x3d), (-2, 7, 0, 0x7c), (390, 7, 8, 0x7d),
        (-15, 8, 3, 0xfc), (-5, 8, 1, 0xfd), (-7, 9, 1, 0x1fc),
        (-3, 9, 0, 0x1fd), (-16, 9, _HUFF_LOW, 0x1fe),
        (1670, 9, 32, 0x1ff)),
    9: ((0, 2, _HUFF_OOB, 0x0), (-1, 3, 1, 0x2), (1, 3, 1, 0x3),
        (7, 3, 5, 0x4), (-3, 4, 1, 0xa), (43, 4, 5, 0xb),
        (75, 4, 6, 0xc), (3, 5, 1, 0x1a), (139, 5, 7, 0x1b),
        (267, 5, 8, 0x1c), (5, 6, 1, 0x3a), (39, 6, 2, 0x3b),
        (523, 6, 8, 0x3c), (1291, 6, 11, 0x3d), (-5, 7, 1, 0x7c),
        (779, 7, 9, 0x7d), (-31, 8, 4, 0xfc), (-11, 8, 2, 0xfd),
        (-15, 9, 2, 0x1fc), (-7, 9, 1, 0x1fd),
        (-32, 9, _HUFF_LOW, 0x1fe), (3339, 9, 32, 0x1ff)),
    10: ((-2, 2, 2, 0x0), (6, 2, 6, 0x1), (0, 2, _HUFF_OOB, 0x2),
         (-3, 5, 0, 0x18), (2, 5, 0, 0x19), (70, 5, 5, 0x1a),
         (3, 6, 0, 0x36), (102, 6, 5, 0x37), (134, 6, 6, 0x38),
         (198, 6, 7, 0x39), (326, 6, 8, 0x3a), (582, 6, 9, 0x3b),
         (1094, 6, 10, 0x3c), (-21, 7, 4, 0x7a), (-4, 7, 0, 0x7b),
         (4, 7, 0, 0x7c), (2118, 7, 11, 0x7d), (-5, 8, 0, 0xfc),
         (5, 8, 0, 0xfd), (-22, 8, _HUFF_LOW, 0xfe),
         (4166, 8, 32, 0xff)),
    # B.11 / B.12 / B.13: delta T between text strips.
    11: ((1, 1, 0, 0x0), (2, 2, 1, 0x2), (4, 4, 0, 0xc),
         (5, 4, 1, 0xd), (7, 5, 1, 0x1c), (9, 5, 2, 0x1d),
         (13, 6, 2, 0x3c), (17, 7, 2, 0x7a), (21, 7, 3, 0x7b),
         (29, 7, 4, 0x7c), (45, 7, 5, 0x7d), (77, 7, 6, 0x7e),
         (141, 7, 32, 0x7f)),
    12: ((1, 1, 0, 0x0), (2, 2, 0, 0x2), (3, 3, 1, 0x6),
         (5, 5, 0, 0x1c), (6, 5, 1, 0x1d), (8, 6, 1, 0x3c),
         (10, 7, 0, 0x7a), (11, 7, 1, 0x7b), (13, 7, 2, 0x7c),
         (17, 7, 3, 0x7d), (25, 7, 4, 0x7e), (41, 8, 5, 0xfe),
         (73, 8, 32, 0xff)),
    13: ((1, 1, 0, 0x0), (2, 3, 0, 0x4), (7, 3, 3, 0x5),
         (3, 4, 0, 0xc), (5, 4, 1, 0xd), (4, 5, 0, 0x1c),
         (15, 6, 1, 0x3a), (17, 6, 2, 0x3b), (21, 6, 3, 0x3c),
         (29, 6, 4, 0x3d), (45, 6, 5, 0x3e), (77, 7, 6, 0x7e),
         (141, 7, 32, 0x7f)),
    # B.14 / B.15: refinement deltas and offsets.
    14: ((0, 1, 0, 0x0), (-2, 3, 0, 0x4), (-1, 3, 0, 0x5),
         (1, 3, 0, 0x6), (2, 3, 0, 0x7)),
    15: ((0, 1, 0, 0x0), (-1, 3, 0, 0x4), (1, 3, 0, 0x5),
         (-2, 4, 0, 0xc), (2, 4, 0, 0xd), (-4, 5, 1, 0x1c),
         (3, 5, 1, 0x1d), (-8, 6, 2, 0x3c), (5, 6, 2, 0x3d),
         (-24, 7, 4, 0x7c), (9, 7, 4, 0x7d),
         (-25, 7, _HUFF_LOW, 0x7e), (25, 7, 32, 0x7f)),
}


def _canonical_huffman(lines):
    """Assign canonical prefixes (T.88 B.3) to ``(value, prefix
    length, range length)`` lines given in assignment order: by
    increasing prefix length, lines of one length in the order
    given. A zero prefix length states no code for that line.
    Over-subscribed lengths are refused."""
    assigned = [None] * len(lines)
    code = 0
    longest = max((line[1] for line in lines), default=0)
    if longest > 64:
        raise Jbig2Error("JBIG2 Huffman prefix is too long")
    for length in range(1, longest + 1):
        for index, (value, prefix_len, range_len) in enumerate(lines):
            if prefix_len != length:
                continue
            if code >= (1 << length):
                raise Jbig2Error(
                    "JBIG2 Huffman table is over-subscribed")
            assigned[index] = (value, length, range_len, code)
            code += 1
        code <<= 1
    return tuple(line for line in assigned if line is not None)


class _HuffmanReader:
    """A most-significant-bit-first reader over one segment's
    coded bytes. Reading past the segment is refused, never
    padded: a truncated Huffman stream would otherwise decode
    invented integers."""

    __slots__ = ("data", "bitpos")

    def __init__(self, data: bytes) -> None:
        self.data = data
        self.bitpos = 0

    def bits(self, count: int) -> int:
        if count < 0 or self.bitpos + count > 8 * len(self.data):
            raise Jbig2Error("JBIG2 Huffman stream runs past its segment")
        value = 0
        for _ in range(count):
            byte = self.data[self.bitpos >> 3]
            value = (value << 1) | ((byte >> (7 - (self.bitpos & 7))) & 1)
            self.bitpos += 1
        return value

    def decode(self, table) -> int | None:
        """One Huffman-coded integer, or None for out-of-band."""
        if len(table) == 1 and table[0][1] == 0:
            return table[0][0]  # the only symbol needs no code
        if not table:
            raise Jbig2Error("JBIG2 Huffman table states no codes")
        code = 0
        longest = max(line[1] for line in table)
        for length in range(1, longest + 1):
            code = (code << 1) | self.bits(1)
            for value, prefix_len, range_len, prefix in table:
                if prefix_len == length and prefix == code:
                    if range_len == _HUFF_OOB:
                        return None
                    if range_len == _HUFF_LOW:
                        return value - self.bits(32)
                    return value + self.bits(range_len)
        raise Jbig2Error("JBIG2 Huffman code matches no table line")

    def align(self) -> None:
        """Skip to the next byte boundary (before a collective
        bitmap, whose bytes are not Huffman-coded)."""
        self.bitpos = (self.bitpos + 7) & ~7

    @property
    def byte_offset(self) -> int:
        return self.bitpos >> 3

    def advance_bytes(self, count: int) -> None:
        if count < 0 or self.byte_offset + count > len(self.data):
            raise Jbig2Error("JBIG2 Huffman stream runs past its segment")
        self.bitpos += 8 * count


def _custom_huffman_table(segment: _Segment):
    """One tables segment (T.88 7.4.13, annex B.2): a flags byte
    (out-of-band stated, prefix-length field width, range-length
    field width), signed HTLOW/HTHIGH bounds, then (prefix
    length, range length) pairs tiling HTLOW up to HTHIGH, then
    the lower-range, upper-range and optional out-of-band lines
    in that order. Prefixes are assigned canonically in the
    order the lines are stated."""
    data = segment.data
    if len(data) < 9:
        raise Jbig2Error("truncated JBIG2 tables segment")
    flags = data[0]
    low = int.from_bytes(data[1:5], "big", signed=True)
    high = int.from_bytes(data[5:9], "big", signed=True)
    if low >= high:
        raise Jbig2Error("JBIG2 Huffman table bounds are empty")
    prefix_width = ((flags >> 1) & 0x07) + 1
    range_width = ((flags >> 4) & 0x07) + 1
    reader = _HuffmanReader(data[9:])
    lines = []
    value = low
    while value < high:
        if len(lines) >= 65536:
            raise Jbig2Error("JBIG2 Huffman table has too many lines")
        prefix_len = reader.bits(prefix_width)
        range_len = reader.bits(range_width)
        if range_len > 32:
            raise Jbig2Error("JBIG2 Huffman range is too wide")
        lines.append((value, prefix_len, range_len))
        value += 1 << range_len
    if value != high:
        raise Jbig2Error(
            "JBIG2 Huffman table lines do not tile their bounds")
    lines.append((low - 1, reader.bits(prefix_width), _HUFF_LOW))
    lines.append((high, reader.bits(prefix_width), 32))
    if flags & 0x01:
        lines.append((0, reader.bits(prefix_width), _HUFF_OOB))
    return _canonical_huffman(lines)


class _TablePicker:
    """Resolves a segment's Huffman table selectors in the order
    the segment states them: a selector naming a standard table
    takes it, the custom selector takes the next referred-to
    tables segment, and a reserved selector is refused."""

    def __init__(self, segment: _Segment, tables: dict) -> None:
        self.custom = [tables[number] for number in segment.referred
                       if number in tables]
        self.at = 0

    def pick(self, selector: int, standards: tuple,
             custom_selector: int = 3):
        # ``standards`` maps selector values to standard table
        # numbers, with None for a reserved value; the selector
        # one past the last standard (3 for a two-bit field with
        # two or three standards, 1 for a one-bit field) is the
        # custom table.
        if selector != custom_selector:
            if selector >= len(standards) \
                    or standards[selector] is None:
                raise Jbig2Error(
                    "JBIG2 Huffman table selector is reserved")
            return _HUFFMAN_TABLES[standards[selector]]
        if self.at >= len(self.custom):
            raise Jbig2Error(
                "JBIG2 Huffman segment states a custom table it "
                "does not refer to")
        table = self.custom[self.at]
        self.at += 1
        return table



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
    flags, then the coded bitmap: MMR, or MQ arithmetic coding
    under templates 0-3 — the extended template's twelve adaptive
    pixels when stated — with typical prediction when stated."""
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
    if flags & 0x01:
        try:
            rows = decode_ccitt(data[18:], width, height, k=-1)
        except CcittError as error:
            raise Jbig2Error(str(error)) from error
        return rows, x, y, operator
    # Arithmetic coding (T.88 7.4.6.2): bits 1-2 the template,
    # bit 3 typical prediction, bit 4 the extended template. The
    # adaptive-template pixels follow the flags as signed byte
    # pairs — four for template 0, one for the others, twelve
    # under the extended template, which amendment 2 defines for
    # template 0 only; stating it beside another template is
    # refused rather than guessed at.
    template = (flags >> 1) & 0x03
    extended = bool(flags & 0x10)
    if extended and template != 0:
        raise Jbig2Error(
            "JBIG2 extended template beside a template other "
            "than 0 is not decoded")
    pairs = 12 if extended else 4 if template == 0 else 1
    if len(data) < 18 + 2 * pairs:
        raise Jbig2Error("truncated JBIG2 generic region")
    adaptive = [
        (int.from_bytes(data[18 + 2 * i:19 + 2 * i], "big",
                        signed=True),
         int.from_bytes(data[19 + 2 * i:20 + 2 * i], "big",
                        signed=True))
        for i in range(pairs)
    ]
    rows = _arithmetic_generic_region(
        data[18 + 2 * pairs:], width, height, template, adaptive,
        typical=bool(flags & 0x08), extended=extended)
    return rows, x, y, operator


# Bounds for symbol-coded pages: a scanned page's dictionary holds
# glyphs, not another page, and its text region stamps them a
# bounded number of times. Anything past these is refused before
# the allocation it asks for.
_MAX_SYMBOLS = 65536
_MAX_SYMBOL_PIXELS = 64 * 1024 * 1024
_MAX_SYMBOL_SIDE = 32768
_MAX_INSTANCES = 1000000


def _symbol_dictionary(
        segment: _Segment,
        dictionaries: dict[int, list[list[bytearray]]],
        tables: dict | None = None,
) -> list[list[bytearray]]:
    """One symbol dictionary (T.88 6.5, 7.4.2):
    the exported symbols, as bitmaps.

    Input symbols are the exported symbols of the referred-to
    dictionaries, in referred order. New symbols arrive in height
    classes: a delta height, then delta widths until the
    out-of-band value, each symbol's bitmap coded on the same
    arithmetic stream right after its width — generic-coded, or,
    when the segment states refinement/aggregate coding
    (SDREFAGG), built from the symbols already known (inputs
    plus new symbols decoded so far): a count of instances
    follows the width, one instance meaning the symbol is
    re-coded against that earlier symbol (its ID and the
    reference offsets RDX/RDY, the reference pixel for (x, y)
    sitting at (x - RDX, y - RDY), under the segment's
    refinement template, whose two adaptive pixels follow the
    generic ones when the template is 0), and more than one
    meaning an aggregate: that many instances, refined ones
    included, stamped by the text-region procedure with one-row
    strips, the top-left corner, OR combination and a white
    default. Symbol IDs are coded in as many bits as the total
    symbol count (input plus new) needs. Export flags close the
    segment as alternating run lengths (not exported first)
    over input plus new symbols.

    A Huffman-coded dictionary (SDHUFF) states no generic
    adaptive pixels: delta heights and widths come from the
    selected Huffman tables, and each height class's symbols
    arrive as one collective bitmap — MMR-coded in the stated
    number of bytes, or uncompressed when that size is zero —
    starting at the next byte boundary and sliced apart by the
    stated widths. Export runs use table B.1. With
    refinement/aggregate symbols as well (SDREFAGG), the
    refinement template's two adaptive pixels follow the flags
    when the template is 0, and each symbol's bitmap follows
    its width at once instead of arriving in a collective: an
    instance count from the selected aggregate table (B.1, or
    a referred-to custom table), then either one refined
    symbol — its ID as a plain fixed-length field, reference
    offsets from table B.15, a bitmap size from table B.1, a
    skip to the next byte boundary and the refinement bitmap
    arithmetic-coded in exactly that many bytes — or an
    aggregate stamped by the text-region procedure with
    one-row strips, the top-left corner, OR combination and a
    white default, its first-S, delta-S and delta-T integers
    from tables B.6, B.8 and B.11, its symbol IDs the same
    fixed-length fields, and its refined instances' deltas
    and offsets from table B.15 with bitmap sizes from B.1.
    The refinement contexts persist across the dictionary's
    symbols, each refinement bitmap's arithmetic stream being
    its own stated-size block.
    """
    data = segment.data
    if len(data) < 2:
        raise Jbig2Error("truncated JBIG2 symbol dictionary")
    flags = int.from_bytes(data[0:2], "big")
    if flags & 0x0001:
        return _huffman_symbol_dictionary(
            segment, dictionaries, tables or {})
    refagg = bool(flags & 0x0002)
    template = (flags >> 10) & 0x03
    refine_template = (flags >> 12) & 0x01
    pairs = 4 if template == 0 else 1
    refine_pairs = 2 if refagg and refine_template == 0 else 0
    if len(data) < 2 + 2 * (pairs + refine_pairs) + 8:
        raise Jbig2Error("truncated JBIG2 symbol dictionary")
    adaptive = [
        (int.from_bytes(data[2 + 2 * i:3 + 2 * i], "big", signed=True),
         int.from_bytes(data[3 + 2 * i:4 + 2 * i], "big", signed=True))
        for i in range(pairs)
    ]
    refine_adaptive = [
        (int.from_bytes(
            data[2 + 2 * pairs + 2 * i:3 + 2 * pairs + 2 * i],
            "big", signed=True),
         int.from_bytes(
            data[3 + 2 * pairs + 2 * i:4 + 2 * pairs + 2 * i],
            "big", signed=True))
        for i in range(refine_pairs)
    ] or None
    at = 2 + 2 * (pairs + refine_pairs)
    num_exported = int.from_bytes(data[at:at + 4], "big")
    num_new = int.from_bytes(data[at + 4:at + 8], "big")
    inputs: list[list[bytearray]] = []
    for referred in segment.referred:
        if tables and referred in tables:
            continue  # a Huffman table, not an input dictionary
        if referred not in dictionaries:
            raise Jbig2Error(
                "JBIG2 symbol dictionary refers to a segment that "
                "is not a decoded symbol dictionary")
        inputs.extend(dictionaries[referred])
    if num_new > _MAX_SYMBOLS or len(inputs) + num_new > _MAX_SYMBOLS \
            or num_exported > len(inputs) + num_new:
        raise Jbig2Error("JBIG2 symbol dictionary claims too many symbols")
    # Context layout on the one arithmetic stream: IADH, IADW and
    # IAEX integer sets, then the generic contexts. A
    # refinement/aggregate dictionary adds the IAAI instance
    # count, the symbol IDs, the aggregate text region's integer
    # sets (IAFS, IADS, IADT, IAIT) and the refinement integer
    # sets (IARI, IARDW, IARDH, IARDX, IARDY — the last two
    # shared with single-symbol refinement), then the generic
    # and refinement contexts; every set persists across the
    # segment's symbols.
    code_length = max(
        0, (len(inputs) + num_new - 1).bit_length())
    offsets: dict[str, int] = {}
    gb_offset = 3 * 512
    gr_offset = gb_offset
    if refagg:
        cursor = 3 * 512
        offsets["iaai"] = cursor
        cursor += 512
        offsets["iaid"] = cursor
        cursor += 1 << (code_length + 1)
        for name in ("iafs", "iads", "iadt", "iait", "iari",
                     "iardw", "iardh", "iardx", "iardy"):
            offsets[name] = cursor
            cursor += 512
        gb_offset = cursor
        gr_offset = gb_offset + (1 << len(_TEMPLATES[template]))
    gb_contexts = 1 << len(_TEMPLATES[template])
    contexts = gb_offset + gb_contexts
    if refagg:
        contexts = gr_offset + (
            8192 if refine_template == 0 else 1024)
    decoder = _MqDecoder(data[at + 8:], contexts)
    symbols = list(inputs)
    pixels = sum(len(row) * len(symbol)
                 for symbol in inputs for row in symbol[:1])
    decoded = 0
    height = 0
    while decoded < num_new:
        delta_height = _ia_decode(decoder, 0)
        if delta_height is None or delta_height <= 0:
            raise Jbig2Error("bad JBIG2 symbol delta height")
        height += delta_height
        if height > _MAX_SYMBOL_SIDE:
            raise Jbig2Error("JBIG2 symbol is too tall")
        width = 0
        while True:
            delta_width = _ia_decode(decoder, 512)
            if delta_width is None:
                break
            width += delta_width
            if width <= 0 or width > _MAX_SYMBOL_SIDE:
                raise Jbig2Error("bad JBIG2 symbol width")
            pixels += width * height
            if pixels > _MAX_SYMBOL_PIXELS:
                raise Jbig2Error("JBIG2 symbols claim too many pixels")
            if not refagg:
                symbols.append(_arithmetic_generic_region(
                    b"", width, height, template, adaptive,
                    decoder=decoder, context_offset=gb_offset))
            else:
                instances = _ia_decode(decoder, offsets["iaai"])
                if instances is None or instances <= 0 \
                        or instances > _MAX_INSTANCES:
                    raise Jbig2Error(
                        "bad JBIG2 aggregate instance count")
                if instances == 1:
                    symbol_id = _iaid_decode(
                        decoder, offsets["iaid"], code_length)
                    if symbol_id >= len(symbols):
                        raise Jbig2Error(
                            "JBIG2 refined symbol refers to a "
                            "symbol not yet decoded")
                    ref_dx = _ia_decode(decoder, offsets["iardx"])
                    ref_dy = _ia_decode(decoder, offsets["iardy"])
                    if ref_dx is None or ref_dy is None:
                        raise Jbig2Error(
                            "bad JBIG2 refined symbol offsets")
                    symbols.append(_refinement_bitmap(
                        b"", width, height, symbols[symbol_id],
                        refine_template, refine_adaptive,
                        decoder=decoder, context_offset=gr_offset,
                        dx=-ref_dx, dy=-ref_dy))
                else:
                    if not symbols:
                        raise Jbig2Error(
                            "JBIG2 aggregate symbol has no "
                            "symbols to stamp")
                    symbols.append(_text_instances(
                        decoder, offsets, list(symbols), width,
                        height, instances, 1, 1, False, 0, 0, 0,
                        True, refine_template, refine_adaptive,
                        gr_offset, code_length,
                        strip_end_required=True))
            decoded += 1
            if decoded > num_new:
                raise Jbig2Error(
                    "JBIG2 symbol dictionary decodes more symbols "
                    "than it states")
    exported: list[list[bytearray]] = []
    index = 0
    flag = 0
    while index < len(symbols):
        run = _ia_decode(decoder, 1024)
        if run is None or run < 0 or index + run > len(symbols):
            raise Jbig2Error("bad JBIG2 symbol export run")
        if flag:
            exported.extend(symbols[index:index + run])
        index += run
        flag = 1 - flag
    if len(exported) != num_exported:
        raise Jbig2Error(
            "JBIG2 symbol dictionary exports a different number "
            "of symbols than it states")
    return exported


def _huffman_refagg_symbol(
        reader, agginst_table, symbols, width, height,
        code_length, refine_template, refine_adaptive, gr_state):
    """One Huffman-coded refinement/aggregate dictionary
    symbol (T.88 6.5.8.2), built from the symbols already
    known: see ``_symbol_dictionary``. ``gr_state`` carries
    the refinement contexts across the dictionary's symbols,
    as the arithmetic form's one stream does."""
    instances = reader.decode(agginst_table)
    if instances is None or instances <= 0 \
            or instances > _MAX_INSTANCES:
        raise Jbig2Error("bad JBIG2 aggregate instance count")
    if instances > 1:
        if not symbols:
            raise Jbig2Error(
                "JBIG2 aggregate symbol has no symbols to stamp")
        # The aggregate's text-region tables are the standard
        # ones T.88 table 17 names, never selected ones.
        named_tables = {
            "iafs": _HUFFMAN_TABLES[6],
            "iads": _HUFFMAN_TABLES[8],
            "iadt": _HUFFMAN_TABLES[11],
        }
        refine_tables = {
            "rdw": _HUFFMAN_TABLES[15],
            "rdh": _HUFFMAN_TABLES[15],
            "rdx": _HUFFMAN_TABLES[15],
            "rdy": _HUFFMAN_TABLES[15],
            "rsize": _HUFFMAN_TABLES[1],
        }
        return _text_instances(
            None, {}, list(symbols), width, height, instances,
            1, 1, False, 0, 0, 0, True, refine_template,
            refine_adaptive, 0, code_length,
            strip_end_required=True,
            huffman=(reader, named_tables, code_length,
                     refine_tables),
            gr_state=gr_state)
    symbol_id = reader.bits(code_length)
    if symbol_id >= len(symbols):
        raise Jbig2Error(
            "JBIG2 refined symbol refers to a symbol not yet "
            "decoded")
    ref_dx = reader.decode(_HUFFMAN_TABLES[15])
    ref_dy = reader.decode(_HUFFMAN_TABLES[15])
    bitmap_size = reader.decode(_HUFFMAN_TABLES[1])
    if ref_dx is None or ref_dy is None \
            or bitmap_size is None or bitmap_size < 0:
        raise Jbig2Error("bad JBIG2 refined symbol offsets")
    reader.align()
    start = reader.byte_offset
    if start + bitmap_size > len(reader.data):
        raise Jbig2Error(
            "JBIG2 refinement bitmap runs past its segment")
    block = reader.data[start:start + bitmap_size]
    reader.advance_bytes(bitmap_size)
    contexts = 8192 if refine_template == 0 else 1024
    block_decoder = _MqDecoder(block, contexts)
    if gr_state[0] is not None:
        block_decoder.index[:] = gr_state[0]
        block_decoder.mps[:] = gr_state[1]
    symbol = _refinement_bitmap(
        b"", width, height, symbols[symbol_id], refine_template,
        refine_adaptive, decoder=block_decoder,
        dx=-ref_dx, dy=-ref_dy)
    gr_state[0] = bytes(block_decoder.index)
    gr_state[1] = bytes(block_decoder.mps)
    return symbol


def _huffman_symbol_dictionary(segment, dictionaries, tables):
    """The Huffman-coded form of a symbol dictionary (T.88
    6.5.5, 6.5.9): see ``_symbol_dictionary``."""
    data = segment.data
    flags = int.from_bytes(data[0:2], "big")
    refagg = bool(flags & 0x0002)
    refine_template = (flags >> 12) & 0x01
    at = 2
    refine_adaptive = None
    if refagg and refine_template == 0:
        # The refinement template's two adaptive pixels sit
        # where the generic ones would, before the counts.
        if len(data) < at + 4 + 8:
            raise Jbig2Error("truncated JBIG2 symbol dictionary")
        refine_adaptive = [
            (int.from_bytes(data[at + 2 * i:at + 2 * i + 1],
                            "big", signed=True),
             int.from_bytes(data[at + 2 * i + 1:at + 2 * i + 2],
                            "big", signed=True))
            for i in range(2)
        ]
        at += 4
    if len(data) < at + 8:
        raise Jbig2Error("truncated JBIG2 symbol dictionary")
    picker = _TablePicker(segment, tables)
    dh_table = picker.pick((flags >> 2) & 0x03, (4, 5, None))
    dw_table = picker.pick((flags >> 4) & 0x03, (2, 3, None))
    bmsize_table = picker.pick(
        (flags >> 6) & 0x01, (1,), custom_selector=1)
    agginst_table = picker.pick(
        (flags >> 7) & 0x01, (1,), custom_selector=1)
    num_exported = int.from_bytes(data[at:at + 4], "big")
    num_new = int.from_bytes(data[at + 4:at + 8], "big")
    inputs: list[list[bytearray]] = []
    for referred in segment.referred:
        if referred in tables:
            continue
        if referred not in dictionaries:
            raise Jbig2Error(
                "JBIG2 symbol dictionary refers to a segment that "
                "is not a decoded symbol dictionary")
        inputs.extend(dictionaries[referred])
    if num_new > _MAX_SYMBOLS or len(inputs) + num_new > _MAX_SYMBOLS \
            or num_exported > len(inputs) + num_new:
        raise Jbig2Error("JBIG2 symbol dictionary claims too many symbols")
    reader = _HuffmanReader(data[at + 8:])
    symbols = list(inputs)
    pixels = sum(len(row) * len(symbol)
                 for symbol in inputs for row in symbol[:1])
    # Symbol IDs in a refinement/aggregate dictionary are
    # fixed-length fields wide enough for every symbol the
    # dictionary will hold, inputs plus new (T.88 6.5.8.2.3).
    code_length = max(0, (len(inputs) + num_new - 1).bit_length())
    gr_state: list = [None, None]
    decoded = 0
    height = 0
    while decoded < num_new:
        delta_height = reader.decode(dh_table)
        if delta_height is None or delta_height <= 0:
            raise Jbig2Error("bad JBIG2 symbol delta height")
        height += delta_height
        if height > _MAX_SYMBOL_SIDE:
            raise Jbig2Error("JBIG2 symbol is too tall")
        widths = []
        class_symbols = 0
        width = 0
        while True:
            delta_width = reader.decode(dw_table)
            if delta_width is None:
                break
            width += delta_width
            if width <= 0 or width > _MAX_SYMBOL_SIDE:
                raise Jbig2Error("bad JBIG2 symbol width")
            pixels += width * height
            if pixels > _MAX_SYMBOL_PIXELS:
                raise Jbig2Error("JBIG2 symbols claim too many pixels")
            if decoded + len(widths) + 1 > num_new:
                raise Jbig2Error(
                    "JBIG2 symbol dictionary decodes more symbols "
                    "than it states")
            if refagg:
                # Each symbol's bitmap follows its width at
                # once; there is no collective bitmap.
                symbols.append(_huffman_refagg_symbol(
                    reader, agginst_table, symbols, width, height,
                    code_length, refine_template, refine_adaptive,
                    gr_state))
                decoded += 1
                class_symbols += 1
            else:
                widths.append(width)
        if refagg:
            if not class_symbols:
                raise Jbig2Error(
                    "JBIG2 symbol height class states no symbols")
            continue
        if not widths:
            raise Jbig2Error(
                "JBIG2 symbol height class states no symbols")
        bitmap_size = reader.decode(bmsize_table)
        if bitmap_size is None or bitmap_size < 0:
            raise Jbig2Error("bad JBIG2 collective bitmap size")
        reader.align()
        total_width = sum(widths)
        if total_width * height > _MAX_SYMBOL_PIXELS:
            raise Jbig2Error("JBIG2 symbols claim too many pixels")
        if bitmap_size == 0:
            # Uncompressed: each row padded to a byte boundary,
            # most significant bit first.
            stride = (total_width + 7) // 8
            start = reader.byte_offset
            if start + stride * height > len(reader.data):
                raise Jbig2Error(
                    "JBIG2 collective bitmap runs past its segment")
            collective = [
                bytearray(
                    (reader.data[start + y * stride + (x >> 3)]
                     >> (7 - (x & 7))) & 1
                    for x in range(total_width))
                for y in range(height)]
            reader.advance_bytes(stride * height)
        else:
            start = reader.byte_offset
            if start + bitmap_size > len(reader.data):
                raise Jbig2Error(
                    "JBIG2 collective bitmap runs past its segment")
            try:
                collective = decode_ccitt(
                    reader.data[start:start + bitmap_size],
                    total_width, height, k=-1)
            except CcittError as error:
                raise Jbig2Error(str(error)) from error
            reader.advance_bytes(bitmap_size)
        at = 0
        for symbol_width in widths:
            symbols.append([row[at:at + symbol_width]
                            for row in collective])
            at += symbol_width
        decoded += len(widths)
    exported: list[list[bytearray]] = []
    index = 0
    flag = 0
    while index < len(symbols):
        run = reader.decode(_HUFFMAN_TABLES[1])
        if run is None or run < 0 or index + run > len(symbols):
            raise Jbig2Error("bad JBIG2 symbol export run")
        if flag:
            exported.extend(symbols[index:index + run])
        index += run
        flag = 1 - flag
    if len(exported) != num_exported:
        raise Jbig2Error(
            "JBIG2 symbol dictionary exports a different number "
            "of symbols than it states")
    return exported



def _text_instances(
        decoder: _MqDecoder, offsets: dict[str, int],
        symbols: list[list[bytearray]], width: int, height: int,
        instances: int, strip_height: int, corner: int,
        transposed: bool, default_pixel: int, combine: int,
        ds_offset: int, refine: bool, refine_template: int,
        refine_adaptive: list[tuple[int, int]] | None,
        gr_offset: int, code_length: int,
        strip_end_required: bool = False,
        huffman=None,
        gr_state: list | None = None) -> list[bytearray]:
    """Stamp ``instances`` symbol instances onto a fresh
    ``width`` x ``height`` bitmap over ``default_pixel``: the
    text-region procedure (T.88 6.4) shared by text region
    segments and aggregate dictionary symbols, which state it
    with one-row strips, the top-left corner, OR combination, a
    white default and refinement allowed. ``offsets`` names the
    arithmetic context set of each integer decoder (IAFS, IADS,
    IADT, IAIT, IAID and, when refining, IARI, IARDW, IARDH,
    IARDX, IARDY); the sets persist across aggregate symbols in
    one dictionary, as do the refinement contexts at
    ``gr_offset``. A strip ends with the out-of-band delta S
    even when the instance count is already reached — the
    procedure checks the count only between strips — so inside
    a dictionary, where more symbols and the export runs follow
    on the same stream, that ending must be consumed
    (``strip_end_required``); a standalone text region segment
    may instead simply stop at the count, and producers do."""
    region = [bytearray([default_pixel]) * width
              for _ in range(height)]
    # Refinement contexts retained across a Huffman region's
    # refined instances (each bitmap's arithmetic stream is its
    # own stated-size block, but the contexts persist). A
    # Huffman refinement/aggregate dictionary passes one state
    # in, so its contexts also persist across its symbols.
    if gr_state is None:
        gr_state = [None, None]

    def integer(name):
        if huffman is not None:
            reader, named_tables, _id_table, _refine_tables = huffman
            return reader.decode(named_tables[name])
        return _ia_decode(decoder, offsets[name])

    first = integer("iadt")
    if first is None:
        raise Jbig2Error("bad JBIG2 text region first strip")
    strip_t = -first * strip_height
    first_s = 0
    placed = 0
    strip_count = 0
    while placed < instances:
        strip_count += 1
        if strip_count > instances + 1:
            raise Jbig2Error("JBIG2 text region has too many strips")
        delta_t = integer("iadt")
        delta_first_s = integer("iafs")
        if delta_t is None or delta_first_s is None:
            raise Jbig2Error("bad JBIG2 text strip position")
        strip_t += delta_t * strip_height
        first_s += delta_first_s
        cursor_s = first_s
        first_in_strip = True
        while True:
            if not first_in_strip:
                delta_s = integer("iads")
                if delta_s is None:
                    break
                cursor_s += delta_s + ds_offset
            first_in_strip = False
            if strip_height > 1:
                if huffman is not None:
                    # The in-strip T offset is a plain fixed-width
                    # field beside Huffman coding, not a table.
                    t_offset = huffman[0].bits(
                        strip_height.bit_length() - 1)
                else:
                    t_offset = _ia_decode(decoder, offsets["iait"])
                if t_offset is None or not 0 <= t_offset < strip_height:
                    raise Jbig2Error(
                        "bad JBIG2 text instance T offset")
            else:
                t_offset = 0
            if huffman is not None:
                # A text region segment states a run-coded ID
                # table; an aggregate dictionary symbol's IDs
                # are plain fixed-length fields instead, which
                # the caller states as that length.
                if isinstance(huffman[2], int):
                    symbol_id = huffman[0].bits(huffman[2])
                else:
                    symbol_id = huffman[0].decode(huffman[2])
                if symbol_id is None:
                    raise Jbig2Error(
                        "JBIG2 text instance symbol out of range")
            else:
                symbol_id = _iaid_decode(
                    decoder, offsets["iaid"], code_length)
            if symbol_id >= len(symbols):
                raise Jbig2Error("JBIG2 text instance symbol out of range")
            symbol = symbols[symbol_id]
            if refine:
                if huffman is not None:
                    # Huffman refinement (T.88 6.4.11): the
                    # refine flag is one plain bit, the deltas
                    # and offsets come from the selected Huffman
                    # tables, then a bitmap size, a skip to the
                    # next byte boundary, and the refinement
                    # bitmap arithmetic-coded in exactly that
                    # many bytes under a fresh arithmetic decoder
                    # (the refinement contexts themselves persist
                    # across the region's instances).
                    reader, _named, _ids, refine_tables = huffman
                    refine_flag = reader.bits(1)
                    if refine_flag:
                        deltas = [
                            reader.decode(refine_tables[name])
                            for name in ("rdw", "rdh", "rdx", "rdy")
                        ]
                        bitmap_size = reader.decode(
                            refine_tables["rsize"])
                        if any(delta is None for delta in deltas) \
                                or bitmap_size is None \
                                or bitmap_size < 0:
                            raise Jbig2Error(
                                "bad JBIG2 text instance "
                                "refinement deltas")
                        reader.align()
                        start = reader.byte_offset
                        if start + bitmap_size > len(reader.data):
                            raise Jbig2Error(
                                "JBIG2 refinement bitmap runs "
                                "past its segment")
                        block = reader.data[
                            start:start + bitmap_size]
                        reader.advance_bytes(bitmap_size)
                    else:
                        deltas = None
                        block = None
                else:
                    refine_flag = _ia_decode(
                        decoder, offsets["iari"])
                    if refine_flag not in (0, 1):
                        raise Jbig2Error(
                            "bad JBIG2 text instance refine flag")
                    block = None
                    if refine_flag:
                        deltas = [
                            _ia_decode(decoder, offsets[name])
                            for name in ("iardw", "iardh",
                                         "iardx", "iardy")
                        ]
                        if any(delta is None
                               for delta in deltas):
                            raise Jbig2Error(
                                "bad JBIG2 text instance "
                                "refinement deltas")
                if refine_flag:
                    delta_width, delta_height, ref_dx, ref_dy = \
                        deltas
                    refined_width = (len(symbol[0]) if symbol
                                     else 0) + delta_width
                    refined_height = len(symbol) + delta_height
                    if refined_width <= 0 or refined_height <= 0 \
                            or refined_width > _MAX_SYMBOL_SIDE \
                            or refined_height > _MAX_SYMBOL_SIDE \
                            or refined_width * refined_height \
                            > _MAX_SYMBOL_PIXELS:
                        raise Jbig2Error(
                            "JBIG2 refined instance claims a bad "
                            "size")
                    # The reference symbol's pixel for the
                    # refined bitmap's (x, y) sits at
                    # (x - (floor(delta/2) + offset), ...):
                    # established against an independent
                    # renderer, growing, shrinking and offset
                    # instances alike.
                    if block is not None:
                        contexts = 8192 if refine_template == 0 \
                            else 1024
                        block_decoder = _MqDecoder(block, contexts)
                        if gr_state[0] is not None:
                            block_decoder.index[:] = gr_state[0]
                            block_decoder.mps[:] = gr_state[1]
                        symbol = _refinement_bitmap(
                            b"", refined_width, refined_height,
                            symbol, refine_template,
                            refine_adaptive,
                            decoder=block_decoder,
                            dx=-(delta_width // 2 + ref_dx),
                            dy=-(delta_height // 2 + ref_dy))
                        gr_state[0] = bytes(block_decoder.index)
                        gr_state[1] = bytes(block_decoder.mps)
                    else:
                        symbol = _refinement_bitmap(
                            b"", refined_width, refined_height,
                            symbol, refine_template,
                            refine_adaptive,
                            decoder=decoder,
                            context_offset=gr_offset,
                            dx=-(delta_width // 2 + ref_dx),
                            dy=-(delta_height // 2 + ref_dy))
            symbol_height = len(symbol)
            symbol_width = len(symbol[0]) if symbol_height else 0
            # Right-side corners (and, transposed, the bottom
            # corners) name the far edge, so the cursor first
            # advances across the symbol; the other corners
            # advance after stamping instead.
            if (not transposed and corner > 1) or \
                    (transposed and not corner & 1):
                cursor_s += (symbol_height if transposed
                             else symbol_width) - 1
            s, t = cursor_s, strip_t + t_offset
            if transposed:
                stamp_x = t if corner < 2 else t - symbol_width + 1
                stamp_y = s if corner & 1 else s - symbol_height + 1
            else:
                stamp_x = s if corner < 2 else s - symbol_width + 1
                stamp_y = t if corner & 1 else t - symbol_height + 1
            _combine(region, symbol, stamp_x, stamp_y, combine)
            if (not transposed and corner < 2) or \
                    (transposed and corner & 1):
                cursor_s += (symbol_height if transposed
                             else symbol_width) - 1
            placed += 1
            if placed > instances:
                raise Jbig2Error(
                    "JBIG2 text region stamps more instances "
                    "than it states")
            if placed == instances and not strip_end_required:
                return region
    return region


def _text_region(
        segment: _Segment, page_width: int, page_height: int,
        dictionaries: dict[int, list[list[bytearray]]],
        tables: dict | None = None,
) -> tuple[list[bytearray], int, int, int]:
    """One immediate text region (T.88 6.4,
    7.4.3): region information, then strips of symbol instances
    stamped onto a region bitmap over its default pixel.

    The first integer sets the first strip's T coordinate (negated
    and in strip units, so a strip can start above the region);
    each strip then states a delta T, also in strip units, and a
    delta first-S. Within a strip, the first
    instance states its T offset inside the strip (only when the
    strip is taller than one row) and its symbol ID; each later
    instance first states a delta S to reach it (out-of-band ends
    the strip), then its T offset and ID. The reference corner
    (0 bottom-left, 1 top-left, 2 bottom-right, 3 top-right) says
    which corner of the symbol the S/T point names, and the cursor
    advance before/after stamping follows from it; transposed
    regions swap the S and T axes. An instance may instead be
    refined (SBREFINE): after its ID, a refine flag and, when set,
    width/height deltas and reference offsets state a bitmap
    re-coded against the symbol under the region's refinement
    template (template 0's two adaptive pixels follow the flags),
    and the refined bitmap is what stamps and advances the
    cursor.

    A Huffman-coded region (SBHUFF) states its table selectors
    after the flags — first S, subsequent S and delta T from the
    standard or referred-to custom tables — and, after the
    instance count, its own symbol ID table: thirty-five
    four-bit run-code lengths, then each symbol's ID code
    length run-coded with them (32 repeats the previous length
    3-6 times, 33 repeats zero 3-10 times, 34 repeats zero
    11-138 times), the ID prefixes assigned canonically. The
    in-strip T offset is a plain fixed-width field. A refined
    instance states its flag as one plain bit, its deltas and
    offsets from the selected refinement tables, and a bitmap
    size, then the refinement bitmap arithmetic-coded in that
    many bytes from the next byte boundary.
    """
    data = segment.data
    if len(data) < 17 + 2 + 4:
        raise Jbig2Error("truncated JBIG2 text region")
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
        raise Jbig2Error("JBIG2 text region outside the page")
    flags = int.from_bytes(data[17:19], "big")
    huffman = bool(flags & 0x0001)
    refine = bool(flags & 0x0002)
    refine_template = (flags >> 15) & 0x01
    at = 19
    huffman_flags = 0
    if huffman:
        if len(data) < at + 2 + 4:
            raise Jbig2Error("truncated JBIG2 text region")
        huffman_flags = int.from_bytes(data[at:at + 2], "big")
        at += 2
    refine_adaptive = None
    if refine and refine_template == 0:
        if len(data) < at + 4 + 4:
            raise Jbig2Error("truncated JBIG2 text region")
        refine_adaptive = [
            (int.from_bytes(data[at + 2 * i:at + 2 * i + 1], "big",
                            signed=True),
             int.from_bytes(data[at + 2 * i + 1:at + 2 * i + 2],
                            "big", signed=True))
            for i in range(2)
        ]
        at += 4
    strip_height = 1 << ((flags >> 2) & 0x03)
    corner = (flags >> 4) & 0x03
    transposed = bool(flags & 0x0040)
    default_pixel = 1 if flags & 0x0200 else 0
    combine = (flags >> 7) & 0x03
    ds_offset = (flags >> 10) & 0x1F
    if ds_offset >= 16:
        ds_offset -= 32
    instances = int.from_bytes(data[at:at + 4], "big")
    if instances > _MAX_INSTANCES:
        raise Jbig2Error("JBIG2 text region claims too many instances")
    symbols: list[list[bytearray]] = []
    for referred in segment.referred:
        if tables and referred in tables:
            continue  # a Huffman table, not a symbol dictionary
        if referred not in dictionaries:
            raise Jbig2Error(
                "JBIG2 text region refers to a segment that is "
                "not a decoded symbol dictionary")
        symbols.extend(dictionaries[referred])
    if instances and not symbols:
        raise Jbig2Error("JBIG2 text region has no symbols to stamp")
    if huffman:
        picker = _TablePicker(segment, tables or {})
        named_tables = {
            "iafs": picker.pick(
                huffman_flags & 0x03, (6, 7, None)),
            "iads": picker.pick(
                (huffman_flags >> 2) & 0x03, (8, 9, 10)),
            "iadt": picker.pick(
                (huffman_flags >> 4) & 0x03, (11, 12, 13)),
        }
        # Refinement selectors follow in stated order, so custom
        # tables are taken in that order too.
        refine_tables = None
        if refine:
            refine_tables = {
                "rdw": picker.pick(
                    (huffman_flags >> 6) & 0x03, (14, 15, None)),
                "rdh": picker.pick(
                    (huffman_flags >> 8) & 0x03, (14, 15, None)),
                "rdx": picker.pick(
                    (huffman_flags >> 10) & 0x03, (14, 15, None)),
                "rdy": picker.pick(
                    (huffman_flags >> 12) & 0x03, (14, 15, None)),
                "rsize": picker.pick(
                    (huffman_flags >> 14) & 0x01, (1,),
                    custom_selector=1),
            }
        reader = _HuffmanReader(data[at + 4:])
        run_table = _canonical_huffman([
            (value, reader.bits(4), 0) for value in range(35)])
        code_lengths: list[int] = []
        while len(code_lengths) < len(symbols):
            value = reader.decode(run_table)
            if value is None or value > 34:
                raise Jbig2Error(
                    "bad JBIG2 symbol ID code length run")
            if value < 32:
                code_lengths.append(value)
            elif value == 32:
                if not code_lengths:
                    raise Jbig2Error(
                        "JBIG2 symbol ID run repeats no length")
                code_lengths.extend(
                    [code_lengths[-1]] * (3 + reader.bits(2)))
            elif value == 33:
                code_lengths.extend([0] * (3 + reader.bits(3)))
            else:
                code_lengths.extend([0] * (11 + reader.bits(7)))
            if len(code_lengths) > len(symbols):
                raise Jbig2Error(
                    "JBIG2 symbol ID table states too many lengths")
        # The text region procedure itself begins on the next
        # byte boundary after the symbol ID table.
        reader.align()
        id_table = _canonical_huffman([
            (index, length, 0)
            for index, length in enumerate(code_lengths)])
        if instances and not id_table:
            raise Jbig2Error(
                "JBIG2 symbol ID table states no codes")
        region = _text_instances(
            None, {}, symbols, width, height, instances,
            strip_height, corner, transposed, default_pixel,
            combine, ds_offset, refine, refine_template,
            refine_adaptive,
            0, 0, huffman=(reader, named_tables, id_table,
                           refine_tables))
        return region, x, y, operator
    code_length = max(0, (len(symbols) - 1).bit_length())
    # IAFS, IADS, IADT and IAIT integer sets, then the symbol
    # IDs. The first integer and each strip's delta T share the
    # IADT set; delta first-S uses IAFS, delta S uses IADS and
    # the in-strip T offset uses IAIT. Refinement adds the IARI,
    # IARDW, IARDH, IARDX and IARDY integer sets and the
    # refinement contexts, all on the same arithmetic stream.
    iaid_offset = 4 * 512
    refine_offset = iaid_offset + (1 << (code_length + 1))
    gr_offset = refine_offset + 5 * 512
    contexts = gr_offset + (8192 if refine_template == 0 else 1024) \
        if refine else refine_offset
    decoder = _MqDecoder(data[at + 4:], contexts)
    offsets = {
        "iafs": 0, "iads": 512, "iadt": 1024, "iait": 1536,
        "iaid": iaid_offset, "iari": refine_offset,
        "iardw": refine_offset + 512, "iardh": refine_offset + 1024,
        "iardx": refine_offset + 1536, "iardy": refine_offset + 2048,
    }
    region = _text_instances(
        decoder, offsets, symbols, width, height, instances,
        strip_height, corner, transposed, default_pixel, combine,
        ds_offset, refine, refine_template, refine_adaptive,
        gr_offset, code_length)
    return region, x, y, operator

# Bounds for halftone pages: the collective pattern bitmap and
# the gray-scale grid are each bounded before allocation, like
# the symbol dictionary's symbols.
_MAX_PATTERNS = 65536
_MAX_PATTERN_PIXELS = 64 * 1024 * 1024
_MAX_GRID_CELLS = 16 * 1024 * 1024

# The nominal adaptive-template pixels of each generic template,
# which pattern dictionaries and halftone gray-scale planes use
# where the segment does not state its own (T.88 6.6, 6.7): a
# pattern dictionary replaces the first with (-pattern width, 0)
# so a pattern is predicted from the same place in the pattern
# before it.
_NOMINAL_ADAPTIVE = (
    ((3, -1), (-3, -1), (2, -2), (-2, -2)),
    ((3, -1),),
    ((2, -1),),
    ((2, -1),),
)


class _PatternDictionary:
    __slots__ = ("patterns", "width", "height", "gray_max")

    def __init__(self, patterns, width, height, gray_max):
        self.patterns = patterns
        self.width = width
        self.height = height
        self.gray_max = gray_max


def _pattern_dictionary(segment: _Segment) -> _PatternDictionary:
    """One pattern dictionary (T.88 6.7, 7.4.4): ``GRAYMAX + 1``
    patterns of ``HDPW`` x ``HDPH`` pixels, decoded as one
    collective bitmap that many patterns wide — MMR, or MQ
    arithmetic coding under the stated template with the first
    adaptive pixel at (-HDPW, 0) — then sliced apart."""
    data = segment.data
    if len(data) < 7:
        raise Jbig2Error("truncated JBIG2 pattern dictionary")
    flags = data[0]
    pattern_width = data[1]
    pattern_height = data[2]
    gray_max = int.from_bytes(data[3:7], "big")
    if pattern_width == 0 or pattern_height == 0:
        raise Jbig2Error("JBIG2 pattern has no size")
    count = gray_max + 1
    collective_width = count * pattern_width
    if count > _MAX_PATTERNS \
            or collective_width * pattern_height \
            > _MAX_PATTERN_PIXELS:
        raise Jbig2Error(
            "JBIG2 pattern dictionary claims too many pixels")
    if flags & 0x01:
        try:
            collective = decode_ccitt(
                data[7:], collective_width, pattern_height, k=-1)
        except CcittError as error:
            raise Jbig2Error(str(error)) from error
    else:
        template = (flags >> 1) & 0x03
        adaptive = [(-pattern_width, 0)] + list(
            _NOMINAL_ADAPTIVE[template][1:])
        collective = _arithmetic_generic_region(
            data[7:], collective_width, pattern_height,
            template, adaptive)
    patterns = [
        [row[i * pattern_width:(i + 1) * pattern_width]
         for row in collective]
        for i in range(count)
    ]
    return _PatternDictionary(
        patterns, pattern_width, pattern_height, gray_max)


def _halftone_region(
        segment: _Segment, page_width: int, page_height: int,
        dictionaries: dict[int, _PatternDictionary],
) -> tuple[list[bytearray], int, int, int]:
    """One immediate halftone region (T.88 6.6, 7.4.5): a grid
    of patterns from the referred-to pattern dictionary, chosen
    by a gray-scale image coded as Gray-coded bitplanes, most
    significant first, each plane a generic region (MMR, or MQ
    arithmetic coding under the stated template with the nominal
    adaptive pixels, all planes on one arithmetic stream).

    Cell (column ng, row mg) lands at
    x = (HGX + mg*HRY + ng*HRX) >> 8,
    y = (HGY + mg*HRX - ng*HRY) >> 8,
    so the grid may be rotated; the shift floors, including for
    negative origins. With HENABLESKIP, cells whose pattern
    would fall entirely outside the region are not coded in the
    bitplanes at all and read as gray value 0. Patterns are
    combined over the region's default pixel with HCOMBOP."""
    data = segment.data
    if len(data) < 17 + 1 + 16 + 4:
        raise Jbig2Error("truncated JBIG2 halftone region")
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
        raise Jbig2Error("JBIG2 halftone region outside the page")
    flags = data[17]
    mmr = bool(flags & 0x01)
    template = (flags >> 1) & 0x03
    enable_skip = bool(flags & 0x08)
    combine = (flags >> 4) & 0x07
    if combine > 4:
        raise Jbig2Error("bad JBIG2 combination operator")
    default_pixel = 1 if flags & 0x80 else 0
    if mmr and enable_skip:
        raise Jbig2Error(
            "JBIG2 halftone skip mask beside MMR coding is "
            "not decoded")
    grid_width = int.from_bytes(data[18:22], "big")
    grid_height = int.from_bytes(data[22:26], "big")
    grid_x = int.from_bytes(data[26:30], "big", signed=True)
    grid_y = int.from_bytes(data[30:34], "big", signed=True)
    vector_x = int.from_bytes(data[34:36], "big")
    vector_y = int.from_bytes(data[36:38], "big")
    if grid_width == 0 or grid_height == 0 \
            or grid_width * grid_height > _MAX_GRID_CELLS:
        raise Jbig2Error("JBIG2 halftone grid is too large")
    if len(segment.referred) != 1 \
            or segment.referred[0] not in dictionaries:
        raise Jbig2Error(
            "JBIG2 halftone region refers to a segment that is "
            "not a decoded pattern dictionary")
    dictionary = dictionaries[segment.referred[0]]

    def cell_position(ng: int, mg: int) -> tuple[int, int]:
        return ((grid_x + mg * vector_y + ng * vector_x) >> 8,
                (grid_y + mg * vector_x - ng * vector_y) >> 8)

    skip = None
    if enable_skip:
        skip = []
        for mg in range(grid_height):
            row = bytearray(grid_width)
            for ng in range(grid_width):
                cell_x, cell_y = cell_position(ng, mg)
                if cell_x + dictionary.width <= 0 \
                        or cell_x >= width \
                        or cell_y + dictionary.height <= 0 \
                        or cell_y >= height:
                    row[ng] = 1
            skip.append(row)
    # Gray-scale bitplanes (T.88 annex C): enough planes to
    # state GRAYMAX, most significant first; each plane's true
    # value is its coded value XOR the next-more-significant
    # plane's true value.
    planes_count = max(1, dictionary.gray_max.bit_length())
    values = [bytearray(grid_width) if planes_count <= 8
              else [0] * grid_width
              for _ in range(grid_height)]
    coded = data[38:]
    decoder = None
    if not mmr and planes_count:
        decoder = _MqDecoder(
            coded, 1 << len(_TEMPLATES[template]))
    previous: list[bytearray] | None = None
    for plane_index in range(planes_count - 1, -1, -1):
        if mmr:
            try:
                plane, consumed = decode_ccitt_prefix(
                    coded, grid_width, grid_height)
            except CcittError as error:
                raise Jbig2Error(str(error)) from error
            coded = coded[consumed:]
        else:
            plane = _arithmetic_generic_region(
                b"", grid_width, grid_height, template,
                list(_NOMINAL_ADAPTIVE[template]),
                decoder=decoder, skip=skip)
        if previous is not None:
            for mg in range(grid_height):
                plane_row = plane[mg]
                previous_row = previous[mg]
                for ng in range(grid_width):
                    plane_row[ng] ^= previous_row[ng]
        for mg in range(grid_height):
            plane_row = plane[mg]
            value_row = values[mg]
            for ng in range(grid_width):
                if plane_row[ng]:
                    value_row[ng] |= 1 << plane_index
        previous = plane
    region = [bytearray([default_pixel]) * width
              for _ in range(height)]
    # Refinement contexts retained across a Huffman region's
    # refined instances (each bitmap's arithmetic stream is its
    # own stated-size block, but the contexts persist).
    gr_state: list = [None, None]
    for mg in range(grid_height):
        for ng in range(grid_width):
            # A value past GRAYMAX (possible when it is not one
            # less than a power of two) stamps the darkest
            # pattern, as reference decoders do.
            value = min(values[mg][ng], dictionary.gray_max)
            cell_x, cell_y = cell_position(ng, mg)
            _combine(region, dictionary.patterns[value],
                     cell_x, cell_y, combine)
    return region, x, y, operator


# Refinement context pixels (T.88 6.3.5.3, figures 12-13) as
# (in the reference bitmap, dx, dy) in context-bit order. Template
# 0 takes thirteen: four already-decoded pixels of the current
# bitmap and the reference's 3x3 neighbourhood, with one adaptive
# pixel in each bitmap replacing the (-1, -1) slot of its bitmap
# (``None`` below; the segment states both, nominally (-1, -1)
# each). Template 1 takes ten: the same four current pixels and
# six reference pixels. Bit order only has to partition
# neighbourhoods the way the encoder's did — relabelling contexts
# consistently changes nothing in an arithmetic stream — but the
# pixel sets themselves are the standard's, established against an
# independent renderer pixel for pixel.
_REFINEMENT_TEMPLATES = (
    ((False, -1, 0), (False, 1, -1), (False, 0, -1), None,
     (True, -1, -1), (True, 0, -1), (True, 1, -1),
     (True, -1, 0), (True, 0, 0), (True, 1, 0),
     (True, -1, 1), (True, 0, 1), (True, 1, 1)),
    ((False, -1, 0), (False, 1, -1), (False, 0, -1),
     (False, -1, -1),
     (True, 0, -1), (True, -1, 0), (True, 0, 0), (True, 1, 0),
     (True, 0, 1), (True, 1, 1)),
)


def _refinement_bitmap(
        data: bytes, width: int, height: int,
        reference: list[bytearray], template: int,
        adaptive: list[tuple[int, int]] | None = None,
        decoder: _MqDecoder | None = None,
        context_offset: int = 0,
        dx: int = 0, dy: int = 0,
        typical: bool = False) -> list[bytearray]:
    """Decode one refinement bitmap (T.88 6.3) against
    ``reference``, whose pixel for current (x, y) sits at
    (x + dx, y + dy); pixels outside either bitmap read as 0.
    ``adaptive`` is template 0's two stated pixels, the current
    bitmap's first. The current adaptive pixel must fall in the
    field of already-decoded pixels, as in a generic region.
    With ``typical`` (TPGRON, T.88 6.3.5.6), each row starts
    with an SLTP bit toggling LTP, decoded under the reused
    context whose only set pixel is the reference centre
    (figures 14-15); while LTP is 1, a pixel whose 3x3
    reference neighbourhood is uniform is not coded and takes
    that uniform value, and the rest decode as usual."""
    layout = []
    taken = iter(adaptive or ())
    for entry in _REFINEMENT_TEMPLATES[template]:
        if entry is None:
            layout.append((False,) + next(taken))
        elif template == 0 and entry == (True, -1, -1):
            layout.append((True,) + next(taken))
        else:
            layout.append(entry)
    for in_reference, px, py in layout:
        if not in_reference and (py > 0 or py < -128
                                 or px < -255 or px > 127
                                 or (py == 0 and px >= 0)):
            raise Jbig2Error(
                "JBIG2 adaptive template pixel out of field")
    if decoder is None:
        decoder = _MqDecoder(data, 1 << len(layout))
    ref_height = len(reference)
    ref_width = len(reference[0]) if ref_height else 0

    def reference_pixel(rx: int, ry: int) -> int:
        if 0 <= rx < ref_width and 0 <= ry < ref_height:
            return reference[ry][rx]
        return 0

    sltp_context = 1 << layout.index((True, 0, 0))
    rows: list[bytearray] = []
    ltp = 0
    for y in range(height):
        if typical:
            ltp ^= decoder.decode(context_offset + sltp_context)
        row = bytearray(width)
        rows.append(row)
        for x in range(width):
            if ltp:
                centre = reference_pixel(x + dx - 1, y + dy - 1)
                if all(reference_pixel(x + dx + ox, y + dy + oy)
                       == centre
                       for oy in (-1, 0, 1) for ox in (-1, 0, 1)):
                    row[x] = centre
                    continue
            context = 0
            for bit, (in_reference, px, py) in enumerate(layout):
                if in_reference:
                    rx, ry = x + dx + px, y + dy + py
                    if 0 <= rx < ref_width and 0 <= ry < ref_height \
                            and reference[ry][rx]:
                        context |= 1 << bit
                else:
                    cx, cy = x + px, y + py
                    if 0 <= cx < width and 0 <= cy < y + 1 \
                            and rows[cy][cx]:
                        context |= 1 << bit
            row[x] = decoder.decode(context_offset + context)
    return rows


def _refinement_region(
        segment: _Segment, page_width: int, page_height: int,
        intermediates: dict[int, list[bytearray]],
) -> tuple[list[bytearray], int, int, int]:
    """One generic refinement region segment (T.88 6.3, 7.4.7):
    region information, a flags byte (bit 0 the template, bit 1
    typical prediction), template 0's two adaptive pixels, then
    the coded bitmap, re-coded against the referred-to
    intermediate region's bitmap aligned at its top-left corner,
    with typical prediction when the flags state it."""
    data = segment.data
    if len(data) < 18:
        raise Jbig2Error("truncated JBIG2 refinement region")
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
        raise Jbig2Error("JBIG2 refinement region outside the page")
    flags = data[17]
    template = flags & 0x01
    adaptive = None
    at = 18
    if template == 0:
        if len(data) < at + 4:
            raise Jbig2Error("truncated JBIG2 refinement region")
        adaptive = [
            (int.from_bytes(data[at + 2 * i:at + 2 * i + 1], "big",
                            signed=True),
             int.from_bytes(data[at + 2 * i + 1:at + 2 * i + 2],
                            "big", signed=True))
            for i in range(2)
        ]
        at += 4
    if len(segment.referred) != 1 \
            or segment.referred[0] not in intermediates:
        raise Jbig2Error(
            "JBIG2 refinement region refers to a segment that is "
            "not a decoded intermediate region")
    rows = _refinement_bitmap(
        data[at:], width, height,
        intermediates[segment.referred[0]], template, adaptive,
        typical=bool(flags & 0x02))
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
    ``/JBIG2Globals`` stream when present; symbol and pattern
    dictionaries there (the usual scanned-text layout) are
    decoded and may be referred to by the page's text and
    halftone regions, as may dictionaries in the page stream
    itself.
    """
    if width <= 0 or height <= 0:
        raise Jbig2Error("JBIG2 image has no size")
    dictionaries: dict[int, list[list[bytearray]]] = {}
    pattern_dictionaries: dict[int, _PatternDictionary] = {}
    tables: dict[int, tuple] = {}
    if globals_data:
        for segment in _parse_segments(globals_data):
            if segment.type == _TABLES:
                tables[segment.number] = _custom_huffman_table(segment)
            elif segment.type == _SYMBOL_DICTIONARY:
                dictionaries[segment.number] = _symbol_dictionary(
                    segment, dictionaries, tables)
            elif segment.type == _PATTERN_DICTIONARY:
                pattern_dictionaries[segment.number] = \
                    _pattern_dictionary(segment)
            elif segment.type in _UNSUPPORTED_PAINTING:
                raise Jbig2Error(
                    f"JBIG2 {_UNSUPPORTED_PAINTING[segment.type]} "
                    "is not decoded yet")
            elif segment.type not in (
                    _END_OF_PAGE, _END_OF_FILE, _END_OF_STRIPE,
                    _PROFILES, _EXTENSION):
                # A painting segment in the globals would paint a
                # page that is not there; refuse rather than drop
                # it silently.
                raise Jbig2Error(
                    "JBIG2 globals stream holds a segment that is "
                    "not a dictionary")
    segments = _parse_segments(data)
    page: list[bytearray] | None = None
    painted = False
    intermediates: dict[int, list[bytearray]] = {}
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
        elif segment.type == _SYMBOL_DICTIONARY:
            dictionaries[segment.number] = _symbol_dictionary(
                segment, dictionaries, tables)
        elif segment.type == _PATTERN_DICTIONARY:
            pattern_dictionaries[segment.number] = \
                _pattern_dictionary(segment)
        elif segment.type == _TABLES:
            tables[segment.number] = _custom_huffman_table(segment)
        elif segment.type in (_IMMEDIATE_HALFTONE_REGION,
                              _IMMEDIATE_LOSSLESS_HALFTONE_REGION):
            if page is None:
                raise Jbig2Error(
                    "JBIG2 region before its page information")
            rows, x, y, operator = _halftone_region(
                segment, width, height, pattern_dictionaries)
            _combine(page, rows, x, y, operator)
            painted = True
        elif segment.type in (_IMMEDIATE_TEXT_REGION,
                              _IMMEDIATE_LOSSLESS_TEXT_REGION):
            if page is None:
                raise Jbig2Error(
                    "JBIG2 region before its page information")
            rows, x, y, operator = _text_region(
                segment, width, height, dictionaries, tables)
            _combine(page, rows, x, y, operator)
            painted = True
        elif segment.type in (
                _INTERMEDIATE_GENERIC_REGION,
                _INTERMEDIATE_TEXT_REGION,
                _INTERMEDIATE_HALFTONE_REGION,
                _INTERMEDIATE_GENERIC_REFINEMENT_REGION):
            # An intermediate region paints nothing itself; its
            # bitmap is kept for a refinement region to re-code
            # against. Bounded like any region, and the store is
            # bounded by the segment cap.
            if page is None:
                raise Jbig2Error(
                    "JBIG2 region before its page information")
            if segment.type == _INTERMEDIATE_GENERIC_REGION:
                if segment.referred:
                    raise Jbig2Error(
                        "JBIG2 generic region referring to other "
                        "segments is not decoded yet")
                rows, _, _, _ = _generic_region(
                    segment, width, height)
            elif segment.type == _INTERMEDIATE_TEXT_REGION:
                rows, _, _, _ = _text_region(
                    segment, width, height, dictionaries, tables)
            elif segment.type == _INTERMEDIATE_HALFTONE_REGION:
                rows, _, _, _ = _halftone_region(
                    segment, width, height, pattern_dictionaries)
            else:
                rows, _, _, _ = _refinement_region(
                    segment, width, height, intermediates)
            intermediates[segment.number] = rows
        elif segment.type in (
                _IMMEDIATE_GENERIC_REFINEMENT_REGION,
                _IMMEDIATE_LOSSLESS_GENERIC_REFINEMENT_REGION):
            if page is None:
                raise Jbig2Error(
                    "JBIG2 region before its page information")
            rows, x, y, operator = _refinement_region(
                segment, width, height, intermediates)
            _combine(page, rows, x, y, operator)
            painted = True
        elif segment.type in (_END_OF_PAGE, _END_OF_FILE,
                              _END_OF_STRIPE, _PROFILES, _EXTENSION):
            continue  # bookkeeping; nothing paints
        elif segment.type in _UNSUPPORTED_PAINTING:
            raise Jbig2Error(
                f"JBIG2 {_UNSUPPORTED_PAINTING[segment.type]} "
                "is not decoded yet")
        else:
            raise Jbig2Error(
                f"unknown JBIG2 segment type {segment.type}")
    if page is None:
        raise Jbig2Error("JBIG2 stream has no page information")
    if not painted:
        raise Jbig2Error("JBIG2 stream paints nothing")
    return page
