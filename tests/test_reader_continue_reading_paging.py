"""The home "Continue reading" section pages past the cap.

Reproduced before the fix: with 125 works being read the section
showed the first 100 resolvable entries, most recent first, and
the remaining 25 were unreachable from it -- the note only stated
the total. Worse, the cap bound on entries before unresolvable
ones were skipped, so 25 recent entries with no catalog record
here shrank the section to 75 shown of 100 resolvable. Now
``/?reading_page=N`` walks the resolvable entries in the same
most-recent-first order in consecutive MAX_RESULTS slices --
unresolvable entries are skipped before slicing, like duplicate
records are deduplicated before slicing in the other listings,
so they never eat a slot and the total counts resolvable works
only. The parameter is ``reading_page``, not ``page``, because
the home catalog below already pages as ``page``; the two page
independently and each listing's Previous/Next links carry the
other's page, so paging one never resets the other. A malformed
``reading_page`` is reported in the section, with the correctly
asked-for catalog still listed; a whole number past the end
clamps to the last page, whose note says which it is.
"""

import http.client
import json
import re

import pytest

from cypherlibrary import serve_reader_in_thread
from cypherlibrary.catalog import CatalogRecord
from cypherlibrary.node import Node
from cypherlibrary.reader import MAX_RESULTS, Reader
from cypherlibrary.reading import ReadingEntry, ReadingState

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


def _reading(count=TOTAL, extra=()):
    """count reading entries, work i last touched at time i, so
    most-recent-first is descending work number. ``extra`` holds
    (work_id, status, updated) triples."""
    state = ReadingState(None)
    for i in range(count):
        state.entries[_work_id(i)] = ReadingEntry(
            _work_id(i), "reading", 10, "", updated=i)
    for work_id, status, updated in extra:
        percent = 100 if status == "finished" else 0
        state.entries[work_id] = ReadingEntry(
            work_id, status, percent, "", updated=updated)
    return state


def _reader(count=TOTAL, reading=None):
    return Reader(_node_with_works(count),
                  reading=reading if reading is not None
                  else _reading(count))


def _section(page_html):
    return page_html.split("<h2>Continue reading</h2>")[1] \
        .split("<h2>Catalog</h2>")[0]


def _catalog(page_html):
    return page_html.split("<h2>Catalog</h2>")[1]


def _work_ids(section_html):
    return re.findall(r'work-title"><a href="/work/(cl1-[0-9a-f]+)"', section_html)


def test_first_page_links_to_second_and_states_its_range():
    page = _reader().home().decode()
    section = _section(page)
    assert (f"Showing 1–{MAX_RESULTS} of {TOTAL} works you are "
            "reading that are in this shelf's catalog, most "
            "recently read first (page 1 of 2); reading entries "
            "with no catalog record here are skipped.") in section
    assert '<a href="/?reading_page=2">Next page</a>' in section
    assert "Previous page" not in section
    assert section.count("% read") == MAX_RESULTS
    # Most recent first: the newest work leads, the 101st newest
    # waits for the second page.
    assert f"Work {TOTAL - 1:04d}" in section
    assert f"Work {TOTAL - MAX_RESULTS - 1:04d}" not in section


def test_second_page_shows_the_partial_rest():
    page = _reader().home(reading_page=2).decode()
    section = _section(page)
    assert (f"Showing {MAX_RESULTS + 1}–{TOTAL} of {TOTAL} works "
            "you are reading") in section
    assert "(page 2 of 2)" in section
    assert '<a href="/?reading_page=1">Previous page</a>' in section
    assert "Next page" not in section
    assert section.count("% read") == TOTAL - MAX_RESULTS
    assert "Work 0000" in section
    assert f"Work {TOTAL - 1:04d}" not in section


def test_pages_cover_every_work_once_most_recent_first():
    reader = _reader()
    first = _work_ids(_section(reader.home(reading_page=1).decode()))
    second = _work_ids(_section(reader.home(reading_page=2).decode()))
    assert first + second == [_work_id(i)
                              for i in range(TOTAL - 1, -1, -1)]


def test_middle_page_has_both_links():
    count = 2 * MAX_RESULTS + 1
    page = _reader(count).home(reading_page=2).decode()
    section = _section(page)
    assert (f"Showing {MAX_RESULTS + 1}–{2 * MAX_RESULTS} of "
            f"{count} works you are reading") in section
    assert "(page 2 of 3)" in section
    assert '<a href="/?reading_page=1">Previous page</a>' in section
    assert '<a href="/?reading_page=3">Next page</a>' in section


def test_exactly_at_cap_has_no_note_and_no_next_link():
    page = _reader(MAX_RESULTS).home().decode()
    section = _section(page)
    assert "Showing" not in section
    assert "reading_page=" not in page
    assert section.count("% read") == MAX_RESULTS


def test_under_cap_page_beyond_end_is_the_only_page():
    page = _reader(3).home(reading_page=5).decode()
    section = _section(page)
    assert "Showing" not in section
    assert "reading_page=" not in page
    assert section.count("% read") == 3


def test_no_reading_entries_no_section():
    page = Reader(_node_with_works(3),
                  reading=ReadingState(None)).home().decode()
    assert "Continue reading" not in page


def test_page_past_the_end_clamps_to_the_last_page():
    reader = _reader()
    page = reader.home(reading_page=999).decode()
    assert page == reader.home(reading_page=2).decode()
    assert "(page 2 of 2)" in _section(page)


def test_unresolvable_entries_never_eat_a_slot():
    # 25 newest entries have no record here; they belong in
    # neither the shown count nor the total, and the first page
    # still fills with the 100 newest resolvable entries.
    extra = [(_work_id(10_000 + i), "reading", TOTAL + i)
             for i in range(25)]
    reader = _reader(reading=_reading(extra=extra))
    section = _section(reader.home().decode())
    assert (f"Showing 1–{MAX_RESULTS} of {TOTAL} works you are "
            "reading") in section
    assert section.count("% read") == MAX_RESULTS
    assert f"Work {TOTAL - 1:04d}" in section
    second = _section(reader.home(reading_page=2).decode())
    assert second.count("% read") == TOTAL - MAX_RESULTS
    assert "Work 0000" in second


def test_all_recent_unresolvable_still_shows_older_works():
    # The 100 most recent entries have no record here, but older
    # resolvable ones exist: they show, under the cap, with no
    # note -- the section does not vanish or claim a partial list.
    extra = [(_work_id(10_000 + i), "reading", 100 + i)
             for i in range(MAX_RESULTS)]
    reader = _reader(5, reading=_reading(5, extra=extra))
    section = _section(reader.home().decode())
    assert "Showing" not in section
    assert section.count("% read") == 5


def test_duplicate_records_and_other_statuses_do_not_inflate():
    # A work catalogued twice is one reading entry and one line;
    # want/finished entries are not "Continue reading" at all.
    node = _node_with_works()
    for i in range(50):
        node.records[f"dup{i}"] = CatalogRecord(
            work_id=_work_id(i), title=f"Work {i:04d} again",
            author="An Author", format="txt",
            curator="%064x" % (i + 1), signature="b" * 128)
    extra = [(_work_id(20_000), "want", TOTAL + 1),
             (_work_id(20_001), "finished", TOTAL + 2)]
    page = Reader(node, reading=_reading(extra=extra)).home().decode()
    section = _section(page)
    assert (f"Showing 1–{MAX_RESULTS} of {TOTAL} works you are "
            "reading") in section
    assert section.count("% read") == MAX_RESULTS
    assert len(set(_work_ids(section))) == MAX_RESULTS


def test_catalog_and_reading_pages_move_independently():
    reader = _reader()
    page = reader.home(page=2, reading_page=2).decode()
    section, catalog = _section(page), _catalog(page)
    assert "(page 2 of 2)" in section
    assert "(page 2 of 2)" in catalog
    assert "Work 0000" in section
    assert f"Work {TOTAL - 1:04d}" in catalog
    # Each pager carries the other listing's page.
    assert ('<a href="/?page=2&amp;reading_page=1">'
            "Previous page</a>") in section
    assert ('<a href="/?page=1&amp;reading_page=2">'
            "Previous page</a>") in catalog


def test_paging_one_listing_preserves_the_other():
    reader = _reader()
    # Catalog on page 2, reading still on page 1: the reading
    # Next link keeps the catalog where it is, and the catalog
    # Previous link needs no reading_page (page 1 is the absent
    # parameter, exactly as its hrefs always were).
    page = reader.home(page=2).decode()
    assert ('<a href="/?page=2&amp;reading_page=2">'
            "Next page</a>") in _section(page)
    assert '<a href="/?page=1">Previous page</a>' in _catalog(page)
    # Reading on page 2, catalog on page 1: the catalog Next
    # link keeps the reading page.
    page = reader.home(reading_page=2).decode()
    assert ('<a href="/?page=2&amp;reading_page=2">'
            "Next page</a>") in _catalog(page)
    assert ('<a href="/?reading_page=1">Previous page</a>'
            ) in _section(page)


def test_both_pages_clamp_together():
    reader = _reader()
    assert reader.home(page=999, reading_page=999) == \
        reader.home(page=2, reading_page=2)


def test_hostile_metadata_escaped_on_later_pages():
    node = _node_with_works()
    node.records["r0"] = CatalogRecord(
        work_id=_work_id(0), title="<script>alert(1)</script>",
        author="<b>An Author</b>", format="txt", curator=CURATOR,
        signature="b" * 128)
    reading = _reading()
    reading.entries[_work_id(0)].note = "<i>chapter 3</i>"
    section = _section(
        Reader(node, reading=reading).home(reading_page=2).decode())
    assert "<script>alert(1)</script>" not in section
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in section
    assert "&lt;b&gt;An Author&lt;/b&gt;" in section
    assert "&lt;i&gt;chapter 3&lt;/i&gt;" in section


def _fetch(base, path):
    conn = http.client.HTTPConnection(base.split("://", 1)[1],
                                      timeout=5)
    conn.request("GET", path)
    response = conn.getresponse()
    body = response.read().decode()
    conn.close()
    return response.status, body


@pytest.fixture()
def served(tmp_path):
    # The server builds its own Reader over the node, and reading
    # state lives beside the node -- so persist the entries where
    # that Reader will load them from.
    (tmp_path / "reading.json").write_text(json.dumps(
        [entry.to_dict() for entry in _reading().entries.values()]),
        encoding="utf-8")
    node = Node(path=tmp_path)
    node.records.update(_node_with_works().records)
    server, base = serve_reader_in_thread(node)
    yield base
    server.shutdown()
    server.server_close()


def test_reading_page_parameter_over_http(served):
    status, body = _fetch(served, "/?reading_page=2")
    assert status == 200
    section = _section(body)
    assert "Work 0000" in section
    assert "(page 2 of 2)" in section
    # The catalog was not asked to move and stays on page 1.
    assert "(page 1 of 2)" in _catalog(body)


def test_both_page_parameters_over_http(served):
    status, body = _fetch(served, "/?page=2&reading_page=2")
    assert status == 200
    assert "(page 2 of 2)" in _section(body)
    assert "(page 2 of 2)" in _catalog(body)
    assert f"Work {TOTAL - 1:04d}" in _catalog(body)


@pytest.mark.parametrize("raw,shown", [
    ("", 1),        # empty value is the absent parameter
    ("2%20", 2),    # surrounding space stripped, as search does
    ("abc", None), ("0", None), ("-1", None), ("1.5", None),
    ("1e3", None), ("%2B2", None), ("%202x", None),
    ("%C2%B2", None),  # a superscript two is not a page number
])
def test_malformed_reading_page_is_reported_in_the_section(
        served, raw, shown):
    status, body = _fetch(served, f"/?reading_page={raw}")
    assert status == 200
    section = _section(body)
    if shown is not None:
        assert f"(page {shown} of 2)" in section
    else:
        # Reported in the section, with no reading listing
        # pretending to be the page asked for -- but the catalog
        # was asked for correctly and still lists.
        assert "That page number does not work" in section
        assert ("reading_page must be a whole number, 1 or more"
                ) in section
        assert "% read" not in section
        assert '<a href="/">go to the first page of ' \
            "Continue reading</a>" in section
        assert "(page 1 of 2)" in _catalog(body)


def test_malformed_reading_page_keeps_the_catalog_page(served):
    status, body = _fetch(served, "/?page=2&reading_page=abc")
    assert status == 200
    section = _section(body)
    assert "That page number does not work" in section
    assert ('<a href="/?page=2">go to the first page of '
            "Continue reading</a>") in section
    assert "(page 2 of 2)" in _catalog(body)


def test_malformed_catalog_page_still_lists_nothing(served):
    # The catalog parameter is parsed first and its error is the
    # whole-page one it always was, reading_page or not; when
    # both are malformed the catalog error is the one reported.
    for path in ("/?page=abc&reading_page=2",
                 "/?page=abc&reading_page=xyz"):
        status, body = _fetch(served, path)
        assert status == 200
        assert "That page number does not work" in body
        assert "page must be a whole number, 1 or more" in body
        assert "<h2>Catalog</h2>" not in body
        assert "<h2>Continue reading</h2>" not in body


def test_huge_reading_page_number_clamps_instead_of_crashing(served):
    status, body = _fetch(served, "/?reading_page=" + "9" * 5000)
    assert status == 200
    section = _section(body)
    assert "(page 2 of 2)" in section
    assert "Work 0000" in section


def test_repeated_reading_page_takes_the_first(served):
    # One shared parser with the other listings: the first value
    # of a repeated parameter is the one read.
    status, body = _fetch(
        served, "/?reading_page=2&reading_page=abc")
    assert status == 200
    assert "(page 2 of 2)" in _section(body)
