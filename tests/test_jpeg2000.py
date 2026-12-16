"""JPEG 2000 codestream/JP2 header parsing (first slice).

The frozen vector is a real encoder's output (a 16x12 gray gradient,
JP2-wrapped); the handcrafted codestreams exercise the hostile
bounds: segment lengths past the stream, geometry that contradicts
itself, tables that do not match the decomposition levels, and
tile-parts that overrun the codestream.
"""

import struct
import unittest

from cypherlibrary.jpeg2000 import (
    Jpeg2000Error,
    parse_codestream,
    unwrap_jp2,
)

# 16x12 8-bit gray, JP2 file format, one tile-part.
GRAY_JP2 = bytes.fromhex(
    "0000000c6a5020200d0a870a00000014667479706a703220000000006a703220"
    "0000002d6a70326800000016696864720000000c000000100001080700000000"
    "000f636f6c7201000000000011000001396a703263ff4fff5100290000000000"
    "100000000c000000000000000000000100000001000000000000000000000107"
    "0101ff52000c00000001000602020000ff5c0029227f207ee07ee07ea076f076"
    "f076c06f006f006ee067506750676850055005504757d357d35762ff64001100"
    "014c61766336322e32382e313032ff90000a0000000000b60001ff93c3f90305"
    "e57f0000c7ec050fcc0a07da040168048105e3c7e60b00f90141f681800d952c"
    "263809830b9257df986c7da173f00a21a0d9d96b500b8448156d0d4b214cfb0c"
    "f676b29276327f2065746ee46df560077fcfc0723ed1b8fb44c037672d891d1d"
    "23a7b319d8c2c88ffaa0442e3cd4b7098941c8e5183f3766d3ba5b096349d7e5"
    "c06e28394b17895b2d7c3101cc04922ed333deb452c05e8a85d8b381c8392add"
    "7363859bffd9"
)


def marker(code: int, body: bytes = b"") -> bytes:
    if code in (0x4F, 0x93, 0xD9):
        return bytes([0xFF, code])
    return bytes([0xFF, code]) + struct.pack(">H", len(body) + 2) + body


def siz(width=8, height=8, components=((7, 1, 1),), tile=None):
    tile_w, tile_h = tile or (width, height)
    body = struct.pack(
        ">HIIIIIIIIH", 0, width, height, 0, 0,
        tile_w, tile_h, 0, 0, len(components))
    for ssiz, x_step, y_step in components:
        body += bytes([ssiz, x_step, y_step])
    return marker(0x51, body)


def cod(levels=2, wavelet=1, mct=0, layers=1, precincts=b""):
    scod = 1 if precincts else 0
    body = bytes([scod, 0]) + struct.pack(">H", layers) + bytes(
        [mct, levels, 2, 2, 0, wavelet]) + precincts
    return marker(0x52, body)


def qcd(levels=2, style=0):
    if style == 0:
        body = bytes([0x40]) + bytes([0x50] * (3 * levels + 1))
    elif style == 1:
        body = bytes([0x41, 0x28, 0x00])
    else:
        body = bytes([0x42]) + b"\x28\x00" * (3 * levels + 1)
    return marker(0x5C, body)


def tile_part(data=b"\x00\x01\x02", tile=0, part=0, total=1, length=None):
    psot = 12 + 2 + len(data) if length is None else length
    sot = marker(0x90, struct.pack(">HI BB", tile, psot, part, total)
                 .replace(b" ", b""))
    return sot + marker(0x93) + data


def codestream(*main, parts=None):
    if parts is None:
        parts = [tile_part()]
    return (marker(0x4F) + siz() + b"".join(main)
            + b"".join(parts) + marker(0xD9))


class RealEncoderVector(unittest.TestCase):
    def test_jp2_wrapper_and_header(self):
        jp2 = unwrap_jp2(GRAY_JP2)
        self.assertEqual(jp2.brand, b"jp2 ")
        self.assertEqual(jp2.colour_method, 1)
        self.assertEqual(jp2.enumerated_colour_space, 17)  # gray
        header = parse_codestream(jp2.codestream)
        self.assertEqual((header.width, header.height), (16, 12))
        self.assertEqual(len(header.components), 1)
        self.assertEqual(header.components[0].bit_depth, 8)
        self.assertFalse(header.components[0].signed)
        style = header.coding_style
        self.assertEqual(style.decomposition_levels, 6)
        self.assertEqual(style.layers, 1)
        self.assertEqual(
            (style.code_block_width, style.code_block_height), (16, 16))
        self.assertEqual(header.quantization.style, 2)
        self.assertEqual(len(header.quantization.subbands), 19)
        self.assertEqual(len(header.tile_parts), 1)
        part = header.tile_parts[0]
        self.assertEqual(part.tile_index, 0)
        self.assertEqual(
            jp2.codestream[part.data_offset + part.data_length:],
            b"\xff\xd9")

    def test_raw_codestream_passes_through(self):
        raw = unwrap_jp2(GRAY_JP2).codestream
        self.assertEqual(unwrap_jp2(raw).codestream, raw)


class HandcraftedCodestreams(unittest.TestCase):
    def test_minimal_codestream(self):
        header = parse_codestream(codestream(cod(), qcd()))
        self.assertEqual((header.width, header.height), (8, 8))
        self.assertEqual(header.coding_style.wavelet, "5/3")
        self.assertEqual(header.quantization.guard_bits, 2)
        self.assertEqual(header.tile_count, 1)

    def test_precincts_and_component_overrides(self):
        coc = marker(0x53, bytes([0, 0, 1, 2, 2, 0, 0]))  # comp 0, 9/7
        qcc = marker(0x5D, bytes([0, 0x41, 0x28, 0x00]))
        rgn = marker(0x5E, bytes([0, 0, 4]))
        header = parse_codestream(codestream(
            cod(precincts=bytes([0x77, 0x77, 0x77])), coc, qcd(), qcc, rgn))
        self.assertEqual(
            header.coding_style.precinct_sizes, ((7, 7),) * 3)
        self.assertEqual(header.style_for(0).wavelet, "9/7")
        self.assertEqual(header.quantization_for(0).style, 1)
        self.assertEqual(header.roi_shifts, {0: 4})

    def test_tile_grid_and_multiple_parts(self):
        stream = (marker(0x4F) + siz(20, 12, tile=(8, 8)) + cod() + qcd()
                  + tile_part(tile=0, part=0, total=2)
                  + tile_part(tile=5, part=1, total=2)
                  + marker(0xD9))
        header = parse_codestream(stream)
        self.assertEqual((header.tiles_across, header.tiles_down), (3, 2))
        self.assertEqual(
            [p.tile_index for p in header.tile_parts], [0, 5])

    def test_psot_zero_runs_to_eoc(self):
        header = parse_codestream(codestream(
            cod(), qcd(), parts=[tile_part(length=0)]))
        self.assertEqual(header.tile_parts[0].data_length, 3)


class HostileStreams(unittest.TestCase):
    def assert_refused(self, data, fragment):
        with self.assertRaises(Jpeg2000Error) as caught:
            parse_codestream(unwrap_jp2(data).codestream)
        self.assertIn(fragment, str(caught.exception))

    def test_not_jpeg2000_at_all(self):
        with self.assertRaises(Jpeg2000Error):
            unwrap_jp2(b"\xff\xd8\xff\xe0" + b"\x00" * 32)

    def test_jp2_box_overrun(self):
        broken = bytearray(GRAY_JP2)
        broken[12:16] = struct.pack(">I", 10_000)  # ftyp length
        with self.assertRaises(Jpeg2000Error) as caught:
            unwrap_jp2(bytes(broken))
        self.assertIn("runs past", str(caught.exception))

    def test_segment_length_past_stream(self):
        stream = marker(0x4F) + b"\xff\x51\xff\xff" + b"\x00" * 10
        self.assert_refused(stream, "runs past")

    def test_missing_cod_or_qcd(self):
        self.assert_refused(codestream(qcd()), "QCD arrives before COD")
        self.assert_refused(codestream(cod()), "no QCD")

    def test_duplicate_cod(self):
        self.assert_refused(codestream(cod(), cod(), qcd()), "repeats COD")

    def test_quantization_table_mismatch(self):
        self.assert_refused(
            codestream(cod(levels=3), qcd(levels=2)), "does not match")

    def test_levels_past_t800_limit(self):
        self.assert_refused(codestream(cod(levels=33), qcd()), "limit")

    def test_component_cap(self):
        many = tuple([(7, 1, 1)] * 300)
        stream = (marker(0x4F) + siz(components=many) + cod() + qcd()
                  + tile_part() + marker(0xD9))
        self.assert_refused(stream, "components")

    def test_zero_sampling_step(self):
        stream = (marker(0x4F) + siz(components=((7, 0, 1),)) + cod()
                  + qcd() + tile_part() + marker(0xD9))
        self.assert_refused(stream, "sampling step")

    def test_mct_needs_three_components(self):
        self.assert_refused(codestream(cod(mct=1), qcd()), "three")

    def test_unknown_main_header_marker(self):
        self.assert_refused(
            codestream(cod(), qcd(), marker(0x30, b"\x00\x00")),
            "not allowed in the main header")

    def test_tile_part_overruns_codestream(self):
        self.assert_refused(
            codestream(cod(), qcd(), parts=[tile_part(length=10_000)]),
            "runs past")

    def test_tile_index_out_of_grid(self):
        self.assert_refused(
            codestream(cod(), qcd(), parts=[tile_part(tile=1)]),
            "names tile 1 of 1")

    def test_bytes_after_eoc(self):
        self.assert_refused(codestream(cod(), qcd()) + b"\x00",
                            "bytes after EOC")

    def test_truncated_real_vector(self):
        raw = unwrap_jp2(GRAY_JP2).codestream
        for cut in (10, 60, 120, len(raw) - 3):
            with self.assertRaises(Jpeg2000Error):
                parse_codestream(raw[:cut])


if __name__ == "__main__":
    unittest.main()
