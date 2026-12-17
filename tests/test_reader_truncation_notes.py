"""Reader listings that cap at MAX_RESULTS say so, with the total.

Reproduced before the fix: with 125 works on a shelf the home
catalog, a collection's works, a curator's catalogued works, the
collections list, "Continue reading", and both searches each
showed the first 100 and presented it as the whole answer -- the
catalog search header even claimed "100 work(s) match" when 125
did. The work, curator-collections, and fork listings already
carried an honest shown-of-total note; these now do too, with
the denominator of what is actually listed (distinct works where
records are deduped, resolvable entries where reading entries
without a record are skipped). Ordering, caps, and what is
shown are unchanged.
"""

from cypherlibrary import Identity
from cypherlibrary.catalog import CatalogRecord, Collection
from cypherlibrary.node import Node
from cypherlibrary.reader import MAX_RESULTS, Reader
from cypherlibrary.reading import ReadingEntry, ReadingState

CURATOR = "c" * 64
TOTAL = MAX_RESULTS + 25


def _record(i, curator=CURATOR, title=None):
    return CatalogRecord(
        work_id="cl1-%064x" % i, title=title or f"Work {i:04d}",
        author="An Author", format="txt", curator=curator,
        signature="b" * 128)


def _node_with_works(count):
    node = Node()
    for i in range(count):
        node.records[f"r{i}"] = _record(i)
    return node


def _collection(name, work_ids=(), series="", version=0):
    return Collection(
        name=name, work_ids=list(work_ids), curator=CURATOR,
        created_at=1, signature="b" * 128,
        series=series, version=version)


def _reading(entries):
    """entries: (work_id, updated) pairs, all status reading."""
    state = ReadingState(None)
    for work_id, updated in entries:
        state.entries[work_id] = ReadingEntry(
            work_id, "reading", 10, "", updated=updated)
    return state


def test_home_catalog_caps_with_distinct_work_count():
    node = _node_with_works(TOTAL)
    # Extra records for works already listed: the header counts
    # records, but the note must count distinct works.
    for i in range(10):
        node.records[f"dup{i}"] = _record(i, curator="%064x" % (i + 1))
    page = Reader(node).home().decode()
    assert (f"Showing 1–{MAX_RESULTS} of {TOTAL} works "
            "in this shelf's catalog") in page
    catalog = page.split("<h2>Catalog</h2>")[1]
    assert catalog.count('class="work work-card"') == MAX_RESULTS
    assert f"Work {MAX_RESULTS - 1:04d}" in catalog
    assert f"Work {MAX_RESULTS:04d}" not in catalog


def test_home_catalog_at_cap_shows_no_note():
    page = Reader(_node_with_works(MAX_RESULTS)).home().decode()
    assert "Showing the first" not in page
    assert page.count('class="work work-card"') == MAX_RESULTS


def test_collection_works_cap_with_total():
    node = _node_with_works(TOTAL)
    node.collections["col"] = _collection(
        "Big list", ["cl1-%064x" % i for i in range(TOTAL)])
    page = Reader(node).collection_page("col").decode()
    assert (f"Showing 1–{MAX_RESULTS} of {TOTAL} works "
            "in this collection") in page
    assert page.count('class="work work-card"') == MAX_RESULTS
    assert f"Work {TOTAL - 1:04d}" not in page


def test_collection_works_at_cap_shows_no_note():
    node = _node_with_works(MAX_RESULTS)
    node.collections["col"] = _collection(
        "Exact list", ["cl1-%064x" % i for i in range(MAX_RESULTS)])
    page = Reader(node).collection_page("col").decode()
    assert "Showing the first" not in page
    assert page.count('class="work work-card"') == MAX_RESULTS


def test_curator_works_cap_with_distinct_work_count():
    node = _node_with_works(TOTAL)
    # The same curator cataloguing one work twice is still one
    # work listed, so it must not inflate the total.
    node.records["dup"] = _record(0, title="Work 0000 again")
    page = Reader(node).curator_page(CURATOR).decode()
    assert (f"Showing 1–{MAX_RESULTS} of {TOTAL} works "
            "catalogued by this curator") in page
    works = page.split("<h2>Catalogued works</h2>")[1]
    assert works.count('class="work work-card"') == MAX_RESULTS


def test_curator_works_under_cap_shows_no_note():
    page = Reader(_node_with_works(3)).curator_page(CURATOR).decode()
    assert "Showing the first" not in page
    assert page.count('class="work work-card"') == 3


def test_collections_list_caps_with_total():
    node = Node()
    for j in range(TOTAL):
        node.collections[f"s{j}"] = _collection(
            f"List {j:04d}", series="cl1ser-%032x" % j, version=1)
    page = Reader(node).collections_page().decode()
    assert (f"Showing 1–{MAX_RESULTS} of {TOTAL} "
            "collections by name (page 1 of 2).") in page
    assert page.count("/collection/") == MAX_RESULTS
    assert f"List {MAX_RESULTS:04d}" not in page


def test_collections_list_under_cap_shows_no_note():
    node = Node()
    for j in range(3):
        node.collections[f"s{j}"] = _collection(
            f"List {j:04d}", series="cl1ser-%032x" % j, version=1)
    page = Reader(node).collections_page().decode()
    assert "Showing the first" not in page
    assert page.count("/collection/") == 3


def test_continue_reading_caps_with_resolvable_count():
    node = _node_with_works(TOTAL)
    reading = _reading(
        [("cl1-%064x" % i, i) for i in range(TOTAL)])
    page = Reader(node, reading=reading).home().decode()
    section = page.split("<h2>Continue reading</h2>")[1] \
        .split("<h2>Catalog</h2>")[0]
    assert (f"Showing 1–{MAX_RESULTS} of {TOTAL} works "
            "you are reading") in section
    assert section.count("% read") == MAX_RESULTS


def test_continue_reading_under_cap_shows_no_note():
    node = _node_with_works(3)
    reading = _reading([("cl1-%064x" % i, i) for i in range(3)])
    page = Reader(node, reading=reading).home().decode()
    section = page.split("<h2>Continue reading</h2>")[1] \
        .split("<h2>Catalog</h2>")[0]
    assert "Showing the first" not in section
    assert section.count("% read") == 3


def test_continue_reading_denominator_skips_unresolvable():
    # Entries whose work has no record here are skipped before
    # paging, so they belong in neither the shown count nor the
    # total and never eat a slot: 25 newest entries unresolvable
    # plus 100 older resolvable ones shows all 100 resolvable,
    # at the cap with no note, not "75 of 100" or "100 of 125".
    node = _node_with_works(MAX_RESULTS)
    entries = [("cl1-%064x" % i, i) for i in range(MAX_RESULTS)]
    entries += [("cl1-%064x" % (10_000 + i), MAX_RESULTS + i)
                for i in range(25)]
    page = Reader(node, reading=_reading(entries)).home().decode()
    section = page.split("<h2>Continue reading</h2>")[1] \
        .split("<h2>Catalog</h2>")[0]
    assert "Showing" not in section
    assert section.count("% read") == MAX_RESULTS


def test_continue_reading_all_recent_unresolvable_still_shows():
    # The 100 most recent entries have no record here, but older
    # resolvable ones exist: they show instead of the section
    # vanishing as if nothing were being read.
    node = _node_with_works(5)
    entries = [("cl1-%064x" % i, i) for i in range(5)]
    entries += [("cl1-%064x" % (10_000 + i), 100 + i)
                for i in range(MAX_RESULTS)]
    page = Reader(node, reading=_reading(entries)).home().decode()
    section = page.split("<h2>Continue reading</h2>")[1] \
        .split("<h2>Catalog</h2>")[0]
    assert "Showing" not in section
    assert section.count("% read") == 5


def test_catalog_search_header_counts_all_matches():
    page = Reader(_node_with_works(TOTAL)).search("Work").decode()
    assert (f"Showing 1–{MAX_RESULTS} of {TOTAL} work(s) that "
            "match in the local catalog (page 1 of 2).") in page
    assert page.count('class="work work-card"') == MAX_RESULTS


def test_catalog_search_duplicate_records_shown_below_cap():
    # Several records for one work are deduplicated before the
    # page slice, so they take one slot between them and the
    # first page still fills with distinct works.
    node = _node_with_works(TOTAL)
    for i in range(50):
        node.records[f"dup{i}"] = _record(
            0, curator="%064x" % (i + 1), title="Work 0000")
    page = Reader(node).search("Work").decode()
    shown = page.count('class="work work-card"')
    assert shown == MAX_RESULTS
    assert (f"Showing 1–{MAX_RESULTS} of {TOTAL} work(s) that "
            "match in the local catalog (page 1 of 2).") in page


def test_catalog_search_under_cap_header_unchanged():
    page = Reader(_node_with_works(3)).search("Work").decode()
    assert "3 work(s) match in the local catalog." in page
    assert "Showing" not in page


def test_full_text_search_header_counts_all_matches():
    node, curator = Node(name="ft"), Identity.generate()
    for i in range(TOTAL):
        node.add_work(
            f"farol numero {i}".encode(), curator,
            title=f"Work {i:04d}", author="An Author",
            language="en", license="Public domain", format="txt")
    report = node.search_full_text("farol", limit=MAX_RESULTS)
    assert len(report.hits) == MAX_RESULTS
    assert report.total_hits == TOTAL
    page = Reader(node).search("farol", full_text=True).decode()
    assert (f"Showing 1–{MAX_RESULTS} of {TOTAL} held "
            "work(s) that match inside their text "
            "(page 1 of 2)") in page
    assert page.count('class="work work-card"') == MAX_RESULTS


def test_full_text_search_under_cap_header_unchanged():
    node, curator = Node(name="ft"), Identity.generate()
    for i in range(3):
        node.add_work(
            f"farol numero {i}".encode(), curator,
            title=f"Work {i:04d}", author="An Author",
            language="en", license="Public domain", format="txt")
    page = Reader(node).search("farol", full_text=True).decode()
    assert "3 held work(s) match inside their text" in page
    assert "Showing the first" not in page
