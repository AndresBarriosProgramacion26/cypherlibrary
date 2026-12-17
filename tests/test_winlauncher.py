"""Windowless Windows launcher: no black terminal, visible errors.

Born from the first real Windows user installing LIV and getting
only a black empty terminal window. The shortcut now runs
pythonw + liv_launcher.pyw; this logic is tested on Linux with
injected browser/message-box and a real reader server.
"""
import json
import socket
import urllib.request

from cypherlibrary import winlauncher
from cypherlibrary.node import Node
from cypherlibrary.reader import make_reader_server


def _env(tmp_path):
    return {"CYPHERLIBRARY_DATA": str(tmp_path / "prateleira")}


def test_happy_path_opens_browser_after_reader_answers(tmp_path):
    opened, shown = [], []
    rc = winlauncher.main(
        env=_env(tmp_path), opener=opened.append,
        show=lambda t, x: shown.append((t, x)),
        ports=(18801,), serve_forever=False)
    assert rc == 0
    assert shown == []
    assert len(opened) == 1
    # The URL handed to the browser really serves the PT reader.
    with urllib.request.urlopen(opened[0], timeout=5) as resp:
        body = resp.read().decode("utf-8", "replace")
    assert "CypherLibrary" in body
    shelf = tmp_path / "prateleira"
    state = json.loads((shelf / winlauncher.STATE_NAME)
                       .read_text(encoding="utf-8"))
    assert state["url"] == opened[0]
    assert "respondendo" in (shelf / winlauncher.LOG_NAME) \
        .read_text(encoding="utf-8")


def test_second_click_reuses_running_reader(tmp_path):
    opened = []
    assert winlauncher.main(env=_env(tmp_path),
                            opener=opened.append,
                            show=lambda t, x: None,
                            ports=(18802,),
                            serve_forever=False) == 0
    # Second click: same URL, no second server, no error.
    assert winlauncher.main(env=_env(tmp_path),
                            opener=opened.append,
                            show=lambda t, x: None,
                            ports=(18802,),
                            serve_forever=False) == 0
    assert opened[0] == opened[1]


def test_port_conflict_falls_back_to_free_port(tmp_path):
    blockers = []
    for port in (18803, 18804):
        sock = socket.socket()
        try:
            sock.bind(("127.0.0.1", port))
            sock.listen(1)
            blockers.append(sock)
        except OSError:
            sock.close()
    try:
        opened = []
        rc = winlauncher.main(
            env=_env(tmp_path), opener=opened.append,
            show=lambda t, x: None,
            probe=lambda url, timeout=1.5: winlauncher.probe_reader(
                url, timeout=0.3),
            ports=(18803, 18804),
            serve_forever=False)
        assert rc == 0
        assert opened and all(
            f":{p}/" not in opened[0] for p in (18803, 18804))
        with urllib.request.urlopen(opened[0], timeout=5) as resp:
            assert resp.status == 200
    finally:
        for sock in blockers:
            sock.close()


def test_crash_is_visible_portuguese_box_and_log(tmp_path):
    shown = []

    def boom():
        raise RuntimeError("disco explodiu")

    rc = winlauncher.main(
        env=_env(tmp_path), opener=lambda url: True,
        show=lambda t, x: shown.append((t, x)),
        node_factory=boom, ports=(18805,),
        serve_forever=False)
    assert rc == 1
    assert len(shown) == 1
    title, text = shown[0]
    assert "não conseguiu iniciar" in text
    assert "liv-erro.log" in text
    log = (tmp_path / "prateleira" / winlauncher.ERROR_LOG_NAME) \
        .read_text(encoding="utf-8")
    assert "disco explodiu" in log
    assert "Traceback" in log


def test_browser_failure_shows_url_instead_of_silence(tmp_path):
    shown = []
    rc = winlauncher.main(
        env=_env(tmp_path), opener=lambda url: False,
        show=lambda t, x: shown.append((t, x)),
        ports=(18806,), serve_forever=False)
    assert rc == 0
    assert len(shown) == 1
    assert "http://127.0.0.1:" in shown[0][1]
    assert "navegador" in shown[0][1]


def test_stale_state_file_is_not_trusted(tmp_path):
    shelf = tmp_path / "prateleira"
    shelf.mkdir(parents=True)
    (shelf / winlauncher.STATE_NAME).write_text(
        json.dumps({"url": "http://127.0.0.1:9/"}),
        encoding="utf-8")
    opened = []
    rc = winlauncher.main(env=_env(tmp_path),
                          opener=opened.append,
                          show=lambda t, x: None,
                          ports=(18807,),
                          serve_forever=False)
    assert rc == 0
    assert opened[0] != "http://127.0.0.1:9/"


def test_real_server_factory_signature(tmp_path):
    # The default factories are the real Node + reader server.
    node = Node(path=tmp_path / "shelf")
    server = make_reader_server(node, "127.0.0.1", 0,
                                data_dir=str(tmp_path / "shelf"))
    server.server_close()


def test_browser_open_prefers_windows_startfile(tmp_path):
    # The real failure: server up, webbrowser.open silently did
    # nothing under embeddable Python. os.startfile is primary.
    calls = []
    shown = []
    winlauncher._open_browser(
        "http://127.0.0.1:8789/",
        opener=lambda url: calls.append(("webbrowser", url)),
        shelf=tmp_path, show=lambda t, x: shown.append(x),
        startfile=lambda url: calls.append(("startfile", url)))
    assert calls == [("startfile", "http://127.0.0.1:8789/")]
    assert shown == []


def test_browser_open_falls_back_then_shows_url(tmp_path):
    shown = []

    def bad_startfile(url):
        raise OSError("sem navegador registrado")

    winlauncher._open_browser(
        "http://127.0.0.1:8789/", opener=lambda url: False,
        shelf=tmp_path, show=lambda t, x: shown.append(x),
        startfile=bad_startfile)
    assert len(shown) == 1
    assert "http://127.0.0.1:8789/" in shown[0]
