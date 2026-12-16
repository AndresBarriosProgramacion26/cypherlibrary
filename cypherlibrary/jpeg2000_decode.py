"""JPEG 2000 whole-image decoding: codestream in, sample planes out.

This wires the three earlier stages together — ``jpeg2000``
(JP2 unwrap, header and packet parsing), ``jpeg2000_tier1``
(EBCOT coefficients) and ``jpeg2000_wavelet`` (dequantization,
inverse wavelet, RCT/ICT, DC shift) — into the planes a reader
serves: one 8-bit plane per codestream component, row-major, at
that component's own sampling resolution. Which planes mean gray,
RGB, CMYK or alpha is the caller's decision (a PDF image
dictionary outranks the JP2 colour box, and only the caller knows
it); this module reports the colour box, the channel definitions
and the multiple-component transform so the caller can decide
without re-parsing.

Tier-1 coefficients are twice the midpoint reconstruction (see
``jpeg2000_tier1``). Placing them for reconstruction therefore
halves them: exactly, truncating toward zero, for the reversible
5/3 path — a fully decoded coefficient ``2q+1`` becomes the exact
quantized ``q`` and a truncated one its integer midpoint — and as
a float midpoint for the irreversible 9/7 path, which is the
centred reconstruction inverse quantization wants (placing the
bare quantized index instead would bias every coefficient half a
step toward zero). Code-blocks that never contributed stay zero,
as T.800 prescribes for empty or truncated packets.

8-bit normalization follows the PDF reader's sample rules: an
unsigned component deeper than 8 bits keeps its high byte, a
shallower one is scaled so its maximum is 255, and a signed
component is first offset by half its range. A subsampled
component's plane is smaller than the reference grid; upsampling
it is the caller's choice, made with the sampling steps and
image offset reported here.

The input is hostile: byte, dimension, pixel, component, tile,
packet and precinct counts are capped before the work they would
demand is allocated, and everything outside the decoded subset —
position-based progression, POC, packed packet headers,
tile-header overrides, segment-splitting code-block styles, a JP2
palette or component mapping, more than five components (colour
plus alpha), mixed wavelets or sampling steps under the
multiple-component transform — is refused by name rather than
misread. ``inspect_jpeg2000`` runs every header-level check
without decoding packets, so a caller listing an image can refuse
the same subset before promising to serve it; only corrupt packet
data is left to fail at decode time.
"""

from __future__ import annotations

from dataclasses import dataclass

from .jpeg2000 import (
    Component,
    Jpeg2000Error,
    parse_codestream,
    parse_packets,
    unwrap_jp2,
)
from .jpeg2000_tier1 import decode_packets, magnitude_bitplanes
from .jpeg2000_wavelet import (
    TileComponentCoefficients,
    component_plane_size,
    reconstruct_tile,
    tile_component_geometry,
)

# Bounds, aligned with the PDF reader's image caps
# (pdf_text.MAX_IMAGE_BYTES / MAX_IMAGE_DIMENSION /
# MAX_IMAGE_PIXELS) so a picture this module decodes is one the
# reader would have listed. Five components is colour (at most
# CMYK) plus alpha; a multispectral codestream is refused by
# name. The tile/packet/precinct caps bound the packet walk's
# state: a 16-megapixel image in 64x64 tiles is 4096 tiles, and
# precincts of 32x32 over the same image are about 21k states in
# one tile, so these leave generous room while keeping a hostile
# header from demanding unbounded bookkeeping.
MAX_BYTES = 8 * 1024 * 1024
MAX_DIMENSION = 20_000
MAX_PIXELS = 16_000_000
MAX_COMPONENTS = 5
MAX_TILES = 8_192
# One tile's coefficient grids are held at once (freed between
# tiles), at tens of bytes per sample in Python objects: a
# single-tile 16-megapixel codestream of ~100 bytes measured
# ~1 GB RSS decoded, so tile samples (tile area clipped to the
# image, times components) are capped well below the image cap.
# A tiled 16-megapixel image stays legal; a huge single tile is
# refused by name before any grid is allocated.
MAX_TILE_SAMPLES = 2_000_000
MAX_PACKETS = 1_000_000
MAX_PRECINCT_STATES = 65_536
# Tier-1 magnitude bit-planes plus an ROI shift: past 48 the
# coefficient magnitude would leave the wavelet stage's bound.
_MAX_MAGNITUDE_BITPLANES = 48


@dataclass(frozen=True)
class Jpeg2000Info:
    """What a codestream claims, validated, before any packet is
    decoded: geometry, components, colour declaration and channel
    roles."""

    width: int  # reference grid, Xsiz - XOsiz
    height: int
    x_offset: int
    y_offset: int
    components: tuple[Component, ...]
    plane_sizes: tuple[tuple[int, int], ...]  # per component
    colour_method: int | None  # JP2 colr METH, None for raw codestream
    enumerated_colour_space: int | None  # colr EnumCS when METH 1
    # Component indices in colour order (the cdef association
    # order, or codestream order when no cdef states one), and
    # the opacity component when cdef names one.
    colour_components: tuple[int, ...]
    alpha_component: int | None
    alpha_premultiplied: bool
    multiple_component_transform: bool


@dataclass(frozen=True)
class Jpeg2000Image:
    """Decoded planes: ``planes[i]`` is component ``i`` as 8-bit
    row-major samples of ``info.plane_sizes[i]``."""

    info: Jpeg2000Info
    planes: tuple[bytes, ...]


def _ceil_div(value: int, divisor: int) -> int:
    return -(-value // divisor)


def _check_cap(value: int, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) \
            or value <= 0:
        raise Jpeg2000Error(f"JPEG 2000 {name} cap is not positive")
    return value


def _channel_roles(jp2, component_count: int):
    """(colour components in order, alpha component, premultiplied)
    from the JP2 cdef box, refusing definitions this module does
    not serve by name."""
    definitions = jp2.channel_definitions
    if not definitions:
        return tuple(range(component_count)), None, False
    if len(definitions) != component_count:
        raise Jpeg2000Error(
            f"JP2 channel-definition box lists {len(definitions)} "
            f"channels for {component_count} components")
    if sorted(channel for channel, _typ, _asoc in definitions) \
            != list(range(component_count)):
        raise Jpeg2000Error(
            "JP2 channel-definition box does not name every "
            "component exactly once")
    colour = []
    alpha = None
    premultiplied = False
    for channel, typ, association in definitions:
        if typ == 0:
            colour.append((association, channel))
        elif typ in (1, 2):
            if alpha is not None:
                raise Jpeg2000Error(
                    "JPEG 2000 image states more than one opacity "
                    "channel, which is not decoded")
            if association != 0:
                raise Jpeg2000Error(
                    "JPEG 2000 opacity channel is associated with "
                    "one colour channel, not the whole image, "
                    "which is not decoded")
            alpha = channel
            premultiplied = typ == 2
        elif typ == 0xFFFF:
            raise Jpeg2000Error(
                "JPEG 2000 image states an unspecified channel, "
                "which is not decoded")
        else:
            raise Jpeg2000Error(
                f"JP2 channel type {typ} is not defined")
    colour.sort()
    if [association for association, _channel in colour] \
            != list(range(1, len(colour) + 1)):
        raise Jpeg2000Error(
            "JP2 colour channel associations are not 1..n in "
            "order")
    return (tuple(channel for _association, channel in colour),
            alpha, premultiplied)


def _precinct_count(header, tile_bounds, component: int,
                    resolution: int, cache: dict) -> int:
    """Precincts in one tile-component-resolution, counted with
    the B.12 arithmetic the packet walk uses, without building
    the geometry (or its tag trees) for a hostile count. The
    count depends only on the resolution interval's length and
    its alignment in the precinct grid, so ``cache`` shares it
    across the many tiles that repeat a shape."""
    style = header.style_for(component)
    levels = style.decomposition_levels
    if resolution > levels:
        return 0
    comp = header.components[component]
    tx0, ty0, tx1, ty1 = tile_bounds
    tcx0, tcx1 = _ceil_div(tx0, comp.x_step), _ceil_div(tx1, comp.x_step)
    tcy0, tcy1 = _ceil_div(ty0, comp.y_step), _ceil_div(ty1, comp.y_step)
    shift = levels - resolution
    trx0, trx1 = _ceil_div(tcx0, 1 << shift), _ceil_div(tcx1, 1 << shift)
    try0, try1 = _ceil_div(tcy0, 1 << shift), _ceil_div(tcy1, 1 << shift)
    if trx1 <= trx0 or try1 <= try0:
        return 0
    if style.precincts_stated:
        ppx, ppy = style.precinct_sizes[resolution]
    else:
        ppx = ppy = 15
    key = (component, resolution, trx1 - trx0, trx0 % (1 << ppx),
           try1 - try0, try0 % (1 << ppy))
    count = cache.get(key)
    if count is None:
        wide = _ceil_div(trx1, 1 << ppx) - trx0 // (1 << ppx)
        high = _ceil_div(try1, 1 << ppy) - try0 // (1 << ppy)
        count = wide * high
        cache[key] = count
    return count


def _precinct_span_sum(offset: int, size: int, tile_size: int,
                       tile_offset: int, step: int, shift: int,
                       precinct: int) -> int:
    """Precinct columns summed over every tile column (or rows
    over tile rows), exactly, without iterating the tiles: the
    tile intervals partition the resolution range, so the sum
    is the precinct cells the range intersects plus one for
    each distinct tile boundary strictly inside a precinct
    cell. When tiles are no wider than a resolution sample
    every interior resolution coordinate is such a boundary;
    wider tiles are few enough to count directly."""
    divisor = 1 << shift
    res0 = _ceil_div(_ceil_div(offset, step), divisor)
    res1 = _ceil_div(_ceil_div(offset + size, step), divisor)
    if res1 <= res0:
        return 0
    cells = _ceil_div(res1, precinct) - res0 // precinct
    if tile_size <= divisor * step:
        interior = res1 - res0 - 1
        multiples = (res1 - 1) // precinct - res0 // precinct
        return cells + interior - multiples
    tiles = _ceil_div(offset + size - tile_offset, tile_size)
    boundaries = set()
    for index in range(1, tiles):
        at = tile_offset + index * tile_size
        boundary = _ceil_div(_ceil_div(at, step), divisor)
        if res0 < boundary < res1 and boundary % precinct:
            boundaries.add(boundary)
    return cells + len(boundaries)


def _check_packet_bounds(header, component_count: int) -> None:
    """Bound the packet walk before it allocates precinct state:
    packets are layers x precincts, summed over tiles,
    components and resolutions (a tile's precinct count
    factorises into its column and row counts, each summed
    exactly by ``_precinct_span_sum``), and one tile's precinct
    states are held at once, bounded above by the widest
    interval a tile can straddle and counted exactly per tile
    only when that bound straddles the cap."""
    layers = header.coding_style.layers
    total_packets = 0
    states_upper = 0
    for component in range(component_count):
        comp = header.components[component]
        comp_style = header.style_for(component)
        levels = comp_style.decomposition_levels
        for resolution in range(levels + 1):
            shift = levels - resolution
            if comp_style.precincts_stated:
                ppx, ppy = comp_style.precinct_sizes[resolution]
            else:
                ppx = ppy = 15
            wide = _precinct_span_sum(
                header.x_offset, header.width, header.tile_width,
                header.tile_x_offset, comp.x_step, shift, 1 << ppx)
            high = _precinct_span_sum(
                header.y_offset, header.height, header.tile_height,
                header.tile_y_offset, comp.y_step, shift, 1 << ppy)
            total_packets += layers * wide * high
            longest_x = _ceil_div(
                _ceil_div(header.tile_width, comp.x_step), 1 << shift)
            longest_y = _ceil_div(
                _ceil_div(header.tile_height, comp.y_step), 1 << shift)
            states_upper += (
                _ceil_div((1 << ppx) - 1 + longest_x, 1 << ppx)
                * _ceil_div((1 << ppy) - 1 + longest_y, 1 << ppy))
    if total_packets > MAX_PACKETS:
        raise Jpeg2000Error(
            f"JPEG 2000 codestream states {total_packets} packets "
            f"(layers x precincts), more than the {MAX_PACKETS} "
            "this reader decodes")
    if states_upper <= MAX_PRECINCT_STATES:
        return
    cache: dict = {}
    for tile_index in range(header.tile_count):
        column = tile_index % header.tiles_across
        row = tile_index // header.tiles_across
        tile_bounds = (
            max(header.tile_x_offset + column * header.tile_width,
                header.x_offset),
            max(header.tile_y_offset + row * header.tile_height,
                header.y_offset),
            min(header.tile_x_offset
                + (column + 1) * header.tile_width,
                header.x_offset + header.width),
            min(header.tile_y_offset
                + (row + 1) * header.tile_height,
                header.y_offset + header.height))
        precinct_states = 0
        for component in range(component_count):
            levels = header.style_for(component).decomposition_levels
            for resolution in range(levels + 1):
                precinct_states += _precinct_count(
                    header, tile_bounds, component, resolution,
                    cache)
                if precinct_states > MAX_PRECINCT_STATES:
                    raise Jpeg2000Error(
                        f"JPEG 2000 tile {tile_index} states more "
                        f"than {MAX_PRECINCT_STATES} precincts, "
                        "more than this reader decodes")


def _prepare(data, *, max_bytes: int, max_dimension: int,
             max_pixels: int):
    """Unwrap, parse and validate a codestream against every
    header-level bound and named refusal; return (jp2, header,
    info) with the codestream bytes in ``jp2.codestream``."""
    max_bytes = _check_cap(max_bytes, "byte")
    max_dimension = _check_cap(max_dimension, "dimension")
    max_pixels = _check_cap(max_pixels, "pixel")
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise Jpeg2000Error("JPEG 2000 stream is not bytes-like")
    if len(data) > max_bytes:
        raise Jpeg2000Error(
            f"JPEG 2000 stream is {len(data)} bytes, more than "
            f"the {max_bytes} this reader accepts")
    jp2 = unwrap_jp2(bytes(data))
    header = parse_codestream(jp2.codestream)
    if header.width > max_dimension or header.height > max_dimension:
        raise Jpeg2000Error(
            f"JPEG 2000 image is {header.width}x{header.height}, "
            f"beyond the {max_dimension}-per-side bound")
    if header.width * header.height > max_pixels:
        raise Jpeg2000Error(
            f"JPEG 2000 image is {header.width}x{header.height}, "
            f"more than the {max_pixels} pixels this reader accepts")
    component_count = len(header.components)
    if component_count > MAX_COMPONENTS:
        raise Jpeg2000Error(
            f"JPEG 2000 image states {component_count} components, "
            f"more than the {MAX_COMPONENTS} (colour plus alpha) "
            "this reader decodes")
    if jp2.has_palette or jp2.has_component_mapping:
        raise Jpeg2000Error(
            "JP2 palette / component mapping (pclr/cmap) is not "
            "decoded; the components are palette indices, not "
            "colour samples")
    colour_components, alpha, premultiplied = _channel_roles(
        jp2, component_count)
    style = header.coding_style
    if header.packed_packet_headers:
        raise Jpeg2000Error(
            "JPEG 2000 packed packet headers (PPM/PPT) are not "
            "decoded yet")
    if header.progression_overrides:
        raise Jpeg2000Error(
            "JPEG 2000 progression-order changes (POC) are not "
            "decoded yet")
    if header.tile_header_overrides:
        raise Jpeg2000Error(
            "JPEG 2000 tile-header coding-style or quantization "
            "overrides are not decoded yet")
    if style.progression not in (0, 1):
        raise Jpeg2000Error(
            f"JPEG 2000 progression order {style.progression} "
            "(position-based) is not decoded yet; LRCP and RLCP are")
    if header.tile_count > MAX_TILES:
        raise Jpeg2000Error(
            f"JPEG 2000 image states {header.tile_count} tiles, "
            f"more than the {MAX_TILES} this reader decodes")
    tile_samples = (min(header.tile_width, header.width)
                    * min(header.tile_height, header.height)
                    * component_count)
    if tile_samples > MAX_TILE_SAMPLES:
        raise Jpeg2000Error(
            f"JPEG 2000 tile states {tile_samples} samples "
            f"(tile area x components), more than the "
            f"{MAX_TILE_SAMPLES} this reader decodes at once; "
            "the same image in smaller tiles decodes")
    for component in range(component_count):
        comp_style = header.style_for(component)
        if comp_style.code_block_style != 0:
            raise Jpeg2000Error(
                "JPEG 2000 code-block styles that split "
                "contributions into segments (termination/bypass) "
                "are not decoded yet")
        quantization = header.quantization_for(component)
        if comp_style.wavelet == "5/3" and quantization.style != 0:
            raise Jpeg2000Error(
                "JPEG 2000 reversible 5/3 wavelet with scalar "
                "quantization is not a codestream T.800 defines")
        if comp_style.wavelet == "9/7" and quantization.style == 0:
            raise Jpeg2000Error(
                "JPEG 2000 irreversible 9/7 wavelet without "
                "quantization is not a codestream T.800 defines")
        roi_shift = header.roi_shifts.get(component, 0)
        for resolution in range(comp_style.decomposition_levels + 1):
            subbands = ("LL",) if resolution == 0 else ("HL", "LH", "HH")
            for subband in subbands:
                planes = magnitude_bitplanes(
                    header, component, resolution, subband)
                if planes + roi_shift > _MAX_MAGNITUDE_BITPLANES:
                    raise Jpeg2000Error(
                        f"JPEG 2000 component {component} states "
                        f"{planes} magnitude bit-planes plus an ROI "
                        f"shift of {roi_shift}, beyond the "
                        f"{_MAX_MAGNITUDE_BITPLANES} this reader "
                        "decodes")
    if style.multiple_component_transform:
        if component_count < 3:
            raise Jpeg2000Error(
                "JPEG 2000 multiple-component transform stated "
                f"with only {component_count} components")
        wavelets = {header.style_for(c).wavelet for c in range(3)}
        if len(wavelets) != 1:
            raise Jpeg2000Error(
                "JPEG 2000 multiple-component transform over "
                "components with different wavelets is not decoded")
        steps = {(header.components[c].x_step,
                  header.components[c].y_step) for c in range(3)}
        if len(steps) != 1:
            raise Jpeg2000Error(
                "JPEG 2000 multiple-component transform over "
                "subsampled components of different steps is not "
                "decoded")
    _check_packet_bounds(header, component_count)
    info = Jpeg2000Info(
        width=header.width,
        height=header.height,
        x_offset=header.x_offset,
        y_offset=header.y_offset,
        components=tuple(header.components),
        plane_sizes=tuple(
            component_plane_size(header, component)
            for component in range(component_count)),
        colour_method=jp2.colour_method,
        enumerated_colour_space=jp2.enumerated_colour_space,
        colour_components=colour_components,
        alpha_component=alpha,
        alpha_premultiplied=premultiplied,
        multiple_component_transform=style.multiple_component_transform,
    )
    return jp2, header, info


def inspect_jpeg2000(data, *, max_bytes: int = MAX_BYTES,
                     max_dimension: int = MAX_DIMENSION,
                     max_pixels: int = MAX_PIXELS) -> Jpeg2000Info:
    """Validate a JPEG 2000 stream's headers against the decoded
    subset and the caps, without decoding packets. Raises
    :class:`Jpeg2000Error` naming the refusal."""
    return _prepare(data, max_bytes=max_bytes,
                    max_dimension=max_dimension,
                    max_pixels=max_pixels)[2]


def _row_converter(component: Component):
    """Native sample row -> 8-bit bytes, per the normalization in
    the module docstring."""
    depth = component.bit_depth
    if depth == 8 and not component.signed:
        return bytes
    offset = (1 << (depth - 1)) if component.signed else 0
    if depth > 8:
        shift = depth - 8
        return lambda row: bytes(
            (value + offset) >> shift for value in row)
    maximum = (1 << depth) - 1
    half = maximum // 2
    return lambda row: bytes(
        ((value + offset) * 255 + half) // maximum for value in row)


def _placed_grid(block, reversible: bool):
    """Tier-1 doubled-midpoint coefficients as the quantized
    values reconstruction wants (see the module docstring), or
    None for an all-zero block, which placement would only
    rewrite as the zeros already there."""
    if not any(any(row) for row in block.coefficients):
        return None
    if reversible:
        return [[value // 2 if value >= 0 else -((-value) // 2)
                 for value in row] for row in block.coefficients]
    return [[value / 2 for value in row]
            for row in block.coefficients]


def decode_jpeg2000(data, *, max_bytes: int = MAX_BYTES,
                    max_dimension: int = MAX_DIMENSION,
                    max_pixels: int = MAX_PIXELS) -> Jpeg2000Image:
    """Decode a raw JPEG 2000 codestream or JP2 file to 8-bit
    component planes. Raises :class:`Jpeg2000Error` naming the
    refusal for anything outside the subset in the module
    docstring, and for corrupt packet data."""
    jp2, header, info = _prepare(
        data, max_bytes=max_bytes, max_dimension=max_dimension,
        max_pixels=max_pixels)
    codestream = jp2.codestream
    packets = parse_packets(codestream, header)
    packets_by_tile: dict[int, list] = {}
    for packet in packets:
        packets_by_tile.setdefault(packet.tile_index, []).append(packet)
    component_count = len(header.components)
    planes = [bytearray(width * height)
              for width, height in info.plane_sizes]
    origins = [(_ceil_div(header.x_offset, comp.x_step),
                _ceil_div(header.y_offset, comp.y_step))
               for comp in header.components]
    converters = [_row_converter(comp) for comp in header.components]
    for tile_index in range(header.tile_count):
        geometries = [tile_component_geometry(header, tile_index, c)
                      for c in range(component_count)]
        coefficients = [TileComponentCoefficients(geometry)
                        for geometry in geometries]
        tile_samples = sum(geometry.width * geometry.height
                           for geometry in geometries)
        blocks = decode_packets(
            codestream, header,
            packets_by_tile.get(tile_index, []),
            max_coefficients=max(tile_samples, 1))
        for key, block in blocks.items():
            _tile, component, resolution, subband = key[:4]
            reversible = header.style_for(component).wavelet == "5/3"
            grid = _placed_grid(block, reversible)
            if grid is not None:
                coefficients[component].place_block(
                    resolution, subband, block.x0, block.y0, grid)
        grids = reconstruct_tile(header, tile_index, coefficients)
        for component, grid in enumerate(grids):
            geometry = geometries[component]
            if geometry.width == 0 or geometry.height == 0:
                continue
            if len(grid) != geometry.height or any(
                    len(row) != geometry.width for row in grid):
                raise Jpeg2000Error(
                    f"JPEG 2000 tile {tile_index} component "
                    f"{component} reconstructed to the wrong size")
            plane_width = info.plane_sizes[component][0]
            origin_x, origin_y = origins[component]
            plane = planes[component]
            convert = converters[component]
            start_x = geometry.x0 - origin_x
            for dy, row in enumerate(grid):
                at = (geometry.y0 - origin_y + dy) * plane_width \
                    + start_x
                plane[at:at + geometry.width] = convert(row)
    return Jpeg2000Image(
        info=info, planes=tuple(bytes(plane) for plane in planes))
