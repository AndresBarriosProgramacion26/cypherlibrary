"""Health pledge warnings page too.

The previous round paged health's shown works but left its pledge
warnings unbounded: a shelf with very many unkept pledges printed
one warning line per pledge on every health page. Now
``--pledge-limit``/``--pledge-offset`` page the warnings (100 by
default, 0 = all remaining) independently of the shown works,
partial pages state which warnings they show of the total, an
offset past the end says so and exits 0, negatives are refused
with exit 2, and warning lines, the summary, and the closing
explanation are unchanged.
"""

import time
from pathlib import Path

from cypherlibrary import Node
from cypherlibrary.cli import main as cli_main
from cypherlibrary.pledges import Pledge


def shelf(tmp_path, count=7):
    node = Node("shelf")
    now = int(time.time())
    for i in range(count):
        # Unknown collections: every pledge warns. One pledged_at
        # for all, so the target tie-break orders the pages.
        target = f"cl1col-{i:064x}"
        node.pledges[target] = Pledge(target=target, pledged_at=now)
    node.path = Path(tmp_path / "shelf")
    node.path.mkdir(parents=True)
    node._save()
    return str(node.path)


def run(capsys, *argv):
    assert cli_main(list(argv)) == 0
    return capsys.readouterr().out


def warning_lines(out):
    return [line for line in out.splitlines()
            if line.startswith("Pledge ")]


def test_pledge_warnings_page_independently(tmp_path, capsys):
    data_dir = shelf(tmp_path)
    whole = warning_lines(run(capsys, "--data", data_dir, "health",
                              "--pledge-limit", "0"))
    assert len(whole) == 7
    pages = []
    for offset in (0, 3, 6):
        out = run(capsys, "--data", data_dir, "health",
                  "--pledge-limit", "3",
                  "--pledge-offset", str(offset))
        pages += warning_lines(out)
        assert f"Showing {offset + 1}–" in out
        assert "of 7 pledge warnings." in out
        assert "Health: 0 known work(s)" in out
        assert "Counts are sources" in out
    assert pages == whole
    out = run(capsys, "--data", data_dir, "health",
              "--pledge-limit", "3")
    assert "'health --pledge-offset 3'" in out
    assert "'health --pledge-limit 0'" in out


def test_default_and_whole_page_stay_quiet(tmp_path, capsys):
    data_dir = shelf(tmp_path)
    out = run(capsys, "--data", data_dir, "health")
    assert len(warning_lines(out)) == 7
    assert "pledge warnings." not in out


def test_offset_past_end_and_negatives(tmp_path, capsys):
    data_dir = shelf(tmp_path)
    out = run(capsys, "--data", data_dir, "health",
              "--pledge-offset", "7")
    assert warning_lines(out) == []
    assert ("No pledge warnings at --pledge-offset 7; health "
            "lists 7 pledge warning(s).") in out
    assert "Health: 0 known work(s)" in out
    for flag in ("--pledge-limit", "--pledge-offset"):
        assert cli_main(["--data", data_dir, "health",
                         flag, "-1"]) == 2
        assert flag in capsys.readouterr().err


def test_no_warnings_no_note(tmp_path, capsys):
    data_dir = shelf(tmp_path, count=0)
    out = run(capsys, "--data", data_dir, "health",
              "--pledge-offset", "5")
    assert warning_lines(out) == []
    assert "pledge warning" not in out
