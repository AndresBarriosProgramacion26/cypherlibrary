"""The home catalog pages past the cap instead of ending at it.

Reproduced before the fix: with 125 works on a shelf the home
catalog showed the first 100 by title and the remaining 25 were
unreachable from home -- the note said to search for the rest.
Now ``/?page=N`` walks the same title order in consecutive
MAX_RESULTS slices, each page stating honestly which works it
shows of the distinct-work total, with Previous/Next links only
where such a page exists. A malformed page number is reported
like a malformed search filter, never silently served as page
one; a whole number past the end clamps to the last page, whose
note says which page it is. "Continue reading" above it pages
independently as ``reading_page`` (see
test_reader_continue_reading_paging.py); the catalog's ``page``
does not move it.
"""

import http.client
import re

import pytest

from cypherlibrary import serve_reader_in_thread
from cypherlibrary.catalog import CatalogRecord
from cypherlibrary.node import Node
from cypherlibrary.reader import MAX_RESULTS, Reader
from cypherlibrary.reading import ReadingEntry, ReadingState

CURATOR = "c" * 64
TOTAL = MAX_RESULTS + 25


def _node_with_works(count):
    node = Node()
    for i in range(count):
        node.records[f"r{i}"] = CatalogRecord(
            work_id="cl1-%064x" % i, title=f"Work {i:04d}",
            author="An Author", format="txt", curator=CURATOR,
            signature="b" * 128)
    return node


def _catalog(page_html):
    return page_html.split("<h2>Catalog</h2>")[1]


def _work_ids(page_html):
    return re.findall(r'work-title"><a href="/work/(cl1-[0-9a-f]+)"',
                      _catalog(page_html))


def test_first_page_links_to_second_and_states_its_range():
    page = Reader(_node_with_works(TOTAL)).home().decode()
    assert (f"Showing 1–{MAX_RESULTS} of {TOTAL} works in this "
            "shelf's catalog, by title (page 1 of 2).") in page
    assert '<a href="/?page=2">Next page</a>' in page
    assert "Previous page" not in page
    catalog = _catalog(page)
    assert catalog.count('class="work work-card"') == MAX_RESULTS
    assert f"Work {MAX_RESULTS:04d}" not in catalog


def test_second_page_shows_the_partial_rest():
    page = Reader(_node_with_works(TOTAL)).home(page=2).decode()
    assert (f"Showing {MAX_RESULTS + 1}–{TOTAL} of {TOTAL} works "
            "in this shelf's catalog, by title (page 2 of 2).") \
        in page
    assert '<a href="/?page=1">Previous page</a>' in page
    assert "Next page" not in page
    catalog = _catalog(page)
    assert catalog.count('class="work work-card"') == TOTAL - MAX_RESULTS
    assert f"Work {TOTAL - 1:04d}" in catalog
    assert "Work 0000" not in catalog


def test_pages_cover_every_work_exactly_once_in_order():
    reader = Reader(_node_with_works(TOTAL))
    first = _work_ids(reader.home(page=1).decode())
    second = _work_ids(reader.home(page=2).decode())
    assert first + second == ["cl1-%064x" % i for i in range(TOTAL)]


def test_middle_page_has_both_links():
    count = 2 * MAX_RESULTS + 1
    page = Reader(_node_with_works(count)).home(page=2).decode()
    assert (f"Showing {MAX_RESULTS + 1}–{2 * MAX_RESULTS} of "
            f"{count} works") in page
    assert "(page 2 of 3)" in page
    assert '<a href="/?page=1">Previous page</a>' in page
    assert '<a href="/?page=3">Next page</a>' in page


def test_exactly_at_cap_has_no_note_and_no_next_link():
    page = Reader(_node_with_works(MAX_RESULTS)).home().decode()
    assert "Showing" not in _catalog(page)
    assert "?page=" not in page
    assert _catalog(page).count('class="work work-card"') == MAX_RESULTS


def test_under_cap_page_beyond_end_is_the_only_page():
    page = Reader(_node_with_works(3)).home(page=5).decode()
    assert "?page=" not in page
    assert _catalog(page).count('class="work work-card"') == 3


def test_page_past_the_end_clamps_to_the_last_page():
    reader = Reader(_node_with_works(TOTAL))
    page = reader.home(page=999).decode()
    assert page == reader.home(page=2).decode()
    assert "(page 2 of 2)" in page


def test_catalog_page_does_not_move_continue_reading():
    node = _node_with_works(TOTAL)
    reading = ReadingState(None)
    reading.entries["cl1-%064x" % 0] = ReadingEntry(
        "cl1-%064x" % 0, "reading", 10, "", updated=1)
    page = Reader(node, reading=reading).home(page=2).decode()
    section = page.split("<h2>Continue reading</h2>")[1] \
        .split("<h2>Catalog</h2>")[0]
    assert "Work 0000" in section
    assert "reading_page=" not in section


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
    server, base = serve_reader_in_thread(_node_with_works(TOTAL))
    yield base
    server.shutdown()
    server.server_close()


def test_page_parameter_over_http(served):
    status, body = _fetch(served, "/?page=2")
    assert status == 200
    assert f"Work {TOTAL - 1:04d}" in _catalog(body)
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
    status, body = _fetch(served, f"/?page={raw}")
    assert status == 200
    if shown is not None:
        assert f"(page {shown} of 2)" in body
    else:
        # Reported, with no catalog listing pretending to be the
        # page asked for.
        assert "That page number does not work" in body
        assert "page must be a whole number, 1 or more" in body
        assert "<h2>Catalog</h2>" not in body


def test_huge_page_number_clamps_instead_of_crashing(served):
    status, body = _fetch(served, "/?page=" + "9" * 5000)
    assert status == 200
    assert "(page 2 of 2)" in body
    assert f"Work {TOTAL - 1:04d}" in _catalog(body)
