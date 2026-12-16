"""JPEG 2000 (ITU-T T.800) codestream parsing for PDF images.

A PDF ``JPXDecode`` stream carries either a raw JPEG 2000
codestream or the JP2 file format wrapping one. This module is the
first slice of decoding it: it unwraps the JP2 boxes, parses and
validates the codestream main header (SIZ, COD/COC, QCD/QCC, RGN,
POC and the informational markers) and walks the tile-parts
(SOT … SOD …) so later slices can decode packets against a header
that is already known to be structurally sound and bounded.

Packet headers (the tier-2 stage, ``parse_packets`` below) decode
too, locating every code-block contribution's bytes. Pixel
decoding lives in the sibling modules: ``jpeg2000_tier1`` (EBCOT
tier-1), ``jpeg2000_wavelet`` (dequantization, inverse wavelet,
component transform) and ``jpeg2000_decode``, which wires them
into whole-image planes. A stream this module alone accepts is
well-formed and located, not yet readable as an image.

The input is hostile: every marker segment length is checked
against the stream before it is read, component/tile/tile-part
counts are capped before anything is allocated for them, stated
sizes that contradict each other (a tile offset past the image, a
quantization table too short for the decomposition levels, a
tile-part length running past the end of the codestream) are
refused by name, and unknown markers are refused rather than
skipped blindly — in a codestream an unrecognised marker means the
parse has lost synchronisation, not that a field can be ignored.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# Markers (T.800 table A.2). Delimiting markers carry no segment;
# the rest are followed by a two-byte length that includes itself.
_SOC = 0x4F
_SOT = 0x90
_SOD = 0x93
_EOC = 0xD9
_SIZ = 0x51
_COD = 0x52
_COC = 0x53
_TLM = 0x55
_PLM = 0x57
_PLT = 0x58
_QCD = 0x5C
_QCC = 0x5D
_RGN = 0x5E
_POC = 0x5F
_PPM = 0x60
_PPT = 0x61
_CRG = 0x63
_COM = 0x64
_SOP = 0x91
_EPH = 0x92

_MAIN_HEADER_MARKERS = {
    _COD, _COC, _TLM, _PLM, _QCD, _QCC, _RGN, _POC, _PPM, _CRG, _COM,
}
_TILE_HEADER_MARKERS = {_COD, _COC, _QCD, _QCC, _RGN, _POC, _PPT, _PLT, _COM}

# Bounds. A PDF image has at most a handful of components (gray,
# RGB, CMYK, plus alpha); 256 already leaves room for multispectral
# JP2 files while keeping a hostile SIZ from demanding a table of
# 16,384 entries. Tile and tile-part caps bound the walk the same
# way; the caller's pixel cap bounds the image itself.
MAX_COMPONENTS = 256
MAX_TILES = 1_000_000
MAX_TILE_PARTS = 65_535
MAX_DECOMPOSITION_LEVELS = 32  # T.800 limit


class Jpeg2000Error(ValueError):
    """The JPEG 2000 stream is not well-formed as claimed, or uses
    a part of T.800 this module does not parse yet."""


@dataclass(frozen=True)
class Component:
    bit_depth: int  # 1..38
    signed: bool
    x_step: int  # XRsiz: horizontal sampling period
    y_step: int  # YRsiz


@dataclass(frozen=True)
class CodingStyle:
    """COD (for every component) or COC (one component)."""

    precincts_stated: bool
    sop_markers: bool  # Scod bit 1 (COD only)
    eph_markers: bool  # Scod bit 2 (COD only)
    progression: int  # 0 LRCP, 1 RLCP, 2 RPCL, 3 PCRL, 4 CPRL
    layers: int
    multiple_component_transform: bool
    decomposition_levels: int
    code_block_width: int  # actual width, a power of two
    code_block_height: int
    code_block_style: int
    wavelet: str  # "9/7" irreversible or "5/3" reversible
    precinct_sizes: tuple[tuple[int, int], ...] = ()  # (width, height) exponents


@dataclass(frozen=True)
class Quantization:
    """QCD (every component) or QCC (one component)."""

    style: int  # 0 none, 1 scalar derived, 2 scalar expounded
    guard_bits: int
    # (exponent, mantissa) per subband; style 0 keeps mantissa 0 and
    # style 1 states only the first subband, the rest derived.
    subbands: tuple[tuple[int, int], ...]


@dataclass(frozen=True)
class TilePart:
    tile_index: int
    part_index: int
    parts_total: int  # 0 = not stated
    data_offset: int  # first packet byte, just after SOD
    data_length: int  # packet bytes, up to the next SOT or EOC


@dataclass
class CodestreamHeader:
    width: int  # Xsiz - XOsiz
    height: int  # Ysiz - YOsiz
    x_offset: int
    y_offset: int
    tile_width: int
    tile_height: int
    tile_x_offset: int
    tile_y_offset: int
    tiles_across: int
    tiles_down: int
    components: list[Component]
    coding_style: CodingStyle
    quantization: Quantization
    component_coding_styles: dict[int, CodingStyle] = field(default_factory=dict)
    component_quantizations: dict[int, Quantization] = field(default_factory=dict)
    roi_shifts: dict[int, int] = field(default_factory=dict)  # RGN
    packed_packet_headers: bool = False  # PPM in main / PPT in tile header
    progression_overrides: bool = False  # POC in main or tile header
    tile_header_overrides: bool = False  # COD/COC/QCD/QCC/RGN in a tile header
    tile_parts: list[TilePart] = field(default_factory=list)

    @property
    def tile_count(self) -> int:
        return self.tiles_across * self.tiles_down

    def style_for(self, component: int) -> CodingStyle:
        return self.component_coding_styles.get(component, self.coding_style)

    def quantization_for(self, component: int) -> Quantization:
        return self.component_quantizations.get(component, self.quantization)


@dataclass
class Jp2File:
    """A JP2 file format wrapper around a codestream."""

    codestream: bytes
    brand: bytes = b""
    colour_method: int | None = None  # colr METH: 1 enumerated, 2 ICC
    enumerated_colour_space: int | None = None  # colr EnumCS when METH 1
    # cdef channel definitions, (channel, type, association) per
    # entry: type 0 colour, 1 opacity, 2 premultiplied opacity,
    # 0xFFFF unspecified; association numbers the colour channels
    # from 1. Empty when the file states none.
    channel_definitions: tuple[tuple[int, int, int], ...] = ()
    # A palette (pclr) or component mapping (cmap) means the
    # codestream components are palette indices or remapped
    # channels, not the colour samples themselves; they are
    # recorded here so the decode stage can refuse them by name
    # instead of serving indices as pixels.
    has_palette: bool = False
    has_component_mapping: bool = False


_JP2_SIGNATURE = b"\x00\x00\x00\x0cjP  \r\n\x87\n"


def unwrap_jp2(data: bytes) -> Jp2File:
    """Return the codestream inside ``data``.

    A raw codestream (starting SOC) passes through unchanged; a JP2
    file is walked box by box — every box length checked against
    the file — and its ``jp2c`` box is the codestream. Anything
    else is refused by name.
    """
    if data[:2] == b"\xff\x4f":
        return Jp2File(codestream=data)
    if not data.startswith(_JP2_SIGNATURE):
        raise Jpeg2000Error(
            "JPEG 2000 stream starts with neither a codestream (SOC) "
            "nor the JP2 signature box")
    result = Jp2File(codestream=b"")
    pos = len(_JP2_SIGNATURE)
    seen_ftyp = False
    while pos < len(data):
        if pos + 8 > len(data):
            raise Jpeg2000Error("JP2 box header runs past the end of the file")
        length = int.from_bytes(data[pos:pos + 4], "big")
        box_type = data[pos + 4:pos + 8]
        header = 8
        if length == 1:  # 64-bit XLBox follows
            if pos + 16 > len(data):
                raise Jpeg2000Error("JP2 extended box header is truncated")
            length = int.from_bytes(data[pos + 8:pos + 16], "big")
            header = 16
        elif length == 0:  # box runs to the end of the file
            length = len(data) - pos
        if length < header or pos + length > len(data):
            raise Jpeg2000Error(
                f"JP2 {box_type.decode('latin-1')} box length {length} "
                "runs past the end of the file")
        body = data[pos + header:pos + length]
        if box_type == b"ftyp":
            seen_ftyp = True
            result.brand = body[:4]
        elif box_type == b"jp2h":
            _read_jp2_header_box(body, result)
        elif box_type == b"jp2c":
            if result.codestream:
                raise Jpeg2000Error("JP2 file carries two codestream boxes")
            result.codestream = body
        # Every other box (free, uuid, xml, …) is skipped by length.
        pos += length
    if not seen_ftyp:
        raise Jpeg2000Error("JP2 file has no file-type box")
    if not result.codestream:
        raise Jpeg2000Error("JP2 file has no codestream box")
    return result


def _read_jp2_header_box(body: bytes, result: Jp2File) -> None:
    """Walk the superbox jp2h for the colr and cdef boxes and note
    a palette or component mapping; other sub-boxes (ihdr, bpcc,
    res) are length-checked and skipped — SIZ in the codestream
    is the authority this module validates against."""
    pos = 0
    while pos < len(body):
        if pos + 8 > len(body):
            raise Jpeg2000Error("JP2 header sub-box header is truncated")
        length = int.from_bytes(body[pos:pos + 4], "big")
        box_type = body[pos + 4:pos + 8]
        header = 8
        if length == 1:
            if pos + 16 > len(body):
                raise Jpeg2000Error("JP2 header extended sub-box is truncated")
            length = int.from_bytes(body[pos + 8:pos + 16], "big")
            header = 16
        elif length == 0:
            length = len(body) - pos
        if length < header or pos + length > len(body):
            raise Jpeg2000Error(
                f"JP2 header {box_type.decode('latin-1')} sub-box length "
                f"{length} runs past the header box")
        if box_type == b"colr":
            sub = body[pos + header:pos + length]
            if len(sub) < 3:
                raise Jpeg2000Error("JP2 colour box is truncated")
            result.colour_method = sub[0]
            if sub[0] == 1:  # enumerated colour space
                if len(sub) < 7:
                    raise Jpeg2000Error(
                        "JP2 enumerated colour box is truncated")
                result.enumerated_colour_space = int.from_bytes(
                    sub[3:7], "big")
        elif box_type == b"cdef":
            sub = body[pos + header:pos + length]
            if len(sub) < 2:
                raise Jpeg2000Error(
                    "JP2 channel-definition box is truncated")
            count = int.from_bytes(sub[:2], "big")
            if len(sub) != 2 + 6 * count:
                raise Jpeg2000Error(
                    "JP2 channel-definition box length does not "
                    "match its channel count")
            result.channel_definitions = tuple(
                (int.from_bytes(sub[2 + 6 * i:4 + 6 * i], "big"),
                 int.from_bytes(sub[4 + 6 * i:6 + 6 * i], "big"),
                 int.from_bytes(sub[6 + 6 * i:8 + 6 * i], "big"))
                for i in range(count))
        elif box_type == b"pclr":
            result.has_palette = True
        elif box_type == b"cmap":
            result.has_component_mapping = True
        pos += length


def _segment(data: bytes, pos: int, name: str) -> tuple[bytes, int]:
    """The marker segment at ``pos`` (just past the marker): its
    body and the offset just past it. The stated length includes
    the length field itself and must fit the stream."""
    if pos + 2 > len(data):
        raise Jpeg2000Error(f"JPEG 2000 {name} segment is truncated")
    length = int.from_bytes(data[pos:pos + 2], "big")
    if length < 2 or pos + length > len(data):
        raise Jpeg2000Error(
            f"JPEG 2000 {name} segment length {length} runs past "
            "the end of the codestream")
    return data[pos + 2:pos + length], pos + length


def _u16(body: bytes, at: int) -> int:
    return int.from_bytes(body[at:at + 2], "big")


def _u32(body: bytes, at: int) -> int:
    return int.from_bytes(body[at:at + 4], "big")


def _parse_siz(body: bytes) -> CodestreamHeader:
    # Rsiz(2) then eight 32-bit geometry fields, Csiz(2), then
    # three bytes per component.
    if len(body) < 36:
        raise Jpeg2000Error("JPEG 2000 SIZ segment is truncated")
    x_size, y_size = _u32(body, 2), _u32(body, 6)
    x_offset, y_offset = _u32(body, 10), _u32(body, 14)
    tile_width, tile_height = _u32(body, 18), _u32(body, 22)
    tile_x_offset, tile_y_offset = _u32(body, 26), _u32(body, 30)
    component_count = _u16(body, 34)
    if component_count == 0:
        raise Jpeg2000Error("JPEG 2000 SIZ states no components")
    if component_count > MAX_COMPONENTS:
        raise Jpeg2000Error(
            f"JPEG 2000 SIZ states {component_count} components, "
            f"more than the {MAX_COMPONENTS} this reader accepts")
    if len(body) != 36 + 3 * component_count:
        raise Jpeg2000Error(
            "JPEG 2000 SIZ length does not match its component count")
    if x_size <= x_offset or y_size <= y_offset:
        raise Jpeg2000Error(
            "JPEG 2000 image area is empty (size not past its offset)")
    if tile_width == 0 or tile_height == 0:
        raise Jpeg2000Error("JPEG 2000 tile size is zero")
    if tile_x_offset > x_offset or tile_y_offset > y_offset:
        raise Jpeg2000Error(
            "JPEG 2000 tile grid starts past the image offset")
    if (tile_x_offset + tile_width <= x_offset
            or tile_y_offset + tile_height <= y_offset):
        raise Jpeg2000Error(
            "JPEG 2000 first tile ends before the image begins")
    components = []
    for index in range(component_count):
        at = 36 + 3 * index
        ssiz, x_step, y_step = body[at], body[at + 1], body[at + 2]
        if x_step == 0 or y_step == 0:
            raise Jpeg2000Error(
                f"JPEG 2000 component {index} has a zero sampling step")
        components.append(Component(
            bit_depth=(ssiz & 0x7F) + 1,
            signed=bool(ssiz & 0x80),
            x_step=x_step,
            y_step=y_step,
        ))
    tiles_across = -(-(x_size - tile_x_offset) // tile_width)
    tiles_down = -(-(y_size - tile_y_offset) // tile_height)
    if tiles_across * tiles_down > MAX_TILES:
        raise Jpeg2000Error(
            f"JPEG 2000 tile grid is {tiles_across}x{tiles_down}, "
            f"more than the {MAX_TILES} tiles this reader accepts")
    return CodestreamHeader(
        width=x_size - x_offset,
        height=y_size - y_offset,
        x_offset=x_offset,
        y_offset=y_offset,
        tile_width=tile_width,
        tile_height=tile_height,
        tile_x_offset=tile_x_offset,
        tile_y_offset=tile_y_offset,
        tiles_across=tiles_across,
        tiles_down=tiles_down,
        components=components,
        coding_style=None,  # type: ignore[arg-type]  # set by COD
        quantization=None,  # type: ignore[arg-type]  # set by QCD
    )


def _parse_coding_style(body: bytes, *, main: bool,
                        component_count: int) -> CodingStyle:
    """COD body (``main``) or COC body. COC leads with the component
    index and its Scoc carries only the precincts bit."""
    at = 0
    if not main:
        at = 2 if component_count >= 257 else 1
    if len(body) < at + 1:
        raise Jpeg2000Error("JPEG 2000 coding-style segment is truncated")
    scod = body[at]
    at += 1
    if main:
        if len(body) < at + 4:
            raise Jpeg2000Error("JPEG 2000 COD segment is truncated")
        progression = body[at]
        layers = _u16(body, at + 1)
        mct = body[at + 3]
        at += 4
        if progression > 4:
            raise Jpeg2000Error(
                f"JPEG 2000 progression order {progression} is not defined")
        if layers == 0:
            raise Jpeg2000Error("JPEG 2000 COD states zero quality layers")
        if mct > 1:
            raise Jpeg2000Error(
                f"JPEG 2000 multiple-component transform value {mct} "
                "is not defined")
    else:
        progression, layers, mct = 0, 0, 0
    if len(body) < at + 5:
        raise Jpeg2000Error("JPEG 2000 coding-style segment is truncated")
    levels = body[at]
    block_width_exp, block_height_exp = body[at + 1], body[at + 2]
    block_style, wavelet = body[at + 3], body[at + 4]
    at += 5
    if levels > MAX_DECOMPOSITION_LEVELS:
        raise Jpeg2000Error(
            f"JPEG 2000 decomposition levels {levels} exceed the "
            f"T.800 limit of {MAX_DECOMPOSITION_LEVELS}")
    # Code-block dimensions are 2^(exp+2), each at most 1024 and
    # their product at most 4096 (T.800 A.6.1).
    if block_width_exp > 8 or block_height_exp > 8:
        raise Jpeg2000Error("JPEG 2000 code-block size exponent is too large")
    if block_width_exp + block_height_exp > 8:
        raise Jpeg2000Error(
            "JPEG 2000 code-block area exceeds 4096 samples")
    if wavelet > 1:
        raise Jpeg2000Error(
            f"JPEG 2000 wavelet value {wavelet} is not defined")
    precincts: tuple[tuple[int, int], ...] = ()
    if scod & 0x01:
        # One byte per resolution level, low nibble width exponent,
        # high nibble height exponent.
        if len(body) != at + levels + 1:
            raise Jpeg2000Error(
                "JPEG 2000 precinct sizes do not match the "
                "decomposition levels")
        precincts = tuple(
            (byte & 0x0F, byte >> 4) for byte in body[at:])
    elif len(body) != at:
        raise Jpeg2000Error(
            "JPEG 2000 coding-style segment has trailing bytes")
    return CodingStyle(
        precincts_stated=bool(scod & 0x01),
        sop_markers=bool(scod & 0x02) if main else False,
        eph_markers=bool(scod & 0x04) if main else False,
        progression=progression,
        layers=layers,
        multiple_component_transform=bool(mct),
        decomposition_levels=levels,
        code_block_width=1 << (block_width_exp + 2),
        code_block_height=1 << (block_height_exp + 2),
        code_block_style=block_style,
        wavelet="5/3" if wavelet == 1 else "9/7",
        precinct_sizes=precincts,
    )


def _component_index(body: bytes, component_count: int, name: str) -> int:
    width = 2 if component_count >= 257 else 1
    if len(body) < width:
        raise Jpeg2000Error(f"JPEG 2000 {name} segment is truncated")
    index = int.from_bytes(body[:width], "big")
    if index >= component_count:
        raise Jpeg2000Error(
            f"JPEG 2000 {name} names component {index} of "
            f"{component_count}")
    return index


def _parse_quantization(body: bytes, *, main: bool,
                        component_count: int,
                        levels: int) -> Quantization:
    at = 0
    if not main:
        at = 2 if component_count >= 257 else 1
    if len(body) < at + 1:
        raise Jpeg2000Error("JPEG 2000 quantization segment is truncated")
    sqcd = body[at]
    at += 1
    style, guard_bits = sqcd & 0x1F, sqcd >> 5
    if style > 2:
        raise Jpeg2000Error(
            f"JPEG 2000 quantization style {style} is not defined")
    subband_count = 3 * levels + 1
    rest = body[at:]
    if style == 0:  # no quantization: one exponent byte per subband
        if len(rest) != subband_count:
            raise Jpeg2000Error(
                "JPEG 2000 quantization table does not match the "
                "decomposition levels")
        subbands = tuple((byte >> 3, 0) for byte in rest)
    elif style == 1:  # scalar derived: only the first subband stated
        if len(rest) != 2:
            raise Jpeg2000Error(
                "JPEG 2000 derived quantization must state one step size")
        value = _u16(rest, 0)
        subbands = ((value >> 11, value & 0x7FF),)
    else:  # scalar expounded: two bytes per subband
        if len(rest) != 2 * subband_count:
            raise Jpeg2000Error(
                "JPEG 2000 quantization table does not match the "
                "decomposition levels")
        subbands = tuple(
            (_u16(rest, 2 * i) >> 11, _u16(rest, 2 * i) & 0x7FF)
            for i in range(subband_count))
    return Quantization(style=style, guard_bits=guard_bits, subbands=subbands)


def parse_codestream(data: bytes) -> CodestreamHeader:
    """Parse and validate a raw codestream's headers and tile-part
    layout. Packet data is located, not decoded."""
    if len(data) < 4 or data[0] != 0xFF or data[1] != _SOC:
        raise Jpeg2000Error("JPEG 2000 codestream does not start with SOC")
    if data[2] != 0xFF or data[3] != _SIZ:
        raise Jpeg2000Error(
            "JPEG 2000 codestream's second marker is not SIZ")
    body, pos = _segment(data, 4, "SIZ")
    header = _parse_siz(body)
    component_count = len(header.components)
    seen_cod = seen_qcd = False
    while True:
        if pos + 2 > len(data) or data[pos] != 0xFF:
            raise Jpeg2000Error(
                "JPEG 2000 main header ends without a tile-part")
        marker = data[pos + 1]
        if marker == _SOT:
            break
        if marker not in _MAIN_HEADER_MARKERS:
            raise Jpeg2000Error(
                f"JPEG 2000 marker FF{marker:02X} is not allowed in "
                "the main header")
        body, pos = _segment(data, pos + 2, f"FF{marker:02X}")
        if marker == _COD:
            if seen_cod:
                raise Jpeg2000Error("JPEG 2000 main header repeats COD")
            seen_cod = True
            header.coding_style = _parse_coding_style(
                body, main=True, component_count=component_count)
            if (header.coding_style.multiple_component_transform
                    and component_count < 3):
                raise Jpeg2000Error(
                    "JPEG 2000 multiple-component transform needs at "
                    "least three components")
        elif marker == _COC:
            index = _component_index(body, component_count, "COC")
            if index in header.component_coding_styles:
                raise Jpeg2000Error(
                    f"JPEG 2000 main header repeats COC for component {index}")
            header.component_coding_styles[index] = _parse_coding_style(
                body, main=False, component_count=component_count)
        elif marker == _QCD:
            if seen_qcd:
                raise Jpeg2000Error("JPEG 2000 main header repeats QCD")
            seen_qcd = True
            if not seen_cod:
                raise Jpeg2000Error(
                    "JPEG 2000 QCD arrives before COD, so its table "
                    "cannot be checked against the decomposition levels")
            header.quantization = _parse_quantization(
                body, main=True, component_count=component_count,
                levels=header.coding_style.decomposition_levels)
        elif marker == _QCC:
            index = _component_index(body, component_count, "QCC")
            if index in header.component_quantizations:
                raise Jpeg2000Error(
                    f"JPEG 2000 main header repeats QCC for component {index}")
            style = header.style_for(index) if seen_cod else None
            if style is None:
                raise Jpeg2000Error(
                    "JPEG 2000 QCC arrives before COD, so its table "
                    "cannot be checked against the decomposition levels")
            header.component_quantizations[index] = _parse_quantization(
                body, main=False, component_count=component_count,
                levels=style.decomposition_levels)
        elif marker == _RGN:
            index = _component_index(body, component_count, "RGN")
            width = 2 if component_count >= 257 else 1
            if len(body) != width + 2:
                raise Jpeg2000Error("JPEG 2000 RGN segment has a wrong length")
            if body[width] != 0:
                raise Jpeg2000Error(
                    f"JPEG 2000 ROI style {body[width]} is not the "
                    "implicit shift T.800 defines")
            header.roi_shifts[index] = body[width + 1]
        elif marker == _PPM:
            header.packed_packet_headers = True
        elif marker == _POC:
            header.progression_overrides = True
        # TLM, PLM, POC, CRG, COM: length-checked above; their
        # contents are advisory (lengths, progression overrides,
        # registration, comments) and packet decoding must not
        # depend on trusting them.
    if not seen_cod:
        raise Jpeg2000Error("JPEG 2000 main header has no COD")
    if not seen_qcd:
        raise Jpeg2000Error("JPEG 2000 main header has no QCD")

    # Tile-parts: SOT, optional tile header markers, SOD, packet
    # data of the stated length (Psot counts from the SOT marker;
    # zero means the part runs to EOC).
    while True:
        if pos + 2 > len(data) or data[pos] != 0xFF:
            raise Jpeg2000Error(
                "JPEG 2000 codestream ends without EOC")
        marker = data[pos + 1]
        if marker == _EOC:
            pos += 2
            break
        if marker != _SOT:
            raise Jpeg2000Error(
                f"JPEG 2000 marker FF{marker:02X} where a tile-part "
                "or EOC was expected")
        if len(header.tile_parts) >= MAX_TILE_PARTS:
            raise Jpeg2000Error(
                f"JPEG 2000 codestream states more than "
                f"{MAX_TILE_PARTS} tile-parts")
        sot_at = pos
        body, pos = _segment(data, pos + 2, "SOT")
        if len(body) != 8:
            raise Jpeg2000Error("JPEG 2000 SOT segment has a wrong length")
        tile_index = _u16(body, 0)
        part_length = _u32(body, 2)
        part_index, parts_total = body[6], body[7]
        if tile_index >= header.tile_count:
            raise Jpeg2000Error(
                f"JPEG 2000 tile-part names tile {tile_index} of "
                f"{header.tile_count}")
        if part_length and part_length < 14:
            raise Jpeg2000Error(
                "JPEG 2000 tile-part length is shorter than its header")
        part_end = sot_at + part_length if part_length else len(data) - 2
        if part_end > len(data):
            raise Jpeg2000Error(
                "JPEG 2000 tile-part length runs past the end of "
                "the codestream")
        while True:
            if pos + 2 > part_end or data[pos] != 0xFF:
                raise Jpeg2000Error(
                    "JPEG 2000 tile-part header ends without SOD")
            tile_marker = data[pos + 1]
            if tile_marker == _SOD:
                pos += 2
                break
            if tile_marker not in _TILE_HEADER_MARKERS:
                raise Jpeg2000Error(
                    f"JPEG 2000 marker FF{tile_marker:02X} is not "
                    "allowed in a tile-part header")
            if tile_marker == _PPT:
                header.packed_packet_headers = True
            elif tile_marker == _POC:
                header.progression_overrides = True
            elif tile_marker in (_COD, _COC, _QCD, _QCC, _RGN):
                header.tile_header_overrides = True
            _body, pos = _segment(data, pos + 2, f"FF{tile_marker:02X}")
            if pos > part_end:
                raise Jpeg2000Error(
                    "JPEG 2000 tile-part header runs past the "
                    "tile-part length")
        if pos > part_end:
            raise Jpeg2000Error(
                "JPEG 2000 tile-part data starts past the tile-part length")
        header.tile_parts.append(TilePart(
            tile_index=tile_index,
            part_index=part_index,
            parts_total=parts_total,
            data_offset=pos,
            data_length=part_end - pos,
        ))
        pos = part_end
    if pos != len(data):
        raise Jpeg2000Error(
            "JPEG 2000 codestream has bytes after EOC")
    if not header.tile_parts:
        raise Jpeg2000Error("JPEG 2000 codestream has no tile-parts")
    return header


# ---------------------------------------------------------------------------
# Packet headers (T.800 Annex B): the tier-2 stage. A tile's packet
# data is a sequence of packets — one per (layer, resolution,
# component, precinct) in the progression order — each with a
# bit-packed header saying which code-blocks contribute, how many
# coding passes each contribution carries, and how many bytes it
# occupies, followed by the contribution bytes themselves. Decoding
# the headers locates every code-block segment exactly; turning
# those segments into coefficients is the tier-1 (EBCOT) stage
# in ``jpeg2000_tier1``, and ``jpeg2000_decode`` wires the whole
# chain into pixels.
#
# Scope of this slice, refused by name rather than misread:
# progression orders LRCP and RLCP (the position-based RPCL/PCRL/
# CPRL orders are not iterated yet), no POC progression overrides,
# no tile-header coding-style/quantization overrides, no packed
# packet headers (PPM/PPT), and code-block style 0 only (the
# termination/bypass styles split a contribution into separately
# length-coded segments). SOP/EPH markers are honoured when COD
# states them.
#
# The input is hostile: packet and contribution counts are capped,
# a contribution length that runs past its tile-part is refused,
# tag-tree values and pass counts are bounded, and after the last
# packet of a tile its tile-parts must be consumed exactly — a
# leftover or shortfall means the headers were misread or forged.
#
# The caps below are enforced by ``parse_packets`` itself, from the
# header arithmetic, before any precinct/code-block state for a
# tile is allocated — a caller that hands it a parsed header
# directly (the fuzz harness does) gets the same bounds the
# whole-image decoder applies in ``jpeg2000_decode`` (same
# dimension/pixel/packet/precinct values, so a stream the decoder
# would refuse for size is refused here too, by name, instead of
# demanding the state first). Code-block states are the one bound
# the decoder does not need separately: each state carries two tag
# trees, so a million of them in one tile is already a few hundred
# megabytes of bookkeeping, while a 16-megapixel image in ordinary
# 32x32-or-larger code-blocks needs only tens of thousands per
# component. Callers may pass tighter caps; looser ones are the
# caller's explicit choice.

MAX_DIMENSION = 20_000
MAX_PIXELS = 16_000_000
MAX_PACKETS = 1_000_000
MAX_PRECINCT_STATES = 65_536  # per tile, all components/resolutions
MAX_CODE_BLOCK_STATES = 1_000_000  # per tile, all components/resolutions
MAX_CONTRIBUTIONS = 16_000_000
_MAX_PASSES = 200  # 3 passes per bit-plane, at most 38+guard planes
_MAX_ZERO_BITPLANES = 64
_MAX_LBLOCK = 24


@dataclass(frozen=True)
class CodeBlockContribution:
    """One code-block's bytes in one packet (one quality layer)."""

    component: int
    resolution: int
    subband: str  # "LL", "HL", "LH" or "HH"
    precinct: int
    block_x: int  # code-block column within the precinct-subband
    block_y: int  # code-block row within the precinct-subband
    # Code-block bounds in subband coordinates, [x0, x1) x [y0, y1);
    # the tier-1 stage decodes exactly this rectangle.
    x0: int
    y0: int
    x1: int
    y1: int
    layer: int
    passes: int  # coding passes in this contribution
    data_offset: int  # absolute offset in the codestream
    data_length: int
    first_inclusion: bool
    zero_bitplanes: int | None  # stated at first inclusion only


@dataclass(frozen=True)
class Packet:
    tile_index: int
    layer: int
    resolution: int
    component: int
    precinct: int
    empty: bool  # header said no code-block contributes
    contributions: tuple[CodeBlockContribution, ...]


def _ceil_div(value: int, divisor: int) -> int:
    return -(-value // divisor)


@dataclass(frozen=True)
class _SubbandGeometry:
    name: str
    x0: int
    y0: int
    x1: int
    y1: int


@dataclass(frozen=True)
class _PrecinctGeometry:
    # Per subband: its bounds inside this precinct and the
    # code-block grid over them.
    subbands: tuple[_SubbandGeometry, ...]
    block_width: int
    block_height: int

    def block_grid(self, subband: _SubbandGeometry) -> tuple[int, int]:
        """(columns, rows) of code-blocks in this precinct-subband.
        The code-block partition points sit at multiples of the
        block size in subband coordinates, so a subband that starts
        mid-block has a truncated first block."""
        if subband.x1 <= subband.x0 or subband.y1 <= subband.y0:
            return (0, 0)
        columns = (_ceil_div(subband.x1, self.block_width)
                   - subband.x0 // self.block_width)
        rows = (_ceil_div(subband.y1, self.block_height)
                - subband.y0 // self.block_height)
        return (columns, rows)

    def block_bounds(self, subband: _SubbandGeometry,
                     block_x: int, block_y: int) -> tuple[int, int, int, int]:
        grid_x = subband.x0 // self.block_width + block_x
        grid_y = subband.y0 // self.block_height + block_y
        return (
            max(subband.x0, grid_x * self.block_width),
            max(subband.y0, grid_y * self.block_height),
            min(subband.x1, (grid_x + 1) * self.block_width),
            min(subband.y1, (grid_y + 1) * self.block_height),
        )


def _tile_bounds(header: CodestreamHeader,
                 tile_index: int) -> tuple[int, int, int, int]:
    column = tile_index % header.tiles_across
    row = tile_index // header.tiles_across
    x0 = max(header.tile_x_offset + column * header.tile_width,
             header.x_offset)
    y0 = max(header.tile_y_offset + row * header.tile_height,
             header.y_offset)
    x1 = min(header.tile_x_offset + (column + 1) * header.tile_width,
             header.x_offset + header.width)
    y1 = min(header.tile_y_offset + (row + 1) * header.tile_height,
             header.y_offset + header.height)
    return (x0, y0, x1, y1)


def _precinct_geometries(
        header: CodestreamHeader, tile_index: int, component: int,
        resolution: int) -> list[_PrecinctGeometry]:
    """Every precinct of one tile-component-resolution, in precinct
    index order (row-major over the precinct grid). Geometry follows
    T.800 B.12: tile bounds sampled by the component step, halved
    per decomposition level below the resolution, precincts
    partitioned at multiples of 2**PPx / 2**PPy in resolution
    coordinates, subbands at half scale with their parity offsets."""
    style = header.style_for(component)
    levels = style.decomposition_levels
    if resolution > levels:
        return []
    comp = header.components[component]
    tx0, ty0, tx1, ty1 = _tile_bounds(header, tile_index)
    tcx0, tcx1 = _ceil_div(tx0, comp.x_step), _ceil_div(tx1, comp.x_step)
    tcy0, tcy1 = _ceil_div(ty0, comp.y_step), _ceil_div(ty1, comp.y_step)
    shift = levels - resolution
    trx0, trx1 = _ceil_div(tcx0, 1 << shift), _ceil_div(tcx1, 1 << shift)
    try0, try1 = _ceil_div(tcy0, 1 << shift), _ceil_div(tcy1, 1 << shift)
    if trx1 <= trx0 or try1 <= try0:
        return []
    if style.precincts_stated:
        ppx, ppy = style.precinct_sizes[resolution]
    else:
        ppx = ppy = 15
    if resolution > 0 and (ppx == 0 or ppy == 0):
        raise Jpeg2000Error(
            "JPEG 2000 precinct exponent is zero above the lowest "
            "resolution, which T.800 does not allow")
    precinct_w, precinct_h = 1 << ppx, 1 << ppy
    wide = _ceil_div(trx1, precinct_w) - trx0 // precinct_w
    high = _ceil_div(try1, precinct_h) - try0 // precinct_h
    # Code-blocks fit inside a precinct-subband: at resolution > 0
    # the subband is at half the precinct's scale.
    block_w_exp = min(style.code_block_width.bit_length() - 1,
                      ppx - (0 if resolution == 0 else 1))
    block_h_exp = min(style.code_block_height.bit_length() - 1,
                      ppy - (0 if resolution == 0 else 1))
    block_width, block_height = 1 << block_w_exp, 1 << block_h_exp
    if resolution == 0:
        subband_specs = (("LL", 0, 0),)
    else:
        subband_specs = (("HL", 1, 0), ("LH", 0, 1), ("HH", 1, 1))
    geometries = []
    for precinct_y in range(high):
        for precinct_x in range(wide):
            prx0 = max(trx0, (trx0 // precinct_w + precinct_x) * precinct_w)
            prx1 = min(trx1, (trx0 // precinct_w + precinct_x + 1)
                       * precinct_w)
            pry0 = max(try0, (try0 // precinct_h + precinct_y) * precinct_h)
            pry1 = min(try1, (try0 // precinct_h + precinct_y + 1)
                       * precinct_h)
            subbands = []
            for name, x_offset_bit, y_offset_bit in subband_specs:
                if resolution == 0:
                    bounds = (prx0, pry0, prx1, pry1)
                else:
                    bounds = (
                        _ceil_div(prx0 - x_offset_bit, 2),
                        _ceil_div(pry0 - y_offset_bit, 2),
                        _ceil_div(prx1 - x_offset_bit, 2),
                        _ceil_div(pry1 - y_offset_bit, 2),
                    )
                subbands.append(_SubbandGeometry(name, *bounds))
            geometries.append(_PrecinctGeometry(
                subbands=tuple(subbands),
                block_width=block_width,
                block_height=block_height,
            ))
    return geometries


class _TagTree:
    """A T.800 B.10.2 tag tree over a grid of leaves: each node
    holds the minimum of the leaves under it, coded incrementally
    against a threshold across packets. State persists between
    packets of the same precinct-subband, so a value partly revealed
    in one layer is finished, not restarted, in the next."""

    def __init__(self, columns: int, rows: int) -> None:
        # Levels from leaves (level 0) up to the single root.
        self._levels: list[tuple[int, int, list[int], list[int | None]]] = []
        width, height = columns, rows
        while True:
            count = width * height
            self._levels.append(
                (width, height, [0] * count, [None] * count))
            if width == 1 and height == 1:
                break
            width, height = _ceil_div(width, 2), _ceil_div(height, 2)

    def decode(self, reader: "_BitReader", column: int, row: int,
               threshold: int) -> int:
        """Reveal the leaf value up to ``threshold``: returns the
        exact value when it is below the threshold, otherwise a
        value >= threshold (the exact value stays for a later,
        higher threshold)."""
        # Path from the root down to the leaf.
        path = []
        x, y = column, row
        for level in range(len(self._levels)):
            path.append((level, x, y))
            x, y = x // 2, y // 2
        inherited = 0
        for level, node_x, node_y in reversed(path):
            width, _height, lows, highs = self._levels[level]
            index = node_y * width + node_x
            if lows[index] < inherited:
                lows[index] = inherited
            if highs[index] is None and lows[index] < threshold:
                # A 0 bit says the node's minimum is larger than
                # the current value; a 1 bit says it is equal.
                while lows[index] < threshold:
                    if reader.read_bit():
                        highs[index] = lows[index]
                        break
                    lows[index] += 1
            inherited = lows[index]
            if lows[index] >= threshold:
                return lows[index]
        return lows[row * self._levels[0][0] + column]


class _BitReader:
    """MSB-first bit reader over one tile's packet data, which may
    span several tile-parts: ``segments`` are (absolute offset,
    length) slices of the codestream in packet order. Byte stuffing
    (a 0 bit stuffed after every 0xFF byte) is undone here."""

    def __init__(self, data: bytes,
                 segments: list[tuple[int, int]]) -> None:
        self._data = data
        self._segments = segments
        self._segment = 0
        self._pos = segments[0][0] if segments else 0
        self._end = (segments[0][0] + segments[0][1]) if segments else 0
        self._bit_count = 0  # bits left in the current byte
        self._byte = 0
        self._previous_was_ff = False

    def _advance_segment(self) -> bool:
        if self._pos < self._end:
            return True
        while self._segment + 1 < len(self._segments):
            self._segment += 1
            offset, length = self._segments[self._segment]
            if length:
                self._pos, self._end = offset, offset + length
                return True
        return False

    def read_bit(self) -> int:
        if self._bit_count == 0:
            if not self._advance_segment():
                raise Jpeg2000Error(
                    "JPEG 2000 packet header runs past the tile-part data")
            self._byte = self._data[self._pos]
            self._pos += 1
            # After a 0xFF byte the next byte carries a stuffed 0
            # as its most significant bit: only 7 bits are data.
            self._bit_count = 7 if self._previous_was_ff else 8
            self._previous_was_ff = self._byte == 0xFF
        self._bit_count -= 1
        return (self._byte >> self._bit_count) & 1

    def read_bits(self, count: int) -> int:
        value = 0
        for _ in range(count):
            value = (value << 1) | self.read_bit()
        return value

    def align(self) -> None:
        """Skip to the next byte boundary after a packet header. If
        the header's last byte was 0xFF, the stuffed byte that
        follows it belongs to the header, not the packet body."""
        if self._bit_count:
            self._bit_count = 0
            if self._previous_was_ff:
                # Consume the stuffed byte so the body starts after it.
                if not self._advance_segment():
                    raise Jpeg2000Error(
                        "JPEG 2000 packet header runs past the "
                        "tile-part data")
                self._pos += 1
                self._previous_was_ff = False
        elif self._previous_was_ff:
            if not self._advance_segment():
                raise Jpeg2000Error(
                    "JPEG 2000 packet header runs past the tile-part data")
            self._pos += 1
            self._previous_was_ff = False

    def take_bytes(self, count: int) -> int:
        """Reserve ``count`` body bytes; returns their absolute
        offset. A contribution never spans a tile-part boundary."""
        if count < 0 or self._pos + count > self._end:
            raise Jpeg2000Error(
                "JPEG 2000 code-block contribution runs past the "
                "tile-part data")
        offset = self._pos
        self._pos += count
        self._previous_was_ff = False
        return offset

    def expect_marker(self, marker: int, name: str) -> bytes:
        """Consume a marker segment (SOP) at a packet boundary."""
        if self._bit_count:
            raise Jpeg2000Error(
                f"JPEG 2000 {name} marker is not byte-aligned")
        if not self._advance_segment() or self._pos + 2 > self._end:
            raise Jpeg2000Error(
                f"JPEG 2000 {name} marker runs past the tile-part data")
        if self._data[self._pos] != 0xFF or self._data[self._pos + 1] != marker:
            raise Jpeg2000Error(
                f"JPEG 2000 packet does not start with the {name} "
                "marker its COD states")
        body, end = _segment(self._data, self._pos + 2, name)
        if end > self._end:
            raise Jpeg2000Error(
                f"JPEG 2000 {name} marker runs past the tile-part data")
        self._pos = end
        self._previous_was_ff = False
        return body

    def expect_delimiting(self, marker: int, name: str) -> None:
        """Consume a delimiting marker (EPH) at a packet boundary."""
        if self._bit_count:
            raise Jpeg2000Error(
                f"JPEG 2000 {name} marker is not byte-aligned")
        if not self._advance_segment() or self._pos + 2 > self._end:
            raise Jpeg2000Error(
                f"JPEG 2000 {name} marker runs past the tile-part data")
        if self._data[self._pos] != 0xFF or self._data[self._pos + 1] != marker:
            raise Jpeg2000Error(
                f"JPEG 2000 packet header does not end with the "
                f"{name} marker its COD states")
        self._pos += 2
        self._previous_was_ff = False

    def exhausted(self) -> bool:
        if self._bit_count:
            return False
        if self._pos < self._end:
            return False
        return not self._advance_segment()


@dataclass
class _CodeBlockState:
    included_before: bool = False
    lblock: int = 3


@dataclass
class _PrecinctState:
    geometry: _PrecinctGeometry
    inclusion_trees: list[_TagTree]
    zero_bitplane_trees: list[_TagTree]
    blocks: list[list[_CodeBlockState]]  # per subband, row-major


def _read_passes(reader: _BitReader) -> int:
    """The variable-length coding-pass count (T.800 table B.4)."""
    if reader.read_bit() == 0:
        return 1
    if reader.read_bit() == 0:
        return 2
    extra = reader.read_bits(2)
    if extra != 3:
        return 3 + extra
    extra = reader.read_bits(5)
    if extra != 31:
        passes = 6 + extra
    else:
        passes = 37 + reader.read_bits(7)
    if passes > _MAX_PASSES:
        raise Jpeg2000Error(
            f"JPEG 2000 contribution states {passes} coding passes, "
            "more than any code-block can carry")
    return passes


def _check_cap(value: int, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) \
            or value <= 0:
        raise Jpeg2000Error(f"JPEG 2000 {name} cap is not positive")
    return value


def _precinct_count(header: CodestreamHeader, tile_index: int,
                    component: int, resolution: int) -> int:
    """Precincts in one tile-component-resolution, counted with
    the B.12 arithmetic ``_precinct_geometries`` uses, without
    building the geometry list — so a hostile count is refused
    before anything is allocated for it."""
    style = header.style_for(component)
    levels = style.decomposition_levels
    if resolution > levels:
        return 0
    comp = header.components[component]
    tx0, ty0, tx1, ty1 = _tile_bounds(header, tile_index)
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
    if resolution > 0 and (ppx == 0 or ppy == 0):
        raise Jpeg2000Error(
            "JPEG 2000 precinct exponent is zero above the lowest "
            "resolution, which T.800 does not allow")
    wide = _ceil_div(trx1, 1 << ppx) - trx0 // (1 << ppx)
    high = _ceil_div(try1, 1 << ppy) - try0 // (1 << ppy)
    return wide * high


def parse_packets(data: bytes, header: CodestreamHeader, *,
                  max_dimension: int = MAX_DIMENSION,
                  max_pixels: int = MAX_PIXELS,
                  max_packets: int = MAX_PACKETS,
                  max_precinct_states: int = MAX_PRECINCT_STATES,
                  max_code_block_states: int = MAX_CODE_BLOCK_STATES,
                  ) -> list[Packet]:
    """Decode every packet header of a codestream whose headers
    ``parse_codestream`` already validated, locating each
    code-block contribution's bytes. See the scope note above:
    LRCP/RLCP, no POC/tile overrides, no packed headers, code-block
    style 0 — anything else is refused by name, not misread.

    Size bounds are checked from the header before the state they
    would demand is allocated: dimension/pixels up front, then per
    tile the precinct count arithmetically, the packet and
    contribution totals the tile implies, and the exact code-block
    count from the precinct geometry — all before that tile's tag
    trees and per-block state exist. The caps default to the
    whole-image decoder's bounds; a caller fuzzing or listing may
    pass tighter ones."""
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
    for component in range(len(header.components)):
        if header.style_for(component).code_block_style != 0:
            raise Jpeg2000Error(
                "JPEG 2000 code-block styles that split contributions "
                "into segments (termination/bypass) are not decoded yet")

    max_dimension = _check_cap(max_dimension, "dimension")
    max_pixels = _check_cap(max_pixels, "pixel")
    max_packets = _check_cap(max_packets, "packet")
    max_precinct_states = _check_cap(max_precinct_states, "precinct")
    max_code_block_states = _check_cap(
        max_code_block_states, "code-block")
    if not header.components:
        raise Jpeg2000Error("JPEG 2000 codestream states no components")
    if len(header.components) > MAX_COMPONENTS:
        raise Jpeg2000Error(
            f"JPEG 2000 codestream states {len(header.components)} "
            f"components, more than the {MAX_COMPONENTS} this "
            "reader decodes")
    if header.width <= 0 or header.height <= 0:
        raise Jpeg2000Error(
            f"JPEG 2000 image is {header.width}x{header.height}, "
            "not a positive size")
    if header.width > max_dimension or header.height > max_dimension:
        raise Jpeg2000Error(
            f"JPEG 2000 image is {header.width}x{header.height}, "
            f"beyond the {max_dimension}-per-side bound")
    if header.width * header.height > max_pixels:
        raise Jpeg2000Error(
            f"JPEG 2000 image is {header.width}x{header.height}, "
            f"more than the {max_pixels} pixels this reader accepts")
    if header.tile_count > MAX_TILES:
        raise Jpeg2000Error(
            f"JPEG 2000 image states {header.tile_count} tiles, "
            f"more than the {MAX_TILES} this reader decodes")

    layers = style.layers
    max_resolution = max(
        header.style_for(c).decomposition_levels
        for c in range(len(header.components)))
    packets: list[Packet] = []
    contribution_total = 0
    # Header-implied totals, accumulated per tile before that
    # tile's state is allocated, so the walk below never builds
    # packets/contributions past the caps either.
    packets_estimated = 0
    contributions_estimated = 0

    parts_by_tile: dict[int, list[TilePart]] = {}
    for part in header.tile_parts:
        parts_by_tile.setdefault(part.tile_index, []).append(part)

    for tile_index in range(header.tile_count):
        parts = sorted(parts_by_tile.get(tile_index, []),
                       key=lambda part: part.part_index)
        if not parts:
            raise Jpeg2000Error(
                f"JPEG 2000 tile {tile_index} has no tile-part")
        reader = _BitReader(
            data, [(part.data_offset, part.data_length) for part in parts])
        # Bound this tile before allocating its state: precincts
        # counted arithmetically first (no geometry list for a
        # hostile count), then the exact code-block count from
        # the geometry, and only then the tag trees/per-block
        # state. Packets are layers x precincts and contributions
        # at most layers x code-blocks, so both totals are also
        # refused here rather than mid-walk.
        tile_precincts = 0
        for component in range(len(header.components)):
            levels = header.style_for(component).decomposition_levels
            for resolution in range(levels + 1):
                tile_precincts += _precinct_count(
                    header, tile_index, component, resolution)
                if tile_precincts > max_precinct_states:
                    raise Jpeg2000Error(
                        f"JPEG 2000 tile {tile_index} states more "
                        f"than {max_precinct_states} precincts, "
                        "more than this reader decodes")
        packets_estimated += layers * tile_precincts
        if packets_estimated > max_packets:
            raise Jpeg2000Error(
                f"JPEG 2000 codestream states {packets_estimated} "
                f"packets (layers x precincts), more than the "
                f"{max_packets} this reader decodes")
        geometries: dict[tuple[int, int], list[_PrecinctGeometry]] = {}
        tile_code_blocks = 0
        for component in range(len(header.components)):
            levels = header.style_for(component).decomposition_levels
            for resolution in range(levels + 1):
                tile_geometries = _precinct_geometries(
                    header, tile_index, component, resolution)
                geometries[(component, resolution)] = tile_geometries
                for geometry in tile_geometries:
                    for subband in geometry.subbands:
                        columns, rows = geometry.block_grid(subband)
                        tile_code_blocks += columns * rows
                        if tile_code_blocks > max_code_block_states:
                            raise Jpeg2000Error(
                                f"JPEG 2000 tile {tile_index} states "
                                f"more than {max_code_block_states} "
                                "code-blocks, more than this reader "
                                "decodes")
        contributions_estimated += layers * tile_code_blocks
        if contributions_estimated > MAX_CONTRIBUTIONS:
            raise Jpeg2000Error(
                "JPEG 2000 codestream states more than "
                f"{MAX_CONTRIBUTIONS} code-block contributions")
        # Precinct state per (component, resolution): geometry plus
        # the tag trees and per-block state that persist across layers.
        states: dict[tuple[int, int], list[_PrecinctState]] = {}
        for component in range(len(header.components)):
            levels = header.style_for(component).decomposition_levels
            for resolution in range(levels + 1):
                precinct_states = []
                for geometry in geometries[(component, resolution)]:
                    inclusion, zero_bitplanes, blocks = [], [], []
                    for subband in geometry.subbands:
                        columns, rows = geometry.block_grid(subband)
                        inclusion.append(_TagTree(
                            max(columns, 1), max(rows, 1)))
                        zero_bitplanes.append(_TagTree(
                            max(columns, 1), max(rows, 1)))
                        blocks.append([_CodeBlockState()
                                       for _ in range(columns * rows)])
                    precinct_states.append(_PrecinctState(
                        geometry=geometry,
                        inclusion_trees=inclusion,
                        zero_bitplane_trees=zero_bitplanes,
                        blocks=blocks,
                    ))
                states[(component, resolution)] = precinct_states

        def packet_order():
            if style.progression == 0:  # LRCP
                for layer in range(layers):
                    for resolution in range(max_resolution + 1):
                        for component in range(len(header.components)):
                            yield layer, resolution, component
            else:  # RLCP
                for resolution in range(max_resolution + 1):
                    for layer in range(layers):
                        for component in range(len(header.components)):
                            yield layer, resolution, component

        sop_sequence = 0
        for layer, resolution, component in packet_order():
            precinct_states = states.get((component, resolution), [])
            for precinct_index, state in enumerate(precinct_states):
                if len(packets) >= max_packets:
                    raise Jpeg2000Error(
                        f"JPEG 2000 codestream states more than "
                        f"{max_packets} packets")
                if style.sop_markers:
                    body = reader.expect_marker(_SOP, "SOP")
                    if len(body) != 2 or _u16(body, 0) != sop_sequence % 65536:
                        raise Jpeg2000Error(
                            "JPEG 2000 SOP sequence number does not "
                            "match the packet order")
                    sop_sequence += 1
                if reader.read_bit() == 0:
                    reader.align()
                    if style.eph_markers:
                        reader.expect_delimiting(_EPH, "EPH")
                    packets.append(Packet(
                        tile_index=tile_index, layer=layer,
                        resolution=resolution, component=component,
                        precinct=precinct_index, empty=True,
                        contributions=()))
                    continue
                # Header first: every subband, every code-block, in
                # raster order; the contribution bytes follow the
                # whole header in the same order.
                pending = []
                for subband_index, subband in enumerate(
                        state.geometry.subbands):
                    columns, rows = state.geometry.block_grid(subband)
                    for block_y in range(rows):
                        for block_x in range(columns):
                            block = state.blocks[subband_index][
                                block_y * columns + block_x]
                            zero_bitplanes = None
                            first = not block.included_before
                            if first:
                                included_at = state.inclusion_trees[
                                    subband_index].decode(
                                        reader, block_x, block_y,
                                        layer + 1)
                                if included_at > layer:
                                    continue
                                zero_bitplanes = state.zero_bitplane_trees[
                                    subband_index].decode(
                                        reader, block_x, block_y,
                                        _MAX_ZERO_BITPLANES + 1)
                                if zero_bitplanes > _MAX_ZERO_BITPLANES:
                                    raise Jpeg2000Error(
                                        "JPEG 2000 code-block states "
                                        f"{zero_bitplanes} zero "
                                        "bit-planes, more than any "
                                        "component can carry")
                            elif reader.read_bit() == 0:
                                continue
                            passes = _read_passes(reader)
                            while reader.read_bit():
                                block.lblock += 1
                                if block.lblock > _MAX_LBLOCK:
                                    raise Jpeg2000Error(
                                        "JPEG 2000 contribution length "
                                        "field grows past any "
                                        "code-block size")
                            length_bits = (block.lblock
                                           + passes.bit_length() - 1)
                            length = reader.read_bits(length_bits)
                            block.included_before = True
                            pending.append((
                                subband_index, subband, block_x, block_y,
                                passes, length, first, zero_bitplanes))
                reader.align()
                if style.eph_markers:
                    reader.expect_delimiting(_EPH, "EPH")
                contributions = []
                for (subband_index, subband, block_x, block_y, passes,
                     length, first, zero_bitplanes) in pending:
                    contribution_total += 1
                    if contribution_total > MAX_CONTRIBUTIONS:
                        raise Jpeg2000Error(
                            "JPEG 2000 codestream states more than "
                            f"{MAX_CONTRIBUTIONS} code-block "
                            "contributions")
                    offset = reader.take_bytes(length)
                    x0, y0, x1, y1 = state.geometry.block_bounds(
                        subband, block_x, block_y)
                    contributions.append(CodeBlockContribution(
                        component=component,
                        resolution=resolution,
                        subband=subband.name,
                        precinct=precinct_index,
                        block_x=block_x,
                        block_y=block_y,
                        x0=x0, y0=y0, x1=x1, y1=y1,
                        layer=layer,
                        passes=passes,
                        data_offset=offset,
                        data_length=length,
                        first_inclusion=first,
                        zero_bitplanes=zero_bitplanes,
                    ))
                packets.append(Packet(
                    tile_index=tile_index, layer=layer,
                    resolution=resolution, component=component,
                    precinct=precinct_index, empty=False,
                    contributions=tuple(contributions)))
        if not reader.exhausted():
            raise Jpeg2000Error(
                f"JPEG 2000 tile {tile_index} has packet data left "
                "over after its last packet; the headers do not "
                "account for the tile-part bytes")
    return packets
