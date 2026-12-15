"""The collections list pages past the cap instead of ending at it.

Reproduced before the fix: with 125 current collections the
collections page showed the first 100 by name and the remaining 25
were unreachable from it -- the note only stated the total. Now
``/collections?page=N`` walks the same name order in consecutive
MAX_RESULTS slices, each page stating honestly which collections
it shows of the current-collection total, with Previous/Next links
only where such a page exists. A malformed page number is reported
like a malformed search filter, never silently served as page one;
a whole number past the end clamps to the last page, whose note
says which page it is. Forked series are not part of the paged
current list: they stay on the first page, and later pages say
where they are instead of repeating or hiding them.
"""

import http.client
import re

import pytest

from cypherlibrary import serve_reader_in_thread
from cypherlibrary.catalog import Collection
from cypherlibrary.node import Node
from cypherlibrary.reader import MAX_RESULTS, Reader

CURATOR = "c" * 64
TOTAL = MAX_RESULTS + 25


def _node_with_collections(count):
    node = Node()
    for i in range(count):
        node.collections[f"cid{i:04d}"] = Collection(
            name=f"List {i:04d}", work_ids=[], curator=CURATOR,
            signature="b" * 128)
    return node


def _collection_ids(page_html):
    return re.findall(r'href="/collection/(cid[0-9]+)"', page_html)


def test_first_page_links_to_second_and_states_its_range():
    page = Reader(_node_with_collections(TOTAL)) \
        .collections_page().decode()
    assert (f"Showing 1–{MAX_RESULTS} of {TOTAL} collections "
            "by name (page 1 of 2).") in page
    assert '<a href="/collections?page=2">Next page</a>' in page
    assert "Previous page" not in page
    assert len(_collection_ids(page)) == MAX_RESULTS
    assert f"List {MAX_RESULTS:04d}" not in page


def test_second_page_shows_the_partial_rest():
    page = Reader(_node_with_collections(TOTAL)) \
        .collections_page(page=2).decode()
    assert (f"Showing {MAX_RESULTS + 1}–{TOTAL} of {TOTAL} "
            "collections by name (page 2 of 2).") in page
    assert '<a href="/collections?page=1">Previous page</a>' in page
    assert "Next page" not in page
    assert len(_collection_ids(page)) == TOTAL - MAX_RESULTS
    assert f"List {TOTAL - 1:04d}" in page
    assert "List 0000" not in page


def test_pages_cover_every_collection_exactly_once_in_order():
    reader = Reader(_node_with_collections(TOTAL))
    first = _collection_ids(reader.collections_page(page=1).decode())
    second = _collection_ids(reader.collections_page(page=2).decode())
    assert first + second == [f"cid{i:04d}" for i in range(TOTAL)]


def test_middle_page_has_both_links():
    count = 2 * MAX_RESULTS + 1
    page = Reader(_node_with_collections(count)) \
        .collections_page(page=2).decode()
    assert (f"Showing {MAX_RESULTS + 1}–{2 * MAX_RESULTS} of "
            f"{count} collections") in page
    assert "(page 2 of 3)" in page
    assert '<a href="/collections?page=1">Previous page</a>' in page
    assert '<a href="/collections?page=3">Next page</a>' in page


def test_exactly_at_cap_has_no_note_and_no_next_link():
    page = Reader(_node_with_collections(MAX_RESULTS)) \
        .collections_page().decode()
    assert "Showing" not in page
    assert "?page=" not in page
    assert len(_collection_ids(page)) == MAX_RESULTS


def test_under_cap_page_beyond_end_is_the_only_page():
    page = Reader(_node_with_collections(3)) \
        .collections_page(page=5).decode()
    assert "?page=" not in page
    assert len(_collection_ids(page)) == 3


def test_page_past_the_end_clamps_to_the_last_page():
    reader = Reader(_node_with_collections(TOTAL))
    page = reader.collections_page(page=999).decode()
    assert page == reader.collections_page(page=2).decode()
    assert "(page 2 of 2)" in page


def test_forked_series_stay_on_first_page_and_are_named_later():
    node = _node_with_collections(TOTAL)
    for j, work in enumerate(("cl1-" + "1" * 64, "cl1-" + "2" * 64)):
        node.collections[f"fork{j}"] = Collection(
            name="Forked list", work_ids=[work], curator=CURATOR,
            signature="b" * 128, series="cl1ser-" + "a" * 64,
            version=1)
    reader = Reader(node)
    first = reader.collections_page(page=1).decode()
    assert "Forked list" in first
    assert "forked" in first
    second = reader.collections_page(page=2).decode()
    assert "Forked list" not in second
    assert ("1 forked series are listed on the "
            '<a href="/collections">first page</a>.') in second
    # The fork is not counted in the paged current total.
    assert f"of {TOTAL} collections" in second


def _fetch(base, path):
    conn = http.client.HTTPConnection(base.split("://", 1)[1],
                                      timeout=5)
    conn.request("GET", path)
    response = conn.getresponse()
    body = response.read().decode()
    conn.close()
    return response.status, body


@pytest.fixture()
def served():
    server, base = serve_reader_in_thread(
        _node_with_collections(TOTAL))
    yield base
    server.shutdown()
    server.server_close()


def test_page_parameter_over_http(served):
    status, body = _fetch(served, "/collections?page=2")
    assert status == 200
    assert f"List {TOTAL - 1:04d}" in body
    assert "(page 2 of 2)" in body


@pytest.mark.parametrize("raw,shown", [
    ("", 1),        # empty value is the absent parameter
    ("2%20", 2),    # surrounding space stripped, as search does
    ("abc", None), ("0", None), ("-1", None), ("1.5", None),
    ("1e3", None), ("%2B2", None), ("%202x", None),
    ("%C2%B2", None),  # a superscript two is not a page number
])
def test_malformed_page_is_reported_not_served_as_first(
        served, raw, shown):
    status, body = _fetch(served, f"/collections?page={raw}")
    assert status == 200
    if shown is not None:
        assert f"(page {shown} of 2)" in body
    else:
        # Reported, with no listing pretending to be the page
        # asked for.
        assert "That page number does not work" in body
        assert "page must be a whole number, 1 or more" in body
        assert "List 0000" not in body


def test_huge_page_number_clamps_instead_of_crashing(served):
    status, body = _fetch(served, "/collections?page=" + "9" * 5000)
    assert status == 200
    assert "(page 2 of 2)" in body
    assert f"List {TOTAL - 1:04d}" in body
