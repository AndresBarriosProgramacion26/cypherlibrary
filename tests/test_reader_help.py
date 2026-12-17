"""First-run reader help: an empty shelf must not be a dead end.

A person who installed the LIV as software stocks the shelf from
inside it: the starter works are one button, never a terminal
command. The equivalent commands live on the help page's operator
section, off the common path.
"""

import http.client

from cypherlibrary import Identity, Node, serve_reader_in_thread
from cypherlibrary.reader import Reader


def test_empty_shelf_shows_first_run_guide():
    page = Reader(Node(name="empty")).home().decode()
    assert "Getting your first works" in page
    assert "no central catalogue" in page
    # One click inside the app; no terminal on the common path.
    assert 'action="/starter-works"' in page
    assert "Put the starter works on my shelf" in page
    assert "commons seed" not in page
    assert "terminal" not in page
    assert 'href="/add"' in page
    assert 'href="/write"' in page
    assert 'href="/help"' in page
    assert "The catalog is empty. Add a work or sync from a peer." not in page
    # The app window's title is the product's name.
    assert "<title>LIV — Library</title>" in page


def test_help_page_keeps_operator_commands_off_common_path():
    page = Reader(Node(name="empty")).help_page().decode()
    assert "For whoever runs a shelf from a terminal" in page
    assert "cypherlibrary commons seed" in page
    assert "cypherlibrary add --use-epub-metadata book.epub" in page
    assert "cypherlibrary add-many folder" in page
    assert "cypherlibrary sync https://shelf.example" in page
    assert "cypherlibrary import-catalog bundle.json" in page
    assert "cypherlibrary commons adopt commons.json" in page
    assert "python3 cypherlibrary.pyz" in page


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


def test_starter_button_stocks_empty_shelf_in_one_click(tmp_path):
    import re
    import urllib.parse

    node = Node(path=tmp_path / "shelf")
    server, base = serve_reader_in_thread(node)
    host = base.split("://", 1)[1]
    try:
        conn = http.client.HTTPConnection(host, timeout=5)
        conn.request("GET", "/")
        page = conn.getresponse().read().decode()
        conn.close()
        assert "Put the starter works on my shelf" in page
        token = re.search(
            r'action="/starter-works".*?name="token" value="([^"]+)"',
            page, re.S).group(1)
        # A foreign form without the token cannot stock the shelf.
        conn = http.client.HTTPConnection(host, timeout=5)
        conn.request("POST", "/starter-works", body="token=wrong",
                     headers={"Content-Type":
                              "application/x-www-form-urlencoded"})
        assert conn.getresponse().status == 403
        conn.close()
        assert not node.records
        conn = http.client.HTTPConnection(host, timeout=5)
        conn.request(
            "POST", "/starter-works",
            body=urllib.parse.urlencode({"token": token}),
            headers={"Content-Type":
                     "application/x-www-form-urlencoded"})
        response = conn.getresponse()
        response.read()
        conn.close()
        assert response.status == 303
        assert response.getheader("Location") == "/?starter=1"
        assert node.records and node.manifests
        conn = http.client.HTTPConnection(host, timeout=5)
        conn.request("GET", "/?starter=1")
        page = conn.getresponse().read().decode()
        conn.close()
        assert "The starter works are on your shelf now" in page
        assert "Getting your first works" not in page
    finally:
        server.shutdown()
        server.server_close()
