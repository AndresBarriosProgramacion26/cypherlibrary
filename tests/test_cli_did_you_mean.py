"""A mistyped command suggests the closest real command.

Post-v1.0 polish recorded at closure: the CLI answered a typo with only
the usage wall. The suggestion must come from the choices argparse
itself lists, cover nested subcommands, and stay silent when nothing
is close enough to guess honestly.
"""

import pytest

from cypherlibrary.cli import main


def _error(argv, capsys):
    with pytest.raises(SystemExit) as excinfo:
        main(argv)
    assert excinfo.value.code == 2
    return capsys.readouterr().err


def test_top_level_typo_suggests_search(capsys):
    assert "Did you mean 'search'?" in _error(["serach"], capsys)


def test_nested_typo_suggests_block(capsys):
    assert "Did you mean 'block'?" in _error(["trust", "blok"], capsys)


def test_distant_typo_suggests_nothing(capsys):
    assert "Did you mean" not in _error(["zzzqqq"], capsys)


def test_suggestion_never_invents_a_command(capsys):
    err = _error(["sync-knwon"], capsys)
    assert "Did you mean 'sync-known'?" in err
