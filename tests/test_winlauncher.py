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


# --- App window (Edge app mode), not a browser tab -----------------
# The owner, after the LIV opened in his browser: an installer that
# throws you into the browser makes the software pointless. The
# launcher now opens the LIV's own window via Edge --app, with a
# dedicated profile; the default browser is a logged fallback only
# when Edge is absent or fails to start.

_EDGE_X86 = (r"C:\Program Files (x86)\Microsoft\Edge\Application"
             r"\msedge.exe")
_EDGE_PF = r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"


def test_find_edge_probes_both_standard_roots():
    env = {"ProgramFiles(x86)": r"C:\Program Files (x86)",
           "ProgramFiles": r"C:\Program Files"}
    assert winlauncher.find_edge(
        env, exists=lambda p: p == _EDGE_X86) == _EDGE_X86
    assert winlauncher.find_edge(
        env, exists=lambda p: p == _EDGE_PF) == _EDGE_PF
    # x86 root wins when both exist (the stock layout).
    assert winlauncher.find_edge(
        env, exists=lambda p: True) == _EDGE_X86
    assert winlauncher.find_edge(env, exists=lambda p: False) is None
    # Missing environment variables fall back to the stock roots.
    assert winlauncher.find_edge(
        {}, exists=lambda p: p == _EDGE_PF) == _EDGE_PF


def test_edge_app_command_is_own_window_own_profile(tmp_path):
    shelf = tmp_path / "prateleira"
    cmd = winlauncher.edge_app_command(
        _EDGE_X86, "http://127.0.0.1:8789/", shelf)
    assert cmd[0] == _EDGE_X86
    assert "--app=http://127.0.0.1:8789/" in cmd
    assert (f"--user-data-dir={shelf / winlauncher.APP_PROFILE_NAME}"
            in cmd)
    # No invented installed-app identity.
    assert not any(arg.startswith("--app-id") for arg in cmd)
    assert not any(arg.endswith(".cmd") for arg in cmd)


def test_app_window_preferred_over_browser(tmp_path):
    spawned, opened, shown = [], [], []
    shelf = tmp_path / "prateleira"
    shelf.mkdir(parents=True)
    winlauncher._open_app_window(
        "http://127.0.0.1:8789/", opener=opened.append,
        shelf=shelf, show=lambda t, x: shown.append(x),
        env={}, exists=lambda p: p == _EDGE_X86,
        spawn=spawned.append,
        startfile=lambda url: opened.append(("startfile", url)))
    assert len(spawned) == 1
    assert "--app=http://127.0.0.1:8789/" in spawned[0]
    assert opened == [] and shown == []
    log = (shelf / winlauncher.LOG_NAME).read_text(encoding="utf-8")
    assert "Janela do LIV aberta" in log


def test_missing_edge_falls_back_to_browser_and_logs(tmp_path):
    opened, shown = [], []
    shelf = tmp_path / "prateleira"
    shelf.mkdir(parents=True)
    winlauncher._open_app_window(
        "http://127.0.0.1:8789/", opener=opened.append,
        shelf=shelf, show=lambda t, x: shown.append(x),
        env={}, exists=lambda p: False,
        spawn=lambda cmd: (_ for _ in ()).throw(
            AssertionError("must not spawn without Edge")),
        startfile=lambda url: opened.append(("startfile", url)))
    assert opened == [("startfile", "http://127.0.0.1:8789/")]
    assert shown == []
    log = (shelf / winlauncher.LOG_NAME).read_text(encoding="utf-8")
    assert "Edge não encontrado" in log
    assert "reserva" in log


def test_edge_spawn_failure_falls_back_and_logs(tmp_path):
    opened = []
    shelf = tmp_path / "prateleira"
    shelf.mkdir(parents=True)

    def bad_spawn(cmd):
        raise OSError("edge quebrou")

    winlauncher._open_app_window(
        "http://127.0.0.1:8789/", opener=opened.append,
        shelf=shelf, show=lambda t, x: None,
        env={}, exists=lambda p: p == _EDGE_X86,
        spawn=bad_spawn,
        startfile=lambda url: opened.append(("startfile", url)))
    assert opened == [("startfile", "http://127.0.0.1:8789/")]
    log = (shelf / winlauncher.LOG_NAME).read_text(encoding="utf-8")
    assert "Não consegui abrir a janela do LIV" in log


def test_second_click_reopens_app_window_same_server(tmp_path):
    spawned, opened = [], []
    env = dict(_env(tmp_path))
    kwargs = dict(
        env=env, opener=opened.append, show=lambda t, x: None,
        ports=(18808,), serve_forever=False,
        exists=lambda p: p == _EDGE_X86, spawn=spawned.append)
    assert winlauncher.main(**kwargs) == 0
    # Second click: a fresh app window onto the running reader,
    # no second server, browser never involved.
    assert winlauncher.main(**kwargs) == 0
    assert len(spawned) == 2
    assert spawned[0] == spawned[1]
    assert "--app=http://127.0.0.1:18808/" in spawned[0]
    assert opened == []
