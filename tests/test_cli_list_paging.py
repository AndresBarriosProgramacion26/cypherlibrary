"""CLI ``list`` pages the catalog instead of flooding the terminal.

Reproduced before the fix: with 125 catalog records, ``list``
printed all 125 lines and ``list --limit 10`` was an unrecognized
argument -- on a shelf near the 100k-record catalog cap the whole
catalog went to the terminal with no total and no way to walk it
in slices, unlike ``search --limit`` and the reader listings.
Now ``list`` shows one page (default 100, the reader page size),
states which slice it shows of the total, and ``--limit`` /
``--offset`` walk the catalog in title order; ``--limit 0`` shows
all remaining records for whoever really wants the flood.
"""

from pathlib import Path

import pytest

from cypherlibrary import Identity, Node
from cypherlibrary.cli import main as cli_main


def shelf(tmp_path, count=7):
    data_dir = str(tmp_path / "shelf")
    node = Node("shelf", path=data_dir)
    ana = Identity.generate()
    for i in range(count):
        node.add_work(f"text {i}".encode(), ana,
                      title=f"Book {i:03d}", author="A",
                      format="txt", language="en")
    return data_dir


def run(capsys, *argv):
    assert cli_main(list(argv)) == 0
    return capsys.readouterr().out


def record_lines(out):
    return [line for line in out.splitlines()
            if line.startswith("Book ")]


@pytest.fixture(scope="module")
def big_shelf(tmp_path_factory):
    # 101 records: one past the default page. Seeded in memory and
    # saved once -- saving after every add would dominate the test.
    data_dir = tmp_path_factory.mktemp("big") / "shelf"
    node = Node("shelf")
    ana = Identity.generate()
    for i in range(101):
        node.add_work(f"text {i}".encode(), ana,
                      title=f"Book {i:03d}", author="A",
                      format="txt", language="en")
    node.path = Path(data_dir)
    node.path.mkdir(parents=True)
    node._save()
    return str(data_dir)


def test_default_page_caps_at_100_and_states_the_slice(
        big_shelf, capsys):
    out = run(capsys, "--data", big_shelf, "list")
    lines = record_lines(out)
    assert len(lines) == 100
    assert lines[0].startswith("Book 000")
    assert lines[-1].startswith("Book 099")
    assert "Showing 1–100 of 101 catalog records." in out
    assert "'list --offset 100'" in out


def test_limit_zero_shows_all_and_stays_quiet(big_shelf, capsys):
    out = run(capsys, "--data", big_shelf, "list", "--limit", "0")
    assert len(record_lines(out)) == 101
    assert "Showing" not in out


def test_limit_offset_slices_are_consecutive_and_complete(
        tmp_path, capsys):
    data_dir = shelf(tmp_path)
    pages = []
    for offset in (0, 3, 6):
        out = run(capsys, "--data", data_dir, "list",
                  "--limit", "3", "--offset", str(offset))
        pages.append(record_lines(out))
    assert [len(page) for page in pages] == [3, 3, 1]
    whole = run(capsys, "--data", data_dir, "list", "--limit", "0")
    assert [line for page in pages for line in page] == \
        record_lines(whole)
    assert "Showing" not in whole


def test_slice_notes_state_range_and_next_offset(tmp_path, capsys):
    data_dir = shelf(tmp_path)
    out = run(capsys, "--data", data_dir, "list",
              "--limit", "3", "--offset", "3")
    assert "Showing 4–6 of 7 catalog records." in out
    assert "'list --offset 6'" in out
    # Last page: the range is still stated (it is not the whole
    # catalog) but there is no next page to point at.
    out = run(capsys, "--data", data_dir, "list",
              "--limit", "3", "--offset", "6")
    assert "Showing 7–7 of 7 catalog records." in out
    assert "next page" not in out
    # Everything fits from the start: no note at all.
    out = run(capsys, "--data", data_dir, "list", "--limit", "7")
    assert len(record_lines(out)) == 7
    assert "Showing" not in out
    # --limit 0 from an offset shows the rest and says so.
    out = run(capsys, "--data", data_dir, "list",
              "--limit", "0", "--offset", "5")
    assert len(record_lines(out)) == 2
    assert "Showing 6–7 of 7 catalog records." in out


def test_offset_past_the_end_is_honest_and_exits_zero(
        tmp_path, capsys):
    data_dir = shelf(tmp_path)
    out = run(capsys, "--data", data_dir, "list", "--offset", "7")
    assert record_lines(out) == []
    assert ("No catalog records at offset 7; the catalog holds "
            "7 record(s).") in out
    out = run(capsys, "--data", data_dir, "list",
              "--offset", "100000")
    assert "the catalog holds 7 record(s)" in out


def test_negative_limit_and_offset_are_refused(tmp_path, capsys):
    data_dir = shelf(tmp_path, count=1)
    for argv, option in ((("--limit", "-1"), "--limit"),
                         (("--offset", "-1"), "--offset")):
        assert cli_main(["--data", data_dir, "list", *argv]) == 2
        captured = capsys.readouterr()
        assert captured.out == ""
        assert f"{option} must not be negative" in captured.err


def test_tied_titles_page_in_one_deterministic_order(
        tmp_path, capsys):
    data_dir = str(tmp_path / "shelf")
    node = Node("shelf", path=data_dir)
    ana, bob = Identity.generate(), Identity.generate()
    # Same title throughout, inserted out of author order, one
    # author twice under different curators: title alone cannot
    # order these, so paging needs the tie-breaks.
    node.add_work(b"one", ana, title="Same Title", author="Zed",
                  format="txt", language="en")
    node.add_work(b"two", ana, title="Same Title", author="Amy",
                  format="txt", language="en")
    node.add_work(b"three", bob, title="Same Title", author="Amy",
                  format="txt", language="en")
    node.add_work(b"four", ana, title="same title", author="Mia",
                  format="txt", language="en")
    whole = run(capsys, "--data", data_dir, "list",
                "--limit", "0").splitlines()
    assert [line.split(" — ")[1].split("  ")[0]
            for line in whole] == ["Amy", "Amy", "Mia", "Zed"]
    paged = []
    for offset in range(4):
        out = run(capsys, "--data", data_dir, "list",
                  "--limit", "1", "--offset", str(offset))
        paged.append(out.splitlines()[0])
    assert paged == whole
    assert len(set(paged)) == 4


def test_empty_catalog_message_unchanged(tmp_path, capsys):
    data_dir = str(tmp_path / "shelf")
    out = run(capsys, "--data", data_dir, "list")
    assert out.strip() == \
        "Catalog is empty. Add a work or sync from a peer."
    out = run(capsys, "--data", data_dir, "list", "--offset", "5")
    assert out.strip() == \
        "Catalog is empty. Add a work or sync from a peer."
