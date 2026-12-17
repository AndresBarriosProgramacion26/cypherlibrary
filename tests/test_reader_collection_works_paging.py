"""A collection's works page past the cap instead of ending at it.

Reproduced before the fix: a collection listing 125 works showed
the first 100 in the curator's order and the remaining 25 were
unreachable from its page -- the note only stated the total. Now
``/collection/<id>?page=N`` walks the same curator order in
consecutive MAX_RESULTS slices, each page stating honestly which
works it shows of the collection total, with Previous/Next links
only where such a page exists. The total counts every listed
entry, works with no local catalog record included, because they
are listed too. A malformed page number is reported like a
malformed search filter, never silently served as page one; a
whole number past the end clamps to the last page, whose note
says which page it is. The collection's own header, history, and
fork notes stay on every page.
"""

import http.client
import re

import pytest

from cypherlibrary import serve_reader_in_thread
from cypherlibrary.catalog import CatalogRecord, Collection
from cypherlibrary.node import Node
from cypherlibrary.reader import MAX_RESULTS, Reader

CURATOR = "c" * 64
TOTAL = MAX_RESULTS + 25
CID = "biglist"


def _work_id(i):
    return "cl1-%064x" % i


def _node_with_collection(count=TOTAL, records=None, **collection_kw):
    node = Node()
    for i in range(count if records is None else records):
        node.records[f"r{i}"] = CatalogRecord(
            work_id=_work_id(i), title=f"Work {i:04d}",
            author="An Author", format="txt", curator=CURATOR,
            signature="b" * 128)
    collection_kw.setdefault("name", "Big list")
    collection_kw.setdefault(
        "work_ids", [_work_id(i) for i in range(count)])
    node.collections[CID] = Collection(
        curator=CURATOR, signature="b" * 128, **collection_kw)
    return node


def _work_ids(page_html):
    return re.findall(r'work-title"><a href="/work/(cl1-[0-9a-f]+)"', page_html)


def test_first_page_links_to_second_and_states_its_range():
    page = Reader(_node_with_collection()).collection_page(CID).decode()
    assert (f"Showing 1–{MAX_RESULTS} of {TOTAL} works in this "
            "collection, in the order the curator listed them "
            "(page 1 of 2).") in page
    assert f'<a href="/collection/{CID}?page=2">Next page</a>' in page
    assert "Previous page" not in page
    assert len(_work_ids(page)) == MAX_RESULTS
    assert f"Work {MAX_RESULTS:04d}" not in page


def test_second_page_shows_the_partial_rest():
    page = Reader(_node_with_collection()) \
        .collection_page(CID, page=2).decode()
    assert (f"Showing {MAX_RESULTS + 1}–{TOTAL} of {TOTAL} works "
            "in this collection, in the order the curator listed "
            "them (page 2 of 2).") in page
    assert f'<a href="/collection/{CID}?page=1">Previous page</a>' \
        in page
    assert "Next page" not in page
    assert len(_work_ids(page)) == TOTAL - MAX_RESULTS
    assert f"Work {TOTAL - 1:04d}" in page
    assert "Work 0000" not in page


def test_pages_cover_every_work_once_in_curator_order():
    # The curator listed them newest first; paging must keep that
    # order, not re-sort by title.
    order = [_work_id(i) for i in reversed(range(TOTAL))]
    reader = Reader(_node_with_collection(work_ids=order))
    first = _work_ids(reader.collection_page(CID, page=1).decode())
    second = _work_ids(reader.collection_page(CID, page=2).decode())
    assert first + second == order


def test_middle_page_has_both_links():
    count = 2 * MAX_RESULTS + 1
    page = Reader(_node_with_collection(count)) \
        .collection_page(CID, page=2).decode()
    assert (f"Showing {MAX_RESULTS + 1}–{2 * MAX_RESULTS} of "
            f"{count} works") in page
    assert "(page 2 of 3)" in page
    assert f'<a href="/collection/{CID}?page=1">Previous page</a>' \
        in page
    assert f'<a href="/collection/{CID}?page=3">Next page</a>' in page


def test_exactly_at_cap_has_no_note_and_no_next_link():
    page = Reader(_node_with_collection(MAX_RESULTS)) \
        .collection_page(CID).decode()
    assert "Showing" not in page
    assert "?page=" not in page
    assert len(_work_ids(page)) == MAX_RESULTS


def test_under_cap_page_beyond_end_is_the_only_page():
    page = Reader(_node_with_collection(3)) \
        .collection_page(CID, page=5).decode()
    assert "Showing" not in page
    assert "?page=" not in page
    assert len(_work_ids(page)) == 3


def test_page_past_the_end_clamps_to_the_last_page():
    reader = Reader(_node_with_collection())
    page = reader.collection_page(CID, page=999).decode()
    assert page == reader.collection_page(CID, page=2).decode()
    assert "(page 2 of 2)" in page


def test_header_and_history_stay_on_later_pages():
    node = _node_with_collection(
        description="A long reading list.",
        series="cl1ser-" + "a" * 64, version=2)
    node.collections["v1"] = Collection(
        name="Big list", work_ids=[_work_id(0)], curator=CURATOR,
        signature="b" * 128, series="cl1ser-" + "a" * 64, version=1)
    page = Reader(node).collection_page(CID, page=2).decode()
    assert "<h1>Big list</h1>" in page
    assert "A long reading list." in page
    assert f"{TOTAL} work(s) · version 2" in page
    assert f'href="/curator/{CURATOR}"' in page
    assert "History:" in page
    assert "cl1ser-" + "a" * 64 in page


def test_fork_note_stays_on_later_pages():
    node = _node_with_collection(
        series="cl1ser-" + "a" * 64, version=1)
    node.collections["rival"] = Collection(
        name="Big list", work_ids=[_work_id(0)], curator=CURATOR,
        signature="b" * 128, series="cl1ser-" + "a" * 64, version=1)
    page = Reader(node).collection_page(CID, page=2).decode()
    assert "forked" in page
    assert f"Work {TOTAL - 1:04d}" in page


def test_works_without_a_record_count_in_the_total():
    # Only the first page's works are in the local catalog; the
    # rest are listed as not in the local catalog, so they still
    # count in the denominator of what is listed.
    node = _node_with_collection(records=MAX_RESULTS)
    page = Reader(node).collection_page(CID, page=2).decode()
    assert f"of {TOTAL} works in this collection" in page
    assert page.count("not in local catalog") == TOTAL - MAX_RESULTS
    assert _work_id(TOTAL - 1) in page
    assert _work_ids(page) == []


def test_hostile_title_on_second_page_is_escaped():
    node = _node_with_collection()
    node.records[f"r{MAX_RESULTS + 10}"].title = \
        "<script>alert(1)</script>"
    page = Reader(node).collection_page(CID, page=2).decode()
    assert "<script>alert(1)</script>" not in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page


def test_unknown_collection_is_none_with_or_without_page():
    reader = Reader(_node_with_collection())
    assert reader.collection_page("nope") is None
    assert reader.collection_page("nope", page=2) is None
    assert reader.collection_page(
        "nope", error="page must be a whole number, 1 or more") \
        is None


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
    server, base = serve_reader_in_thread(_node_with_collection())
    yield base
    server.shutdown()
    server.server_close()


def test_page_parameter_over_http(served):
    status, body = _fetch(served, f"/collection/{CID}?page=2")
    assert status == 200
    assert f"Work {TOTAL - 1:04d}" in body
    assert "(page 2 of 2)" in body


def test_unknown_collection_over_http_is_404(served):
    for path in ("/collection/nope", "/collection/nope?page=2",
                 "/collection/nope?page=abc"):
        status, _body = _fetch(served, path)
        assert status == 404


@pytest.mark.parametrize("raw,shown", [
    ("", 1),        # empty value is the absent parameter
    ("2%20", 2),    # surrounding space stripped, as search does
    ("abc", None), ("0", None), ("-1", None), ("1.5", None),
])
def test_malformed_page_is_reported_not_served_as_first(
        served, raw, shown):
    status, body = _fetch(served, f"/collection/{CID}?page={raw}")
    assert status == 200
    if shown is not None:
        assert f"(page {shown} of 2)" in body
    else:
        # Reported, with no listing pretending to be the page
        # asked for; the collection header stays.
        assert "That page number does not work" in body
        assert "page must be a whole number, 1 or more" in body
        assert f'<a href="/collection/{CID}">go to the first page' \
            in body
        assert "<h1>Big list</h1>" in body
        assert "Work 0000" not in body


def test_huge_page_number_clamps_instead_of_crashing(served):
    status, body = _fetch(
        served, f"/collection/{CID}?page=" + "9" * 5000)
    assert status == 200
    assert "(page 2 of 2)" in body
    assert f"Work {TOTAL - 1:04d}" in body
