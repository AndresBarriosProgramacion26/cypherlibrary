"""JPEG 2000 (ITU-T T.800) codestream parsing for PDF images.

A PDF ``JPXDecode`` stream carries either a raw JPEG 2000
codestream or the JP2 file format wrapping one. This module is the
first slice of decoding it: it unwraps the JP2 boxes, parses and
validates the codestream main header (SIZ, COD/COC, QCD/QCC, RGN,
POC and the informational markers) and walks the tile-parts
(SOT … SOD …) so later slices can decode packets against a header
that is already known to be structurally sound and bounded.

Pixel decoding (packet headers, EBCOT tier-1, the wavelet
transform) is not here yet; a stream this module accepts is
well-formed, not yet readable as an image, and callers must not
list it as one.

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
    """Walk the superbox jp2h for the colr box; other sub-boxes
    (ihdr, bpcc, pclr, cmap, cdef, res) are length-checked and
    skipped — SIZ in the codestream is the authority this module
    validates against."""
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
