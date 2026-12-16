"""Add a book from the reader: the upload button a non-technical
owner asked for, held to the same bar as the CLI ``add``.

The form posts one file plus catalog fields; the work that lands
must be the identical content-addressed, signed, searchable object
the command line would have made. The hostile cases matter as much:
a cross-site form must not stock someone else's shelf (the same
per-process token as progress/display), the uploaded filename must
never become a path, and oversized or empty files are refused with
a friendly page, never a traceback.
"""

import http.client
import io
import re
import zipfile

import pytest

from cypherlibrary import Node, serve_reader_in_thread
from cypherlibrary.reader import MAX_UPLOAD_BYTES, Reader
from cypherlibrary.work import work_id_for

TEXT = "Capítulo um.\nUm livro enviado pelo leitor.\n".encode("utf-8")
BOUNDARY = "----liv-test-boundary"


@pytest.fixture()
def shelf(tmp_path):
    node = Node(name="upload-shelf", path=tmp_path / "shelf")
    server, base = serve_reader_in_thread(node)
    yield node, base
    server.shutdown()


def request(base, method, path, body=None, headers=None):
    conn = http.client.HTTPConnection(base.split("://", 1)[1], timeout=10)
    conn.request(method, path, body=body, headers=headers or {})
    response = conn.getresponse()
    payload = response.read()
    result = response.status, dict(response.getheaders()), payload
    conn.close()
    return result


def token_from(base):
    status, _, body = request(base, "GET", "/add")
    assert status == 200
    match = re.search(rb'name="token" value="([0-9a-f]+)"', body)
    assert match, "add page carries the form token"
    return match.group(1).decode(), body.decode()


def multipart(fields, filename, data):
    chunks = []
    for name, value in fields.items():
        chunks.append(
            f"--{BOUNDARY}\r\nContent-Disposition: form-data; "
            f'name="{name}"\r\n\r\n{value}\r\n'.encode())
    chunks.append(
        f"--{BOUNDARY}\r\nContent-Disposition: form-data; "
        f'name="book"; filename="{filename}"\r\n'
        "Content-Type: application/octet-stream\r\n\r\n".encode()
        + data + b"\r\n")
    chunks.append(f"--{BOUNDARY}--\r\n".encode())
    return b"".join(chunks)


def post_add(base, fields, filename, data):
    return request(
        base, "POST", "/add", body=multipart(fields, filename, data),
        headers={"Content-Type":
                 f"multipart/form-data; boundary={BOUNDARY}"})


def test_add_button_and_form_are_visible(shelf):
    _, base = shelf
    status, _, body = request(base, "GET", "/")
    assert status == 200
    assert '<a href="/add">Add a book</a>' in body.decode()
    _, page = token_from(base)
    assert 'enctype="multipart/form-data"' in page
    assert 'type="file" name="book"' in page
    assert "Add to my shelf" in page
    assert "<script" not in page.lower()


def test_upload_txt_lands_on_work_page_searchable_and_readable(shelf):
    node, base = shelf
    token, _ = token_from(base)
    status, headers, _ = post_add(base, {
        "token": token, "title": "Livro Enviado", "author": "Autora",
        "year": "2026", "language": "pt", "license": "Public domain",
        "tags": "teste, leitor",
    }, "livro.txt", TEXT)
    work_id = work_id_for(TEXT)
    assert status == 303
    assert headers["Location"] == f"/work/{work_id}?added=1"
    assert node.has_work(work_id)
    record = node.records_for(work_id)[0]
    assert record.title == "Livro Enviado" and record.verify()
    assert (node.path / "curator.key").is_file()

    status, _, body = request(base, "GET", headers["Location"])
    page = body.decode()
    assert status == 200 and "Added to your shelf" in page
    assert "Livro Enviado" in page

    status, _, body = request(base, "GET", "/search?q=enviado")
    assert status == 200 and work_id in body.decode()
    status, _, body = request(base, "GET", f"/read/{work_id}")
    assert status == 200 and "Um livro enviado" in body.decode()


def make_epub():
    container = (
        '<?xml version="1.0"?>\n<container version="1.0" '
        'xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
        '<rootfiles><rootfile full-path="OEBPS/content.opf" '
        'media-type="application/oebps-package+xml"/></rootfiles>'
        "</container>")
    opf = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<package xmlns="http://www.idpf.org/2007/opf" version="3.0">'
        '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
        "<dc:title>Dom Casmurro</dc:title>"
        "<dc:creator>Machado de Assis</dc:creator>"
        "<dc:language>pt-BR</dc:language>"
        "<dc:date>1899-01-01</dc:date>"
        "<dc:rights>Public domain</dc:rights>"
        "</metadata><manifest/><spine/></package>")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("mimetype", "application/epub+zip")
        archive.writestr("META-INF/container.xml", container)
        archive.writestr("OEBPS/content.opf", opf)
    return buffer.getvalue()


def test_upload_epub_prefills_metadata_from_the_file(shelf):
    node, base = shelf
    token, _ = token_from(base)
    data = make_epub()
    status, headers, _ = post_add(
        base, {"token": token}, "dom.epub", data)
    assert status == 303
    record = node.records_for(work_id_for(data))[0]
    assert record.title == "Dom Casmurro"
    assert record.author == "Machado de Assis"
    assert record.year == 1899 and record.format == "epub"


def test_duplicate_upload_says_already_on_the_shelf(shelf):
    node, base = shelf
    token, _ = token_from(base)
    fields = {"token": token, "title": "Livro Enviado"}
    assert post_add(base, fields, "livro.txt", TEXT)[0] == 303
    status, headers, _ = post_add(base, fields, "outro-nome.txt", TEXT)
    assert status == 303
    assert headers["Location"].endswith("?already=1")
    status, _, body = request(base, "GET", headers["Location"])
    assert "already on your shelf" in body.decode()
    assert len(node.records_for(work_id_for(TEXT))) == 1


def test_cross_site_form_without_token_cannot_add(shelf):
    node, base = shelf
    status, _, _ = post_add(
        base, {"token": "forged", "title": "Invasor"}, "x.txt", TEXT)
    assert status == 403
    assert not node.has_work(work_id_for(TEXT))
    assert not node.records


def test_hostile_filename_never_becomes_a_path(shelf, tmp_path):
    node, base = shelf
    token, _ = token_from(base)
    status, _, _ = post_add(
        base, {"token": token, "title": "Traversal"},
        "../../evil.txt", TEXT)
    assert status == 303
    assert node.has_work(work_id_for(TEXT))
    assert not (tmp_path / "evil.txt").exists()
    assert not list(tmp_path.rglob("evil*"))


def test_empty_and_titleless_uploads_get_friendly_pages(shelf):
    node, base = shelf
    token, _ = token_from(base)
    status, _, body = post_add(
        base, {"token": token, "title": "Vazio"}, "vazio.txt", b"")
    assert status == 400 and "empty" in body.decode()
    status, _, body = post_add(base, {"token": token}, "sem.txt", TEXT)
    assert status == 400 and "title" in body.decode()
    assert "Traceback" not in body.decode()
    assert not node.records


def test_oversized_upload_is_refused_before_reading_it_all(shelf):
    node, base = shelf
    token, _ = token_from(base)
    # Declare a body past the cap without sending it: the reader
    # must refuse on the declared length alone.
    conn = http.client.HTTPConnection(base.split("://", 1)[1], timeout=10)
    conn.putrequest("POST", "/add")
    conn.putheader("Content-Type",
                   f"multipart/form-data; boundary={BOUNDARY}")
    conn.putheader("Content-Length", str(MAX_UPLOAD_BYTES + 2_000_000))
    conn.endheaders()
    response = conn.getresponse()
    body = response.read().decode()
    conn.close()
    assert response.status == 413
    assert "too large" in body
    assert not node.records
    # The unit-level cap agrees, whatever the transport said.
    reader = Reader(node)
    with pytest.raises(ValueError, match="larger than"):
        reader.add_upload({"title": "Grande"}, "g.txt",
                          b"x" * (MAX_UPLOAD_BYTES + 1))


def test_reflected_metadata_is_escaped(shelf):
    _, base = shelf
    token, _ = token_from(base)
    status, _, body = post_add(base, {
        "token": token, "title": "<script>alert(1)</script>",
        "year": "not-a-year",
    }, "x.txt", TEXT)
    page = body.decode()
    assert status == 400
    assert "<script>alert(1)</script>" not in page
    assert "&lt;script&gt;" in page
