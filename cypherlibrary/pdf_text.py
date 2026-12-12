"""PDF text extraction: read a held PDF in place, as plain text.

The reader could open TXT/MD and EPUB in place but handed every PDF
to a download, even though PDF is one of the two focus formats. This
module extracts the text a PDF's pages *show* — the strings in page
content streams, in page-tree order, decoded through each font's
ToUnicode map when the file carries one — so the local reader can
show the book itself. It is deliberately *not* a PDF renderer: no
layout, no images, no links, no annotations, no JavaScript, no
actions. Operators that are not text-showing are ignored, so a
hostile book gets no more power than a hostile title: its words are
displayed (escaped by the reader), never executed. The verified
download remains the way to get the real file for a full reader app.

The file is untrusted input, so extraction is bounded at every step:
object, page, per-stream and total decompressed-byte caps (a
decompression bomb is cut off, not inflated), extracted-text and
character-map caps, and page-tree traversal that cannot loop. One
bad page — an unsupported filter, an oversized stream — is noted and
the rest of the book still reads; only a file that is not a PDF, is
encrypted, or has no readable page tree fails outright. A scanned
PDF (pages are images, no shown text) is not an error: it extracts
to no text, and the reader says so honestly instead of pretending.

Honest limits: text drawn inside form XObjects is not followed,
subset fonts without a ToUnicode map decode as best-effort
single-byte text (their glyph codes may not be characters at all),
multi-column layout comes out in content-stream order, and nothing
here does OCR. Nothing is extracted to disk and nothing is fetched.
"""

from __future__ import annotations

import base64
import binascii
import re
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

_OBJECT_RE = re.compile(rb"(\d+)\s+(\d+)\s+obj\b")
_REF_RE = re.compile(rb"(\d+)\s+\d+\s+R\b")
_NAME_RE = re.compile(rb"/([^\s/<>\[\](){}%]+)")
_NUMBER_RE = re.compile(rb"[+-]?(?:\d+\.?\d*|\.\d+)")
_WHITESPACE = b"\x00\t\n\x0c\r "
_DELIMITERS = b"()<>[]{}/%"


class PdfTextError(ValueError):
    """The file's text could not be read as a PDF at all."""


@dataclass
class PdfPage:
    """One page as plain-text lines. ``note`` explains a page whose
    content could not be read (unsupported filter, oversized
    stream, …); the rest of the book still reads."""

    number: int
    lines: list[str] = field(default_factory=list)
    note: str = ""


@dataclass
class PdfText:
    pages: list[PdfPage] = field(default_factory=list)
    truncated: bool = False

    @property
    def has_text(self) -> bool:
        return any(page.lines for page in self.pages)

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


def _page_lines(content: bytes, fonts: dict[str, dict[bytes, str]],
                budget_chars: list[int]) -> list[str]:
    """Shown text of one page content stream, line by line. Only
    text-showing and text-positioning operators are acted on; every
    other operator (painting, images, marked content, …) is ignored
    with its operands."""
    lines: list[str] = []
    current: list[str] = []
    font = ""
    operands: list[tuple[str, object]] = []

    def flush() -> None:
        line = _clean_line("".join(current))
        current.clear()
        if line and budget_chars[0] > 0:
            lines.append(line[:budget_chars[0]])
            budget_chars[0] -= len(line)

    def show(raw: bytes) -> None:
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
        operands.clear()
        if budget_chars[0] <= 0:
            break
    flush()
    return lines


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


def extract_pdf_text(data: bytes) -> PdfText:
    """Pages of plain text from PDF bytes. Raises
    :class:`PdfTextError` only when the file is not a PDF, is
    encrypted, or has no readable pages; a page that cannot be read
    is noted and the rest still reads, and a scanned PDF returns
    pages with no text rather than an error."""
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
    budget = [MAX_TOTAL_STREAM_BYTES]
    budget_chars = [MAX_TEXT_CHARS]
    cmap_cache: dict[int, dict[bytes, str]] = {}
    result = PdfText()
    for index, (number, inherited) in enumerate(ordered, start=1):
        page = PdfPage(number=index)
        obj = objects[number]
        resources = _resolve_dict(objects, obj.body, b"Resources") or inherited
        fonts = _font_maps(objects, resources, budget, cmap_cache)
        notes = []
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
            page.lines.extend(_page_lines(content, fonts, budget_chars))
            if budget_chars[0] <= 0:
                result.truncated = True
                break
        if notes and not page.lines:
            page.note = "; ".join(sorted(set(notes)))
        elif notes:
            page.note = "part of this page could not be read: " + \
                "; ".join(sorted(set(notes)))
        result.pages.append(page)
        if budget_chars[0] <= 0:
            result.truncated = True
            break
    if len(ordered) >= MAX_PAGES:
        result.truncated = True
    return result
