"""Reader catalog search pages past the cap instead of ending at it.

Reproduced before the fix: with 125 matching works the search page
showed the first 100 matching records and the rest were unreachable
from search, however the query was phrased. Now ``/search?...&page=N``
walks the distinct matching works in ranked order, deduplicated
before slicing so a work catalogued twice never eats two slots,
each page stating which works it shows of the total, with
Previous/Next links preserving the query and facet filters. A
malformed page number is reported, never silently page one; a page
past the end clamps to the last page. Full-text search pages the
same way; see ``tests/test_reader_fulltext_paging.py``.
"""

import http.client
import re

from cypherlibrary import serve_reader_in_thread
from cypherlibrary.catalog import CatalogRecord
from cypherlibrary.node import Node
from cypherlibrary.reader import MAX_RESULTS, Reader
from cypherlibrary.search import SearchFilters

CURATOR = "c" * 64
TOTAL = MAX_RESULTS + 25


def _node_with_works(count):
    node = Node()
    for i in range(count):
        node.records[f"r{i}"] = CatalogRecord(
            work_id="cl1-%064x" % i, title=f"Common Work {i:04d}",
            author="An Author", format="txt", language="en",
            curator=CURATOR, signature="b" * 128)
    return node


def _work_ids(page_html):
    return re.findall(r'work-title"><a href="/work/(cl1-[0-9a-f]+)"', page_html)


def test_first_page_links_to_second_and_states_its_range():
    page = Reader(_node_with_works(TOTAL)).search("common").decode()
    assert (f"Showing 1–{MAX_RESULTS} of {TOTAL} work(s) that match "
            "in the local catalog (page 1 of 2).") in page
    assert "Next page</a>" in page
    assert "Previous page" not in page
    assert len(_work_ids(page)) == MAX_RESULTS


def test_second_page_shows_the_partial_rest():
    page = Reader(_node_with_works(TOTAL)).search(
        "common", page=2).decode()
    assert (f"Showing {MAX_RESULTS + 1}–{TOTAL} of {TOTAL} work(s) "
            "that match in the local catalog (page 2 of 2).") in page
    assert "Previous page</a>" in page
    assert "Next page" not in page
    assert len(_work_ids(page)) == TOTAL - MAX_RESULTS


def test_pages_cover_every_work_exactly_once():
    reader = Reader(_node_with_works(TOTAL))
    first = _work_ids(reader.search("common", page=1).decode())
    second = _work_ids(reader.search("common", page=2).decode())
    assert len(first + second) == TOTAL
    assert len(set(first + second)) == TOTAL


def test_duplicate_record_never_eats_two_slots():
    node = _node_with_works(TOTAL)
    node.records["dup"] = CatalogRecord(
        work_id="cl1-%064x" % 0, title="Common Work 0000 again",
        author="An Author", format="txt", language="en",
        curator=CURATOR, signature="b" * 128)
    reader = Reader(node)
    page = reader.search("common").decode()
    assert f"of {TOTAL} work(s)" in page
    assert len(_work_ids(page)) == MAX_RESULTS
    rest = reader.search("common", page=2).decode()
    assert len(_work_ids(rest)) == TOTAL - MAX_RESULTS


def test_pager_preserves_query_and_filters():
    page = Reader(_node_with_works(TOTAL)).search(
        "common work",
        filters=SearchFilters(languages=("en",), formats=("txt",),
                              author="An Author")).decode()
    assert "q=common+work" in page
    assert "lang=en" in page
    assert "format=txt" in page
    assert "author=An+Author" in page
    assert "page=2" in page


def test_page_past_the_end_clamps_to_last_page():
    page = Reader(_node_with_works(TOTAL)).search(
        "common", page=99).decode()
    assert "(page 2 of 2)" in page
    assert len(_work_ids(page)) == TOTAL - MAX_RESULTS


def test_under_cap_shows_no_pager():
    page = Reader(_node_with_works(3)).search("common").decode()
    assert "3 work(s) match in the local catalog." in page
    assert "Next page" not in page
    assert "Previous page" not in page


def test_http_malformed_page_is_reported_not_page_one():
    server, base = serve_reader_in_thread(_node_with_works(3))
    try:
        host, port = base.removeprefix("http://").split(":")
        conn = http.client.HTTPConnection(host, int(port), timeout=5)
        conn.request("GET", "/search?q=common&page=abc")
        body = conn.getresponse().read().decode()
        assert "page must be a whole number" in body
        assert "Nothing was searched" in body
        conn.request("GET", "/search?q=common&page=1")
        body = conn.getresponse().read().decode()
        assert "3 work(s) match" in body
    finally:
        server.shutdown()
        server.server_close()
