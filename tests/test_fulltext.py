"""Full-text search inside held works: matching, bounds, hostile text.

The words inside a held work are untrusted like its metadata: a
snippet must display as inert text in the reader and as one printable
line in the CLI, and searching must never fetch a catalog-only work.
"""

import io
import zipfile

from cypherlibrary import Identity, Node
from cypherlibrary.reader import Reader


def add(node, curator, data, title, fmt):
    return node.add_work(
        data, curator, title=title, author="Autora Exemplo",
        language="pt", license="Public domain", format=fmt,
    )


def make_epub(paragraph):
    container = (
        '<?xml version="1.0"?><container version="1.0" '
        'xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
        '<rootfiles><rootfile full-path="OEBPS/content.opf" '
        'media-type="application/oebps-package+xml"/></rootfiles></container>'
    )
    opf = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<package xmlns="http://www.idpf.org/2007/opf" version="3.0">'
        '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
        "<dc:title>Livro</dc:title></metadata>"
        '<manifest><item id="c1" href="cap1.xhtml" '
        'media-type="application/xhtml+xml"/></manifest>'
        '<spine><itemref idref="c1"/></spine></package>'
    )
    chapter = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml">'
        "<head><title>Capítulo Um</title></head>"
        f"<body><p>{paragraph}</p></body></html>"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("mimetype", "application/epub+zip")
        archive.writestr("META-INF/container.xml", container)
        archive.writestr("OEBPS/content.opf", opf)
        archive.writestr("OEBPS/cap1.xhtml", chapter)
    return buffer.getvalue()


def make_pdf(text):
    content = f"BT /F1 12 Tf ({text}) Tj ET".encode()
    objects = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: b"<< /Type /Pages /Kids [10 0 R] /Count 1 >>",
        3: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica "
           b"/Encoding /WinAnsiEncoding >>",
        10: b"<< /Type /Page /Parent 2 0 R /Contents 11 0 R "
            b"/Resources << /Font << /F1 3 0 R >> >> >>",
        11: (b"<< /Length %d >>" % len(content), content),
    }
    out = [b"%PDF-1.7\n"]
    for number in sorted(objects):
        value = objects[number]
        out.append(b"%d 0 obj\n" % number)
        if isinstance(value, tuple):
            out.append(value[0] + b"\nstream\n" + value[1] + b"\nendstream\n")
        else:
            out.append(value + b"\n")
        out.append(b"endobj\n")
    out.append(b"trailer\n<< /Root 1 0 R >>\n%%EOF\n")
    return b"".join(out)


def test_txt_accent_insensitive_all_tokens_and_ranking():
    node, curator = Node(name="ft"), Identity.generate()
    add(node, curator, "A biblioteca não tem dono. Biblioteca livre."
        .encode(), "Um", "txt")
    add(node, curator, "Só biblioteca aqui.".encode(), "Dois", "txt")
    report = node.search_full_text("biblioteca nao")
    assert [h.record.title for h in report.hits] == ["Um"]
    assert report.hits[0].occurrences == 3
    assert "não" in report.hits[0].snippet
    assert report.scanned == 2 and report.skipped == 0
    assert not report.truncated
    # A token nowhere in the text means no hit, however common the rest.
    assert node.search_full_text("biblioteca inexistente").hits == []
    assert node.search_full_text("").hits == []


def test_epub_and_pdf_locations():
    node, curator = Node(name="ft"), Identity.generate()
    add(node, curator, make_epub("O farol guarda a costa."),
        "Epub", "epub")
    add(node, curator, make_pdf("O farol guarda o porto."), "Pdf", "pdf")
    report = node.search_full_text("farol")
    by_title = {h.record.title: h for h in report.hits}
    assert by_title["Epub"].location == "Capítulo Um"
    assert by_title["Pdf"].location == "page 1"
    assert "costa" in by_title["Epub"].snippet


def test_catalog_only_and_unparseable_never_searched_as_is():
    node, curator = Node(name="ft"), Identity.generate()
    held = add(node, curator, b"palavra secreta aqui", "Held", "txt")
    # Same curator, a work this shelf knows only from the catalog:
    other = Node(name="other")
    remote = add(other, curator, b"palavra secreta remota", "Remote", "txt")
    node.records[remote.record_id] = remote
    assert not node.has_work(remote.work_id)
    # Claimed EPUB whose bytes are plain text containing the query:
    add(node, curator, b"palavra secreta disfarcada", "Fake", "epub")
    report = node.search_full_text("secreta")
    assert [h.record.work_id for h in report.hits] == [held.work_id]
    assert report.skipped == 1


def test_hostile_snippet_escaped_in_reader_and_clean():
    node, curator = Node(name="ft"), Identity.generate()
    add(node, curator,
        "<script>alert(1)</script> farol \x1b[31mvermelho".encode(),
        "Hostil", "txt")
    report = node.search_full_text("farol")
    assert "\x1b" not in report.hits[0].snippet
    page = Reader(node).search("farol", full_text=True).decode()
    assert "&lt;script&gt;" in page and "<script>alert" not in page
    assert "inside held works" in page and "checked" in page
    # Catalog search still works and does not claim the text match.
    catalog = Reader(node).search("farol").decode()
    assert "0 work(s) match in the local catalog" in catalog
