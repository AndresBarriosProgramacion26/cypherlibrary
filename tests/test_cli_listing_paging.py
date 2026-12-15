"""CLI ``collection list`` / ``key list`` / ``peers`` page like ``list``.

Reproduced before the fix: with 125 seeded items each, all three
printed every item unbounded (500 lines for collections, whose
entries are multi-line) and ``--limit`` was not even accepted --
the remaining unbounded CLI listings named in the adversarial
review after ``list`` learned to page. Their sets are smaller
than the catalog but not tiny: up to 1,000 known peers and
100,000 key statements. Now each shows one page (default 100,
the reader page size), states which slice it shows of the
total, and ``--limit`` / ``--offset`` walk the listing in its
existing order; ``--limit 0`` shows all remaining items.
"""

import time
from pathlib import Path

import pytest

from cypherlibrary import Identity, Node
from cypherlibrary.catalog import Collection
from cypherlibrary.cli import main as cli_main
from cypherlibrary.keystatements import revoke_statement
from cypherlibrary.peers import PeerAnnouncement, announce


def seed(node, count):
    curator = Identity.generate()
    for i in range(count):
        node.publish_collection(curator, f"Collection {i:03d}", [])
        node.add_key_statement(revoke_statement(Identity.generate()))
        node.add_peer_announcement(
            announce(Identity.generate(), f"peer-{i:03d}",
                     [f"http://peer{i}.example:8788"]),
            save=False)


def save(node, data_dir):
    node.path = Path(data_dir)
    node.path.mkdir(parents=True)
    node._save()
    return str(data_dir)


def shelf(tmp_path, count=7):
    node = Node("shelf")
    seed(node, count)
    return save(node, tmp_path / "shelf")


def run(capsys, *argv):
    assert cli_main(list(argv)) == 0
    return capsys.readouterr().out


def collection_lines(out):
    return [line for line in out.splitlines()
            if line.startswith("Collection ")]


def key_lines(out):
    return [line for line in out.splitlines() if "is REVOKED" in line]


def peer_lines(out):
    return [line for line in out.splitlines()
            if line.startswith("peer-")]


# argv, item-line extractor, noun in the shown-of-total note,
# empty-state message, offset-past-the-end message fragment.
COMMANDS = [
    pytest.param(
        ("collection", "list"), collection_lines,
        "collection listings", "No collections on this shelf yet.",
        "this shelf holds 7 collection listing(s)",
        id="collection-list"),
    pytest.param(
        ("key", "list"), key_lines, "key statements",
        "This shelf has learned no key revocations or rotations.",
        "this shelf has learned 7 key statement(s)",
        id="key-list"),
    pytest.param(
        ("peers",), peer_lines, "peer announcements",
        "No known peers yet. Sync from a peer or read a directory "
        "to learn some.",
        "this shelf knows 7 peer announcement(s)",
        id="peers"),
]


@pytest.fixture(scope="module")
def big_shelf(tmp_path_factory):
    # 101 of each: one past the default page. Seeded in memory and
    # saved once -- saving after every add would dominate the test.
    node = Node("shelf")
    seed(node, 101)
    return save(node, tmp_path_factory.mktemp("big") / "shelf")


@pytest.mark.parametrize(
    "argv,items,noun,empty,past_end", COMMANDS)
def test_default_page_caps_at_100_and_states_the_slice(
        big_shelf, capsys, argv, items, noun, empty, past_end):
    out = run(capsys, "--data", big_shelf, *argv)
    assert len(items(out)) == 100
    assert f"Showing 1–100 of 101 {noun}." in out
    assert f"'{' '.join(argv)} --offset 100'" in out
    # The second page holds exactly the one remaining item.
    out = run(capsys, "--data", big_shelf, *argv, "--offset", "100")
    assert len(items(out)) == 1
    assert f"Showing 101–101 of 101 {noun}." in out
    assert "next page" not in out


@pytest.mark.parametrize(
    "argv,items,noun,empty,past_end", COMMANDS)
def test_limit_zero_shows_all_and_stays_quiet(
        big_shelf, capsys, argv, items, noun, empty, past_end):
    out = run(capsys, "--data", big_shelf, *argv, "--limit", "0")
    assert len(items(out)) == 101
    assert "Showing" not in out


@pytest.mark.parametrize(
    "argv,items,noun,empty,past_end", COMMANDS)
def test_limit_offset_slices_are_consecutive_and_complete(
        tmp_path, capsys, argv, items, noun, empty, past_end):
    data_dir = shelf(tmp_path)
    pages = []
    for offset in (0, 3, 6):
        out = run(capsys, "--data", data_dir, *argv,
                  "--limit", "3", "--offset", str(offset))
        pages.append(items(out))
    assert [len(page) for page in pages] == [3, 3, 1]
    whole = run(capsys, "--data", data_dir, *argv, "--limit", "0")
    assert [line for page in pages for line in page] == items(whole)
    assert len(set(items(whole))) == 7
    assert "Showing" not in whole
    # Whole output, entry blocks included: paging loses and
    # repeats no line beyond the shown-of-total notes.
    paged_lines = []
    for offset in (0, 3, 6):
        out = run(capsys, "--data", data_dir, *argv,
                  "--limit", "3", "--offset", str(offset))
        paged_lines += [line for line in out.splitlines()
                        if not line.startswith("Showing ")]
    assert paged_lines == whole.splitlines()


@pytest.mark.parametrize(
    "argv,items,noun,empty,past_end", COMMANDS)
def test_slice_notes_state_range_and_next_offset(
        tmp_path, capsys, argv, items, noun, empty, past_end):
    data_dir = shelf(tmp_path)
    out = run(capsys, "--data", data_dir, *argv,
              "--limit", "3", "--offset", "3")
    assert f"Showing 4–6 of 7 {noun}." in out
    assert f"'{' '.join(argv)} --offset 6'" in out
    # Last page: the range is still stated (it is not the whole
    # listing) but there is no next page to point at.
    out = run(capsys, "--data", data_dir, *argv,
              "--limit", "3", "--offset", "6")
    assert f"Showing 7–7 of 7 {noun}." in out
    assert "next page" not in out
    # Everything fits from the start: no note at all.
    out = run(capsys, "--data", data_dir, *argv, "--limit", "7")
    assert len(items(out)) == 7
    assert "Showing" not in out
    # --limit 0 from an offset shows the rest and says so.
    out = run(capsys, "--data", data_dir, *argv,
              "--limit", "0", "--offset", "5")
    assert len(items(out)) == 2
    assert f"Showing 6–7 of 7 {noun}." in out


@pytest.mark.parametrize(
    "argv,items,noun,empty,past_end", COMMANDS)
def test_offset_past_the_end_is_honest_and_exits_zero(
        tmp_path, capsys, argv, items, noun, empty, past_end):
    data_dir = shelf(tmp_path)
    out = run(capsys, "--data", data_dir, *argv, "--offset", "7")
    assert items(out) == []
    assert f"at offset 7; {past_end}." in out
    assert "Use a smaller --offset." in out
    out = run(capsys, "--data", data_dir, *argv,
              "--offset", "100000")
    assert past_end in out


@pytest.mark.parametrize(
    "argv,items,noun,empty,past_end", COMMANDS)
def test_negative_limit_and_offset_are_refused(
        tmp_path, capsys, argv, items, noun, empty, past_end):
    data_dir = shelf(tmp_path, count=1)
    for extra, option in ((("--limit", "-1"), "--limit"),
                          (("--offset", "-1"), "--offset")):
        assert cli_main(["--data", data_dir, *argv, *extra]) == 2
        captured = capsys.readouterr()
        assert captured.out == ""
        assert f"{option} must not be negative" in captured.err


@pytest.mark.parametrize(
    "argv,items,noun,empty,past_end", COMMANDS)
def test_empty_listing_message_unchanged(
        tmp_path, capsys, argv, items, noun, empty, past_end):
    data_dir = str(tmp_path / "shelf")
    out = run(capsys, "--data", data_dir, *argv)
    assert out.strip() == empty
    out = run(capsys, "--data", data_dir, *argv, "--offset", "5")
    assert out.strip() == empty


def test_collection_tied_names_page_in_one_deterministic_order(
        tmp_path, capsys):
    node = Node("shelf")
    ana, bob = Identity.generate(), Identity.generate()
    # Same name throughout (one case variant), two curators: name
    # alone cannot order these, so paging needs the tie-breaks.
    node.publish_collection(ana, "Same Name", [])
    node.publish_collection(bob, "Same Name", [])
    node.publish_collection(ana, "same name", [])
    node.publish_collection(bob, "Another", [])
    data_dir = save(node, tmp_path / "shelf")
    whole = run(capsys, "--data", data_dir,
                "collection", "list", "--limit", "0")
    names = [line.split(" (")[0] for line in whole.splitlines()
             if " work(s), by " in line]
    # "Another" first; the three tied names follow in curator /
    # series order, whichever curator key sorts first.
    assert names[0] == "Another"
    assert sorted(names[1:]) == ["Same Name", "Same Name", "same name"]
    version_ids = [line for line in whole.splitlines()
                   if line.startswith("  version id: ")]
    assert len(set(version_ids)) == 4
    paged = []
    for offset in range(4):
        out = run(capsys, "--data", data_dir, "collection", "list",
                  "--limit", "1", "--offset", str(offset))
        paged += [line for line in out.splitlines()
                  if not line.startswith("Showing ")]
    assert paged == whole.splitlines()


def test_collection_forked_series_pages_as_one_entry(
        tmp_path, capsys):
    node = Node("shelf")
    curator = Identity.generate()
    node.publish_collection(curator, "Alpha", [])
    node.publish_collection(curator, "Beta", [])
    v1 = node.publish_collection(curator, "Forked", [])
    # The same key signs two different v2s: a fork, no current.
    for work_ids in ([], ["cl1-" + "0" * 64]):
        leader = Collection(name="Forked", work_ids=work_ids,
                            series=v1.series, version=2,
                            previous=v1.collection_id)
        leader.sign_with(curator)
        assert node.add_collection(leader)
    data_dir = save(node, tmp_path / "shelf")
    # Two currents and one forked series: three listings, the
    # fork after the currents as always, its block never split.
    out = run(capsys, "--data", data_dir, "collection", "list",
              "--limit", "2")
    assert [line.split(" (")[0] for line in out.splitlines()
            if " work(s), by " in line] == ["Alpha", "Beta"]
    assert "FORKED" not in out
    assert "Showing 1–2 of 3 collection listings." in out
    out = run(capsys, "--data", data_dir, "collection", "list",
              "--limit", "2", "--offset", "2")
    lines = out.splitlines()
    assert lines[0].startswith("FORKED: Forked series ")
    assert [line for line in lines
            if line.startswith("  fork: ")] == lines[1:3]
    assert "Showing 3–3 of 3 collection listings." in out
    assert "next page" not in out


def test_key_statements_page_in_curator_key_order(tmp_path, capsys):
    data_dir = shelf(tmp_path)
    whole = run(capsys, "--data", data_dir, "key", "list",
                "--limit", "0")
    curators = [line.split("(", 1)[1].split(")")[0]
                for line in key_lines(whole)]
    assert curators == sorted(curators)
    assert len(set(curators)) == 7
    paged = []
    for offset in range(7):
        out = run(capsys, "--data", data_dir, "key", "list",
                  "--limit", "1", "--offset", str(offset))
        paged += key_lines(out)
    assert paged == key_lines(whole)


def test_key_statement_block_is_never_split(tmp_path, capsys):
    node = Node("shelf")
    successor = Identity.generate()
    node.add_key_statement(revoke_statement(
        Identity.generate(),
        successor=successor.public_key_hex, reason="key leaked"))
    node.add_key_statement(revoke_statement(Identity.generate()))
    data_dir = save(node, tmp_path / "shelf")
    whole = run(capsys, "--data", data_dir, "key", "list",
                "--limit", "0")
    assert "  Follow instead: " in whole
    assert "  Reason given: key leaked" in whole
    paged = []
    for offset in range(2):
        out = run(capsys, "--data", data_dir, "key", "list",
                  "--limit", "1", "--offset", str(offset))
        paged += [line for line in out.splitlines()
                  if not line.startswith("Showing ")]
    assert paged == whole.splitlines()


def test_peers_page_oldest_first_with_same_second_tie_break(
        tmp_path, capsys):
    node = Node("shelf")
    now = int(time.time())
    # Inserted out of order; two share a second, so the node key
    # must break the tie the same way on every run and page.
    for name, created in (("peer-new", now - 10),
                          ("peer-old", now - 30),
                          ("peer-tie-a", now - 20),
                          ("peer-tie-b", now - 20)):
        announcement = PeerAnnouncement(
            name=name,
            addresses=[f"http://{name}.example:8788"],
            created_at=created)
        announcement.sign_with(Identity.generate())
        assert node.add_peer_announcement(announcement, save=False)
    data_dir = save(node, tmp_path / "shelf")
    whole = run(capsys, "--data", data_dir, "peers", "--limit", "0")
    names = [line.split(" ")[0] for line in peer_lines(whole)]
    assert names[0] == "peer-old"
    assert names[-1] == "peer-new"
    assert sorted(names[1:3]) == ["peer-tie-a", "peer-tie-b"]
    again = run(capsys, "--data", data_dir, "peers", "--limit", "0")
    assert again == whole
    paged = []
    for offset in range(4):
        out = run(capsys, "--data", data_dir, "peers",
                  "--limit", "1", "--offset", str(offset))
        paged += peer_lines(out)
    assert paged == peer_lines(whole)
