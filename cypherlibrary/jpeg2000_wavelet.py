"""JPEG 2000 (ITU-T T.800 / ISO/IEC 15444-1) reconstruction:
dequantization, the inverse wavelet transform, the inverse
multiple-component transform and the DC level shift.

This is the stage after tier-1. ``jpeg2000.parse_codestream``
validates the header and ``jpeg2000.parse_packets`` (tier-2)
locates every code-block contribution; the tier-1 stage decodes
each contribution into signed quantized coefficients for one
rectangle of one subband. This module takes those coefficients
and produces pixels:

1. ``tile_component_geometry`` gives the exact subband bounds of
   one tile-component, in the same subband coordinates the
   tier-2 ``CodeBlockContribution`` rectangles use.
2. ``TileComponentCoefficients.place_block`` accepts each tier-1
   code-block rectangle (keyed by the contribution's resolution,
   subband name and ``x0``/``y0``) into zero-filled subband
   grids. Code-blocks never contributed (empty packets, truncated
   quality layers) stay zero, which is what T.800 prescribes.
3. ``reconstruct_tile`` dequantizes every subband (Annex E),
   runs the inverse 5/3 (reversible, exact integers) or 9/7
   (irreversible, float) wavelet synthesis (Annex F), undoes the
   RCT/ICT multiple-component transform when COD states it
   (Annex G) and restores the DC level shift, clamping to the
   component's sample range.
4. ``assemble_image`` places the reconstructed tiles into one
   plane per component, at that component's own sampling
   resolution. Upsampling a subsampled component to the reference
   grid is deliberately not done here: which colour space the
   planes mean (and whether alpha is present) is the PDF layer's
   decision, taken from the image dictionary and the JP2 colour
   box, not from the codestream.

``jpeg2000_decode`` wires this stage to tier-1 and to the PDF
reader's ``JPXDecode`` branch: it places each decoded code-block
(halving tier-1's doubled midpoint, exactly for 5/3 and as a
float midpoint for 9/7), calls ``reconstruct_tile`` per tile and
normalizes the planes to 8 bits. Nothing in this module knows
about PDF dictionaries.

The input is hostile even at this stage: coefficient magnitudes,
grid sizes, decomposition levels and tile/component indices are
capped and checked before allocation, shapes that contradict the
geometry are refused by name, a code-block placed twice or
outside its subband is refused, and non-finite floats never
reach the synthesis. Reconstructed samples are clamped to the
stated sample range rather than wrapped, so forged coefficients
produce a wrong picture, not an out-of-range one.

Pure Python, linear in the sample count per level: a
256x256 component synthesizes in well under a second, a
full scanned page (several megapixels, three components)
takes seconds. The caps above bound the worst case; a caller
with a tighter budget should check ``component_plane_size``
before reconstructing.

Forward transforms (``dwt_1d_*``, ``dwt_2d``, ``forward_rct``,
``forward_ict``, ``quantize_coefficients``) are included as the
exact counterparts of the inverse stages. The decoder never
calls them; they exist so the round trip can be tested and so a
future encoder slice starts from verified code.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from .jpeg2000 import (
    MAX_DECOMPOSITION_LEVELS,
    CodestreamHeader,
    Jpeg2000Error,
    Quantization,
)

# Bounds, aligned with the PDF reader's image caps
# (pdf_text.MAX_IMAGE_PIXELS / MAX_IMAGE_DIMENSION) so a picture
# this module reconstructs is one the reader would have listed.
MAX_SAMPLES = 16_000_000  # per component plane / tile-component
MAX_DIMENSION = 20_000
# Tier-1 can state at most guard bits + exponent bit-planes
# (<= 7 + 31), so a coefficient beyond 2**48 cannot come from a
# codestream this package accepted; refuse it instead of letting
# Python big-int arithmetic grow without bound in the lifting.
MAX_COEFFICIENT = 1 << 48

SUBBAND_NAMES = ("LL", "HL", "LH", "HH")
_DETAIL_NAMES = ("HL", "LH", "HH")
# Annex E table E.1: log2 of the subband's nominal dynamic-range
# gain. LL keeps the sample range, HL/LH double it, HH quadruples
# it, for both wavelets under their Annex F normalizations.
_SUBBAND_GAIN = {"LL": 0, "HL": 1, "LH": 1, "HH": 2}

# Annex F table F.4 lifting parameters for the irreversible 9/7
# filter. Forward analysis divides the low band by K and
# multiplies the high band by K (low-pass DC gain 1, high-pass
# Nyquist gain 2); synthesis undoes that first.
_ALPHA = -1.586134342059924
_BETA = -0.052980118572961
_GAMMA = 0.882911075530934
_DELTA = 0.443506852043971
_K = 1.230174104914001


class WaveletError(Jpeg2000Error):
    """Coefficients or geometry contradict the codestream header,
    or use a reconstruction this module refuses by name."""


def _ceil_div(value: int, divisor: int) -> int:
    return -(-value // divisor)


def _check_levels(levels: int) -> None:
    if not isinstance(levels, int) or isinstance(levels, bool) \
            or levels < 0 or levels > MAX_DECOMPOSITION_LEVELS:
        raise WaveletError(
            f"JPEG 2000 decomposition levels {levels!r} are outside "
            f"0..{MAX_DECOMPOSITION_LEVELS}")


def _check_wavelet(wavelet: str) -> None:
    if wavelet not in ("5/3", "9/7"):
        raise WaveletError(
            f"JPEG 2000 wavelet {wavelet!r} is not \"5/3\" or \"9/7\"")


def _check_value(value, *, what: str) -> None:
    kind = type(value)
    if kind is int:
        if value > MAX_COEFFICIENT or value < -MAX_COEFFICIENT:
            raise WaveletError(
                f"{what} holds a coefficient beyond the "
                "2**48 magnitude bound")
    elif kind is float:
        if not math.isfinite(value) or abs(value) > MAX_COEFFICIENT:
            raise WaveletError(
                f"{what} holds a non-finite or oversized coefficient")
    else:
        raise WaveletError(f"{what} holds a non-numeric coefficient")


def _check_grid(grid, *, what: str) -> tuple[int, int]:
    """Validate a rectangular grid of bounded numbers; return
    (width, height). Empty grids are (0, 0) or (0, rows)."""
    if not isinstance(grid, (list, tuple)):
        raise WaveletError(f"{what} is not a grid of rows")
    height = len(grid)
    width = None
    for row in grid:
        if not isinstance(row, (list, tuple)):
            raise WaveletError(f"{what} has a row that is not a sequence")
        if width is None:
            width = len(row)
        elif len(row) != width:
            raise WaveletError(f"{what} is not rectangular")
        for value in row:
            kind = type(value)
            if kind is int:
                if value > MAX_COEFFICIENT or value < -MAX_COEFFICIENT:
                    raise WaveletError(
                        f"{what} holds a coefficient beyond the "
                        "2**48 magnitude bound")
            elif kind is float:
                if not math.isfinite(value) \
                        or abs(value) > MAX_COEFFICIENT:
                    raise WaveletError(
                        f"{what} holds a non-finite or oversized "
                        "coefficient")
            else:
                raise WaveletError(
                    f"{what} holds a non-numeric coefficient")
    return (width or 0, height)


def _check_sample_count(width: int, height: int, *, what: str) -> None:
    if width < 0 or height < 0 or width > MAX_DIMENSION \
            or height > MAX_DIMENSION \
            or width * height > MAX_SAMPLES:
        raise WaveletError(
            f"{what} is {width}x{height}, beyond the "
            f"{MAX_DIMENSION}-per-side / {MAX_SAMPLES}-sample bound")


# ------------------------------------------------------------------
# Subband bookkeeping (Annex B/F naming, Annex E quantization)
# ------------------------------------------------------------------

def subband_gain(name: str) -> int:
    """Annex E table E.1 gain of a subband: LL 0, HL/LH 1, HH 2."""
    try:
        return _SUBBAND_GAIN[name]
    except KeyError:
        raise WaveletError(f"unknown JPEG 2000 subband {name!r}") \
            from None


def subband_order(levels: int) -> tuple[tuple[int, str], ...]:
    """Every subband as (decomposition level nb, name), in QCD/QCC
    table order: the LL band at nb == levels first, then HL, LH,
    HH from the deepest level (nb == levels) to the finest
    (nb == 1). With no decomposition the single band is (0, LL).
    """
    _check_levels(levels)
    order = [(levels, "LL")]
    for nb in range(levels, 0, -1):
        order.extend((nb, name) for name in _DETAIL_NAMES)
    return tuple(order)


def subband_index(levels: int, nb: int, name: str) -> int:
    """Position of one subband in the QCD/QCC table."""
    order = subband_order(levels)
    try:
        return order.index((nb, name))
    except ValueError:
        raise WaveletError(
            f"JPEG 2000 subband {name!r} at level {nb} does not "
            f"exist with {levels} decomposition levels") from None


def resolution_subband(levels: int, resolution: int,
                       name: str) -> tuple[int, str]:
    """Map a tier-2 (resolution, subband name) pair to the
    (nb, name) key used here. Resolution 0 is the LL band;
    resolution r >= 1 carries the detail bands of level
    nb = levels - r + 1."""
    _check_levels(levels)
    if resolution == 0:
        if name != "LL":
            raise WaveletError(
                "JPEG 2000 resolution 0 carries only the LL subband, "
                f"not {name!r}")
        return (levels, "LL")
    if not 1 <= resolution <= levels:
        raise WaveletError(
            f"JPEG 2000 resolution {resolution} is outside "
            f"0..{levels} for this component")
    if name not in _DETAIL_NAMES:
        raise WaveletError(
            f"JPEG 2000 resolution {resolution} carries HL/LH/HH, "
            f"not {name!r}")
    return (levels - resolution + 1, name)


def _exponent_mantissa(quantization: Quantization, levels: int,
                       nb: int, name: str) -> tuple[int, int]:
    """The (exponent, mantissa) Annex E assigns one subband,
    deriving them from the LL entry for scalar-derived (style 1)
    quantization: epsilon_b = epsilon_0 - levels + nb (E-5),
    mantissa unchanged."""
    index = subband_index(levels, nb, name)
    if quantization.style == 1:
        if len(quantization.subbands) != 1:
            raise WaveletError(
                "JPEG 2000 derived quantization must state exactly "
                "one (exponent, mantissa) pair")
        exponent, mantissa = quantization.subbands[0]
        return (exponent - levels + nb, mantissa)
    if quantization.style in (0, 2):
        if len(quantization.subbands) != 3 * levels + 1:
            raise WaveletError(
                "JPEG 2000 quantization table does not match the "
                "decomposition levels")
        return quantization.subbands[index]
    raise WaveletError(
        f"JPEG 2000 quantization style {quantization.style} is "
        "not defined")


def max_bitplanes(quantization: Quantization, levels: int, nb: int,
                  name: str) -> int:
    """M_b = G + epsilon_b - 1 (E-2): the number of bit-planes
    tier-1 codes for this subband, which is also the ROI-shift
    threshold. The tier-1 stage needs this per code-block."""
    exponent, _ = _exponent_mantissa(quantization, levels, nb, name)
    return quantization.guard_bits + exponent - 1


def dynamic_range_bits(bit_depth: int, name: str, *,
                       rct_chroma: bool = False) -> int:
    """R_b, the nominal dynamic range of a subband in bits: the
    component bit depth plus the subband gain. Under the
    reversible component transform the two chroma components
    carry one extra bit of range (U/V span twice the sample
    range), so callers pass ``rct_chroma`` for components 1 and 2
    of an RCT picture."""
    if not 1 <= bit_depth <= 38:
        raise WaveletError(
            f"JPEG 2000 component bit depth {bit_depth} is outside "
            "1..38")
    return bit_depth + subband_gain(name) + (1 if rct_chroma else 0)


def quantization_step(quantization: Quantization, levels: int,
                      nb: int, name: str, bit_depth: int, *,
                      rct_chroma: bool = False) -> float:
    """Delta_b = 2**(R_b - epsilon_b) * (1 + mu_b / 2048) (E-3).
    Style 0 (no quantization, reversible path) has step exactly
    1: its exponents state bit-plane counts, not a step size."""
    if quantization.style == 0:
        dynamic_range_bits(bit_depth, name, rct_chroma=rct_chroma)
        return 1.0
    exponent, mantissa = _exponent_mantissa(
        quantization, levels, nb, name)
    range_bits = dynamic_range_bits(
        bit_depth, name, rct_chroma=rct_chroma)
    return math.ldexp(1.0 + mantissa / 2048.0, range_bits - exponent)


def _roi_unshift(value, roi_shift: int, threshold: int):
    """Annex E region-of-interest undo: coefficients whose
    magnitude reached 2**M_b were shifted up by the RGN maxshift
    at encode time and are shifted back; the rest were never
    shifted. ``threshold`` is M_b for the subband."""
    if roi_shift <= 0 or abs(value) < (1 << threshold):
        return value
    if isinstance(value, int):
        # Truncation toward zero, matching the arithmetic shift
        # reference decoders apply to the magnitude.
        magnitude = abs(value) >> roi_shift
        return magnitude if value >= 0 else -magnitude
    return value / (1 << roi_shift)


def dequantize_coefficients(grid, step: float, *,
                            reversible: bool = False,
                            roi_shift: int = 0,
                            bitplanes: int | None = None,
                            reconstruction_offset: float = 0.0):
    """One subband of quantized indices to transform coefficients.

    Reversible (5/3, style 0): the indices are the coefficients,
    returned as exact integers. Irreversible: each index q maps
    to sign(q) * (|q| + r) * Delta (E-6). ``r`` defaults to 0,
    which is right for midpoint values a tier-1 stage already
    centred (``jpeg2000_decode`` places those); a caller holding
    bare quantized indices may pass up to (but not including) 1
    to centre the dead zone itself. The ROI maxshift is undone
    first when ``roi_shift`` and the subband's ``bitplanes``
    (M_b) are given.
    """
    _check_grid(grid, what="quantized subband")
    if not math.isfinite(step) or step <= 0:
        raise WaveletError(
            f"JPEG 2000 quantization step {step!r} is not positive")
    if roi_shift < 0 or roi_shift > 255:
        raise WaveletError(
            f"JPEG 2000 ROI shift {roi_shift} is outside 0..255")
    if roi_shift and bitplanes is None:
        raise WaveletError(
            "JPEG 2000 ROI unshift needs the subband bit-plane "
            "count M_b")
    if not 0.0 <= reconstruction_offset < 1.0:
        raise WaveletError(
            "JPEG 2000 reconstruction offset is outside [0, 1)")
    result = []
    for row in grid:
        out_row = []
        for value in row:
            if roi_shift:
                value = _roi_unshift(value, roi_shift, bitplanes)
            if reversible:
                if not isinstance(value, int):
                    raise WaveletError(
                        "reversible JPEG 2000 coefficients must be "
                        "integers")
                out_row.append(value)
            elif value == 0:
                out_row.append(0.0)
            else:
                magnitude = abs(value) + reconstruction_offset
                out_row.append(
                    math.copysign(magnitude * step, value))
        result.append(out_row)
    return result


def quantize_coefficients(grid, step: float):
    """Forward counterpart of ``dequantize_coefficients``: the
    dead-zone quantizer q = sign(y) * floor(|y| / Delta)."""
    _check_grid(grid, what="transform subband")
    if not math.isfinite(step) or step <= 0:
        raise WaveletError(
            f"JPEG 2000 quantization step {step!r} is not positive")
    return [[0 if value == 0 else
             int(math.copysign(math.floor(abs(value) / step), value))
             for value in row] for row in grid]


# ------------------------------------------------------------------
# One-dimensional lifting (Annex F)
# ------------------------------------------------------------------

def _reflect(index: int, count: int) -> int:
    """Whole-sample symmetric extension: mirror about the end
    samples, repeated as often as needed (F.3.6). Reflection
    preserves position parity, which is what lets the lifting
    steps read neighbours outside the signal through it."""
    period = 2 * count - 2
    index %= period
    return index if index < count else period - index


def _interleave(low, high, x0: int) -> list:
    count = len(low) + len(high)
    signal = [0] * count
    low_at = 0 if x0 % 2 == 0 else 1
    signal[low_at::2] = low
    signal[1 - low_at::2] = high
    return signal


def _split(signal, x0: int) -> tuple[list, list]:
    low_at = 0 if x0 % 2 == 0 else 1
    return signal[low_at::2], signal[1 - low_at::2]


def _check_bands(low, high, x0: int, *, what: str) -> int:
    for band, name in ((low, "low"), (high, "high")):
        if not isinstance(band, (list, tuple)):
            raise WaveletError(f"{what} {name} band is not a sequence")
        for value in band:
            _check_value(value, what=f"{what} {name} band")
    count = len(low) + len(high)
    if count == 0:
        raise WaveletError(f"{what} has no samples to synthesize")
    if count > MAX_DIMENSION:
        raise WaveletError(
            f"{what} length {count} is beyond the "
            f"{MAX_DIMENSION} bound")
    expected_low = _ceil_div(x0 + count, 2) - _ceil_div(x0, 2)
    if len(low) != expected_low:
        raise WaveletError(
            f"{what} low/high counts {len(low)}/{len(high)} do not "
            f"match a signal starting at coordinate {x0}")
    return count


def _check_signal(signal, *, what: str) -> None:
    if not isinstance(signal, (list, tuple)) or not signal:
        raise WaveletError(f"{what} has no samples to transform")
    if len(signal) > MAX_DIMENSION:
        raise WaveletError(
            f"{what} length {len(signal)} is beyond the "
            f"{MAX_DIMENSION} bound")
    for value in signal:
        _check_value(value, what=what)


# The kernels below assume their inputs were already validated
# (the public 1D wrappers check, the 2D stage checks whole grids
# once). Each lifting step runs over a copy padded with two
# reflected samples per side; the padding is refreshed between
# steps because reflection sources are themselves updated.

def _padded(signal: list) -> list:
    count = len(signal)
    return [signal[_reflect(-2, count)], signal[_reflect(-1, count)],
            *signal,
            signal[_reflect(count, count)],
            signal[_reflect(count + 1, count)]]


def _refresh(work: list, count: int) -> None:
    work[0] = work[2 + _reflect(-2, count)]
    work[1] = work[2 + _reflect(-1, count)]
    work[count + 2] = work[2 + _reflect(count, count)]
    work[count + 3] = work[2 + _reflect(count + 1, count)]


def _idwt_53_kernel(low, high, x0: int) -> list:
    count = len(low) + len(high)
    signal = _interleave(low, high, x0)
    if count == 1:
        if x0 % 2:
            value = signal[0]
            signal[0] = abs(value) // 2 if value >= 0 \
                else -(abs(value) // 2)
        return signal
    work = _padded(signal)
    # Undo the update step on even positions, then the predict
    # step on odd positions. Work index = signal index + 2.
    first = 2 if x0 % 2 == 0 else 3
    for index in range(first, count + 2, 2):
        work[index] -= (work[index - 1] + work[index + 1] + 2) // 4
    _refresh(work, count)
    for index in range(5 - first, count + 2, 2):
        work[index] += (work[index - 1] + work[index + 1]) // 2
    return work[2:count + 2]


def _dwt_53_kernel(signal, x0: int) -> tuple[list, list]:
    count = len(signal)
    if count == 1:
        work = list(signal)
        if x0 % 2:
            work[0] *= 2
        return _split(work, x0)
    work = _padded(list(signal))
    first_odd = 3 if x0 % 2 == 0 else 2
    for index in range(first_odd, count + 2, 2):
        work[index] -= (work[index - 1] + work[index + 1]) // 2
    _refresh(work, count)
    for index in range(5 - first_odd, count + 2, 2):
        work[index] += (work[index - 1] + work[index + 1] + 2) // 4
    return _split(work[2:count + 2], x0)


def _idwt_97_kernel(low, high, x0: int) -> list:
    count = len(low) + len(high)
    signal = [float(value) for value in _interleave(low, high, x0)]
    if count == 1:
        if x0 % 2:
            signal[0] /= 2.0
        return signal
    for index in range(count):
        if (x0 + index) % 2 == 0:
            signal[index] *= _K
        else:
            signal[index] /= _K
    work = _padded(signal)
    first_even = 2 if x0 % 2 == 0 else 3
    for coefficient, first in ((_DELTA, first_even),
                               (_GAMMA, 5 - first_even),
                               (_BETA, first_even),
                               (_ALPHA, 5 - first_even)):
        for index in range(first, count + 2, 2):
            work[index] -= coefficient * (
                work[index - 1] + work[index + 1])
        _refresh(work, count)
    return work[2:count + 2]


def _dwt_97_kernel(signal, x0: int) -> tuple[list, list]:
    count = len(signal)
    work_signal = [float(value) for value in signal]
    if count == 1:
        if x0 % 2:
            work_signal[0] *= 2.0
        return _split(work_signal, x0)
    work = _padded(work_signal)
    first_odd = 3 if x0 % 2 == 0 else 2
    for coefficient, first in ((_ALPHA, first_odd),
                               (_BETA, 5 - first_odd),
                               (_GAMMA, first_odd),
                               (_DELTA, 5 - first_odd)):
        for index in range(first, count + 2, 2):
            work[index] += coefficient * (
                work[index - 1] + work[index + 1])
        _refresh(work, count)
    result = work[2:count + 2]
    for index in range(count):
        if (x0 + index) % 2 == 0:
            result[index] /= _K
        else:
            result[index] *= _K
    return _split(result, x0)


def idwt_1d_53(low, high, x0: int = 0) -> list[int]:
    """Inverse reversible 5/3 synthesis of one signal whose first
    sample sits at absolute coordinate ``x0`` (even coordinates
    are low-pass, odd are high-pass). Exact integer arithmetic:
    undo the update step on even positions, then the predict
    step on odd positions, reading neighbours through whole-
    sample symmetric extension. A single sample passes through
    unchanged at an even coordinate and is halved at an odd one,
    the Annex F single-sample case (forward analysis doubles
    it)."""
    _check_bands(low, high, x0, what="5/3 synthesis")
    for band in (low, high):
        for value in band:
            if type(value) is not int:
                raise WaveletError(
                    "5/3 coefficients must be integers, got "
                    f"{value!r}")
    return _idwt_53_kernel(list(low), list(high), x0)


def dwt_1d_53(signal, x0: int = 0) -> tuple[list[int], list[int]]:
    """Forward reversible 5/3 analysis; exact inverse of
    ``idwt_1d_53``. Returns (low, high)."""
    _check_signal(signal, what="5/3 analysis")
    for value in signal:
        if type(value) is not int:
            raise WaveletError(
                f"5/3 samples must be integers, got {value!r}")
    return _dwt_53_kernel(list(signal), x0)


def idwt_1d_97(low, high, x0: int = 0) -> list[float]:
    """Inverse irreversible 9/7 synthesis, float arithmetic.
    Undoes the K scaling (low multiplied by K, high divided),
    then the four lifting steps in reverse order (delta, gamma,
    beta, alpha), neighbours through whole-sample symmetric
    extension. The single-sample case matches the 5/3 rule."""
    _check_bands(low, high, x0, what="9/7 synthesis")
    return _idwt_97_kernel(list(low), list(high), x0)


def dwt_1d_97(signal, x0: int = 0) -> tuple[list[float], list[float]]:
    """Forward irreversible 9/7 analysis; inverse of
    ``idwt_1d_97`` up to float rounding. Returns (low, high)."""
    _check_signal(signal, what="9/7 analysis")
    return _dwt_97_kernel(list(signal), x0)


# ------------------------------------------------------------------
# Two-dimensional synthesis over a tile-component's subbands
# ------------------------------------------------------------------

def _resolution_bounds(tcx0: int, tcy0: int, tcx1: int, tcy1: int,
                       levels: int, resolution: int
                       ) -> tuple[int, int, int, int]:
    shift = levels - resolution
    return (_ceil_div(tcx0, 1 << shift), _ceil_div(tcy0, 1 << shift),
            _ceil_div(tcx1, 1 << shift), _ceil_div(tcy1, 1 << shift))


def _subband_bounds(tcx0: int, tcy0: int, tcx1: int, tcy1: int,
                    levels: int, nb: int, name: str
                    ) -> tuple[int, int, int, int]:
    """Subband rectangle in subband coordinates (B.12): the
    resolution bounds halved, with the parity offset of the
    detail direction subtracted before halving."""
    if name == "LL":
        return _resolution_bounds(tcx0, tcy0, tcx1, tcy1, levels, 0)
    resolution = levels - nb + 1
    rx0, ry0, rx1, ry1 = _resolution_bounds(
        tcx0, tcy0, tcx1, tcy1, levels, resolution)
    x_bit = 1 if name in ("HL", "HH") else 0
    y_bit = 1 if name in ("LH", "HH") else 0
    return (_ceil_div(rx0 - x_bit, 2), _ceil_div(ry0 - y_bit, 2),
            _ceil_div(rx1 - x_bit, 2), _ceil_div(ry1 - y_bit, 2))


@dataclass(frozen=True)
class SubbandGeometry:
    """One subband's rectangle in subband coordinates: the same
    coordinate space tier-2 code-block rectangles use."""

    nb: int  # decomposition level; LL sits at nb == levels
    name: str  # "LL", "HL", "LH" or "HH"
    x0: int
    y0: int
    x1: int
    y1: int

    @property
    def width(self) -> int:
        return max(0, self.x1 - self.x0)

    @property
    def height(self) -> int:
        return max(0, self.y1 - self.y0)


@dataclass(frozen=True)
class TileComponentGeometry:
    """Bounds and subbands of one tile-component. ``x0``/``y0``
    are the tile-component origin in component coordinates
    (reference-grid tile bounds divided by the sampling step,
    rounded up), which fixes the parity every synthesis level
    starts from."""

    tile_index: int
    component: int
    x0: int
    y0: int
    x1: int
    y1: int
    levels: int
    wavelet: str
    subbands: tuple[SubbandGeometry, ...]

    @property
    def width(self) -> int:
        return max(0, self.x1 - self.x0)

    @property
    def height(self) -> int:
        return max(0, self.y1 - self.y0)

    def subband(self, nb: int, name: str) -> SubbandGeometry:
        for band in self.subbands:
            if band.nb == nb and band.name == name:
                return band
        raise WaveletError(
            f"JPEG 2000 subband {name!r} at level {nb} does not "
            f"exist with {self.levels} decomposition levels")


def tile_component_geometry(header: CodestreamHeader, tile_index: int,
                            component: int) -> TileComponentGeometry:
    """Geometry of one tile-component from a validated header.
    Tile bounds follow B.12 exactly as the tier-2 stage computes
    them, so subband rectangles here and code-block rectangles
    there share one coordinate space."""
    if not 0 <= component < len(header.components):
        raise WaveletError(
            f"JPEG 2000 component {component} is outside "
            f"0..{len(header.components) - 1}")
    if not 0 <= tile_index < header.tile_count:
        raise WaveletError(
            f"JPEG 2000 tile {tile_index} is outside "
            f"0..{header.tile_count - 1}")
    style = header.style_for(component)
    _check_levels(style.decomposition_levels)
    _check_wavelet(style.wavelet)
    comp = header.components[component]
    column = tile_index % header.tiles_across
    row = tile_index // header.tiles_across
    tx0 = max(header.tile_x_offset + column * header.tile_width,
              header.x_offset)
    ty0 = max(header.tile_y_offset + row * header.tile_height,
              header.y_offset)
    tx1 = min(header.tile_x_offset + (column + 1) * header.tile_width,
              header.x_offset + header.width)
    ty1 = min(header.tile_y_offset + (row + 1) * header.tile_height,
              header.y_offset + header.height)
    tcx0, tcx1 = _ceil_div(tx0, comp.x_step), _ceil_div(tx1, comp.x_step)
    tcy0, tcy1 = _ceil_div(ty0, comp.y_step), _ceil_div(ty1, comp.y_step)
    _check_sample_count(tcx1 - tcx0, tcy1 - tcy0,
                        what="JPEG 2000 tile-component")
    subbands = tuple(
        SubbandGeometry(nb, name, *_subband_bounds(
            tcx0, tcy0, tcx1, tcy1, style.decomposition_levels,
            nb, name))
        for nb, name in subband_order(style.decomposition_levels))
    return TileComponentGeometry(
        tile_index=tile_index, component=component,
        x0=tcx0, y0=tcy0, x1=tcx1, y1=tcy1,
        levels=style.decomposition_levels, wavelet=style.wavelet,
        subbands=subbands)


def _synthesize_level(ll, hl, lh, hh, rx0: int, ry0: int,
                      width: int, height: int, wavelet: str):
    """One 2D synthesis level: horizontal 1D synthesis on the
    (LL, HL) and (LH, HH) row pairs, then vertical synthesis on
    the resulting columns (the reverse of analysis order).
    Inputs were validated by ``idwt_2d``, so the unchecked
    kernels run here."""
    synthesize = _idwt_53_kernel if wavelet == "5/3" \
        else _idwt_97_kernel
    if height == 0:
        return []
    if width == 0:
        return [[] for _ in range(height)]
    # LL/HL share a height and LH/HH share one, by geometry; a
    # band can still be empty in width (one-sample resolution at
    # an odd origin), which the kernels handle from the partner.
    low_rows = [synthesize(ll_row, hl_row, rx0)
                for ll_row, hl_row in zip(ll, hl)]
    high_rows = [synthesize(lh_row, hh_row, rx0)
                 for lh_row, hh_row in zip(lh, hh)]
    low_columns = list(zip(*low_rows)) if low_rows else [()] * width
    high_columns = list(zip(*high_rows)) if high_rows else [()] * width
    columns = [synthesize(list(low), list(high), ry0)
               for low, high in zip(low_columns, high_columns)]
    return [list(row) for row in zip(*columns)]


def idwt_2d(subbands: dict, levels: int, x0: int, y0: int,
            width: int, height: int, wavelet: str):
    """Full inverse 2D wavelet synthesis of one tile-component.

    ``subbands`` maps (nb, name) to coefficient grids already
    dequantized (integers for 5/3, floats for 9/7), each exactly
    the size ``_subband_bounds`` prescribes for a tile-component
    of ``width`` x ``height`` samples starting at component
    coordinates (``x0``, ``y0``). Returns the sample grid, still
    DC-shifted and still in transformed-component space: the
    caller undoes the component transform and level shift.
    """
    _check_levels(levels)
    _check_wavelet(wavelet)
    _check_sample_count(width, height, what="JPEG 2000 tile-component")
    if width == 0 or height == 0:
        raise WaveletError(
            "JPEG 2000 tile-component has no samples to synthesize")
    expected = {}
    for nb, name in subband_order(levels):
        bx0, by0, bx1, by1 = _subband_bounds(
            x0, y0, x0 + width, y0 + height, levels, nb, name)
        expected[(nb, name)] = (max(0, bx1 - bx0), max(0, by1 - by0))
    for key in subbands:
        if key not in expected:
            raise WaveletError(
                f"unexpected JPEG 2000 subband {key!r} for "
                f"{levels} decomposition levels")
    grids = {}
    for key, (band_width, band_height) in expected.items():
        grid = subbands.get(key)
        if grid is None:
            raise WaveletError(
                f"missing JPEG 2000 subband {key[1]} at level "
                f"{key[0]}")
        got_width, got_height = _check_grid(
            grid, what=f"JPEG 2000 subband {key[1]} level {key[0]}")
        # An empty band may be stated as [] whatever its height
        # would be; anything else must match exactly.
        if band_width == 0 or band_height == 0:
            if got_width and got_height:
                raise WaveletError(
                    f"JPEG 2000 subband {key[1]} at level {key[0]} "
                    f"is {got_width}x{got_height}, geometry says "
                    f"{band_width}x{band_height}")
            grids[key] = [[] for _ in range(band_height)]
        elif (got_width, got_height) != (band_width, band_height):
            raise WaveletError(
                f"JPEG 2000 subband {key[1]} at level {key[0]} is "
                f"{got_width}x{got_height}, geometry says "
                f"{band_width}x{band_height}")
        else:
            grids[key] = [list(row) for row in grid]
    current = grids[(levels, "LL")]
    for nb in range(levels, 0, -1):
        resolution = levels - nb + 1
        rx0, ry0, rx1, ry1 = _resolution_bounds(
            x0, y0, x0 + width, y0 + height, levels, resolution)
        current = _synthesize_level(
            current, grids[(nb, "HL")], grids[(nb, "LH")],
            grids[(nb, "HH")], rx0, ry0, rx1 - rx0, ry1 - ry0,
            wavelet)
    return current


def dwt_2d(grid, levels: int, x0: int = 0, y0: int = 0,
           wavelet: str = "5/3") -> dict:
    """Forward 2D analysis; inverse of ``idwt_2d`` (exact for
    5/3). Vertical 1D analysis first, then horizontal, per
    Annex F. Returns the (nb, name) -> grid mapping."""
    _check_levels(levels)
    _check_wavelet(wavelet)
    width, height = _check_grid(grid, what="JPEG 2000 tile-component")
    _check_sample_count(width, height, what="JPEG 2000 tile-component")
    if width == 0 or height == 0:
        raise WaveletError(
            "JPEG 2000 tile-component has no samples to transform")
    analyze = _dwt_53_kernel if wavelet == "5/3" \
        else _dwt_97_kernel
    result = {}
    current = [list(row) for row in grid]
    cur_x0, cur_y0, cur_w, cur_h = x0, y0, width, height
    for nb in range(1, levels + 1):
        # Vertical analysis on each column, then horizontal on
        # each resulting row.
        split_columns = [analyze(list(column), cur_y0)
                         for column in zip(*current)] if cur_h else []
        low_rows = [list(row) for row in zip(
            *(low for low, _ in split_columns))] \
            if split_columns and split_columns[0][0] else \
            [[] for _ in range(len(split_columns[0][0]))] \
            if split_columns else []
        high_rows = [list(row) for row in zip(
            *(high for _, high in split_columns))] \
            if split_columns and split_columns[0][1] else \
            [[] for _ in range(len(split_columns[0][1]))] \
            if split_columns else []
        bands = {}
        for band_name, rows in (("LL", low_rows), ("LH", high_rows)):
            left, right = [], []
            for row in rows:
                low, high = analyze(row, cur_x0)
                left.append(low)
                right.append(high)
            bands[band_name] = left
            bands["HL" if band_name == "LL" else "HH"] = right
        for name in _DETAIL_NAMES:
            result[(nb, name)] = bands[name]
        current = bands["LL"]
        cur_x0 = _ceil_div(cur_x0, 2)
        cur_y0 = _ceil_div(cur_y0, 2)
        cur_w = len(current[0]) if current else 0
        cur_h = len(current)
        if cur_w == 0 or cur_h == 0:
            # Deeper levels would decompose an empty LL band;
            # their detail bands are empty by geometry.
            for deeper in range(nb + 1, levels + 1):
                for name in _DETAIL_NAMES:
                    result[(deeper, name)] = []
            break
    result[(levels, "LL")] = current
    return result


# ------------------------------------------------------------------
# Coefficient assembly: the tier-1 hand-off
# ------------------------------------------------------------------

@dataclass
class TileComponentCoefficients:
    """Quantized coefficients of one tile-component, assembled
    code-block by code-block from tier-1 output.

    ``place_block`` takes exactly what a tier-2
    ``CodeBlockContribution`` states (resolution, subband name,
    rectangle origin in subband coordinates) plus the tier-1
    coefficient grid for that rectangle. Blocks never placed
    remain zero. Placing the same sample twice, or a rectangle
    reaching outside its subband, is refused by name: both mean
    the packet walk and tier-1 disagree about the geometry.
    """

    geometry: TileComponentGeometry
    _grids: dict = field(default_factory=dict, repr=False)
    _filled: dict = field(default_factory=dict, repr=False)

    def __post_init__(self):
        for band in self.geometry.subbands:
            self._grids[(band.nb, band.name)] = [
                [0] * band.width for _ in range(band.height)]
            self._filled[(band.nb, band.name)] = [
                bytearray(band.width) for _ in range(band.height)]

    def place_block(self, resolution: int, subband: str,
                    x0: int, y0: int, grid) -> None:
        nb, name = resolution_subband(
            self.geometry.levels, resolution, subband)
        band = self.geometry.subband(nb, name)
        width, height = _check_grid(
            grid, what=f"JPEG 2000 code-block in {name} level {nb}")
        if width == 0 or height == 0:
            raise WaveletError(
                f"JPEG 2000 code-block in {name} at level {nb} "
                "is empty")
        if x0 < band.x0 or y0 < band.y0 \
                or x0 + width > band.x1 or y0 + height > band.y1:
            raise WaveletError(
                f"JPEG 2000 code-block rectangle ({x0}, {y0}) "
                f"{width}x{height} reaches outside subband {name} "
                f"at level {nb} ({band.x0}, {band.y0})-"
                f"({band.x1}, {band.y1})")
        target = self._grids[(nb, name)]
        filled = self._filled[(nb, name)]
        for dy in range(height):
            filled_row = filled[y0 - band.y0 + dy]
            if any(filled_row[x0 - band.x0:x0 - band.x0 + width]):
                raise WaveletError(
                    f"JPEG 2000 code-block rectangle ({x0}, {y0}) "
                    f"in subband {name} at level {nb} overlaps "
                    "coefficients already placed")
        for dy, row in enumerate(grid):
            filled[y0 - band.y0 + dy][x0 - band.x0:
                                      x0 - band.x0 + width] = \
                b"\x01" * width
            target[y0 - band.y0 + dy][x0 - band.x0:
                                      x0 - band.x0 + width] = row

    def grid(self, nb: int, name: str):
        """The assembled quantized grid of one subband (a copy)."""
        band = self.geometry.subband(nb, name)
        return [list(row) for row in self._grids[(band.nb, band.name)]]

    def filled_fraction(self) -> float:
        """Share of coefficients some code-block actually placed;
        the rest are the zeros of empty or truncated packets."""
        total = placed = 0
        for rows in self._filled.values():
            for row in rows:
                total += len(row)
                placed += sum(row)
        return placed / total if total else 1.0


# ------------------------------------------------------------------
# Component transform and DC shift (Annex G)
# ------------------------------------------------------------------

def _check_triple(first, second, third, *, what: str):
    sizes = [_check_grid(grid, what=f"{what} component {index}")
             for index, grid in enumerate((first, second, third))]
    if len(set(sizes)) != 1:
        raise WaveletError(
            f"{what} components have different sizes {sizes}")
    _check_sample_count(sizes[0][0], sizes[0][1], what=what)
    return sizes


def inverse_rct(y_grid, u_grid, v_grid):
    """Inverse reversible component transform (exact integers):
    G = Y - floor((U + V) / 4), R = V + G, B = U + G."""
    _check_triple(y_grid, u_grid, v_grid, what="RCT")
    red, green, blue = [], [], []
    for y_row, u_row, v_row in zip(y_grid, u_grid, v_grid):
        r_row, g_row, b_row = [], [], []
        for y, u, v in zip(y_row, u_row, v_row):
            if not all(isinstance(value, int) for value in (y, u, v)):
                raise WaveletError(
                    "RCT components must be integers")
            g = y - (u + v) // 4
            r_row.append(v + g)
            g_row.append(g)
            b_row.append(u + g)
        red.append(r_row)
        green.append(g_row)
        blue.append(b_row)
    return red, green, blue


def forward_rct(red, green, blue):
    """Forward RCT: Y = floor((R + 2G + B) / 4), U = B - G,
    V = R - G. Exact inverse of ``inverse_rct``."""
    _check_triple(red, green, blue, what="RCT")
    y_grid, u_grid, v_grid = [], [], []
    for r_row, g_row, b_row in zip(red, green, blue):
        y_row, u_row, v_row = [], [], []
        for r, g, b in zip(r_row, g_row, b_row):
            if not all(isinstance(value, int) for value in (r, g, b)):
                raise WaveletError("RCT components must be integers")
            y_row.append((r + 2 * g + b) // 4)
            u_row.append(b - g)
            v_row.append(r - g)
        y_grid.append(y_row)
        u_grid.append(u_row)
        v_grid.append(v_row)
    return y_grid, u_grid, v_grid


def inverse_ict(y_grid, cb_grid, cr_grid):
    """Inverse irreversible component transform (floats):
    R = Y + 1.402 Cr, G = Y - 0.34413 Cb - 0.71414 Cr,
    B = Y + 1.772 Cb. The Annex G constants are rounded, so
    this is not the exact algebraic inverse of ``forward_ict``
    (residuals around 1e-3 of a sample step)."""
    _check_triple(y_grid, cb_grid, cr_grid, what="ICT")
    red, green, blue = [], [], []
    for y_row, cb_row, cr_row in zip(y_grid, cb_grid, cr_grid):
        red.append([y + 1.402 * cr
                    for y, cr in zip(y_row, cr_row)])
        green.append([y - 0.34413 * cb - 0.71414 * cr
                      for y, cb, cr in zip(y_row, cb_row, cr_row)])
        blue.append([y + 1.772 * cb
                     for y, cb in zip(y_row, cb_row)])
    return red, green, blue


def forward_ict(red, green, blue):
    """Forward ICT: Y = 0.299 R + 0.587 G + 0.114 B,
    Cb = (B - Y) / 1.772, Cr = (R - Y) / 1.402."""
    _check_triple(red, green, blue, what="ICT")
    y_grid, cb_grid, cr_grid = [], [], []
    for r_row, g_row, b_row in zip(red, green, blue):
        y_row = [0.299 * r + 0.587 * g + 0.114 * b
                 for r, g, b in zip(r_row, g_row, b_row)]
        y_grid.append(y_row)
        cb_grid.append([(b - y) / 1.772
                        for b, y in zip(b_row, y_row)])
        cr_grid.append([(r - y) / 1.402
                        for r, y in zip(r_row, y_row)])
    return y_grid, cb_grid, cr_grid


def apply_dc_shift(grid, bit_depth: int, signed: bool):
    """Undo the encoder's DC level shift: unsigned samples were
    centred on zero by subtracting 2**(bit_depth - 1), so add it
    back; signed samples were never shifted."""
    if not 1 <= bit_depth <= 38:
        raise WaveletError(
            f"JPEG 2000 component bit depth {bit_depth} is "
            "outside 1..38")
    _check_grid(grid, what="JPEG 2000 component plane")
    if signed:
        return [list(row) for row in grid]
    shift = 1 << (bit_depth - 1)
    return [[value + shift for value in row] for row in grid]


def _clamp_round(grid, bit_depth: int, signed: bool):
    """Round to integers (half away from zero, so 9/7 output is
    deterministic) and clamp to the sample range."""
    if signed:
        low, high = -(1 << (bit_depth - 1)), (1 << (bit_depth - 1)) - 1
    else:
        low, high = 0, (1 << bit_depth) - 1
    result = []
    for row in grid:
        out_row = []
        for value in row:
            if isinstance(value, float):
                if not math.isfinite(value):
                    raise WaveletError(
                        "JPEG 2000 reconstruction produced a "
                        "non-finite sample")
                value = int(math.floor(value + 0.5)) if value >= 0 \
                    else -int(math.floor(-value + 0.5))
            out_row.append(min(high, max(low, value)))
        result.append(out_row)
    return result


# ------------------------------------------------------------------
# Whole-tile and whole-image reconstruction
# ------------------------------------------------------------------

def reconstruct_tile_component(
        coefficients: TileComponentCoefficients,
        quantization: Quantization, bit_depth: int, *,
        rct_chroma: bool = False, roi_shift: int = 0):
    """Dequantize and synthesize one tile-component. The result
    is still DC-shifted and, when the multiple-component
    transform is in use, still in Y/U/V or Y/Cb/Cr space;
    ``reconstruct_tile`` finishes those steps for a whole tile.
    5/3 returns exact integers, 9/7 floats."""
    geometry = coefficients.geometry
    reversible = geometry.wavelet == "5/3"
    if reversible and quantization.style != 0:
        raise WaveletError(
            "JPEG 2000 reversible 5/3 wavelet with scalar "
            "quantization is not a codestream T.800 defines")
    if not reversible and quantization.style == 0:
        raise WaveletError(
            "JPEG 2000 irreversible 9/7 wavelet without "
            "quantization is not a codestream T.800 defines")
    subbands = {}
    for band in geometry.subbands:
        grid = coefficients.grid(band.nb, band.name)
        step = quantization_step(
            quantization, geometry.levels, band.nb, band.name,
            bit_depth, rct_chroma=rct_chroma)
        subbands[(band.nb, band.name)] = dequantize_coefficients(
            grid, step, reversible=reversible, roi_shift=roi_shift,
            bitplanes=max_bitplanes(
                quantization, geometry.levels, band.nb, band.name)
            if roi_shift else None)
    return idwt_2d(subbands, geometry.levels, geometry.x0,
                   geometry.y0, geometry.width, geometry.height,
                   geometry.wavelet)


def reconstruct_tile(header: CodestreamHeader, tile_index: int,
                     coefficients: list) -> list:
    """Reconstruct every component of one tile to clamped integer
    sample grids, in component order: dequantization, inverse
    wavelet, inverse RCT/ICT when COD states the multiple-
    component transform (components 0-2; further components pass
    through untouched), then the DC level shift per component.
    A tile whose components have different sampling steps yields
    grids of different sizes, as the codestream states them."""
    if len(coefficients) != len(header.components):
        raise WaveletError(
            f"JPEG 2000 tile {tile_index} needs "
            f"{len(header.components)} tile-components, got "
            f"{len(coefficients)}")
    style = header.coding_style
    planes = []
    for index, tile_coefficients in enumerate(coefficients):
        geometry = tile_coefficients.geometry
        if geometry != tile_component_geometry(header, tile_index,
                                               index):
            raise WaveletError(
                f"JPEG 2000 coefficients for tile "
                f"{geometry.tile_index} component "
                f"{geometry.component} ({geometry.width}x"
                f"{geometry.height}, {geometry.levels} levels, "
                f"{geometry.wavelet}) do not match this header's "
                f"tile {tile_index} component {index}")
        comp = header.components[index]
        if geometry.width == 0 or geometry.height == 0:
            # A subsampled component can own no sample of a tile
            # (its sampling grid steps over it); the tile then
            # contributes an empty grid for that component.
            planes.append([[] for _ in range(geometry.height)])
            continue
        rct_chroma = bool(style.multiple_component_transform
                          and geometry.wavelet == "5/3"
                          and index in (1, 2))
        planes.append(reconstruct_tile_component(
            tile_coefficients, header.quantization_for(index),
            comp.bit_depth, rct_chroma=rct_chroma,
            roi_shift=header.roi_shifts.get(index, 0)))
    if style.multiple_component_transform:
        if len(planes) < 3:
            raise WaveletError(
                "JPEG 2000 multiple-component transform stated "
                f"with only {len(planes)} components")
        sizes = {(len(grid[0]) if grid else 0, len(grid))
                 for grid in planes[:3]}
        if len(sizes) != 1:
            raise WaveletError(
                "JPEG 2000 multiple-component transform over "
                f"components of different sizes {sorted(sizes)} "
                "(subsampled colour is not transformable)")
        if header.style_for(0).wavelet == "5/3":
            planes[:3] = inverse_rct(*planes[:3])
        else:
            planes[:3] = inverse_ict(*planes[:3])
    result = []
    for index, grid in enumerate(planes):
        comp = header.components[index]
        shifted = apply_dc_shift(grid, comp.bit_depth, comp.signed)
        result.append(_clamp_round(shifted, comp.bit_depth,
                                   comp.signed))
    return result


def component_plane_size(header: CodestreamHeader,
                         component: int) -> tuple[int, int]:
    """(width, height) of one component's plane at its own
    sampling resolution."""
    if not 0 <= component < len(header.components):
        raise WaveletError(
            f"JPEG 2000 component {component} is outside "
            f"0..{len(header.components) - 1}")
    comp = header.components[component]
    width = _ceil_div(header.x_offset + header.width, comp.x_step) \
        - _ceil_div(header.x_offset, comp.x_step)
    height = _ceil_div(header.y_offset + header.height, comp.y_step) \
        - _ceil_div(header.y_offset, comp.y_step)
    return (width, height)


def assemble_image(header: CodestreamHeader, tiles: dict) -> list:
    """Place reconstructed tiles into one integer plane per
    component. ``tiles`` maps tile index to the component grids
    ``reconstruct_tile`` returned for it; every tile must be
    present and every grid exactly its tile-component's size.
    Planes are at each component's sampling resolution (see
    ``component_plane_size``); upsampling and colour-space
    interpretation belong to the caller."""
    if set(tiles) != set(range(header.tile_count)):
        raise WaveletError(
            f"JPEG 2000 image assembly needs tiles "
            f"0..{header.tile_count - 1}, got {sorted(tiles)}")
    planes = []
    origins = []
    for index in range(len(header.components)):
        width, height = component_plane_size(header, index)
        _check_sample_count(width, height,
                            what="JPEG 2000 component plane")
        planes.append([[0] * width for _ in range(height)])
        comp = header.components[index]
        origins.append((_ceil_div(header.x_offset, comp.x_step),
                        _ceil_div(header.y_offset, comp.y_step)))
    for tile_index in range(header.tile_count):
        grids = tiles[tile_index]
        if len(grids) != len(header.components):
            raise WaveletError(
                f"JPEG 2000 tile {tile_index} has {len(grids)} "
                f"components, header states "
                f"{len(header.components)}")
        for index, grid in enumerate(grids):
            geometry = tile_component_geometry(
                header, tile_index, index)
            width, height = _check_grid(
                grid, what=f"JPEG 2000 tile {tile_index} "
                           f"component {index}")
            if (width, height) != (geometry.width, geometry.height):
                raise WaveletError(
                    f"JPEG 2000 tile {tile_index} component {index} "
                    f"is {width}x{height}, geometry says "
                    f"{geometry.width}x{geometry.height}")
            origin_x, origin_y = origins[index]
            plane = planes[index]
            for dy, row in enumerate(grid):
                target = plane[geometry.y0 - origin_y + dy]
                start = geometry.x0 - origin_x
                target[start:start + width] = row
    return planes
