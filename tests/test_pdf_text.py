"""In-place PDF reading: page text extraction, hostile books, reader.

The book is untrusted input from a stranger's shelf. The safety
property mirrors the EPUB reader's: only the strings pages show are
recovered, then escaped — actions, annotations, and links never
reach the page, decompression is capped, and one bad page never
takes the rest of the book (or the reader) down.
"""

import zlib

import pytest

from cypherlibrary import Identity, Node, extract_pdf_text
from cypherlibrary.pdf_text import PdfTextError
from cypherlibrary.reader import Reader


def make_pdf(objects, root=1, trailer_extra=b""):
    """objects: {number: body bytes} or {number: (dict, stream)}.
    No xref table: extraction must not need to trust one."""
    out = [b"%PDF-1.7\n"]
    for number in sorted(objects):
        value = objects[number]
        out.append(b"%d 0 obj\n" % number)
        if isinstance(value, tuple):
            dictionary, stream = value
            out.append(dictionary + b"\nstream\n" + stream + b"\nendstream\n")
        else:
            out.append(value + b"\n")
        out.append(b"endobj\n")
    out.append(b"trailer\n<< /Root %d 0 R %s >>\n%%%%EOF\n" % (root, trailer_extra))
    return b"".join(out)


def book(pages, extra=None, font=b"<< /Type /Font /Subtype /Type1 "
         b"/BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"):
    """pages: list of content-stream bytes (already encoded). Page
    objects are written in reverse order; the page tree decides."""
    objects = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        3: font,
    }
    kids = []
    for index, content in enumerate(pages):
        page_obj = 10 + index * 2
        content_obj = page_obj + 1
        kids.append(b"%d 0 R" % page_obj)
        objects[page_obj] = (
            b"<< /Type /Page /Parent 2 0 R /Contents %d 0 R "
            b"/Resources << /Font << /F1 3 0 R >> >> >>" % content_obj)
        if isinstance(content, tuple):
            objects[content_obj] = content
        else:
            objects[content_obj] = (
                b"<< /Length %d >>" % len(content), content)
    objects[2] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (
        b" ".join(kids), len(pages))
    objects.update(extra or {})
    return make_pdf(objects)


PAGE_ONE = (b"BT /F1 12 Tf 72 720 Td (A biblioteca n\\343o tem dono.) Tj "
            b"0 -14 Td [(Cap) 40 (\\355tulo) -300 (Um)] TJ ET")
PAGE_TWO = b"BT /F1 12 Tf (Segundo & <script>alert(1)</script>) Tj ET"


def test_pages_in_tree_order_with_shown_text():
    pdf = book([PAGE_ONE, PAGE_TWO])
    text = extract_pdf_text(pdf)
    assert [page.number for page in text.pages] == [1, 2]
    # Octal escapes decode as WinAnsi; a wide TJ gap is a word gap,
    # a narrow one is kerning inside a word.
    assert text.pages[0].lines == [
        "A biblioteca não tem dono.", "Capítulo Um"]
    assert text.pages[1].lines == ["Segundo & <script>alert(1)</script>"]
    assert text.has_text and not text.truncated


def test_flate_and_hex_strings_and_quote_operators():
    content = (b"BT /F1 12 Tf <48657820737472696e67> Tj "
               b"(next line) ' 1 2 (quoted) \" ET")
    compressed = zlib.compress(content)
    pdf = book([(b"<< /Length %d /Filter /FlateDecode >>" % len(compressed),
                 compressed)])
    text = extract_pdf_text(pdf)
    assert text.pages[0].lines == ["Hex string", "next line", "quoted"]


def test_tounicode_map_decodes_subset_glyph_codes():
    cmap = (b"/CIDInit /ProcSet findresource begin 12 dict begin "
            b"begincmap 1 begincodespacerange <0000> <FFFF> endcodespacerange "
            b"2 beginbfchar <0001> <0041> <0002> <00E3> endbfchar "
            b"1 beginbfrange <0010> <0012> <0061> endbfrange "
            b"endcmap end end")
    font = (b"<< /Type /Font /Subtype /Type0 /BaseFont /Subset "
            b"/ToUnicode 4 0 R >>")
    # Codes 0001 0002 0010 0011 0012 0099(unmapped) -> A ã a b c
    content = b"BT /F1 12 Tf <000100020010001100120099> Tj ET"
    pdf = book([content], font=font, extra={
        4: (b"<< /Length %d >>" % len(cmap), cmap)})
    text = extract_pdf_text(pdf)
    assert text.pages[0].lines == ["Aãabc"]


def test_object_stream_pages_are_read():
    # Compressed-era files pack page dictionaries in object streams.
    packed = b"<< /Type /Page /Parent 2 0 R /Contents 5 0 R " \
             b"/Resources << /Font << /F1 3 0 R >> >> >>"
    header = b"4 0 "
    stream = zlib.compress(header + packed)
    content = b"BT /F1 12 Tf (packed page) Tj ET"
    pdf = make_pdf({
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: b"<< /Type /Pages /Kids [4 0 R] /Count 1 >>",
        3: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        5: (b"<< /Length %d >>" % len(content), content),
        6: (b"<< /Type /ObjStm /N 1 /First %d /Length %d "
            b"/Filter /FlateDecode >>" % (len(header), len(stream)), stream),
    })
    assert extract_pdf_text(pdf).pages[0].lines == ["packed page"]


def test_bad_page_noted_rest_of_book_reads():
    bomb = zlib.compress(b"BT (x) Tj ET " * 2_000_000)
    pdf = book([
        (b"<< /Length %d /Filter /JBIG2Decode >>" % 4, b"junk"),
        (b"<< /Length %d /Filter /FlateDecode >>" % len(bomb), bomb),
        PAGE_TWO,
    ])
    text = extract_pdf_text(pdf)
    assert "unsupported stream filter" in text.pages[0].note
    assert "cap" in text.pages[1].note and text.truncated
    assert text.pages[2].lines == ["Segundo & <script>alert(1)</script>"]


def test_scanned_pdf_extracts_to_no_text_not_an_error():
    pdf = book([b"q 612 0 0 792 0 0 cm /Im1 Do Q"])  # image only
    text = extract_pdf_text(pdf)
    assert not text.has_text and text.pages[0].lines == []


def test_non_pdf_and_encrypted_refused():
    with pytest.raises(PdfTextError):
        extract_pdf_text(b"<html>not a pdf</html>")
    encrypted = make_pdf(
        {1: b"<< /Type /Catalog /Pages 2 0 R >>",
         2: b"<< /Type /Pages /Kids [] /Count 0 >>"},
        trailer_extra=b"/Encrypt 9 0 R")
    with pytest.raises(PdfTextError, match="encrypted"):
        extract_pdf_text(encrypted)


def _shelf_with(data, fmt):
    node = Node(name="shelf")
    identity = Identity.generate()
    record = node.add_work(data, identity, title="Livro <b>Teste</b>",
                           author="Autora", format=fmt, license="public domain")
    return node, record


def test_reader_opens_pdf_escaped():
    node, record = _shelf_with(book([PAGE_ONE, PAGE_TWO]), "pdf")
    page = Reader(node).read_page(record.work_id).decode()
    assert "Page 1" in page and "A biblioteca não tem dono." in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page
    assert "<script>alert" not in page


def test_reader_pdf_claimed_html_and_scanned_are_honest():
    node, record = _shelf_with(b"<html><script>alert(1)</script></html>", "pdf")
    page = Reader(node).read_page(record.work_id).decode()
    assert "could not be opened as one" in page
    assert "<script>alert" not in page

    node, record = _shelf_with(book([b"/Im1 Do"]), "pdf")
    page = Reader(node).read_page(record.work_id).decode()
    assert "No text or page images could be extracted" in page
    assert "scanned" in page


def test_catalog_only_pdf_is_never_fetched():
    origin, record = _shelf_with(book([PAGE_ONE]), "pdf")
    reader_node = Node(name="reader")
    reader_node.sync_from(origin)  # catalog + chunks: held now
    assert Reader(reader_node).read_page(record.work_id) is not None
    catalog_only = Node(name="catalog-only")
    for rec in origin.records.values():
        catalog_only.records[rec.record_id] = rec
    assert Reader(catalog_only).read_page(record.work_id) is None
    work_page = Reader(catalog_only).work_page(record.work_id).decode()
    assert "catalog only" in work_page and "Read here" not in work_page
