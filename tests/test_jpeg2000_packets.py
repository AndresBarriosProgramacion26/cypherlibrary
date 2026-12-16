"""JPEG 2000 packet headers (tier-2 slice).

The frozen vectors are real encoders' output (OpenJPEG via Pillow,
and libavcodec for the SOP/EPH stream): a 16x12 gray gradient in
several shapes — one resolution, three quality layers, stated
precincts, four tiles, SOP/EPH markers with empty packets — and a
13x11 RGB image. Every vector must parse with its tile-parts
consumed exactly; the handcrafted cases exercise the hostile
bounds and the named refusals (position-based progression, packed
headers, POC, segment-splitting code-block styles).
"""

import dataclasses
import time
import unittest

from cypherlibrary.jpeg2000 import (
    Jpeg2000Error,
    parse_codestream,
    parse_packets,
    unwrap_jp2,
)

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

GRAY_TILES = bytes.fromhex(
    "0000000c6a5020200d0a870a00000014667479706a703220000000006a703220"
    "0000002d6a70326800000016696864720000000c000000100001070700000000"
    "000f636f6c72010000000000110000017f6a703263ff4fff5100290000000000"
    "100000000c000000000000000000000008000000080000000000000000000107"
    "0101ff52000c00000001000304040001ff5c000d4040484850484850484850ff"
    "640025000143726561746564206279204f70656e4a5045472076657273696f6e"
    "20322e352e30ff90000a0000000000350001ff93cfb40806efc7da050fa80404"
    "5f04c3ea0383e7060d02070b3e7fc1f38380f84300221a13037e5fff90000a00"
    "010000005b0001ff93c7d40203c3ea0283e70303e704008f04081fc7da0b07ce"
    "0e3f0050108ce49e7f10366c107cdd8211cfc0263ed0b9f98400230b25a76b42"
    "267abf230d21c351a93633d694871fb80272e30aff7fff90000a00020000002e"
    "0001ff93c3e704081fc7da04045fc3ea0283e7040b91027fc1f38280f8430015"
    "870b40afff90000a0003000000460001ff93c7d404018fc7da0406dfcfc00e3e"
    "d038fc00c00c207b00afeb021ae5cfc0223ed0787da0801295186c46b36f7f11"
    "f808afadc0010e26376fffd9"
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

RGB_LOSSLESS = bytes.fromhex(
    "0000000c6a5020200d0a870a00000014667479706a703220000000006a703220"
    "0000002d6a70326800000016696864720000000b0000000d0003070700000000"
    "000f636f6c7201000000000010000000d46a703263ff4fff51002f0000000000"
    "0d0000000b00000000000000000000000d0000000b0000000000000000000307"
    "0101070101070101ff52000c00000001000304040001ff5c000d404048485048"
    "4850484850ff640025000143726561746564206279204f70656e4a5045472076"
    "657273696f6e20322e352e30ff90000a0000000000530001ff93df80280940b8"
    "d9b5df80280642a38b7fdf803007b4f0d9c647c7da06000d01f2a03e1080087f"
    "c3ea038074200d004d087f80a1f502000cbf32eba0f9c2000cbf304b808080ff"
    "d9"
)

GRAY_SOP_EPH = bytes.fromhex(
    "ff4fff5100290000000000100000000c00000000000000000000010000000100"
    "00000000000000000001070101ff52000c06000001000602020000ff5c002922"
    "7f207ee07ee07ea076f076f076c06f006f006ee0675067506768500550055047"
    "57d357d35762ff64001100014c61766336322e32382e313032ff90000a000000"
    "0000ee0001ff93ff9100040000c3f903ff9205e57fff910004000100ff92ff91"
    "0004000200ff92ff9100040003c7ec050fcc0a07da04ff920168048105e3ff91"
    "00040004c7e60b00f90141f68180ff920d952c263809830b9257ff9100040005"
    "df986c7da173f00aff9221a0d9d96b500b8448156d0d4b214cfb0cf676b29276"
    "327f2065746ee46df560077fff9100040006cfc0723ed1b8fb44c0ff9237672d"
    "891d1d23a7b319d8c2c88ffaa0442e3cd4b7098941c8e5183f3766d3ba5b0963"
    "49d7e5c06e28394b17895b2d7c3101cc04922ed333deb452c05e8a85d8b381c8"
    "392add7363859bffd9"
)


def packets_of(data):
    codestream = unwrap_jp2(data).codestream
    return parse_packets(codestream, parse_codestream(codestream))


class RealVectorTests(unittest.TestCase):
    def test_no_decomposition_one_packet_one_block(self):
        packets = packets_of(GRAY_NL0)
        self.assertEqual(len(packets), 1)
        (contribution,) = packets[0].contributions
        self.assertEqual(contribution.subband, "LL")
        self.assertEqual(
            (contribution.x0, contribution.y0,
             contribution.x1, contribution.y1), (0, 0, 16, 12))
        self.assertEqual(contribution.passes, 22)
        self.assertEqual(contribution.zero_bitplanes, 1)
        self.assertEqual(contribution.data_length, 160)
        self.assertTrue(contribution.first_inclusion)

    def test_lossless_resolutions_in_order(self):
        packets = packets_of(GRAY_LOSSLESS)
        self.assertEqual([p.resolution for p in packets], [0, 1, 2, 3])
        contributions = [c for p in packets for c in p.contributions]
        self.assertEqual(len(contributions), 10)
        self.assertEqual(
            [c.subband for c in contributions],
            ["LL", "HL", "LH", "HH", "HL", "LH", "HH", "HL", "LH", "HH"])
        self.assertTrue(all(c.first_inclusion for c in contributions))
        self.assertTrue(all(c.data_length > 0 for c in contributions))

    def test_quality_layers_revisit_blocks(self):
        packets = packets_of(GRAY_LAYERS)
        self.assertEqual(len(packets), 12)  # 3 layers x 4 resolutions
        self.assertEqual([p.layer for p in packets],
                         [0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2])
        contributions = [c for p in packets for c in p.contributions]
        self.assertEqual(len(contributions), 18)
        firsts = [c for c in contributions if c.first_inclusion]
        self.assertEqual(len(firsts), 10)  # one per code-block
        self.assertTrue(all(c.zero_bitplanes is not None for c in firsts))
        self.assertTrue(all(
            c.zero_bitplanes is None
            for c in contributions if not c.first_inclusion))

    def test_stated_precincts(self):
        packets = packets_of(GRAY_PRECINCTS)
        self.assertEqual(len(packets), 16)
        self.assertEqual(
            sum(len(p.contributions) for p in packets), 25)

    def test_four_tiles(self):
        packets = packets_of(GRAY_TILES)
        self.assertEqual(len(packets), 16)
        self.assertEqual({p.tile_index for p in packets}, {0, 1, 2, 3})

    def test_rgb_components_cycle(self):
        packets = packets_of(RGB_LOSSLESS)
        self.assertEqual(len(packets), 12)  # 4 resolutions x 3 components
        self.assertEqual([p.component for p in packets],
                         [0, 1, 2] * 4)

    def test_sop_eph_and_empty_packets(self):
        packets = packets_of(GRAY_SOP_EPH)
        self.assertEqual(len(packets), 7)  # 6 decomposition levels + LL
        self.assertEqual(sum(p.empty for p in packets), 2)
        self.assertEqual(
            sum(len(p.contributions) for p in packets), 13)


class RefusalTests(unittest.TestCase):
    def header_of(self, data=GRAY_LOSSLESS):
        codestream = unwrap_jp2(data).codestream
        return codestream, parse_codestream(codestream)

    def test_position_based_progression_refused_by_name(self):
        codestream, header = self.header_of()
        header.coding_style = dataclasses.replace(
            header.coding_style, progression=2)
        with self.assertRaisesRegex(Jpeg2000Error, "progression order 2"):
            parse_packets(codestream, header)

    def test_packed_headers_and_poc_refused_by_name(self):
        for field_name, pattern in (
                ("packed_packet_headers", "packed packet headers"),
                ("progression_overrides", "POC"),
                ("tile_header_overrides", "tile-header")):
            codestream, header = self.header_of()
            setattr(header, field_name, True)
            with self.assertRaisesRegex(Jpeg2000Error, pattern):
                parse_packets(codestream, header)

    def test_segment_splitting_code_block_style_refused(self):
        codestream, header = self.header_of()
        header.coding_style = dataclasses.replace(
            header.coding_style, code_block_style=4)
        with self.assertRaisesRegex(Jpeg2000Error, "code-block styles"):
            parse_packets(codestream, header)

    def test_leftover_tile_bytes_refused(self):
        codestream, header = self.header_of(GRAY_NL0)
        part = header.tile_parts[0]
        header.tile_parts = [dataclasses.replace(
            part, data_length=part.data_length + 1)]
        padded = codestream[:-2] + b"\x00" + codestream[-2:]
        with self.assertRaisesRegex(Jpeg2000Error, "left over"):
            parse_packets(padded, header)

    def test_truncated_packet_data_refused(self):
        codestream, header = self.header_of(GRAY_NL0)
        part = header.tile_parts[0]
        header.tile_parts = [dataclasses.replace(
            part, data_length=part.data_length - 40)]
        with self.assertRaisesRegex(
                Jpeg2000Error, "runs past the tile-part"):
            parse_packets(codestream, header)


class BoundsTests(unittest.TestCase):
    """parse_packets enforces the decoder's size bounds itself,
    from the header, before allocating precinct/code-block state:
    a caller handing it a parsed header directly (the fuzz
    harness does) must not be able to make it build state for a
    hostile SIZ. Each case would allocate gigabytes if the check
    moved after the state building, so a fast named refusal is
    the regression evidence."""

    def header_of(self, data=GRAY_LOSSLESS):
        codestream = unwrap_jp2(data).codestream
        return codestream, parse_codestream(codestream)

    def test_giant_siz_refused_before_state(self):
        # A real codestream whose SIZ claims a million pixels a
        # side: parse_codestream accepts the header shape, and
        # parse_packets must refuse it by name, immediately.
        codestream = bytes.fromhex(
            "ff4f"
            "ff510029" "0000" "000f4240" "000f4240" "00000000"
            "00000000" "000f4240" "000f4240" "00000000" "00000000"
            "0001" "070101"
            "ff52000c" "00" "00" "0001" "00" "02" "02" "02" "00" "01"
            "ff5c000a" "40" "50505050505050"
            "ff90000a" "0000" "00000011" "00" "01"
            "ff93" "000102"
            "ffd9")
        header = parse_codestream(codestream)
        started = time.monotonic()
        with self.assertRaisesRegex(Jpeg2000Error, "per-side bound"):
            parse_packets(codestream, header)
        self.assertLess(time.monotonic() - started, 5)

    def test_100k_by_100k_siz_refused_before_state(self):
        # The exact hostile shape from the JPX integration review:
        # a tiny codestream whose SIZ claims 100000x100000. Refused
        # by the per-side bound before any precinct/code-block
        # state for ten billion pixels can be allocated.
        codestream = bytes.fromhex(
            "ff4f"
            "ff510029" "0000" "000186a0" "000186a0" "00000000"
            "00000000" "000186a0" "000186a0" "00000000" "00000000"
            "0001" "070101"
            "ff52000c" "00" "00" "0001" "00" "02" "02" "02" "00" "01"
            "ff5c000a" "40" "50505050505050"
            "ff90000a" "0000" "00000011" "00" "01"
            "ff93" "000102"
            "ffd9")
        header = parse_codestream(codestream)
        self.assertEqual((header.width, header.height),
                         (100_000, 100_000))
        started = time.monotonic()
        with self.assertRaisesRegex(Jpeg2000Error, "per-side bound"):
            parse_packets(codestream, header)
        self.assertLess(time.monotonic() - started, 5)

    def test_pixel_cap_refused_before_state(self):
        codestream, header = self.header_of()
        header.width, header.height = 20_000, 20_000
        header.tile_width, header.tile_height = 20_000, 20_000
        with self.assertRaisesRegex(Jpeg2000Error, "pixels"):
            parse_packets(codestream, header)

    def test_precinct_explosion_within_pixel_cap_refused(self):
        # 4000x4000 is exactly at the pixel cap, but 1x1 precincts
        # state 16M precincts in one tile: refused arithmetically,
        # before any geometry or tag tree is built for them.
        codestream, header = self.header_of(GRAY_NL0)
        header.width, header.height = 4_000, 4_000
        header.tile_width, header.tile_height = 4_000, 4_000
        header.coding_style = dataclasses.replace(
            header.coding_style, decomposition_levels=0,
            precincts_stated=True, precinct_sizes=((0, 0),))
        started = time.monotonic()
        with self.assertRaisesRegex(Jpeg2000Error, "precincts"):
            parse_packets(codestream, header)
        self.assertLess(time.monotonic() - started, 5)

    def test_code_block_explosion_within_precinct_cap_refused(self):
        # One precinct, but 4x4 code-blocks over 4000x4000 in two
        # components state 2M code-blocks: refused from the exact
        # geometry count, before tag trees/per-block state exist.
        codestream, header = self.header_of(GRAY_NL0)
        header.width, header.height = 4_000, 4_000
        header.tile_width, header.tile_height = 4_000, 4_000
        header.components = header.components * 2
        header.coding_style = dataclasses.replace(
            header.coding_style, decomposition_levels=0,
            code_block_width=4, code_block_height=4)
        with self.assertRaisesRegex(Jpeg2000Error, "code-blocks"):
            parse_packets(codestream, header)

    def test_packet_explosion_refused_before_state(self):
        codestream, header = self.header_of()
        header.coding_style = dataclasses.replace(
            header.coding_style, layers=2_000_000)
        with self.assertRaisesRegex(Jpeg2000Error, "packets"):
            parse_packets(codestream, header)

    def test_tighter_injectable_caps_refuse_real_vectors(self):
        # The fuzz target's defense in depth: same real vectors,
        # caps tightened below what they state, each refused by
        # the bound it crosses — and accepted at the defaults.
        codestream, header = self.header_of(GRAY_PRECINCTS)
        self.assertEqual(len(parse_packets(codestream, header)), 16)
        for caps, pattern in (
                ({"max_dimension": 8}, "per-side bound"),
                ({"max_pixels": 100}, "pixels"),
                ({"max_packets": 4}, "packets"),
                ({"max_precinct_states": 2}, "precincts"),
                ({"max_code_block_states": 3}, "code-blocks")):
            with self.subTest(caps=caps):
                with self.assertRaisesRegex(Jpeg2000Error, pattern):
                    parse_packets(codestream, header, **caps)

    def test_nonpositive_cap_refused(self):
        codestream, header = self.header_of()
        with self.assertRaisesRegex(Jpeg2000Error, "cap is not positive"):
            parse_packets(codestream, header, max_pixels=0)


if __name__ == "__main__":
    unittest.main()
