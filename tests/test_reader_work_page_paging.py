"""A work page's records and editions page past the cap
instead of ending at it.

Reproduced before the fix: a work with 125 catalog records
showed the first 100 metadata blocks and a work with 125 other
editions showed the first 100 edition lines -- the rest were
unreachable from the page, the notes only stating the totals.
Now ``/work/<id>?page=N`` walks the records in the same
catalog order and ``?editions_page=N`` walks the other
editions (deduplicated by work before slicing, as the capped
listing always did), each in consecutive MAX_RESULTS slices
stating honestly which entries it shows of the total, with
Previous/Next links only where such a page exists. The
parameter is ``editions_page``, not ``page``, because the
records above already page as ``page``; the two page
independently and each listing's Previous/Next links carry
the other's clamped page, so paging one never resets the
other. A malformed ``page`` is reported in the records
section, with the header, held/catalog-only state, progress
form, and editions still rendered; a malformed
``editions_page`` likewise under "Other editions", and both
malformed report both errors, each in its own section. A
whole number past the end clamps to the last page, whose
note says which it is; an unknown work is still not found,
parameters or not. The title and readable-format decision
still consider every record.
"""

import http.client
import re

import pytest

from cypherlibrary import Identity, serve_reader_in_thread
from cypherlibrary.catalog import CatalogRecord
from cypherlibrary.node import Node
from cypherlibrary.reader import MAX_RESULTS, Reader
from cypherlibrary.work import Manifest

WID = "cl1-" + "a" * 64
CURATOR = "c" * 64
TOTAL = MAX_RESULTS + 25


def _node(records=TOTAL, editions=TOTAL):
    node = Node()
    for i in range(records):
        node.records[f"r{i}"] = CatalogRecord(
            work_id=WID, title="Main Work",
            author=f"Author {i:04d}", format="txt",
            curator=CURATOR, signature="b" * 128)
    for j in range(editions):
        node.records[f"e{j}"] = CatalogRecord(
            work_id="cl1-%064x" % (10000 + j),
            title=f"Edition {j:04d}", author="An Author",
            format="txt", curator=CURATOR,
            signature="b" * 128, edition_of=WID)
    return node


def _records_section(page_html):
    return page_html.split("<h2>Your reading</h2>")[0]


def _editions_section(page_html):
    return page_html.split("<h2>Other editions</h2>")[1]


def _authors(section_html):
    return re.findall(r"Author (\d{4})", section_html)


def _edition_titles(section_html):
    return re.findall(r"Edition (\d{4})", section_html)


def test_records_first_page_links_to_second_and_states_range():
    page = Reader(_node()).work_page(WID).decode()
    section = _records_section(page)
    assert (f"Showing 1–{MAX_RESULTS} of {TOTAL} catalog "
            "records for this work (page 1 of 2).") in section
    assert (f'<a href="/work/{WID}?page=2">Next page</a>') \
        in section
    assert "Previous page" not in section
    assert len(_authors(section)) == MAX_RESULTS
    assert f"Author {MAX_RESULTS:04d}" not in section


def test_records_second_page_shows_the_partial_rest():
    page = Reader(_node()).work_page(WID, page=2).decode()
    section = _records_section(page)
    assert (f"Showing {MAX_RESULTS + 1}–{TOTAL} of {TOTAL} "
            "catalog records for this work "
            "(page 2 of 2).") in section
    assert (f'<a href="/work/{WID}?page=1">Previous page</a>') \
        in section
    assert "Next page" not in section
    assert len(_authors(section)) == TOTAL - MAX_RESULTS
    assert f"Author {TOTAL - 1:04d}" in section
    assert "Author 0000" not in section


def test_records_pages_cover_every_record_once_in_order():
    reader = Reader(_node())
    first = _authors(_records_section(
        reader.work_page(WID, page=1).decode()))
    second = _authors(_records_section(
        reader.work_page(WID, page=2).decode()))
    assert first + second == [f"{i:04d}" for i in range(TOTAL)]


def test_editions_first_page_links_to_second_and_states_range():
    page = Reader(_node()).work_page(WID).decode()
    section = _editions_section(page)
    assert (f"Showing 1–{MAX_RESULTS} of {TOTAL} other "
            "editions (page 1 of 2).") in section
    assert (f'<a href="/work/{WID}?editions_page=2">'
            "Next page</a>") in section
    assert "Previous page" not in section
    assert len(_edition_titles(section)) == MAX_RESULTS
    assert f"Edition {MAX_RESULTS:04d}" not in section


def test_editions_second_page_shows_the_partial_rest():
    page = Reader(_node()) \
        .work_page(WID, editions_page=2).decode()
    section = _editions_section(page)
    assert (f"Showing {MAX_RESULTS + 1}–{TOTAL} of {TOTAL} "
            "other editions (page 2 of 2).") in section
    assert (f'<a href="/work/{WID}?editions_page=1">'
            "Previous page</a>") in section
    assert "Next page" not in section
    assert len(_edition_titles(section)) == TOTAL - MAX_RESULTS
    assert f"Edition {TOTAL - 1:04d}" in section
    assert "Edition 0000" not in section
    # The records were not asked to move and stay on page 1.
    assert "(page 1 of 2)" in _records_section(page)


def test_middle_pages_have_both_links():
    count = 2 * MAX_RESULTS + 1
    page = Reader(_node(records=count, editions=count)) \
        .work_page(WID, page=2, editions_page=2).decode()
    records = _records_section(page)
    editions = _editions_section(page)
    assert (f"Showing {MAX_RESULTS + 1}–{2 * MAX_RESULTS} of "
            f"{count} catalog records for this work "
            "(page 2 of 3).") in records
    assert (f'<a href="/work/{WID}?page=1&amp;editions_page=2">'
            "Previous page</a>") in records
    assert (f'<a href="/work/{WID}?page=3&amp;editions_page=2">'
            "Next page</a>") in records
    assert (f"Showing {MAX_RESULTS + 1}–{2 * MAX_RESULTS} of "
            f"{count} other editions (page 2 of 3).") \
        in editions
    assert (f'<a href="/work/{WID}?page=2&amp;editions_page=1">'
            "Previous page</a>") in editions
    assert (f'<a href="/work/{WID}?page=2&amp;editions_page=3">'
            "Next page</a>") in editions


def test_exactly_at_cap_has_no_note_and_no_pager():
    page = Reader(_node(records=MAX_RESULTS,
                         editions=MAX_RESULTS)) \
        .work_page(WID).decode()
    assert "Showing" not in page
    assert "page=" not in page
    assert len(_authors(_records_section(page))) == MAX_RESULTS
    assert len(_edition_titles(_editions_section(page))) \
        == MAX_RESULTS


def test_under_cap_pages_beyond_end_are_the_only_pages():
    page = Reader(_node(records=3, editions=3)) \
        .work_page(WID, page=5, editions_page=5).decode()
    assert "Showing" not in page
    assert "page=" not in page
    assert len(_authors(_records_section(page))) == 3
    assert len(_edition_titles(_editions_section(page))) == 3


def test_pages_past_the_end_clamp_to_the_last_pages():
    reader = Reader(_node())
    assert reader.work_page(WID, page=999) == \
        reader.work_page(WID, page=2)
    assert reader.work_page(WID, editions_page=999) == \
        reader.work_page(WID, editions_page=2)
    assert reader.work_page(
        WID, page=999, editions_page=999) == \
        reader.work_page(WID, page=2, editions_page=2)


def test_records_and_editions_pages_move_independently():
    page = Reader(_node()) \
        .work_page(WID, page=2, editions_page=2).decode()
    records = _records_section(page)
    editions = _editions_section(page)
    assert "(page 2 of 2)" in records
    assert "(page 2 of 2)" in editions
    assert f"Author {TOTAL - 1:04d}" in records
    assert f"Edition {TOTAL - 1:04d}" in editions
    # Each pager carries the other listing's page.
    assert (f'<a href="/work/{WID}?page=1&amp;editions_page=2">'
            "Previous page</a>") in records
    assert (f'<a href="/work/{WID}?page=2&amp;editions_page=1">'
            "Previous page</a>") in editions


def test_paging_one_listing_preserves_the_other():
    reader = Reader(_node())
    # Records on page 2, editions still on page 1: the
    # editions Next link keeps the records where they are,
    # and the records Previous link needs no editions_page
    # (page 1 is the absent parameter).
    page = reader.work_page(WID, page=2).decode()
    assert (f'<a href="/work/{WID}?page=2&amp;editions_page=2">'
            "Next page</a>") in _editions_section(page)
    assert (f'<a href="/work/{WID}?page=1">Previous page</a>') \
        in _records_section(page)
    # Editions on page 2, records on page 1: the records
    # Next link keeps the editions page.
    page = reader.work_page(WID, editions_page=2).decode()
    assert (f'<a href="/work/{WID}?page=2&amp;editions_page=2">'
            "Next page</a>") in _records_section(page)
    assert (f'<a href="/work/{WID}?editions_page=1">'
            "Previous page</a>") in _editions_section(page)


def test_header_state_and_progress_stay_on_later_pages():
    page = Reader(_node()) \
        .work_page(WID, page=2, editions_page=2).decode()
    assert "<h1>Main Work</h1>" in page
    assert "catalog only" in page
    assert "<h2>Your reading</h2>" in page
    assert f'action="/progress/{WID}"' in page
    assert f"Work ID: <code>{WID}</code>" in page


def test_title_and_readable_consider_every_record():
    # Only a record on the second page claims a readable
    # format; the held work still offers "Read here" on
    # page 1, and the title is the first record's.
    node = Node()
    record = node.add_work(
        b"bytes", Identity.generate(), title="Main Work",
        author="Author 0000", format="bin")
    wid = record.work_id
    for i in range(1, TOTAL):
        node.records[f"r{i}"] = CatalogRecord(
            work_id=wid, title=f"Other Title {i}",
            author=f"Author {i:04d}",
            format="txt" if i == TOTAL - 1 else "bin",
            curator=CURATOR, signature="b" * 128)
    page = Reader(node).work_page(wid).decode()
    assert "<h1>Main Work</h1>" in page
    assert "Read here" in page
    assert "Download verified copy" in page


def test_hostile_fields_on_second_pages_are_escaped():
    node = _node()
    node.records[f"r{TOTAL - 1}"].author = \
        "Author 9999 <script>alert(1)</script>"
    node.records[f"e{TOTAL - 1}"].title = \
        "Edition 9999 <script>alert(2)</script>"
    page = Reader(node) \
        .work_page(WID, page=2, editions_page=2).decode()
    assert "<script>alert(1)</script>" not in page
    assert "<script>alert(2)</script>" not in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page
    assert "&lt;script&gt;alert(2)&lt;/script&gt;" in page


def test_editions_dedupe_by_work_before_slicing():
    # One edition catalogued 101 times, then 124 more
    # editions: deduplication before slicing means page 1
    # holds 100 distinct editions and page 2 the other 25,
    # the total counting distinct works, not records.
    node = _node(records=1, editions=0)
    for i in range(MAX_RESULTS + 1):
        node.records[f"dup{i}"] = CatalogRecord(
            work_id="cl1-%064x" % 20000, title="Edition 0000",
            author="An Author", format="txt", curator=CURATOR,
            signature="b" * 128, edition_of=WID)
    for j in range(1, TOTAL):
        node.records[f"e{j}"] = CatalogRecord(
            work_id="cl1-%064x" % (20000 + j),
            title=f"Edition {j:04d}", author="An Author",
            format="txt", curator=CURATOR,
            signature="b" * 128, edition_of=WID)
    reader = Reader(node)
    first = _editions_section(
        reader.work_page(WID).decode())
    second = _editions_section(
        reader.work_page(WID, editions_page=2).decode())
    assert (f"Showing 1–{MAX_RESULTS} of {TOTAL} other "
            "editions (page 1 of 2).") in first
    assert len(_edition_titles(first)) == MAX_RESULTS
    assert _edition_titles(first).count("0000") == 1
    assert len(_edition_titles(second)) == TOTAL - MAX_RESULTS
    assert f"Edition {TOTAL - 1:04d}" in second


def test_unknown_work_is_none_with_or_without_pages():
    reader = Reader(_node())
    unknown = "cl1-" + "0" * 64
    assert reader.work_page(unknown) is None
    assert reader.work_page(
        unknown, page=2, editions_page=2) is None
    assert reader.work_page(
        unknown,
        error="page must be a whole number, 1 or more",
        editions_error="editions_page must be a whole "
        "number, 1 or more") is None


def test_malformed_records_page_reported_in_section_only():
    page = Reader(_node()).work_page(
        WID, error="page must be a whole number, 1 or more",
        editions_page=2).decode()
    records = _records_section(page)
    assert "That page number does not work" in records
    assert ("page must be a whole number, 1 or more") \
        in records
    assert "Author 0000" not in page
    # The recovery link keeps the editions page.
    assert (f'<a href="/work/{WID}?editions_page=2">go to the '
            "first page of this work's catalog records</a>") \
        in records
    # Header, catalog-only state, progress, and the
    # correctly asked-for editions still render, paged.
    assert "<h1>Main Work</h1>" in page
    assert "catalog only" in page
    assert "<h2>Your reading</h2>" in page
    editions = _editions_section(page)
    assert "(page 2 of 2)" in editions
    assert f"Edition {TOTAL - 1:04d}" in editions
    # The bad records page is never carried into these links.
    assert (f'<a href="/work/{WID}?editions_page=1">'
            "Previous page</a>") in editions


def test_malformed_editions_page_reported_in_section_only():
    page = Reader(_node()).work_page(
        WID, page=2,
        editions_error="editions_page must be a whole "
        "number, 1 or more").decode()
    editions = _editions_section(page)
    assert "That page number does not work" in editions
    assert ("editions_page must be a whole number, "
            "1 or more") in editions
    assert "Edition 0000" not in page
    # The recovery link keeps the records page.
    assert (f'<a href="/work/{WID}?page=2">go to the first '
            "page of this work's other editions</a>") \
        in editions
    # Header, progress, and the correctly asked-for records
    # still render, paged.
    assert "<h1>Main Work</h1>" in page
    assert "<h2>Your reading</h2>" in page
    records = _records_section(page)
    assert "(page 2 of 2)" in records
    assert f"Author {TOTAL - 1:04d}" in records
    assert (f'<a href="/work/{WID}?page=1">Previous page</a>') \
        in records


def test_both_pages_malformed_report_both_errors():
    page = Reader(_node()).work_page(
        WID,
        error="page must be a whole number, 1 or more",
        editions_error="editions_page must be a whole "
        "number, 1 or more").decode()
    assert "<h1>Main Work</h1>" in page
    assert "catalog only" in page
    assert "<h2>Your reading</h2>" in page
    assert page.count("That page number does not work") == 2
    assert ("page must be a whole number, 1 or more") in page
    assert ("editions_page must be a whole number, "
            "1 or more") in page
    assert "Author 0000" not in page
    assert "Edition 0000" not in page
    # Neither bad page is carried into a recovery link.
    assert (f'<a href="/work/{WID}">go to the first page of '
            "this work's catalog records</a>") in page
    assert (f'<a href="/work/{WID}">go to the first page of '
            "this work's other editions</a>") in page


def test_malformed_editions_page_with_no_editions():
    page = Reader(_node(editions=0)).work_page(
        WID,
        editions_error="editions_page must be a whole "
        "number, 1 or more").decode()
    editions = _editions_section(page)
    assert "That page number does not work" in editions
    assert (f'<a href="/work/{WID}">go to the first page of '
            "this work's other editions</a>") in editions
    assert "Author 0000" in page


def test_malformed_pages_on_manifest_only_work():
    node = Node()
    node.manifests[WID] = Manifest(
        work_id=WID, size=0, chunk_size=262144)
    page = Reader(node).work_page(
        WID,
        error="page must be a whole number, 1 or more",
        editions_error="editions_page must be a whole "
        "number, 1 or more").decode()
    assert f"<h1>{WID}</h1>" in page
    assert page.count("That page number does not work") == 2
    assert "<h2>Your reading</h2>" in page
    assert "<h2>Other editions</h2>" in page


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


def test_both_page_parameters_over_http(served):
    status, body = _fetch(
        served, f"/work/{WID}?page=2&editions_page=2")
    assert status == 200
    assert "(page 2 of 2)" in _records_section(body)
    assert "(page 2 of 2)" in _editions_section(body)
    assert f"Author {TOTAL - 1:04d}" in body
    assert f"Edition {TOTAL - 1:04d}" in body


def test_single_page_parameter_over_http(served):
    status, body = _fetch(served, f"/work/{WID}?page=2")
    assert status == 200
    assert "(page 2 of 2)" in _records_section(body)
    # The editions were not asked to move and stay on page 1.
    assert "(page 1 of 2)" in _editions_section(body)
    status, body = _fetch(
        served, f"/work/{WID}?editions_page=2")
    assert status == 200
    assert "(page 1 of 2)" in _records_section(body)
    assert "(page 2 of 2)" in _editions_section(body)


def test_unknown_work_over_http_is_404(served):
    unknown = "cl1-" + "0" * 64
    for path in (f"/work/{unknown}?page=2&editions_page=2",
                 f"/work/{unknown}?page=abc&editions_page=xyz",
                 "/work/not-a-work-id?page=2",
                 "/work/not-a-work-id?page=abc"
                 "&editions_page=xyz"):
        status, _body = _fetch(served, path)
        assert status == 404


@pytest.mark.parametrize("raw,shown", [
    ("", 1),        # empty value is the absent parameter
    ("2%20", 2),    # surrounding space stripped, as search does
    ("abc", None), ("0", None), ("-1", None), ("1.5", None),
    ("1e3", None), ("%2B2", None), ("%202x", None),
    ("%C2%B2", None),  # a superscript two is not a page number
])
def test_malformed_records_page_over_http(served, raw, shown):
    status, body = _fetch(served, f"/work/{WID}?page={raw}")
    assert status == 200
    records = _records_section(body)
    if shown is not None:
        assert f"(page {shown} of 2)" in records
    else:
        assert "That page number does not work" in records
        assert ("page must be a whole number, 1 or more") \
            in records
        assert "Author 0000" not in body
        assert (f'<a href="/work/{WID}">go to the first page '
                "of this work's catalog records</a>") in records
        assert "<h1>Main Work</h1>" in body
        assert "<h2>Your reading</h2>" in body
        assert "(page 1 of 2)" in _editions_section(body)
        assert "Edition 0000" in body


@pytest.mark.parametrize("raw,shown", [
    ("", 1),
    ("2%20", 2),
    ("abc", None), ("0", None), ("-1", None), ("1.5", None),
])
def test_malformed_editions_page_over_http(served, raw, shown):
    status, body = _fetch(
        served, f"/work/{WID}?editions_page={raw}")
    assert status == 200
    editions = _editions_section(body)
    if shown is not None:
        assert f"(page {shown} of 2)" in editions
    else:
        assert "That page number does not work" in editions
        assert ("editions_page must be a whole number, "
                "1 or more") in editions
        assert "Edition 0000" not in body
        assert (f'<a href="/work/{WID}">go to the first page '
                "of this work's other editions</a>") in editions
        assert "<h1>Main Work</h1>" in body
        assert "(page 1 of 2)" in _records_section(body)
        assert "Author 0000" in body


def test_malformed_page_keeps_the_other_page_over_http(served):
    status, body = _fetch(
        served, f"/work/{WID}?page=abc&editions_page=2")
    assert status == 200
    assert (f'<a href="/work/{WID}?editions_page=2">go to the '
            "first page of this work's catalog records</a>") \
        in body
    assert "(page 2 of 2)" in _editions_section(body)
    status, body = _fetch(
        served, f"/work/{WID}?page=2&editions_page=abc")
    assert status == 200
    assert (f'<a href="/work/{WID}?page=2">go to the first '
            "page of this work's other editions</a>") in body
    assert "(page 2 of 2)" in _records_section(body)


def test_both_pages_malformed_over_http(served):
    status, body = _fetch(
        served, f"/work/{WID}?page=abc&editions_page=xyz")
    assert status == 200
    assert "<h1>Main Work</h1>" in body
    assert body.count("That page number does not work") == 2
    assert "Author 0000" not in body
    assert "Edition 0000" not in body


def test_huge_pages_clamp_instead_of_crashing(served):
    status, body = _fetch(
        served,
        f"/work/{WID}?page=" + "9" * 5000
        + "&editions_page=" + "9" * 5000)
    assert status == 200
    assert "(page 2 of 2)" in _records_section(body)
    assert "(page 2 of 2)" in _editions_section(body)
