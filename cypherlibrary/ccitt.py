"""CCITT fax (T.4 / T.6) decoding for scanned PDF images.

Scanned books are usually bilevel images compressed with the
CCITTFaxDecode filter: Group 3 one-dimensional (Modified Huffman),
Group 3 two-dimensional (Modified READ), or Group 4
(Modified Modified READ). This module decodes all three to rows of
pixels (1 = black, 0 = white) under caller-supplied dimensions, so
the reader can show a scanned page instead of dropping it.

The input is hostile: every run is bounded by the stated width,
the number of mode codes per row is bounded, and a stream that
runs out, overruns the width, or uses an unknown code raises
:class:`CcittError` rather than guessing. Nothing here allocates
beyond the stated width x height the caller already capped.
"""

from __future__ import annotations


class CcittError(ValueError):
    """The fax stream does not decode as claimed."""


_WHITE_TERMINATING = ['00110101', '000111', '0111', '1000', '1011', '1100', '1110', '1111', '10011', '10100', '00111', '01000', '001000', '000011', '110100', '110101', '101010', '101011', '0100111', '0001100', '0001000', '0010111', '0000011', '0000100', '0101000', '0101011', '0010011', '0100100', '0011000', '00000010', '00000011', '00011010', '00011011', '00010010', '00010011', '00010100', '00010101', '00010110', '00010111', '00101000', '00101001', '00101010', '00101011', '00101100', '00101101', '00000100', '00000101', '00001010', '00001011', '01010010', '01010011', '01010100', '01010101', '00100100', '00100101', '01011000', '01011001', '01011010', '01011011', '01001010', '01001011', '00110010', '00110011', '00110100']
_WHITE_MAKEUP = {64: '11011', 128: '10010', 192: '010111', 256: '0110111', 320: '00110110', 384: '00110111', 448: '01100100', 512: '01100101', 576: '01101000', 640: '01100111', 704: '011001100', 768: '011001101', 832: '011010010', 896: '011010011', 960: '011010100', 1024: '011010101', 1088: '011010110', 1152: '011010111', 1216: '011011000', 1280: '011011001', 1344: '011011010', 1408: '011011011', 1472: '010011000', 1536: '010011001', 1600: '010011010', 1664: '011000', 1728: '010011011', 1792: '00000001000', 1856: '00000001100', 1920: '00000001101', 1984: '000000010010', 2048: '000000010011', 2112: '000000010100', 2176: '000000010101', 2240: '000000010110', 2304: '000000010111', 2368: '000000011100', 2432: '000000011101', 2496: '000000011110', 2560: '000000011111'}
_BLACK_TERMINATING = ['0000110111', '010', '11', '10', '011', '0011', '0010', '00011', '000101', '000100', '0000100', '0000101', '0000111', '00000100', '00000111', '000011000', '0000010111', '0000011000', '0000001000', '00001100111', '00001101000', '00001101100', '00000110111', '00000101000', '00000010111', '00000011000', '000011001010', '000011001011', '000011001100', '000011001101', '000001101000', '000001101001', '000001101010', '000001101011', '000011010010', '000011010011', '000011010100', '000011010101', '000011010110', '000011010111', '000001101100', '000001101101', '000011011010', '000011011011', '000001010100', '000001010101', '000001010110', '000001010111', '000001100100', '000001100101', '000001010010', '000001010011', '000000100100', '000000110111', '000000111000', '000000100111', '000000101000', '000001011000', '000001011001', '000000101011', '000000101100', '000001011010', '000001100110', '000001100111']
_BLACK_MAKEUP = {64: '0000001111', 128: '000011001000', 192: '000011001001', 256: '000001011011', 320: '000000110011', 384: '000000110100', 448: '000000110101', 512: '0000001101100', 576: '0000001101101', 640: '0000001001010', 704: '0000001001011', 768: '0000001001100', 832: '0000001001101', 896: '0000001110010', 960: '0000001110011', 1024: '0000001110100', 1088: '0000001110101', 1152: '0000001110110', 1216: '0000001110111', 1280: '0000001010010', 1344: '0000001010011', 1408: '0000001010100', 1472: '0000001010101', 1536: '0000001011010', 1600: '0000001011011', 1664: '0000001100100', 1728: '0000001100101', 1792: '00000001000', 1856: '00000001100', 1920: '00000001101', 1984: '000000010010', 2048: '000000010011', 2112: '000000010100', 2176: '000000010101', 2240: '000000010110', 2304: '000000010111', 2368: '000000011100', 2432: '000000011101', 2496: '000000011110', 2560: '000000011111'}

_EOL = "000000000001"
# Two-dimensional mode codes (T.4 MR / T.6 MMR), longest first so
# prefix matching in _read_mode is unambiguous.
_MODES = (
    ("0000010", -3),   # vertical, 3 left
    ("0000011", 3),    # vertical, 3 right
    ("000010", -2),    # vertical, 2 left
    ("000011", 2),     # vertical, 2 right
    ("0001", "pass"),
    ("001", "horizontal"),
    ("010", -1),       # vertical, 1 left
    ("011", 1),        # vertical, 1 right
    ("1", 0),          # vertical, aligned
)


def _code_table(terminating, makeup):
    table = {}
    for run, code in enumerate(terminating):
        table[code] = (run, True)
    for run, code in makeup.items():
        table[code] = (run, False)
    return table


_WHITE_CODES = _code_table(_WHITE_TERMINATING, _WHITE_MAKEUP)
_BLACK_CODES = _code_table(_BLACK_TERMINATING, _BLACK_MAKEUP)
_MAX_CODE_BITS = max(len(code) for code in
                     list(_WHITE_CODES) + list(_BLACK_CODES))


class _BitReader:
    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0  # bit position

    def bit(self) -> int:
        if self.pos >= len(self.data) * 8:
            raise CcittError("fax stream ended early")
        byte = self.data[self.pos // 8]
        value = (byte >> (7 - self.pos % 8)) & 1
        self.pos += 1
        return value

    def peek(self, count: int) -> str:
        bits = []
        for offset in range(count):
            at = self.pos + offset
            if at >= len(self.data) * 8:
                break
            bits.append("1" if self.data[at // 8] >> (7 - at % 8) & 1
                        else "0")
        return "".join(bits)

    def align_byte(self) -> None:
        self.pos = (self.pos + 7) // 8 * 8

    def skip_eol(self) -> bool:
        """Consume an end-of-line code if one is next. Fill bits
        (extra zeros before the 1) are part of the code."""
        ahead = self.peek(64)
        zeros = len(ahead) - len(ahead.lstrip("0"))
        if zeros >= 11 and ahead[zeros:zeros + 1] == "1":
            self.pos += zeros + 1
            return True
        return False


def _read_run(reader: _BitReader, black: bool, width: int) -> int:
    """One Modified Huffman run of the given colour. Makeup codes
    add up until a terminating code ends the run."""
    table = _BLACK_CODES if black else _WHITE_CODES
    total = 0
    while True:
        code = ""
        while code not in table:
            if len(code) >= _MAX_CODE_BITS:
                raise CcittError("unknown fax run code")
            code += str(reader.bit())
        run, terminating = table[code]
        total += run
        if total > width:
            raise CcittError("fax run overruns the stated width")
        if terminating:
            return total


def _decode_1d_row(reader: _BitReader, width: int) -> bytearray:
    row = bytearray(width)
    at = 0
    black = False  # every row starts with a white run, possibly 0
    while at < width:
        run = _read_run(reader, black, width)
        if at + run > width:
            raise CcittError("fax row overruns the stated width")
        if black:
            row[at:at + run] = b"\x01" * run
        at += run
        black = not black
        if run == 0 and at == 0 and not black:
            # A zero white run followed by a zero black run would
            # spin; the black run is read next, so only refuse a
            # second consecutive zero pair via the width check in
            # _read_run plus this guard on returning to white at 0.
            raise CcittError("fax row makes no progress")
    return row


def _changing_elements(row: bytearray, width: int) -> list[int]:
    """Positions where the colour changes, plus the width as a
    sentinel changing element past the last pixel."""
    changes = []
    colour = 0  # virtual white before the first pixel
    for at, pixel in enumerate(row):
        if pixel != colour:
            changes.append(at)
            colour = pixel
    changes.append(width)
    return changes


def _colour_after(row: bytearray, width: int, change: int) -> int:
    """Colour a changing element switches to. The sentinel at the
    width switches to the opposite of the last pixel."""
    if change >= width:
        return 1 - row[width - 1] if width else 1
    return row[change]


_MODE_TABLE = dict(_MODES)


def _read_mode(reader: _BitReader):
    code = ""
    while code not in _MODE_TABLE:
        if len(code) >= 7:
            raise CcittError("unknown fax two-dimensional mode")
        code += str(reader.bit())
    return _MODE_TABLE[code]


def _decode_2d_row(reader: _BitReader, width: int,
                   reference: bytearray) -> bytearray:
    row = bytearray(width)
    changes = _changing_elements(reference, width)
    a0 = -1  # last changing element placed; -1 is before pixel 0
    filled = 0
    colour = 0  # white
    # Index of the first changing element past a0. a0 never moves
    # backwards (pass/vertical land on or past it, horizontal lands
    # on the filled count, which is never behind it), so this index
    # only advances. Rescanning `changes` from the start for every
    # mode made decoding quadratic in the width: an alternating
    # reference row at the 20,000-column cap cost seconds per row
    # and, over the 800 rows the pixel cap allows there, hours of
    # CPU from a two-megabyte stream — every stated cap obeyed.
    # The colour a changing element switches to alternates along
    # the list (the width sentinel included), so b1 — the first
    # element past a0 switching to the other colour — is that first
    # element or the one after it, never further.
    index = 0
    # Each mode either fills pixels or flips the colour at a fixed
    # spot; bound the modes so a hostile stream cannot spin here.
    for _ in range(2 * width + 16):
        if filled >= width:
            return row
        while index < len(changes) and changes[index] <= a0:
            index += 1
        b1 = width
        b2 = width
        for at in (index, index + 1):
            if at < len(changes) and _colour_after(
                    reference, width, changes[at]) != colour:
                b1 = changes[at]
                b2 = changes[at + 1] \
                    if at + 1 < len(changes) else width
                break
        mode = _read_mode(reader)
        if mode == "pass":
            if b2 < filled:
                raise CcittError("fax pass mode goes backwards")
            if colour:
                row[filled:b2] = b"\x01" * (b2 - filled)
            filled = b2
            a0 = b2
        elif mode == "horizontal":
            first = _read_run(reader, bool(colour), width)
            second = _read_run(reader, not colour, width)
            if filled + first + second > width:
                raise CcittError("fax row overruns the stated width")
            if colour:
                row[filled:filled + first] = b"\x01" * first
            else:
                start = filled + first
                row[start:start + second] = b"\x01" * second
            filled += first + second
            a0 = filled
        else:  # vertical offset from b1
            a1 = b1 + mode
            if a1 < filled or a1 > width:
                raise CcittError("fax vertical mode out of range")
            if colour:
                row[filled:a1] = b"\x01" * (a1 - filled)
            filled = a1
            a0 = a1
            colour = 1 - colour
    raise CcittError("fax row has too many mode codes")


def decode_ccitt(data: bytes, width: int, height: int, *,
                 k: int = 0, end_of_line: bool = False,
                 encoded_byte_align: bool = False) -> list[bytearray]:
    """Decode a CCITTFaxDecode stream to ``height`` rows of
    ``width`` pixels (1 = black, 0 = white).

    ``k`` is the PDF ``/K`` parameter: negative for Group 4,
    zero for Group 3 one-dimensional, positive for Group 3
    two-dimensional (each row's tag bit chooses). Raises
    :class:`CcittError` on any stream that does not decode to
    exactly the stated shape; trailing end-of-block codes and
    padding after the last row are ignored.
    """
    if width <= 0 or height <= 0:
        raise CcittError("fax image has no size")
    reader = _BitReader(data)
    rows: list[bytearray] = []
    reference = bytearray(width)  # imaginary all-white row above
    for _ in range(height):
        if encoded_byte_align:
            reader.align_byte()
        if k < 0:
            row = _decode_2d_row(reader, width, reference)
        elif k == 0:
            if end_of_line:
                reader.skip_eol()
            row = _decode_1d_row(reader, width)
        else:
            if not reader.skip_eol():
                raise CcittError("fax row lacks its end-of-line code")
            tag = reader.bit()
            if tag == 1:
                row = _decode_1d_row(reader, width)
            else:
                row = _decode_2d_row(reader, width, reference)
        rows.append(row)
        reference = row
    return rows


def decode_ccitt_prefix(data: bytes, width: int,
                        height: int) -> tuple[list[bytearray], int]:
    """Decode one Group 4 (MMR) bitmap at the start of ``data``
    and report how many bytes it occupied, so a caller holding
    several concatenated MMR bitmaps (JBIG2 halftone gray-scale
    bitplanes) can find the next one. The end-of-block code (two
    end-of-line codes) is consumed when present, and the count
    is rounded up to a whole byte, which is where the next
    bitmap starts."""
    if width <= 0 or height <= 0:
        raise CcittError("fax image has no size")
    reader = _BitReader(data)
    rows: list[bytearray] = []
    reference = bytearray(width)
    for _ in range(height):
        row = _decode_2d_row(reader, width, reference)
        rows.append(row)
        reference = row
    if reader.skip_eol():
        reader.skip_eol()
    reader.align_byte()
    return rows, reader.pos // 8
