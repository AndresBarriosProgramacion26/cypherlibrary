"""PDF text extraction: read a held PDF in place, as plain text.

The reader could open TXT/MD and EPUB in place but handed every PDF
to a download, even though PDF is one of the two focus formats. This
module extracts the text a PDF's pages *show* — the strings in page
content streams, in page-tree order, decoded through each font's
ToUnicode map when the file carries one — and the raster images
each page paints, so the local reader can show the book itself,
scanned pages included. It is deliberately *not* a PDF renderer: no
layout, no links, no annotations, no JavaScript, no actions.
Operators that are not text-showing or image-painting are ignored,
so a hostile book gets no more power than a hostile title: its
words are displayed (escaped by the reader) and its pictures served
as inert raster bytes, never executed. The verified download
remains the way to get the real file for a full reader app.

The file is untrusted input, so extraction is bounded at every step:
object, page, per-stream and total decompressed-byte caps (a
decompression bomb is cut off, not inflated), extracted-text and
character-map caps, and page-tree traversal that cannot loop. One
bad page — an unsupported filter, an oversized stream — is noted and
the rest of the book still reads; only a file that is not a PDF, is
encrypted, or has no readable page tree fails outright. A scanned
PDF (pages are images, no shown text) is not an error: it extracts
to no text, and the reader says so honestly instead of pretending.

Honest limits: text and images inside form XObjects are not
followed, subset fonts without a ToUnicode map decode as
best-effort single-byte text (their glyph codes may not be
characters at all), multi-column layout comes out in content-stream
order, image codecs beyond JPEG (DCTDecode) and raw/Flate samples
(JPEG 2000, JBIG2, CCITT fax, LZW) are not decoded — such an image
is simply not listed — inline images are not read, and nothing
here does OCR. Nothing is extracted to disk and nothing is fetched.
"""

from __future__ import annotations

import base64
import binascii
import re
import struct
import zlib
from dataclasses import dataclass, field

MAX_OBJECTS = 20_000
MAX_PAGES = 2_000
MAX_PAGE_TREE_DEPTH = 50
MAX_STREAM_BYTES = 8 * 1024 * 1024
MAX_TOTAL_STREAM_BYTES = 32 * 1024 * 1024
MAX_TEXT_CHARS = 2_000_000
MAX_CMAP_ENTRIES = 65_536
MAX_ARRAY_ITEMS = 10_000
MAX_STRING_BYTES = 1024 * 1024
# Images mirror the EPUB reader's bounds: a bounded count per book
# and a bounded size per served image, plus dimension/pixel caps so
# a hostile header cannot demand an unbounded decode.
MAX_IMAGES = 200
MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_IMAGE_DIMENSION = 20_000
MAX_IMAGE_PIXELS = 16_000_000

_OBJECT_RE = re.compile(rb"(\d+)\s+(\d+)\s+obj\b")
_REF_RE = re.compile(rb"(\d+)\s+\d+\s+R\b")
_NAME_RE = re.compile(rb"/([^\s/<>\[\](){}%]+)")
_NUMBER_RE = re.compile(rb"[+-]?(?:\d+\.?\d*|\.\d+)")
_WHITESPACE = b"\x00\t\n\x0c\r "
_DELIMITERS = b"()<>[]{}/%"


class PdfTextError(ValueError):
    """The file's text could not be read as a PDF at all."""


@dataclass
class PdfImage:
    """One raster image a page paints, addressed by its index in
    the book (never by an object number or name the book chooses).
    The same image object painted on several pages keeps one index.
    Only images this module can actually serve are listed."""

    index: int
    width: int
    height: int


@dataclass
class PdfPage:
    """One page as plain-text lines plus the raster images it
    paints. ``blocks`` is the page in content-stream order: line
    strings and images interleaved where the page paints them, so
    an illustrated argument reads in order instead of text first,
    pictures after. ``lines`` and ``images`` derive from that
    flow; the images in ``blocks`` are the very objects in
    ``images``. Content-stream order is the order the page draws
    in, which is not always visual position — this is still not
    layout. ``note`` explains a page whose content could not be
    read (unsupported filter, oversized stream, …); the rest of
    the book still reads."""

    number: int
    lines: list[str] = field(default_factory=list)
    note: str = ""
    images: list[PdfImage] = field(default_factory=list)
    blocks: list[str | PdfImage] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.blocks and (self.lines or self.images):
            # A page built by hand (tests, older callers) keeps the
            # old reading shape: its lines, then its images.
            self.blocks = [*self.lines, *self.images]


@dataclass
class PdfText:
    pages: list[PdfPage] = field(default_factory=list)
    truncated: bool = False

    @property
    def has_text(self) -> bool:
        return any(page.lines for page in self.pages)

    @property
    def images(self) -> list[PdfImage]:
        """Every listed image once, in index order."""
        seen: dict[int, PdfImage] = {}
        for page in self.pages:
            for image in page.images:
                seen.setdefault(image.index, image)
        return [seen[index] for index in sorted(seen)]

    @property
    def skipped(self) -> int:
        return sum(1 for page in self.pages if page.note)


class _StreamProblem(Exception):
    """One stream could not be decoded; its page gets a note."""


# ------------------------------------------------------------ objects


@dataclass
class _PdfObject:
    body: bytes  # dictionary / value text before any stream
    stream: bytes | None = None


def _stream_bounds(data: bytes, start: int, body: bytes) -> tuple[bytes, int]:
    """(stream bytes, end position) for a stream starting at ``start``
    (just after the ``stream`` keyword). The dictionary's /Length is
    preferred when it lands on ``endstream`` — stream bytes may
    themselves contain that word — otherwise the first ``endstream``
    wins."""
    pos = start
    if data[pos:pos + 2] == b"\r\n":
        pos += 2
    elif data[pos:pos + 1] in (b"\n", b"\r"):
        pos += 1
    length_match = re.search(rb"/Length\s+(\d+)(?!\s+\d+\s+R)", body)
    if length_match:
        length = int(length_match.group(1))
        end = pos + length
        if 0 <= length <= len(data) and data[end:end + 20].lstrip(
                _WHITESPACE).startswith(b"endstream"):
            return data[pos:end], end
    end = data.find(b"endstream", pos)
    if end == -1:
        return data[pos:], len(data)
    raw = data[pos:end]
    if raw.endswith(b"\r\n"):
        raw = raw[:-2]
    elif raw.endswith((b"\n", b"\r")):
        raw = raw[:-1]
    return raw, end


def _parse_objects(data: bytes) -> dict[int, _PdfObject]:
    """Indirect objects by number, newest definition winning
    (incrementally updated files redefine objects; the last one in
    the file is current). Objects packed in object streams are
    expanded at their stream's position in the file. The cross
    reference table is never trusted — or needed."""
    found: list[tuple[int, int, _PdfObject]] = []
    for match in _OBJECT_RE.finditer(data):
        number = int(match.group(1))
        endobj = data.find(b"endobj", match.end())
        if endobj == -1:
            continue
        chunk = data[match.end():endobj]
        stream_at = chunk.find(b"stream")
        # "endstream" contains "stream"; a real stream keyword is not
        # preceded by "end" and follows the dictionary.
        while stream_at != -1 and chunk[max(0, stream_at - 3):stream_at] == b"end":
            stream_at = chunk.find(b"stream", stream_at + 6)
        if stream_at == -1:
            found.append((match.start(), number, _PdfObject(chunk)))
        else:
            body = chunk[:stream_at]
            raw, _ = _stream_bounds(data, match.end() + stream_at + 6, body)
            found.append((match.start(), number, _PdfObject(body, raw)))
        if len(found) > MAX_OBJECTS:
            break
    objects: dict[int, _PdfObject] = {}
    budget = [MAX_TOTAL_STREAM_BYTES]
    for _, number, obj in sorted(found, key=lambda item: item[0]):
        objects[number] = obj
        if obj.stream is not None and re.search(rb"/Type\s*/ObjStm\b", obj.body):
            for inner_number, inner in _expand_object_stream(obj, budget):
                objects[inner_number] = inner
        if len(objects) > MAX_OBJECTS:
            break
    return objects


def _expand_object_stream(
        obj: _PdfObject, budget: list[int]) -> list[tuple[int, _PdfObject]]:
    """Objects packed inside an object stream (compressed xref-era
    files keep page/font dictionaries there). Header is ``N`` pairs
    of object number and offset; bodies follow at ``/First``."""
    count_match = re.search(rb"/N\s+(\d+)", obj.body)
    first_match = re.search(rb"/First\s+(\d+)", obj.body)
    if not count_match or not first_match:
        return []
    count, first = int(count_match.group(1)), int(first_match.group(1))
    if count > MAX_OBJECTS or first < 0:
        return []
    try:
        decoded = _decode_stream(obj, budget)
    except _StreamProblem:
        return []
    if first > len(decoded):
        return []
    header = decoded[:first].split()
    if len(header) < 2 * count:
        return []
    expanded = []
    for index in range(count):
        try:
            number = int(header[2 * index])
            offset = int(header[2 * index + 1])
        except ValueError:
            continue
        start = first + offset
        if start < first or start > len(decoded):
            continue
        if index + 1 < count:
            try:
                stop = first + int(header[2 * index + 3])
            except ValueError:
                stop = len(decoded)
            stop = min(max(stop, start), len(decoded))
        else:
            stop = len(decoded)
        expanded.append((number, _PdfObject(decoded[start:stop])))
    return expanded


# ------------------------------------------------------------ streams


def _filters(body: bytes) -> list[str]:
    match = re.search(rb"/Filter\s*(\[[^\]]*\]|/[^\s/<>\[\](){}%]+)", body)
    if not match:
        return []
    return [name.decode("latin-1") for name in _NAME_RE.findall(match.group(1))]


def _decode_stream(obj: _PdfObject, budget: list[int]) -> bytes:
    """Decode a stream under the per-stream and total caps. Only the
    filters content streams legitimately use are supported; anything
    else (image codecs, LZW, …) is a per-page note, not a guess."""
    if obj.stream is None:
        raise _StreamProblem("no stream")
    if re.search(rb"/Predictor\s+([2-9]|\d{2,})", obj.body):
        raise _StreamProblem("predicted stream data is not read here")
    data = obj.stream
    cap = min(MAX_STREAM_BYTES, budget[0])
    for name in _filters(obj.body):
        if name in ("FlateDecode", "Fl"):
            data = _inflate(data, cap)
        elif name in ("ASCIIHexDecode", "AHx"):
            digits = re.sub(rb"\s+", b"", data.split(b">", 1)[0])
            if len(digits) % 2:
                digits += b"0"
            try:
                data = bytes.fromhex(digits.decode("ascii"))
            except (ValueError, UnicodeDecodeError) as error:
                raise _StreamProblem("bad ASCIIHex stream") from error
        elif name in ("ASCII85Decode", "A85"):
            try:
                data = base64.a85decode(data, adobe=True)
            except (ValueError, binascii.Error):
                try:
                    data = base64.a85decode(data)
                except (ValueError, binascii.Error) as error:
                    raise _StreamProblem("bad ASCII85 stream") from error
        else:
            raise _StreamProblem(f"unsupported stream filter /{name}")
        if len(data) > cap:
            raise _StreamProblem("stream larger than the reading cap")
    budget[0] -= len(data)
    return data


def _inflate(data: bytes, cap: int) -> bytes:
    for wbits in (zlib.MAX_WBITS, -zlib.MAX_WBITS):
        try:
            inflater = zlib.decompressobj(wbits)
            out = inflater.decompress(data, cap + 1)
        except zlib.error:
            continue
        if len(out) > cap or inflater.unconsumed_tail:
            raise _StreamProblem("stream larger than the reading cap")
        return out
    raise _StreamProblem("corrupt compressed stream")


# ------------------------------------------------------- dictionaries


def _ref_after(body: bytes, key: bytes) -> int | None:
    match = re.search(rb"/" + key + rb"\s+(\d+)\s+\d+\s+R\b", body)
    return int(match.group(1)) if match else None


def _dict_after(body: bytes, key: bytes) -> bytes | None:
    """The balanced ``<< … >>`` dictionary following ``/key``, if the
    value is an inline dictionary rather than a reference."""
    match = re.search(rb"/" + key + rb"\s*<<", body)
    if not match:
        return None
    return _balanced_dict(body, match.end() - 2)


def _balanced_dict(body: bytes, start: int) -> bytes | None:
    depth = 0
    pos = start
    while pos < len(body) - 1:
        pair = body[pos:pos + 2]
        if pair == b"<<":
            depth += 1
            pos += 2
        elif pair == b">>":
            depth -= 1
            pos += 2
            if depth == 0:
                return body[start:pos]
        elif body[pos:pos + 1] == b"(":
            _, pos = _literal_string(body, pos)
        else:
            pos += 1
    return None


def _resolve_dict(objects: dict[int, _PdfObject], body: bytes,
                  key: bytes) -> bytes | None:
    inline = _dict_after(body, key)
    if inline is not None:
        return inline
    ref = _ref_after(body, key)
    if ref is not None and ref in objects:
        return objects[ref].body
    return None


def _refs_after(body: bytes, key: bytes) -> list[int]:
    """References in ``/key [ … ]`` or a single ``/key n g R``."""
    array = re.search(rb"/" + key + rb"\s*\[([^\]]*)\]", body, re.DOTALL)
    if array:
        return [int(n) for n in _REF_RE.findall(array.group(1))]
    ref = _ref_after(body, key)
    return [ref] if ref is not None else []


# ------------------------------------------------------------ ToUnicode


def _cmap(objects: dict[int, _PdfObject], font_body: bytes,
          budget: list[int], cache: dict[int, dict[bytes, str]]) -> dict[bytes, str]:
    """A font's ToUnicode map: shown byte codes to real characters.
    Subset fonts often number their glyphs arbitrarily, so this map
    is the difference between the book's words and noise."""
    ref = _ref_after(font_body, b"ToUnicode")
    if ref is None or ref not in objects:
        return {}
    if ref in cache:
        return cache[ref]
    mapping: dict[bytes, str] = {}
    try:
        text = _decode_stream(objects[ref], budget)
    except _StreamProblem:
        cache[ref] = mapping
        return mapping

    def decode_dst(hex_digits: bytes) -> str:
        raw = bytes.fromhex(hex_digits.decode("ascii"))
        if len(raw) % 2 == 0 and len(raw) >= 2:
            return raw.decode("utf-16-be", errors="replace")
        return raw.decode("latin-1", errors="replace")

    for section in re.findall(rb"beginbfchar(.*?)endbfchar", text, re.DOTALL):
        for src, dst in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", section):
            if len(mapping) >= MAX_CMAP_ENTRIES:
                break
            try:
                mapping[bytes.fromhex(src.decode("ascii"))] = decode_dst(dst)
            except ValueError:
                continue
    for section in re.findall(rb"beginbfrange(.*?)endbfrange", text, re.DOTALL):
        for lo, hi, dst in re.findall(
                rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", section):
            try:
                lo_bytes = bytes.fromhex(lo.decode("ascii"))
                hi_value = int(hi, 16)
                dst_text = decode_dst(dst)
            except ValueError:
                continue
            if not dst_text or len(lo_bytes) > 4:
                continue
            start_value = int.from_bytes(lo_bytes, "big")
            if hi_value - start_value > MAX_CMAP_ENTRIES:
                continue
            for value in range(start_value, hi_value + 1):
                if len(mapping) >= MAX_CMAP_ENTRIES:
                    break
                offset = value - start_value
                mapping[value.to_bytes(len(lo_bytes), "big")] = (
                    dst_text[:-1] + chr(ord(dst_text[-1]) + offset))
        for lo, hi, array in re.findall(
                rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*\[([^\]]*)\]",
                section, re.DOTALL):
            try:
                lo_bytes = bytes.fromhex(lo.decode("ascii"))
            except ValueError:
                continue
            start_value = int.from_bytes(lo_bytes, "big")
            for offset, dst in enumerate(
                    re.findall(rb"<([0-9A-Fa-f]+)>", array)):
                if len(mapping) >= MAX_CMAP_ENTRIES:
                    break
                try:
                    mapping[(start_value + offset).to_bytes(
                        len(lo_bytes), "big")] = decode_dst(dst)
                except (ValueError, OverflowError):
                    continue
    cache[ref] = mapping
    return mapping


def _font_maps(objects: dict[int, _PdfObject], resources: bytes | None,
               budget: list[int],
               cache: dict[int, dict[bytes, str]]) -> dict[str, dict[bytes, str]]:
    """Resource name (``F1``) to ToUnicode map for one page."""
    if not resources:
        return {}
    font_dict = _resolve_dict(objects, resources, b"Font")
    if font_dict is None:
        return {}
    maps: dict[str, dict[bytes, str]] = {}
    for name, ref in re.findall(
            rb"/([^\s/<>\[\](){}%]+)\s+(\d+)\s+\d+\s+R\b", font_dict):
        font = objects.get(int(ref))
        if font is not None:
            maps[_decode_name(name)] = _cmap(objects, font.body, budget, cache)
    # Inline font dictionaries: /F1 << … /ToUnicode n g R … >>
    for name_match in _NAME_RE.finditer(font_dict):
        name = _decode_name(name_match.group(1))
        if name in maps:
            continue
        rest = font_dict[name_match.end():]
        stripped = rest.lstrip()
        inline = _balanced_dict(rest, len(rest) - len(stripped)) \
            if stripped.startswith(b"<<") else None
        if inline is not None:
            maps[name] = _cmap(objects, inline, budget, cache)
    return maps


def _decode_name(raw: bytes) -> str:
    return re.sub(rb"#([0-9A-Fa-f]{2})",
                  lambda m: bytes([int(m.group(1), 16)]), raw).decode(
                      "latin-1", errors="replace")


def _decode_shown(raw: bytes, mapping: dict[bytes, str]) -> str:
    if mapping:
        lengths = sorted({len(code) for code in mapping}, reverse=True)
        out: list[str] = []
        pos = 0
        while pos < len(raw):
            for length in lengths:
                piece = raw[pos:pos + length]
                if piece in mapping:
                    out.append(mapping[piece])
                    pos += length
                    break
            else:
                pos += 1  # unmapped glyph code: skip, never invent
        return "".join(out)
    if raw.startswith(b"\xfe\xff"):
        return raw[2:].decode("utf-16-be", errors="replace")
    # Simple fonts without a map: single-byte, close to WinAnsi.
    return raw.decode("cp1252", errors="replace")


# -------------------------------------------------------- content text


def _literal_string(data: bytes, pos: int) -> tuple[bytes, int]:
    """A PDF literal string at ``pos`` (the opening paren): escapes,
    octal codes, balanced nested parens, line continuations."""
    out = bytearray()
    depth = 1
    pos += 1
    escapes = {ord("n"): 10, ord("r"): 13, ord("t"): 9, ord("b"): 8,
               ord("f"): 12, ord("("): 40, ord(")"): 41, ord("\\"): 92}
    while pos < len(data) and depth:
        byte = data[pos]
        pos += 1
        if byte == 0x5C:  # backslash
            if pos >= len(data):
                break
            nxt = data[pos]
            if nxt in escapes:
                out.append(escapes[nxt])
                pos += 1
            elif 0x30 <= nxt <= 0x37:  # up to three octal digits
                digits = bytes([nxt])
                pos += 1
                while len(digits) < 3 and pos < len(data) \
                        and 0x30 <= data[pos] <= 0x37:
                    digits += bytes([data[pos]])
                    pos += 1
                out.append(int(digits, 8) & 0xFF)
            elif nxt in (10, 13):  # line continuation
                if nxt == 13 and data[pos + 1:pos + 2] == b"\n":
                    pos += 1
                pos += 1
            else:
                out.append(nxt)
                pos += 1
        elif byte == 0x28:
            depth += 1
            out.append(byte)
        elif byte == 0x29:
            depth -= 1
            if depth:
                out.append(byte)
        else:
            out.append(byte)
        if len(out) > MAX_STRING_BYTES:
            break
    return bytes(out), pos


def _tokenize(data: bytes):
    """Content-stream tokens: bytes (strings), lists (arrays),
    floats, ``/name`` strings, and operator words. Dictionaries
    (marked content) collapse to a marker operand."""
    pos = 0
    while pos < len(data):
        byte = data[pos]
        if byte in _WHITESPACE:
            pos += 1
            continue
        if byte == 0x25:  # comment
            end = data.find(b"\n", pos)
            pos = len(data) if end == -1 else end + 1
            continue
        if data[pos:pos + 2] == b"<<":
            depth = 0
            while pos < len(data) - 1:
                if data[pos:pos + 2] == b"<<":
                    depth += 1
                    pos += 2
                elif data[pos:pos + 2] == b">>":
                    depth -= 1
                    pos += 2
                    if depth == 0:
                        break
                elif data[pos:pos + 1] == b"(":
                    _, pos = _literal_string(data, pos)
                else:
                    pos += 1
            yield ("dict", None)
            continue
        if byte == 0x28:
            value, pos = _literal_string(data, pos)
            yield ("string", value)
            continue
        if byte == 0x3C:  # hex string
            end = data.find(b">", pos)
            if end == -1:
                return
            digits = re.sub(rb"\s+", b"", data[pos + 1:end])
            if len(digits) % 2:
                digits += b"0"
            try:
                value = bytes.fromhex(digits.decode("ascii"))
            except (ValueError, UnicodeDecodeError):
                value = b""
            yield ("string", value[:MAX_STRING_BYTES])
            pos = end + 1
            continue
        if byte == 0x5B:  # array
            items = []
            depth = 1
            pos += 1
            while pos < len(data) and depth:
                inner = data[pos]
                if inner in _WHITESPACE:
                    pos += 1
                elif inner == 0x28:
                    value, pos = _literal_string(data, pos)
                    items.append(("string", value))
                elif inner == 0x3C and data[pos:pos + 2] != b"<<":
                    end = data.find(b">", pos)
                    if end == -1:
                        pos = len(data)
                        break
                    digits = re.sub(rb"\s+", b"", data[pos + 1:end])
                    if len(digits) % 2:
                        digits += b"0"
                    try:
                        value = bytes.fromhex(digits.decode("ascii"))
                    except (ValueError, UnicodeDecodeError):
                        value = b""
                    items.append(("string", value[:MAX_STRING_BYTES]))
                    pos = end + 1
                elif inner == 0x5B:
                    depth += 1
                    pos += 1
                elif inner == 0x5D:
                    depth -= 1
                    pos += 1
                else:
                    match = _NUMBER_RE.match(data, pos)
                    if match and match.end() > pos:
                        items.append(("number", float(match.group(0))))
                        pos = match.end()
                    else:
                        pos += 1
                if len(items) > MAX_ARRAY_ITEMS:
                    break
            yield ("array", items)
            continue
        if byte == 0x2F:  # name
            match = _NAME_RE.match(data, pos)
            if match:
                yield ("name", _decode_name(match.group(1)))
                pos = match.end()
                continue
            pos += 1
            continue
        match = _NUMBER_RE.match(data, pos)
        if match and match.end() > pos and (
                match.end() == len(data)
                or data[match.end()] in _WHITESPACE + _DELIMITERS):
            yield ("number", float(match.group(0)))
            pos = match.end()
            continue
        end = pos
        while end < len(data) and data[end] not in _WHITESPACE + _DELIMITERS:
            end += 1
        if end == pos:  # stray delimiter such as ] or >
            pos += 1
            continue
        yield ("operator", data[pos:end].decode("latin-1"))
        pos = end


def _clean_line(value: str) -> str:
    cleaned = "".join(ch if ch.isprintable() else " " for ch in value)
    return " ".join(cleaned.split())


def _page_flow(content: bytes, fonts: dict[str, dict[bytes, str]],
               budget_chars: list[int],
               xobjects: dict[str, int],
               painted: set[int]) -> list[str | int]:
    """One page content stream in drawing order: shown-text lines
    (strings) and painted-image object numbers (ints) interleaved
    where the page paints them. Only text-showing, text-positioning
    and image-painting (``Do``) operators are acted on; every other
    operator (painting, marked content, …) is ignored with its
    operands. An image painted again on the same page keeps its
    first place only, matching the page's image list. The text
    budget stops further lines, never the images: a scanned page
    after the cap still lists its pictures, and the reader's own
    display budget cuts the flow where it runs out."""
    blocks: list[str | int] = []
    current: list[str] = []
    font = ""
    operands: list[tuple[str, object]] = []

    def flush() -> None:
        line = _clean_line("".join(current))
        current.clear()
        if line and budget_chars[0] > 0:
            blocks.append(line[:budget_chars[0]])
            budget_chars[0] -= len(line)

    def show(raw: bytes) -> None:
        if budget_chars[0] <= 0:
            return
        text = _decode_shown(raw, fonts.get(font, {}))
        for index, piece in enumerate(text.split("\n")):
            if index:
                flush()
            current.append(piece)

    for kind, value in _tokenize(content):
        if kind != "operator":
            operands.append((kind, value))
            if len(operands) > 64:
                operands.pop(0)
            continue
        operator = value
        strings = [v for k, v in operands if k == "string"]
        numbers = [v for k, v in operands if k == "number"]
        names = [v for k, v in operands if k == "name"]
        if operator == "Tf" and names:
            font = str(names[-1])
        elif operator == "Tj" and strings:
            show(strings[-1])  # type: ignore[arg-type]
        elif operator in ("'", '"') and strings:
            flush()
            show(strings[-1])  # type: ignore[arg-type]
        elif operator == "TJ":
            arrays = [v for k, v in operands if k == "array"]
            if arrays:
                for item_kind, item in arrays[-1]:  # type: ignore[union-attr]
                    if item_kind == "string":
                        show(item)
                    elif item_kind == "number" and item <= -120:
                        current.append(" ")  # wide kerning gap = word gap
        elif operator in ("Td", "TD"):
            if len(numbers) >= 2 and numbers[-1] != 0:
                flush()
        elif operator in ("T*", "ET"):
            flush()
        elif operator == "Do" and names:
            # The picture sits where the page paints it: any line
            # being drawn ends here, then the image takes its
            # place in the flow. A name that resolves to no
            # XObject, or one already placed on this page, adds
            # nothing (whether it is a servable image at all is
            # decided when the page's images are registered).
            ref = xobjects.get(str(names[-1]))
            if ref is not None and ref not in painted:
                flush()
                painted.add(ref)
                blocks.append(ref)
        operands.clear()
    flush()
    return blocks


# ------------------------------------------------------------- images
#
# A page paints an image by naming an XObject in its resources and
# invoking it (``/Im1 Do``) in the content stream. Only invoked
# images are listed, in invocation order, and only when this module
# can serve them: JPEG streams (DCTDecode) as they are, and raw or
# Flate samples (gray / RGB / CMYK / indexed, 1–16 bits per
# component, PNG/TIFF predictors undone, an SMask kept as alpha)
# re-encoded as PNG here. Everything else — JPEG 2000, JBIG2, CCITT,
# LZW, image masks, inline images, images inside form XObjects —
# is not listed rather than shown broken. Listing reads only the
# image dictionary; the stream is decoded on request, under caps
# derived from the declared dimensions, so a hostile header cannot
# demand more work than the pixel cap allows.

_SIMPLE_FILTERS = {"ASCIIHexDecode", "AHx", "ASCII85Decode", "A85"}
_FLATE_FILTERS = {"FlateDecode", "Fl"}
_JPEG_FILTERS = {"DCTDecode", "DCT"}
_COLOR_COMPONENTS = {
    "DeviceGray": 1, "G": 1,
    "DeviceRGB": 3, "RGB": 3,
    "DeviceCMYK": 4, "CMYK": 4,
}


@dataclass
class _ImageSpec:
    width: int
    height: int
    bits: int
    components: int  # samples per pixel before palette/CMYK mapping
    color_space: str  # gray | rgb | cmyk | indexed
    palette: bytes = b""  # indexed: RGB triples
    invert: bool = False
    filters: list[str] = field(default_factory=list)
    predictor: int = 1


def _int_after(body: bytes, *keys: bytes) -> int | None:
    for key in keys:
        match = re.search(rb"/" + key + rb"(?![A-Za-z0-9])\s+(\d+)", body)
        if match:
            return int(match.group(1))
    return None


def _value_after(body: bytes, key: bytes) -> bytes:
    """The raw value text following ``/key`` (bounded), for the
    small header fields image dictionaries carry."""
    match = re.search(rb"/" + key + rb"(?![A-Za-z0-9])\s*", body)
    if not match:
        return b""
    return body[match.end():match.end() + 4096]


def _decode_parms(
        objects: dict[int, _PdfObject], body: bytes) -> list[bytes | None]:
    """DecodeParms dictionaries aligned with the filter list: an
    inline dictionary, an array of dictionaries/nulls, or a
    reference to either."""
    for key in (b"DecodeParms", b"DP"):
        value = _value_after(body, key)
        if not value:
            continue
        ref = re.match(rb"(\d+)\s+\d+\s+R\b", value)
        if ref:
            target = objects.get(int(ref.group(1)))
            if target is None:
                return []
            value = target.body.lstrip()
        if value.startswith(b"<<"):
            inline = _balanced_dict(value, 0)
            return [inline] if inline else []
        if value.startswith(b"["):
            parms: list[bytes | None] = []
            pos = 1
            while pos < len(value) and value[pos:pos + 1] != b"]":
                if value[pos:pos + 2] == b"<<":
                    inline = _balanced_dict(value, pos)
                    if inline is None:
                        break
                    parms.append(inline)
                    pos += len(inline)
                elif value.startswith(b"null", pos):
                    parms.append(None)
                    pos += 4
                else:
                    pos += 1
                if len(parms) > 16:
                    break
            return parms
        return []
    return []


def _color_space(
        objects: dict[int, _PdfObject],
        body: bytes) -> tuple[str, int, bytes] | None:
    """(kind, components, palette) for an image's /ColorSpace, or
    None for a space this module does not decode (Lab, patterns…)."""
    value = b""
    for key in (b"ColorSpace", b"CS"):
        value = _value_after(body, key)
        if value:
            break
    if not value:
        return None
    ref = re.match(rb"(\d+)\s+\d+\s+R\b", value)
    if ref:
        target = objects.get(int(ref.group(1)))
        if target is None:
            return None
        value = target.body.lstrip()
    name = re.match(rb"/([^\s/<>\[\](){}%]+)", value)
    if name:
        decoded = _decode_name(name.group(1))
        components = _COLOR_COMPONENTS.get(decoded)
        if components is None:
            return None
        kind = {1: "gray", 3: "rgb", 4: "cmyk"}[components]
        return kind, components, b""
    if not value.startswith(b"["):
        return None
    names = [_decode_name(n) for n in _NAME_RE.findall(value)]
    if not names:
        return None
    family = names[0]
    if family in ("ICCBased",):
        profile_ref = _REF_RE.search(value)
        profile = objects.get(int(profile_ref.group(1))) \
            if profile_ref else None
        components = _int_after(profile.body, b"N") if profile else None
        if components not in (1, 3, 4):
            return None
        kind = {1: "gray", 3: "rgb", 4: "cmyk"}[components]
        return kind, components, b""
    if family in ("CalGray",):
        return "gray", 1, b""
    if family in ("CalRGB",):
        return "rgb", 3, b""
    if family in ("Indexed", "I"):
        # [/Indexed base hival lookup]: lookup is a string or a
        # stream of RGB triples (gray base: single bytes, expanded
        # here so serving only ever deals in RGB palettes).
        if len(names) < 2 or names[1] not in _COLOR_COMPONENTS:
            return None
        base_components = _COLOR_COMPONENTS[names[1]]
        if base_components == 4:
            return None
        hival_match = re.search(rb"/(?:Indexed|I)\s+/\S+\s+(\d+)", value)
        if not hival_match:
            return None
        hival = int(hival_match.group(1))
        if hival > 255:
            return None
        lookup = b""
        string_at = value.find(b"(", hival_match.end())
        ref_at = _REF_RE.search(value, hival_match.end())
        if string_at != -1 and (ref_at is None
                                or string_at < ref_at.start()):
            lookup, _ = _literal_string(value, string_at)
        elif value[hival_match.end():].lstrip().startswith(b"<"):
            hex_at = value.find(b"<", hival_match.end())
            hex_end = value.find(b">", hex_at)
            if hex_end == -1:
                return None
            digits = re.sub(rb"\s+", b"", value[hex_at + 1:hex_end])
            if len(digits) % 2:
                digits += b"0"
            try:
                lookup = bytes.fromhex(digits.decode("ascii"))
            except (ValueError, UnicodeDecodeError):
                return None
        elif ref_at:
            target = objects.get(int(ref_at.group(1)))
            if target is None or target.stream is None:
                return None
            try:
                lookup = _decode_stream(
                    target, [(hival + 1) * base_components])
            except _StreamProblem:
                return None
        needed = (hival + 1) * base_components
        if len(lookup) < needed:
            return None
        lookup = lookup[:needed]
        if base_components == 1:
            palette = b"".join(bytes((v, v, v)) for v in lookup)
        else:
            palette = lookup
        return "indexed", 1, palette
    return None


def _image_spec(objects: dict[int, _PdfObject],
                obj: _PdfObject) -> _ImageSpec | None:
    """Whether (and how) an XObject can be served as an image,
    from its dictionary alone. None means: not listed."""
    body = obj.body
    if obj.stream is None:
        return None
    if not re.search(rb"/Subtype\s*/Image\b", body):
        return None
    if re.search(rb"/(?:ImageMask|IM)\s+true\b", body):
        return None  # a stencil, not a picture
    width = _int_after(body, b"Width", b"W")
    height = _int_after(body, b"Height", b"H")
    if not width or not height:
        return None
    if width > MAX_IMAGE_DIMENSION or height > MAX_IMAGE_DIMENSION \
            or width * height > MAX_IMAGE_PIXELS:
        return None
    filters = _filters(body)
    for index, name in enumerate(filters):
        if name in _SIMPLE_FILTERS:
            continue
        if name in _FLATE_FILTERS or name in _JPEG_FILTERS:
            if index != len(filters) - 1:
                return None  # a codec filter is the last step
            continue
        return None  # JPX/JBIG2/CCITT/LZW/…: not decoded here
    if filters and filters[-1] in _JPEG_FILTERS:
        if len(obj.stream) > MAX_IMAGE_BYTES:
            return None
        if len(filters) == 1 and not obj.stream.startswith(b"\xff\xd8"):
            return None  # claimed JPEG, bytes disagree: not listed
        space = _color_space(objects, body)
        components = space[1] if space else 3
        return _ImageSpec(width, height, 8, components, "jpeg",
                          filters=filters)
    space = _color_space(objects, body)
    if space is None:
        return None
    kind, components, palette = space
    bits = _int_after(body, b"BitsPerComponent", b"BPC")
    if bits not in (1, 2, 4, 8, 16):
        return None
    if bits != 8 and kind in ("rgb", "cmyk"):
        return None
    predictor = 1
    if filters and filters[-1] in _FLATE_FILTERS:
        parms = _decode_parms(objects, body)
        flate_parms = parms[-1] if len(parms) == len(filters) else None
        if flate_parms:
            predictor = _int_after(flate_parms, b"Predictor") or 1
            columns = _int_after(flate_parms, b"Columns")
            if columns is not None and columns != width:
                return None
            if predictor not in (1, 2) and not 10 <= predictor <= 15:
                return None
            if predictor == 2 and bits != 8:
                return None
    invert = False
    decode = _value_after(body, b"Decode")
    if decode.startswith(b"[") and kind != "indexed":
        numbers = [float(n) for n in _NUMBER_RE.findall(
            decode[:decode.find(b"]") + 1] if b"]" in decode else decode)]
        if len(numbers) >= 2 and numbers[0] > numbers[1]:
            invert = True
    return _ImageSpec(width, height, bits, components, kind,
                      palette=palette, invert=invert, filters=filters,
                      predictor=predictor)


def _apply_simple_filter(name: str, data: bytes, cap: int) -> bytes:
    if name in ("ASCIIHexDecode", "AHx"):
        digits = re.sub(rb"\s+", b"", data.split(b">", 1)[0])
        if len(digits) % 2:
            digits += b"0"
        try:
            out = bytes.fromhex(digits.decode("ascii"))
        except (ValueError, UnicodeDecodeError) as error:
            raise _StreamProblem("bad ASCIIHex stream") from error
    elif name in ("ASCII85Decode", "A85"):
        try:
            out = base64.a85decode(data, adobe=True)
        except (ValueError, binascii.Error):
            try:
                out = base64.a85decode(data)
            except (ValueError, binascii.Error) as error:
                raise _StreamProblem("bad ASCII85 stream") from error
    else:  # pragma: no cover - callers check the filter list
        raise _StreamProblem(f"unsupported stream filter /{name}")
    if len(out) > cap:
        raise _StreamProblem("stream larger than the reading cap")
    return out


def _unpredict(data: bytes, spec: _ImageSpec) -> bytes:
    """Undo a Flate predictor, returning packed sample rows.
    PNG predictors 10–14 name one filter for every row; whether
    rows also carry a filter byte is decided by the data length,
    which cannot match both shapes."""
    row_bytes = (spec.width * spec.components * spec.bits + 7) // 8
    if spec.predictor == 1:
        rows = data
    elif spec.predictor == 2:  # TIFF horizontal differencing
        rows = bytearray(data[:row_bytes * spec.height])
        step = spec.components
        for y in range(spec.height):
            base = y * row_bytes
            for x in range(step, row_bytes):
                rows[base + x] = (rows[base + x]
                                  + rows[base + x - step]) & 0xFF
        rows = bytes(rows)
    else:
        if len(data) >= (row_bytes + 1) * spec.height:
            prefixed = True
        elif len(data) >= row_bytes * spec.height:
            prefixed = False
        else:
            raise _StreamProblem("image data shorter than its header")
        bytes_per_pixel = max(
            1, (spec.components * spec.bits + 7) // 8)
        out = bytearray()
        previous = bytearray(row_bytes)
        pos = 0
        for _ in range(spec.height):
            if prefixed:
                filter_type = data[pos]
                pos += 1
            else:
                filter_type = spec.predictor - 10
            row = bytearray(data[pos:pos + row_bytes])
            pos += row_bytes
            if filter_type == 0:
                pass
            elif filter_type == 1:  # Sub
                for x in range(bytes_per_pixel, row_bytes):
                    row[x] = (row[x] + row[x - bytes_per_pixel]) & 0xFF
            elif filter_type == 2:  # Up
                for x in range(row_bytes):
                    row[x] = (row[x] + previous[x]) & 0xFF
            elif filter_type == 3:  # Average
                for x in range(row_bytes):
                    left = row[x - bytes_per_pixel] \
                        if x >= bytes_per_pixel else 0
                    row[x] = (row[x] + (left + previous[x]) // 2) & 0xFF
            elif filter_type == 4:  # Paeth
                for x in range(row_bytes):
                    left = row[x - bytes_per_pixel] \
                        if x >= bytes_per_pixel else 0
                    up = previous[x]
                    up_left = previous[x - bytes_per_pixel] \
                        if x >= bytes_per_pixel else 0
                    estimate = left + up - up_left
                    distances = (abs(estimate - left), abs(estimate - up),
                                 abs(estimate - up_left))
                    predictor_byte = (left, up, up_left)[
                        distances.index(min(distances))]
                    row[x] = (row[x] + predictor_byte) & 0xFF
            else:
                raise _StreamProblem("bad PNG row filter in image data")
            out += row
            previous = row
        rows = bytes(out)
    if len(rows) < row_bytes * spec.height:
        raise _StreamProblem("image data shorter than its header")
    return rows[:row_bytes * spec.height]


def _samples(rows: bytes, spec: _ImageSpec) -> bytes:
    """Packed rows to 8-bit samples: sub-byte values scaled up,
    16-bit values reduced to their high byte, inverted ranges
    flipped. Indexed samples stay palette indices."""
    row_bytes = (spec.width * spec.components * spec.bits + 7) // 8
    per_row = spec.width * spec.components
    if spec.bits == 8:
        samples = bytearray()
        for y in range(spec.height):
            samples += rows[y * row_bytes:y * row_bytes + per_row]
    elif spec.bits == 16:
        samples = bytearray()
        for y in range(spec.height):
            row = rows[y * row_bytes:(y + 1) * row_bytes]
            samples += row[0:per_row * 2:2]
    else:
        samples = bytearray()
        mask = (1 << spec.bits) - 1
        scale = 255 // mask
        for y in range(spec.height):
            row = rows[y * row_bytes:(y + 1) * row_bytes]
            produced = 0
            for byte in row:
                for shift in range(8 - spec.bits, -1, -spec.bits):
                    if produced >= per_row:
                        break
                    value = (byte >> shift) & mask
                    samples.append(value if spec.color_space == "indexed"
                                   else value * scale)
                    produced += 1
    if spec.invert:
        samples = bytearray(255 - value for value in samples)
    return bytes(samples)


def _png(width: int, height: int, color_type: int, rows: bytes) -> bytes:
    """A minimal PNG: filter-0 rows, one IDAT. ``rows`` is packed
    samples without filter bytes."""
    stride = len(rows) // height
    raw = b"".join(b"\x00" + rows[y * stride:(y + 1) * stride]
                   for y in range(height))

    def chunk(kind: bytes, payload: bytes) -> bytes:
        return (struct.pack(">I", len(payload)) + kind + payload
                + struct.pack(">I", binascii.crc32(kind + payload)
                              & 0xFFFFFFFF))

    header = struct.pack(">IIBBBBB", width, height, 8, color_type,
                         0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(raw, 6))
            + chunk(b"IEND", b""))


def _image_rows(objects: dict[int, _PdfObject], obj: _PdfObject,
                spec: _ImageSpec) -> bytes:
    """8-bit samples for a raw/Flate image, decoded under a cap
    derived from its declared dimensions."""
    row_bytes = (spec.width * spec.components * spec.bits + 7) // 8
    cap = (row_bytes + 1) * spec.height
    data = obj.stream or b""
    for name in spec.filters:
        if name in _SIMPLE_FILTERS:
            data = _apply_simple_filter(name, data, cap)
        elif name in _FLATE_FILTERS:
            data = _inflate(data, cap)
    return _samples(_unpredict(data, spec), spec)


def _serve_image(objects: dict[int, _PdfObject],
                 obj: _PdfObject) -> tuple[bytes, str] | None:
    spec = _image_spec(objects, obj)
    if spec is None:
        return None
    try:
        if spec.color_space == "jpeg":
            data = obj.stream or b""
            for name in spec.filters[:-1]:
                data = _apply_simple_filter(name, data, MAX_IMAGE_BYTES)
            if len(data) > MAX_IMAGE_BYTES \
                    or not data.startswith(b"\xff\xd8") \
                    or b"\xff\xd9" not in data[-1024:]:
                return None  # claimed JPEG, bytes disagree
            return data, "image/jpeg"
        samples = _image_rows(objects, obj, spec)
    except _StreamProblem:
        return None
    # An SMask of matching size becomes the alpha channel; a broken
    # one is ignored rather than taking the picture down with it.
    alpha = b""
    smask_ref = _ref_after(obj.body, b"SMask")
    if smask_ref is not None and smask_ref in objects:
        mask_obj = objects[smask_ref]
        mask_spec = _image_spec(objects, mask_obj)
        if mask_spec is not None and mask_spec.color_space == "gray" \
                and mask_spec.width == spec.width \
                and mask_spec.height == spec.height:
            try:
                alpha = _image_rows(objects, mask_obj, mask_spec)
            except _StreamProblem:
                alpha = b""
    if spec.color_space == "indexed":
        palette = spec.palette
        rgb = bytearray()
        for index in samples:
            at = index * 3
            rgb += palette[at:at + 3] if at + 3 <= len(palette) \
                else b"\x00\x00\x00"
        samples = bytes(rgb)
        kind = "rgb"
    elif spec.color_space == "cmyk":
        rgb = bytearray()
        for at in range(0, len(samples), 4):
            c, m, y, k = samples[at:at + 4]
            rgb += bytes(((255 - c) * (255 - k) // 255,
                          (255 - m) * (255 - k) // 255,
                          (255 - y) * (255 - k) // 255))
        samples = bytes(rgb)
        kind = "rgb"
    else:
        kind = spec.color_space
    channels = 1 if kind == "gray" else 3
    if alpha and len(alpha) == spec.width * spec.height:
        merged = bytearray()
        for pixel in range(spec.width * spec.height):
            merged += samples[pixel * channels:(pixel + 1) * channels]
            merged.append(alpha[pixel])
        samples = bytes(merged)
        color_type = 4 if kind == "gray" else 6
    else:
        color_type = 0 if kind == "gray" else 2
    png = _png(spec.width, spec.height, color_type, samples)
    if len(png) > MAX_IMAGE_BYTES:
        return None
    return png, "image/png"


def _xobject_refs(objects: dict[int, _PdfObject],
                  resources: bytes | None) -> dict[str, int]:
    """The page's XObject names mapped to object numbers."""
    if not resources:
        return {}
    xobjects = _resolve_dict(objects, resources, b"XObject")
    if xobjects is None:
        return {}
    return {
        _decode_name(name): int(ref)
        for name, ref in re.findall(
            rb"/([^\s/<>\[\](){}%]+)\s+(\d+)\s+\d+\s+R\b", xobjects)
    }


def _page_image_refs(
        objects: dict[int, _PdfObject], resources: bytes | None,
        contents: list[bytes]) -> list[int]:
    """Object numbers of the images one page paints, in invocation
    order, each once. An image sitting in resources but never
    painted is not shown; a name painted but missing is skipped."""
    by_name = _xobject_refs(objects, resources)
    refs: list[int] = []
    for content in contents:
        # Tokenized, not pattern-matched: a shown string that
        # merely mentions ``/Foto Do`` paints nothing and must
        # not list the image.
        names: list[str] = []
        for kind, value in _tokenize(content):
            if kind == "name":
                names.append(str(value))
            elif kind == "operator":
                if value == "Do" and names:
                    ref = by_name.get(names[-1])
                    if ref is not None and ref not in refs:
                        refs.append(ref)
                names.clear()
    return refs


# -------------------------------------------------------------- pages


def _page_order(objects: dict[int, _PdfObject],
                data: bytes) -> list[tuple[int, bytes | None]]:
    """(page object number, inherited resources) in reading order,
    by walking the page tree from the catalog. Falls back to page
    objects in number order when the tree cannot be found."""
    root_refs = [int(n) for n in re.findall(
        rb"/Root\s+(\d+)\s+\d+\s+R\b", data)]
    catalog = None
    for ref in reversed(root_refs):
        if ref in objects:
            catalog = objects[ref].body
            break
    if catalog is None:
        for obj in objects.values():
            if re.search(rb"/Type\s*/Catalog\b", obj.body):
                catalog = obj.body
                break
    pages_ref = _ref_after(catalog, b"Pages") if catalog else None
    ordered: list[tuple[int, bytes | None]] = []
    if pages_ref is not None:
        visited: set[int] = set()

        def walk(ref: int, inherited: bytes | None, depth: int) -> None:
            if ref in visited or depth > MAX_PAGE_TREE_DEPTH \
                    or len(ordered) >= MAX_PAGES:
                return
            visited.add(ref)
            obj = objects.get(ref)
            if obj is None:
                return
            resources = _resolve_dict(objects, obj.body, b"Resources") \
                or inherited
            kids = _refs_after(obj.body, b"Kids")
            if kids and not re.search(rb"/Type\s*/Page(?![a-zA-Z])", obj.body):
                for kid in kids:
                    walk(kid, resources, depth + 1)
            else:
                ordered.append((ref, resources))

        walk(pages_ref, None, 0)
    if not ordered:
        ordered = [
            (number, None) for number in sorted(objects)
            if re.search(rb"/Type\s*/Page(?![a-zA-Z])", objects[number].body)
        ][:MAX_PAGES]
    return ordered


def _open_pdf(data: bytes) -> tuple[dict[int, _PdfObject],
                                      list[tuple[int, bytes | None]]]:
    if b"%PDF-" not in data[:1024]:
        raise PdfTextError("not a PDF (no %PDF- header)")
    objects = _parse_objects(data)
    if not objects:
        raise PdfTextError("no readable objects in this PDF")
    for obj in objects.values():
        if re.search(rb"/Encrypt\s+\d+\s+\d+\s+R\b", obj.body):
            raise PdfTextError("this PDF is encrypted")
    if re.search(rb"trailer\s*<<[^>]*?/Encrypt\s+\d+\s+\d+\s+R\b",
                 data, re.DOTALL):
        raise PdfTextError("this PDF is encrypted")
    ordered = _page_order(objects, data)
    if not ordered:
        raise PdfTextError("no readable pages in this PDF")
    return objects, ordered


def _assign_page_images(
        objects: dict[int, _PdfObject], resources: bytes | None,
        contents: list[bytes], registry: dict[int, PdfImage],
        result: PdfText) -> dict[int, PdfImage]:
    """The page's listed images by object number, registering new
    ones in book order under the per-book cap (past it, pages keep
    their text and the result is marked truncated). Registration
    follows invocation order over the whole page, independent of
    the text budget, so the index an image is listed under is the
    index :func:`extract_pdf_image` re-derives for it."""
    images: dict[int, PdfImage] = {}
    for ref in _page_image_refs(objects, resources, contents):
        if ref in registry:
            images[ref] = registry[ref]
            continue
        if len(registry) >= MAX_IMAGES:
            result.truncated = True
            continue
        target = objects.get(ref)
        spec = _image_spec(objects, target) if target else None
        if spec is None:
            continue
        image = PdfImage(index=len(registry), width=spec.width,
                         height=spec.height)
        registry[ref] = image
        images[ref] = image
    return images


def extract_pdf_text(data: bytes) -> PdfText:
    """Pages of plain text (and the raster images each page
    paints) from PDF bytes. Raises :class:`PdfTextError` only when
    the file is not a PDF, is encrypted, or has no readable pages;
    a page that cannot be read is noted and the rest still reads,
    and a scanned PDF returns pages with images and no text rather
    than an error."""
    objects, ordered = _open_pdf(data)
    budget = [MAX_TOTAL_STREAM_BYTES]
    budget_chars = [MAX_TEXT_CHARS]
    cmap_cache: dict[int, dict[bytes, str]] = {}
    image_registry: dict[int, PdfImage] = {}
    result = PdfText()
    for index, (number, inherited) in enumerate(ordered, start=1):
        page = PdfPage(number=index)
        obj = objects[number]
        resources = _resolve_dict(objects, obj.body, b"Resources") or inherited
        fonts = _font_maps(objects, resources, budget, cmap_cache)
        notes = []
        contents: list[bytes] = []
        raw_blocks: list[str | int] = []
        painted: set[int] = set()
        xobjects = _xobject_refs(objects, resources)
        for ref in _refs_after(obj.body, b"Contents"):
            content_obj = objects.get(ref)
            if content_obj is None or content_obj.stream is None:
                notes.append("a content stream is missing")
                continue
            try:
                content = _decode_stream(content_obj, budget)
            except _StreamProblem as problem:
                notes.append(str(problem))
                if "cap" in str(problem):
                    result.truncated = True
                continue
            contents.append(content)
            raw_blocks.extend(_page_flow(
                content, fonts, budget_chars, xobjects, painted))
        if budget_chars[0] <= 0:
            result.truncated = True
        # Registration sees every painted image on the page, even
        # past the text budget, so listed indices are exactly the
        # ones extract_pdf_image re-derives. The flow then keeps
        # only the images that proved servable, in place; an
        # unservable or over-cap painting vanishes from the flow
        # and the text order around it is intact.
        by_ref = _assign_page_images(
            objects, resources, contents, image_registry, result)
        page.blocks = [
            block if isinstance(block, str) else by_ref[block]
            for block in raw_blocks
            if isinstance(block, str) or block in by_ref
        ]
        # Belt and braces: a registered image the flow somehow
        # did not place still belongs to the page, appended in
        # invocation order rather than listed nowhere — an index
        # extract_pdf_image can serve must be one the page shows.
        placed = {id(block) for block in page.blocks
                  if not isinstance(block, str)}
        for image in by_ref.values():
            if id(image) not in placed:
                page.blocks.append(image)
        page.lines = [b for b in page.blocks if isinstance(b, str)]
        page.images = [b for b in page.blocks
                       if not isinstance(b, str)]
        if notes and not page.lines:
            page.note = "; ".join(sorted(set(notes)))
        elif notes:
            page.note = "part of this page could not be read: " + \
                "; ".join(sorted(set(notes)))
        result.pages.append(page)
    if len(ordered) >= MAX_PAGES:
        result.truncated = True
    return result


def extract_pdf_image(data: bytes, index: int) -> tuple[bytes, str] | None:
    """One listed image's bytes and media type, by the index
    :func:`extract_pdf_text` assigned it. JPEG streams are served
    as they are (after their magic bytes agree); raw/Flate samples
    are re-encoded as PNG. None when the index names no listed
    image or the stream does not decode as its header claims —
    the listing is re-derived from the same bytes, so an index can
    never be talked into naming an arbitrary object."""
    if index < 0 or index >= MAX_IMAGES:
        return None
    try:
        objects, ordered = _open_pdf(data)
    except PdfTextError:
        return None
    budget = [MAX_TOTAL_STREAM_BYTES]
    registry: dict[int, PdfImage] = {}
    sink = PdfText()
    for number, inherited in ordered:
        obj = objects[number]
        resources = _resolve_dict(objects, obj.body, b"Resources") \
            or inherited
        contents: list[bytes] = []
        for ref in _refs_after(obj.body, b"Contents"):
            content_obj = objects.get(ref)
            if content_obj is None or content_obj.stream is None:
                continue
            try:
                contents.append(_decode_stream(content_obj, budget))
            except _StreamProblem:
                continue
        _assign_page_images(objects, resources, contents, registry, sink)
        for ref, image in registry.items():
            if image.index == index:
                return _serve_image(objects, objects[ref])
    return None
