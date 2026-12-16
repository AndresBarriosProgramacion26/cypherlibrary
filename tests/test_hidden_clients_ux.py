"""Hidden-client UX regressions (2026-12-16 personas pass).

A common user, a rigorous technician, and a hurried user all hit the
same class of failure: a correct program that did not say where it
was or what went wrong. Each test pins one of those moments:

- ``read`` printed its URL without flushing, so a redirected or
  service stdout never showed the address;
- ``read``/``serve`` on an occupied port died with a traceback;
- ``sync`` to an offline peer or a malformed address died with a
  traceback;
- ``get`` demanded the full 68-character work ID copied by hand and
  answered a truncated ID with a misleading "sync from a peer".
"""

import socket

from cypherlibrary.cli import main


def _occupied_port():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen(1)
    return sock, sock.getsockname()[1]


def test_read_on_occupied_port_is_friendly(tmp_path, capsys):
    sock, port = _occupied_port()
    try:
        code = main(["--data", str(tmp_path / "shelf"), "read",
                     "--port", str(port)])
    finally:
        sock.close()
    assert code == 1
    err = capsys.readouterr().err
    assert "already in use" in err
    assert "--port" in err
    assert "Traceback" not in err


def test_serve_on_occupied_port_is_friendly(tmp_path, capsys):
    sock, port = _occupied_port()
    try:
        code = main(["--data", str(tmp_path / "shelf"), "serve",
                     "--port", str(port)])
    finally:
        sock.close()
    assert code == 1
    err = capsys.readouterr().err
    assert "already in use" in err
    assert "Traceback" not in err


def test_sync_rejects_non_address_without_traceback(tmp_path, capsys):
    code = main(["--data", str(tmp_path / "shelf"), "sync", "not-a-url"])
    assert code == 1
    err = capsys.readouterr().err
    assert "Not a shelf address" in err
    assert "Traceback" not in err


def test_sync_to_offline_peer_is_friendly(tmp_path, capsys):
    # Port 9 (discard) on loopback: nothing serves a shelf there.
    code = main(["--data", str(tmp_path / "shelf"), "sync",
                 "http://127.0.0.1:9"])
    assert code == 1
    err = capsys.readouterr().err
    assert "Sync failed" in err
    assert "Traceback" not in err


def test_get_accepts_unique_prefix(tmp_path, capsys):
    data = str(tmp_path / "shelf")
    book = tmp_path / "book.txt"
    book.write_text("Era uma vez uma biblioteca livre.\n")
    assert main(["--data", data, "add", str(book),
                 "--title", "Meu Livro"]) == 0
    out = capsys.readouterr().out
    work_id = next(line.split()[-1] for line in out.splitlines()
                   if "work ID:" in line)
    dest = tmp_path / "copy.txt"
    assert main(["--data", data, "get", work_id[:12],
                 "--out", str(dest)]) == 0
    assert dest.read_text() == "Era uma vez uma biblioteca livre.\n"
    assert f"Using {work_id}" in capsys.readouterr().out


def test_get_unknown_id_says_check_the_id(tmp_path, capsys):
    code = main(["--data", str(tmp_path / "shelf"), "get",
                 "cl1-" + "0" * 64, "--out", str(tmp_path / "x.txt")])
    assert code == 1
    err = capsys.readouterr().err
    assert "Check the ID" in err
    assert "Traceback" not in err
