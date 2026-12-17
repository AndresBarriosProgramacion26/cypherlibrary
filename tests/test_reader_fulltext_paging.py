"""Reader full-text search pages past the cap instead of ending at it.

Reproduced before the fix: with 125 held works matching inside
their text, the search page showed the first 100 hits and the rest
were unreachable from search, however the query was phrased -- the
last unpaged capped listing. The bounded scan already collects and
ranks every hit before its limit cuts the list, so paging needs no
extra scan: ``/search?q=...&full=1&page=N`` now walks the hits in
ranked order, each page stating which hits it shows of the total,
with Previous/Next links preserving the query. A malformed page
number is reported, never silently page one; a page past the end
clamps to the last page.
"""

import http.client
import re

import pytest

from cypherlibrary import Identity, Node, serve_reader_in_thread
from cypherlibrary.reader import MAX_RESULTS, Reader

TOTAL = MAX_RESULTS + 25


def _node_with_held(count):
    """Held TXT works all matching "farol", ranked in reverse
    title order: work ``i`` repeats the word ``i + 1`` times, so
    the last title ranks first and paging must follow the ranking,
    not insertion or title order."""
    node, curator = Node(name="ft"), Identity.generate()
    records = []
    for i in range(count):
        records.append(node.add_work(
            ("farol " * (i + 1) + f"luz numero {i}").encode(),
            curator, title=f"Work {i:04d}", author="An Author",
            language="en", license="Public domain", format="txt"))
    return node, records


@pytest.fixture(scope="module")
def shelf():
    return _node_with_held(TOTAL)


def _work_ids(page_html):
    return re.findall(r'work-title"><a href="/work/(cl1-[0-9a-f]+)"', page_html)


def test_first_page_links_to_second_and_states_its_range(shelf):
    node, _ = shelf
    page = Reader(node).search("farol", full_text=True).decode()
    assert (f"Showing 1–{MAX_RESULTS} of {TOTAL} held work(s) that "
            "match inside their text (page 1 of 2)") in page
    assert "Next page</a>" in page
    assert "Previous page" not in page
    assert len(_work_ids(page)) == MAX_RESULTS
    # The scan notes survive paging.
    assert f"{TOTAL} held work(s) searched" in page
    assert ("Catalog-only works are never fetched to search them."
            in page)


def test_second_page_shows_the_partial_rest(shelf):
    node, _ = shelf
    page = Reader(node).search(
        "farol", full_text=True, page=2).decode()
    assert (f"Showing {MAX_RESULTS + 1}–{TOTAL} of {TOTAL} held "
            "work(s) that match inside their text "
            "(page 2 of 2)") in page
    assert "Previous page</a>" in page
    assert "Next page" not in page
    assert len(_work_ids(page)) == TOTAL - MAX_RESULTS
    assert f"{TOTAL} held work(s) searched" in page


def test_pages_cover_every_hit_once_in_ranked_order(shelf):
    node, records = shelf
    reader = Reader(node)
    first = _work_ids(
        reader.search("farol", full_text=True, page=1).decode())
    second = _work_ids(
        reader.search("farol", full_text=True, page=2).decode())
    expected = [r.work_id for r in reversed(records)]
    assert first + second == expected


def test_pager_preserves_query_and_full_flag(shelf):
    node, _ = shelf
    page = Reader(node).search(
        "farol & luz", full_text=True).decode()
    assert f"of {TOTAL} held work(s)" in page
    hrefs = re.findall(r'href="(/search\?[^"]+)"', page)
    assert any("q=farol+%26+luz" in href and "full=1" in href
               and "page=2" in href for href in hrefs)


def test_page_past_the_end_clamps_to_last_page(shelf):
    node, _ = shelf
    page = Reader(node).search(
        "farol", full_text=True, page=99).decode()
    assert "(page 2 of 2)" in page
    assert len(_work_ids(page)) == TOTAL - MAX_RESULTS


def test_under_cap_shows_no_pager():
    node, _ = _node_with_held(3)
    page = Reader(node).search("farol", full_text=True).decode()
    assert "3 held work(s) match inside their text" in page
    assert "Showing" not in page
    assert "Next page" not in page
    assert "Previous page" not in page


def test_no_matches_unchanged():
    node, _ = _node_with_held(3)
    page = Reader(node).search(
        "inexistente", full_text=True).decode()
    assert "0 held work(s) match inside their text" in page
    assert "No matches inside held works." in page
    assert "Next page" not in page
    assert "Previous page" not in page


def test_http_malformed_page_is_reported_not_page_one():
    node, _ = _node_with_held(3)
    server, base = serve_reader_in_thread(node)
    try:
        host, port = base.removeprefix("http://").split(":")
        conn = http.client.HTTPConnection(host, int(port), timeout=5)
        conn.request("GET", "/search?q=farol&full=1&page=abc")
        body = conn.getresponse().read().decode()
        assert "page must be a whole number" in body
        assert "Nothing was searched" in body
        assert "search filter" not in body
        conn.request("GET", "/search?q=farol&full=1&page=1")
        body = conn.getresponse().read().decode()
        assert "3 held work(s) match inside their text" in body
    finally:
        server.shutdown()
        server.server_close()
