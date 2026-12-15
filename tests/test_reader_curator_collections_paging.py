"""A curator's collections page past the cap instead of ending
at it.

Reproduced before the fix: a curator with 125 collections
showed the first 100 by name on their page and the remaining
25 were unreachable from it -- the note only stated the total.
Now ``/curator/<key>?collections_page=N`` walks the same name
order in consecutive MAX_RESULTS slices, each page stating
honestly which collections it shows of the total, with
Previous/Next links only where such a page exists. The
parameter is ``collections_page``, not ``page``, because the
curator's catalogued works below already page as ``page``; the
two page independently and each listing's Previous/Next links
carry the other's clamped page, so paging one never resets
the other. A malformed ``collections_page`` is reported in the
collections section, with the header, key statement, and works
still listed; a malformed works ``page`` likewise leaves the
collections listing (paged, if their parameter was good), and
both malformed report both errors, each in its own section. A
whole number past the end clamps to the last page, whose note
says which it is; an unknown curator is still not found,
parameters or not.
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


def _node(works=TOTAL, collections=TOTAL):
    node = Node()
    for i in range(works):
        node.records[f"r{i}"] = CatalogRecord(
            work_id=_work_id(i), title=f"Work {i:04d}",
            author="An Author", format="txt", curator=CURATOR,
            signature="b" * 128)
    for j in range(collections):
        node.collections[f"c{j}"] = Collection(
            name=f"List {j:04d}", work_ids=[], curator=CURATOR,
            signature="b" * 128, series="cl1ser-%032x" % j,
            version=1)
    return node


def _collections_section(page_html):
    return page_html.split("<h2>Collections</h2>")[1] \
        .split("<h2>Catalogued works</h2>")[0]


def _works_section(page_html):
    return page_html.split("<h2>Catalogued works</h2>")[1]


def _collection_ids(section_html):
    return re.findall(r'href="/collection/(c\d+)"', section_html)


def test_first_page_links_to_second_and_states_its_range():
    page = Reader(_node()).curator_page(CURATOR).decode()
    section = _collections_section(page)
    assert (f"Showing 1–{MAX_RESULTS} of {TOTAL} collections "
            "by name (page 1 of 2).") in section
    assert (f'<a href="/curator/{CURATOR}?collections_page=2">'
            "Next page</a>") in section
    assert "Previous page" not in section
    assert len(_collection_ids(section)) == MAX_RESULTS
    assert f"List {MAX_RESULTS:04d}" not in section


def test_second_page_shows_the_partial_rest():
    page = Reader(_node()) \
        .curator_page(CURATOR, collections_page=2).decode()
    section = _collections_section(page)
    assert (f"Showing {MAX_RESULTS + 1}–{TOTAL} of {TOTAL} "
            "collections by name (page 2 of 2).") in section
    assert (f'<a href="/curator/{CURATOR}?collections_page=1">'
            "Previous page</a>") in section
    assert "Next page" not in section
    assert len(_collection_ids(section)) == TOTAL - MAX_RESULTS
    assert f"List {TOTAL - 1:04d}" in section
    assert "List 0000" not in section


def test_pages_cover_every_collection_once_in_name_order():
    # Collections arrive newest first; paging keeps the
    # section's existing name order, not arrival order.
    node = Node()
    for j in reversed(range(TOTAL)):
        node.collections[f"c{j}"] = Collection(
            name=f"List {j:04d}", work_ids=[], curator=CURATOR,
            signature="b" * 128, series="cl1ser-%032x" % j,
            version=1)
    reader = Reader(node)
    first = _collection_ids(_collections_section(
        reader.curator_page(CURATOR, collections_page=1)
        .decode()))
    second = _collection_ids(_collections_section(
        reader.curator_page(CURATOR, collections_page=2)
        .decode()))
    assert first + second == [f"c{j}" for j in range(TOTAL)]


def test_middle_page_has_both_links():
    count = 2 * MAX_RESULTS + 1
    page = Reader(_node(collections=count)) \
        .curator_page(CURATOR, collections_page=2).decode()
    section = _collections_section(page)
    assert (f"Showing {MAX_RESULTS + 1}–{2 * MAX_RESULTS} of "
            f"{count} collections by name (page 2 of 3).") \
        in section
    assert (f'<a href="/curator/{CURATOR}?collections_page=1">'
            "Previous page</a>") in section
    assert (f'<a href="/curator/{CURATOR}?collections_page=3">'
            "Next page</a>") in section


def test_exactly_at_cap_has_no_note_and_no_next_link():
    page = Reader(_node(collections=MAX_RESULTS)) \
        .curator_page(CURATOR).decode()
    section = _collections_section(page)
    assert "Showing" not in section
    assert "collections_page=" not in page
    assert len(_collection_ids(section)) == MAX_RESULTS


def test_under_cap_page_beyond_end_is_the_only_page():
    page = Reader(_node(collections=3)) \
        .curator_page(CURATOR, collections_page=5).decode()
    section = _collections_section(page)
    assert "Showing" not in section
    assert "collections_page=" not in page
    assert len(_collection_ids(section)) == 3


def test_page_past_the_end_clamps_to_the_last_page():
    reader = Reader(_node())
    page = reader.curator_page(
        CURATOR, collections_page=999).decode()
    assert page == reader.curator_page(
        CURATOR, collections_page=2).decode()
    assert "(page 2 of 2)" in _collections_section(page)


def test_works_and_collections_pages_move_independently():
    reader = Reader(_node())
    page = reader.curator_page(
        CURATOR, page=2, collections_page=2).decode()
    section, works = _collections_section(page), \
        _works_section(page)
    assert "(page 2 of 2)" in section
    assert "(page 2 of 2)" in works
    assert f"List {TOTAL - 1:04d}" in section
    assert f"Work {TOTAL - 1:04d}" in works
    # Each pager carries the other listing's page.
    assert (f'<a href="/curator/{CURATOR}?page=2'
            '&amp;collections_page=1">Previous page</a>') \
        in section
    assert (f'<a href="/curator/{CURATOR}?page=1'
            '&amp;collections_page=2">Previous page</a>') \
        in works


def test_paging_one_listing_preserves_the_other():
    reader = Reader(_node())
    # Works on page 2, collections still on page 1: the
    # collections Next link keeps the works where they are,
    # and the works Previous link needs no collections_page
    # (page 1 is the absent parameter, exactly as its hrefs
    # always were).
    page = reader.curator_page(CURATOR, page=2).decode()
    assert (f'<a href="/curator/{CURATOR}?page=2'
            '&amp;collections_page=2">Next page</a>') \
        in _collections_section(page)
    assert f'<a href="/curator/{CURATOR}?page=1">' \
        "Previous page</a>" in _works_section(page)
    # Collections on page 2, works on page 1: the works Next
    # link keeps the collections page.
    page = reader.curator_page(
        CURATOR, collections_page=2).decode()
    assert (f'<a href="/curator/{CURATOR}?page=2'
            '&amp;collections_page=2">Next page</a>') \
        in _works_section(page)
    assert (f'<a href="/curator/{CURATOR}?collections_page=1">'
            "Previous page</a>") in _collections_section(page)


def test_both_pages_clamp_together():
    reader = Reader(_node())
    assert reader.curator_page(
        CURATOR, page=999, collections_page=999) == \
        reader.curator_page(
            CURATOR, page=2, collections_page=2)


def test_header_and_statement_stay_on_later_pages():
    node = _node()
    node.key_statements[CURATOR] = KeyStatement(
        curator=CURATOR, kind="rotate", successor="d" * 64,
        reason="moved on", signature="b" * 128)
    page = Reader(node).curator_page(
        CURATOR, collections_page=2).decode()
    assert f"Curator key: <code>{CURATOR}</code>" in page
    assert "rotated" in page
    assert "moved on" in page
    assert f"List {TOTAL - 1:04d}" in page


def test_hostile_name_on_second_page_is_escaped():
    node = _node()
    node.collections[f"c{TOTAL - 1}"].name = \
        "List 9999 <script>alert(1)</script>"
    section = _collections_section(Reader(node).curator_page(
        CURATOR, collections_page=2).decode())
    assert "<script>alert(1)</script>" not in section
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in section


def test_unknown_curator_is_none_with_or_without_pages():
    reader = Reader(_node())
    assert reader.curator_page("0" * 64) is None
    assert reader.curator_page(
        "0" * 64, collections_page=2) is None
    assert reader.curator_page(
        "0" * 64,
        collections_error="collections_page must be a whole "
        "number, 1 or more") is None
    assert reader.curator_page(
        "0" * 64,
        error="page must be a whole number, 1 or more",
        collections_error="collections_page must be a whole "
        "number, 1 or more") is None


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
    server, base = serve_reader_in_thread(_node())
    yield base
    server.shutdown()
    server.server_close()


def test_collections_page_parameter_over_http(served):
    status, body = _fetch(
        served, f"/curator/{CURATOR}?collections_page=2")
    assert status == 200
    section = _collections_section(body)
    assert f"List {TOTAL - 1:04d}" in section
    assert "(page 2 of 2)" in section
    # The works were not asked to move and stay on page 1.
    assert "(page 1 of 2)" in _works_section(body)


def test_both_page_parameters_over_http(served):
    status, body = _fetch(
        served, f"/curator/{CURATOR}?page=2&collections_page=2")
    assert status == 200
    assert "(page 2 of 2)" in _collections_section(body)
    assert "(page 2 of 2)" in _works_section(body)
    assert f"List {TOTAL - 1:04d}" in body
    assert f"Work {TOTAL - 1:04d}" in body


def test_unknown_curator_over_http_is_404(served):
    for path in (f"/curator/{'0' * 64}?collections_page=2",
                 f"/curator/{'0' * 64}?collections_page=abc",
                 f"/curator/{'0' * 64}?page=abc"
                 "&collections_page=xyz",
                 "/curator/not-a-key?collections_page=2"):
        status, _body = _fetch(served, path)
        assert status == 404


@pytest.mark.parametrize("raw,shown", [
    ("", 1),        # empty value is the absent parameter
    ("2%20", 2),    # surrounding space stripped, as search does
    ("abc", None), ("0", None), ("-1", None), ("1.5", None),
    ("1e3", None), ("%2B2", None), ("%202x", None),
    ("%C2%B2", None),  # a superscript two is not a page number
])
def test_malformed_collections_page_is_reported_in_section(
        served, raw, shown):
    status, body = _fetch(
        served, f"/curator/{CURATOR}?collections_page={raw}")
    assert status == 200
    section = _collections_section(body)
    if shown is not None:
        assert f"(page {shown} of 2)" in section
    else:
        # Reported in the section, with no collections listing
        # pretending to be the page asked for -- but the
        # header and the correctly asked-for works still list.
        assert "That page number does not work" in section
        assert ("collections_page must be a whole number, "
                "1 or more") in section
        assert "List 0000" not in section
        assert (f'<a href="/curator/{CURATOR}">go to the first '
                "page of this curator's collections</a>") \
            in section
        assert f"Curator key: <code>{CURATOR}</code>" in body
        assert "(page 1 of 2)" in _works_section(body)
        assert "Work 0000" in body


def test_malformed_collections_page_keeps_the_works_page(served):
    status, body = _fetch(
        served, f"/curator/{CURATOR}?page=2&collections_page=abc")
    assert status == 200
    section = _collections_section(body)
    assert "That page number does not work" in section
    assert (f'<a href="/curator/{CURATOR}?page=2">go to the '
            "first page of this curator's collections</a>") \
        in section
    assert "(page 2 of 2)" in _works_section(body)
    assert f"Work {TOTAL - 1:04d}" in body


def test_malformed_works_page_still_lists_collections(served):
    # The collections were asked for correctly and still list,
    # paged; only the works listing is replaced by its error,
    # whose recovery link keeps the collections page.
    status, body = _fetch(
        served, f"/curator/{CURATOR}?page=abc&collections_page=2")
    assert status == 200
    section = _collections_section(body)
    assert "(page 2 of 2)" in section
    assert f"List {TOTAL - 1:04d}" in section
    # The bad works page is never carried into these links.
    assert "page=abc" not in body
    assert (f'<a href="/curator/{CURATOR}?collections_page=1">'
            "Previous page</a>") in section
    assert "That page number does not work" in body
    assert "page must be a whole number, 1 or more" in body
    assert (f'<a href="/curator/{CURATOR}?collections_page=2">'
            "go to the first page of this curator</a>") in body
    assert "Work 0000" not in body


def test_both_pages_malformed_report_both_errors(served):
    status, body = _fetch(
        served,
        f"/curator/{CURATOR}?page=abc&collections_page=xyz")
    assert status == 200
    assert f"Curator key: <code>{CURATOR}</code>" in body
    section = _collections_section(body)
    assert ("collections_page must be a whole number, "
            "1 or more") in section
    assert "List 0000" not in body
    assert "page must be a whole number, 1 or more" in body
    assert "Work 0000" not in body
    assert body.count("That page number does not work") == 2


def test_huge_collections_page_clamps_instead_of_crashing(served):
    status, body = _fetch(
        served,
        f"/curator/{CURATOR}?collections_page=" + "9" * 5000)
    assert status == 200
    assert "(page 2 of 2)" in _collections_section(body)
    assert f"List {TOTAL - 1:04d}" in body
