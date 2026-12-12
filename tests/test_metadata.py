"""EPUB metadata extraction: prefill, explicit wins, hostile files."""

import io
import zipfile

import pytest

from cypherlibrary.cli import main
from cypherlibrary.metadata import MetadataError, extract_epub_metadata
from cypherlibrary.node import Node

CONTAINER = """<?xml version="1.0"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles><rootfile full-path="OEBPS/content.opf"
    media-type="application/oebps-package+xml"/></rootfiles>
</container>"""


def make_epub(opf_body, *, container=CONTAINER, mimetype="application/epub+zip",
              extra=None):
    opf = f"""<?xml version="1.0" encoding="UTF-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">{opf_body}</metadata>
  <manifest/><spine/>
</package>"""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        if mimetype is not None:
            archive.writestr("mimetype", mimetype)
        if container is not None:
            archive.writestr("META-INF/container.xml", container)
        archive.writestr("OEBPS/content.opf", opf)
        for name, data in (extra or {}).items():
            archive.writestr(name, data)
    return buffer.getvalue()


FULL = """
<dc:title>Dom Casmurro</dc:title>
<dc:creator>Machado de Assis</dc:creator>
<dc:creator>Second Hand</dc:creator>
<dc:language>pt-BR</dc:language>
<dc:date>1899-01-01</dc:date>
<dc:identifier>urn:isbn:978-85-359-0277-5</dc:identifier>
<dc:identifier>https://doi.org/10.1234/example.1</dc:identifier>
<dc:subject>Romance</dc:subject>
<dc:subject>romance</dc:subject>
<dc:subject>Classic</dc:subject>
<dc:rights>Public domain</dc:rights>
"""


def test_extracts_dublin_core():
    found = extract_epub_metadata(make_epub(FULL))
    assert found.title == "Dom Casmurro"
    assert found.author == "Machado de Assis; Second Hand"
    assert found.year == 1899
    assert found.language == "pt-BR"
    assert found.isbn == "978-85-359-0277-5"
    assert found.doi == "10.1234/example.1"
    assert found.rights == "Public domain"
    assert found.tags == ["Romance", "Classic"]  # deduped case-insensitively


def test_missing_fields_stay_empty_not_guessed():
    found = extract_epub_metadata(make_epub("<dc:title>Only a Title</dc:title>"))
    assert found.title == "Only a Title"
    assert found.author == "" and found.year is None and found.tags == []


def test_year_variants_and_nonsense():
    assert extract_epub_metadata(
        make_epub("<dc:date>1911</dc:date>")).year == 1911
    assert extract_epub_metadata(
        make_epub("<dc:date>unknown</dc:date>")).year is None
    assert extract_epub_metadata(
        make_epub("<dc:date>99999</dc:date>")).year is None


def test_lone_opf_without_container():
    found = extract_epub_metadata(
        make_epub("<dc:title>No Container</dc:title>", container=None))
    assert found.title == "No Container"


def test_not_a_zip_and_wrong_mimetype_refused():
    with pytest.raises(MetadataError):
        extract_epub_metadata(b"plain text, not a book")
    with pytest.raises(MetadataError):
        extract_epub_metadata(make_epub(FULL, mimetype="text/html"))


def test_dtd_entity_expansion_refused():
    hostile = ('<!DOCTYPE package [<!ENTITY x "boom">]>'
               "<dc:title>&x;</dc:title>")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("META-INF/container.xml", CONTAINER)
        archive.writestr("OEBPS/content.opf", hostile)
    with pytest.raises(MetadataError):
        extract_epub_metadata(buffer.getvalue())


def test_package_path_escaping_archive_refused():
    container = CONTAINER.replace("OEBPS/content.opf", "../outside.opf")
    with pytest.raises(MetadataError):
        extract_epub_metadata(make_epub(FULL, container=container))


def test_oversized_opf_refused():
    big = "<dc:title>" + "x" * (1024 * 1024) + "</dc:title>"
    with pytest.raises(MetadataError):
        extract_epub_metadata(make_epub(big))


def test_fields_cleaned_and_truncated_to_catalog_limits():
    body = ("<dc:title>  A\tTitle\n with   space </dc:title>"
            "<dc:creator>" + "a" * 5000 + "</dc:creator>")
    found = extract_epub_metadata(make_epub(body))
    assert found.title == "A Title with space"
    assert len(found.author) == 2000


def test_cli_add_prefills_and_explicit_fields_win(tmp_path, capsys):
    book = tmp_path / "book.epub"
    book.write_bytes(make_epub(FULL))
    data = tmp_path / "shelf"
    assert main(["--data", str(data), "add", str(book),
                 "--use-epub-metadata", "--author", "Corrected Author",
                 "--provenance", "test fixture"]) == 0
    out = capsys.readouterr().out
    assert "Metadata read from the EPUB" in out
    node = Node(name="check", path=data)
    (record,) = node.records.values()
    assert record.title == "Dom Casmurro"
    assert record.author == "Corrected Author"  # explicit wins
    assert record.year == 1899 and record.language == "pt-BR"
    assert record.isbn == "978-85-359-0277-5"
    assert record.license == "Public domain"
    assert record.tags == ["Romance", "Classic"]
    assert record.validate()


def test_cli_add_without_title_or_metadata_refused(tmp_path, capsys):
    book = tmp_path / "book.epub"
    book.write_bytes(make_epub(FULL))
    assert main(["--data", str(tmp_path / "shelf"), "add", str(book)]) == 1
    assert "--title" in capsys.readouterr().err


def test_cli_hostile_epub_adds_nothing(tmp_path):
    book = tmp_path / "book.epub"
    book.write_bytes(b"not a zip")
    data = tmp_path / "shelf"
    assert main(["--data", str(data), "add", str(book),
                 "--use-epub-metadata"]) == 1
    assert Node(name="check", path=data).records == {}
