"""JPEG 2000 whole-image decoding: tier-1 coefficients through
dequantization and the inverse wavelet to sample planes.

The frozen vectors are real encoders' output (OpenJPEG via
Pillow, libavcodec for the subsampled and SOP/EPH streams) of
images whose pixels are a stated formula, so the expected planes
come from the source image, not from this decoder: the 16x12
gray gradient (16x + 7y) mod 256 in its lossless, layered,
precinct, tiled and undecomposed shapes, a 13x11 RGB gradient,
a 17x13 RGB gradient with the reversible and irreversible
component transforms (the lossy one's expected pixels are the
reference decoder's, frozen beside it), RGBA and gray+alpha
formulae, a 16-bit gray gradient, and a subsampled YUV 4:2:0
image whose planes must come back at their own sizes. The
handcrafted cases exercise the hostile caps and the named
refusals (position-based progression, packed headers, POC,
palette/component mapping, channel definitions, tile/packet/
precinct counts).
"""

import random
import struct
import unittest

from cypherlibrary.jpeg2000 import Component, Jpeg2000Error, unwrap_jp2
from cypherlibrary.jpeg2000_decode import (
    _placed_grid,
    _precinct_span_sum,
    _row_converter,
    decode_jpeg2000,
    inspect_jpeg2000,
)
from test_jpeg2000_packets import (
    GRAY_LAYERS,
    GRAY_LOSSLESS,
    GRAY_NL0,
    GRAY_PRECINCTS,
    GRAY_SOP_EPH,
    GRAY_TILES,
    RGB_LOSSLESS,
)

# 17x13 RGB, R = (13x + 7y) % 256, G = (3x + 17y) % 256,
# B = (11x + 5y) % 256, reversible component transform, lossless.
RGB_MCT_LOSSLESS = bytes.fromhex(
    "0000000c6a5020200d0a870a00000014667479706a703220000000006a703220"
    "0000002d6a70326800000016696864720000000d000000110003070700000000"
    "000f636f6c72010000000000100000017a6a703263ff4fff51002f0000000000"
    "110000000d0000000000000000000000110000000d0000000000000000000307"
    "0101070101070101ff52000c00000001010304040001ff5c000d404048485048"
    "4850484850ff640025000143726561746564206279204f70656e4a5045472076"
    "657273696f6e20322e352e30ff90000a0000000000f90001ff93cfb41c064120"
    "76621c1edf803811972fe9ca702fdf8038119736bca22771c1f38487d40f03e7"
    "080f8a345f0b29b624f0737f0e5ad93fa1f501800c159fc7da073f00787da0a0"
    "0f8b2814ace38535767f0e5adc8b3fc3ea0683e70d03e70a23c1920d5dab2511"
    "11aceb5f2092a2a34f80cfc0223ed0887da0c023c17c8af770e6af2510f172b3"
    "2d364f2092a2d21be3c3ea1183e72103e71c880179754c135979760acec7aa28"
    "e2730f3e41fdeef0bf935223722d06f3a73eda38ad6c325dda6eb3586eed06ba"
    "3f80cfc02a3ed098fc01c0880179754c13845d76bd3e41ab46f3a355af398226"
    "5815fd807fffd9"
)

# The same image, irreversible 9/7 + ICT at a 10:1 rate: most
# code-blocks are truncated, so this also proves the midpoint
# reconstruction. Expected pixels are the reference decoder's.
RGB_MCT_LOSSY = bytes.fromhex(
    "0000000c6a5020200d0a870a00000014667479706a703220000000006a703220"
    "0000002d6a70326800000016696864720000000d000000110003070700000000"
    "000f636f6c7201000000000010000000b76a703263ff4fff51002f0000000000"
    "110000000d0000000000000000000000110000000d0000000000000000000307"
    "0101070101070101ff52000c00000001010304040000ff5c0017426738675067"
    "50676850055005504757d357d35762ff64002500014372656174656420627920"
    "4f70656e4a5045472076657273696f6e20322e352e30ff90000a00000000002c"
    "0001ff93c7c02007c54437c1180c069cc3a180118c3c8080a11014c280808080"
    "8080ffd9"
)
RGB_MCT_LOSSY_PIXELS = bytes.fromhex(
    "02000a06010b0e040f190914250e1a3113203e18274c1e305c233b6e294b822e"
    "5e943470a63882b93d94c942a5d645b2dd47b907090e0b0a10130e141e13192b"
    "181f371d2544222c522734612d3f73324f853761973c73a84084b94596c849a6"
    "d54cb3db4eba111c17151d191e211d292522352a28412f2e4e34355c393d6b3f"
    "477b43568c48679c4c78ab5088ba5499c857a8d35ab4d85bbb1d31222133232a"
    "3727353b2c4240324e44385b493f694e4777535185575f935b6fa15e7eae618d"
    "bb659dc667aad069b6d46abc2a492d2f4b2f384f334353384f583e5b5c446861"
    "4a766652836a5b906d689c7077a87285b37492be76a0c878adcf79b7d37abd37"
    "61383b633a44663e4f6a435b6f4967744f747855817d5d8e81659b8271a7837e"
    "b2848bbd8498c884a4d184afd984b9dd84be437743487945507d495b814e6786"
    "54738b5a7f8f608c946799976fa6977ab29686bd9491c7939dd291a8dc8fb2e3"
    "8ebae78dbf508e4e5490505c9454679859739d5e7ea1648aa66a97aa71a4ad79"
    "b0ab83bca88dc7a598d1a1a1dc9eace59bb4ec97bcf096c05aa0575ea25967a6"
    "5c71aa617daf6789b36d95b873a1bb7aaebe81b8bc8ac2b994cbb59dd3b1a5dc"
    "acaee3a9b6e9a5bdeca3c05ea95b63aa5d6dae6178b16585b56b92b9719fbd77"
    "abc17db6c485bbc48dbdc496bfc39fc0c2a7c1c1b0c1c0b7c1bfbec1bec15fad"
    "5c65ae5e70b0627db3678cb66d9aba72a7bd78b4c17fbcc586bbc88fb5cc97ae"
    "cfa0a6d2a89ed5b097d8b890dabe8cdcc15fae5d66af5f73b06381b36890b56d"
    "a0b873aebb79bbbf7fc1c387baca8facd1989dd9a08de0a87de7b16eeeb860f3"
    "be59f6c15ead5d65ae5e73af6282b16792b36da3b673b1b879bebc7fc4c186b9"
    "ca8fa6d39893dda07ee7a868f1b055fab844ffbe3bffc1"
)

# 9x7 RGBA, R = 27x % 256, G = 36y % 256, B = 18(x + y) % 256,
# A = 40 + 20x + 10y, lossless; the JP2 cdef names channel 3 as
# the opacity channel.
RGBA_LOSSLESS = bytes.fromhex(
    "0000000c6a5020200d0a870a00000014667479706a703220000000006a703220"
    "0000004f6a703268000000166968647200000007000000090004070700000000"
    "000f636f6c720100000000001000000022636465660004000000000001000100"
    "000002000200000003000300010000000000f56a703263ff4fff510032000000"
    "0000090000000700000000000000000000000900000007000000000000000000"
    "04070101070101070101070101ff52000c00000001000204040001ff5c000a40"
    "40484850484850ff640025000143726561746564206279204f70656e4a504547"
    "2076657273696f6e20322e352e30ff90000a0000000000740001ff93df803009"
    "26e0f5f6fddf802806aacfec17df804007f8c9ea50113817cfb424076515534c"
    "3bd8ff7f80a3ed04000b3b77e4a1f502000b3b77e3c0f901c7da0f0fb4100f9f"
    "bf148640a2e6e27f0fab1eaf808080c7da091f68243ed020246943ef2726d09f"
    "218fffd9"
)

# 10x8 gray+alpha, gray = 25x % 256, alpha = 30y % 256, lossless.
LA_LOSSLESS = bytes.fromhex(
    "0000000c6a5020200d0a870a00000014667479706a703220000000006a703220"
    "000000436a7032680000001669686472000000080000000a0002070700000000"
    "000f636f6c720100000000001100000016636465660002000000000001000100"
    "010000000000c06a703263ff4fff51002c00000000000a000000080000000000"
    "0000000000000a0000000800000000000000000002070101070101ff52000c00"
    "000001000304040001ff5c000d4040484850484850484850ff64002500014372"
    "6561746564206279204f70656e4a5045472076657273696f6e20322e352e30ff"
    "90000a0000000000420001ff93df801805b11fc7d4060851bfc03a0809a7e006"
    "0273a3c03a100e03a3ed04000b3b9aa5c1f384002739b806a0f9c280038141ab"
    "1fffd9"
)

# 10x8 16-bit gray, (6000x + 3000y) % 65536, lossless; served
# planes keep the high byte.
GRAY16_LOSSLESS = bytes.fromhex(
    "0000000c6a5020200d0a870a00000014667479706a703220000000006a703220"
    "0000002d6a7032680000001669686472000000080000000a00010f0700000000"
    "000f636f6c7201000000000011000001046a703263ff4fff5100290000000000"
    "0a0000000800000000000000000000000a00000008000000000000000000010f"
    "0101ff52000c00000001000304040001ff5c000d4080888890888890888890ff"
    "640025000143726561746564206279204f70656e4a5045472076657273696f6e"
    "20322e352e30ff90000a0000000000890001ff93cffc301409c6b1d127c0ff00"
    "38ff6180b07fe0c060033e7f04684a926f02ef1fc3ff030347fe181b0ffc3018"
    "0fd1688659f7148639fb3c2315a0682e77c03f0fab09cea9bfcffc48423ff0c1"
    "38ff6240e0282c41b5a34db78bd087ca0838b202c328e0b6341646829bd284fb"
    "9c63b263937b3b3b259bd569991d1fffd9"
)

# 16x12 YUV 4:2:0 raw codestream (libavcodec, reversible):
# Y = (16x + 7y) % 256 at 16x12, U = (100 + 10x + 20y) % 256
# and V = (200 - 5x - 15y) % 256 at 8x6.
YUV420 = bytes.fromhex(
    "ff4fff51002f0000000000100000000c00000000000000000000010000000100"
    "00000000000000000003070101070202070202ff52000c000000010006020200"
    "01ff5c00162040484850484850484850484850484850484850ff64001100014c"
    "61766336322e32382e313032ff90000a0000000000ee0001ff93c7ce08097fcf"
    "a808045fc7ce08007f000000000000df80147d40307ce08004730105bf0000cf"
    "b41607c2143ea0300da230ff3f0b7f0b615fc7d4033ed0280f84100202d709c3"
    "e7033ed0100507df8044fb4227e01221a8905ea2df83f4214cfb2653703c3e20"
    "6575f112db07b3afc7d40901d0a1f501800d94a52d0a5f0b7b7fc1f20280e840"
    "0e09027fdf807cfb44e7e01237672d09275fe2cb08d3e92392e03b3766d3aa69"
    "e8b872380e14d0402c5242f7f7be33deb427602bb741e1c7d40d7e00d3f00419"
    "da9cfb996f217a197e47b319d3ff7fc0f84283e4061cf70e3e4bffd9"
)

# The 17x13 RGB gradient in RPCL progression: refused by name.
RGB_RPCL = bytes.fromhex(
    "0000000c6a5020200d0a870a00000014667479706a703220000000006a703220"
    "0000002d6a70326800000016696864720000000d000000110003070700000000"
    "000f636f6c72010000000000100000011c6a703263ff4fff51002f0000000000"
    "110000000d0000000000000000000000110000000d0000000000000000000307"
    "0101070101070101ff52000c00020001000304040001ff5c000d404048485048"
    "4850484850ff640025000143726561746564206279204f70656e4a5045472076"
    "657273696f6e20322e352e30ff90000a00000000009b0001ff93df803807b6a5"
    "4390b596df803807c81a1c904cbfdf804007ac4d3c8b91f1afc7da073f00787d"
    "a0a00f8b2814bc862f5e42d80e5adc8b3fa3ed04000b3b9aa5a0f9c2000b3c23"
    "9fcfc0223ed0887da0c023c17c8af770e6af2510f172b32d364f2092a2d21be3"
    "8080cfc02a3ed098fc01c0880179754c13845d76bd3e41ab46f3a355af398226"
    "5815fd807f8080ffd9"
)

GRAY_GRADIENT = bytes(
    (16 * x + 7 * y) % 256 for y in range(12) for x in range(16))


def jp2_wrap(codestream, width, height, components, enumcs=16,
             extra_header=b"", colour_method=1):
    """A JP2 file around a raw codestream, built box by box, so a
    test can state a colour box or channel definitions the
    encoder did not write."""
    def box(kind, body):
        return struct.pack(">I", len(body) + 8) + kind + body

    ihdr = box(b"ihdr", struct.pack(
        ">IIHBBBB", height, width, components, 7, 7, 0, 0))
    if colour_method == 1:
        colr = box(b"colr", bytes([1, 0, 0])
                   + struct.pack(">I", enumcs))
    else:
        colr = box(b"colr", bytes([colour_method, 0, 0]) + b"\x00" * 8)
    header = box(b"jp2h", ihdr + colr + extra_header)
    return (b"\x00\x00\x00\x0cjP  \r\n\x87\n"
            + box(b"ftyp", b"jp2 " + struct.pack(">I", 0) + b"jp2 ")
            + header + box(b"jp2c", codestream))


def cdef_box(definitions):
    body = struct.pack(">H", len(definitions)) + b"".join(
        struct.pack(">HHH", *definition)
        for definition in definitions)
    return struct.pack(">I", len(body) + 8) + b"cdef" + body


def minimal_codestream(width=8, height=8, components=1, layers=1,
                       levels=2, tile_width=None, tile_height=None,
                       precincts=None, mct=0):
    """A header-only codestream (one tile-part of dummy packet
    bytes) for the inspect-level caps and refusals, which are
    decided before any packet is read."""
    def marker(code, body):
        return b"\xff" + bytes([code]) \
            + struct.pack(">H", len(body) + 2) + body

    siz = marker(0x51, struct.pack(
        ">HIIIIIIIIH", 0, width, height, 0, 0,
        tile_width or width, tile_height or height, 0, 0,
        components) + b"\x07\x01\x01" * components)
    cod_body = bytes([1 if precincts else 0, 0]) \
        + struct.pack(">H", layers) \
        + bytes([mct, levels, 2, 2, 0, 1]) \
        + (precincts or b"")
    cod = marker(0x52, cod_body)
    qcd = marker(0x5C, bytes([0x40]) + b"\x50" * (3 * levels + 1))
    sot = marker(0x90, struct.pack(">HI BB", 0, 17, 0, 1)
                 .replace(b" ", b""))
    return b"\xff\x4f" + siz + cod + qcd + sot + b"\xff\x93\x00\x01\x02" \
        + b"\xff\xd9"


class RealVectorTests(unittest.TestCase):
    def test_gray_gradient_every_shape_exact(self):
        for vector in (GRAY_LOSSLESS, GRAY_LAYERS, GRAY_PRECINCTS,
                       GRAY_TILES, GRAY_NL0):
            image = decode_jpeg2000(vector)
            self.assertEqual(
                (image.info.width, image.info.height), (16, 12))
            self.assertEqual(image.planes, (GRAY_GRADIENT,))

    def test_sop_eph_lossy_within_one_of_the_gradient(self):
        image = decode_jpeg2000(GRAY_SOP_EPH)
        self.assertIsNone(image.info.enumerated_colour_space)
        self.assertTrue(all(
            abs(got - expected) <= 1
            for got, expected in zip(image.planes[0], GRAY_GRADIENT)))

    def test_rgb_gradient_exact(self):
        image = decode_jpeg2000(RGB_LOSSLESS)
        self.assertEqual(image.info.enumerated_colour_space, 16)
        self.assertFalse(image.info.multiple_component_transform)
        expected = tuple(
            bytes(formula(x, y) for y in range(11) for x in range(13))
            for formula in (lambda x, y: 19 * x,
                            lambda x, y: 23 * y,
                            lambda x, y: 11 * (x + y)))
        self.assertEqual(image.planes, expected)

    def test_rct_lossless_exact(self):
        image = decode_jpeg2000(RGB_MCT_LOSSLESS)
        self.assertTrue(image.info.multiple_component_transform)
        expected = tuple(
            bytes(formula(x, y) % 256
                  for y in range(13) for x in range(17))
            for formula in (lambda x, y: 13 * x + 7 * y,
                            lambda x, y: 3 * x + 17 * y,
                            lambda x, y: 11 * x + 5 * y))
        self.assertEqual(image.planes, expected)

    def test_ict_lossy_matches_the_reference_decoder(self):
        image = decode_jpeg2000(RGB_MCT_LOSSY)
        interleaved = bytes(
            image.planes[channel][pixel]
            for pixel in range(17 * 13) for channel in range(3))
        self.assertEqual(interleaved, RGB_MCT_LOSSY_PIXELS)

    def test_rgba_planes_and_channel_roles(self):
        image = decode_jpeg2000(RGBA_LOSSLESS)
        self.assertEqual(image.info.colour_components, (0, 1, 2))
        self.assertEqual(image.info.alpha_component, 3)
        self.assertFalse(image.info.alpha_premultiplied)
        expected = tuple(
            bytes(formula(x, y) % 256
                  for y in range(7) for x in range(9))
            for formula in (lambda x, y: 27 * x,
                            lambda x, y: 36 * y,
                            lambda x, y: 18 * (x + y),
                            lambda x, y: 40 + 20 * x + 10 * y))
        self.assertEqual(image.planes, expected)

    def test_gray_alpha_planes_and_channel_roles(self):
        image = decode_jpeg2000(LA_LOSSLESS)
        self.assertEqual(image.info.enumerated_colour_space, 17)
        self.assertEqual(image.info.colour_components, (0,))
        self.assertEqual(image.info.alpha_component, 1)
        self.assertEqual(image.planes, (
            bytes(25 * x % 256 for y in range(8) for x in range(10)),
            bytes(30 * y % 256 for y in range(8) for x in range(10)),
        ))

    def test_16_bit_gray_keeps_the_high_byte(self):
        image = decode_jpeg2000(GRAY16_LOSSLESS)
        self.assertEqual(image.info.components[0].bit_depth, 16)
        self.assertEqual(image.planes, (bytes(
            ((6000 * x + 3000 * y) % 65536) >> 8
            for y in range(8) for x in range(10)),))

    def test_subsampled_planes_at_their_own_sizes(self):
        image = decode_jpeg2000(YUV420)
        self.assertEqual(image.info.plane_sizes,
                         ((16, 12), (8, 6), (8, 6)))
        self.assertEqual(image.planes, (
            GRAY_GRADIENT,
            bytes((100 + 10 * x + 20 * y) % 256
                  for y in range(6) for x in range(8)),
            bytes((200 - 5 * x - 15 * y) % 256
                  for y in range(6) for x in range(8)),
        ))

    def test_raw_codestream_of_a_jp2_vector(self):
        raw = unwrap_jp2(RGB_LOSSLESS).codestream
        image = decode_jpeg2000(raw)
        self.assertIsNone(image.info.colour_method)
        self.assertEqual(image.planes,
                         decode_jpeg2000(RGB_LOSSLESS).planes)


class ConversionTests(unittest.TestCase):
    def test_placed_grid_halves_the_doubled_midpoint(self):
        class Block:
            coefficients = ((11, -11, 10, -10, 0, 3, -3),)

        self.assertEqual(
            _placed_grid(Block(), reversible=True),
            [[5, -5, 5, -5, 0, 1, -1]])
        self.assertEqual(
            _placed_grid(Block(), reversible=False),
            [[5.5, -5.5, 5.0, -5.0, 0.0, 1.5, -1.5]])

    def test_placed_grid_skips_an_all_zero_block(self):
        class Block:
            coefficients = ((0, 0), (0, 0))

        self.assertIsNone(_placed_grid(Block(), reversible=True))

    def test_row_converter_depths_and_signedness(self):
        shallow = _row_converter(Component(4, False, 1, 1))
        self.assertEqual(shallow([0, 1, 8, 15]),
                         bytes([0, 17, 136, 255]))
        deep = _row_converter(Component(12, False, 1, 1))
        self.assertEqual(deep([0, 0xABC, 0xFFF]),
                         bytes([0, 0xAB, 0xFF]))
        signed = _row_converter(Component(8, True, 1, 1))
        self.assertEqual(signed([-128, 0, 127]),
                         bytes([0, 128, 255]))


class PrecinctSpanTests(unittest.TestCase):
    def test_span_sum_matches_brute_force(self):
        # The closed form behind the packet cap, checked against
        # counting every tile column's precincts directly.
        def ceil_div(value, divisor):
            return -(-value // divisor)

        rng = random.Random(7)
        for _ in range(2000):
            offset = rng.randrange(20)
            size = rng.randrange(1, 60)
            tile_size = rng.randrange(1, 30)
            tile_offset = rng.randrange(offset + 1)
            step = rng.randrange(1, 5)
            shift = rng.randrange(5)
            precinct = 1 << rng.randrange(6)
            tiles = ceil_div(offset + size - tile_offset, tile_size)
            brute = 0
            for column in range(tiles):
                at0 = max(tile_offset + column * tile_size, offset)
                at1 = min(tile_offset + (column + 1) * tile_size,
                          offset + size)
                res0 = ceil_div(ceil_div(at0, step), 1 << shift)
                res1 = ceil_div(ceil_div(at1, step), 1 << shift)
                if res1 > res0:
                    brute += ceil_div(res1, precinct) \
                        - res0 // precinct
            self.assertEqual(
                _precinct_span_sum(offset, size, tile_size,
                                   tile_offset, step, shift,
                                   precinct),
                brute)


class RefusalTests(unittest.TestCase):
    def test_position_based_progression_refused_by_name(self):
        with self.assertRaisesRegex(Jpeg2000Error, "progression order 2"):
            inspect_jpeg2000(RGB_RPCL)
        with self.assertRaisesRegex(Jpeg2000Error, "progression order 2"):
            decode_jpeg2000(RGB_RPCL)

    def test_packed_headers_poc_and_tile_overrides_refused(self):
        raw = unwrap_jp2(GRAY_LOSSLESS).codestream
        sot = raw.index(b"\xff\x90")
        for code, pattern in ((0x60, "packed packet headers"),
                              (0x5F, "POC")):
            segment = b"\xff" + bytes([code]) + b"\x00\x04\x00\x00"
            with self.assertRaisesRegex(Jpeg2000Error, pattern):
                inspect_jpeg2000(raw[:sot] + segment + raw[sot:])
        # A COD repeated in the tile-part header is an override
        # (the tile-part length grows with the inserted segment).
        tile_cod = b"\xff\x52\x00\x0c\x00\x00\x00\x01\x00\x03\x04\x04\x00\x01"
        sod = raw.index(b"\xff\x93")
        grown = bytearray(raw[:sod] + tile_cod + raw[sod:])
        part_length = int.from_bytes(grown[sot + 6:sot + 10], "big")
        grown[sot + 6:sot + 10] = struct.pack(
            ">I", part_length + len(tile_cod))
        with self.assertRaisesRegex(Jpeg2000Error, "tile-header"):
            inspect_jpeg2000(bytes(grown))

    def test_palette_and_component_mapping_refused(self):
        raw = unwrap_jp2(RGB_LOSSLESS).codestream
        for kind in (b"pclr", b"cmap"):
            extra = struct.pack(">I", 12) + kind + b"\x00" * 4
            wrapped = jp2_wrap(raw, 13, 11, 3, extra_header=extra)
            with self.assertRaisesRegex(Jpeg2000Error, "pclr/cmap"):
                inspect_jpeg2000(wrapped)

    def test_channel_definition_refusals(self):
        raw = unwrap_jp2(RGBA_LOSSLESS).codestream
        cases = (
            # Two opacity channels.
            ([(0, 0, 1), (1, 0, 2), (2, 1, 0), (3, 1, 0)],
             "more than one opacity"),
            # An unspecified channel.
            ([(0, 0, 1), (1, 0, 2), (2, 0, 3), (3, 0xFFFF, 0)],
             "unspecified channel"),
            # Opacity tied to one colour channel.
            ([(0, 0, 1), (1, 0, 2), (2, 0, 3), (3, 1, 1)],
             "associated with one colour channel"),
            # Colour associations not 1..n.
            ([(0, 0, 1), (1, 0, 2), (2, 0, 4), (3, 1, 0)],
             "associations are not"),
            # Fewer definitions than components.
            ([(0, 0, 1), (1, 0, 2), (2, 0, 3)],
             "lists 3 channels for 4 components"),
        )
        for definitions, pattern in cases:
            wrapped = jp2_wrap(raw, 9, 7, 4,
                               extra_header=cdef_box(definitions))
            with self.assertRaisesRegex(Jpeg2000Error, pattern):
                inspect_jpeg2000(wrapped)

    def test_caps_refuse_before_decoding(self):
        with self.assertRaisesRegex(Jpeg2000Error, "more than the 100"):
            inspect_jpeg2000(GRAY_LOSSLESS, max_pixels=100)
        with self.assertRaisesRegex(Jpeg2000Error, "bytes, more than"):
            inspect_jpeg2000(GRAY_LOSSLESS, max_bytes=10)
        with self.assertRaisesRegex(Jpeg2000Error, "per-side bound"):
            inspect_jpeg2000(GRAY_LOSSLESS, max_dimension=10)
        with self.assertRaisesRegex(Jpeg2000Error, "not bytes-like"):
            inspect_jpeg2000("not bytes")  # type: ignore[arg-type]

    def test_component_tile_precinct_and_packet_caps(self):
        with self.assertRaisesRegex(Jpeg2000Error, "6 components"):
            inspect_jpeg2000(minimal_codestream(components=6))
        with self.assertRaisesRegex(Jpeg2000Error, "10000 tiles"):
            inspect_jpeg2000(minimal_codestream(
                width=100, height=100, tile_width=1, tile_height=1))
        # Precincts of 2x2 over a 1000x1000 image at resolution 1:
        # one tile holding 250k precinct states.
        with self.assertRaisesRegex(
                Jpeg2000Error, "more than 65536 precincts"):
            inspect_jpeg2000(minimal_codestream(
                width=1000, height=1000, levels=1,
                precincts=bytes([0x77, 0x11])))
        # A thousand layers over precincts of 16x16.
        with self.assertRaisesRegex(Jpeg2000Error, "packets"):
            inspect_jpeg2000(minimal_codestream(
                width=512, height=512, layers=1000, levels=3,
                precincts=bytes([0x44, 0x44, 0x44, 0x44])))

    def test_huge_single_tile_refused_tiled_image_legal(self):
        # Adversarial gate 2026-12-16: a ~100-byte single-tile
        # 4000x4000 (16 Mpix, at the image cap) codestream decoded
        # to ~1 GB RSS. Tile samples are capped before allocation;
        # the same image in 512x512 tiles inspects fine.
        with self.assertRaisesRegex(Jpeg2000Error, "tile states"):
            inspect_jpeg2000(minimal_codestream(
                width=4000, height=4000))
        info = inspect_jpeg2000(minimal_codestream(
            width=4000, height=4000,
            tile_width=512, tile_height=512))
        self.assertEqual((info.width, info.height), (4000, 4000))

    def test_mct_with_too_few_components_is_named(self):
        with self.assertRaisesRegex(
                Jpeg2000Error, "multiple-component transform"):
            inspect_jpeg2000(minimal_codestream(components=1, mct=1))

    def test_truncated_stream_refused(self):
        with self.assertRaises(Jpeg2000Error):
            decode_jpeg2000(GRAY_LOSSLESS[:-10])
        with self.assertRaises(Jpeg2000Error):
            decode_jpeg2000(b"junk")

    def test_random_mutations_never_crash_unnamed(self):
        rng = random.Random(20261216)
        for _ in range(200):
            mutated = bytearray(GRAY_LOSSLESS)
            for _ in range(rng.randint(1, 8)):
                mutated[rng.randrange(len(mutated))] = \
                    rng.randrange(256)
            try:
                decode_jpeg2000(bytes(mutated), max_pixels=10_000,
                                max_dimension=200)
            except Jpeg2000Error:
                pass


if __name__ == "__main__":
    unittest.main()
