"""Hidden-client gate fixes (2026-12-16 17:25).

Three first-run traps, checked by observable behaviour:

- the READMEs told a beginner to run ``python -m venv .venv``, but
  on Linux there is often no ``python`` at all, only ``python3``;
- ``commons seed`` suggested ``read --open`` with no ``--data``, so
  following it opened a different (empty) shelf;
- the reader's help page called the shelf empty even when it held
  works.
"""

import re
import shlex
from pathlib import Path

from cypherlibrary import Identity, Node
from cypherlibrary.cli import main as cli_main
from cypherlibrary.reader import Reader

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_readmes_do_not_command_a_bare_python():
    for name in ("README.md", "README.pt-BR.md"):
        text = (REPO_ROOT / name).read_text(encoding="utf-8")
        # A command line (start of line) starting with bare
        # ``python ``; prose mentioning the Windows command inside
        # backticks is fine, and ``.venv/bin/python`` is a path.
        bare = [line for line in text.splitlines()
                if re.match(r"python\s", line)]
        assert bare == [], f"{name}: {bare}"
        assert "python3 -m venv .venv" in text


def test_commons_seed_suggestion_carries_the_real_data_dir(
        tmp_path, capsys):
    # A space in the path also proves the suggestion is quoted so
    # it can be copied into a shell as printed.
    data = str(tmp_path / "my shelf")
    assert cli_main(["--data", data, "commons", "seed"]) == 0
    out = capsys.readouterr().out
    assert f"--data {shlex.quote(data)} read --open" in out
    assert f"--data {shlex.quote(data)} commons build " in out
    assert "'read --open'" not in out


def test_help_page_calls_only_an_empty_shelf_empty():
    empty_page = Reader(Node(name="empty")).help_page().decode()
    assert "This shelf is empty" in empty_page

    node = Node(name="full")
    node.add_work(
        b"text", Identity.generate(), title="A Work", format="txt",
        license="Public domain",
    )
    full_page = Reader(node).help_page().decode()
    assert "This shelf is empty" not in full_page
    assert "no longer empty" not in full_page
    # The help itself is still there for a stocked shelf.
    assert "Bringing works in" in full_page
    assert "commons seed" in full_page
