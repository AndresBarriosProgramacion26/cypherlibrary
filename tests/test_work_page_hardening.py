"""Work page listings capped like every other reader listing.

Reproduced before the fix: anyone can sign a catalog record for
the same work (and link editions to it), and ``Reader.work_page``
rendered every record's full metadata block plus every edition --
5,000 records and 5,000 editions made a 5.9 MB page, paid again
on every reload. Both listings now page in ``MAX_RESULTS``
slices with an honest count of which entries the page shows
(see ``tests/test_reader_work_page_paging.py``); the title and
readable-format decision still consider every record.
"""

from cypherlibrary.catalog import CatalogRecord
from cypherlibrary.node import Node
from cypherlibrary.reader import MAX_RESULTS, Reader

WID = "cl1-" + "a" * 64


def _record(work_id, title, curator="c" * 64, **kw):
    return CatalogRecord(
        work_id=work_id, title=title, author="An Author",
        format="txt", curator=curator, signature="b" * 128, **kw)


def test_work_page_caps_records_with_honest_count():
    node = Node()
    total = MAX_RESULTS + 25
    for i in range(total):
        node.records[f"r{i}"] = _record(
            WID, f"Title {i}", curator="%064x" % i,
            license="x" * 200, provenance="y" * 200)
    page = Reader(node).work_page(WID).decode()
    assert f"Showing 1–{MAX_RESULTS} of {total} catalog" \
        " records for this work (page 1 of 2)." in page
    assert page.count("catalogued by") == MAX_RESULTS
    assert len(page) < 200_000


def test_work_page_caps_editions_with_honest_count():
    node = Node()
    node.records["main"] = _record(WID, "Main Work")
    total = MAX_RESULTS + 25
    for i in range(total):
        node.records[f"e{i}"] = _record(
            "cl1-%064x" % i, f"Edition {i}", edition_of=WID)
    page = Reader(node).work_page(WID).decode()
    assert f"Showing 1–{MAX_RESULTS} of {total} other" \
        " editions (page 1 of 2)." in page
    assert page.count("Edition ") == MAX_RESULTS


def test_work_page_under_cap_shows_everything_without_note():
    node = Node()
    for i in range(3):
        node.records[f"r{i}"] = _record(
            WID, f"Title {i}", curator="%064x" % i)
    node.records["e0"] = _record(
        "cl1-" + "d" * 64, "Other Edition", edition_of=WID)
    page = Reader(node).work_page(WID).decode()
    assert "Showing" not in page
    # 3 record blocks + 1 edition line, each naming its curator.
    assert page.count("catalogued by") == 4
    assert "Other Edition" in page


def test_edition_count_dedupes_by_work():
    # Several records for one edition work are one edition listed,
    # so the honest count is of distinct edition works.
    node = Node()
    node.records["main"] = _record(WID, "Main Work")
    edition_id = "cl1-" + "d" * 64
    for i in range(MAX_RESULTS + 5):
        node.records[f"e{i}"] = _record(
            edition_id, "Same Edition", curator="%064x" % i,
            edition_of=WID)
    page = Reader(node).work_page(WID).decode()
    assert "Showing" not in page
    assert page.count("Same Edition") == 1
