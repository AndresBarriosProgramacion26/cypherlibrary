"""JPEG 2000 EBCOT tier-1 decoding (MQ coder and coding passes).

The frozen vectors are the same real-encoder streams the tier-2
tests use (OpenJPEG via Pillow): a 16x12 gray gradient, lossless
with one layer and with three quality layers. Tier-1 must decode
both to identical coefficients, and an inverse 5/3 transform written
here must rebuild the gradient exactly, which checks the MQ
decoder, every context table and all three coding passes against a
real encoder rather than against this module's own output. A
minimal MQ encoder below generates synthetic round-trip vectors for
the arithmetic coder itself, and the handcrafted cases exercise the
hostile bounds and named refusals.
"""

import dataclasses
from collections import Counter
import random
import unittest

from cypherlibrary.jpeg2000 import (
    Jpeg2000Error,
    parse_codestream,
    parse_packets,
    unwrap_jp2,
)
from cypherlibrary.jpeg2000_tier1 import (
    STYLE_BYPASS,
    STYLE_RESET_CONTEXTS,
    STYLE_SEGMENTATION_SYMBOLS,
    STYLE_TERMINATION_ALL,
    CodeBlockSegment,
    MqDecoder,
    decode_codeblock,
    decode_packets,
    magnitude_bitplanes,
    quantization_exponent,
)
# The state table is shared with the test encoder on purpose: the
# real-encoder vectors above are what guard the table itself.
from cypherlibrary.jpeg2000_tier1 import _NLPS, _NMPS, _QE, _SWITCH

GRAY_LOSSLESS = bytes.fromhex(
    "0000000c6a5020200d0a870a00000014667479706a703220000000006a703220"
    "0000002d6a70326800000016696864720000000c000000100001070700000000"
    "000f636f6c7201000000000011000000fb6a703263ff4fff5100290000000000"
    "100000000c0000000000000000000000100000000c0000000000000000000107"
    "0101ff52000c00000001000304040001ff5c000d4040484850484850484850ff"
    "640025000143726561746564206279204f70656e4a5045472076657273696f6e"
    "20322e352e30ff90000a0000000000800001ff93df8030078b7393625fc7da0b"
    "01f08507d4060da230ff3f0b7f0b615fcfc0223ed088fc024021a8905ea2df83"
    "f4214cfb2653703c3e206575f112db07b3afcfc03e3ed138fc024037672d0927"
    "5fe2cb08d3e92392e03b3766d3aa69e8b872380e14d0402c5242f7f7be33deb4"
    "27602bb741e1ffd9"
)

GRAY_NL0 = bytes.fromhex(
    "0000000c6a5020200d0a870a00000014667479706a703220000000006a703220"
    "0000002d6a70326800000016696864720000000c000000100001070700000000"
    "000f636f6c7201000000000011000001236a703263ff4fff5100290000000000"
    "100000000c0000000000000000000000100000000c0000000000000000000107"
    "0101ff52000c00000001000004040001ff5c00044040ff640025000143726561"
    "746564206279204f70656e4a5045472076657273696f6e20322e352e30ff9000"
    "0a0000000000b10001ff93df8540123657abe6a5e2aae00d917b10e15025ff4b"
    "21e1fe2a983ab505e9392b131150e05932a0d2e0046a2e0deb9c1dcb1dea375d"
    "0c02806db5095bc5bab63711e1e913fe5478a00edc98e91f69b8da4295ca67f8"
    "ba317ef18f947816b36239e80cd53aedae809cac3201b31d01bd69cd94244a4e"
    "742ce939cea208cacfc3165619ddfd23e76aaac33bf19d840003e40c00000000"
    "07b8180000000002b0080000000fffd9"
)

GRAY_PRECINCTS = bytes.fromhex(
    "0000000c6a5020200d0a870a00000014667479706a703220000000006a703220"
    "0000002d6a70326800000016696864720000000c000000100001070700000000"
    "000f636f6c7201000000000011000001336a703263ff4fff5100290000000000"
    "100000000c0000000000000000000000100000000c0000000000000000000107"
    "0101ff5200100100000100030404000100112233ff5c000d4040484850484850"
    "484850ff640025000143726561746564206279204f70656e4a50454720766572"
    "73696f6e20322e352e30ff90000a0000000000b40001ff93df800807c3e70403"
    "1fcfb4080723c7d404005fc010a00e820301c7da0701f08307d40401ff7f0402"
    "bfc03a0809c1f3810580c7da0b03e4050fb41410911e5c9b0ce810917a1537a0"
    "f9c100027fcfc0123ed038fc00c00bf44d7f0bb7d70aa8ad80cfc0263ed088fc"
    "01c0230b25f9e7c3724e3f230d21ca03b2887f1f5abd806792f7a03e10c00b40"
    "afcfc0263ed0787da08012951dc998754aff7f11f808afadc0010e26376fffd9"
)

GRAY_LAYERS = bytes.fromhex(
    "0000000c6a5020200d0a870a00000014667479706a703220000000006a703220"
    "0000002d6a70326800000016696864720000000c000000100001070700000000"
    "000f636f6c72010000000000110000010e6a703263ff4fff5100290000000000"
    "100000000c0000000000000000000000100000000c0000000000000000000107"
    "0101ff52000c00000003000304040001ff5c000d4040484850484850484850ff"
    "640025000143726561746564206279204f70656e4a5045472076657273696f6e"
    "20322e352e30ff90000a0000000000930001ff93df1840078b7393c4400da2cf"
    "8044706021a8905e206575cc5037672d092780fca04030a38300214cfb91c300"
    "33deb427602bfce080625ffc21407c2141f50180ff3f0b7f0b615ffd409f502f"
    "da0ca2df83f42653703c3ef112db07b3affdc151f689fda0605fe2cb08d3e923"
    "92e03b3766d3aa69e8b872380e14d0402c5242f7f7beb741e1ffd9"
)


class _MqEncoder:
    """A minimal MQ encoder (T.800 annex C.2), test-only, mirroring
    the decoder: CODEMPS updates the context state only when it
    renormalizes, BYTEOUT delays one byte so a carry can still
    increment it (and re-extracts a stuffed seven-bit byte when
    that carry turns it into 0xFF), and FLUSH discards a final
    0xFF byte the decoder synthesizes as padding."""

    def __init__(self) -> None:
        self.a = 0x8000
        self.c = 0
        self.ct = 12
        self.out = bytearray()
        self.pending = None
        self.index = bytearray(19)
        self.mps = bytearray(19)
        self.index[0] = 4
        self.index[17] = 3
        self.index[18] = 46

    def _byteout(self) -> None:
        if self.pending == 0xFF:
            value = self.c >> 20
            self.c &= 0xFFFFF
            self.ct = 7
        else:
            value = self.c >> 19
            if (self.pending is not None and value > 0xFF
                    and self.pending + (value >> 8) == 0xFF):
                value = self.c >> 20
                self.c &= 0xFFFFF
                self.ct = 7
                self.out.append(0xFF)
                self.pending = value & 0xFF
                return
            self.c &= 0x7FFFF
            self.ct = 8
        if self.pending is not None:
            self.pending += value >> 8
            self.out.append(self.pending & 0xFF)
        self.pending = value & 0xFF

    def _renormalize(self) -> None:
        while True:
            self.a <<= 1
            self.c <<= 1
            self.ct -= 1
            if self.ct == 0:
                self._byteout()
            if self.a & 0x8000:
                return

    def encode(self, context: int, bit: int) -> None:
        index = self.index[context]
        qe = _QE[index]
        if bit == self.mps[context]:
            self.a -= qe
            if not self.a & 0x8000:
                if self.a < qe:
                    self.a = qe
                else:
                    self.c += qe
                self._renormalize()
                self.index[context] = _NMPS[index]
            else:
                self.c += qe
        else:
            self.a -= qe
            if self.a < qe:
                self.c += qe
            else:
                self.a = qe
            self._renormalize()
            if _SWITCH[index]:
                self.mps[context] ^= 1
            self.index[context] = _NLPS[index]

    def restart(self) -> None:
        """A new terminated segment: fresh registers, contexts kept."""
        self.a = 0x8000
        self.c = 0
        self.ct = 12
        self.out = bytearray()
        self.pending = None

    def reset_contexts(self) -> None:
        self.index = bytearray(19)
        self.mps = bytearray(19)
        self.index[0] = 4
        self.index[17] = 3
        self.index[18] = 46

    def flush(self) -> bytes:
        limit = self.c + self.a
        self.c |= 0xFFFF
        if self.c >= limit:
            self.c -= 0x8000
        self.c <<= self.ct
        self._byteout()
        self.c <<= self.ct
        self._byteout()
        if self.pending is not None and self.pending != 0xFF:
            self.out.append(self.pending)
        return bytes(self.out)


def _decode_stream(jp2: bytes):
    data = unwrap_jp2(jp2).codestream
    header = parse_codestream(data)
    packets = parse_packets(data, header)
    return header, decode_packets(data, header, packets)


def _quantized(block) -> list[list[int]]:
    """Exact quantized coefficients from the doubled midpoint
    representation of a fully decoded block."""
    return [[0 if value == 0
             else (1 if value > 0 else -1) * ((abs(value) - 1) // 2)
             for value in row] for row in block.coefficients]


def _inverse_53_1d(low: list[int], high: list[int]) -> list[int]:
    result = [0] * (len(low) + len(high))

    def detail(index: int) -> int:
        if not high:
            return 0
        return high[min(max(index, 0), len(high) - 1)]

    for index, value in enumerate(low):
        result[2 * index] = value - (
            (detail(index - 1) + detail(index) + 2) // 4)
    for index, value in enumerate(high):
        following = (result[2 * index + 2]
                     if 2 * index + 2 < len(result)
                     else result[2 * index])
        result[2 * index + 1] = value + (
            (result[2 * index] + following) // 2)
    return result


def _inverse_53_2d(ll, hl, lh, hh):
    low_rows = [_inverse_53_1d(ll[y], hl[y]) for y in range(len(ll))]
    high_rows = [_inverse_53_1d(lh[y], hh[y]) for y in range(len(lh))]
    columns = [
        _inverse_53_1d([row[x] for row in low_rows],
                       [row[x] for row in high_rows])
        for x in range(len(low_rows[0]))]
    return [[columns[x][y] for x in range(len(columns))]
            for y in range(len(columns[0]))]


class MqDecoderTest(unittest.TestCase):
    def test_roundtrip_synthetic_sequences(self) -> None:
        for seed in range(12):
            rng = random.Random(seed)
            pairs = [(rng.randrange(19), rng.randrange(2))
                     for _ in range(rng.randrange(0, 2000))]
            # Biased runs drive contexts to the ends of the state
            # table and force 0xFF bytes with stuffing.
            pairs += [(0, 0)] * 200 + [(18, 1)] * 200
            pairs += [(17, 1)] * 100 + [(18, 0)] * 200
            encoder = _MqEncoder()
            for context, bit in pairs:
                encoder.encode(context, bit)
            decoder = MqDecoder(encoder.flush())
            self.assertEqual(
                [decoder.decode(context) for context, _ in pairs],
                [bit for _, bit in pairs],
                f"seed {seed}")

    def test_padding_past_segment_end_is_bounded(self) -> None:
        decoder = MqDecoder(b"")
        bits = [decoder.decode(18) for _ in range(64)]
        self.assertEqual(len(bits), 64)
        self.assertTrue(all(bit in (0, 1) for bit in bits))

    def test_refusals(self) -> None:
        decoder = MqDecoder(b"\x00")
        with self.assertRaisesRegex(Jpeg2000Error, "context 19"):
            decoder.decode(19)
        with self.assertRaisesRegex(Jpeg2000Error, "context -1"):
            decoder.decode(-1)
        with self.assertRaisesRegex(Jpeg2000Error, "not a bytes-like"):
            MqDecoder("nope")  # type: ignore[arg-type]
        with self.assertRaisesRegex(Jpeg2000Error, "more than"):
            MqDecoder(b"\x00" * (4 * 1024 * 1024 + 1))


class RealStreamTest(unittest.TestCase):
    def test_lossless_gradient_reconstructs_exactly(self) -> None:
        header, blocks = _decode_stream(GRAY_LOSSLESS)
        self.assertEqual((header.width, header.height), (16, 12))
        self.assertEqual(len(blocks), 10)
        for block in blocks.values():
            self.assertEqual(block.lowest_bitplane, 0)
        ll = blocks[(0, 0, 0, "LL", 0, 0, 0)]
        self.assertEqual(ll.coefficients, ((-257, 45), (-141, 119)))
        current = _quantized(ll)
        for resolution in (1, 2, 3):
            current = _inverse_53_2d(
                current,
                _quantized(blocks[(0, 0, resolution, "HL", 0, 0, 0)]),
                _quantized(blocks[(0, 0, resolution, "LH", 0, 0, 0)]),
                _quantized(blocks[(0, 0, resolution, "HH", 0, 0, 0)]))
        # The source image is the gradient (16x + 7y) mod 256, DC
        # level shifted by 128 before the transform.
        expected = [[(16 * x + 7 * y) % 256 - 128 for x in range(16)]
                    for y in range(12)]
        self.assertEqual(current, expected)

    def test_layers_concatenate_to_the_same_coefficients(self) -> None:
        _header, lossless = _decode_stream(GRAY_LOSSLESS)
        _header, layered = _decode_stream(GRAY_LAYERS)
        self.assertEqual(
            {key: block.coefficients for key, block in layered.items()},
            {key: block.coefficients for key, block in lossless.items()})

    def test_magnitude_bitplanes_from_quantization(self) -> None:
        header, _blocks = _decode_stream(GRAY_LOSSLESS)
        self.assertEqual(magnitude_bitplanes(header, 0, 0, "LL"), 9)
        self.assertEqual(magnitude_bitplanes(header, 0, 1, "HL"), 10)
        self.assertEqual(magnitude_bitplanes(header, 0, 1, "HH"), 11)
        # Scalar-derived: only the LL step is stated, the exponent
        # drops by one per resolution above the first.
        derived = dataclasses.replace(
            header,
            quantization=dataclasses.replace(
                header.quantization, style=1, guard_bits=2,
                subbands=((10, 0),)))
        self.assertEqual(magnitude_bitplanes(derived, 0, 0, "LL"), 11)
        self.assertEqual(magnitude_bitplanes(derived, 0, 1, "HL"), 11)
        self.assertEqual(magnitude_bitplanes(derived, 0, 2, "LH"), 10)
        self.assertEqual(magnitude_bitplanes(derived, 0, 3, "HH"), 9)
        self.assertEqual(
            quantization_exponent(derived, 0, 3, "HH"), (8, 0))
        with self.assertRaisesRegex(Jpeg2000Error, "only the LL"):
            magnitude_bitplanes(header, 0, 0, "HL")
        with self.assertRaisesRegex(Jpeg2000Error, "resolution 0 only"):
            magnitude_bitplanes(header, 0, 1, "LL")
        with self.assertRaisesRegex(Jpeg2000Error, "component 1"):
            magnitude_bitplanes(header, 1, 0, "LL")


class CodeBlockTest(unittest.TestCase):
    def test_no_passes_reads_as_zero(self) -> None:
        block = decode_codeblock(
            4, 3, "HL", magnitude_bitplanes=8, zero_bitplanes=8,
            segments=[])
        self.assertEqual(block.coefficients, ((0, 0, 0, 0),) * 3)
        self.assertIsNone(block.lowest_bitplane)
        self.assertEqual(block.passes_decoded, 0)

    def test_truncated_first_cleanup_pass(self) -> None:
        # One cleanup pass at plane 7: every coefficient is either
        # still zero or significant with doubled midpoint 3 << 7.
        _header, blocks = _decode_stream(GRAY_LOSSLESS)
        ll = blocks[(0, 0, 0, "LL", 0, 0, 0)]
        data = unwrap_jp2(GRAY_LOSSLESS).codestream
        header = parse_codestream(data)
        packets = parse_packets(data, header)
        contribution = next(
            item for packet in packets for item in packet.contributions
            if item.subband == "LL")
        segment = CodeBlockSegment(
            data=data[contribution.data_offset:
                      contribution.data_offset
                      + contribution.data_length],
            passes=1)
        truncated = decode_codeblock(
            2, 2, "LL", magnitude_bitplanes=ll.magnitude_bitplanes,
            zero_bitplanes=ll.zero_bitplanes, segments=[segment])
        self.assertEqual(truncated.lowest_bitplane, 7)
        for row in truncated.coefficients:
            for value in row:
                self.assertIn(value, (0, 3 << 7, -(3 << 7)))

    def test_segmentation_symbol_checked(self) -> None:
        # A 1x1 block, one cleanup plane: zero-coding context 0
        # says insignificant, then the segmentation symbol follows.
        for symbol, accepted in ((0b1010, True), (0b0000, False)):
            encoder = _MqEncoder()
            encoder.encode(0, 0)
            for shift in (3, 2, 1, 0):
                encoder.encode(18, (symbol >> shift) & 1)
            segment = CodeBlockSegment(data=encoder.flush(), passes=1)
            if accepted:
                block = decode_codeblock(
                    1, 1, "LL", magnitude_bitplanes=1,
                    zero_bitplanes=0, segments=[segment],
                    style=STYLE_SEGMENTATION_SYMBOLS)
                self.assertEqual(block.coefficients, ((0,),))
            else:
                with self.assertRaisesRegex(
                        Jpeg2000Error, "segmentation symbol"):
                    decode_codeblock(
                        1, 1, "LL", magnitude_bitplanes=1,
                        zero_bitplanes=0, segments=[segment],
                        style=STYLE_SEGMENTATION_SYMBOLS)

    def test_refusals(self) -> None:
        segment = CodeBlockSegment(data=b"\x00", passes=1)
        cases = [
            (dict(width=0, height=1), "empty"),
            (dict(width=1025, height=1), "exceeds"),
            (dict(width=64, height=65), "area"),
            (dict(subband="XX"), "not LL, HL, LH or HH"),
            (dict(magnitude_bitplanes=65), "exceed"),
            (dict(zero_bitplanes=65), "zero bit-planes"),
            (dict(zero_bitplanes=-1), "zero bit-planes"),
            (dict(style=0x40), "does not define"),
            (dict(segments=[CodeBlockSegment(b"\x00", 0)]),
             "states no passes"),
            (dict(segments=[segment] * 513), "segments"),
            (dict(magnitude_bitplanes=2, zero_bitplanes=2,
                  segments=[segment]), "no plane to code"),
            (dict(magnitude_bitplanes=2, zero_bitplanes=0,
                  segments=[CodeBlockSegment(b"\x00", 5)]),
             "more than its 2 coded bit-planes"),
            (dict(style=STYLE_TERMINATION_ALL,
                  segments=[CodeBlockSegment(b"\x00", 2)]),
             "termination-all"),
            # Bypass: a segment spanning the cleanup pass 9 into
            # the raw significance pass 10 mixes raw and MQ passes.
            (dict(magnitude_bitplanes=8, zero_bitplanes=0,
                  style=STYLE_BYPASS,
                  segments=[CodeBlockSegment(b"\x00", 11)]),
             "mixes raw and MQ"),
        ]
        base = dict(width=4, height=4, subband="LL",
                    magnitude_bitplanes=4, zero_bitplanes=0,
                    segments=[segment])
        for override, message in cases:
            with self.subTest(message=message):
                with self.assertRaisesRegex(Jpeg2000Error, message):
                    decode_codeblock(**{**base, **override})


class MoreRealStreamTest(unittest.TestCase):
    def test_no_decomposition_block_is_the_image(self) -> None:
        _header, blocks = _decode_stream(GRAY_NL0)
        (block,) = blocks.values()
        self.assertEqual((block.width, block.height), (16, 12))
        pixels = [[value + 128 for value in row]
                  for row in _quantized(block)]
        self.assertEqual(
            pixels,
            [[(16 * x + 7 * y) % 256 for x in range(16)]
             for y in range(12)])

    def test_precinct_split_keeps_every_nonzero_coefficient(self) -> None:
        def nonzero(blocks):
            values = {}
            for key, block in blocks.items():
                counter = values.setdefault(key[1:4], Counter())
                for row in block.coefficients:
                    counter.update(value for value in row if value)
            return values

        _header, lossless = _decode_stream(GRAY_LOSSLESS)
        _header, precincts = _decode_stream(GRAY_PRECINCTS)
        # Blocks that never contributed are absent, so only the
        # nonzero coefficients can be compared directly.
        self.assertEqual(nonzero(precincts), nonzero(lossless))


class SyntheticPassTest(unittest.TestCase):
    def test_run_length_sign_and_zero_contexts(self) -> None:
        # A 4x4 LL block, one cleanup plane (plane 3), a single
        # positive coefficient at (0, 1). The decisions below are
        # worked out from annex D by hand: column 0 run-length
        # codes to offset 1, the sign uses context 9, the rest of
        # column 0 and all of column 1 zero-code with the contexts
        # their significant neighbour dictates, and columns 2 and 3
        # run-length code as all insignificant.
        encoder = _MqEncoder()
        decisions = [
            (17, 1), (18, 0), (18, 1),  # run, offset 01
            (9, 0),                      # sign: positive
            (3, 0),                      # (0, 2): vertical neighbour
            (0, 0),                      # (0, 3): no neighbour
            (1, 0),                      # (1, 0): diagonal neighbour
            (5, 0),                      # (1, 1): horizontal neighbour
            (1, 0),                      # (1, 2): diagonal neighbour
            (0, 0),                      # (1, 3): no neighbour
            (17, 0), (17, 0),            # columns 2 and 3: runs
        ]
        for context, bit in decisions:
            encoder.encode(context, bit)
        block = decode_codeblock(
            4, 4, "LL", magnitude_bitplanes=4, zero_bitplanes=0,
            segments=[CodeBlockSegment(encoder.flush(), 1)])
        expected = [[0] * 4 for _ in range(4)]
        expected[1][0] = 3 << 3
        self.assertEqual(
            [list(row) for row in block.coefficients], expected)

    def _all_zero_cleanup_bits(self, encoder: _MqEncoder,
                               cleanups: int) -> None:
        # An all-zero 4x4 block: significance and refinement passes
        # code nothing, each cleanup pass run-length codes its four
        # columns as insignificant.
        for _ in range(cleanups):
            for _ in range(4):
                encoder.encode(17, 0)

    def test_bypass_segment_alternation(self) -> None:
        # Ten MQ passes (cleanups at passes 0, 3, 6, 9), then the
        # raw significance/refinement pair, then an MQ cleanup
        # whose contexts persist from the first segment.
        encoder = _MqEncoder()
        self._all_zero_cleanup_bits(encoder, 4)
        first = encoder.flush()
        encoder.restart()
        self._all_zero_cleanup_bits(encoder, 1)
        last = encoder.flush()
        block = decode_codeblock(
            4, 4, "LL", magnitude_bitplanes=8, zero_bitplanes=0,
            segments=[CodeBlockSegment(first, 10),
                      CodeBlockSegment(b"", 2),
                      CodeBlockSegment(last, 1)],
            style=STYLE_BYPASS)
        self.assertEqual(block.coefficients, ((0, 0, 0, 0),) * 4)
        self.assertEqual(block.lowest_bitplane, 3)
        self.assertEqual(block.passes_decoded, 13)

    def test_termination_all_segments(self) -> None:
        # One segment per pass; contexts persist across segments
        # while the arithmetic registers restart.
        encoder = _MqEncoder()
        segments = []
        for kind in (2, 0, 1, 2):  # cleanup, significance, refine, cleanup
            if kind == 2:
                self._all_zero_cleanup_bits(encoder, 1)
            segments.append(CodeBlockSegment(encoder.flush(), 1))
            encoder.restart()
        block = decode_codeblock(
            4, 4, "HH", magnitude_bitplanes=4, zero_bitplanes=0,
            segments=segments, style=STYLE_TERMINATION_ALL)
        self.assertEqual(block.coefficients, ((0, 0, 0, 0),) * 4)
        self.assertEqual(block.lowest_bitplane, 2)

    def test_reset_contexts_style(self) -> None:
        # One MQ segment, contexts reset after every pass: the
        # second cleanup's run-length decisions start from the
        # initial state again.
        encoder = _MqEncoder()
        self._all_zero_cleanup_bits(encoder, 1)
        encoder.reset_contexts()  # after cleanup
        encoder.reset_contexts()  # after significance (no symbols)
        encoder.reset_contexts()  # after refinement (no symbols)
        self._all_zero_cleanup_bits(encoder, 1)
        block = decode_codeblock(
            4, 4, "LH", magnitude_bitplanes=4, zero_bitplanes=0,
            segments=[CodeBlockSegment(encoder.flush(), 4)],
            style=STYLE_RESET_CONTEXTS)
        self.assertEqual(block.coefficients, ((0, 0, 0, 0),) * 4)


class HostileInputTest(unittest.TestCase):
    def test_random_segments_never_crash_or_hang(self) -> None:
        rng = random.Random(20261216)
        for _ in range(300):
            width = rng.choice((1, 2, 4, 8, 16, 64))
            height = rng.choice((1, 2, 4, 8, 16, 64))
            if width * height > 4096:
                continue
            planes = rng.randrange(0, 20)
            zero = rng.randrange(0, 20)
            passes = rng.randrange(1, 40)
            style = rng.randrange(0, 64)
            data = bytes(rng.randrange(256)
                         for _ in range(rng.randrange(0, 200)))
            try:
                block = decode_codeblock(
                    width, height, rng.choice(("LL", "HL", "LH", "HH")),
                    magnitude_bitplanes=planes, zero_bitplanes=zero,
                    segments=[CodeBlockSegment(data, passes)],
                    style=style)
            except Jpeg2000Error:
                continue
            self.assertEqual(len(block.coefficients), height)
            self.assertTrue(
                all(len(row) == width for row in block.coefficients))

    def test_random_mq_decisions_are_bits(self) -> None:
        rng = random.Random(7)
        for _ in range(50):
            data = bytes(rng.randrange(256) for _ in range(64))
            decoder = MqDecoder(data)
            for _ in range(500):
                self.assertIn(decoder.decode(rng.randrange(19)), (0, 1))


class DecodePacketsTest(unittest.TestCase):
    def test_refusals(self) -> None:
        data = unwrap_jp2(GRAY_LOSSLESS).codestream
        header = parse_codestream(data)
        packets = parse_packets(data, header)
        with self.assertRaisesRegex(Jpeg2000Error, "coefficients"):
            decode_packets(data, header, packets, max_coefficients=10)
        bypass = dataclasses.replace(
            header,
            coding_style=dataclasses.replace(
                header.coding_style, code_block_style=STYLE_BYPASS))
        with self.assertRaisesRegex(Jpeg2000Error, "splits"):
            decode_packets(data, bypass, packets)
        # A contribution whose bytes run past the codestream.
        packet = next(item for item in packets if item.contributions)
        broken = dataclasses.replace(
            packet.contributions[0], data_length=len(data))
        forged = [dataclasses.replace(packet, contributions=(broken,))]
        with self.assertRaisesRegex(Jpeg2000Error, "past the codestream"):
            decode_packets(data, header, forged)
        # The same block contributing twice in one layer.
        doubled = [dataclasses.replace(
            packet,
            contributions=packet.contributions
            + packet.contributions[:1])]
        with self.assertRaisesRegex(Jpeg2000Error, "twice in one layer"):
            decode_packets(data, header, doubled)


if __name__ == "__main__":
    unittest.main()
