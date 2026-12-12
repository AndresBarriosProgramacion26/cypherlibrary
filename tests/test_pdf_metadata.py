"""PDF metadata extraction: XMP first, Info dictionary fills gaps,
hostile files refused, file facts never dressed as work facts."""

import pytest

from cypherlibrary.cli import main
from cypherlibrary.metadata import MetadataError, extract_pdf_metadata
from cypherlibrary.node import Node


def make_pdf(info: bytes = b"", extra_objects: bytes = b"",
             xmp: bytes = b"") -> bytes:
    """A minimal classic-xref-shaped PDF: object 5 is the Info
    dictionary the trailer points to."""
    parts = [b"%PDF-1.7\n"]
    if xmp:
        parts.append(b"4 0 obj\n<< /Type /Metadata /Subtype /XML "
                     b"/Length " + str(len(xmp)).encode() +
                     b" >>\nstream\n" + xmp + b"\nendstream\nendobj\n")
    parts.append(extra_objects)
    if info:
        parts.append(b"5 0 obj\n<< " + info + b" >>\nendobj\n")
    parts.append(b"trailer\n<< /Size 6 /Info 5 0 R >>\n%%EOF\n")
    return b"".join(parts)


XMP = b"""<?xpacket begin="\xef\xbb\xbf" id="W5M0MpCehiHzreSzNTczkc9d"?>
<x:xmpmeta xmlns:x="adobe:ns:meta/">
 <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
  <rdf:Description rdf:about=""
    xmlns:dc="http://purl.org/dc/elements/1.1/"
    xmlns:pdf="http://ns.adobe.com/pdf/1.3/">
   <dc:title><rdf:Alt><rdf:li xml:lang="x-default">XMP Title</rdf:li></rdf:Alt></dc:title>
   <dc:creator><rdf:Seq><rdf:li>First Author</rdf:li><rdf:li>Second Author</rdf:li></rdf:Seq></dc:creator>
   <dc:language><rdf:Bag><rdf:li>pt-BR</rdf:li></rdf:Bag></dc:language>
   <dc:date><rdf:Seq><rdf:li>1911-03-02</rdf:li></rdf:Seq></dc:date>
   <dc:identifier>urn:isbn:978-85-000-0000-0</dc:identifier>
   <dc:subject><rdf:Bag><rdf:li>history</rdf:li><rdf:li>History</rdf:li></rdf:Bag></dc:subject>
   <dc:rights><rdf:Alt><rdf:li>Public domain</rdf:li></rdf:Alt></dc:rights>
   <pdf:Keywords>classics, history</pdf:Keywords>
  </rdf:Description>
 </rdf:RDF>
</x:xmpmeta>
<?xpacket end="w"?>"""


def test_info_dictionary_prefill():
    found = extract_pdf_metadata(make_pdf(
        b"/Title (The \\(Real\\) Title) /Author (Jane Doe) "
        b"/Creator (Some PDF Tool) /Producer (Other Tool) "
        b"/CreationDate (D:20240101000000Z) "
        b"/Keywords (classics, history; classics)"
    ))
    assert found.title == "The (Real) Title"
    assert found.author == "Jane Doe"  # /Creator is software, not author
    assert found.year is None  # file creation is not publication
    assert found.tags == ["classics", "history"]


def test_xmp_wins_over_info_and_fills_the_rest():
    found = extract_pdf_metadata(make_pdf(
        b"/Title (Info Title) /Author (Info Author)",
        xmp=XMP,
    ))
    assert found.title == "XMP Title"
    assert found.author == "First Author; Second Author"
    assert found.language == "pt-BR"
    assert found.year == 1911
    assert found.isbn == "978-85-000-0000-0"
    assert found.rights == "Public domain"
    assert found.tags == ["history", "classics"]  # deduped case-insensitively


def test_utf16_hex_and_escaped_literal_strings():
    title = "Ação e Reação".encode("utf-16-be")
    found = extract_pdf_metadata(make_pdf(
        b"/Title <FEFF" + title.hex().upper().encode() + b"> "
        b"/Author (Line\\nBreak \\050paren\\051)"
    ))
    assert found.title == "Ação e Reação"
    assert found.author == "Line Break (paren)"  # cleaned to one line


def test_bookmark_title_is_not_the_work_title():
    # Outline entries carry /Title too; only the trailer's Info counts.
    outline = b"6 0 obj\n<< /Title (Chapter One) /Parent 7 0 R >>\nendobj\n"
    found = extract_pdf_metadata(make_pdf(
        b"/Author (Jane Doe)", extra_objects=outline))
    assert found.title == ""
    assert found.author == "Jane Doe"


def test_no_metadata_means_empty_not_guessed():
    found = extract_pdf_metadata(make_pdf())
    assert found.title == found.author == found.language == ""
    assert found.year is None and found.tags == []


def test_hostile_and_non_pdf_refused():
    with pytest.raises(MetadataError):
        extract_pdf_metadata(b"not a pdf at all")
    dtd = XMP.replace(b"<rdf:RDF",
                      b"<!DOCTYPE x [<!ENTITY boom \"boom\">]>\n<rdf:RDF")
    with pytest.raises(MetadataError):
        extract_pdf_metadata(make_pdf(xmp=dtd))
    huge = (b"<x:xmpmeta>" + b" " * (1024 * 1024) + b"</x:xmpmeta>")
    with pytest.raises(MetadataError):
        extract_pdf_metadata(make_pdf(xmp=huge))


def test_cli_add_with_pdf_metadata_explicit_wins(tmp_path, capsys):
    book = tmp_path / "book.pdf"
    book.write_bytes(make_pdf(
        b"/Title (Info Title) /Author (Jane Doe) /Keywords (classics)"))
    data = str(tmp_path / "shelf")
    assert main(["--data", data, "add", str(book),
                 "--use-pdf-metadata", "--title", "Chosen Title"]) == 0
    out = capsys.readouterr().out
    assert "Metadata read from the PDF" in out
    assert "title: Info Title" in out
    node = Node(name="check", path=tmp_path / "shelf")
    (record,) = node.records.values()
    assert record.title == "Chosen Title"  # explicit option wins
    assert record.author == "Jane Doe"
    assert record.tags == ["classics"]
    assert record.format == "pdf"


def test_cli_metadata_flags_are_mutually_exclusive(tmp_path):
    book = tmp_path / "book.pdf"
    book.write_bytes(make_pdf(b"/Title (T)"))
    with pytest.raises(SystemExit):
        main(["--data", str(tmp_path / "shelf"), "add", str(book),
              "--use-pdf-metadata", "--use-epub-metadata"])
