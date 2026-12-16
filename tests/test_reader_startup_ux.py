"""Startup UX a common user trips on (hidden-clients gate, HIGH 1-3).

Oracles are observable behaviour only: a real subprocess whose
stdout is a pipe (not a terminal, so block buffering applies), the
CLI's exit code and stderr, and the HTML the empty shelf serves.
"""

import http.client
import os
import select
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

from cypherlibrary import Node, cli
from cypherlibrary.reader import Reader

ROOT = Path(__file__).resolve().parent.parent


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _read_line(proc, timeout=15.0) -> str:
    """One stdout line from a still-running subprocess, or fail."""
    deadline = time.monotonic() + timeout
    buffer = b""
    while b"\n" not in buffer:
        remaining = deadline - time.monotonic()
        assert remaining > 0, (
            f"no startup line within {timeout}s; got {buffer!r}, "
            f"process poll={proc.poll()}")
        ready, _, _ = select.select([proc.stdout], [], [], remaining)
        if not ready:
            continue
        chunk = os.read(proc.stdout.fileno(), 4096)
        assert chunk, f"stdout closed before a startup line: {buffer!r}"
        buffer += chunk
    return buffer.split(b"\n", 1)[0].decode()


def _launch(args, tmp_path):
    env = dict(os.environ)
    # The regression: with stdout piped, an unflushed print never
    # arrives.  PYTHONUNBUFFERED would mask it, so it must be off.
    env.pop("PYTHONUNBUFFERED", None)
    return subprocess.Popen(
        [sys.executable, "-m", "cypherlibrary",
         "--data", str(tmp_path / "shelf"), *args],
        cwd=ROOT, env=env,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )


def _stop(proc):
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=10)


def test_read_prints_url_and_how_to_stop_when_piped(tmp_path):
    port = _free_port()
    proc = _launch(["read", "--port", str(port)], tmp_path)
    try:
        line = _read_line(proc)
        assert f"Reader at http://127.0.0.1:{port}" in line
        assert "Ctrl+C to stop" in line
        # The printed address is the one that actually answers, and
        # the empty shelf it serves stocks this very shelf.
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request("GET", "/")
        response = conn.getresponse()
        page = response.read().decode()
        conn.close()
        assert response.status == 200
        data = str(tmp_path / "shelf")
        assert f"cypherlibrary --data {data} commons seed" in page
        assert page.index("commons seed") < page.index(
            "add --use-epub-metadata")
        assert f"cypherlibrary --data {data} add " in page
        assert f"cypherlibrary --data {data} sync " in page
        assert f"cypherlibrary --data {data} import-catalog " in page
    finally:
        _stop(proc)


def test_read_wildcard_bind_shows_loopback_url(tmp_path):
    port = _free_port()
    proc = _launch(
        ["read", "--host", "0.0.0.0", "--port", str(port)], tmp_path)
    try:
        line = _read_line(proc)
        assert f"http://127.0.0.1:{port}" in line
        assert "0.0.0.0" not in line
    finally:
        _stop(proc)


def test_serve_prints_url_and_how_to_stop_when_piped(tmp_path):
    port = _free_port()
    proc = _launch(["serve", "--port", str(port)], tmp_path)
    try:
        # Loopback note may precede it; the serving line must come.
        lines = [_read_line(proc), _read_line(proc)]
        serving = [line for line in lines if "serving at" in line]
        assert serving, lines
        assert f"http://127.0.0.1:{port}" in serving[0]
        assert "Ctrl+C to stop" in serving[0]
    finally:
        _stop(proc)


@pytest.mark.parametrize("command,already", [
    ("read", "the reader may already be running"),
    ("serve", "a shelf may already be serving"),
])
def test_port_in_use_is_friendly_not_a_traceback(
        command, already, tmp_path, capsys):
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen(1)
        port = taken.getsockname()[1]
        code = cli.main([
            "--data", str(tmp_path / "shelf"),
            command, "--port", str(port),
        ])
    captured = capsys.readouterr()
    assert code != 0
    assert f"Port {port} is already in use" in captured.err
    assert already in captured.err
    assert f"http://127.0.0.1:{port}" in captured.err
    assert "--port" in captured.err
    assert "Traceback" not in captured.err
    assert "Traceback" not in captured.out


def test_empty_shelf_examples_carry_the_started_data_value():
    page = Reader(Node(name="empty"), data_dir="./shelf").home().decode()
    for rest in ("commons seed", "add --use-epub-metadata book.epub",
                 "add-many folder", "sync https://shelf.example",
                 "import-catalog bundle.json",
                 "commons adopt commons.json"):
        assert f"cypherlibrary --data ./shelf {rest}" in page, rest
    assert page.index("commons seed") < page.index(
        "add --use-epub-metadata")


def test_empty_shelf_data_value_is_quoted_and_escaped():
    page = Reader(
        Node(name="empty"), data_dir="my <shelf>").home().decode()
    # Shell-quoted for the space, HTML-escaped for the page; the
    # browser shows (and copying yields) --data 'my <shelf>'.
    assert ("cypherlibrary --data &#x27;my &lt;shelf&gt;&#x27; "
            "commons seed") in page
    assert "<shelf>" not in page


def test_empty_shelf_falls_back_to_the_node_path(tmp_path):
    node = Node(name="empty", path=tmp_path / "shelf")
    page = Reader(node).home().decode()
    assert f"cypherlibrary --data {tmp_path / 'shelf'} commons seed" in page
