"""Bulk import: dry-run plan first, signing only on --apply."""

import io
import zipfile

import pytest

from cypherlibrary.bulk import (
    BulkError,
    apply_bulk_import,
    plan_bulk_import,
)
from cypherlibrary.cli import main
from cypherlibrary.identity import Identity
from cypherlibrary.node import Node
from cypherlibrary.work import work_id_for


def make_epub(title="Dom Casmurro", rights="Public domain"):
    opf = f"""<?xml version="1.0" encoding="UTF-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:title>{title}</dc:title><dc:creator>Machado de Assis</dc:creator>
    <dc:language>pt-BR</dc:language><dc:rights>{rights}</dc:rights>
  </metadata><manifest/><spine/></package>"""
    container = """<?xml version="1.0"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles><rootfile full-path="OEBPS/content.opf"
    media-type="application/oebps-package+xml"/></rootfiles>
</container>"""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("mimetype", "application/epub+zip")
        archive.writestr("META-INF/container.xml", container)
        archive.writestr("OEBPS/content.opf", opf)
    return buffer.getvalue()


def make_pdf(title=b"Paper Title"):
    return (b"%PDF-1.7\n5 0 obj\n<< /Title (" + title +
            b") /Author (Jane Doe) >>\nendobj\n"
            b"trailer\n<< /Size 6 /Info 5 0 R >>\n%%EOF\n")


@pytest.fixture()
def folder(tmp_path):
    books = tmp_path / "books"
    books.mkdir()
    (books / "dom.epub").write_bytes(make_epub())
    (books / "paper.pdf").write_bytes(make_pdf())
    (books / "notes_on_a_shelf.md").write_text("# Notes\n", encoding="utf-8")
    return books


def test_plan_reads_metadata_and_filename_titles(folder):
    plan = plan_bulk_import(folder, license="Shared license",
                            provenance="Test collection", tags=["starter"])
    by_name = {item.path.name: item for item in plan.ready}
    assert set(by_name) == {"dom.epub", "paper.pdf", "notes_on_a_shelf.md"}
    assert by_name["dom.epub"].title == "Dom Casmurro"
    assert by_name["dom.epub"].title_source == "EPUB metadata"
    # A file's own stated rights win over the shared license.
    assert by_name["dom.epub"].license == "Public domain"
    assert by_name["paper.pdf"].license == "Shared license"
    assert by_name["notes_on_a_shelf.md"].title == "notes on a shelf"
    assert by_name["notes_on_a_shelf.md"].title_source == "filename"
    assert all("starter" in item.tags for item in plan.ready)
    assert all(item.provenance == "Test collection" for item in plan.ready)


def test_plan_skips_with_reasons(folder, tmp_path):
    (folder / "zz-copy.epub").write_bytes(make_epub())  # same bytes as dom.epub
    (folder / "broken.epub").write_bytes(b"not a zip")
    (folder / "untitled.pdf").write_bytes(make_pdf(title=b""))
    (folder / "photo.jpg").write_bytes(b"\xff\xd8")
    (folder / "empty.txt").write_bytes(b"")
    (folder / ".hidden.txt").write_text("x", encoding="utf-8")
    outside = tmp_path / "outside.txt"
    outside.write_text("secret", encoding="utf-8")
    (folder / "link.txt").symlink_to(outside)
    plan = plan_bulk_import(folder)
    reasons = {item.path.name: item.reason for item in plan.skipped}
    assert "duplicate" in reasons["zz-copy.epub"]
    assert "metadata refused" in reasons["broken.epub"]
    assert "no title" in reasons["untitled.pdf"]
    assert "unsupported" in reasons["photo.jpg"]
    assert "empty" in reasons["empty.txt"]
    assert "hidden" in reasons[".hidden.txt"]
    assert "symlink" in reasons["link.txt"]
    assert len(plan.ready) == 3


def test_recursive_is_opt_in(folder):
    sub = folder / "more"
    sub.mkdir()
    (sub / "extra.txt").write_text("extra", encoding="utf-8")
    assert len(plan_bulk_import(folder).ready) == 3
    assert len(plan_bulk_import(folder, recursive=True).ready) == 4


def test_caps_and_bad_folder(folder, tmp_path):
    plan = plan_bulk_import(folder, max_files=2)
    assert len(plan.items) == 3 and "cap" in plan.items[-1].reason
    plan = plan_bulk_import(folder, max_file_bytes=5)
    assert not plan.ready
    assert all("cap" in item.reason for item in plan.skipped)
    with pytest.raises(BulkError):
        plan_bulk_import(tmp_path / "missing")
    with pytest.raises(BulkError):
        plan_bulk_import(folder / "dom.epub")


def test_apply_signs_pins_and_is_idempotent(folder):
    node = Node(name="shelf")
    identity = Identity.generate()
    plan = plan_bulk_import(folder)
    report = apply_bulk_import(node, identity, plan)
    assert len(report.added) == 3 and not report.skipped
    assert all(node.has_work(wid) for wid in report.added)
    assert {r.title for r in node.records.values()} >= {"Dom Casmurro"}
    # Re-planning against what is held: everything is a duplicate now.
    again = plan_bulk_import(folder, held_work_ids=set(report.added))
    assert not again.ready
    assert all("already held" in item.reason for item in again.skipped)


def test_apply_refuses_file_changed_since_plan(folder):
    node = Node(name="shelf")
    plan = plan_bulk_import(folder)
    (folder / "notes_on_a_shelf.md").write_text("replaced", encoding="utf-8")
    report = apply_bulk_import(node, Identity.generate(), plan)
    assert len(report.added) == 2
    assert "changed since the plan" in report.skipped[0][1]
    assert work_id_for(b"replaced") not in report.added


def test_cli_dry_run_signs_nothing_then_apply(folder, tmp_path, capsys):
    data = str(tmp_path / "shelf")
    assert main(["--data", data, "add-many", str(folder),
                 "--provenance", "Test collection"]) == 0
    out = capsys.readouterr().out
    assert "Dry run" in out and "Dom Casmurro" in out
    assert Node(name="check", path=tmp_path / "shelf").records == {}
    assert main(["--data", data, "add-many", str(folder), "--apply",
                 "--provenance", "Test collection"]) == 0
    assert "3 added" in capsys.readouterr().out
    node = Node(name="check", path=tmp_path / "shelf")
    assert len(node.records) == 3
    assert all(r.provenance == "Test collection"
               for r in node.records.values())
    # Second apply: nothing new, reported as such, not an error loop.
    assert main(["--data", data, "add-many", str(folder)]) == 0
    assert "0 to add" in capsys.readouterr().out
