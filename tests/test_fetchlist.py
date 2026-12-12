"""Fetch lists: dry run dials nothing; --apply verifies before signing."""

import hashlib
import io
import json
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from cypherlibrary.cli import main
from cypherlibrary.fetchlist import (
    FetchListError,
    apply_fetch_list,
    parse_fetch_list,
)
from cypherlibrary.identity import Identity
from cypherlibrary.node import Node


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


class Shelf:
    """A tiny static file server that counts its hits."""

    def __init__(self, files, redirects=None):
        self.files = files
        self.redirects = redirects or {}
        self.hits = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                outer.hits.append(self.path)
                self.path = self.path.split('?', 1)[0]
                if self.path in outer.redirects:
                    self.send_response(302)
                    self.send_header("Location", outer.redirects[self.path])
                    self.end_headers()
                    return
                data = outer.files.get(self.path)
                if data is None:
                    self.send_response(404)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(
            target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def close(self):
        self.server.shutdown()


@pytest.fixture()
def shelf():
    server = Shelf({
        "/dom.epub": make_epub(),
        "/notes.txt": "A short original note.\n".encode(),
        "/fake.pdf": b"<html>not a pdf</html>",
        "/binary.txt": b"\xff\xfe\x00binary",
    }, redirects={
        "/moved.txt": "/notes.txt",
        "/loop.txt": "/loop.txt",
        "/inside.txt": "http://localhost:9/secret.txt",
    })
    yield server
    server.close()


def list_bytes(works):
    return json.dumps(
        {"format": "cypherlibrary-fetch-list/1", "works": works}
    ).encode()


def local_plan(works):
    return parse_fetch_list(list_bytes(works),
                            allow_http=True, allow_private=True)


def test_parse_rejects_bad_structure_and_fields():
    with pytest.raises(FetchListError):
        parse_fetch_list(b"not json")
    with pytest.raises(FetchListError):
        parse_fetch_list(json.dumps({"format": "other", "works": []}).encode())
    with pytest.raises(FetchListError):
        parse_fetch_list(list_bytes([{"url": "https://x.example/a.txt"}] * 101))
    plan = parse_fetch_list(list_bytes([
        {"url": "https://x.example/a.txt", "title": "A", "surprise": 1},
        {"url": "https://x.example/b.txt", "title": "B", "year": "1899"},
        {"url": "https://x.example/c.txt", "title": "C", "sha256": "xyz"},
        {"url": "https://user:pw@x.example/d.txt", "title": "D"},
        {"url": "https://x.example/e.txt#frag", "title": "E"},
        {"url": "https://x.example/f.txt"},
        {"url": "https://x.example/f.txt", "title": "dup"},
    ]))
    assert plan.ready == []
    problems = " | ".join(entry.problem for entry in plan.skipped)
    for expected in ("unknown fields", "year", "sha256", "credentials",
                     "fragment", "title", "duplicate"):
        assert expected in problems


def test_https_and_public_only_by_default():
    plan = parse_fetch_list(list_bytes([
        {"url": "http://x.example/a.txt", "title": "A"},
        {"url": "https://127.0.0.1/a.txt", "title": "B"},
        {"url": "https://192.168.1.5/a.txt", "title": "C"},
        {"url": "https://shelf.local/a.txt", "title": "D"},
        {"url": "https://x.example/a.txt", "title": "E"},
    ]))
    assert [entry.title for entry in plan.ready] == ["E"]
    assert "HTTPS-only" in plan.skipped[0].problem
    assert all("private" in entry.problem for entry in plan.skipped[1:])


def test_dry_run_dials_and_signs_nothing(shelf, tmp_path, capsys):
    listing = tmp_path / "list.json"
    listing.write_bytes(list_bytes([{
        "url": f"{shelf.base}/notes.txt", "title": "Notes",
        "license": "Public domain"}]))
    data_dir = tmp_path / "shelf"
    code = main(["--data", str(data_dir), "fetch-list", str(listing),
                 "--allow-http", "--allow-private"])
    assert code == 0
    out = capsys.readouterr().out
    assert "Dry run: nothing dialed" in out
    assert shelf.hits == []
    assert Node(name="check", path=data_dir).records == {}


def test_apply_fetches_verifies_and_pins(shelf, tmp_path):
    node = Node(name="mine", path=tmp_path / "shelf")
    epub = shelf.files["/dom.epub"]
    plan = local_plan([
        {"url": f"{shelf.base}/dom.epub",
         "sha256": hashlib.sha256(epub).hexdigest()},
        {"url": f"{shelf.base}/notes.txt?token=secret",
         "title": "Notes", "license": "CC0"},
    ])
    report = apply_fetch_list(node, Identity.generate(), plan,
                              allow_http=True, allow_private=True)
    assert len(report.added) == 2 and report.skipped == []
    records = {r.title: r for r in node.records.values()}
    # Title/author/license/language came from the EPUB itself.
    dom = records["Dom Casmurro"]
    assert dom.author == "Machado de Assis"
    assert dom.license == "Public domain" and dom.language == "pt-BR"
    assert node.has_work(dom.work_id)
    # Provenance defaults to the source URL, query stripped.
    assert records["Notes"].provenance == \
        f"Fetched from {shelf.base}/notes.txt"
    # Re-running is idempotent.
    again = apply_fetch_list(node, Identity.generate(), plan,
                             allow_http=True, allow_private=True)
    assert again.added == []
    assert all("already held" in reason for _, reason in again.skipped)


def test_sha256_and_size_pins_refuse_changed_bytes(shelf, tmp_path):
    node = Node(name="mine", path=tmp_path / "shelf")
    plan = local_plan([
        {"url": f"{shelf.base}/notes.txt", "title": "Notes",
         "license": "CC0", "sha256": "0" * 64},
        {"url": f"{shelf.base}/dom.epub", "size": 12},
    ])
    report = apply_fetch_list(node, Identity.generate(), plan,
                              allow_http=True, allow_private=True)
    assert report.added == []
    reasons = " | ".join(reason for _, reason in report.skipped)
    assert "sha256 pin mismatch" in reasons
    assert "size pin mismatch" in reasons
    assert node.records == {}


def test_unknown_rights_and_format_lies_are_skipped(shelf, tmp_path):
    node = Node(name="mine", path=tmp_path / "shelf")
    plan = local_plan([
        {"url": f"{shelf.base}/notes.txt", "title": "No rights"},
        {"url": f"{shelf.base}/fake.pdf", "title": "Fake",
         "license": "Public domain"},
        {"url": f"{shelf.base}/binary.txt", "title": "Binary",
         "license": "Public domain"},
        {"url": f"{shelf.base}/missing.txt", "title": "Gone",
         "license": "Public domain"},
    ])
    report = apply_fetch_list(node, Identity.generate(), plan,
                              allow_http=True, allow_private=True)
    assert report.added == [] and node.records == {}
    reasons = " | ".join(reason for _, reason in report.skipped)
    assert "unknown rights" in reasons
    assert "do not match the stated pdf" in reasons
    assert "not UTF-8" in reasons
    assert "HTTP 404" in reasons


def test_entry_title_wins_but_mismatch_is_reported(shelf, tmp_path):
    node = Node(name="mine", path=tmp_path / "shelf")
    plan = local_plan([{
        "url": f"{shelf.base}/dom.epub", "title": "Wrong Title",
        "license": "Something else"}])
    report = apply_fetch_list(node, Identity.generate(), plan,
                              allow_http=True, allow_private=True)
    assert [title for title, _ in report.added] == ["Wrong Title"]
    notes = " | ".join(report.notes)
    assert "Dom Casmurro" in notes and "Public domain" in notes


def test_redirects_followed_but_not_into_the_lan(shelf, tmp_path):
    node = Node(name="mine", path=tmp_path / "shelf")
    plan = local_plan([
        {"url": f"{shelf.base}/moved.txt", "title": "Moved",
         "license": "CC0"},
        {"url": f"{shelf.base}/loop.txt", "title": "Loop",
         "license": "CC0"},
    ])
    report = apply_fetch_list(node, Identity.generate(), plan,
                              allow_http=True, allow_private=True)
    assert [title for title, _ in report.added] == ["Moved"]
    assert len(report.skipped) == 1  # redirect loop gives up

    # A public entry URL must not redirect into the LAN, and HTTPS
    # must not redirect down to HTTP: each hop is re-checked.
    from cypherlibrary.fetchlist import _CheckedRedirect

    class FakeRequest:
        def __init__(self, url):
            self.full_url = url

    handler = _CheckedRedirect(allow_http=False, allow_private=False)
    with pytest.raises(FetchListError, match="redirect refused"):
        handler.redirect_request(
            FakeRequest("https://x.example/a.txt"), None, 302, "Found",
            {}, "https://localhost:9/secret.txt")
    with pytest.raises(FetchListError, match="redirect refused"):
        handler.redirect_request(
            FakeRequest("https://x.example/a.txt"), None, 302, "Found",
            {}, "http://x.example/a.txt")


def test_download_cap_and_total_cap(shelf, tmp_path):
    node = Node(name="mine", path=tmp_path / "shelf")
    plan = local_plan([
        {"url": f"{shelf.base}/notes.txt", "title": "Notes",
         "license": "CC0"},
        {"url": f"{shelf.base}/dom.epub"},
    ])
    capped = apply_fetch_list(node, Identity.generate(), plan,
                              allow_http=True, allow_private=True,
                              max_work_bytes=4)
    assert capped.added == []
    assert all("cap" in reason for _, reason in capped.skipped)

    node2 = Node(name="mine2", path=tmp_path / "shelf2")
    total = apply_fetch_list(node2, Identity.generate(), plan,
                             allow_http=True, allow_private=True,
                             max_total_bytes=1)
    assert len(total.added) == 1
    assert "total download cap" in total.skipped[0][1]


def test_cli_apply_end_to_end(shelf, tmp_path, capsys):
    listing = tmp_path / "list.json"
    listing.write_bytes(list_bytes([{
        "url": f"{shelf.base}/dom.epub",
        "license": "Public domain"}]))
    data_dir = tmp_path / "shelf"
    code = main(["--data", str(data_dir), "fetch-list", str(listing),
                 "--apply", "--allow-http", "--allow-private"])
    assert code == 0
    out = capsys.readouterr().out
    assert "added 'Dom Casmurro'" in out
    assert "1 added, 0 skipped" in out
    node = Node(name="check", path=data_dir)
    assert [r.title for r in node.records.values()] == ["Dom Casmurro"]
