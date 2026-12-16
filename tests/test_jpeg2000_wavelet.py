"""JPEG 2000 reconstruction: dequantization, inverse wavelet,
inverse component transform, tile assembly.

The 5/3 path is checked for exact round trips over odd/even
sizes, odd tile origins and decomposition levels past the point
where bands empty out; the 9/7 path for float-tolerance round
trips and the Annex F normalization (constant signal, LL band
unchanged). Geometry is cross-checked against the tier-2
stage's own precinct geometry, so code-block rectangles and
subband rectangles provably share one coordinate space.
"""

import random
import unittest

from cypherlibrary.jpeg2000 import (
    CodestreamHeader,
    CodingStyle,
    Component,
    Quantization,
    _precinct_geometries,
)
from cypherlibrary.jpeg2000_wavelet import (
    TileComponentCoefficients,
    WaveletError,
    apply_dc_shift,
    assemble_image,
    component_plane_size,
    dequantize_coefficients,
    dwt_1d_53,
    dwt_1d_97,
    dwt_2d,
    dynamic_range_bits,
    forward_ict,
    forward_rct,
    idwt_1d_53,
    idwt_1d_97,
    idwt_2d,
    inverse_ict,
    inverse_rct,
    max_bitplanes,
    quantization_step,
    quantize_coefficients,
    reconstruct_tile,
    resolution_subband,
    subband_gain,
    subband_index,
    subband_order,
    tile_component_geometry,
)


def make_header(width=13, height=11, components=3, levels=3,
                wavelet="5/3", mct=True, tile_width=None,
                tile_height=None, x_offset=0, y_offset=0,
                bit_depth=8, steps=None):
    style = CodingStyle(
        precincts_stated=False, sop_markers=False,
        eph_markers=False, progression=0, layers=1,
        multiple_component_transform=mct,
        decomposition_levels=levels, code_block_width=64,
        code_block_height=64, code_block_style=0, wavelet=wavelet)
    if wavelet == "5/3":
        quantization = Quantization(
            style=0, guard_bits=2,
            subbands=tuple((10, 0) for _ in range(3 * levels + 1)))
    else:
        quantization = Quantization(
            style=2, guard_bits=1,
            subbands=tuple((12, 0) for _ in range(3 * levels + 1)))
    steps = steps or [(1, 1)] * components
    return CodestreamHeader(
        width=width, height=height, x_offset=x_offset,
        y_offset=y_offset,
        tile_width=tile_width or width + x_offset,
        tile_height=tile_height or height + y_offset,
        tile_x_offset=0, tile_y_offset=0,
        tiles_across=-(-(x_offset + width)
                       // (tile_width or width + x_offset)),
        tiles_down=-(-(y_offset + height)
                     // (tile_height or height + y_offset)),
        components=[Component(bit_depth=bit_depth, signed=False,
                              x_step=sx, y_step=sy)
                    for sx, sy in steps],
        coding_style=style, quantization=quantization)


def place_all(coefficients, bands):
    """Place every subband grid in two horizontal strips, the way
    tier-1 would hand over code-block rectangles."""
    geometry = coefficients.geometry
    for band in geometry.subbands:
        grid = bands[(band.nb, band.name)]
        if band.width == 0 or band.height == 0:
            continue
        resolution = 0 if band.name == "LL" \
            else geometry.levels - band.nb + 1
        split = band.height // 2
        if split:
            coefficients.place_block(
                resolution, band.name, band.x0, band.y0,
                grid[:split])
        coefficients.place_block(
            resolution, band.name, band.x0, band.y0 + split,
            grid[split:])


class OneDimensionalTest(unittest.TestCase):
    def test_53_known_values(self):
        low, high = dwt_1d_53([10, 20, 30, 40])
        self.assertEqual(low, [10, 33])
        self.assertEqual(high, [0, 10])
        self.assertEqual(idwt_1d_53(low, high), [10, 20, 30, 40])

    def test_53_roundtrip_lengths_and_parities(self):
        rng = random.Random(7)
        for length in range(1, 40):
            for x0 in (0, 1, 2, 5):
                signal = [rng.randint(-1000, 1000)
                          for _ in range(length)]
                low, high = dwt_1d_53(signal, x0)
                self.assertEqual(idwt_1d_53(low, high, x0), signal,
                                 (length, x0))

    def test_53_single_sample_cases(self):
        self.assertEqual(dwt_1d_53([42], 0), ([42], []))
        self.assertEqual(dwt_1d_53([42], 1), ([], [84]))
        self.assertEqual(idwt_1d_53([42], [], 0), [42])
        self.assertEqual(idwt_1d_53([], [84], 1), [42])
        self.assertEqual(idwt_1d_53([], [-85], 1), [-42])

    def test_97_roundtrip_and_normalization(self):
        rng = random.Random(11)
        for length in range(1, 40):
            for x0 in (0, 1, 3):
                signal = [rng.uniform(-100, 100)
                          for _ in range(length)]
                low, high = dwt_1d_97(signal, x0)
                back = idwt_1d_97(low, high, x0)
                for got, want in zip(back, signal):
                    self.assertAlmostEqual(got, want, places=9)
        # Annex F normalization: a constant signal's low band is
        # the constant (DC gain 1), detail vanishes.
        low, high = dwt_1d_97([100.0] * 32)
        for value in low:
            self.assertAlmostEqual(value, 100.0, places=9)
        for value in high:
            self.assertAlmostEqual(value, 0.0, places=9)

    def test_1d_refusals(self):
        with self.assertRaises(WaveletError):
            idwt_1d_53([1.5], [], 0)  # float in reversible path
        with self.assertRaises(WaveletError):
            idwt_1d_53([1, 2], [3], 1)  # counts contradict parity
        with self.assertRaises(WaveletError):
            idwt_1d_97([float("nan")], [], 0)
        with self.assertRaises(WaveletError):
            dwt_1d_53([1 << 49])
        with self.assertRaises(WaveletError):
            idwt_1d_53([], [], 0)


class TwoDimensionalTest(unittest.TestCase):
    def test_53_roundtrip_sizes_origins_levels(self):
        rng = random.Random(23)
        for width, height in ((1, 1), (1, 7), (7, 1), (2, 3),
                              (13, 11), (16, 16), (17, 9), (31, 5)):
            for x0, y0 in ((0, 0), (1, 0), (0, 1), (3, 5)):
                for levels in range(0, 7):
                    grid = [[rng.randint(-500, 500)
                             for _ in range(width)]
                            for _ in range(height)]
                    bands = dwt_2d(grid, levels, x0, y0, "5/3")
                    back = idwt_2d(bands, levels, x0, y0,
                                   width, height, "5/3")
                    self.assertEqual(
                        back, grid, (width, height, x0, y0, levels))

    def test_97_roundtrip_tolerance(self):
        rng = random.Random(29)
        for width, height in ((1, 1), (5, 4), (13, 11), (16, 16)):
            for x0, y0 in ((0, 0), (1, 1)):
                for levels in range(0, 5):
                    grid = [[rng.uniform(-200, 200)
                             for _ in range(width)]
                            for _ in range(height)]
                    bands = dwt_2d(grid, levels, x0, y0, "9/7")
                    back = idwt_2d(bands, levels, x0, y0,
                                   width, height, "9/7")
                    for got_row, want_row in zip(back, grid):
                        for got, want in zip(got_row, want_row):
                            self.assertAlmostEqual(
                                got, want, places=7)

    def test_2d_refusals(self):
        bands = dwt_2d([[1, 2], [3, 4]], 1, 0, 0, "5/3")
        with self.assertRaises(WaveletError):
            idwt_2d({k: v for k, v in bands.items()
                     if k != (1, "HH")}, 1, 0, 0, 2, 2, "5/3")
        wrong = dict(bands)
        wrong[(1, "HL")] = [[1, 2]]
        with self.assertRaises(WaveletError):
            idwt_2d(wrong, 1, 0, 0, 2, 2, "5/3")
        extra = dict(bands)
        extra[(2, "HL")] = [[0]]
        with self.assertRaises(WaveletError):
            idwt_2d(extra, 1, 0, 0, 2, 2, "5/3")
        with self.assertRaises(WaveletError):
            idwt_2d({}, 33, 0, 0, 2, 2, "5/3")
        with self.assertRaises(WaveletError):
            idwt_2d({}, 1, 0, 0, 20_001, 2, "5/3")
        with self.assertRaises(WaveletError):
            dwt_2d([[1]], 1, 0, 0, "7/5")


class QuantizationTest(unittest.TestCase):
    def test_subband_order_and_index(self):
        self.assertEqual(
            subband_order(2),
            ((2, "LL"), (2, "HL"), (2, "LH"), (2, "HH"),
             (1, "HL"), (1, "LH"), (1, "HH")))
        self.assertEqual(subband_order(0), ((0, "LL"),))
        self.assertEqual(subband_index(3, 1, "HH"), 9)
        self.assertEqual(resolution_subband(3, 0, "LL"), (3, "LL"))
        self.assertEqual(resolution_subband(3, 1, "HL"), (3, "HL"))
        self.assertEqual(resolution_subband(3, 3, "HH"), (1, "HH"))
        with self.assertRaises(WaveletError):
            resolution_subband(3, 0, "HL")
        with self.assertRaises(WaveletError):
            resolution_subband(3, 4, "HL")

    def test_gains_and_dynamic_range(self):
        self.assertEqual(
            [subband_gain(name) for name in ("LL", "HL", "LH", "HH")],
            [0, 1, 1, 2])
        self.assertEqual(dynamic_range_bits(8, "HH"), 10)
        self.assertEqual(
            dynamic_range_bits(8, "HL", rct_chroma=True), 10)
        with self.assertRaises(WaveletError):
            subband_gain("XX")

    def test_step_expounded(self):
        quantization = Quantization(
            style=2, guard_bits=1,
            subbands=((10, 1024),) + ((9, 0),) * 6)
        # LL: R=8, epsilon=10, mu=1024 -> 2**-2 * 1.5
        self.assertEqual(
            quantization_step(quantization, 2, 2, "LL", 8), 0.375)
        # HL level 2: R=9, epsilon=9 -> 1.0
        self.assertEqual(
            quantization_step(quantization, 2, 2, "HL", 8), 1.0)
        self.assertEqual(max_bitplanes(quantization, 2, 2, "LL"), 10)

    def test_step_derived(self):
        quantization = Quantization(style=1, guard_bits=2,
                                    subbands=((11, 0),))
        # epsilon_b = 11 - 3 + nb; LL (nb=3): 11, HL nb=1: 9.
        self.assertEqual(
            quantization_step(quantization, 3, 3, "LL", 8),
            2.0 ** (8 - 11))
        self.assertEqual(
            quantization_step(quantization, 3, 1, "HL", 8),
            2.0 ** (9 - 9))
        self.assertEqual(max_bitplanes(quantization, 3, 1, "HL"), 10)

    def test_step_none_is_one(self):
        quantization = Quantization(
            style=0, guard_bits=2, subbands=((12, 0),) * 4)
        self.assertEqual(
            quantization_step(quantization, 1, 1, "HH", 8), 1.0)
        self.assertEqual(max_bitplanes(quantization, 1, 1, "HH"), 13)

    def test_dequantize_and_quantize(self):
        grid = [[0, 3, -3], [10, -1, 1]]
        self.assertEqual(
            dequantize_coefficients(grid, 0.5),
            [[0.0, 1.5, -1.5], [5.0, -0.5, 0.5]])
        self.assertEqual(
            dequantize_coefficients(grid, 0.5,
                                    reconstruction_offset=0.5),
            [[0.0, 1.75, -1.75], [5.25, -0.75, 0.75]])
        self.assertEqual(
            dequantize_coefficients(grid, 1.0, reversible=True), grid)
        values = [[0.4, 1.9, -1.9], [7.0, -0.9, 0.0]]
        indices = quantize_coefficients(values, 2.0)
        self.assertEqual(indices, [[0, 0, 0], [3, 0, 0]])
        back = dequantize_coefficients(indices, 2.0)
        for got_row, want_row in zip(back, values):
            for got, want in zip(got_row, want_row):
                self.assertLessEqual(abs(got - want), 2.0)

    def test_dequantize_roi_unshift(self):
        # M_b = 4, shift 2: magnitudes >= 16 divide by 4.
        grid = [[15, 16, -64, 3]]
        self.assertEqual(
            dequantize_coefficients(grid, 1.0, reversible=True,
                                    roi_shift=2, bitplanes=4),
            [[15, 4, -16, 3]])
        with self.assertRaises(WaveletError):
            dequantize_coefficients(grid, 1.0, roi_shift=2)
        with self.assertRaises(WaveletError):
            dequantize_coefficients(grid, -1.0)
        with self.assertRaises(WaveletError):
            dequantize_coefficients(grid, 1.0,
                                    reconstruction_offset=1.0)


class ComponentTransformTest(unittest.TestCase):
    def test_rct_roundtrip_exact(self):
        rng = random.Random(31)
        planes = [[[rng.randint(-128, 127) for _ in range(9)]
                   for _ in range(7)] for _ in range(3)]
        y, u, v = forward_rct(*planes)
        self.assertEqual(inverse_rct(y, u, v), tuple(planes))

    def test_ict_roundtrip_tolerance(self):
        rng = random.Random(37)
        planes = [[[rng.uniform(-128, 127) for _ in range(9)]
                   for _ in range(7)] for _ in range(3)]
        back = inverse_ict(*forward_ict(*planes))
        for got_plane, want_plane in zip(back, planes):
            for got_row, want_row in zip(got_plane, want_plane):
                for got, want in zip(got_row, want_row):
                    # Annex G constants are rounded; residuals
                    # around 1e-3 of a step are expected.
                    self.assertLess(abs(got - want), 0.01)

    def test_dc_shift(self):
        self.assertEqual(apply_dc_shift([[-128, 0, 127]], 8, False),
                         [[0, 128, 255]])
        self.assertEqual(apply_dc_shift([[-5, 5]], 8, True),
                         [[-5, 5]])
        with self.assertRaises(WaveletError):
            inverse_rct([[1]], [[1, 2]], [[1]])


class GeometryTest(unittest.TestCase):
    def test_subband_bounds_match_tier2(self):
        # Union of the tier-2 precinct subband rectangles must be
        # this module's subband rectangle, for every resolution.
        header = make_header(width=37, height=23, components=2,
                             levels=4, tile_width=16, tile_height=16,
                             x_offset=3, y_offset=5,
                             steps=[(1, 1), (2, 1)])
        for tile in range(header.tile_count):
            for component in range(2):
                geometry = tile_component_geometry(
                    header, tile, component)
                for resolution in range(geometry.levels + 1):
                    precincts = _precinct_geometries(
                        header, tile, component, resolution)
                    names = ("LL",) if resolution == 0 else \
                        ("HL", "LH", "HH")
                    for position, name in enumerate(names):
                        nb, _ = resolution_subband(
                            geometry.levels, resolution, name)
                        band = geometry.subband(nb, name)
                        rects = [p.subbands[position]
                                 for p in precincts
                                 if p.subbands[position].x1
                                 > p.subbands[position].x0
                                 and p.subbands[position].y1
                                 > p.subbands[position].y0]
                        if band.width == 0 or band.height == 0:
                            self.assertEqual(rects, [])
                            continue
                        self.assertEqual(
                            (min(r.x0 for r in rects),
                             min(r.y0 for r in rects),
                             max(r.x1 for r in rects),
                             max(r.y1 for r in rects)),
                            (band.x0, band.y0, band.x1, band.y1),
                            (tile, component, resolution, name))

    def test_geometry_refusals(self):
        header = make_header()
        with self.assertRaises(WaveletError):
            tile_component_geometry(header, header.tile_count, 0)
        with self.assertRaises(WaveletError):
            tile_component_geometry(header, 0, 3)
        self.assertEqual(component_plane_size(header, 0), (13, 11))


class AssemblyTest(unittest.TestCase):
    def test_place_block_refusals(self):
        header = make_header(components=1, mct=False)
        coefficients = TileComponentCoefficients(
            tile_component_geometry(header, 0, 0))
        band = coefficients.geometry.subband(3, "LL")
        block = [[1] * band.width for _ in range(band.height)]
        coefficients.place_block(0, "LL", band.x0, band.y0, block)
        with self.assertRaises(WaveletError):
            coefficients.place_block(0, "LL", band.x0, band.y0, block)
        with self.assertRaises(WaveletError):
            coefficients.place_block(1, "HL", -100, 0, [[1]])
        with self.assertRaises(WaveletError):
            coefficients.place_block(1, "HL", 0, 0, [])
        self.assertGreater(coefficients.filled_fraction(), 0)
        self.assertLess(coefficients.filled_fraction(), 1)

    def test_reversible_rgb_tiles_exact(self):
        # Two tiles across, odd image origin: the full lossless
        # path (DC shift, RCT, 5/3, block assembly, inverse)
        # reproduces the original planes exactly.
        rng = random.Random(41)
        header = make_header(width=21, height=13, components=3,
                             levels=3, tile_width=16, tile_height=16,
                             x_offset=3, y_offset=1)
        original = [[[rng.randint(0, 255) for _ in range(21)]
                     for _ in range(13)] for _ in range(3)]
        shifted = [[[value - 128 for value in row]
                    for row in plane] for plane in original]
        transformed = forward_rct(*shifted)
        tiles = {}
        for tile in range(header.tile_count):
            tile_coefficients = []
            for component in range(3):
                geometry = tile_component_geometry(
                    header, tile, component)
                crop = [row[geometry.x0 - 3:geometry.x1 - 3]
                        for row in transformed[component]
                        [geometry.y0 - 1:geometry.y1 - 1]]
                bands = dwt_2d(crop, geometry.levels,
                               geometry.x0, geometry.y0, "5/3")
                coefficients = TileComponentCoefficients(geometry)
                place_all(coefficients, bands)
                self.assertEqual(coefficients.filled_fraction(), 1.0)
                tile_coefficients.append(coefficients)
            tiles[tile] = reconstruct_tile(
                header, tile, tile_coefficients)
        self.assertEqual(assemble_image(header, tiles), original)

    def test_irreversible_rgb_approximate(self):
        rng = random.Random(43)
        header = make_header(width=16, height=16, components=3,
                             levels=2, wavelet="9/7")
        original = [[[rng.randint(0, 255) for _ in range(16)]
                     for _ in range(16)] for _ in range(3)]
        shifted = [[[value - 128 for value in row]
                    for row in plane] for plane in original]
        transformed = forward_ict(*shifted)
        tile_coefficients = []
        for component in range(3):
            geometry = tile_component_geometry(header, 0, component)
            bands = dwt_2d(transformed[component], geometry.levels,
                           geometry.x0, geometry.y0, "9/7")
            coefficients = TileComponentCoefficients(geometry)
            quantized = {}
            for band in geometry.subbands:
                step = quantization_step(
                    header.quantization, geometry.levels,
                    band.nb, band.name, 8)
                quantized[(band.nb, band.name)] = \
                    quantize_coefficients(
                        bands[(band.nb, band.name)], step)
            place_all(coefficients, quantized)
            tile_coefficients.append(coefficients)
        planes = reconstruct_tile(header, 0, tile_coefficients)
        for got_plane, want_plane in zip(planes, original):
            for got_row, want_row in zip(got_plane, want_plane):
                for got, want in zip(got_row, want_row):
                    self.assertLessEqual(abs(got - want), 3)

    def test_subsampled_component_can_own_no_tile_sample(self):
        # Tiles of one pixel, second component sampled every two:
        # the tile at x=1 owns no sample of it and reconstructs
        # to an empty grid rather than refusing the tile.
        header = make_header(width=2, height=2, components=2,
                             levels=1, mct=False, tile_width=1,
                             tile_height=2, steps=[(1, 1), (2, 1)])
        coefficients = [
            TileComponentCoefficients(
                tile_component_geometry(header, 1, component))
            for component in range(2)]
        self.assertEqual(coefficients[1].geometry.width, 0)
        planes = reconstruct_tile(header, 1, coefficients)
        self.assertEqual(planes[1], [[], []])

    def test_missing_blocks_are_zero_and_clamped(self):
        header = make_header(width=4, height=4, components=1,
                             levels=1, mct=False)
        coefficients = TileComponentCoefficients(
            tile_component_geometry(header, 0, 0))
        # Nothing placed: DC-shifted zeros -> mid gray.
        planes = reconstruct_tile(header, 0, [coefficients])
        self.assertEqual(planes, [[[128] * 4 for _ in range(4)]])
        # Forged huge LL coefficients clamp, never wrap.
        coefficients.place_block(0, "LL", 0, 0,
                                 [[10 ** 6, 10 ** 6],
                                  [10 ** 6, 10 ** 6]])
        planes = reconstruct_tile(header, 0, [coefficients])
        for row in planes[0]:
            for value in row:
                self.assertTrue(0 <= value <= 255)

    def test_reconstruct_refusals(self):
        header = make_header(components=2, mct=True)
        coefficients = [
            TileComponentCoefficients(
                tile_component_geometry(header, 0, index))
            for index in range(2)]
        with self.assertRaises(WaveletError):
            reconstruct_tile(header, 0, coefficients)  # MCT, 2 comps
        with self.assertRaises(WaveletError):
            reconstruct_tile(header, 0, coefficients[:1])
        gray = make_header(width=9, components=1, mct=False)
        with self.assertRaises(WaveletError):
            assemble_image(gray, {})  # missing tile
        wrong = TileComponentCoefficients(
            tile_component_geometry(gray, 0, 0))
        with self.assertRaises(WaveletError):
            reconstruct_tile(gray, 0, [coefficients[0]])
        self.assertEqual(
            reconstruct_tile(gray, 0, [wrong])[0][0][0], 128)


class HostileInputTest(unittest.TestCase):
    def test_random_garbage_never_crashes_unnamed(self):
        # Whatever a forged codestream hands this stage, the
        # outcome is a reconstruction or a named WaveletError,
        # never an incidental exception type.
        rng = random.Random(53)
        header = make_header(width=9, height=7, components=1,
                             levels=3, mct=False)
        for _ in range(200):
            coefficients = TileComponentCoefficients(
                tile_component_geometry(header, 0, 0))
            for _ in range(rng.randint(0, 6)):
                width, height = rng.randint(0, 6), rng.randint(0, 6)
                grid = [[rng.choice((0, 1, -1, 10 ** 6, 1.5,
                                     float("inf"), "x", None))
                         for _ in range(width)]
                        for _ in range(height)]
                try:
                    coefficients.place_block(
                        rng.randint(-1, 4),
                        rng.choice(("LL", "HL", "LH", "HH", "XX")),
                        rng.randint(-3, 9), rng.randint(-3, 7), grid)
                except WaveletError:
                    pass
            try:
                reconstruct_tile(header, 0, [coefficients])
            except WaveletError:
                pass


if __name__ == "__main__":
    unittest.main()
