"""Reader tests: browse/search/read locally, untrusted metadata escaped.

The catalog is replicated from strangers, so the reader's core safety
property is that a signed record full of markup is displayed, never
executed; and that a loopback reader cannot be reached through a
public hostname rebound to 127.0.0.1.
"""

import http.client
import urllib.request

import pytest

from cypherlibrary import Identity, Node, serve_reader_in_thread
from cypherlibrary.reader import Reader

TEXT = "Capítulo um.\nA biblioteca não tem dono.\n".encode("utf-8")


@pytest.fixture()
def shelf():
    node = Node(name="reader-shelf")
    curator = Identity.generate()
    record = node.add_work(
        TEXT, curator, title="Biblioteca Livre", author="Autora Exemplo",
        year=1911, language="pt", license="Public domain", format="txt",
        tags=["bibliotecas"],
    )
    collection = node.publish_collection(
        curator, "Para preservar", [record.work_id], description="Leitura inicial."
    )
    return node, curator, record, collection


def fetch(base, path, host=None):
    conn = http.client.HTTPConnection(base.split("://", 1)[1], timeout=5)
    conn.request("GET", path, headers={"Host": host} if host else {})
    response = conn.getresponse()
    body = response.read()
    headers = dict(response.getheaders())
    conn.close()
    return response.status, headers, body


def test_home_search_and_work_pages(shelf):
    node, curator, record, _ = shelf
    server, base = serve_reader_in_thread(node)
    try:
        status, headers, body = fetch(base, "/")
        assert status == 200
        assert "Biblioteca Livre" in body.decode()
        assert "on your shelf" in body.decode()
        assert "default-src 'none'" in headers["Content-Security-Policy"]
        assert headers["X-Content-Type-Options"] == "nosniff"

        # Accent-insensitive local search, same as the CLI.
        status, _, body = fetch(base, "/search?q=biblioteca")
        assert status == 200 and record.work_id in body.decode()

        status, _, body = fetch(base, f"/work/{record.work_id}")
        text = body.decode()
        assert status == 200
        assert "Public domain" in text and "Read here" in text
        assert "Download verified copy" in text
    finally:
        server.shutdown()


def test_read_txt_in_place_and_download_verified(shelf):
    node, _, record, _ = shelf
    server, base = serve_reader_in_thread(node)
    try:
        status, _, body = fetch(base, f"/read/{record.work_id}")
        assert status == 200
        assert "A biblioteca não tem dono." in body.decode()

        status, headers, body = fetch(base, f"/download/{record.work_id}")
        assert status == 200 and body == TEXT
        assert headers["Content-Disposition"] == \
            'attachment; filename="biblioteca-livre.txt"'
        assert headers["Content-Type"].startswith("text/plain")
    finally:
        server.shutdown()


def test_catalog_only_work_is_honest_and_never_fetched():
    origin = Node(name="origin")
    record = origin.add_work(TEXT, Identity.generate(), title="Longe Daqui",
                             format="txt")
    reader_node = Node(name="reader", accept_work=lambda r: False)
    reader_node.sync_from(origin)  # catalog replicates, chunks do not
    assert not reader_node.has_work(record.work_id)

    reader = Reader(reader_node)
    page = reader.work_page(record.work_id).decode()
    assert "catalog only" in page and "never dials anyone" in page
    assert reader.read_page(record.work_id) is None
    assert reader.download(record.work_id) is None


def test_hostile_metadata_is_escaped_everywhere():
    node = Node()
    record = node.add_work(
        b"<script>alert(1)</script>", Identity.generate(),
        title='<script>alert("x")</script>', author='"><img src=x onerror=alert(1)>',
        license="<b>not bold</b>", format="txt",
    )
    node.publish_collection(Identity.generate(), "<script>col</script>",
                            [record.work_id], description="<svg onload=alert(1)>")
    reader = Reader(node)
    for page in (reader.home(), reader.work_page(record.work_id),
                 reader.read_page(record.work_id), reader.collections_page()):
        text = page.decode()
        assert "<script>alert" not in text
        assert "<img" not in text and "<svg" not in text  # inert escaped text only
        assert "&lt;script&gt;" in text or "&lt;svg" in text
    # The work body itself is shown as text, not markup.
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in \
        reader.read_page(record.work_id).decode()


def test_download_of_disguised_html_is_attachment_with_sandbox():
    node = Node()
    record = node.add_work(
        b"<html><script>alert(1)</script></html>", Identity.generate(),
        title='../../etc/passwd"; x="y', format="pdf",
    )
    server, base = serve_reader_in_thread(node)
    try:
        status, headers, body = fetch(base, f"/download/{record.work_id}")
        assert status == 200
        assert headers["Content-Disposition"].startswith("attachment;")
        assert ".." not in headers["Content-Disposition"]
        assert '"' not in headers["Content-Disposition"].split("filename=")[1][1:-1]
        assert headers["Content-Security-Policy"] == "sandbox"
        assert headers["X-Content-Type-Options"] == "nosniff"
        # A PDF-claimed work whose bytes are HTML is not rendered:
        # the read page says so honestly and offers the download.
        status, _, body = fetch(base, f"/read/{record.work_id}")
        assert status == 200
        assert b"could not be opened as one" in body
        assert b"<script>alert" not in body
    finally:
        server.shutdown()


def test_loopback_reader_refuses_rebound_host(shelf):
    node, _, record, _ = shelf
    server, base = serve_reader_in_thread(node)
    try:
        status, _, body = fetch(base, "/", host="evil.example")
        assert status == 403 and b"Biblioteca" not in body
        status, _, _ = fetch(base, "/", host="localhost:8789")
        assert status == 200
    finally:
        server.shutdown()


def test_collections_and_curator_pages(shelf):
    node, curator, record, collection = shelf
    reader = Reader(node)
    assert "Para preservar" in reader.collections_page().decode()
    page = reader.collection_page(collection.collection_id).decode()
    assert "Biblioteca Livre" in page and "Leitura inicial." in page
    curator_page = reader.curator_page(curator.public_key_hex).decode()
    assert "Para preservar" in curator_page and "Biblioteca Livre" in curator_page
    assert reader.collection_page("cl1col-" + "0" * 64) is None
    assert reader.curator_page("0" * 64) is None


def test_unknown_and_malformed_ids_404(shelf):
    node, _, _, _ = shelf
    server, base = serve_reader_in_thread(node)
    try:
        for path in ("/work/cl1-" + "0" * 64, "/work/not-an-id",
                     "/download/cl1-" + "0" * 64, "/curator/xyz", "/nope"):
            status, _, _ = fetch(base, path)
            assert status == 404, path
    finally:
        server.shutdown()


def test_tampered_chunk_is_never_served(shelf):
    node, _, record, _ = shelf
    chunk_id = next(iter(node.chunks))
    node.chunks[chunk_id] = b"tampered bytes, same shelf"
    reader = Reader(node)
    assert reader.download(record.work_id) is None
    assert reader.read_page(record.work_id) is None


def test_cli_read_command_is_wired():
    from cypherlibrary.cli import main
    with pytest.raises(SystemExit) as excinfo:
        main(["read", "--help"])
    assert excinfo.value.code == 0
