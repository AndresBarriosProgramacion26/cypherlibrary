"""JPEG 2000 EBCOT tier-1 decoding (ITU-T T.800 annexes C and D).

This is the stage after ``jpeg2000.parse_packets``: tier-2 locates
every code-block contribution's bytes, and this module turns those
bytes into quantized wavelet coefficients. It contains the MQ
binary arithmetic decoder (annex C: INITDEC, DECODE and BYTEIN with
the 47-state probability-estimation table), the raw bit reader the
selective arithmetic-coding bypass uses, and the three EBCOT coding
passes (significance propagation, magnitude refinement and cleanup,
with the zero-coding, sign, magnitude-refinement, run-length and
uniform contexts of annex D).

Coefficients are returned as signed integers holding twice the
midpoint reconstruction of the quantized coefficient: a coefficient
that became significant at bit-plane ``p`` starts at ``3 << p`` in
magnitude (the midpoint of ``[2**p, 2**(p+1))`` is ``1.5 * 2**p``,
and doubling keeps the half), each refinement bit moves it by
``1 << plane``, and zero stays zero. When every plane down to plane
0 was decoded a non-zero coefficient therefore reads
``sign * (2 * abs(q) + 1)`` for the exact quantized value ``q``, and
when the passes stop early the value is the midpoint of the
interval the decoded bits still allow, which is what inverse
quantization wants. ``DecodedCodeBlock.lowest_bitplane`` says which
plane the last decoded pass belonged to (0 is the quantized
coefficient's least significant plane), so a later stage can tell a
complete block from a truncated one.

Integration point: ``decode_packets(data, header, packets)`` groups
the contributions ``parse_packets`` returns by code-block, orders
them by layer, concatenates their bytes into the block's single MQ
segment (code-block style 0, the only family tier-2 locates today;
the context-reset, vertically-causal and segmentation-symbol styles
also keep one segment and are accepted), computes each subband's
magnitude bit-planes ``Mb = guard_bits + exponent - 1`` from the
header's quantization (including the scalar-derived rule and any
ROI shift, which is added to ``Mb`` and reported back in
``roi_shift`` for the de-shift a later stage owes), and returns one
``DecodedCodeBlock`` per code-block that contributed, keyed by
``(tile, component, resolution, subband, precinct, block_x,
block_y)`` with the block's subband bounds inside the result.
Code-blocks that never contributed are absent and read as zero.
When tier-2 learns to split a contribution into the separately
length-coded segments of the bypass/termination styles, it should
hand those segments to ``decode_codeblock`` directly, which already
decodes them; ``decode_packets`` refuses those styles by name
rather than concatenating bytes that were terminated separately.

The input is hostile: block geometry is capped at the T.800 limits
(each side at most 1024, area at most 4096), magnitude bit-planes,
zero bit-planes, pass counts, segment counts and segment bytes are
capped before work starts, a pass count past what the stated planes
can carry is refused, segment/pass combinations that mix raw and MQ
passes or break a termination style are refused, and every loop is
bounded by the block area and the pass count, so malformed bytes
decode to bounded garbage or a named refusal, never to unbounded
work. Bytes past the end of a segment read as the 0xFF padding
annex D prescribes, so a truncated contribution still decodes the
passes it claims, within those bounds.
"""

from __future__ import annotations

from dataclasses import dataclass

from .jpeg2000 import (
    CodeBlockContribution,
    CodestreamHeader,
    Jpeg2000Error,
    Packet,
)

# Bounds. Code-block sides and area are the T.800 A.6.1 limits the
# header parser already enforces on the stated size; a block cut by
# a subband edge is smaller, never larger. Magnitude bit-planes cap
# at 64: guard bits (at most 7) plus a five-bit exponent give at
# most 37, and an ROI shift adds the rest of the headroom. A block
# of 4096 coefficients over at most 64 planes cannot legitimately
# carry megabytes of segment bytes; four mebibytes is generous.
MAX_CODEBLOCK_SIDE = 1024
MAX_CODEBLOCK_AREA = 4096
MAX_MAGNITUDE_BITPLANES = 64
MAX_ZERO_BITPLANES = 64
MAX_SEGMENTS = 512
MAX_SEGMENT_BYTES = 4 * 1024 * 1024
MAX_TOTAL_COEFFICIENTS = 64 * 1024 * 1024

_SUBBANDS = ("LL", "HL", "LH", "HH")

# Code-block style bits (T.800 table A.19).
STYLE_BYPASS = 0x01
STYLE_RESET_CONTEXTS = 0x02
STYLE_TERMINATION_ALL = 0x04
STYLE_VERTICALLY_CAUSAL = 0x08
STYLE_PREDICTABLE_TERMINATION = 0x10
STYLE_SEGMENTATION_SYMBOLS = 0x20
_STYLE_KNOWN = 0x3F
# Styles whose contributions stay one MQ segment, so the per-layer
# bytes tier-2 locates may simply be concatenated.
_STYLE_SINGLE_SEGMENT = (
    STYLE_RESET_CONTEXTS | STYLE_VERTICALLY_CAUSAL
    | STYLE_SEGMENTATION_SYMBOLS)

# Context labels (T.800 D.3): 0..8 zero coding, 9..13 sign,
# 14..16 magnitude refinement, 17 run-length, 18 uniform.
_CONTEXTS = 19
_CTX_SIGN = 9
_CTX_MAGNITUDE = 14
_CTX_RUN_LENGTH = 17
_CTX_UNIFORM = 18

# The MQ probability-estimation table (T.800 table C.2): for each of
# the 47 states, the LPS interval size Qe, the next state after an
# MPS / an LPS, and whether an LPS swaps which symbol is the MPS.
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

_MASK32 = 0xFFFFFFFF


class MqDecoder:
    """The MQ binary arithmetic decoder over one codeword segment.

    ``data`` is the segment's bytes; past its end the decoder reads
    the synthesized 0xFF padding of annex D, so asking for more
    decisions than the segment carries still terminates — the
    caller bounds how many decisions are ever asked for. A 0xFF
    byte followed by a byte above 0x8F is a marker, not data, and
    is not consumed; after a 0xFF data byte the next byte carries
    only seven bits (the stuffed zero that keeps coded data from
    looking like a marker).

    Contexts live outside the segment: ``reset_contexts`` applies
    the tier-1 initial states (table D.7), and a decoder created
    for the next segment of the same code-block keeps the contexts
    it is handed, which is what the termination styles require.
    """

    __slots__ = ("_data", "_pos", "_c", "_a", "_ct", "_index", "_mps")

    def __init__(self, data: bytes, contexts: int = _CONTEXTS) -> None:
        if not isinstance(data, (bytes, bytearray, memoryview)):
            raise Jpeg2000Error(
                "JPEG 2000 MQ segment is not a bytes-like object")
        if len(data) > MAX_SEGMENT_BYTES:
            raise Jpeg2000Error(
                f"JPEG 2000 MQ segment of {len(data)} bytes is more "
                f"than the {MAX_SEGMENT_BYTES} this reader accepts")
        if contexts <= 0 or contexts > 4096:
            raise Jpeg2000Error(
                f"JPEG 2000 MQ context count {contexts} is not sane")
        self._data = bytes(data)
        self._index = bytearray(contexts)
        self._mps = bytearray(contexts)
        self.reset_contexts()
        self.restart()

    def reset_contexts(self) -> None:
        """The initial context states of table D.7: every context in
        state 0 with MPS 0, except zero-coding context 0 (state 4),
        the run-length context (state 3) and the uniform context
        (state 46, whose Qe keeps it there). Contexts past the
        tier-1 nineteen, if any were asked for, start at state 0."""
        for context in range(len(self._index)):
            self._index[context] = 0
            self._mps[context] = 0
        if len(self._index) > _CTX_UNIFORM:
            self._index[0] = 4
            self._index[_CTX_RUN_LENGTH] = 3
            self._index[_CTX_UNIFORM] = 46

    def adopt_contexts(self, other: "MqDecoder") -> None:
        """Take over another decoder's context states, keeping this
        segment's bytes and registers. Used between the terminated
        segments of one code-block."""
        if len(other._index) != len(self._index):
            raise Jpeg2000Error(
                "JPEG 2000 MQ context counts differ between segments")
        self._index[:] = other._index
        self._mps[:] = other._mps

    def restart(self) -> None:
        """INITDEC: prime the code register from the segment's
        first bytes. Contexts are untouched."""
        self._pos = 0
        self._c = (self._at(0) << 16) & _MASK32
        self._byte_in()
        self._c = (self._c << 7) & _MASK32
        self._ct -= 7
        self._a = 0x8000

    def _at(self, position: int) -> int:
        if position < len(self._data):
            return self._data[position]
        return 0xFF

    def _byte_in(self) -> None:
        """BYTEIN: bring the next byte into the code register."""
        if self._at(self._pos) == 0xFF:
            following = self._at(self._pos + 1)
            if following > 0x8F:
                # A marker: the segment has ended, feed padding.
                self._c = (self._c + 0xFF00) & _MASK32
                self._ct = 8
                return
            self._pos += 1
            self._c = (self._c + (following << 9)) & _MASK32
            self._ct = 7
            return
        self._pos += 1
        self._c = (self._c + (self._at(self._pos) << 8)) & _MASK32
        self._ct = 8

    def decode(self, context: int) -> int:
        """DECODE: one binary decision under ``context``."""
        if context < 0 or context >= len(self._index):
            raise Jpeg2000Error(
                f"JPEG 2000 MQ context {context} is outside the "
                f"{len(self._index)} contexts")
        index = self._index[context]
        mps = self._mps[context]
        qe = _QE[index]
        # The interval splits into A-Qe and Qe; the symbols swap
        # intervals when A-Qe < Qe, so the smaller interval always
        # belongs to the LPS (conditional exchange).
        self._a -= qe
        if (self._c >> 16) < qe:
            if self._a < qe:
                decision = mps
                self._index[context] = _NMPS[index]
            else:
                decision = 1 - mps
                if _SWITCH[index]:
                    self._mps[context] = 1 - mps
                self._index[context] = _NLPS[index]
            self._a = qe
        else:
            self._c = (self._c - (qe << 16)) & _MASK32
            if self._a & 0x8000:
                return mps
            if self._a < qe:
                decision = 1 - mps
                if _SWITCH[index]:
                    self._mps[context] = 1 - mps
                self._index[context] = _NLPS[index]
            else:
                decision = mps
                self._index[context] = _NMPS[index]
        self._renormalize()
        return decision

    def _renormalize(self) -> None:
        # A is at least 0x8000 before a decision and Qe at most
        # 0x5601, so the interval never collapses to zero and this
        # loop runs at most fifteen times; the bound is a guard,
        # not a path malformed input can reach.
        for _ in range(32):
            if self._ct == 0:
                self._byte_in()
            self._a <<= 1
            self._c = (self._c << 1) & _MASK32
            self._ct -= 1
            if self._a & 0x8000:
                return
        raise Jpeg2000Error(
            "JPEG 2000 MQ interval failed to renormalize")


class _RawDecoder:
    """The raw bit reader of the selective arithmetic-coding bypass
    (D.6): bits most-significant first, the first bit after a 0xFF
    byte dropped, padding 1 bits past the segment's end."""

    __slots__ = ("_data", "_pos", "_byte", "_ct")

    def __init__(self, data: bytes) -> None:
        self._data = data
        self._pos = 0
        self._byte = 0
        self._ct = 0

    def bit(self) -> int:
        if self._ct == 0:
            if self._byte == 0xFF:
                following = (self._data[self._pos]
                             if self._pos < len(self._data) else 0xFF)
                if following > 0x8F:
                    self._byte, self._ct = 0xFF, 8
                else:
                    self._pos += 1
                    self._byte, self._ct = following, 7
            else:
                if self._pos < len(self._data):
                    self._byte = self._data[self._pos]
                    self._pos += 1
                else:
                    self._byte = 0xFF
                self._ct = 8
        self._ct -= 1
        return (self._byte >> self._ct) & 1


@dataclass(frozen=True)
class CodeBlockSegment:
    """One separately terminated segment of a code-block: its bytes
    and how many coding passes they carry. A style-0 block has a
    single segment holding every layer's contribution bytes."""

    data: bytes
    passes: int


@dataclass(frozen=True)
class DecodedCodeBlock:
    """A code-block's decoded coefficients, row-major.

    ``coefficients`` holds twice the midpoint reconstruction of the
    quantized coefficient (see the module docstring), signed.
    ``x0, y0, x1, y1`` are the block's bounds in subband
    coordinates, so the caller can place the rows without redoing
    tier-2 geometry. ``lowest_bitplane`` is the plane of the last
    decoded pass, or ``None`` when no pass was decoded.
    """

    coefficients: tuple[tuple[int, ...], ...]
    width: int
    height: int
    subband: str
    x0: int
    y0: int
    x1: int
    y1: int
    magnitude_bitplanes: int
    zero_bitplanes: int
    passes_decoded: int
    lowest_bitplane: int | None
    roi_shift: int = 0


def _zero_context(subband: str, horizontal: int, vertical: int,
                  diagonal: int) -> int:
    """The zero-coding context label (table D.1) from the counts of
    significant horizontal, vertical and diagonal neighbours. HL
    swaps the horizontal and vertical roles of LL/LH; HH weighs the
    diagonal neighbours first."""
    if subband == "HL":
        horizontal, vertical = vertical, horizontal
    if subband == "HH":
        both = horizontal + vertical
        if diagonal >= 3:
            return 8
        if diagonal == 2:
            return 7 if both >= 1 else 6
        if diagonal == 1:
            if both >= 2:
                return 5
            return 4 if both == 1 else 3
        if both >= 2:
            return 2
        return 1 if both == 1 else 0
    if horizontal == 2:
        return 8
    if horizontal == 1:
        if vertical >= 1:
            return 7
        return 6 if diagonal >= 1 else 5
    if vertical == 2:
        return 4
    if vertical == 1:
        return 3
    if diagonal >= 2:
        return 2
    return 1 if diagonal == 1 else 0


class _CodeBlockDecoder:
    """The EBCOT pass machinery over one code-block's state."""

    def __init__(self, width: int, height: int, subband: str,
                 causal: bool) -> None:
        self.width = width
        self.height = height
        self.subband = subband
        self.causal = causal
        count = width * height
        self.significant = bytearray(count)
        self.visited = bytearray(count)
        self.refined = bytearray(count)
        self.negative = bytearray(count)
        self.magnitude = [0] * count  # twice the midpoint, unsigned
        self.mq: MqDecoder | None = None
        self.raw: _RawDecoder | None = None

    def _neighbours(self, x: int, y: int) -> tuple[int, int, int]:
        """(horizontal, vertical, diagonal) significant-neighbour
        counts. Neighbours outside the block are insignificant; in
        the vertically-causal style the row below a stripe's last
        row counts as insignificant too."""
        width, height = self.width, self.height
        significant = self.significant
        horizontal = vertical = diagonal = 0
        below = y + 1 < height and not (self.causal and y % 4 == 3)
        for dy in (-1, 0, 1):
            ny = y + dy
            if ny < 0 or ny >= height:
                continue
            if dy == 1 and not below:
                continue
            row = ny * width
            for dx in (-1, 0, 1):
                if dx == 0 and dy == 0:
                    continue
                nx = x + dx
                if nx < 0 or nx >= width:
                    continue
                if not significant[row + nx]:
                    continue
                if dy == 0:
                    horizontal += 1
                elif dx == 0:
                    vertical += 1
                else:
                    diagonal += 1
        return horizontal, vertical, diagonal

    def _sign_label(self, x: int, y: int) -> tuple[int, int]:
        """The sign context label and XOR bit (tables D.2 and D.3):
        each axis contributes +1, 0 or -1 from its significant
        neighbours' signs, clamped; a negative horizontal
        contribution (or a zero one over a negative vertical) is
        negated with the XOR bit set, so five labels cover the
        nine combinations."""
        width = self.width

        def contribution(cells: tuple[tuple[int, int], ...]) -> int:
            total = 0
            for nx, ny in cells:
                if 0 <= nx < width and 0 <= ny < self.height:
                    index = ny * width + nx
                    if self.significant[index]:
                        total += -1 if self.negative[index] else 1
            return max(-1, min(1, total))

        horizontal = contribution(((x - 1, y), (x + 1, y)))
        below = (x, y + 1)
        if self.causal and y % 4 == 3:
            vertical = contribution(((x, y - 1),))
        else:
            vertical = contribution(((x, y - 1), below))
        xor = 0
        if horizontal < 0 or (horizontal == 0 and vertical < 0):
            horizontal, vertical = -horizontal, -vertical
            xor = 1
        if horizontal == 1 and vertical == 1:
            label = _CTX_SIGN + 4
        elif horizontal == 1 and vertical == 0:
            label = _CTX_SIGN + 3
        elif horizontal == 1 and vertical == -1:
            label = _CTX_SIGN + 2
        elif horizontal == 0 and vertical == 1:
            label = _CTX_SIGN + 1
        else:
            label = _CTX_SIGN
        return label, xor

    def _become_significant(self, index: int, x: int, y: int,
                            plane: int, raw: bool) -> None:
        if raw:
            assert self.raw is not None
            negative = self.raw.bit()
        else:
            assert self.mq is not None
            label, xor = self._sign_label(x, y)
            negative = self.mq.decode(label) ^ xor
        self.significant[index] = 1
        self.negative[index] = negative
        self.magnitude[index] = 3 << plane

    def _scan(self):
        """Coefficient positions in stripe order: stripes of four
        rows, column by column inside a stripe, top to bottom
        inside a column."""
        for stripe_y in range(0, self.height, 4):
            rows = min(4, self.height - stripe_y)
            for x in range(self.width):
                for y in range(stripe_y, stripe_y + rows):
                    yield x, y

    def significance_pass(self, plane: int, raw: bool) -> None:
        for x, y in self._scan():
            index = y * self.width + x
            if self.significant[index]:
                continue
            neighbours = self._neighbours(x, y)
            if neighbours == (0, 0, 0):
                continue
            if raw:
                assert self.raw is not None
                bit = self.raw.bit()
            else:
                assert self.mq is not None
                bit = self.mq.decode(
                    _zero_context(self.subband, *neighbours))
            self.visited[index] = 1
            if bit:
                self._become_significant(index, x, y, plane, raw)

    def refinement_pass(self, plane: int, raw: bool) -> None:
        step = 1 << plane
        for x, y in self._scan():
            index = y * self.width + x
            if not self.significant[index] or self.visited[index]:
                continue
            if raw:
                assert self.raw is not None
                bit = self.raw.bit()
            else:
                assert self.mq is not None
                if self.refined[index]:
                    context = _CTX_MAGNITUDE + 2
                elif self._neighbours(x, y) != (0, 0, 0):
                    context = _CTX_MAGNITUDE + 1
                else:
                    context = _CTX_MAGNITUDE
                bit = self.mq.decode(context)
            if bit:
                self.magnitude[index] += step
            else:
                self.magnitude[index] -= step
            self.refined[index] = 1

    def cleanup_pass(self, plane: int) -> None:
        assert self.mq is not None
        for stripe_y in range(0, self.height, 4):
            rows = min(4, self.height - stripe_y)
            for x in range(self.width):
                start = stripe_y
                if rows == 4 and self._run_column(x, stripe_y):
                    if self.mq.decode(_CTX_RUN_LENGTH) == 0:
                        continue
                    offset = ((self.mq.decode(_CTX_UNIFORM) << 1)
                              | self.mq.decode(_CTX_UNIFORM))
                    y = stripe_y + offset
                    self._become_significant(
                        y * self.width + x, x, y, plane, raw=False)
                    start = y + 1
                for y in range(start, stripe_y + rows):
                    index = y * self.width + x
                    if self.significant[index] or self.visited[index]:
                        continue
                    context = _zero_context(
                        self.subband, *self._neighbours(x, y))
                    if self.mq.decode(context):
                        self._become_significant(
                            index, x, y, plane, raw=False)
        for index in range(len(self.visited)):
            self.visited[index] = 0

    def _run_column(self, x: int, stripe_y: int) -> bool:
        """Whether a full stripe column may use run-length coding:
        all four coefficients insignificant, unvisited in this
        plane's significance pass, and without a significant
        neighbour."""
        for y in range(stripe_y, stripe_y + 4):
            index = y * self.width + x
            if self.significant[index] or self.visited[index]:
                return False
            if self._neighbours(x, y) != (0, 0, 0):
                return False
        return True


def _check_int(value: object, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise Jpeg2000Error(f"JPEG 2000 {name} is not an integer")
    return value


def decode_codeblock(
        width: int, height: int, subband: str, *,
        magnitude_bitplanes: int, zero_bitplanes: int,
        segments: list[CodeBlockSegment] | tuple[CodeBlockSegment, ...],
        style: int = 0, x0: int = 0, y0: int = 0,
        roi_shift: int = 0) -> DecodedCodeBlock:
    """Decode one code-block from its terminated segments.

    ``magnitude_bitplanes`` is the subband's ``Mb`` (plus the ROI
    shift when ``roi_shift`` states one, as ``decode_packets``
    passes it); ``zero_bitplanes`` is the count tier-2 read at the
    block's first inclusion, so the first coded plane is
    ``Mb - 1 - zero_bitplanes`` and its only pass is a cleanup pass.
    ``segments`` carries the block's bytes in coding order, split
    where the code-block style terminates them: one segment for
    style 0, one per pass under termination-all, and the MQ/raw
    alternation under the bypass. Predictable termination has no
    decoder-side effect beyond the segment boundaries the caller
    already states, so it is accepted as stated.
    """
    width = _check_int(width, "code-block width")
    height = _check_int(height, "code-block height")
    magnitude_bitplanes = _check_int(
        magnitude_bitplanes, "magnitude bit-planes")
    zero_bitplanes = _check_int(zero_bitplanes, "zero bit-planes")
    style = _check_int(style, "code-block style")
    roi_shift = _check_int(roi_shift, "ROI shift")
    x0 = _check_int(x0, "code-block x offset")
    y0 = _check_int(y0, "code-block y offset")
    if subband not in _SUBBANDS:
        raise Jpeg2000Error(
            f"JPEG 2000 subband {subband!r} is not LL, HL, LH or HH")
    if width <= 0 or height <= 0:
        raise Jpeg2000Error(
            f"JPEG 2000 code-block size {width}x{height} is empty")
    if width > MAX_CODEBLOCK_SIDE or height > MAX_CODEBLOCK_SIDE:
        raise Jpeg2000Error(
            f"JPEG 2000 code-block size {width}x{height} exceeds "
            f"the {MAX_CODEBLOCK_SIDE} side this reader accepts")
    if width * height > MAX_CODEBLOCK_AREA:
        raise Jpeg2000Error(
            f"JPEG 2000 code-block area {width * height} exceeds "
            f"the {MAX_CODEBLOCK_AREA} samples T.800 allows")
    if magnitude_bitplanes < 0:
        raise Jpeg2000Error(
            "JPEG 2000 magnitude bit-planes are negative")
    if magnitude_bitplanes > MAX_MAGNITUDE_BITPLANES:
        raise Jpeg2000Error(
            f"JPEG 2000 magnitude bit-planes {magnitude_bitplanes} "
            f"exceed the {MAX_MAGNITUDE_BITPLANES} this reader accepts")
    if zero_bitplanes < 0 or zero_bitplanes > MAX_ZERO_BITPLANES:
        raise Jpeg2000Error(
            f"JPEG 2000 zero bit-planes {zero_bitplanes} are "
            "outside the range any component can carry")
    if style < 0 or style & ~_STYLE_KNOWN:
        raise Jpeg2000Error(
            f"JPEG 2000 code-block style {style} states bits "
            "T.800 does not define")
    if roi_shift < 0 or roi_shift > MAX_MAGNITUDE_BITPLANES:
        raise Jpeg2000Error(
            f"JPEG 2000 ROI shift {roi_shift} is not sane")
    if not isinstance(segments, (list, tuple)):
        raise Jpeg2000Error(
            "JPEG 2000 code-block segments are not a list")
    if len(segments) > MAX_SEGMENTS:
        raise Jpeg2000Error(
            f"JPEG 2000 code-block states {len(segments)} segments, "
            f"more than the {MAX_SEGMENTS} this reader accepts")

    planes = magnitude_bitplanes - zero_bitplanes
    total_passes = 0
    total_bytes = 0
    for segment in segments:
        if not isinstance(segment, CodeBlockSegment):
            raise Jpeg2000Error(
                "JPEG 2000 code-block segment is not a "
                "CodeBlockSegment")
        passes = _check_int(segment.passes, "segment pass count")
        if passes <= 0:
            raise Jpeg2000Error(
                "JPEG 2000 code-block segment states no passes")
        if not isinstance(segment.data, (bytes, bytearray, memoryview)):
            raise Jpeg2000Error(
                "JPEG 2000 code-block segment data is not bytes-like")
        total_passes += passes
        total_bytes += len(segment.data)
    if total_bytes > MAX_SEGMENT_BYTES:
        raise Jpeg2000Error(
            f"JPEG 2000 code-block carries {total_bytes} segment "
            f"bytes, more than the {MAX_SEGMENT_BYTES} this reader "
            "accepts")
    if planes <= 0:
        if total_passes:
            raise Jpeg2000Error(
                "JPEG 2000 code-block states coding passes but its "
                "zero bit-planes leave no plane to code")
    elif total_passes > 1 + 3 * (planes - 1):
        raise Jpeg2000Error(
            f"JPEG 2000 code-block states {total_passes} coding "
            f"passes, more than its {planes} coded bit-planes carry")
    if style & STYLE_TERMINATION_ALL:
        for segment in segments:
            if segment.passes != 1:
                raise Jpeg2000Error(
                    "JPEG 2000 termination-all code-block segment "
                    f"states {segment.passes} passes, not one")

    decoder = _CodeBlockDecoder(
        width, height, subband,
        causal=bool(style & STYLE_VERTICALLY_CAUSAL))
    # Pass kinds cycle cleanup (first plane only), then significance
    # propagation, magnitude refinement, cleanup per lower plane.
    # Kinds: 0 significance, 1 refinement, 2 cleanup.
    kind = 2
    plane = magnitude_bitplanes - 1 - zero_bitplanes
    pass_index = 0
    lowest_bitplane: int | None = None
    previous_mq: MqDecoder | None = None
    for segment in segments:
        # The bypass leaves significance and refinement passes raw
        # from the tenth pass on; cleanup passes stay MQ-coded. A
        # segment must be one or the other throughout.
        raw_flags = []
        probe_kind, probe_index = kind, pass_index
        for _ in range(segment.passes):
            raw_flags.append(
                bool(style & STYLE_BYPASS)
                and probe_index >= 10 and probe_kind < 2)
            probe_kind += 1
            probe_index += 1
            if probe_kind == 3:
                probe_kind = 0
        if any(raw_flags) and not all(raw_flags):
            raise Jpeg2000Error(
                "JPEG 2000 bypass code-block segment mixes raw and "
                "MQ-coded passes; its segment boundaries are wrong")
        raw = bool(raw_flags and raw_flags[0])
        if raw:
            decoder.raw = _RawDecoder(bytes(segment.data))
            decoder.mq = None
        else:
            mq = MqDecoder(bytes(segment.data))
            if previous_mq is not None:
                mq.adopt_contexts(previous_mq)
            decoder.mq = mq
            decoder.raw = None
            previous_mq = mq
        for _ in range(segment.passes):
            if kind == 0:
                decoder.significance_pass(plane, raw)
            elif kind == 1:
                decoder.refinement_pass(plane, raw)
            else:
                decoder.cleanup_pass(plane)
                if style & STYLE_SEGMENTATION_SYMBOLS:
                    assert decoder.mq is not None
                    symbol = 0
                    for _ in range(4):
                        symbol = ((symbol << 1)
                                  | decoder.mq.decode(_CTX_UNIFORM))
                    if symbol != 0b1010:
                        raise Jpeg2000Error(
                            "JPEG 2000 segmentation symbol after a "
                            f"cleanup pass reads {symbol:04b}, not "
                            "1010; the segment is corrupt or its "
                            "pass count is wrong")
            if style & STYLE_RESET_CONTEXTS and not raw:
                assert decoder.mq is not None
                decoder.mq.reset_contexts()
            lowest_bitplane = plane
            pass_index += 1
            kind += 1
            if kind == 3:
                kind = 0
                plane -= 1

    rows = []
    for y in range(height):
        row = []
        for x in range(width):
            index = y * width + x
            value = decoder.magnitude[index]
            row.append(-value if decoder.negative[index] else value)
        rows.append(tuple(row))
    return DecodedCodeBlock(
        coefficients=tuple(rows),
        width=width,
        height=height,
        subband=subband,
        x0=x0,
        y0=y0,
        x1=x0 + width,
        y1=y0 + height,
        magnitude_bitplanes=magnitude_bitplanes,
        zero_bitplanes=zero_bitplanes,
        passes_decoded=total_passes,
        lowest_bitplane=lowest_bitplane,
        roi_shift=roi_shift,
    )


def quantization_exponent(
        header: CodestreamHeader, component: int, resolution: int,
        subband: str) -> tuple[int, int]:
    """The (exponent, mantissa) of one subband's quantization step.

    Resolution 0 is the LL subband; resolution ``r >= 1`` carries
    HL, LH and HH. Scalar-derived quantization states only the LL
    step and derives the rest: the exponent drops by one per
    resolution above the first (T.800 E.1, equation E-5), the
    mantissa is shared.
    """
    component = _check_int(component, "component index")
    resolution = _check_int(resolution, "resolution")
    if component < 0 or component >= len(header.components):
        raise Jpeg2000Error(
            f"JPEG 2000 component {component} is outside the "
            f"{len(header.components)} components")
    style = header.style_for(component)
    if resolution < 0 or resolution > style.decomposition_levels:
        raise Jpeg2000Error(
            f"JPEG 2000 resolution {resolution} is outside the "
            f"{style.decomposition_levels} decomposition levels")
    if subband not in _SUBBANDS:
        raise Jpeg2000Error(
            f"JPEG 2000 subband {subband!r} is not LL, HL, LH or HH")
    if resolution == 0 and subband != "LL":
        raise Jpeg2000Error(
            "JPEG 2000 resolution 0 carries only the LL subband")
    if resolution > 0 and subband == "LL":
        raise Jpeg2000Error(
            "JPEG 2000 LL subband sits at resolution 0 only")
    quantization = header.quantization_for(component)
    if quantization.style == 1:  # scalar derived
        if not quantization.subbands:
            raise Jpeg2000Error(
                "JPEG 2000 derived quantization states no step size")
        exponent, mantissa = quantization.subbands[0]
        if resolution > 0:
            exponent -= resolution - 1
        return exponent, mantissa
    if resolution == 0:
        index = 0
    else:
        index = 1 + 3 * (resolution - 1) + ("HL", "LH", "HH").index(subband)
    if index >= len(quantization.subbands):
        raise Jpeg2000Error(
            "JPEG 2000 quantization table is too short for the "
            "subband asked for")
    return quantization.subbands[index]


def magnitude_bitplanes(
        header: CodestreamHeader, component: int, resolution: int,
        subband: str) -> int:
    """``Mb = guard_bits + exponent - 1`` for one subband (T.800
    E.1, equation E-2), without any ROI shift."""
    exponent, _mantissa = quantization_exponent(
        header, component, resolution, subband)
    quantization = header.quantization_for(component)
    planes = quantization.guard_bits + exponent - 1
    if planes < 0:
        raise Jpeg2000Error(
            "JPEG 2000 quantization gives a subband a negative "
            "magnitude bit-plane count")
    if planes > MAX_MAGNITUDE_BITPLANES:
        raise Jpeg2000Error(
            f"JPEG 2000 subband magnitude bit-planes {planes} "
            f"exceed the {MAX_MAGNITUDE_BITPLANES} this reader "
            "accepts")
    return planes


# The identity of one code-block across packets: tile, component,
# resolution, subband, precinct, and its column/row inside the
# precinct-subband, exactly as tier-2 names them.
CodeBlockKey = tuple[int, int, int, str, int, int, int]


def decode_packets(
        data: bytes, header: CodestreamHeader,
        packets: list[Packet] | tuple[Packet, ...], *,
        max_coefficients: int = MAX_TOTAL_COEFFICIENTS,
        ) -> dict[CodeBlockKey, DecodedCodeBlock]:
    """Decode every code-block the packets contribute to.

    Contributions to one block are ordered by layer and their bytes
    concatenated into its single MQ segment, which is exact for
    code-block style 0 and for the reset/causal/segmentation styles
    that keep one segment; the bypass and termination styles split
    contributions into separately length-coded segments tier-2 does
    not locate yet, so they are refused by name here (hand their
    segments to ``decode_codeblock`` once tier-2 splits them).
    Blocks that never contributed are absent from the result and
    read as all zero. ``max_coefficients`` caps the total decoded
    coefficients before any block is decoded, so a hostile header
    cannot demand unbounded memory through this stage; the caller
    that already caps image pixels may pass its own bound.
    """
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise Jpeg2000Error("JPEG 2000 codestream is not bytes-like")
    max_coefficients = _check_int(
        max_coefficients, "coefficient cap")
    if max_coefficients <= 0:
        raise Jpeg2000Error("JPEG 2000 coefficient cap is not positive")
    for component in range(len(header.components)):
        style = header.style_for(component).code_block_style
        if style & ~_STYLE_SINGLE_SEGMENT:
            raise Jpeg2000Error(
                f"JPEG 2000 code-block style {style} splits "
                "contributions into segments tier-2 does not locate "
                "yet; its blocks cannot be decoded from packets")

    grouped: dict[CodeBlockKey, list[CodeBlockContribution]] = {}
    for packet in packets:
        for contribution in packet.contributions:
            key = (packet.tile_index, contribution.component,
                   contribution.resolution, contribution.subband,
                   contribution.precinct, contribution.block_x,
                   contribution.block_y)
            grouped.setdefault(key, []).append(contribution)

    total_coefficients = 0
    for contributions in grouped.values():
        first = contributions[0]
        if (first.x0 < 0 or first.y0 < 0 or first.x1 <= first.x0
                or first.y1 <= first.y0):
            raise Jpeg2000Error(
                "JPEG 2000 code-block contribution states empty or "
                "negative bounds")
        total_coefficients += ((first.x1 - first.x0)
                               * (first.y1 - first.y0))
    if total_coefficients > max_coefficients:
        raise Jpeg2000Error(
            f"JPEG 2000 packets carry {total_coefficients} "
            f"coefficients, more than the {max_coefficients} this "
            "reader accepts")

    result: dict[CodeBlockKey, DecodedCodeBlock] = {}
    for key, contributions in grouped.items():
        contributions.sort(key=lambda item: item.layer)
        first = contributions[0]
        if not first.first_inclusion or first.zero_bitplanes is None:
            raise Jpeg2000Error(
                "JPEG 2000 code-block's earliest contribution is "
                "not its first inclusion; its zero bit-planes are "
                "unknown")
        seen_layers = set()
        for contribution in contributions:
            if contribution.layer in seen_layers:
                raise Jpeg2000Error(
                    "JPEG 2000 code-block contributes twice in one "
                    f"layer ({contribution.layer})")
            seen_layers.add(contribution.layer)
            if (contribution.x0, contribution.y0, contribution.x1,
                    contribution.y1) != (first.x0, first.y0,
                                         first.x1, first.y1):
                raise Jpeg2000Error(
                    "JPEG 2000 code-block contributions disagree on "
                    "the block's bounds")
            if contribution is not first and contribution.first_inclusion:
                raise Jpeg2000Error(
                    "JPEG 2000 code-block states first inclusion in "
                    "more than one layer")
            if (contribution.data_offset < 0
                    or contribution.data_length < 0
                    or contribution.data_offset
                    + contribution.data_length > len(data)):
                raise Jpeg2000Error(
                    "JPEG 2000 code-block contribution bytes run "
                    "past the codestream")
        roi_shift = header.roi_shifts.get(first.component, 0)
        planes = (magnitude_bitplanes(
            header, first.component, first.resolution, first.subband)
            + roi_shift)
        segment = CodeBlockSegment(
            data=b"".join(
                bytes(data[item.data_offset:
                           item.data_offset + item.data_length])
                for item in contributions),
            passes=sum(item.passes for item in contributions),
        )
        style = header.style_for(first.component).code_block_style
        result[key] = decode_codeblock(
            first.x1 - first.x0, first.y1 - first.y0, first.subband,
            magnitude_bitplanes=planes,
            zero_bitplanes=first.zero_bitplanes,
            segments=[segment] if segment.passes else [],
            style=style, x0=first.x0, y0=first.y0,
            roi_shift=roi_shift)
    return result
