"""EPUB/PDF metadata extraction: prefill a catalog record from the book.

Adding a work used to mean typing every field by hand, which is how a
starter collection dies of friction. An EPUB already carries Dublin
Core metadata (title, creator, language, date, identifier, subject,
rights) in its package document (OPF), and a PDF carries XMP and/or
an Info dictionary; this module reads just that, so
``add book.epub --use-epub-metadata`` and
``add book.pdf --use-pdf-metadata`` can prefill the record the
curator then signs. Explicit CLI fields always win over extracted
ones, and extraction never asserts anything by itself: the curator
still signs the record, and rights text is copied verbatim, not
interpreted as a licence grant.

The file is untrusted input — it may come from anywhere — so parsing
is defensive. EPUB: only ``META-INF/container.xml`` and the OPF it
names are read, each capped; DTDs are refused outright (no entity
expansion, no external entities); the package path may not escape
the archive; nothing is extracted to disk. PDF: only the XMP packet
(capped, DTDs refused) and the Info dictionary the trailer points
to are read, and no stream is ever decompressed. Every field is
cleaned and truncated to the catalog's own limits, so a hostile or
sloppy file cannot produce a record the catalog would refuse.
"""

from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass, field
from xml.etree import ElementTree

from .catalog import MAX_SHORT_FIELD, MAX_TAG_LENGTH, MAX_TAGS, MAX_TEXT_FIELD

MAX_XML_BYTES = 1024 * 1024  # container.xml and the OPF, each
MAX_ZIP_MEMBERS = 10_000
EPUB_MIMETYPE = "application/epub+zip"


class MetadataError(ValueError):
    """The file's metadata could not be read safely."""


@dataclass
class ExtractedMetadata:
    """Bibliographic fields read from a work, ready to prefill a record.

    Empty means "not stated in the file", never a guess.
    """

    title: str = ""
    author: str = ""
    year: int | None = None
    language: str = ""
    isbn: str = ""
    doi: str = ""
    rights: str = ""
    tags: list[str] = field(default_factory=list)


def _clean(value: str, limit: int) -> str:
    # Collapse whitespace and drop control characters: metadata is
    # displayed in terminals, the reader, and search results.
    cleaned = "".join(
        ch if ch.isprintable() else " " for ch in value
    )
    return " ".join(cleaned.split())[:limit].strip()


def _read_member(archive: zipfile.ZipFile, name: str) -> bytes:
    try:
        with archive.open(name) as handle:
            data = handle.read(MAX_XML_BYTES + 1)
    except (KeyError, zipfile.BadZipFile, zipfile.LargeZipFile,
                RuntimeError, OSError, EOFError, NotImplementedError) as error:
        raise MetadataError(f"cannot read {name} in EPUB: {error}") from error
    if len(data) > MAX_XML_BYTES:
        raise MetadataError(f"{name} in EPUB is larger than {MAX_XML_BYTES} bytes")
    return data


def _parse_xml(data: bytes, name: str) -> ElementTree.Element:
    # Refuse DTDs entirely: internal entities are an expansion
    # (billion-laughs) vector and external ones must never be fetched.
    # Legitimate container/OPF documents do not need a DTD.
    if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        raise MetadataError(f"{name} in EPUB declares a DTD; refusing to parse it")
    try:
        return ElementTree.fromstring(data)
    except ElementTree.ParseError as error:
        raise MetadataError(f"{name} in EPUB is not valid XML: {error}") from error


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _package_path(archive: zipfile.ZipFile, names: list[str]) -> str:
    if "META-INF/container.xml" in names:
        root = _parse_xml(
            _read_member(archive, "META-INF/container.xml"),
            "META-INF/container.xml",
        )
        for element in root.iter():
            if _local_name(element.tag) != "rootfile":
                continue
            path = element.get("full-path", "")
            parts = path.split("/")
            if (
                not path
                or path.startswith("/")
                or "\\" in path
                or any(part in ("", ".", "..") for part in parts)
            ):
                raise MetadataError(
                    f"container.xml names an unsafe package path: {path!r}"
                )
            if path not in names:
                raise MetadataError(f"package document {path!r} is not in the EPUB")
            return path
        raise MetadataError("container.xml names no package document")
    # Some producers omit container.xml; a lone OPF is unambiguous.
    opfs = [name for name in names if name.lower().endswith(".opf")]
    if len(opfs) == 1:
        return opfs[0]
    raise MetadataError("EPUB has no META-INF/container.xml and no single .opf")


_YEAR = re.compile(r"(?<!\d)(-?\d{1,4})(?!\d)")
_ISBN = re.compile(r"^(?:urn:isbn:|isbn[:\s]*)?([0-9][0-9\- ]{8,16}[0-9Xx])$", re.I)
_DOI = re.compile(r"^(?:doi:|https?://(?:dx\.)?doi\.org/)?(10\.\d{4,9}/\S+)$", re.I)


def _parse_year(value: str) -> int | None:
    match = _YEAR.search(value.strip())
    if not match:
        return None
    year = int(match.group(1))
    return year if -5000 <= year <= 2200 else None


def extract_epub_metadata(data: bytes) -> ExtractedMetadata:
    """Read Dublin Core metadata from EPUB bytes.

    Raises MetadataError for anything that is not a readable EPUB or
    whose metadata documents are unsafe or oversized. Fields the
    file does not state stay empty; nothing is inferred from the
    filename or the book's text.
    """
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except (zipfile.BadZipFile, zipfile.LargeZipFile,
                EOFError, NotImplementedError) as error:
        raise MetadataError("not an EPUB (not a ZIP archive)") from error
    with archive:
        names = archive.namelist()
        if len(names) > MAX_ZIP_MEMBERS:
            raise MetadataError(f"EPUB has more than {MAX_ZIP_MEMBERS} members")
        if "mimetype" in names:
            mimetype = _read_member(archive, "mimetype").decode(
                "ascii", errors="replace"
            ).strip()
            if mimetype != EPUB_MIMETYPE:
                raise MetadataError(
                    f"mimetype member says {mimetype!r}, not {EPUB_MIMETYPE!r}"
                )
        package = _package_path(archive, names)
        root = _parse_xml(_read_member(archive, package), package)

    metadata = ExtractedMetadata()
    creators: list[str] = []
    subjects: list[str] = []
    for element in root.iter():
        name = _local_name(element.tag)
        if name not in (
            "title", "creator", "language", "date",
            "identifier", "subject", "rights",
        ):
            continue
        text = _clean("".join(element.itertext()), MAX_TEXT_FIELD)
        if not text:
            continue
        if name == "title" and not metadata.title:
            metadata.title = text
        elif name == "creator":
            creators.append(text)
        elif name == "language" and not metadata.language:
            metadata.language = _clean(text, MAX_SHORT_FIELD)
        elif name == "date" and metadata.year is None:
            metadata.year = _parse_year(text)
        elif name == "rights" and not metadata.rights:
            metadata.rights = text
        elif name == "subject":
            subjects.append(_clean(text, MAX_TAG_LENGTH))
        elif name == "identifier":
            isbn = _ISBN.match(text)
            doi = _DOI.match(text)
            if isbn and not metadata.isbn:
                metadata.isbn = _clean(isbn.group(1), MAX_SHORT_FIELD)
            elif doi and not metadata.doi:
                metadata.doi = _clean(doi.group(1), MAX_SHORT_FIELD)
    metadata.author = _clean("; ".join(creators), MAX_TEXT_FIELD)
    seen: set[str] = set()
    for subject in subjects:
        key = subject.casefold()
        if subject and key not in seen:
            seen.add(key)
            metadata.tags.append(subject)
        if len(metadata.tags) >= MAX_TAGS:
            break
    return metadata


# ---------------------------------------------------------------- PDF

MAX_XMP_BYTES = 1024 * 1024
MAX_INFO_DICT_BYTES = 256 * 1024
MAX_PDF_STRING_BYTES = 64 * 1024


def _decode_pdf_text(raw: bytes) -> str:
    """Decode a PDF text string: UTF-16 with BOM, else UTF-8, else
    Latin-1 (close enough to PDFDocEncoding for prefill; the curator
    checks the printed fields before signing)."""
    if raw.startswith(b"\xfe\xff"):
        return raw[2:].decode("utf-16-be", errors="replace")
    if raw.startswith(b"\xff\xfe"):
        return raw[2:].decode("utf-16-le", errors="replace")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("latin-1")


def _parse_pdf_string(data: bytes, pos: int) -> str | None:
    """Parse a literal ``(...)`` or hex ``<...>`` string at ``pos``
    (after skipping whitespace). Returns None when there is no string
    there or it runs past the size cap — a field is skipped, never
    guessed."""
    while pos < len(data) and data[pos:pos + 1].isspace():
        pos += 1
    if pos >= len(data):
        return None
    if data[pos:pos + 1] == b"<" and data[pos:pos + 2] != b"<<":
        end = data.find(b">", pos + 1, pos + 1 + 2 * MAX_PDF_STRING_BYTES)
        if end == -1:
            return None
        digits = re.sub(rb"\s+", b"", data[pos + 1:end])
        if not re.fullmatch(rb"[0-9A-Fa-f]*", digits):
            return None
        if len(digits) % 2:
            digits += b"0"
        return _decode_pdf_text(bytes.fromhex(digits.decode("ascii")))
    if data[pos:pos + 1] != b"(":
        return None
    out = bytearray()
    depth = 1
    pos += 1
    escapes = {ord("n"): 10, ord("r"): 13, ord("t"): 9,
               ord("b"): 8, ord("f"): 12,
               ord("("): 40, ord(")"): 41, ord("\\"): 92}
    while pos < len(data) and len(out) <= MAX_PDF_STRING_BYTES:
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
                end = pos
                while end < min(pos + 3, len(data)) and 0x30 <= data[end] <= 0x37:
                    end += 1
                out.append(int(data[pos:end], 8) & 0xFF)
                pos = end
            elif nxt in (0x0A, 0x0D):  # line continuation
                pos += 1
                if nxt == 0x0D and data[pos:pos + 1] == b"\n":
                    pos += 1
            else:
                out.append(nxt)
                pos += 1
        elif byte == 0x28:
            depth += 1
            out.append(byte)
        elif byte == 0x29:
            depth -= 1
            if depth == 0:
                return _decode_pdf_text(bytes(out))
            out.append(byte)
        else:
            out.append(byte)
    return None


def _info_dict_bytes(data: bytes) -> bytes | None:
    """Locate the Info dictionary the trailer points to.

    Following ``/Info N G R`` to object ``N`` (its last occurrence, so
    an incrementally updated PDF yields its newest Info) is what
    keeps outline/bookmark ``/Title`` entries from being mistaken
    for the work's title. Returns None when the PDF has no readable
    Info reference — e.g. the dictionary lives in a compressed
    object stream, which is never decompressed here."""
    match = None
    for match in re.finditer(rb"/Info\s+(\d+)\s+(\d+)\s+R\b", data):
        pass  # keep the last reference: newest trailer wins
    if match is None:
        return None
    obj = None
    pattern = rb"(?m)^" + match.group(1) + rb"\s+" + match.group(2) + rb"\s+obj\b"
    for obj in re.finditer(pattern, data):
        pass
    if obj is None:
        return None
    end = data.find(b"endobj", obj.end(), obj.end() + MAX_INFO_DICT_BYTES)
    if end == -1:
        return None
    return data[obj.end():end]


def _info_value(info: bytes, key: bytes) -> str:
    match = re.search(rb"/" + key + rb"(?![A-Za-z0-9])", info)
    if not match:
        return ""
    value = _parse_pdf_string(info, match.end())
    return value or ""


def _xmp_values(element: ElementTree.Element) -> list[str]:
    items = [
        _clean("".join(child.itertext()), MAX_TEXT_FIELD)
        for child in element.iter()
        if _local_name(child.tag) == "li"
    ]
    items = [item for item in items if item]
    if items:
        return items
    text = _clean("".join(element.itertext()), MAX_TEXT_FIELD)
    return [text] if text else []


def _apply_xmp(metadata: ExtractedMetadata, data: bytes) -> bool:
    """Fill fields from the XMP packet, if present. Returns whether
    an XMP packet was found (and parsed)."""
    start = data.find(b"<x:xmpmeta")
    if start == -1:
        start = data.find(b"<rdf:RDF")
    if start == -1:
        return False
    end_marker = b"</x:xmpmeta>" if data[start:start + 10] == b"<x:xmpmeta" else b"</rdf:RDF>"
    end = data.find(end_marker, start, start + MAX_XMP_BYTES)
    if end == -1:
        raise MetadataError(
            f"XMP metadata packet is larger than {MAX_XMP_BYTES} bytes "
            "or unterminated; refusing to parse it"
        )
    packet = data[start:end + len(end_marker)]
    if b"<!DOCTYPE" in packet or b"<!ENTITY" in packet:
        raise MetadataError("XMP metadata declares a DTD; refusing to parse it")
    try:
        root = ElementTree.fromstring(packet)
    except ElementTree.ParseError as error:
        raise MetadataError(f"XMP metadata is not valid XML: {error}") from error
    creators: list[str] = []
    subjects: list[str] = []
    for element in root.iter():
        name = _local_name(element.tag)
        if name == "description":
            # Some producers put fields in attributes instead of
            # elements, notably pdf:Keywords.
            for attr, value in element.attrib.items():
                attr_name = _local_name(attr)
                text = _clean(value, MAX_TEXT_FIELD)
                if not text:
                    continue
                if attr_name == "keywords" and not subjects:
                    subjects.extend(
                        part.strip() for part in re.split(r"[,;]", text)
                        if part.strip()
                    )
                elif attr_name == "title" and not metadata.title:
                    metadata.title = text
                elif attr_name == "rights" and not metadata.rights:
                    metadata.rights = text
            continue
        if name not in ("title", "creator", "language", "date",
                        "identifier", "subject", "rights", "keywords", "doi"):
            continue
        values = _xmp_values(element)
        if not values:
            continue
        if name == "title" and not metadata.title:
            metadata.title = values[0]
        elif name == "creator":
            creators.extend(values)
        elif name == "language" and not metadata.language:
            metadata.language = _clean(values[0], MAX_SHORT_FIELD)
        elif name == "date" and metadata.year is None:
            metadata.year = _parse_year(values[0])
        elif name == "rights" and not metadata.rights:
            metadata.rights = values[0]
        elif name == "subject":
            subjects.extend(values)
        elif name == "keywords":
            subjects.extend(
                part.strip() for value in values
                for part in re.split(r"[,;]", value) if part.strip()
            )
        elif name in ("identifier", "doi"):
            for value in values:
                isbn = _ISBN.match(value)
                doi = _DOI.match(value)
                if isbn and not metadata.isbn:
                    metadata.isbn = _clean(isbn.group(1), MAX_SHORT_FIELD)
                elif doi and not metadata.doi:
                    metadata.doi = _clean(doi.group(1), MAX_SHORT_FIELD)
    if creators and not metadata.author:
        metadata.author = _clean("; ".join(creators), MAX_TEXT_FIELD)
    _add_tags(metadata, subjects)
    return True


def _add_tags(metadata: ExtractedMetadata, subjects: list[str]) -> None:
    seen = {tag.casefold() for tag in metadata.tags}
    for subject in subjects:
        tag = _clean(subject, MAX_TAG_LENGTH)
        if tag and tag.casefold() not in seen:
            seen.add(tag.casefold())
            metadata.tags.append(tag)
        if len(metadata.tags) >= MAX_TAGS:
            break


def extract_pdf_metadata(data: bytes) -> ExtractedMetadata:
    """Read XMP / Info-dictionary metadata from PDF bytes.

    XMP (Dublin Core) wins; the Info dictionary fills gaps. Two
    deliberate non-mappings: ``/CreationDate`` is when the *file* was
    made, not when the work was published, so it never becomes the
    year; and ``/Creator`` names the software that produced the
    file, not the author, so it is ignored. Fields the file does
    not state stay empty; nothing is inferred from the filename or
    the text, and no stream is decompressed — a PDF whose metadata
    lives only in compressed object streams yields empty fields.
    """
    if b"%PDF-" not in data[:1024]:
        raise MetadataError("not a PDF (no %PDF- header)")
    metadata = ExtractedMetadata()
    _apply_xmp(metadata, data)
    info = _info_dict_bytes(data)
    if info is not None:
        if not metadata.title:
            metadata.title = _clean(_info_value(info, b"Title"), MAX_TEXT_FIELD)
        if not metadata.author:
            metadata.author = _clean(_info_value(info, b"Author"), MAX_TEXT_FIELD)
        keywords = _info_value(info, b"Keywords")
        if keywords:
            _add_tags(metadata, [
                part.strip() for part in re.split(r"[,;]", keywords)
                if part.strip()
            ])
    return metadata
