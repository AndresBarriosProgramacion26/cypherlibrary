"""The rest of the CLI listings page too: trust/pledge/holders/
reputation/health.

Correction to the earlier claim: when ``collection list``,
``key list``, and ``peers`` learned to page, the round was
reported as leaving no CLI listing unbounded. That was wrong --
``trust list`` (up to 10,000 blocked keys), ``pledge list``,
``holders list``, ``reputation`` / ``reputation list``, and the
shown rows of ``health`` (catalog-sized) still printed every
entry and accepted no ``--limit``. Now all five page exactly as
``list`` does through the shared helpers: 100 by default,
``--limit`` / ``--offset`` walk the listing in its existing
order, ``--limit 0`` shows all remaining entries, each partial
page states which entries it shows of the total, an offset past
the end says so and exits 0, negatives are refused with exit 2
even on an empty shelf, and the empty-state messages and item
lines are byte-identical. Health pages its shown rows only: the
summary counts, pledge warnings, and closing explanation still
cover every row and print on every page.
"""

import time
from pathlib import Path

import pytest

from cypherlibrary import Identity, Node
from cypherlibrary.catalog import CatalogRecord
from cypherlibrary.cli import main as cli_main
from cypherlibrary.holders import HolderStatement
from cypherlibrary.pledges import Pledge
from cypherlibrary.reputation import PeerReputation


def seed_trust(node, count):
    node.trust_list.blocked = {f"{i:064x}" for i in range(count)}


def seed_pledges(node, count):
    now = int(time.time())
    for i in range(count):
        target = f"cl1col-{i:064x}"
        # One pledged_at for all: the target tie-break in
        # pledge_status must order the pages.
        node.pledges[target] = Pledge(target=target, pledged_at=now)


def seed_holders(node, count):
    now = int(time.time())
    for _ in range(count):
        # One created_at for all: the CLI's node-key tie-break
        # must order the pages.
        statement = HolderStatement(work_ids=[], created_at=now)
        statement.sign_with(Identity.generate())
        node.holder_statements[statement.node_key] = statement


def seed_reputation(node, count):
    for i in range(count):
        address = f"http://peer{i:03d}.example:8788"
        # One score for all: the address tie-break must order
        # the pages.
        node.reputation.entries[address] = PeerReputation(
            address=address, catalog_ok=1)


def seed_health(node, count):
    curator = Identity.generate()
    for i in range(count):
        # Catalog-only records: known works held nowhere this
        # shelf has seen, so every one is an orphan health row.
        record = CatalogRecord(work_id=f"cl1-{i:064x}",
                               title=f"Work {i:03d}")
        record.sign_with(curator)
        node.records[record.record_id] = record


def save(node, data_dir):
    node.path = Path(data_dir)
    node.path.mkdir(parents=True)
    node._save()
    return str(data_dir)


def shelf(tmp_path, seed, count=7):
    node = Node("shelf")
    seed(node, count)
    return save(node, tmp_path / "shelf")


def run(capsys, *argv):
    assert cli_main(list(argv)) == 0
    return capsys.readouterr().out


def trust_lines(out):
    return [line for line in out.splitlines()
            if len(line.split()[-1]) == 64
            and all(c in "0123456789abcdef"
                    for c in line.split()[-1])]


def pledge_lines(out):
    # The target line: the state line above it is identical for
    # every unknown pledge.
    return [line for line in out.splitlines()
            if line.startswith("  cl1col-")]


def holder_lines(out):
    return [line for line in out.splitlines()
            if line.startswith("holder:")]


def reputation_lines(out):
    return [line for line in out.splitlines() if " score=" in line]


def health_lines(out):
    return [line for line in out.splitlines()
            if line.startswith(("orphan: ", "at-risk: ", "ok: "))]


# Lines that repeat on every page by design (closing claims /
# explanation, health summary), so they are not part of the
# paged-vs-whole line comparison.
REPEAT_PREFIXES = (
    "Claims are reported in 'health'",
    "Local observations only:",
    "Health: ",
    "Counts are sources",
    "Pledge ",
)


def entry_lines(out):
    return [line for line in out.splitlines()
            if not line.startswith("Showing ")
            and not line.startswith(REPEAT_PREFIXES)]


# argv, seeder, item-line extractor, noun in the shown-of-total
# note, empty-state message (None for health, which has none),
# offset-past-the-end message fragment.
COMMANDS = [
    pytest.param(
        ("trust", "list"), seed_trust, trust_lines,
        "blocked curator keys",
        "No curator is blocked on this shelf.",
        "this shelf blocks 7 curator key(s)",
        id="trust-list"),
    pytest.param(
        ("pledge", "list"), seed_pledges, pledge_lines, "pledges",
        "No preservation pledges on this shelf. "
        "'pledge add <follow-id>' commits it to keep a "
        "collection's works.",
        "this shelf holds 7 pledge(s)",
        id="pledge-list"),
    pytest.param(
        ("holders", "list"), seed_holders, holder_lines,
        "holder statements",
        "No holder statements learned yet. Sync from a peer, "
        "or publish your own with 'holders publish'.",
        "this shelf has learned 7 holder statement(s)",
        id="holders-list"),
    pytest.param(
        ("reputation",), seed_reputation, reputation_lines,
        "reputation entries",
        "No peer reputation yet. Sync from a peer and this "
        "shelf will remember what it observed.",
        "this shelf remembers 7 reputation entry(ies)",
        id="reputation"),
    pytest.param(
        ("health",), seed_health, health_lines, "shown works",
        None,
        "health lists 7 shown work(s)",
        id="health"),
]


@pytest.fixture(scope="module")
def big_shelves(tmp_path_factory):
    # 101 of each: one past the default page. Seeded in memory
    # and saved once per listing -- saving after every add would
    # dominate the test. One shelf per listing, so health's
    # pledge warnings and the like cannot pollute a neighbour.
    shelves = {}
    for param in COMMANDS:
        argv, seed = param.values[0], param.values[1]
        node = Node("shelf")
        seed(node, 101)
        shelves[param.id] = save(
            node, tmp_path_factory.mktemp(param.id) / "shelf")
    return shelves


@pytest.mark.parametrize(
    "argv,seed,items,noun,empty,past_end", COMMANDS)
def test_default_page_caps_at_100_and_states_the_slice(
        big_shelves, capsys, request, argv, seed, items, noun,
        empty, past_end):
    data_dir = big_shelves[request.node.callspec.id]
    out = run(capsys, "--data", data_dir, *argv)
    assert len(items(out)) == 100
    assert f"Showing 1–100 of 101 {noun}." in out
    assert f"'{' '.join(argv)} --offset 100'" in out
    # The second page holds exactly the one remaining item.
    out = run(capsys, "--data", data_dir, *argv, "--offset", "100")
    assert len(items(out)) == 1
    assert f"Showing 101–101 of 101 {noun}." in out
    assert "next page" not in out


@pytest.mark.parametrize(
    "argv,seed,items,noun,empty,past_end", COMMANDS)
def test_limit_zero_shows_all_and_stays_quiet(
        big_shelves, capsys, request, argv, seed, items, noun,
        empty, past_end):
    data_dir = big_shelves[request.node.callspec.id]
    out = run(capsys, "--data", data_dir, *argv, "--limit", "0")
    assert len(items(out)) == 101
    assert "Showing" not in out


@pytest.mark.parametrize(
    "argv,seed,items,noun,empty,past_end", COMMANDS)
def test_limit_offset_slices_are_consecutive_and_complete(
        tmp_path, capsys, argv, seed, items, noun, empty, past_end):
    data_dir = shelf(tmp_path, seed)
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
    # Whole output, multi-line entry blocks included: paging
    # loses and repeats no entry line beyond the shown-of-total
    # notes and the lines that repeat on every page by design.
    paged_lines = []
    for offset in (0, 3, 6):
        out = run(capsys, "--data", data_dir, *argv,
                  "--limit", "3", "--offset", str(offset))
        paged_lines += entry_lines(out)
    assert paged_lines == entry_lines(whole)


@pytest.mark.parametrize(
    "argv,seed,items,noun,empty,past_end", COMMANDS)
def test_slice_notes_state_range_and_next_offset(
        tmp_path, capsys, argv, seed, items, noun, empty, past_end):
    data_dir = shelf(tmp_path, seed)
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
    "argv,seed,items,noun,empty,past_end", COMMANDS)
def test_offset_past_the_end_is_honest_and_exits_zero(
        tmp_path, capsys, argv, seed, items, noun, empty, past_end):
    data_dir = shelf(tmp_path, seed)
    out = run(capsys, "--data", data_dir, *argv, "--offset", "7")
    assert items(out) == []
    assert f"at offset 7; {past_end}." in out
    assert "Use a smaller --offset." in out
    out = run(capsys, "--data", data_dir, *argv,
              "--offset", "100000")
    assert past_end in out


@pytest.mark.parametrize(
    "argv,seed,items,noun,empty,past_end", COMMANDS)
def test_negative_limit_and_offset_are_refused(
        tmp_path, capsys, argv, seed, items, noun, empty, past_end):
    # Refused on a populated shelf and on an empty one alike:
    # the refusal comes before the empty-state message.
    for data_dir in (shelf(tmp_path, seed, count=1),
                     str(tmp_path / "empty")):
        for extra, option in ((("--limit", "-1"), "--limit"),
                              (("--offset", "-1"), "--offset")):
            assert cli_main(
                ["--data", data_dir, *argv, *extra]) == 2
            captured = capsys.readouterr()
            assert captured.out == ""
            assert f"{option} must not be negative" in captured.err


@pytest.mark.parametrize(
    "argv,seed,items,noun,empty,past_end", COMMANDS)
def test_empty_listing_message_unchanged(
        tmp_path, capsys, argv, seed, items, noun, empty, past_end):
    data_dir = str(tmp_path / "shelf")
    out = run(capsys, "--data", data_dir, *argv)
    if empty is None:
        # Health never had an empty message: the summary and
        # explanation are the whole output, offset or not.
        assert "Health: 0 known work(s), 0 orphan(s), " \
               "0 at risk (below 3 known copies)." in out
        assert "Showing" not in out
        assert run(capsys, "--data", data_dir, *argv,
                   "--offset", "5") == out
    else:
        assert out.strip() == empty
        out = run(capsys, "--data", data_dir, *argv,
                  "--offset", "5")
        assert out.strip() == empty


def test_reputation_pages_under_both_spellings(tmp_path, capsys):
    data_dir = shelf(tmp_path, seed_reputation)
    bare = run(capsys, "--data", data_dir, "reputation",
               "--limit", "3")
    listed = run(capsys, "--data", data_dir, "reputation", "list",
                 "--limit", "3")
    assert reputation_lines(bare) == reputation_lines(listed)
    assert len(reputation_lines(bare)) == 3
    # The next-page hint names the spelling that was used.
    assert "'reputation --offset 3'" in bare
    assert "'reputation list --offset 3'" in listed
    # Paging before the subcommand is kept, not reset to the
    # subparser's default by argparse.
    before = run(capsys, "--data", data_dir, "reputation",
                 "--limit", "3", "list")
    assert reputation_lines(before) == reputation_lines(bare)
    before = run(capsys, "--data", data_dir, "reputation",
                 "--limit", "2", "--offset", "2", "list")
    assert len(reputation_lines(before)) == 2
    assert "Showing 3–4 of 7 reputation entries." in before
    # Negatives are refused under both spellings.
    for argv in (("reputation", "--limit", "-1"),
                 ("reputation", "list", "--offset", "-1")):
        assert cli_main(["--data", data_dir, *argv]) == 2
        assert "must not be negative" in capsys.readouterr().err
    # The closing explanation prints on every page, the
    # offset-past-the-end answer included.
    for extra in (("--limit", "3"), ("--offset", "7"),
                  ("--limit", "0")):
        out = run(capsys, "--data", data_dir, "reputation", *extra)
        assert "Local observations only:" in out


def test_holders_closing_line_prints_on_every_page(tmp_path, capsys):
    data_dir = shelf(tmp_path, seed_holders)
    for extra in (("--limit", "3"), ("--offset", "7"),
                  ("--limit", "0")):
        out = run(capsys, "--data", data_dir, "holders", "list",
                  *extra)
        assert "Claims are reported in 'health' but never " \
               "counted as copies" in out
    # Same-second statements page in one stable order.
    whole = run(capsys, "--data", data_dir, "holders", "list",
                "--limit", "0")
    assert run(capsys, "--data", data_dir, "holders", "list",
               "--limit", "0") == whole


def test_health_summary_covers_all_rows_on_every_page(
        tmp_path, capsys):
    node = Node("shelf")
    seed_health(node, 7)
    curator = Identity.generate()
    for i in range(2):
        # Held here with --min-copies 1: ok rows, known to the
        # summary but not shown unless --all asks.
        node.add_work(f"held {i}".encode(), curator,
                      title=f"Held {i}", save=False)
    # One unknown pledge: its warning repeats on every page.
    target = f"cl1col-{99:064x}"
    node.pledges[target] = Pledge(
        target=target, pledged_at=int(time.time()))
    data_dir = save(node, tmp_path / "shelf")

    summary = ("Health: 9 known work(s), 7 orphan(s), 0 at risk "
               "(below 1 known copies).")
    for offset in (0, 3, 6, 7):
        out = run(capsys, "--data", data_dir, "health",
                   "--min-copies", "1", "--limit", "3",
                   "--offset", str(offset))
        assert summary in out
        assert "Pledge unknown:" in out
        assert "Counts are sources" in out
        if offset < 7:
            assert f"Showing {offset + 1}–" in out
            assert "of 7 shown works." in out
        else:
            # Offset past the end: the past-end answer plus the
            # full summary, never a bare refusal.
            assert "No shown works at offset 7; health lists 7 " \
                   "shown work(s)." in out
            assert "Showing" not in out
    # --all pages every known work, ok rows included, and the
    # total in the note follows the shown set.
    out = run(capsys, "--data", data_dir, "health",
              "--min-copies", "1", "--all", "--limit", "4")
    assert len(health_lines(out)) == 4
    assert "Showing 1–4 of 9 shown works." in out
    assert "'health --offset 4'" in out
    assert summary in out
    out = run(capsys, "--data", data_dir, "health",
              "--min-copies", "1", "--all", "--limit", "0")
    assert len(health_lines(out)) == 9
    assert "Showing" not in out
    # --min-copies validation is unchanged.
    assert cli_main(["--data", data_dir, "health",
                     "--min-copies", "0"]) == 1
    assert "--min-copies must be at least 1" in \
        capsys.readouterr().err
