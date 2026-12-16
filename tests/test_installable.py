"""The installable-package slice: console script, module entry, --open."""

import subprocess
import sys
import re
from pathlib import Path

import pytest

from cypherlibrary import __version__, cli

ROOT = Path(__file__).resolve().parent.parent


def test_console_script_is_declared():
    text = (ROOT / "pyproject.toml").read_text()
    assert '[project.scripts]\ncypherlibrary = "cypherlibrary.cli:main"' in text
    declared = re.search(r'^version = "([^"]+)"', text, re.MULTILINE)
    assert declared and declared.group(1) == __version__


def test_python_m_cypherlibrary_runs():
    result = subprocess.run(
        [sys.executable, "-m", "cypherlibrary", "--version"],
        capture_output=True, text=True, cwd=ROOT, timeout=60,
    )
    assert result.returncode == 0
    assert result.stdout.strip() == f"cypherlibrary {__version__}"


def test_version_flag(capsys):
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["--version"])
    assert exit_info.value.code == 0
    assert capsys.readouterr().out.strip() == f"cypherlibrary {__version__}"


@pytest.mark.parametrize("host,expected", [
    ("127.0.0.1", "http://127.0.0.1:8789"),
    ("0.0.0.0", "http://127.0.0.1:8789"),
    ("::", "http://127.0.0.1:8789"),
    ("::1", "http://[::1]:8789"),
    ("localhost", "http://localhost:8789"),
])
def test_reader_url(host, expected):
    assert cli._reader_url(host, 8789) == expected


def test_read_open_schedules_browser(tmp_path, monkeypatch):
    opened = []
    timers = []

    class FakeTimer:
        def __init__(self, delay, function, args=()):
            timers.append((delay, function, args))

        def start(self):
            delay, function, args = timers[-1]
            function(*args)

    monkeypatch.setattr(cli.threading, "Timer", FakeTimer)
    monkeypatch.setattr(cli.webbrowser, "open", opened.append)
    monkeypatch.setattr(cli, "serve_reader", lambda node, host, port, **kwargs: None)
    assert cli.main(["--data", str(tmp_path / "shelf"), "read", "--open"]) == 0
    assert opened == ["http://127.0.0.1:8789"]


def test_read_without_open_never_opens_browser(tmp_path, monkeypatch):
    monkeypatch.setattr(
        cli.webbrowser, "open",
        lambda url: (_ for _ in ()).throw(AssertionError("browser opened")),
    )
    monkeypatch.setattr(cli, "serve_reader", lambda node, host, port, **kwargs: None)
    assert cli.main(["--data", str(tmp_path / "shelf"), "read"]) == 0
