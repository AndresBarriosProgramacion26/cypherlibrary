"""A curator's catalogued works page past the cap instead of
ending at it.

Reproduced before the fix: a curator with 125 catalogued works
showed the first 100 by title and the remaining 25 were
unreachable from the curator page -- the note only stated the
total. Now ``/curator/<key>?page=N`` walks the same title order
in consecutive MAX_RESULTS slices, each page stating honestly
which works it shows of the distinct-work total (a work the
curator catalogued twice is one line and counts once), with
Previous/Next links only where such a page exists. A malformed
page number is reported like a malformed search filter, never
silently served as page one; a whole number past the end clamps
to the last page, whose note says which page it is. The curator
header, key statement, and collections section stay on every
page; the collections section pages independently as
``collections_page`` (see
``test_reader_curator_collections_paging.py``).
"""

import http.client
import re

import pytest

from cypherlibrary import serve_reader_in_thread
from cypherlibrary.catalog import CatalogRecord, Collection
from cypherlibrary.keystatements import KeyStatement
from cypherlibrary.node import Node
from cypherlibrary.reader import MAX_RESULTS, Reader

CURATOR = "c" * 64
TOTAL = MAX_RESULTS + 25


def _work_id(i):
    return "cl1-%064x" % i


def _node_with_works(count=TOTAL):
    node = Node()
    for i in range(count):
        node.records[f"r{i}"] = CatalogRecord(
            work_id=_work_id(i), title=f"Work {i:04d}",
            author="An Author", format="txt", curator=CURATOR,
            signature="b" * 128)
    return node


def _work_ids(page_html):
    return re.findall(r'work-title"><a href="/work/(cl1-[0-9a-f]+)"', page_html)


def test_first_page_links_to_second_and_states_its_range():
    page = Reader(_node_with_works()).curator_page(CURATOR).decode()
    assert (f"Showing 1–{MAX_RESULTS} of {TOTAL} works "
            "catalogued by this curator, by title "
            "(page 1 of 2).") in page
    assert f'<a href="/curator/{CURATOR}?page=2">Next page</a>' \
        in page
    assert "Previous page" not in page
    assert len(_work_ids(page)) == MAX_RESULTS
    assert f"Work {MAX_RESULTS:04d}" not in page


def test_second_page_shows_the_partial_rest():
    page = Reader(_node_with_works()) \
        .curator_page(CURATOR, page=2).decode()
    assert (f"Showing {MAX_RESULTS + 1}–{TOTAL} of {TOTAL} works "
            "catalogued by this curator, by title "
            "(page 2 of 2).") in page
    assert f'<a href="/curator/{CURATOR}?page=1">Previous page</a>' \
        in page
    assert "Next page" not in page
    assert len(_work_ids(page)) == TOTAL - MAX_RESULTS
    assert f"Work {TOTAL - 1:04d}" in page
    assert "Work 0000" not in page


def test_pages_cover_every_work_once_in_title_order():
    # Records arrive newest first; paging keeps the page's
    # existing title order, not arrival order.
    node = Node()
    for i in reversed(range(TOTAL)):
        node.records[f"r{i}"] = CatalogRecord(
            work_id=_work_id(i), title=f"Work {i:04d}",
            author="An Author", format="txt", curator=CURATOR,
            signature="b" * 128)
    reader = Reader(node)
    first = _work_ids(reader.curator_page(CURATOR, page=1).decode())
    second = _work_ids(reader.curator_page(CURATOR, page=2).decode())
    assert first + second == [_work_id(i) for i in range(TOTAL)]


def test_duplicate_records_count_once_in_the_total():
    # The same curator cataloguing one work twice is still one
    # work listed, on one page, and must not inflate the total
    # or eat a second slot.
    node = _node_with_works()
    node.records["dup"] = CatalogRecord(
        work_id=_work_id(0), title="Work 0000 again",
        author="An Author", format="txt", curator=CURATOR,
        signature="b" * 128)
    reader = Reader(node)
    page = reader.curator_page(CURATOR, page=2).decode()
    assert f"of {TOTAL} works catalogued by this curator" in page
    assert len(_work_ids(page)) == TOTAL - MAX_RESULTS
    first = reader.curator_page(CURATOR).decode()
    assert len(_work_ids(first)) == MAX_RESULTS
    assert _work_ids(first).count(_work_id(0)) == 1


def test_middle_page_has_both_links():
    count = 2 * MAX_RESULTS + 1
    page = Reader(_node_with_works(count)) \
        .curator_page(CURATOR, page=2).decode()
    assert (f"Showing {MAX_RESULTS + 1}–{2 * MAX_RESULTS} of "
            f"{count} works") in page
    assert "(page 2 of 3)" in page
    assert f'<a href="/curator/{CURATOR}?page=1">Previous page</a>' \
        in page
    assert f'<a href="/curator/{CURATOR}?page=3">Next page</a>' \
        in page


def test_exactly_at_cap_has_no_note_and_no_next_link():
    page = Reader(_node_with_works(MAX_RESULTS)) \
        .curator_page(CURATOR).decode()
    assert "Showing" not in page
    assert "?page=" not in page
    assert len(_work_ids(page)) == MAX_RESULTS


def test_under_cap_page_beyond_end_is_the_only_page():
    page = Reader(_node_with_works(3)) \
        .curator_page(CURATOR, page=5).decode()
    assert "Showing" not in page
    assert "?page=" not in page
    assert len(_work_ids(page)) == 3


def test_page_past_the_end_clamps_to_the_last_page():
    reader = Reader(_node_with_works())
    page = reader.curator_page(CURATOR, page=999).decode()
    assert page == reader.curator_page(CURATOR, page=2).decode()
    assert "(page 2 of 2)" in page


def test_header_statement_and_collections_stay_on_later_pages():
    node = _node_with_works()
    node.key_statements[CURATOR] = KeyStatement(
        curator=CURATOR, kind="rotate", successor="d" * 64,
        reason="moved on", signature="b" * 128)
    node.collections["col"] = Collection(
        name="A list", work_ids=[_work_id(0)], curator=CURATOR,
        signature="b" * 128, series="cl1ser-" + "a" * 64,
        version=1)
    page = Reader(node).curator_page(CURATOR, page=2).decode()
    assert f"Curator key: <code>{CURATOR}</code>" in page
    assert "rotated" in page
    assert "moved on" in page
    assert "<h2>Collections</h2>" in page
    assert "A list" in page
    assert f"Work {TOTAL - 1:04d}" in page


def test_collections_section_pages_independently_of_works():
    # Paging the works does not move the collections: still
    # their first page by name on works page 2, with a Next
    # link that carries the works page.
    node = _node_with_works()
    for j in range(TOTAL):
        node.collections[f"c{j}"] = Collection(
            name=f"List {j:04d}", work_ids=[], curator=CURATOR,
            signature="b" * 128, series="cl1ser-%032x" % j,
            version=1)
    page = Reader(node).curator_page(CURATOR, page=2).decode()
    assert (f"Showing 1–{MAX_RESULTS} of {TOTAL} "
            "collections by name (page 1 of 2).") in page
    assert "List 0000" in page
    assert f"List {MAX_RESULTS:04d}" not in page
    assert page.count("/collection/") == MAX_RESULTS
    assert (f'<a href="/curator/{CURATOR}?page=2'
            '&amp;collections_page=2">Next page</a>') in page
    assert f"Work {TOTAL - 1:04d}" in page


def test_hostile_title_on_second_page_is_escaped():
    node = _node_with_works()
    node.records[f"r{MAX_RESULTS + 10}"].title = \
        "<script>alert(1)</script>"
    # The hostile title sorts before "Work ...", so it lands on
    # the first page; give the last work the hostile title too
    # and check the page that lists it.
    node.records[f"r{TOTAL - 1}"].title = \
        "Work 9999 <script>alert(2)</script>"
    page = Reader(node).curator_page(CURATOR, page=2).decode()
    assert "<script>alert(2)</script>" not in page
    assert "&lt;script&gt;alert(2)&lt;/script&gt;" in page


def test_unknown_curator_is_none_with_or_without_page():
    reader = Reader(_node_with_works())
    assert reader.curator_page("0" * 64) is None
    assert reader.curator_page("0" * 64, page=2) is None
    assert reader.curator_page(
        "0" * 64,
        error="page must be a whole number, 1 or more") is None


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
    server, base = serve_reader_in_thread(_node_with_works())
    yield base
    server.shutdown()
    server.server_close()


def test_page_parameter_over_http(served):
    status, body = _fetch(served, f"/curator/{CURATOR}?page=2")
    assert status == 200
    assert f"Work {TOTAL - 1:04d}" in body
    assert "(page 2 of 2)" in body


def test_unknown_curator_over_http_is_404(served):
    for path in (f"/curator/{'0' * 64}",
                 f"/curator/{'0' * 64}?page=2",
                 f"/curator/{'0' * 64}?page=abc",
                 "/curator/not-a-key?page=2"):
        status, _body = _fetch(served, path)
        assert status == 404


@pytest.mark.parametrize("raw,shown", [
    ("", 1),        # empty value is the absent parameter
    ("2%20", 2),    # surrounding space stripped, as search does
    ("abc", None), ("0", None), ("-1", None), ("1.5", None),
])
def test_malformed_page_is_reported_not_served_as_first(
        served, raw, shown):
    status, body = _fetch(served, f"/curator/{CURATOR}?page={raw}")
    assert status == 200
    if shown is not None:
        assert f"(page {shown} of 2)" in body
    else:
        # Reported, with no listing pretending to be the page
        # asked for; the curator header stays.
        assert "That page number does not work" in body
        assert "page must be a whole number, 1 or more" in body
        assert f'<a href="/curator/{CURATOR}">go to the first page' \
            in body
        assert f"Curator key: <code>{CURATOR}</code>" in body
        assert "Work 0000" not in body


def test_huge_page_number_clamps_instead_of_crashing(served):
    status, body = _fetch(
        served, f"/curator/{CURATOR}?page=" + "9" * 5000)
    assert status == 200
    assert "(page 2 of 2)" in body
    assert f"Work {TOTAL - 1:04d}" in body
