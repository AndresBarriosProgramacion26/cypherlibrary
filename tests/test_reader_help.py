"""First-run reader help: an empty shelf must not be a dead end.

The reader never adds, syncs, or dials anything itself, so a person
who only opens the browser has to be told the ways works arrive —
with exact commands — instead of "add a work or sync from a peer".
"""

import http.client

from cypherlibrary import Identity, Node, serve_reader_in_thread
from cypherlibrary.reader import Reader


def test_empty_shelf_shows_first_run_guide():
    page = Reader(Node(name="empty")).home().decode()
    assert "Getting your first works" in page
    assert "no central catalogue" in page
    assert "cypherlibrary commons seed" in page
    assert page.index("commons seed") < page.index("add --use-epub-metadata")
    assert "cypherlibrary add --use-epub-metadata book.epub" in page
    assert "cypherlibrary add-many folder" in page
    assert "cypherlibrary sync https://shelf.example" in page
    assert "cypherlibrary import-catalog bundle.json" in page
    assert "cypherlibrary commons adopt commons.json" in page
    assert "python3 cypherlibrary.pyz" in page
    assert 'href="/help"' in page
    assert "The catalog is empty. Add a work or sync from a peer." not in page


def test_nonempty_shelf_skips_guide_but_keeps_help_link():
    node = Node(name="full")
    node.add_work(
        b"text", Identity.generate(), title="A Work", format="txt",
        license="Public domain",
    )
    page = Reader(node).home().decode()
    assert "A Work" in page
    assert "Getting your first works" not in page
    assert 'href="/help"' in page


def test_help_page_explains_catalog_only_and_progress():
    page = Reader(Node(name="empty")).help_page().decode()
    assert "catalog only" in page
    assert "on your shelf" in page
    assert "never synced or shared" in page
    assert "cypherlibrary doctor" in page
    assert "<script" not in page


def test_help_route_and_empty_collections_link_to_it():
    server, base = serve_reader_in_thread(Node(name="empty"))
    try:
        for path, needle in (
            ("/help", "Bringing works in"),
            ("/collections", 'href="/help"'),
        ):
            conn = http.client.HTTPConnection(
                base.split("://", 1)[1], timeout=5)
            conn.request("GET", path)
            response = conn.getresponse()
            body = response.read().decode()
            conn.close()
            assert response.status == 200
            assert needle in body
    finally:
        server.shutdown()
        server.server_close()
