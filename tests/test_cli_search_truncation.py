"""CLI search must not present a --limit page as the whole answer.

The reader learned to state shown-of-total for its capped listings;
the CLI search still printed only the first --limit records/hits
with no hint that more matched, so an operator could conclude a
work was absent from the shelf when it was merely past the cut.
"""

from cypherlibrary import Identity, Node
from cypherlibrary.cli import main as cli_main


def shelf(tmp_path, count=5):
    data_dir = str(tmp_path / "shelf")
    node = Node("shelf", path=data_dir)
    ana = Identity.generate()
    for i in range(count):
        node.add_work(f"needle text {i}".encode(), ana,
                      title=f"Needle Book {i}", author="A",
                      format="txt", language="en")
    return data_dir, node, ana


def run(capsys, *argv):
    assert cli_main(list(argv)) == 0
    return capsys.readouterr().out


def test_catalog_search_states_shown_of_total(tmp_path, capsys):
    data_dir, _, _ = shelf(tmp_path)
    out = run(capsys, "--data", data_dir, "search", "needle",
              "--limit", "2")
    assert out.count("Needle Book") == 2
    assert ("Showing 2 of 5 matching record(s) in the local "
            "catalog; raise --limit to see more.") in out


def test_catalog_search_at_or_above_total_stays_quiet(tmp_path, capsys):
    data_dir, _, _ = shelf(tmp_path)
    for limit in ("5", "50"):
        out = run(capsys, "--data", data_dir, "search", "needle",
                  "--limit", limit)
        assert out.count("Needle Book") == 5
        assert "Showing" not in out


def test_catalog_denominator_counts_records_not_works(tmp_path, capsys):
    # The CLI lists one block per record, so two curators describing
    # the same work are two listed entries and the total says so.
    data_dir, node, _ = shelf(tmp_path, count=1)
    bob = Identity.generate()
    node.add_work(b"needle text 0", bob, title="Needle Book 0",
                  author="A", format="txt", language="en")
    out = run(capsys, "--data", data_dir, "search", "needle",
              "--limit", "1")
    assert "Showing 1 of 2 matching record(s)" in out


def test_facet_browse_states_shown_of_total(tmp_path, capsys):
    data_dir, _, _ = shelf(tmp_path)
    out = run(capsys, "--data", data_dir, "search",
              "--language", "en", "--limit", "3")
    assert "Showing 3 of 5 matching record(s)" in out


def test_full_text_search_states_shown_of_total(tmp_path, capsys):
    data_dir, _, _ = shelf(tmp_path)
    out = run(capsys, "--data", data_dir, "search", "needle",
              "--full-text", "--limit", "2")
    assert out.count("Needle Book") == 2
    assert ("Showing the first 2 of 5 match(es) found inside held "
            "works; raise --limit to see more.") in out
    assert "Searched 5 held work(s)." in out


def test_full_text_at_or_above_total_stays_quiet(tmp_path, capsys):
    data_dir, _, _ = shelf(tmp_path)
    out = run(capsys, "--data", data_dir, "search", "needle",
              "--full-text", "--limit", "5")
    assert out.count("Needle Book") == 5
    assert "Showing" not in out


def test_no_matches_unchanged(tmp_path, capsys):
    data_dir, _, _ = shelf(tmp_path)
    out = run(capsys, "--data", data_dir, "search", "absent",
              "--limit", "2")
    assert out.strip() == "No matches in the local catalog."
    out = run(capsys, "--data", data_dir, "search", "absent",
              "--full-text", "--limit", "2")
    assert "No matches inside held works." in out
    assert "Showing" not in out
