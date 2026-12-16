"""PDF text extraction: read a held PDF in place, as plain text.

The reader could open TXT/MD and EPUB in place but handed every PDF
to a download, even though PDF is one of the two focus formats. This
module extracts the text a PDF's pages *show* — the strings in page
content streams, in page-tree order, decoded through each font's
ToUnicode map when the file carries one — the raster images
each page paints, the document outline (bookmarks), and the link
annotations that jump *inside* the book, so the local reader can
show the book itself, scanned pages included, and let a reader
follow a table of contents or a cross-reference to its page. It is
deliberately *not* a PDF renderer: no layout, no JavaScript, no
actions. A link survives vetting only as the number of a page in
this book's own page tree (a ``/Dest`` or a ``/GoTo`` action,
including through a named destination); a URI, Launch,
RemoteGoTo, JavaScript, or any other action is not clickable and
its target string is never even kept in the extracted data, so a
hostile book cannot turn the reader into a signpost. Operators
that are not text-showing or image-painting are ignored, so a
hostile book gets no more power than a hostile title: its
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
order, image codecs beyond JPEG (DCTDecode), CCITT fax,
raw/Flate/LZW samples, JBIG2 generic regions (MMR or
arithmetic-coded) and the JPEG 2000 subset ``jpeg2000_decode``
names (LRCP/RLCP progression, no POC, packed headers,
tile-header overrides or segment-splitting code-block styles,
no JP2 palette/component mapping) are decoded; the symbol-coded
parts of JBIG2 are not — such an image is simply not listed —
and nothing here does OCR. Inline images
(``BI`` … ``ID`` … ``EI`` in a content stream) are read like
image XObjects, under the same caps; because inline data has no
declared length, its end is accepted only where the bytes decode
as the dictionary claims, so image bytes that merely contain
the letters ``EI`` do not end the picture early or leak into the
page text. A link annotation carries no text and this module
recovers no rectangle, so links are listed by the page they jump
to, not shown where the book places them, and a jump lands on the
target page, not at an exact spot on it; outline entries whose
destination does not vet to a page of this book are dropped, and
external links are dropped entirely, target and all. Nothing is
extracted to disk and nothing is fetched.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import re
import struct
import zlib
from dataclasses import dataclass, field

from .ccitt import CcittError, decode_ccitt
from .jbig2 import Jbig2Error, decode_jbig2
from .jpeg2000 import Jpeg2000Error
from .jpeg2000_decode import decode_jpeg2000, inspect_jpeg2000

MAX_OBJECTS = 20_000
MAX_PAGES = 2_000
MAX_PAGE_TREE_DEPTH = 50
MAX_STREAM_BYTES = 8 * 1024 * 1024
# Object parsing is linear and its retained copies are budgeted: a
# dictionary/body past the per-object cap, a raw stream past twice
# the decoded cap (ASCIIHex is the widest encoding read), or objects
# past the total retained budget are skipped, so thousands of fake
# headers sharing one long tail cannot each copy that tail.
MAX_OBJECT_BODY_BYTES = 1024 * 1024
MAX_RAW_STREAM_BYTES = 2 * MAX_STREAM_BYTES + 64 * 1024
MAX_TOTAL_OBJECT_BYTES = 128 * 1024 * 1024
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
# Links and outline mirror the EPUB reader's link bound: a bounded
# count per book, a bounded annotation scan per page, and bounded
# outline size/depth/title, so a hostile link or bookmark tree
# cannot make extraction (or the reader page) unbounded.
MAX_LINKS = 5_000
MAX_ANNOTATIONS_PER_PAGE = 1_000
MAX_OUTLINE_ENTRIES = 2_000
MAX_OUTLINE_DEPTH = 20
MAX_OUTLINE_TITLE = 500
MAX_NAMED_DESTINATIONS = 10_000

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
class PdfLink:
    """One link annotation that jumps inside the book.
    ``target_page`` is the 1-based number of a page in this book's
    own page tree, resolved and vetted by
    :func:`extract_pdf_text` — the only target the reader may
    render as clickable, as an anchor it builds from that number.
    Nothing else about the annotation survives: no rectangle (so
    no placement), no label (annotations carry no text), and above
    all no raw destination or action — a URI/Launch/RemoteGoTo/
    JavaScript action produces no ``PdfLink`` at all, and its
    target string is never kept."""

    target_page: int


@dataclass
class PdfOutlineEntry:
    """One document-outline (bookmark) entry: the book's own
    ``title`` (untrusted, like a catalog title — the reader
    escapes it), the 1-based ``page`` it jumps to, vetted exactly
    as a link target is, and its nesting ``depth`` (0 at the top
    level). An entry whose destination does not vet to a page of
    this book is dropped rather than shown unclickable."""

    title: str
    page: int
    depth: int = 0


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
    # Internal links on this page, in annotation order, one per
    # distinct target page: without a rectangle or label, two
    # links to the same page are indistinguishable here.
    links: list[PdfLink] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.blocks and (self.lines or self.images):
            # A page built by hand (tests, older callers) keeps the
            # old reading shape: its lines, then its images.
            self.blocks = [*self.lines, *self.images]


@dataclass
class PdfText:
    pages: list[PdfPage] = field(default_factory=list)
    truncated: bool = False
    # The document outline in reading (preorder) order, flat with
    # a depth per entry; empty when the book carries none that
    # vets to its own pages.
    outline: list[PdfOutlineEntry] = field(default_factory=list)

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


def _bounded_int(digits: bytes) -> int | None:
    """An integer a hostile file states, or ``None`` when it states
    more digits than any object number, length, or count here can
    use — converting thousands of digits raises instead of refusing."""
    if len(digits) > 10:
        return None
    return int(digits)


def _stream_bounds(data: bytes, start: int, body: bytes) -> tuple[bytes, int]:
    """(stream bytes, end position) for a stream starting at ``start``
    (just after the ``stream`` keyword). The dictionary's /Length is
    preferred when it lands on ``endstream`` — stream bytes may
    themselves contain that word — otherwise the first ``endstream``
    wins. A raw stream past ``MAX_RAW_STREAM_BYTES`` is returned
    empty rather than copied or truncated: nothing that large can
    decode or be served under the caps, and a truncated prefix must
    never pass as the whole picture or page."""
    pos = start
    if data[pos:pos + 2] == b"\r\n":
        pos += 2
    elif data[pos:pos + 1] in (b"\n", b"\r"):
        pos += 1
    length_match = re.search(rb"/Length\s+(\d+)(?!\s+\d+\s+R)", body)
    if length_match:
        length = _bounded_int(length_match.group(1))
        if length is not None:
            end = pos + length
            if end <= len(data) and data[end:end + 20].lstrip(
                    _WHITESPACE).startswith(b"endstream"):
                if length > MAX_RAW_STREAM_BYTES:
                    return b"", end
                return data[pos:end], end
    end = data.find(b"endstream", pos)
    if end == -1:
        end = len(data)
        raw_end = end
    else:
        raw_end = end
        if data[raw_end - 2:raw_end] == b"\r\n":
            raw_end -= 2
        elif data[raw_end - 1:raw_end] in (b"\n", b"\r"):
            raw_end -= 1
    if raw_end - pos > MAX_RAW_STREAM_BYTES:
        return b"", end
    return data[pos:raw_end], end


def _parse_objects(data: bytes) -> dict[int, _PdfObject]:
    """Indirect objects by number, newest definition winning
    (incrementally updated files redefine objects; the last one in
    the file is current). Objects packed in object streams are
    expanded at their stream's position in the file. The cross
    reference table is never trusted — or needed."""
    found: list[tuple[int, int, _PdfObject]] = []
    retained = 0
    # One forward scan for ``endobj`` shared by every header: asking
    # the file again from each header made thousands of fake headers
    # before one long tail rescan (and copy) that tail each time.
    endobjs = re.finditer(rb"endobj", data)
    next_endobj = next((m.start() for m in endobjs), None)
    streams = re.finditer(rb"stream", data)
    next_stream = next((m.start() for m in streams), None)
    for match in _OBJECT_RE.finditer(data):
        while next_endobj is not None and next_endobj < match.end():
            next_endobj = next((m.start() for m in endobjs), None)
        if next_endobj is None:
            break
        number = _bounded_int(match.group(1))
        if number is None or _bounded_int(match.group(2)) is None:
            continue
        body_start = match.end()
        while next_stream is not None and next_stream < body_start:
            next_stream = next((m.start() for m in streams), None)
        # The dictionary precedes any stream, so the stream keyword
        # counts only inside the body cap; a body longer than the
        # cap with no stream in it is skipped, never copied.
        window_end = min(next_endobj, body_start + MAX_OBJECT_BODY_BYTES)
        stream_at = next_stream if next_stream is not None and \
            next_stream + 6 <= window_end else -1
        # "endstream" contains "stream"; a real stream keyword is not
        # preceded by "end" and follows the dictionary.
        while stream_at != -1 and \
                data[max(body_start, stream_at - 3):stream_at] == b"end":
            next_stream = next((m.start() for m in streams), None)
            stream_at = next_stream if next_stream is not None and \
                next_stream + 6 <= window_end else -1
        if stream_at == -1:
            if next_endobj - body_start > MAX_OBJECT_BODY_BYTES:
                continue
            obj = _PdfObject(data[body_start:next_endobj])
        else:
            body = data[body_start:stream_at]
            raw, _ = _stream_bounds(data, stream_at + 6, body)
            obj = _PdfObject(body, raw)
        retained += len(obj.body) + len(obj.stream or b"")
        if retained > MAX_TOTAL_OBJECT_BYTES:
            break
        found.append((match.start(), number, obj))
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
    count = _bounded_int(count_match.group(1))
    first = _bounded_int(first_match.group(1))
    if count is None or first is None or count > MAX_OBJECTS:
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


def _early_change(body: bytes) -> int:
    """The LZW ``/EarlyChange`` value stated inline, default 1 (the
    PDF default). Anything but 0 or 1 is a corrupt claim, refused
    rather than guessed at."""
    match = re.search(rb"/EarlyChange\s+(-?\d+)", body)
    if not match:
        return 1
    value = int(match.group(1))
    if value not in (0, 1):
        raise _StreamProblem("bad LZW EarlyChange value")
    return value


def _lzw_decode(data: bytes, cap: int, early_change: int = 1) -> bytes:
    """Decode a PDF LZWDecode stream under an output cap.

    Codes are packed most-significant-bit first, starting at 9 bits
    and growing to 12; 256 clears the table, 257 ends the data, and
    the first free code is 258. ``early_change`` 1 (the PDF and TIFF
    convention) widens codes one entry before the table fills the
    current width; 0 widens exactly when it fills. A code naming an
    entry the table does not hold yet — other than the one entry
    being built right now, the classic repeated-pattern case — is
    corrupt, as is a first code after a clear that is not a literal
    byte. Output past ``cap`` is refused, never truncated into a
    silently wrong page or picture."""
    out = bytearray()
    table: list[bytes | None] = [bytes((value,)) for value in range(256)]
    table += [None, None]  # 256 clear, 257 end of data
    code_width = 9
    next_code = 258
    previous: bytes | None = None
    accumulator = 0
    held_bits = 0
    pos = 0
    while True:
        while held_bits < code_width and pos < len(data):
            accumulator = (accumulator << 8) | data[pos]
            held_bits += 8
            pos += 1
        if held_bits < code_width:
            break  # ran out of bits; padding after end-of-data, or
            # a truncated stream whose partial output is all we have
        held_bits -= code_width
        code = (accumulator >> held_bits) & ((1 << code_width) - 1)
        accumulator &= (1 << held_bits) - 1 if held_bits else 0
        if code == 256:
            table = [bytes((value,)) for value in range(256)]
            table += [None, None]
            code_width = 9
            next_code = 258
            previous = None
            continue
        if code == 257:
            break
        if previous is None:
            if code >= 256:
                raise _StreamProblem("corrupt LZW stream")
            entry = table[code]
            assert entry is not None
            out += entry
            if len(out) > cap:
                raise _StreamProblem("stream larger than the reading cap")
            previous = entry
            continue
        if code < len(table) and table[code] is not None:
            entry = table[code]
            assert entry is not None
        elif code == next_code:
            entry = previous + previous[:1]
        else:
            raise _StreamProblem("corrupt LZW stream")
        out += entry
        if len(out) > cap:
            raise _StreamProblem("stream larger than the reading cap")
        if next_code < 4096:
            built = previous + entry[:1]
            if next_code == len(table):
                table.append(built)
            else:
                table[next_code] = built
            next_code += 1
            if code_width < 12 \
                    and next_code == (1 << code_width) - early_change:
                code_width += 1
        previous = entry
    return bytes(out)


def _decode_stream(obj: _PdfObject, budget: list[int],
                   objects: dict[int, _PdfObject] | None = None) -> bytes:
    """Decode a stream under the per-stream and total caps. Only the
    filters content streams legitimately use are supported; anything
    else (image codecs, …) is a per-page note, not a guess."""
    if obj.stream is None:
        raise _StreamProblem("no stream")
    if re.search(rb"/Predictor\s+([2-9]|\d{2,})", obj.body):
        raise _StreamProblem("predicted stream data is not read here")
    data = obj.stream
    cap = min(MAX_STREAM_BYTES, budget[0])
    filters = _filters(obj.body)
    parms = _decode_parms(objects, obj.body) if objects else []
    for index, name in enumerate(filters):
        if name in ("FlateDecode", "Fl"):
            data = _inflate(data, cap)
        elif name in ("LZWDecode", "LZW"):
            # DecodeParms may live in another object; when they do,
            # EarlyChange is read from there, not defaulted.
            stated = parms[index] if index < len(parms) else None
            data = _lzw_decode(
                data, cap,
                _early_change(stated if stated else obj.body))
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


# ------------------------------------------- links and outline
#
# Link annotations and the document outline are dictionaries, not
# content streams, so they are read with a small bounded value
# parser (dictionaries, arrays, names, strings, numbers,
# references) rather than pattern matching: a string that merely
# mentions ``/Dest`` is a string, never a destination. Vetting is
# the whole point, mirroring the EPUB reader's links: a destination
# counts only when it resolves — directly, through a ``/GoTo``
# action, or through a named destination — to a page object in
# this book's own page tree (or an in-range page number). Every
# other action (URI, Launch, RemoteGoTo, JavaScript, …) is
# ignored without its target ever being copied into the extracted
# data; only the vetted page number survives.

_MAX_PARSE_ITEMS = 100_000
_MAX_PARSE_DEPTH = 32
_MAX_PARSE_STRING = 16 * 1024
_DEST_FIT_TYPES = {
    "XYZ", "Fit", "FitH", "FitV", "FitR", "FitB", "FitBH", "FitBV",
}


@dataclass(frozen=True)
class _Ref:
    number: int


class _Name(str):
    """A PDF name object (``/GoTo``), distinct from a string."""


class _Keyword(str):
    """A bare keyword (``true`` is handled; anything else)."""


class _ValueProblem(Exception):
    """One dictionary value could not be parsed within bounds."""


class _ValueParser:
    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0
        self.items = 0

    def _skip(self) -> None:
        data = self.data
        while self.pos < len(data):
            byte = data[self.pos]
            if byte in _WHITESPACE:
                self.pos += 1
            elif byte == 0x25:  # comment
                end = data.find(b"\n", self.pos)
                self.pos = len(data) if end == -1 else end + 1
            else:
                return

    def parse(self, depth: int = 0):
        self.items += 1
        if self.items > _MAX_PARSE_ITEMS or depth > _MAX_PARSE_DEPTH:
            raise _ValueProblem("value past the parsing cap")
        self._skip()
        data = self.data
        if self.pos >= len(data):
            raise _ValueProblem("value missing")
        pair = data[self.pos:self.pos + 2]
        if pair == b"<<":
            return self._dict(depth)
        byte = data[self.pos]
        if byte == 0x5B:  # [
            return self._array(depth)
        if byte == 0x28:  # (
            value, self.pos = _literal_string(data, self.pos)
            return value[:_MAX_PARSE_STRING]
        if byte == 0x3C:  # <hex string>
            end = data.find(b">", self.pos,
                            self.pos + 2 * _MAX_PARSE_STRING + 2)
            if end == -1:
                raise _ValueProblem("unterminated hex string")
            digits = re.sub(rb"\s+", b"", data[self.pos + 1:end])
            if not re.fullmatch(rb"[0-9A-Fa-f]*", digits):
                raise _ValueProblem("bad hex string")
            if len(digits) % 2:
                digits += b"0"
            self.pos = end + 1
            return bytes.fromhex(digits.decode("ascii"))
        if byte == 0x2F:  # /name
            match = _NAME_RE.match(data, self.pos)
            if not match:
                raise _ValueProblem("bad name")
            self.pos = match.end()
            return _Name(_decode_name(match.group(1)))
        number = _NUMBER_RE.match(data, self.pos)
        if number and number.end() > self.pos:
            text = number.group(0)
            if len(text) > 18:
                raise _ValueProblem("number past the parsing cap")
            self.pos = number.end()
            if b"." not in text:
                value = int(text)
                # ``n g R`` is a reference, not two numbers.
                ref = re.match(rb"\s+(\d{1,18})\s+R(?![A-Za-z0-9])",
                               data[self.pos:])
                if ref and value >= 0:
                    self.pos += ref.end()
                    return _Ref(value)
                return value
            return float(text)
        end = self.pos
        while end < len(data) and data[end] not in _WHITESPACE + _DELIMITERS:
            end += 1
        if end == self.pos:
            raise _ValueProblem("value not understood")
        word = data[self.pos:end].decode("latin-1")
        self.pos = end
        if word == "true":
            return True
        if word == "false":
            return False
        if word == "null":
            return None
        return _Keyword(word)

    def _dict(self, depth: int) -> dict:
        self.pos += 2
        result: dict[str, object] = {}
        while True:
            self._skip()
            if self.data[self.pos:self.pos + 2] == b">>":
                self.pos += 2
                return result
            key = self.parse(depth + 1)
            if not isinstance(key, _Name):
                raise _ValueProblem("dictionary key is not a name")
            result[str(key)] = self.parse(depth + 1)

    def _array(self, depth: int) -> list:
        self.pos += 1
        result = []
        while True:
            self._skip()
            if self.pos >= len(self.data):
                raise _ValueProblem("unterminated array")
            if self.data[self.pos:self.pos + 1] == b"]":
                self.pos += 1
                return result
            result.append(self.parse(depth + 1))


def _parse_value(data: bytes):
    """The first PDF value in ``data``, or None when it cannot be
    parsed within bounds. Trailing bytes (a stream dictionary's
    ``stream`` keyword, say) are not this parser's business."""
    try:
        return _ValueParser(data).parse()
    except _ValueProblem:
        return None


# PDFDocEncoding where it differs from Latin-1 (the encoding of
# text strings such as outline titles when they are not UTF-16).
_PDFDOC_SPECIALS = {
    0x18: "\u02d8", 0x19: "\u02c7", 0x1A: "\u02c6", 0x1B: "\u02d9",
    0x1C: "\u02dd", 0x1D: "\u02db", 0x1E: "\u02da", 0x1F: "\u02dc",
    0x80: "\u2022", 0x81: "\u2020", 0x82: "\u2021", 0x83: "\u2026",
    0x84: "\u2014", 0x85: "\u2013", 0x86: "\u0192", 0x87: "\u2044",
    0x88: "\u2039", 0x89: "\u203a", 0x8A: "\u2212", 0x8B: "\u2030",
    0x8C: "\u201e", 0x8D: "\u201c", 0x8E: "\u201d", 0x8F: "\u2018",
    0x90: "\u2019", 0x91: "\u201a", 0x92: "\u2122", 0x93: "\ufb01",
    0x94: "\ufb02", 0x95: "\u0141", 0x96: "\u0152", 0x97: "\u0160",
    0x98: "\u0178", 0x99: "\u017d", 0x9A: "\u0131", 0x9B: "\u0142",
    0x9C: "\u0153", 0x9D: "\u0161", 0x9E: "\u017e", 0xA0: "\u20ac",
    0x7F: "\ufffd", 0x9F: "\ufffd", 0xAD: "\ufffd",
}


def _decode_text_string(raw: bytes) -> str:
    """A PDF text string: UTF-16BE/LE with a byte-order mark, else
    PDFDocEncoding."""
    if raw.startswith(b"\xfe\xff"):
        return raw[2:].decode("utf-16-be", errors="replace")
    if raw.startswith(b"\xff\xfe"):
        return raw[2:].decode("utf-16-le", errors="replace")
    return "".join(_PDFDOC_SPECIALS.get(byte, chr(byte)) for byte in raw)


class _LinkContext:
    """What destination vetting needs: the objects, which object
    numbers are pages of this book (and their 1-based numbers),
    and the named destinations, collected once per book."""

    def __init__(self, objects: dict[int, _PdfObject],
                 page_numbers: dict[int, int],
                 catalog: dict | None):
        self.objects = objects
        self.page_numbers = page_numbers
        self.page_count = len(page_numbers)
        self._parsed: dict[int, object] = {}
        self.named: dict[bytes, object] = {}
        if catalog is not None:
            self._collect_named(catalog)

    def deref(self, value):
        """Follow references to the value they name (bounded,
        loop-safe); None when a reference names nothing readable."""
        seen: set[int] = set()
        while isinstance(value, _Ref):
            if value.number in seen:
                return None
            seen.add(value.number)
            if value.number not in self._parsed:
                obj = self.objects.get(value.number)
                self._parsed[value.number] = \
                    _parse_value(obj.body) if obj is not None else None
            value = self._parsed[value.number]
        return value

    def _collect_named(self, catalog: dict) -> None:
        # Legacy form first: catalog /Dests, a dictionary keyed by
        # name. The name tree below is the modern form and wins a
        # duplicate name.
        legacy = self.deref(catalog.get("Dests"))
        if isinstance(legacy, dict):
            for key, value in legacy.items():
                if len(self.named) >= MAX_NAMED_DESTINATIONS:
                    break
                self.named[key.encode("latin-1", "ignore")] = value
        names = self.deref(catalog.get("Names"))
        if not isinstance(names, dict) or "Dests" not in names:
            return
        # Name tree: nodes carry /Names [key value …] pairs and
        # /Kids subtrees. Walked iteratively, each referenced node
        # once, depth- and count-bounded; a malformed node costs
        # only its own entries.
        stack = [(names["Dests"], 0)]
        visited: set[int] = set()
        nodes = 0
        while stack and nodes <= MAX_NAMED_DESTINATIONS:
            node, depth = stack.pop()
            if isinstance(node, _Ref):
                if node.number in visited:
                    continue
                visited.add(node.number)
            node = self.deref(node)
            if not isinstance(node, dict) or depth > MAX_OUTLINE_DEPTH:
                continue
            nodes += 1
            pairs = self.deref(node.get("Names"))
            if isinstance(pairs, list):
                for index in range(0, len(pairs) - 1, 2):
                    key, value = pairs[index], pairs[index + 1]
                    if isinstance(key, bytes):
                        if len(self.named) >= MAX_NAMED_DESTINATIONS \
                                and key not in self.named:
                            break
                        self.named[key] = value
            kids = self.deref(node.get("Kids"))
            if isinstance(kids, list):
                for kid in kids[:MAX_NAMED_DESTINATIONS]:
                    stack.append((kid, depth + 1))

    def resolve_dest(self, value, depth: int = 0,
                     seen: frozenset = frozenset()) -> int | None:
        """A destination vetted to a 1-based page number of this
        book, or None. Accepts an explicit destination array
        (``[page /XYZ …]``, ``[page /Fit]``, or a 0-based page
        number in place of the page), a named destination (string
        or name), and a dictionary wrapping one in ``/D`` — each
        possibly behind a reference. Anything else, including a
        page object outside this book's page tree, is None."""
        if depth > 10:
            return None
        if isinstance(value, _Ref):
            if value.number in seen:
                return None
            return self.resolve_dest(
                self.deref(value), depth + 1, seen | {value.number})
        if isinstance(value, dict):
            if "D" in value:
                return self.resolve_dest(value["D"], depth + 1, seen)
            return None
        if isinstance(value, (bytes, _Name)):
            key = value if isinstance(value, bytes) \
                else value.encode("latin-1", "ignore")
            if key in self.named:
                return self.resolve_dest(
                    self.named[key], depth + 1, seen)
            return None
        if isinstance(value, list):
            if not value:
                return None
            if len(value) > 1:
                fit = self.deref(value[1])
                if not (isinstance(fit, _Name)
                        and str(fit) in _DEST_FIT_TYPES):
                    return None
            first = value[0]
            if isinstance(first, _Ref):
                return self.page_numbers.get(first.number)
            if isinstance(first, int) and not isinstance(first, bool):
                if 0 <= first < self.page_count:
                    return first + 1
            return None
        return None

    def dest_from(self, holder: dict) -> int | None:
        """The vetted page a link annotation or outline entry
        jumps to: its ``/Dest``, else a ``/GoTo`` action's ``/D``.
        A holder with a ``/Dest`` is judged by that alone, and an
        action of any other kind — URI, Launch, RemoteGoTo,
        JavaScript, … — is not a destination here at all: its
        target is never read into the result."""
        if "Dest" in holder:
            return self.resolve_dest(holder["Dest"])
        action = self.deref(holder.get("A"))
        if isinstance(action, dict):
            kind = self.deref(action.get("S"))
            if isinstance(kind, _Name) and str(kind) == "GoTo" \
                    and "D" in action:
                return self.resolve_dest(action["D"])
        return None


def _page_links(context: _LinkContext, page_body: bytes,
                total: list[int], result: PdfText) -> list[PdfLink]:
    """The page's internal links, in annotation order, one per
    distinct target page. Only ``/Subtype /Link`` annotations are
    considered; a malformed annotation is skipped and the rest
    still read."""
    page = _parse_value(page_body)
    if not isinstance(page, dict):
        return []
    annotations = context.deref(page.get("Annots"))
    if not isinstance(annotations, list):
        return []
    if len(annotations) > MAX_ANNOTATIONS_PER_PAGE:
        result.truncated = True
        annotations = annotations[:MAX_ANNOTATIONS_PER_PAGE]
    links: list[PdfLink] = []
    seen_refs: set[int] = set()
    seen_targets: set[int] = set()
    for item in annotations:
        if isinstance(item, _Ref):
            if item.number in seen_refs:
                continue
            seen_refs.add(item.number)
        annotation = context.deref(item)
        if not isinstance(annotation, dict):
            continue
        subtype = context.deref(annotation.get("Subtype"))
        if not (isinstance(subtype, _Name) and str(subtype) == "Link"):
            continue
        target = context.dest_from(annotation)
        if target is None or target in seen_targets:
            continue
        if total[0] >= MAX_LINKS:
            result.truncated = True
            break
        total[0] += 1
        seen_targets.add(target)
        links.append(PdfLink(target_page=target))
    return links


def _outline(context: _LinkContext, catalog: dict | None,
             result: PdfText) -> list[PdfOutlineEntry]:
    """The document outline, flattened in reading order. Walked
    iteratively (entry, then its children, then its next sibling)
    with each referenced entry visited once, so a hostile
    ``/Next`` or ``/First`` loop ends instead of spinning; count
    and depth are capped. An entry with no readable title or no
    destination vetting to this book's pages is dropped, but its
    children and siblings are still walked."""
    if catalog is None:
        return []
    root = context.deref(catalog.get("Outlines"))
    if not isinstance(root, dict) or "First" not in root:
        return []
    entries: list[PdfOutlineEntry] = []
    visited_refs: set[int] = set()
    visited_inline: set[int] = set()
    stack: list[tuple[object, int]] = [(root["First"], 0)]
    while stack:
        if len(entries) >= MAX_OUTLINE_ENTRIES:
            result.truncated = True
            break
        value, depth = stack.pop()
        if isinstance(value, _Ref):
            if value.number in visited_refs:
                continue
            visited_refs.add(value.number)
        entry = context.deref(value)
        if not isinstance(entry, dict):
            continue
        if id(entry) in visited_inline:
            continue
        visited_inline.add(id(entry))
        # Sibling first onto the stack, then children, so children
        # are read before the sibling: preorder, as printed.
        if "Next" in entry:
            stack.append((entry["Next"], depth))
        if "First" in entry:
            if depth < MAX_OUTLINE_DEPTH:
                stack.append((entry["First"], depth + 1))
            else:
                result.truncated = True
        title_value = context.deref(entry.get("Title"))
        if not isinstance(title_value, bytes):
            continue
        title = _clean_line(
            _decode_text_string(title_value))[:MAX_OUTLINE_TITLE]
        page = context.dest_from(entry)
        if not title or page is None:
            continue
        entries.append(PdfOutlineEntry(title=title, page=page,
                                       depth=depth))
    return entries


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
        text = _decode_stream(objects[ref], budget, objects)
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
        word = data[pos:end].decode("latin-1")
        if word == "BI":
            # An inline image: its dictionary and raw bytes are
            # not operators, and tokenizing the bytes as if they
            # were could invent text or paint an image the page
            # never paints. The whole construct is one token.
            image, pos = _parse_inline_image(data, end)
            yield ("inline_image", image)
            continue
        yield ("operator", word)
        pos = end


# Inline images (BI … ID … EI) carry their dictionary in the
# content stream, with abbreviated keys, and their bytes with no
# declared length. The dictionary is translated to the equivalent
# image-XObject dictionary (whitelisted keys only, so a stray
# /SMask reference or /Length cannot smuggle anything in) and the
# result goes through exactly the XObject vetting and serving
# path. Finding where the bytes end is the delicate part: EI
# preceded by whitespace ends the data, but the data may contain
# that pattern itself, so a candidate end is believed only when
# the bytes up to it actually decode as the dictionary claims
# (the same check serving performs). An image this module cannot
# decode at all (an unsupported codec, over the caps) is
# skipped to the first candidate end and not listed; a decodable
# claim whose bytes never validate is likewise not listed.
_INLINE_KEYS = {
    b"W": b"Width", b"Width": b"Width",
    b"H": b"Height", b"Height": b"Height",
    b"BPC": b"BitsPerComponent", b"BitsPerComponent": b"BitsPerComponent",
    b"CS": b"ColorSpace", b"ColorSpace": b"ColorSpace",
    b"F": b"Filter", b"Filter": b"Filter",
    b"DP": b"DecodeParms", b"DecodeParms": b"DecodeParms",
    b"D": b"Decode", b"Decode": b"Decode",
    b"IM": b"ImageMask", b"ImageMask": b"ImageMask",
    b"I": b"Interpolate", b"Interpolate": b"Interpolate",
    # A colour-key /Mask array only: an inline dictionary cannot
    # carry an indirect reference, and a stated reference breaks
    # the dictionary parse, so no stencil can be smuggled in.
    b"Mask": b"Mask",
}
_MAX_INLINE_DICT_BYTES = 128 * 1024
_MAX_INLINE_VALUE_BYTES = 64 * 1024
_MAX_INLINE_ENTRIES = 32
_MAX_INLINE_EI_CANDIDATES = 64


def _skip_space_and_comments(data: bytes, pos: int) -> int:
    while pos < len(data):
        if data[pos] in _WHITESPACE:
            pos += 1
        elif data[pos] == 0x25:  # comment
            end = data.find(b"\n", pos)
            pos = len(data) if end == -1 else end + 1
        else:
            break
    return pos


def _scan_inline_value(data: bytes, pos: int) -> tuple[bytes, int] | None:
    """One inline-image dictionary value as raw bytes, bounded:
    a name, number, boolean, string, hex string, array, or
    dictionary. The raw span is re-emitted into the translated
    dictionary, so it is captured by structure, never by
    pattern-matching across a value boundary."""
    pos = _skip_space_and_comments(data, pos)
    if pos >= len(data):
        return None
    start = pos
    if data[pos:pos + 2] == b"<<":
        balanced = _balanced_dict(data, pos)
        if balanced is None:
            return None
        pos += len(balanced)
    elif data[pos:pos + 1] == b"[":
        depth = 0
        while pos < len(data):
            pair = data[pos:pos + 2]
            if pair == b"<<":
                balanced = _balanced_dict(data, pos)
                if balanced is None:
                    return None
                pos += len(balanced)
            elif data[pos:pos + 1] == b"(":
                _, pos = _literal_string(data, pos)
            elif data[pos:pos + 1] == b"<":
                end = data.find(b">", pos)
                if end == -1:
                    return None
                pos = end + 1
            elif data[pos:pos + 1] == b"[":
                depth += 1
                if depth > 8:
                    return None
                pos += 1
            elif data[pos:pos + 1] == b"]":
                depth -= 1
                pos += 1
                if depth == 0:
                    break
            else:
                pos += 1
            if pos - start > _MAX_INLINE_VALUE_BYTES:
                return None
        if depth != 0:
            return None
    elif data[pos:pos + 1] == b"(":
        _, pos = _literal_string(data, pos)
    elif data[pos:pos + 1] == b"<":
        end = data.find(b">", pos)
        if end == -1:
            return None
        pos = end + 1
    elif data[pos:pos + 1] == b"/":
        match = _NAME_RE.match(data, pos)
        if match is None:
            return None
        pos = match.end()
    else:
        match = _NUMBER_RE.match(data, pos)
        if match and match.end() > pos:
            pos = match.end()
        else:
            word = re.match(rb"true|false|null(?![A-Za-z0-9])",
                            data[pos:])
            if word is None:
                return None
            pos += word.end()
    if pos - start > _MAX_INLINE_VALUE_BYTES:
        return None
    return data[start:pos], pos


def _ei_candidates(data: bytes, start: int):
    """Positions of EI markers that could end inline image data
    starting at ``start``: preceded by whitespace (which is not
    part of the data) and followed by whitespace, a delimiter,
    or the end of the stream."""
    pos = start
    tried = 0
    while tried < _MAX_INLINE_EI_CANDIDATES:
        found = data.find(b"EI", pos)
        if found == -1:
            return
        after = found + 2
        if found > start and data[found - 1] in _WHITESPACE and (
                after >= len(data)
                or data[after] in _WHITESPACE + _DELIMITERS):
            tried += 1
            yield found
        pos = found + 1


def _parse_inline_image(
        data: bytes, pos: int) -> tuple[_PdfObject | None, int]:
    """Parse one inline image after its BI operator: the
    translated image object (or None when it is not listed) and
    the position just past EI, so the tokenizer resumes on real
    operators whatever the image bytes contained."""
    entries: dict[bytes, bytes] = {}
    dict_start = pos
    while True:
        pos = _skip_space_and_comments(data, pos)
        if pos - dict_start > _MAX_INLINE_DICT_BYTES \
                or len(entries) > _MAX_INLINE_ENTRIES:
            break
        if data[pos:pos + 2] == b"ID" and (
                pos + 2 >= len(data)
                or data[pos + 2] in _WHITESPACE):
            # ID is followed by a single whitespace character
            # (a CRLF pair counts as one) that is not data.
            start = pos + 2
            if data[start:start + 2] == b"\r\n":
                start += 2
            elif start < len(data) and data[start] in _WHITESPACE:
                start += 1
            else:
                break
            body = b"<< /Subtype /Image " + b" ".join(
                b"/" + key + b" " + value
                for key, value in entries.items()) + b" >>"
            first_end = None
            for candidate in _ei_candidates(data, start):
                if first_end is None:
                    first_end = candidate + 2
                image = _PdfObject(body, data[start:candidate - 1])
                if _image_spec({}, image) is None:
                    if b"JPXDecode" in body:
                        # A JPX spec parses the codestream header,
                        # so a candidate end inside the data fails
                        # the spec (its tile-part lengths run past
                        # the candidate) while the real end passes
                        # it: keep hunting, bounded by the candidate
                        # cap, rather than dropping the picture.
                        continue
                    # Not decodable here at all: skip the bytes
                    # and list nothing, rather than hunting for
                    # a later EI through data we cannot check.
                    return None, candidate + 2
                if _serve_image({}, image) is not None:
                    return image, candidate + 2
            # No candidate decoded as claimed (or no EI at all):
            # list nothing, and resume after the first EI if
            # there was one so the rest of the page still reads.
            return None, first_end if first_end is not None else len(data)
        key_match = _NAME_RE.match(data, pos)
        if key_match is None:
            break
        scanned = _scan_inline_value(data, key_match.end())
        if scanned is None:
            break
        value, pos = scanned
        key = _INLINE_KEYS.get(key_match.group(1))
        if key is not None:
            entries[key] = value
    # A malformed dictionary: skip to the first EI marker so the
    # image bytes are never tokenized as page content.
    for candidate in _ei_candidates(data, pos):
        return None, candidate + 2
    return None, len(data)


def _inline_key(image: _PdfObject) -> tuple[str, str]:
    """An inline image's registry key: its dictionary and bytes
    hashed, so the same inline image painted again (on this page
    or another) keeps one index, exactly as a reused XObject
    does, and the key is re-derived identically when serving."""
    digest = hashlib.sha256(
        image.body + b"\x00" + (image.stream or b"")).hexdigest()
    return ("inline", digest)


def _clean_line(value: str) -> str:
    cleaned = "".join(ch if ch.isprintable() else " " for ch in value)
    return " ".join(cleaned.split())


def _page_flow(content: bytes, fonts: dict[str, dict[bytes, str]],
               budget_chars: list[int],
               xobjects: dict[str, int],
               painted: set) -> list:
    """One page content stream in drawing order: shown-text lines
    (strings) and painted-image keys (an XObject reference or an
    inline image's hash) interleaved
    where the page paints them. Only text-showing, text-positioning
    and image-painting (``Do``) operators are acted on; every other
    operator (painting, marked content, …) is ignored with its
    operands. An image painted again on the same page keeps its
    first place only, matching the page's image list. The text
    budget stops further lines, never the images: a scanned page
    after the cap still lists its pictures, and the reader's own
    display budget cuts the flow where it runs out."""
    blocks: list = []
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
        if kind == "inline_image":
            if value is not None:
                key = _inline_key(value)  # type: ignore[arg-type]
                if key not in painted:
                    flush()
                    painted.add(key)
                    blocks.append(key)
            operands.clear()
            continue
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
            key = ("xobject", ref)
            if ref is not None and key not in painted:
                flush()
                painted.add(key)
                blocks.append(key)
        operands.clear()
    flush()
    return blocks


# ------------------------------------------------------------- images
#
# A page paints an image by naming an XObject in its resources and
# invoking it (``/Im1 Do``) in the content stream, or inline
# (``BI`` … ``ID`` … ``EI``) in the stream itself. Only painted
# images are listed, in painting order, and only when this module
# can serve them: JPEG streams (DCTDecode) as they are, CCITT fax
# (Group 3 1D/2D and Group 4, the usual scanned-page encoding),
# JPEG 2000 (JPXDecode, the subset jpeg2000_decode names), and
# raw or Flate or LZW samples (gray / RGB / CMYK / indexed, 1–16
# bits per component, PNG/TIFF predictors undone, an SMask kept as
# alpha) re-encoded as PNG here. A painted image mask (the
# one-bit stencil a scanned page is often stored as) is served
# the same way, black where the stencil paints and transparent
# where it does not, and an explicit /Mask stencil on a picture
# becomes its alpha; the fill colour a stencil was painted with
# is not recovered, so the marks are black. Everything else —
# JBIG2 beyond generic regions, images inside form
# XObjects — is not listed rather than shown broken. JBIG2 generic
# regions, MMR or arithmetic-coded, decode like the
# CCITT scans; T.88 stores 1 for black where PDF stores 0, and the
# filter turns it round, so a black JBIG2 pixel is sample 0 before
# the /Decode range applies. Listing
# reads only the
# image dictionary — plus, for JPXDecode, the codestream header,
# whose dimensions and colour declaration the dictionary may
# omit or contradict — and the stream is decoded on request,
# under caps derived from the declared dimensions, so a hostile
# header cannot demand more work than the pixel cap allows.

_SIMPLE_FILTERS = {"ASCIIHexDecode", "AHx", "ASCII85Decode", "A85"}
_FLATE_FILTERS = {"FlateDecode", "Fl"}
_LZW_FILTERS = {"LZWDecode", "LZW"}
_JPEG_FILTERS = {"DCTDecode", "DCT"}
_CCITT_FILTERS = {"CCITTFaxDecode", "CCF"}
_JBIG2_FILTERS = {"JBIG2Decode"}
_JPX_FILTERS = {"JPXDecode"}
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
    early_change: int = 1
    ccitt_k: int = 0
    ccitt_columns: int = 0
    ccitt_black_is_1: bool = False
    ccitt_end_of_line: bool = False
    ccitt_byte_align: bool = False
    mask: bool = False  # an ImageMask stencil, not a picture
    jbig2_globals: bytes = b""  # decoded /JBIG2Globals stream
    # JPXDecode: codestream component indices in colour order,
    # the opacity component when /SMaskInData asks for it (and
    # whether the colour samples are premultiplied by it), and
    # whether the colour planes are sYCC awaiting conversion.
    jpx_colour: tuple[int, ...] = ()
    jpx_alpha: int | None = None
    jpx_premultiplied: bool = False
    jpx_sycc: bool = False
    # A colour-key /Mask: per-component (min, max) in raw sample
    # values; a pixel inside every range is not painted.
    color_key: tuple[tuple[int, int], ...] = ()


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
                    target, [(hival + 1) * base_components], objects)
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


def _bool_after(body: bytes, key: bytes, default: bool) -> bool | None:
    match = re.search(rb"/" + key + rb"(?![A-Za-z0-9])\s+(true|false)\b",
                      body)
    if match:
        return match.group(1) == b"true"
    if re.search(rb"/" + key + rb"(?![A-Za-z0-9])\s+\S", body):
        return None  # stated, but not a boolean: refuse the image
    return default


def _ccitt_spec(objects: dict[int, _PdfObject], body: bytes,
                width: int, height: int, filters: list[str],
                stream_bytes: int,
                mask: bool = False) -> _ImageSpec | None:
    """A CCITTFaxDecode image's spec from its DecodeParms, or None
    when the header claims something this module does not decode:
    not bilevel, a colour space other than gray (or none stated),
    or columns demanding more pixels than the cap allows."""
    if stream_bytes > MAX_IMAGE_BYTES:
        return None
    bits = _int_after(body, b"BitsPerComponent", b"BPC")
    if bits not in (None, 1):
        return None
    space = _color_space(objects, body)
    if space is not None and space[0] != "gray":
        return None
    parms = _decode_parms(objects, body)
    codec_parms = parms[-1] if len(parms) == len(filters) else None
    k = 0
    columns = 1728
    black_is_1 = False
    end_of_line = False
    byte_align = False
    if codec_parms:
        stated_k = re.search(rb"/K(?![A-Za-z0-9])\s+(-?\d+)",
                             codec_parms)
        if stated_k:
            k = int(stated_k.group(1))
        stated_columns = _int_after(codec_parms, b"Columns")
        if stated_columns is not None:
            columns = stated_columns
        black_is_1 = _bool_after(codec_parms, b"BlackIs1", False)
        end_of_line = _bool_after(codec_parms, b"EndOfLine", False)
        byte_align = _bool_after(codec_parms, b"EncodedByteAlign",
                                 False)
        if None in (black_is_1, end_of_line, byte_align):
            return None
    if columns <= 0 or columns > MAX_IMAGE_DIMENSION \
            or columns * height > MAX_IMAGE_PIXELS:
        return None
    invert = False
    decode = _value_after(body, b"Decode")
    if decode.startswith(b"["):
        numbers = [float(n) for n in _NUMBER_RE.findall(
            decode[:decode.find(b"]") + 1] if b"]" in decode else decode)]
        if len(numbers) >= 2 and numbers[0] > numbers[1]:
            invert = True
    return _ImageSpec(width, height, 1, 1, "gray", invert=invert,
                      filters=filters, ccitt_k=k,
                      ccitt_columns=columns,
                      ccitt_black_is_1=bool(black_is_1),
                      ccitt_end_of_line=bool(end_of_line),
                      ccitt_byte_align=bool(byte_align), mask=mask)


def _jbig2_spec(objects: dict[int, _PdfObject], body: bytes,
                width: int, height: int, filters: list[str],
                stream_bytes: int,
                mask: bool = False) -> _ImageSpec | None:
    """A JBIG2Decode image's spec, or None when the header claims
    something this module does not decode: not bilevel, a colour
    space other than gray (or none stated), or a /JBIG2Globals
    reference that does not resolve to a decodable stream under
    the image cap. Whether the segments themselves decode (MMR
    generic regions only, for now) is decided when served, as with
    a CCITT stream that turns out not to decode as claimed."""
    if stream_bytes > MAX_IMAGE_BYTES:
        return None
    bits = _int_after(body, b"BitsPerComponent", b"BPC")
    if bits not in (None, 1):
        return None
    space = _color_space(objects, body)
    if space is not None and space[0] != "gray":
        return None
    globals_data = b""
    parms = _decode_parms(objects, body)
    codec_parms = parms[-1] if len(parms) == len(filters) else None
    if codec_parms:
        globals_ref = _ref_after(codec_parms, b"JBIG2Globals")
        if globals_ref is not None:
            target = objects.get(globals_ref)
            if target is None or target.stream is None:
                return None
            try:
                globals_data = _decode_stream(
                    target, [MAX_IMAGE_BYTES], objects)
            except _StreamProblem:
                return None
            if len(globals_data) > MAX_IMAGE_BYTES:
                return None
    invert = False
    decode = _value_after(body, b"Decode")
    if decode.startswith(b"["):
        numbers = [float(n) for n in _NUMBER_RE.findall(
            decode[:decode.find(b"]") + 1] if b"]" in decode else decode)]
        if len(numbers) >= 2 and numbers[0] > numbers[1]:
            invert = True
    return _ImageSpec(width, height, 1, 1, "gray", invert=invert,
                      filters=filters, mask=mask,
                      jbig2_globals=globals_data)


def _jpx_spec(objects: dict[int, _PdfObject], body: bytes,
              width: int, height: int, filters: list[str],
              stream: bytes, mask: bool = False) -> _ImageSpec | None:
    """A JPXDecode image's spec, or None when the dictionary and
    the codestream together claim something this module does not
    decode. ISO 32000 7.4.9 inverts the usual authority: a stated
    /ColorSpace wins over the JP2 colour box, an omitted one
    leaves the colour to the codestream, /BitsPerComponent is
    ignored (the codestream states the depth), /Decode is ignored
    except on an image mask, and /SMaskInData (1, or 2 for
    premultiplied) asks for the codestream's opacity channel —
    without it that channel is dropped. The codestream header is
    parsed here, under the same caps serving uses, so a picture
    whose stated size contradicts its codestream, whose colour
    declaration is one this module does not convert (an
    enumerated space beyond sRGB/gray/sYCC/CMYK/bilevel, a vendor
    colour method, an Indexed palette), or whose coding subset
    jpeg2000_decode refuses by name is not listed rather than
    shown broken; only corrupt packet data is left to fail when
    served, as with a CCITT stream."""
    if len(stream) > MAX_IMAGE_BYTES:
        return None
    data = stream
    try:
        for name in filters[:-1]:
            data = _apply_simple_filter(name, data, MAX_IMAGE_BYTES)
    except _StreamProblem:
        return None
    if len(data) > MAX_IMAGE_BYTES:
        return None
    try:
        info = inspect_jpeg2000(
            data, max_bytes=MAX_IMAGE_BYTES,
            max_dimension=MAX_IMAGE_DIMENSION,
            max_pixels=MAX_IMAGE_PIXELS)
    except Jpeg2000Error:
        return None
    if info.width != width or info.height != height:
        return None  # dictionary and codestream sizes must match
    smask_in_data = 0
    parms = _decode_parms(objects, body)
    codec_parms = parms[-1] if len(parms) == len(filters) else None
    if codec_parms and re.search(
            rb"/SMaskInData(?![A-Za-z0-9])", codec_parms):
        stated = re.search(rb"/SMaskInData\s+(-?\d+)", codec_parms)
        if stated is None:
            return None  # stated, but not an integer: refuse
        smask_in_data = int(stated.group(1))
        if smask_in_data not in (0, 1, 2):
            return None
    space_stated = bool(re.search(
        rb"/(?:ColorSpace|CS)(?![A-Za-z0-9])\s", body)) and not \
        re.search(rb"/(?:ColorSpace|CS)\s+null(?![A-Za-z0-9])", body)
    space = _color_space(objects, body) if space_stated else None
    kind: str | None = None
    components = 0
    sycc = False
    invert = False
    if space_stated:
        if space is None or space[0] == "indexed":
            return None  # Lab, Separation, Indexed…: not decoded
        kind, components = space[0], space[1]
    elif info.colour_method == 1:
        enumerated = {
            16: ("rgb", 3), 17: ("gray", 1), 18: ("rgb", 3),
            12: ("cmyk", 4), 0: ("gray", 1), 15: ("gray", 1),
        }.get(info.enumerated_colour_space)
        if enumerated is None:
            return None  # enumerated space not converted here
        kind, components = enumerated
        # sYCC planes are YCbCr until converted, unless the
        # codestream's own component transform already did it;
        # bilevel (0) stores 1 for black, turned round below.
        sycc = info.enumerated_colour_space == 18 \
            and not info.multiple_component_transform
        invert = info.enumerated_colour_space == 0
    elif info.colour_method not in (None, 2, 3):
        return None  # vendor colour method: not decoded
    # Reconcile the colour component count with the codestream:
    # the cdef opacity channel when one is named, else one extra
    # component past the colour count is the opacity channel
    # (used only when /SMaskInData asks, dropped otherwise), and
    # with no colour stated at all the count itself decides
    # (raw codestream or ICC profile, as ICCBased is read).
    colour = list(info.colour_components)
    alpha: int | None = None
    premultiplied = False
    if kind is None:
        if info.alpha_component is not None:
            components = len(colour)
        elif smask_in_data:
            components = len(colour) - 1
        else:
            components = len(colour)
        kind = {1: "gray", 3: "rgb", 4: "cmyk"}.get(components)
        if kind is None:
            return None
    if info.alpha_component is not None:
        if len(colour) != components:
            return None
        if smask_in_data:
            if info.alpha_premultiplied != (smask_in_data == 2):
                return None  # cdef and dictionary disagree
            alpha = info.alpha_component
            premultiplied = smask_in_data == 2
    elif len(colour) == components:
        if smask_in_data:
            return None  # asks for opacity the data does not carry
    elif len(colour) == components + 1:
        if smask_in_data:
            alpha = colour.pop()
            premultiplied = smask_in_data == 2
        else:
            colour.pop()  # opacity present but not asked for
    else:
        return None
    if info.multiple_component_transform:
        # The inverse RCT/ICT already turned components 0-2 into
        # RGB in codestream order; a dictionary claiming gray or
        # CMYK over that, or a channel definition reordering the
        # transformed three, would serve wrong colours.
        if kind != "rgb" or colour[:3] != [0, 1, 2]:
            return None
    if any(info.plane_sizes[index][0] == 0
           or info.plane_sizes[index][1] == 0
           for index in colour + ([alpha] if alpha is not None
                                   else [])):
        return None  # a needed plane owns no sample at all
    if mask:
        if kind != "gray" or components != 1 or alpha is not None \
                or smask_in_data:
            return None
        if info.components[colour[0]].bit_depth != 1:
            return None  # a JPX stencil is one bit, as any other
        # /Decode is honoured on a mask alone: [0 1] paints on
        # zero bits, [1 0] reverses it, anything else is refused
        # rather than approximated.
        decode = _value_after(body, b"Decode")
        if decode.startswith(b"["):
            numbers = [float(n) for n in _NUMBER_RE.findall(
                decode[:decode.find(b"]") + 1]
                if b"]" in decode else decode)]
            if numbers == [1.0, 0.0]:
                invert = not invert
            elif numbers != [0.0, 1.0]:
                return None
    return _ImageSpec(width, height, 8, components, kind,
                      invert=invert, filters=filters, mask=mask,
                      jpx_colour=tuple(colour), jpx_alpha=alpha,
                      jpx_premultiplied=premultiplied,
                      jpx_sycc=sycc)


def _color_key(body: bytes, components: int,
               bits: int) -> tuple[tuple[int, int], ...]:
    """A colour-key /Mask array, or () when there is none worth
    reading: a reference is the stencil form (handled where the
    picture is served), and a malformed array — wrong count,
    non-integer, out of the sample range, min above max — is
    ignored like a broken stencil, leaving the picture opaque
    rather than taking it down."""
    value = _value_after(body, b"Mask").lstrip()
    if not value.startswith(b"["):
        return ()
    end = value.find(b"]")
    if end == -1:
        return ()
    tokens = value[1:end].split()
    if len(tokens) != 2 * components:
        return ()
    numbers = []
    for token in tokens:
        if not re.fullmatch(rb"-?\d+", token):
            return ()
        numbers.append(int(token))
    limit = (1 << bits) - 1
    ranges = tuple((numbers[i], numbers[i + 1])
                   for i in range(0, len(numbers), 2))
    if any(low < 0 or high > limit or low > high
           for low, high in ranges):
        return ()
    return ranges


def _image_spec(objects: dict[int, _PdfObject],
                obj: _PdfObject) -> _ImageSpec | None:
    """Whether (and how) an XObject can be served as an image,
    from its dictionary alone. None means: not listed."""
    body = obj.body
    if obj.stream is None:
        return None
    if not re.search(rb"/Subtype\s*/Image\b", body):
        return None
    if re.search(rb"/ImageMask(?![A-Za-z0-9])\s", body):
        mask = _bool_after(body, b"ImageMask", False)
    else:
        mask = _bool_after(body, b"IM", False)
    if mask is None:
        return None  # stated, but not a boolean: refuse the image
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
        if name in _FLATE_FILTERS or name in _LZW_FILTERS \
                or name in _JPEG_FILTERS or name in _CCITT_FILTERS \
                or name in _JBIG2_FILTERS or name in _JPX_FILTERS:
            if index != len(filters) - 1:
                return None  # a codec filter is the last step
            continue
        return None  # an unknown codec: not decoded here
    if filters and filters[-1] in _JPEG_FILTERS:
        if mask:
            return None  # a stencil is one bit, never a JPEG
        if len(obj.stream) > MAX_IMAGE_BYTES:
            return None
        if len(filters) == 1 and not obj.stream.startswith(b"\xff\xd8"):
            return None  # claimed JPEG, bytes disagree: not listed
        space = _color_space(objects, body)
        components = space[1] if space else 3
        return _ImageSpec(width, height, 8, components, "jpeg",
                          filters=filters)
    if filters and filters[-1] in _CCITT_FILTERS:
        return _ccitt_spec(objects, body, width, height, filters,
                           len(obj.stream), mask=mask)
    if filters and filters[-1] in _JBIG2_FILTERS:
        return _jbig2_spec(objects, body, width, height, filters,
                           len(obj.stream), mask=mask)
    if filters and filters[-1] in _JPX_FILTERS:
        return _jpx_spec(objects, body, width, height, filters,
                         obj.stream, mask=mask)
    space = _color_space(objects, body)
    if mask:
        # A stencil states no colour space (gray, when a
        # generator states one anyway, is the same one bit) and
        # one bit per sample, stated or not.
        if space is not None and space[0] != "gray":
            return None
        kind, components, palette = "gray", 1, b""
        bits = _int_after(body, b"BitsPerComponent", b"BPC")
        if bits not in (None, 1):
            return None
        bits = 1
    else:
        if space is None:
            return None
        kind, components, palette = space
        bits = _int_after(body, b"BitsPerComponent", b"BPC")
        if bits not in (1, 2, 4, 8, 16):
            return None
    if bits != 8 and kind in ("rgb", "cmyk"):
        return None
    predictor = 1
    early_change = 1
    if filters and filters[-1] in _FLATE_FILTERS | _LZW_FILTERS:
        parms = _decode_parms(objects, body)
        codec_parms = parms[-1] if len(parms) == len(filters) else None
        if codec_parms:
            predictor = _int_after(codec_parms, b"Predictor") or 1
            columns = _int_after(codec_parms, b"Columns")
            if columns is not None and columns != width:
                return None
            if predictor not in (1, 2) and not 10 <= predictor <= 15:
                return None
            if predictor == 2 and bits != 8:
                return None
            stated = re.search(rb"/EarlyChange\s+(-?\d+)", codec_parms)
            if stated:
                early_change = int(stated.group(1))
                if early_change not in (0, 1):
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
                      predictor=predictor, early_change=early_change,
                      mask=mask,
                      color_key=() if mask else _color_key(
                          body, components, bits))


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
    """Undo a Flate/LZW predictor, returning packed sample rows.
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


def _jpx_plane(image, index: int, width: int, height: int) -> bytes:
    """One decoded JPX component plane at the image's size: a
    subsampled plane is replicated nearest-neighbour (the sample
    whose sampling cell holds the pixel), the only upsampling a
    reader can state honestly without inventing detail."""
    info = image.info
    plane_width, plane_height = info.plane_sizes[index]
    plane = image.planes[index]
    component = info.components[index]
    if (plane_width, plane_height) == (width, height) \
            and component.x_step == 1 and component.y_step == 1:
        return plane
    origin_x = -(-info.x_offset // component.x_step)
    origin_y = -(-info.y_offset // component.y_step)
    x_map = [min(plane_width - 1,
                 max(0, (info.x_offset + x) // component.x_step
                     - origin_x))
             for x in range(width)]
    rows = []
    for y in range(height):
        at_y = min(plane_height - 1,
                   max(0, (info.y_offset + y) // component.y_step
                       - origin_y))
        row = plane[at_y * plane_width:(at_y + 1) * plane_width]
        rows.append(row if x_map == list(range(width))
                    else bytes(row[at_x] for at_x in x_map))
    return b"".join(rows)


def _sycc_to_rgb(planes: list[bytes]) -> list[bytes]:
    """sYCC (YCbCr, chroma centred on 128) planes to RGB, with
    the Annex G ICT constants."""
    y_plane, cb_plane, cr_plane = planes
    red = bytearray(len(y_plane))
    green = bytearray(len(y_plane))
    blue = bytearray(len(y_plane))
    for at in range(len(y_plane)):
        y_value = y_plane[at]
        cb = cb_plane[at] - 128
        cr = cr_plane[at] - 128
        red[at] = min(255, max(0, int(y_value + 1.402 * cr + 0.5)))
        green[at] = min(255, max(
            0, int(y_value - 0.34413 * cb - 0.71414 * cr + 0.5)))
        blue[at] = min(255, max(0, int(y_value + 1.772 * cb + 0.5)))
    return [bytes(red), bytes(green), bytes(blue)]


def _image_rows(objects: dict[int, _PdfObject], obj: _PdfObject,
                spec: _ImageSpec) -> tuple[bytes, bytes]:
    """8-bit samples for a raw/Flate/LZW/CCITT/JBIG2/JPX image,
    decoded under a cap derived from its declared dimensions,
    plus the embedded opacity plane when the image carries one
    and asked for it (JPXDecode /SMaskInData), else empty."""
    data = obj.stream or b""
    if spec.filters and spec.filters[-1] in _JPX_FILTERS:
        for name in spec.filters[:-1]:
            data = _apply_simple_filter(name, data, MAX_IMAGE_BYTES)
        if len(data) > MAX_IMAGE_BYTES:
            raise _StreamProblem("JPX stream larger than the cap")
        try:
            image = decode_jpeg2000(
                data, max_bytes=MAX_IMAGE_BYTES,
                max_dimension=MAX_IMAGE_DIMENSION,
                max_pixels=MAX_IMAGE_PIXELS)
        except Jpeg2000Error as error:
            raise _StreamProblem(str(error)) from error
        if image.info.width != spec.width \
                or image.info.height != spec.height:
            raise _StreamProblem(
                "JPX codestream size does not match its dictionary")
        planes = [_jpx_plane(image, index, spec.width, spec.height)
                  for index in spec.jpx_colour]
        if spec.jpx_sycc:
            planes = _sycc_to_rgb(planes)
        samples = bytearray(spec.width * spec.height * spec.components)
        for channel, plane in enumerate(planes):
            samples[channel::spec.components] = plane
        if spec.invert:
            samples = bytearray(255 - value for value in samples)
        alpha = b""
        if spec.jpx_alpha is not None:
            alpha = _jpx_plane(image, spec.jpx_alpha,
                               spec.width, spec.height)
            if spec.jpx_premultiplied:
                # PNG alpha is straight, so undo the
                # premultiplication the dictionary declared.
                for pixel in range(spec.width * spec.height):
                    opacity = alpha[pixel]
                    base = pixel * spec.components
                    for channel in range(spec.components):
                        at = base + channel
                        samples[at] = 0 if opacity == 0 else min(
                            255, (samples[at] * 255 + opacity // 2)
                            // opacity)
        return bytes(samples), alpha
    if spec.filters and spec.filters[-1] in _JBIG2_FILTERS:
        for name in spec.filters[:-1]:
            data = _apply_simple_filter(name, data, MAX_IMAGE_BYTES)
        if len(data) > MAX_IMAGE_BYTES:
            raise _StreamProblem("JBIG2 stream larger than the cap")
        try:
            rows = decode_jbig2(data, spec.width, spec.height,
                                spec.jbig2_globals)
        except Jbig2Error as error:
            raise _StreamProblem(str(error)) from error
        samples = bytearray()
        for row in rows:
            for black in row:
                # T.88 stores 1 for black; the PDF filter turns it
                # round, so black is sample 0 and white sample 1,
                # then the /Decode range applies as usual.
                value = 0 if black else 255
                samples.append(255 - value if spec.invert else value)
        return bytes(samples), b""
    if spec.filters and spec.filters[-1] in _CCITT_FILTERS:
        for name in spec.filters[:-1]:
            data = _apply_simple_filter(name, data, MAX_IMAGE_BYTES)
        if len(data) > MAX_IMAGE_BYTES:
            raise _StreamProblem("fax stream larger than the cap")
        try:
            rows = decode_ccitt(
                data, spec.ccitt_columns, spec.height, k=spec.ccitt_k,
                end_of_line=spec.ccitt_end_of_line,
                encoded_byte_align=spec.ccitt_byte_align)
        except CcittError as error:
            raise _StreamProblem(str(error)) from error
        samples = bytearray()
        for row in rows:
            for at in range(spec.width):
                black = bool(row[at]) if at < len(row) else False
                # The decoded bit, then the /Decode range, then
                # DeviceGray: BlackIs1 says which bit black is.
                value = 255 if black == spec.ccitt_black_is_1 else 0
                samples.append(255 - value if spec.invert else value)
        return bytes(samples), b""
    return _samples(_packed_rows(obj, spec), spec), b""


def _packed_rows(obj: _PdfObject, spec: _ImageSpec) -> bytes:
    """A raw/Flate/LZW image's packed sample rows, predictors
    undone, decoded under the dimension-derived cap."""
    row_bytes = (spec.width * spec.components * spec.bits + 7) // 8
    cap = (row_bytes + 1) * spec.height
    data = obj.stream or b""
    for name in spec.filters:
        if name in _SIMPLE_FILTERS:
            data = _apply_simple_filter(name, data, cap)
        elif name in _FLATE_FILTERS:
            data = _inflate(data, cap)
        elif name in _LZW_FILTERS:
            data = _lzw_decode(data, cap, spec.early_change)
    return _unpredict(data, spec)


def _raw_samples(rows: bytes, spec: _ImageSpec) -> list[int]:
    """Sample values as stated, before scaling to 8 bits or
    flipping an inverted /Decode range: the values a colour-key
    /Mask ranges over."""
    row_bytes = (spec.width * spec.components * spec.bits + 7) // 8
    per_row = spec.width * spec.components
    values: list[int] = []
    for y in range(spec.height):
        row = rows[y * row_bytes:(y + 1) * row_bytes]
        if spec.bits == 8:
            values += row[:per_row]
        elif spec.bits == 16:
            values += [int.from_bytes(row[i:i + 2], "big")
                       for i in range(0, per_row * 2, 2)]
        else:
            mask = (1 << spec.bits) - 1
            produced = 0
            for byte in row:
                for shift in range(8 - spec.bits, -1, -spec.bits):
                    if produced >= per_row:
                        break
                    values.append((byte >> shift) & mask)
                    produced += 1
    return values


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
        samples, embedded_alpha = _image_rows(objects, obj, spec)
    except _StreamProblem:
        return None
    if spec.mask:
        # A stencil paints the current colour where its decoded
        # sample is 0 (the default /Decode [0 1]: zero bits paint,
        # one bits are transparent; [1 0] reverses it, which the
        # invert flag already folded into the samples). The fill
        # colour is not recovered, so the marks are black on
        # transparency — a scanned page's text stays readable.
        merged = bytearray()
        for sample in samples:
            merged += bytes((0, 255 - sample))
        png = _png(spec.width, spec.height, 4, bytes(merged))
        if len(png) > MAX_IMAGE_BYTES:
            return None
        return png, "image/png"
    # An embedded JPX opacity channel the dictionary asked for
    # (/SMaskInData) is the alpha; failing that, an SMask of
    # matching size becomes the alpha channel, a broken one
    # ignored rather than taking the picture down with it.
    alpha = embedded_alpha
    smask_ref = _ref_after(obj.body, b"SMask")
    if not alpha and smask_ref is not None and smask_ref in objects:
        mask_obj = objects[smask_ref]
        mask_spec = _image_spec(objects, mask_obj)
        if mask_spec is not None and not mask_spec.mask \
                and mask_spec.color_space == "gray" \
                and mask_spec.width == spec.width \
                and mask_spec.height == spec.height:
            try:
                alpha = _image_rows(objects, mask_obj, mask_spec)[0]
            except _StreamProblem:
                alpha = b""
    if not alpha:
        # An explicit /Mask stencil: the picture shows only where
        # the stencil paints. Both are mapped to the same square
        # on the page, so a differently sized stencil is sampled
        # nearest-neighbour onto the picture. A broken stencil
        # is ignored rather
        # than taking the picture down with it.
        mask_ref = _ref_after(obj.body, b"Mask")
        if mask_ref is not None and mask_ref in objects:
            mask_obj = objects[mask_ref]
            mask_spec = _image_spec(objects, mask_obj)
            if mask_spec is not None and mask_spec.mask:
                try:
                    stencil = _image_rows(
                        objects, mask_obj, mask_spec)[0]
                except _StreamProblem:
                    stencil = b""
                if len(stencil) == mask_spec.width * mask_spec.height:
                    alpha = bytes(
                        255 - stencil[
                            (y * mask_spec.height // spec.height)
                            * mask_spec.width
                            + x * mask_spec.width // spec.width]
                        for y in range(spec.height)
                        for x in range(spec.width))
    if not alpha and spec.color_key:
        # A colour-key /Mask: a pixel whose every component
        # falls inside its stated range is not painted (the
        # classic white-background cutout). Ranges are over raw
        # sample values, so an inverted /Decode or 16-bit depth
        # cannot shift the key. JPEG/CCITT/JPX pictures never
        # reach here with a key: their samples are not decoded to
        # raw values, so they stay opaque.
        try:
            raw = _raw_samples(_packed_rows(obj, spec), spec)
        except _StreamProblem:
            raw = []
        if len(raw) == spec.width * spec.height * spec.components:
            alpha = bytes(
                0 if all(low <= raw[pixel * spec.components + at]
                         <= high
                         for at, (low, high)
                         in enumerate(spec.color_key))
                else 255
                for pixel in range(spec.width * spec.height))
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


def _page_images(
        objects: dict[int, _PdfObject], resources: bytes | None,
        contents: list[bytes]) -> list[tuple[tuple, _PdfObject | None]]:
    """(key, inline object or None) for the images one page
    paints, in painting order, each once: an XObject by its
    object number, an inline image by its content hash with its
    translated object attached. An image sitting in resources
    but never painted is not shown; a name painted but missing
    is skipped."""
    by_name = _xobject_refs(objects, resources)
    painted: list[tuple[tuple, _PdfObject | None]] = []
    seen: set = set()
    for content in contents:
        # Tokenized, not pattern-matched: a shown string that
        # merely mentions ``/Foto Do`` paints nothing and must
        # not list the image, and inline image bytes are one
        # token, never operators.
        names: list[str] = []
        for kind, value in _tokenize(content):
            if kind == "name":
                names.append(str(value))
            elif kind == "inline_image":
                names.clear()
                if value is not None:
                    key = _inline_key(value)  # type: ignore[arg-type]
                    if key not in seen:
                        seen.add(key)
                        painted.append((key, value))  # type: ignore[arg-type]
            elif kind == "operator":
                if value == "Do" and names:
                    ref = by_name.get(names[-1])
                    key = ("xobject", ref)
                    if ref is not None and key not in seen:
                        seen.add(key)
                        painted.append((key, None))
                names.clear()
    return painted


# -------------------------------------------------------------- pages


def _catalog_body(objects: dict[int, _PdfObject],
                  data: bytes) -> bytes | None:
    """The document catalog's body: the trailer's ``/Root`` when it
    names a readable object, else the object claiming the type."""
    root_refs = [int(n) for n in re.findall(
        rb"/Root\s+(\d+)\s+\d+\s+R\b", data)]
    for ref in reversed(root_refs):
        if ref in objects:
            return objects[ref].body
    for obj in objects.values():
        if re.search(rb"/Type\s*/Catalog\b", obj.body):
            return obj.body
    return None


def _page_order(objects: dict[int, _PdfObject],
                data: bytes) -> list[tuple[int, bytes | None]]:
    """(page object number, inherited resources) in reading order,
    by walking the page tree from the catalog. Falls back to page
    objects in number order when the tree cannot be found."""
    catalog = _catalog_body(objects, data)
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
        contents: list[bytes], registry: dict,
        result: PdfText) -> dict:
    """The page's listed images by key, registering new ones in
    book order under the per-book cap (past it, pages keep
    their text and the result is marked truncated). Each entry
    carries the object to serve (the XObject, or an inline
    image's translated object). Registration follows painting
    order over the whole page, independent of the text budget,
    so the index an image is listed under is the index
    :func:`extract_pdf_image` re-derives for it."""
    images: dict = {}
    for key, inline in _page_images(objects, resources, contents):
        target = inline if inline is not None else objects.get(key[1])
        if target is None:
            continue
        if key in registry:
            images[key] = (registry[key], target)
            continue
        if len(registry) >= MAX_IMAGES:
            result.truncated = True
            continue
        spec = _image_spec(objects, target)
        if spec is None:
            continue
        image = PdfImage(index=len(registry), width=spec.width,
                         height=spec.height)
        registry[key] = image
        images[key] = (image, target)
    return images


def extract_pdf_text(data: bytes) -> PdfText:
    """Pages of plain text (and the raster images each page
    paints, the internal links each page carries, and the
    document outline) from PDF bytes. Raises
    :class:`PdfTextError` only when
    the file is not a PDF, is encrypted, or has no readable pages;
    a page that cannot be read is noted and the rest still reads,
    and a scanned PDF returns pages with images and no text rather
    than an error."""
    objects, ordered = _open_pdf(data)
    budget = [MAX_TOTAL_STREAM_BYTES]
    budget_chars = [MAX_TEXT_CHARS]
    cmap_cache: dict[int, dict[bytes, str]] = {}
    image_registry: dict = {}
    result = PdfText()
    # Links and outline vet against the page tree as walked: a
    # destination naming any other object — another document's
    # page, a non-page, a page the walk never reached — is not a
    # jump inside this book.
    catalog_body = _catalog_body(objects, data)
    catalog = _parse_value(catalog_body) if catalog_body else None
    link_context = _LinkContext(
        objects,
        {number: index for index, (number, _) in enumerate(ordered, 1)},
        catalog if isinstance(catalog, dict) else None)
    result.outline = _outline(
        link_context,
        catalog if isinstance(catalog, dict) else None, result)
    link_total = [0]
    for index, (number, inherited) in enumerate(ordered, start=1):
        page = PdfPage(number=index)
        obj = objects[number]
        resources = _resolve_dict(objects, obj.body, b"Resources") or inherited
        fonts = _font_maps(objects, resources, budget, cmap_cache)
        notes = []
        contents: list[bytes] = []
        raw_blocks: list = []
        painted: set = set()
        xobjects = _xobject_refs(objects, resources)
        for ref in _refs_after(obj.body, b"Contents"):
            content_obj = objects.get(ref)
            if content_obj is None or content_obj.stream is None:
                notes.append("a content stream is missing")
                continue
            try:
                content = _decode_stream(content_obj, budget, objects)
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
        by_key = {
            key: image for key, (image, _) in _assign_page_images(
                objects, resources, contents, image_registry,
                result).items()
        }
        page.blocks = [
            block if isinstance(block, str) else by_key[block]
            for block in raw_blocks
            if isinstance(block, str) or block in by_key
        ]
        # Belt and braces: a registered image the flow somehow
        # did not place still belongs to the page, appended in
        # invocation order rather than listed nowhere — an index
        # extract_pdf_image can serve must be one the page shows.
        placed = {id(block) for block in page.blocks
                  if not isinstance(block, str)}
        for image in by_key.values():
            if id(image) not in placed:
                page.blocks.append(image)
        page.lines = [b for b in page.blocks if isinstance(b, str)]
        page.images = [b for b in page.blocks
                       if not isinstance(b, str)]
        page.links = _page_links(
            link_context, obj.body, link_total, result)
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
    as they are (after their magic bytes agree); raw/Flate/CCITT/
    JBIG2/JPEG 2000 samples are re-encoded as PNG. None when the
    index names no listed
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
    registry: dict = {}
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
                contents.append(
                    _decode_stream(content_obj, budget, objects))
            except _StreamProblem:
                continue
        assigned = _assign_page_images(
            objects, resources, contents, registry, sink)
        for image, target in assigned.values():
            if image.index == index:
                return _serve_image(objects, target)
    return None
